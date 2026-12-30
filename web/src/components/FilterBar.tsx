import clsx from "clsx";
import { RotateCcw, SlidersHorizontal, X } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { type Filtros, porCampo, semCampo } from "@/lib/filtros";
import { aoBuscar, modoAoClicar, modoMarcado, modoPadrao, temOu } from "@/lib/modoBusca";
import { usePreferencia } from "@/lib/preferencias";
import { type Alvo, lerAlvoExplicito, lerHash } from "./IrParaItem";
import { detalheFonte, nomeFonte, useFontes } from "@/lib/fontes";
import { FontesSuspenso, corDaFonte, lerFontes } from "@/components/FontesChips";
import { CaixaBusca } from "@/components/CaixaBusca";
import FiltrosSalvos from "@/components/FiltrosSalvos";
import { abrirCombinado, BotaoCombinado } from "@/components/FiltroCombinado";
import { BotaoRosto, ReferenciasRosto } from "@/components/FiltroRosto";
import { frase, ROTULOS_FILTRO, useNomeFiltro } from "@/components/FiltrosAtivos";
import { useMeta } from "./Layout";
import { Secao } from "./FiltroCampos";
import { useSecoesFiltro } from "./SecoesFiltro";

const MODOS = [
  {
    v: "exata",
    rotulo: "Palavras",
    dica: 'Acha as palavras digitadas. Aceita "frase exata" e termo1 OU termo2.',
    placeholder: 'Buscar na transcrição — palavras, "frase exata", termo1 OU termo2',
  },
  {
    v: "semantica",
    rotulo: "Significado",
    dica: "Acha falas com o mesmo sentido, mesmo com outras palavras ou gírias.",
    placeholder: "Descreva o que procura — ex.: dinheiro em espécie guardado, carro em nome de outra pessoa",
  },
  {
    v: "hibrida",
    rotulo: "Híbrida",
    dica: "Junta as duas: primeiro o que tem as palavras e o mesmo sentido.",
    placeholder: "Palavras-chave separadas por OU — ex.: arma OU pistola OU munição",
  },
] as const;

/** Fontes escolhidas mostradas pelo nome nos filtros ativos; o resto vira "+N", que abre o seletor. */
const FONTES_A_VISTA = 3;

