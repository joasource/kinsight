import { keepPreviousData, useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { api } from "@/api/client";
import type { AudioItem, Facetas } from "@/api/types";
import { lembrarRotulos } from "@/components/FiltrosAtivos";
import { useAtalhos } from "@/lib/atalhos";
import type { Filtros } from "@/lib/filtros";
import { nomeFonte, type FonteCurta } from "@/lib/fontes";
import { num, RELEVANCIA, TIPO_ITEM } from "@/lib/format";
import { alternar, lerLista } from "./Facetas";

// Funil do cabeçalho da tabela da página Análise, como o do IPED: os valores da coluna no resultado atual, com a
// contagem de cada um (contados sem o filtro da própria coluna, GET /audios/facetas), Vazios/Não vazios e uma
// busca na lista. Usa os mesmos parâmetros da URL que a coluna da esquerda: marcar aqui ou lá dá no mesmo.

type Modo = "lista" | "nivel" | "mes";

export type DefFunil = {
  /** Campo de /audios/facetas. */
  campo: string;
  /** Parâmetro da URL que a escolha preenche (no mês: de/até). */
  chave: keyof Filtros;
  modo: Modo;
  /** Filtro sim/não de Vazios × Não vazios ("true" = não vazio) e os nomes das duas opções. */
  vazio?: { chave: keyof Filtros; vazios: string; naoVazios: string };
  /** A lista é longa demais para vir inteira: a busca vai ao servidor. */
  buscaNoServidor?: boolean;
};

export const FUNIS: Record<string, DefFunil> = {
  data: { campo: "mes", chave: "de", modo: "mes" },
  tipo: { campo: "itens", chave: "itens", modo: "lista" },
  conversa: { campo: "conversas", chave: "conversas", modo: "lista", buscaNoServidor: true },
  remetente: {
    campo: "remetentes",
    chave: "remetentes",
    modo: "lista",
    buscaNoServidor: true,
    vazio: { chave: "com_remetente", vazios: "Sem remetente", naoVazios: "Com remetente" },
  },
  etiquetas: { campo: "tag", chave: "tag", modo: "lista", vazio: { chave: "com_tag", vazios: "Sem marcador", naoVazios: "Com marcador" } },
  ia: { campo: "llm_rel_min", chave: "llm_rel_min", modo: "nivel", vazio: { chave: "analisado", vazios: "Sem análise", naoVazios: "Analisado" } },
  minha: {
    campo: "relevancia_min",
    chave: "relevancia_min",
    modo: "nivel",
    vazio: { chave: "com_relevancia", vazios: "Sem relevância", naoVazios: "Com relevância" },
  },
  fonte: { campo: "fontes", chave: "fontes", modo: "lista" },
};

/** Parâmetros da URL que a coluna usa (para o cabeçalho vermelho e para limpar). */
export function chavesDoFunil(d: DefFunil): (keyof Filtros)[] {
  return [...(d.modo === "mes" ? (["de", "ate"] as const) : [d.chave]), ...(d.vazio ? [d.vazio.chave] : [])];
}

export const filtrandoColuna = (d: DefFunil, f: Filtros) => chavesDoFunil(d).some((k) => !!f[k]);

// ── Mês ↔ período de/até ──

const ultimoDia = (mes: string) => {
  const [a, m] = mes.split("-").map(Number);
  return `${mes}-${String(new Date(Date.UTC(a, m, 0)).getUTCDate()).padStart(2, "0")}`;
};

/** Período que cobre os meses marcados (do primeiro ao último; os do meio entram junto). */
export function periodoDosMeses(meses: string[]): Pick<Filtros, "de" | "ate"> {
  if (!meses.length) return { de: undefined, ate: undefined };
  const s = [...meses].sort();
  return { de: `${s[0]}-01`, ate: ultimoDia(s[s.length - 1]) };
}

/** Meses inteiros dentro do período de/até (os que aparecem marcados no funil). */
export function mesesNoPeriodo(meses: string[], de?: string, ate?: string): string[] {
  if (!de && !ate) return [];
  return meses.filter((m) => (!de || `${m}-01` >= de) && (!ate || ultimoDia(m) <= ate));
}

const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];

export const rotuloMes = (m: string) => `${MESES[Number(m.slice(5, 7)) - 1]}/${m.slice(0, 4)}`;

// ── Ctrl + clique direito numa célula: filtra a coluna pelo valor dela ──

