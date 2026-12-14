import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { Check, Pencil, Save, Trash2, Workflow, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { api, ApiError } from "@/api/client";
import type { ContagemCombinado, FiltrosProntos } from "@/api/types";
import { frase, ROTULOS_FILTRO, useNomeFiltro } from "@/components/FiltrosAtivos";
import { FontesSuspenso, lerFontes } from "@/components/FontesChips";
import { Modal, Segmentado } from "@/components/ui";
import { useCaso } from "@/lib/caso";
import {
  type Bloco,
  blocoDe,
  blocos,
  type Caminho,
  combinadoParaTexto,
  combinadosDoCaso,
  contarBlocos,
  descrever,
  ehBloco,
  type Grupo,
  juntar,
  lerCombinado,
  limparVazios,
  MAX_BLOCOS,
  MAX_NIVEIS,
  mesmoCombinado,
  negar,
  textoCombinado,
  tirar,
  trocar,
} from "@/lib/combinado";
import { type Filtros, filtrosParaQuery, porCampo, salvosDoCaso } from "@/lib/filtros";
import { detalheFonte, nomeFonte, useFontes } from "@/lib/fontes";
import { num } from "@/lib/format";
import { travada, usePreferencia } from "@/lib/preferencias";
import { Secao } from "./FiltroCampos";
import { useSecoesFiltro } from "./SecoesFiltro";

// Filtro combinado (como o do IPED): blocos de filtros juntados com E/OU/NÃO. O botão fica na barra de filtros
// (Explorador, Análise…); o combo "Filtro" da Análise, o chip e o painel Filtros abrem a mesma janela.

const EVENTO = "kinsight:combinado";

/** Abre o editor do filtro combinado da barra de filtros da página. */
export const abrirCombinado = () => window.dispatchEvent(new Event(EVENTO));

/** Botão "Combinar" da barra de filtros e a janela do editor. */
export function BotaoCombinado({ filtros, set }: { filtros: Filtros; set: (p: Partial<Filtros>) => void }) {
  const [aberto, setAberto] = useState(false);
  useEffect(() => {
    const abrir = () => setAberto(true);
    window.addEventListener(EVENTO, abrir);
    return () => window.removeEventListener(EVENTO, abrir);
  }, []);
  return (
    <>
      <button
        type="button"
        className={clsx("btn", filtros.combinado && "border-danger text-danger")}
        onClick={() => setAberto(true)}
        title="Filtro combinado: juntar filtros com E, OU e NÃO"
      >
        <Workflow className="size-4" />
        <span className="k-so-pc">Combinar</span>
      </button>
      {aberto && <EditorCombinado filtros={filtros} set={set} onClose={() => setAberto(false)} />}
    </>
  );
}

const VAZIO: Grupo = { o: "e", i: [] };

function EditorCombinado({ filtros, set, onClose }: { filtros: Filtros; set: (p: Partial<Filtros>) => void; onClose: () => void }) {
  const { caso } = useCaso();
  const nomeFiltro = useNomeFiltro();
  const [g, setG] = useState<Grupo>(() => lerCombinado(filtros.combinado) ?? VAZIO);
  // Bloco em edição: no caminho (troca o bloco) ou novo no grupo do caminho.
  const [editando, setEditando] = useState<{ cam: Caminho; novo: boolean; f: Filtros } | null>(null);
  const [nome, setNome] = useState("");
  const [salvosC, setSalvosC] = usePreferencia("filtros.combinados");
  const [salvos] = usePreferencia("filtros.salvos");
  const prontos = useQuery({
    queryKey: ["audios", "filtros-prontos"],
    queryFn: () => api.get<FiltrosProntos>("/audios/filtros-prontos"),
    staleTime: 60_000,
  }).data?.filtros;

  const limpo = limparVazios(g);
  const n = contarBlocos(g);
  const texto = n ? textoCombinado(limpo) : "";
  // A barra sem o combinado (ele é o que está sendo editado) e sem a busca por significado (não entra na contagem).
  const barra: Filtros = { ...filtros, combinado: undefined, modo: undefined, q: filtros.modo && filtros.modo !== "exata" ? undefined : filtros.q };
  const [atraso, setAtraso] = useState(texto);
  useEffect(() => {
    const t = setTimeout(() => setAtraso(texto), 300);
    return () => clearTimeout(t);
  }, [texto]);
  const contagem = useQuery({
    queryKey: ["audios", "combinado", filtrosParaQuery({ ...barra, combinado: atraso })],
    queryFn: () => api.get<ContagemCombinado>(`/audios/combinado${filtrosParaQuery({ ...barra, combinado: atraso })}`),
    enabled: !!atraso,
    staleTime: 30_000,
    retry: false,
  });
  const nBloco = useMemo(() => {
    const m = new Map<Bloco, number>();
    if (contagem.data && atraso === texto) blocos(limpo).forEach((b, i) => m.set(b, contagem.data.blocos[i]));
    return m;
  }, [contagem.data, atraso, texto, limpo]);
  // Com nome (pronto, salvo), só os valores ao lado dele; sem nome, cada filtro com o seu rótulo ("Apagado no aparelho sim").
  const nomeBloco = (b: Bloco) =>
    porCampo(Object.keys(b.f) as (keyof Filtros)[])
      .map((k) => (b.r ? "" : `${ROTULOS_FILTRO[k] ?? k} `) + frase(nomeFiltro, k, b.f as Filtros))
      .join(" · ");
  const salvosDoCasoC = combinadosDoCaso(salvosC, caso?.slug);
  const preso = travada("filtros.combinados");

  const aplicar = () => {
    set({ combinado: texto || undefined });
    onClose();
  };
  const salvar = () => {
    const t = combinadoParaTexto(nome, limpo, caso?.slug ?? "");
    if (!t) return;
    const [alcance, novo] = t.split("|");
    setSalvosC([...salvosC.filter((x) => !x.startsWith(`${alcance}|${novo}|`)), t].slice(-50));
    setNome("");
  };

  const adicionar = (cam: Caminho, valor: string) => {
    if (valor === "condicao") return setEditando({ cam, novo: true, f: {} });
    let b: Bloco | null = null;
    if (valor === "barra") b = blocoDe(filtros);
    else if (valor.startsWith("p:")) {
      const p = prontos?.find((x) => x.id === valor.slice(2));
      if (p) b = { f: p.filtros, r: p.nome };
    } else if (valor.startsWith("s:")) {
      const s = salvosDoCaso(salvos, caso?.slug).find((x) => x.texto === valor.slice(2));
      if (s) b = blocoDe(s.filtros, s.nome);
    } else if (valor === "grupo") return setG(juntar(g, cam, { o: g.o === "e" ? "ou" : "e", i: [] }));
    if (b) setG(juntar(g, cam, b));
  };

  if (editando)
    return (
      <Modal titulo={editando.novo ? "Condição nova" : "Editar condição"} onClose={() => setEditando(null)} largura="max-w-5xl">
        <EditorCondicao
          inicial={editando.f}
          onCancelar={() => setEditando(null)}
          onPronto={(f) => {
            const b = blocoDe(f);
            if (b) setG(editando.novo ? juntar(g, editando.cam, b) : trocar(g, editando.cam, (x) => ({ ...b, ...(x.n ? { n: 1 as const } : {}) })));
            setEditando(null);
          }}
        />
      </Modal>
    );

  const opcoesAdicionar = (cam: Caminho, nivel: number) => (
    <select
      className="input w-auto py-1 text-xs"
      value=""
      disabled={n >= MAX_BLOCOS}
      title={n >= MAX_BLOCOS ? `No máximo ${MAX_BLOCOS} blocos` : "Pôr um bloco neste grupo"}
      aria-label="Adicionar"
      onChange={(e) => adicionar(cam, e.target.value)}
    >
      <option value="">+ Adicionar…</option>
      <option value="condicao">Condição (escolher filtros)…</option>
      {blocoDe(filtros) && <option value="barra">Os filtros da barra agora</option>}
      {nivel < MAX_NIVEIS && <option value="grupo">Grupo dentro deste</option>}
      {!!prontos?.some((p) => p.n > 0) && (
        <optgroup label="Prontos">
          {prontos
            .filter((p) => p.n > 0)
            .map((p) => (
              <option key={p.id} value={`p:${p.id}`} title={p.dica}>
                {p.nome} ({num(p.n)})
              </option>
            ))}
        </optgroup>
      )}
      {salvosDoCaso(salvos, caso?.slug).filter((s) => blocoDe(s.filtros)).length > 0 && (
        <optgroup label="Salvos">
          {salvosDoCaso(salvos, caso?.slug)
            .filter((s) => blocoDe(s.filtros))
            .map((s) => (
              <option key={s.texto} value={`s:${s.texto}`}>
                {s.nome}
              </option>
            ))}
        </optgroup>
      )}
    </select>
  );

  const botaoNao = (ativo: boolean | undefined, cam: Caminho) => (
    <button
      type="button"
      className={clsx(
        "rounded px-1.5 py-0.5 text-[0.6875rem] font-semibold",
        ativo ? "bg-danger text-white" : "border border-border text-faint hover:text-text",
      )}
      onClick={() => setG(negar(g, cam))}
      aria-pressed={!!ativo}
      title={ativo ? "Tirar o NÃO" : "NÃO: o contrário (os itens que não atendem)"}
    >
      NÃO
    </button>
  );

  const desenhar = (no: Grupo, cam: Caminho, nivel: number): React.ReactNode => (
    <div className={clsx("flex flex-col gap-1.5", nivel > 1 && "rounded-lg border border-border bg-surface-2/40 p-2")}>
      <div className="flex flex-wrap items-center gap-2">
        {botaoNao(no.n === 1, cam)}
        <Segmentado
          valor={no.o}
          opcoes={[
            { valor: "e", rotulo: "Todos de (E)" },
            { valor: "ou", rotulo: "Qualquer de (OU)" },
          ]}
          onChange={(o) => setG(trocar(g, cam, (x) => ({ ...(x as Grupo), o })))}
        />
        <span className="flex-1" />
        {opcoesAdicionar(cam, nivel)}
        {nivel > 1 && (
          <button type="button" className="rounded p-1 text-faint hover:text-danger" onClick={() => setG(tirar(g, cam))} title="Tirar este grupo">
            <Trash2 className="size-3.5" />
          </button>
        )}
      </div>
      {no.i.length === 0 && <p className="px-1 text-xs text-faint">Vazio: adicione condições, filtros prontos ou salvos.</p>}
      <ul className="flex flex-col gap-1">
        {no.i.map((x, k) => {
          const c = [...cam, k];
          return (
            <li key={k} className="flex flex-col">
              {k > 0 && <span className="px-1 text-[0.6875rem] font-semibold text-accent">{no.o === "e" ? "E" : "OU"}</span>}
              {ehBloco(x) ? (
                <div className="group flex items-center gap-2 rounded-lg border border-border bg-surface px-2 py-1.5">
                  {botaoNao(x.n === 1, c)}
                  <span className="min-w-0 flex-1 text-[0.8125rem]">
                    {x.r && <span className="font-medium">{x.r}</span>}
                    <span className={clsx("break-words", x.r ? "ml-1.5 text-xs text-faint" : "")}>{nomeBloco(x)}</span>
                  </span>
                  {nBloco.has(x) && <span className="shrink-0 text-xs tabular-nums text-faint">{num(nBloco.get(x)!)}</span>}
                  <button
                    type="button"
                    className="rounded p-1 text-faint hover:text-text"
                    onClick={() => setEditando({ cam: c, novo: false, f: x.f })}
                    title="Editar os filtros deste bloco"
                  >
                    <Pencil className="size-3.5" />
                  </button>
                  <button type="button" className="rounded p-1 text-faint hover:text-danger" onClick={() => setG(tirar(g, c))} title="Tirar este bloco">
                    <X className="size-3.5" />
                  </button>
                </div>
              ) : (
                desenhar(x, c, nivel + 1)
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );

  const erro = contagem.error instanceof ApiError ? contagem.error.message : contagem.error ? String(contagem.error) : null;
  const barraTem = !!blocoDe(barra);

  return (
    <Modal titulo="Filtro combinado" onClose={onClose} largura="max-w-3xl">
      <div className="flex flex-col gap-3">
        <p className="text-xs text-muted">
          Junte filtros com <b>E</b> (todos), <b>OU</b> (qualquer um) e <b>NÃO</b> (o contrário). Cada bloco é uma cópia dos filtros no momento em que entrou. O
          resultado vale junto com os demais filtros da barra.
        </p>
        {salvosDoCasoC.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-xs text-faint">Salvos:</span>
            {salvosDoCasoC.map((s) => (
              <span key={s.texto} className={clsx("chip text-text", mesmoCombinado(s.combinado, texto) && "border-accent text-accent")}>
                <button type="button" onClick={() => setG(lerCombinado(s.combinado) ?? VAZIO)} title="Abrir este combinado no editor">
                  {s.nome}
                </button>
                {!preso && (
                  <button
                    type="button"
                    className="text-faint hover:text-danger"
                    onClick={() => setSalvosC(salvosC.filter((x) => x !== s.texto))}
                    aria-label={`Apagar ${s.nome}`}
                    title="Apagar este combinado salvo"
                  >
                    <X className="size-3" />
                  </button>
                )}
              </span>
            ))}
          </div>
        )}
        <div className="max-h-[55vh] overflow-y-auto overscroll-contain">{desenhar(g, [], 1)}</div>
        {n > 0 && (
          <div className="rounded-lg bg-surface-2 px-3 py-2 text-[0.8125rem]">
            <div className="break-words font-medium">{descrever(limpo, nomeBloco)}</div>
            <div className="mt-1 text-xs text-muted">
              {erro ? (
                <span className="text-danger">{erro}</span>
              ) : contagem.data && atraso === texto ? (
                <>
                  <b className="tabular-nums text-text">{num(contagem.data.total)}</b> itens
                  {barraTem && <> com os filtros da barra · {num(contagem.data.sem_barra)} só com o combinado</>}
                </>
              ) : (
                "Contando…"
              )}
            </div>
          </div>
        )}
        <div className="flex flex-wrap items-center gap-2 border-t border-border pt-3">
          {!preso && (
            <form
              className="flex min-w-0 flex-1 gap-1.5"
              onSubmit={(e) => {
                e.preventDefault();
                salvar();
              }}
            >
              <input
                className="input min-w-0 flex-1 py-1 text-sm"
                placeholder={n ? "Nome para salvar este combinado" : "Monte o combinado para salvar"}
                disabled={!n}
                maxLength={60}
                value={nome}
                onChange={(e) => setNome(e.target.value)}
                aria-label="Nome do combinado"
              />
              <button type="submit" className="btn px-2 py-1 text-xs" disabled={!n || !nome.trim()} title="Salvar com nome (só para você, neste caso)">
                <Save className="size-3.5" /> Salvar
              </button>
            </form>
          )}
          <span className="flex-1" />
          {filtros.combinado && (
            <button
              type="button"
              className="btn btn-ghost text-xs"
              onClick={() => {
                set({ combinado: undefined });
                onClose();
              }}
            >
              Tirar o combinado
            </button>
          )}
          <button type="button" className="btn btn-primary" onClick={aplicar} disabled={!n || !!erro}>
            <Check className="size-4" /> Aplicar
          </button>
        </div>
      </div>
    </Modal>
  );
}

/** Os mesmos campos da barra de filtros (busca, período, fontes e o painel Filtros), para um bloco. */
function EditorCondicao({ inicial, onCancelar, onPronto }: { inicial: Filtros; onCancelar: () => void; onPronto: (f: Filtros) => void }) {
  const [f, setF] = useState<Filtros>(inicial);
  const set = (p: Partial<Filtros>) =>
    setF((a) => {
      const n: Filtros = { ...a };
      for (const [k, v] of Object.entries(p)) {
        if (v === undefined || v === null || v === "") delete n[k as keyof Filtros];
        else n[k as keyof Filtros] = String(v);
      }
      return n;
    });
  const secoes = useSecoesFiltro(f, set, true);
  const { lista: fontes, varias } = useFontes();
  const vazio = !blocoDe(f);
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <input
          className="input min-w-60 flex-1"
          placeholder='Palavras no texto — "frase exata", termo1 OU termo2'
          value={f.q ?? ""}
          onChange={(e) => set({ q: e.target.value })}
          aria-label="Busca"
        />
        {varias && (
          <FontesSuspenso
            embutido
            fontes={[...fontes].sort((a, b) => a.id - b.id).map((x) => ({ id: x.id, nome: nomeFonte(x, x.id), detalhe: detalheFonte(x) }))}
            valor={lerFontes(f.fontes ?? null)}
            onChange={(ids) => set({ fontes: ids.length ? ids.join(",") : undefined })}
          />
        )}
        <input className="input w-36" type="date" value={f.de ?? ""} onChange={(e) => set({ de: e.target.value })} title="De" aria-label="De" />
        <input className="input w-36" type="date" value={f.ate ?? ""} onChange={(e) => set({ ate: e.target.value })} title="Até" aria-label="Até" />
      </div>
      <div className="max-h-[55vh] overflow-y-auto overscroll-contain">
        <div className="-mb-3 gap-3 md:columns-2 xl:columns-3">
          {secoes.map((sec) => (
            <Secao
              key={sec.titulo}
              titulo={sec.titulo}
              ativos={sec.chaves.filter((k) => f[k]).length}
              onLimpar={() => set(Object.fromEntries(sec.chaves.map((k) => [k, undefined])))}
            >
              {sec.campos}
            </Secao>
          ))}
        </div>
      </div>
      <div className="flex items-center justify-end gap-2 border-t border-border pt-3">
        {vazio && <span className="mr-auto text-xs text-faint">Escolha ao menos um filtro.</span>}
        <button type="button" className="btn btn-ghost" onClick={onCancelar}>
          Voltar
        </button>
        <button type="button" className="btn btn-primary" disabled={vazio} onClick={() => onPronto(f)}>
          Pôr na expressão
        </button>
      </div>
    </div>
  );
}