export default function FilterBar({
  filtros,
  set,
  limpar,
  busca = true,
  irParaItem,
  modoInicial = false,
  children,
}: {
  filtros: Filtros;
  set: (p: Partial<Filtros>) => void;
  limpar: () => void;
  busca?: boolean;
  /** Com ele, "#12345" ou "anexo 678" + Enter na busca abre o item em vez de buscar o texto. */
  irParaItem?: (alvo: Alvo) => Promise<boolean>;
  /** A busca nova começa no modo escolhido em Personalizar (Explorador e Análise; Painel e Rede contam por palavras). */
  modoInicial?: boolean;
  children?: React.ReactNode;
}) {
  const { data: meta } = useMeta();
  const { lista: fontes, varias: variasFontes } = useFontes();
  const [q, setQ] = useState(filtros.q ?? "");
  const [aberto, setAberto] = useState(false);
  // O painel fica numa área que não rola (a lista abaixo tem rolagem própria): limita a altura dele ao que cabe na
  // tela, deixando um pedaço da lista à vista, e ele rola por dentro.
  const painel = useRef<HTMLDivElement>(null);
  const [alturaPainel, setAlturaPainel] = useState<number>();
  useLayoutEffect(() => {
    if (!aberto) return;
    const medir = () => {
      const topo = painel.current?.getBoundingClientRect().top ?? 0;
      setAlturaPainel(Math.max(300, window.innerHeight - topo - 100));
    };
    medir();
    window.addEventListener("resize", medir);
    return () => window.removeEventListener("resize", medir);
  }, [aberto]);
  useEffect(() => setQ(filtros.q ?? ""), [filtros.q]);
  const [preferido] = usePreferencia("listas.busca.modo");
  const padrao = modoPadrao(modoInicial, meta?.busca_significado, preferido);
  // Numa referência porque a espera abaixo dispara depois: um botão de modo clicado nesse meio tempo tem que valer.
  const gravarQ = useRef((_: string) => {});
  gravarQ.current = (v) => {
    if (v === (filtros.q ?? "")) return;
    // Nas listas de itens, um hash colado vira filtro (chip "Hash"), somado aos demais, em vez de texto buscado.
    const hash = irParaItem ? lerHash(v) : null;
    if (!hash) return set(aoBuscar(filtros, v, padrao));
    setQ("");
    set({ sha256: hash, q: undefined });
  };
  useEffect(() => {
    if (irParaItem && lerAlvoExplicito(q)) return; // espera o Enter
    const t = setTimeout(() => gravarQ.current(q), 350);
    return () => clearTimeout(t);
    // Só o texto digitado reinicia a espera: filtros.q e set mudam a cada filtro aplicado.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q]);

  const nomeValor = useNomeFiltro();
  const marcado = modoMarcado(filtros, padrao);
  const modo = MODOS.find((m) => m.v === marcado) ?? MODOS[0];
  const dicaOu = busca && modoInicial && modo.v === "hibrida" && !!q.trim() && !temOu(q) && !(irParaItem && (lerAlvoExplicito(q) || lerHash(q)));
  const opcoesFonte = [...fontes].sort((a, b) => a.id - b.id).map((f) => ({ id: f.id, nome: nomeFonte(f, f.id), detalhe: detalheFonte(f) }));
  const idsFonte = lerFontes(filtros.fontes ?? null);
  const setFontes = (ids: number[]) => set({ fontes: ids.length ? ids.join(",") : undefined });
  const [listaFontes, setListaFontes] = useState(false);
  // Cada fonte escolhida vira um filtro ativo próprio, na cor dela; a deixada fora do caso (vinda de Fontes, "ver os
  // itens") não está no seletor e mantém o filtro "Fontes" comum.
  const fontesUmaAUma = variasFontes && idsFonte.every((id) => opcoesFonte.some((f) => f.id === id));
  const escolhidas = fontesUmaAUma ? opcoesFonte.filter((f) => idsFonte.includes(f.id)) : [];
  const chips = porCampo(
    (Object.keys(ROTULOS_FILTRO) as (keyof Filtros)[]).filter((k) => filtros[k] && (k !== "q" || !busca) && (k !== "fontes" || !fontesUmaAUma)),
  );

  const secoes = useSecoesFiltro(filtros, set, aberto, true);
  const noPainel = new Set(secoes.flatMap((sec) => sec.chaves));
  const ativosPainel = chips.filter((k) => noPainel.has(k)).length;

  return (
    <div className="k-fb border-b border-border px-6 py-3" data-aberto={aberto}>
      <div className="flex flex-wrap items-center gap-2">
        {busca && (
          <div className="k-fb-busca relative min-w-72 flex-1">
            <CaixaBusca
              valor={q}
              onValor={(v, agora) => {
                setQ(v);
                if (agora) gravarQ.current(v);
              }}
              onEnter={async () => {
                const alvo = irParaItem ? lerAlvoExplicito(q) : null;
                if (alvo && (await irParaItem!(alvo))) {
                  setQ(filtros.q ?? "");
                  return true;
                }
                return false;
              }}
              placeholder={modo.placeholder}
              title={irParaItem ? 'Para abrir um item pelo número: "#12345" ou "anexo 678" e Enter. Para achar um arquivo: cole o MD5 ou o SHA-256' : undefined}
            />
          </div>
        )}
        {busca && (
          <div className="flex rounded-lg border border-border p-0.5" role="radiogroup" aria-label="Modo da busca">
            {MODOS.map((m) => (
              <button
                key={m.v}
                role="radio"
                aria-checked={modo.v === m.v}
                title={m.dica}
                onClick={() => set({ modo: modoAoClicar(m.v, padrao) })}
                className={clsx(
                  "rounded-md px-2.5 py-1 text-xs transition",
                  modo.v === m.v ? "bg-accent-soft font-medium text-accent" : "text-muted hover:text-text",
                )}
              >
                {m.rotulo}
              </button>
            ))}
          </div>
        )}
        {/* Várias fontes: escolher uma ou várias, no lugar da conta (uma faixa de etiquetas tomava 2 linhas com 12) */}
        {variasFontes ? (
          <FontesSuspenso embutido fontes={opcoesFonte} valor={idsFonte} onChange={setFontes} aberto={listaFontes} onAberto={setListaFontes} />
        ) : (
          <select
            className="k-fb-extra input"
            value={filtros.contas ?? ""}
            onChange={(e) => set({ contas: e.target.value || undefined })}
            title="Conta (backup)"
          >
            <option value="">Todas as contas</option>
            {meta?.contas.map((c) => (
              <option key={c.id} value={c.id}>
                {c.rotulo || c.telefone}
              </option>
            ))}
          </select>
        )}
        <input className="k-fb-extra input w-36" type="date" value={filtros.de ?? ""} onChange={(e) => set({ de: e.target.value })} title="De" />
        <input className="k-fb-extra input w-36" type="date" value={filtros.ate ?? ""} onChange={(e) => set({ ate: e.target.value })} title="Até" />
        <button className={clsx("btn", aberto && "border-accent text-accent")} onClick={() => setAberto((a) => !a)}>
          <SlidersHorizontal className="size-4" /> Filtros
          {ativosPainel > 0 && <span className="rounded-full bg-accent px-1.5 text-[0.6875rem] font-semibold leading-4 text-surface">{ativosPainel}</span>}
        </button>
        <FiltrosSalvos filtros={filtros} set={set} />
        <BotaoCombinado filtros={filtros} set={set} />
        <BotaoRosto />
        {children}
      </div>
      {dicaOu && (
        <p className="mt-1.5 text-xs text-faint">
          Dica: separe as palavras-chave por OU e inclua as gírias do caso — ex.: arma OU pistola OU munição. Para ver todas as ocorrências, ordenar ou
          selecionar tudo, use Palavras.
        </p>
      )}
      {aberto && (
        <div ref={painel} className="fade-in mt-3 overflow-y-auto overscroll-contain" style={{ maxHeight: alturaPainel }}>
          <div className="-mb-3 gap-3 md:columns-2 xl:columns-3">
            {secoes.map((sec) => (
              <Secao
                key={sec.titulo}
                titulo={sec.titulo}
                ativos={sec.chaves.filter((k) => filtros[k]).length}
                onLimpar={() => set(Object.fromEntries(sec.chaves.map((k) => [k, undefined])))}
              >
                {sec.campos}
              </Secao>
            ))}
          </div>
        </div>
      )}

      {(chips.length > 0 || escolhidas.length > 0) && (
        <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
          {escolhidas.slice(0, FONTES_A_VISTA).map((f) => (
            <span key={f.id} className="chip min-w-0 max-w-64 text-text" title={f.nome} style={{ borderColor: corDaFonte(opcoesFonte, f.id) }}>
              <span className="size-2 shrink-0 rounded-full" style={{ background: corDaFonte(opcoesFonte, f.id) }} />
              <span className="truncate">{f.nome}</span>
              <button onClick={() => setFontes(idsFonte.filter((x) => x !== f.id))} className="text-faint hover:text-danger" aria-label={`Tirar ${f.nome}`}>
                <X className="size-3" />
              </button>
            </span>
          ))}
          {escolhidas.length > FONTES_A_VISTA && (
            <button type="button" className="chip hover:text-text" onClick={() => setListaFontes(true)} title="Ver todas as fontes escolhidas">
              +{escolhidas.length - FONTES_A_VISTA}
            </button>
          )}
          {chips.map((k) => (
            <span key={k} className="chip text-text">
              <span className="text-faint">{ROTULOS_FILTRO[k]}:</span>{" "}
              {k === "combinado" ? (
                <button type="button" className="text-left hover:text-accent" onClick={abrirCombinado} title="Editar o filtro combinado">
                  {nomeValor(k, filtros[k]!)}
                </button>
              ) : k === "rostos" ? (
                <ReferenciasRosto filtros={filtros} />
              ) : (
                frase(nomeValor, k, filtros)
              )}
              <button onClick={() => set(semCampo(k))} className="text-faint hover:text-danger" aria-label={`Tirar o filtro ${ROTULOS_FILTRO[k]}`}>
                <X className="size-3" />
              </button>
            </span>
          ))}
          <button className="btn btn-ghost px-2 py-0.5 text-xs" onClick={limpar}>
            <RotateCcw className="size-3" /> Limpar
          </button>
        </div>
      )}
    </div>
  );
}