/** Filtro que a célula pede (substitui o da coluna); ``null`` se a coluna não filtra. */
export function filtroDaCelula(coluna: string, a: AudioItem): Partial<Filtros> | null {
  const d = FUNIS[coluna];
  if (!d) return null;
  const limpo = Object.fromEntries(chavesDoFunil(d).map((k) => [k, undefined])) as Partial<Filtros>;
  const valor = (v: string | null | undefined, vazio?: Partial<Filtros>) => ({ ...limpo, ...(v != null && v !== "" ? { [d.chave]: v } : vazio) });
  switch (coluna) {
    case "data": {
      const dia = a.ts_local?.slice(0, 10);
      return dia ? { ...limpo, de: dia, ate: dia } : null;
    }
    case "tipo":
      return valor(a.item_tipo);
    case "conversa":
      return a.conversa_id != null ? valor(String(a.conversa_id)) : null;
    case "remetente":
      return valor(a.de_titular === 1 ? "titular" : a.remetente, { com_remetente: "false" });
    case "etiquetas":
      return valor(a.tags.join(","), { com_tag: "false" });
    case "ia":
      return valor(a.llm_relevancia != null ? String(a.llm_relevancia) : null, { analisado: "false" });
    case "minha":
      return valor(a.relevancia != null ? String(a.relevancia) : null, { com_relevancia: "false" });
    case "fonte":
      return valor(String(a.fonte_id));
  }
  return null;
}

type Valor = { valor: string; rotulo: string; n: number };

export function Funil({
  def,
  titulo,
  ancora,
  filtros,
  fontes,
  set,
  onFechar,
}: {
  def: DefFunil;
  titulo: string;
  /** Retângulo do cabeçalho da coluna: a janelinha abre embaixo dele, com a largura dele (160–480 px). */
  ancora: DOMRect;
  filtros: Filtros;
  fontes: Map<number, FonteCurta>;
  set: (patch: Partial<Filtros>) => void;
  onFechar: () => void;
}) {
  const caixa = useRef<HTMLDivElement>(null);
  const [texto, setTexto] = useState("");
  const [busca, setBusca] = useState("");
  useEffect(() => {
    if (!def.buscaNoServidor) return;
    const t = setTimeout(() => setBusca(texto.trim()), 250);
    return () => clearTimeout(t);
  }, [texto, def.buscaNoServidor]);

  const fq = useQuery({
    queryKey: ["audios", "facetas", filtros, [def.campo], busca],
    queryFn: () => api.get<Facetas>("/audios/facetas", { ...filtros, campos: def.campo, busca: busca || undefined }),
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  });
  const brutos = fq.data?.campos[def.campo];
  useEffect(() => {
    if (brutos && def.buscaNoServidor) lembrarRotulos(def.chave, brutos);
  }, [brutos, def]);

  const valores: Valor[] = useMemo(() => {
    const l = (brutos ?? []).map((c) => ({ valor: c.valor, n: c.n, rotulo: c.rotulo ?? rotuloDe(def, c.valor, fontes) }));
    if (def.modo === "nivel") return l.sort((a, b) => Number(b.valor) - Number(a.valor));
    return l;
  }, [brutos, def, fontes]);
  const visiveis = def.buscaNoServidor || !texto.trim() ? valores : valores.filter((v) => v.rotulo.toLowerCase().includes(texto.trim().toLowerCase()));

  // Marcados (só valem ao clicar em Filtrar): começam pelo que já filtra a coluna.
  const inicial = useMemo(() => {
    if (def.modo === "mes")
      return mesesNoPeriodo(
        valores.map((v) => v.valor),
        filtros.de,
        filtros.ate,
      );
    if (def.modo === "nivel") {
      const min = filtros[def.chave];
      return min == null ? [] : valores.filter((v) => Number(v.valor) >= Number(min)).map((v) => v.valor);
    }
    return lerLista(filtros[def.chave]);
  }, [def, filtros, valores]);
  const [marcados, setMarcados] = useState<string[] | null>(null);
  const atuais = marcados ?? inicial;

  const clicar = (v: string) => {
    if (def.modo === "nivel") {
      // escolhe o mínimo: ele e os de cima; clicar no mínimo de novo desmarca
      const min = atuais.length ? Math.min(...atuais.map(Number)) : null;
      setMarcados(min === Number(v) ? [] : valores.filter((x) => Number(x.valor) >= Number(v)).map((x) => x.valor));
    } else setMarcados(lerLista(alternar(atuais.join(","), v)));
  };

  const filtrar = () => {
    if (def.modo === "mes") set(periodoDosMeses(atuais));
    else if (def.modo === "nivel") set({ [def.chave]: atuais.length ? String(Math.min(...atuais.map(Number))) : undefined });
    else set({ [def.chave]: atuais.length ? atuais.join(",") : undefined });
    onFechar();
  };
  const limpar = () => {
    set(Object.fromEntries(chavesDoFunil(def).map((k) => [k, undefined])));
    onFechar();
  };
  const vazioAtual = def.vazio ? filtros[def.vazio.chave] : undefined;
  const escolherVazio = (v: "true" | "false") => {
    if (!def.vazio) return;
    set({ [def.vazio.chave]: vazioAtual === v ? undefined : v });
    onFechar();
  };

  // Fecha ao clicar fora; Esc fecha (também com o foco na busca).
  useEffect(() => {
    // o botão do funil fica de fora: ele mesmo abre e fecha
    const fora = (e: MouseEvent) => {
      const alvo = e.target as Element;
      if (caixa.current && !caixa.current.contains(alvo) && !alvo.closest("[data-funil]")) onFechar();
    };
    document.addEventListener("mousedown", fora);
    return () => document.removeEventListener("mousedown", fora);
  }, [onFechar]);
  useAtalhos("menu", { "menu.fechar": onFechar });

  const largura = Math.min(480, Math.max(240, ancora.width));
  const [pos, setPos] = useState({ left: ancora.left, top: ancora.bottom });
  useLayoutEffect(() => {
    setPos({ left: Math.max(4, Math.min(ancora.left, window.innerWidth - largura - 4)), top: ancora.bottom + 2 });
  }, [ancora, largura]);

  const limitado = !!fq.data?.limitados?.includes(def.campo);
  const mudou = marcados != null && [...marcados].sort().join() !== [...inicial].sort().join();
  return (
    <div
      ref={caixa}
      role="dialog"
      aria-label={`Filtrar a coluna ${titulo}`}
      className="fixed z-50 flex flex-col rounded-md border border-border-strong bg-surface text-[0.8125rem] shadow-lg"
      style={{ left: pos.left, top: pos.top, width: largura }}
      onKeyDown={(e) => {
        e.stopPropagation(); // as teclas da tabela (j/k, s…) não agem por baixo
        if (e.key === "Escape") onFechar();
        if (e.key === "Enter" && mudou) filtrar();
      }}
      onContextMenu={(e) => e.preventDefault()}
    >
      {def.vazio && (
        <div className="border-b border-border py-1">
          {(
            [
              ["false", def.vazio.vazios],
              ["true", def.vazio.naoVazios],
            ] as const
          ).map(([v, r]) => (
            <label key={v} className="flex cursor-pointer items-center gap-2 px-3 py-0.5 hover:bg-surface-2">
              <input type="checkbox" className="accent-[var(--accent)]" checked={vazioAtual === v} onChange={() => escolherVazio(v)} />
              {r}
            </label>
          ))}
        </div>
      )}
      <div className="p-2 pb-1">
        <input
          autoFocus
          className="input w-full py-1 text-xs"
          placeholder={def.modo === "mes" ? "Filtrar meses…" : "Filtrar a lista…"}
          value={texto}
          onChange={(e) => setTexto(e.target.value)}
        />
      </div>
      <ul className="h-[250px] overflow-y-auto py-1" aria-busy={fq.isFetching}>
        {fq.isLoading && <li className="px-3 py-1 text-xs text-faint">Contando…</li>}
        {fq.data && visiveis.length === 0 && <li className="px-3 py-1 text-xs text-faint">Nenhum valor no resultado.</li>}
        {visiveis.map((v) => {
          const marcado = atuais.includes(v.valor);
          return (
            <li key={v.valor}>
              <label className={clsx("flex cursor-pointer items-center gap-2 px-3 py-0.5 hover:bg-surface-2", marcado && "font-medium")} title={v.rotulo}>
                <input type="checkbox" className="accent-[var(--accent)]" checked={marcado} onChange={() => clicar(v.valor)} />
                <span className="min-w-0 flex-1 truncate">{v.rotulo}</span>
                <span className="text-xs tabular-nums text-faint">({num(v.n)})</span>
              </label>
            </li>
          );
        })}
      </ul>
      {(limitado || def.modo === "nivel" || def.modo === "mes" || fq.data?.sem_busca) && (
        <p className="border-t border-border px-3 py-1 text-[0.6875rem] leading-snug text-faint">
          {limitado && `Só os ${num(valores.length)} mais frequentes: digite para achar outros. `}
          {def.modo === "nivel" && "Escolhe o mínimo (ele e os de cima). "}
          {def.modo === "mes" && "Vale o período do primeiro ao último mês marcado. "}
          {fq.data?.sem_busca && "Contagens sem a busca por significado."}
        </p>
      )}
      <div className="flex justify-end gap-2 border-t border-border p-2">
        <button type="button" className="btn btn-ghost px-2 py-1 text-xs" onClick={limpar} disabled={!filtrandoColuna(def, filtros)}>
          Limpar
        </button>
        <button type="button" className="btn btn-primary px-3 py-1 text-xs" onClick={filtrar} disabled={!mudou}>
          Filtrar
        </button>
      </div>
    </div>
  );
}

function rotuloDe(def: DefFunil, v: string, fontes: Map<number, FonteCurta>): string {
  if (def.modo === "mes") return rotuloMes(v);
  if (def.modo === "nivel") return RELEVANCIA[Number(v)] ?? v;
  if (def.campo === "itens") return TIPO_ITEM[v] ?? v;
  if (def.campo === "fontes") return nomeFonte(fontes.get(Number(v)), Number(v));
  return v;
}
