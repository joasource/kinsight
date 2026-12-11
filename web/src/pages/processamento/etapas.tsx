import clsx from "clsx";
import { Check, ChevronDown, ChevronUp, MoreHorizontal, Play, RotateCcw, Wand2 } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Barra } from "@/components/Tarefas";
import { num } from "@/lib/format";
import { type Escopo, type Etapas, useLancar } from "./comum";
import { type Inclusoes, paramsInclusoes } from "./Inclusoes";

/** As etapas que o lançador da Central põe na fila, na ordem da Sequência (a da fila no servidor). */
export type Etapa =
  | "transcricao"
  | "texto_imagens"
  | "texto_documentos"
  | "fala_videos"
  | "descricao"
  | "classificacao"
  | "rostos"
  | "vozes"
  | "identificadores"
  | "busca"
  | "sintese";

/** As que o Explorador sabe filtrar por "pendente" (itens que faltam numa etapa de itens). */
export type EtapaItens = "transcricao" | "texto_imagens" | "texto_documentos" | "fala_videos" | "descricao" | "classificacao";

/** Uma ação do menu ⋯ do cartão (Refazer tudo, Versões, importar…): o que não é o caminho principal da etapa. */
export type ItemMenu = { rotulo: string; onClick: () => void; dica?: string; aviso?: boolean };

/** Menu ⋯ de um cartão; fecha ao clicar fora, com Esc ou ao escolher. Sem itens, não aparece. */
export function MenuCartao({ titulo, itens }: { titulo: string; itens: (ItemMenu | null | false | undefined)[] }) {
  const [aberto, setAberto] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!aberto) return;
    const fora = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setAberto(false);
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setAberto(false);
    document.addEventListener("mousedown", fora);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", fora);
      document.removeEventListener("keydown", esc);
    };
  }, [aberto]);
  const lista = itens.filter((i): i is ItemMenu => !!i);
  if (!lista.length) return null;
  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        className="btn btn-ghost px-1.5 py-1"
        aria-label={`Mais ações: ${titulo}`}
        aria-haspopup="menu"
        aria-expanded={aberto}
        onClick={() => setAberto((a) => !a)}
      >
        <MoreHorizontal className="size-4" />
      </button>
      {aberto && (
        <ul className="fade-in absolute right-0 top-full z-30 mt-1 w-64 rounded-xl border border-border bg-surface p-1 text-sm shadow-xl" role="menu">
          {lista.map((i) => (
            <li key={i.rotulo}>
              <button
                role="menuitem"
                title={i.dica}
                className={clsx("w-full rounded-lg px-2 py-1.5 text-left hover:bg-surface-2", i.aviso && "text-warn")}
                onClick={() => {
                  setAberto(false);
                  i.onClick();
                }}
              >
                {i.rotulo}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function Etapa({
  n,
  id,
  titulo,
  icone,
  descricao,
  feito,
  total,
  children,
  acoes,
  porFonte,
  acoesAbaixo = false,
  menu = [],
  alerta = false,
  aberto: abertoFora,
  onAberto,
  andamento,
}: {
  /** Sem número: tarefa de manutenção, fora da ordem das etapas. */
  n?: number | string;
  /** Âncora da trilha do topo. */
  id?: string;
  titulo: string;
  icone: ReactNode;
  descricao: ReactNode;
  feito: number;
  total: number;
  children?: ReactNode;
  acoes?: ReactNode;
  porFonte?: ReactNode;
  /** Muitos botões: numa linha própria, abaixo do texto (ao lado, espremeriam o título). */
  acoesAbaixo?: boolean;
  menu?: (ItemMenu | null | false | undefined)[];
  /** Algo a olhar mesmo com tudo feito (erros, versão não adotada, índice a refazer): o cartão não recolhe. */
  alerta?: boolean;
  /** Aberto ou recolhido, quando quem usa controla (a trilha abre o cartão ao levar até ele). */
  aberto?: boolean;
  onAberto?: (v: boolean) => void;
  /** A tarefa que roda nesta etapa e a última execução, abaixo do que o cartão conta. */
  andamento?: ReactNode;
}) {
  const completo = total > 0 && feito >= total;
  // Concluído (ou sem nada a fazer) e sem alerta: recolhido numa linha, até o analista abrir.
  const recolhivel = (completo || total === 0) && !alerta;
  const [abertoDentro, setAbertoDentro] = useState<boolean | undefined>(undefined);
  const aberto = !recolhivel || (abertoFora ?? abertoDentro ?? false);
  const alternar = (v: boolean) => (onAberto ? onAberto(v) : setAbertoDentro(v));
  const numero = (
    <div
      className={clsx(
        "flex size-8 shrink-0 items-center justify-center rounded-full border text-sm font-semibold",
        completo ? "border-ok/50 text-ok" : "border-border text-muted",
      )}
    >
      {completo ? <Check className="size-4" /> : (n ?? <span className="size-1.5 rounded-full bg-current" />)}
    </div>
  );
  const mais = <MenuCartao titulo={titulo} itens={menu} />;
  if (!aberto)
    return (
      <section id={id} className="card flex items-center gap-2 px-4 py-2">
        <button
          type="button"
          className="flex min-w-0 flex-1 items-center gap-3 text-left"
          aria-expanded={false}
          title="Abrir o cartão"
          onClick={() => alternar(true)}
        >
          {numero}
          <span className="flex min-w-0 items-center gap-1.5 font-medium [&>svg]:size-4 [&>svg]:shrink-0 [&>svg]:text-faint">
            {icone}
            <span className="truncate">{titulo}</span>
          </span>
          <span className="ml-auto shrink-0 text-xs tabular-nums text-muted">{total ? `${num(feito)} de ${num(total)}` : "nada a fazer"}</span>
          <ChevronDown className="size-4 shrink-0 text-faint" />
        </button>
        {mais}
      </section>
    );
  return (
    <section id={id} className="card p-4">
      <div className="flex flex-wrap items-start gap-3">
        {numero}
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5 font-medium [&>svg]:size-4 [&>svg]:text-faint">
            {icone}
            {titulo}
          </div>
          <p className="mt-0.5 text-xs text-muted">{descricao}</p>
          <div className="mt-2.5 flex items-center gap-2">
            <div className="max-w-xs flex-1">
              <Barra feito={feito} total={total || 1} />
            </div>
            <span className="text-xs tabular-nums text-muted">{total ? `${num(feito)} de ${num(total)}` : "nada a fazer"}</span>
          </div>
          {children && <div className="mt-2.5 flex flex-wrap items-center gap-1.5 text-xs">{children}</div>}
          {andamento}
        </div>
        {acoes && !acoesAbaixo && <div className="flex flex-wrap items-center gap-2">{acoes}</div>}
        <div className="flex items-center gap-1">
          {mais}
          {recolhivel && (
            <button type="button" className="btn btn-ghost px-1.5 py-1" aria-expanded title="Recolher o cartão" onClick={() => alternar(false)}>
              <ChevronUp className="size-4" />
            </button>
          )}
        </div>
      </div>
      {acoes && acoesAbaixo && <div className="mt-3 flex flex-wrap items-center gap-2 sm:pl-11">{acoes}</div>}
      {/* Na largura toda do cartão (os botões da etapa não estreitam as linhas), alinhado ao título. */}
      {porFonte && <div className="sm:pl-11">{porFonte}</div>}
    </section>
  );
}

// A ordem das chaves é a da lista e a da fila: rostos e vozes leem o arquivo; identificadores e busca, o texto que
// as etapas 1 a 3 produzem; a síntese, a classificação.
const ROTULO_SEQ: Record<Etapa, string> = {
  transcricao: "Transcrever os áudios sem texto",
  texto_imagens: "Ler o texto das imagens (OCR)",
  texto_documentos: "Ler o texto dos documentos (PDF)",
  fala_videos: "Transcrever a fala dos vídeos",
  descricao: "Descrever imagens e vídeos com IA (lento)",
  classificacao: "Classificar o que falta e o desatualizado",
  rostos: "Examinar os rostos das imagens, vídeos e fotos de perfil",
  vozes: "Calcular a impressão de voz dos áudios",
  identificadores: "Ler os identificadores citados (regras, rápido)",
  busca: "Indexar a busca por significado",
  sintese: "Redigir os dossiês pendentes e desatualizados",
};

const ROTULO_REFAZER: Record<Etapa, string> = {
  transcricao: "Transcrever de novo todos os áudios",
  texto_imagens: "Ler de novo o texto das imagens (OCR)",
  texto_documentos: "Ler de novo o texto dos documentos (PDF)",
  fala_videos: "Transcrever de novo a fala dos vídeos",
  descricao: "Descrever de novo imagens e vídeos com IA (lento)",
  classificacao: "Classificar tudo de novo (análise completa)",
  rostos: "Examinar de novo os rostos que deram erro",
  vozes: "Calcular de novo a impressão de voz dos áudios",
  identificadores: "Ler de novo os identificadores de todos os itens",
  busca: "Indexar de novo a busca por significado",
  sintese: "Redigir de novo todos os dossiês",
};

/** Rodam como tarefa própria, no caso todo ou por fonte (não numa conversa). */
export const ETAPAS_TAREFA: Etapa[] = ["rostos", "vozes", "identificadores", "busca"];

/** Marcadas de início: as que só completam o que falta sem pesar (rostos, vozes e busca usam a GPU por horas). */
const MARCADAS: Etapa[] = ["transcricao", "texto_imagens", "texto_documentos", "fala_videos", "classificacao", "identificadores"];

export const REFAZER = "border-warn/50 text-warn hover:bg-warn/10";

/** Quantos itens (ou conversas, na síntese) "refazer tudo" processa em cada etapa. Busca, vozes, rostos e
 * identificadores não vêm numa conversa (rodam no caso todo ou por fonte). */
export function elegiveis(s: Etapas): Record<Etapa, number> {
  return {
    transcricao: s.transcricao.elegiveis,
    texto_imagens: s.texto_imagens.elegiveis,
    texto_documentos: s.texto_documentos.elegiveis,
    fala_videos: s.fala_videos.elegiveis,
    descricao: s.descricao.elegiveis,
    classificacao: s.classificacao.classificaveis,
    // nos rostos, refazer examina de novo os que deram erro (e os que faltam, junto)
    rostos: (s.rostos?.erros ?? 0) + (s.rostos?.pendentes ?? 0),
    vozes: s.vozes?.com_arquivo ?? 0,
    identificadores: s.identificadores?.com_texto ?? 0,
    busca: s.busca?.com_transcricao ?? 0,
    sintese: s.sintese.conversas,
  };
}

/** O que falta em cada etapa (o número do botão e da Sequência). */
export function pendentesDe(s: Etapas): Record<Etapa, number> {
  return {
    transcricao: s.transcricao.pendentes,
    texto_imagens: s.texto_imagens.pendentes,
    texto_documentos: s.texto_documentos.pendentes,
    fala_videos: s.fala_videos.pendentes,
    descricao: s.descricao.pendentes,
    classificacao: s.classificacao.pendentes + s.classificacao.desatualizados,
    rostos: s.rostos?.pendentes ?? 0,
    vozes: s.vozes?.pendentes ?? 0,
    identificadores: s.identificadores?.pendentes ?? 0,
    // modelo ou parâmetros trocados: o índice todo é refeito
    busca: s.busca?.parametros_mudaram ? s.busca.com_transcricao : (s.busca?.pendentes ?? 0),
    sintese: s.sintese.pendentes + s.sintese.desatualizados,
  };
}

/** Completar tudo o que falta (ou refazer tudo), em sequência. */
export function Sequencia({ s, conversa, fontes = [], rotulo, inclusoes }: { s: Etapas; rotulo?: string; inclusoes?: Inclusoes } & Escopo) {
  const nasFontes = fontes.length > 1 ? "nestas fontes" : fontes.length ? "nesta fonte" : "";

  const lancar = useLancar();
  const [refazer, setRefazer] = useState(false);
  const pendentes = pendentesDe(s);
  const falta = refazer ? elegiveis(s) : pendentes;
  // Por fonte, a busca com o índice a refazer não roda (o servidor recusa): fica de fora da lista.
  if (fontes.length && s.busca?.parametros_mudaram) falta.busca = 0;
  const [marcadas, setMarcadas] = useState<Set<Etapa>>(new Set(MARCADAS));
  // Busca, vozes, rostos e identificadores não rodam numa conversa só.
  const lista = (Object.keys(ROTULO_SEQ) as Etapa[]).filter((e) => !conversa || !ETAPAS_TAREFA.includes(e));
  const escolhidas = lista.filter((e) => marcadas.has(e) && falta[e] > 0);
  const pendente = (Object.values(pendentes) as number[]).some((n) => n > 0);
  if (!pendente && !refazer)
    return (
      <div className="card flex flex-wrap items-center gap-2 p-4 text-sm text-ok">
        <Check className="size-4" /> Nada pendente {conversa ? "nesta conversa" : nasFontes || "no caso"}.
        <button className="btn btn-ghost ml-auto px-2 py-1 text-xs" onClick={() => setRefazer(true)}>
          <RotateCcw className="size-3.5" /> Refazer em sequência…
        </button>
      </div>
    );
  return (
    <section className="card border-accent/40 p-4">
      <div className="flex items-center gap-1.5 font-medium">
        <Wand2 className="size-4 text-accent" /> {refazer ? "Refazer tudo, em sequência" : "Completar o que falta, em sequência"}
        {rotulo && <span className="chip ml-1 max-w-[16rem] truncate font-normal">{rotulo}</span>}
      </div>
      <p className="mt-0.5 text-xs text-muted">
        {rotulo && `Só os itens de ${rotulo}. `}
        {refazer
          ? "Cada passo refaz todos os itens da etapa e o resultado novo substitui o anterior (o original da fonte e as correções e a revisão do analista ficam)."
          : "Cada passo só trata o que está pendente; o texto novo segue direto para a classificação."}{" "}
        Os modelos do Ollama saem da GPU antes do Whisper.
      </p>
      <div className="mt-3 grid gap-1.5 sm:grid-cols-2">
        {lista.map((e) => (
          <label key={e} className={clsx("flex items-center gap-2 text-sm", !falta[e] && "text-faint")}>
            <input
              type="checkbox"
              disabled={!falta[e]}
              checked={marcadas.has(e) && falta[e] > 0}
              onChange={(ev) => {
                const m = new Set(marcadas);
                if (ev.target.checked) m.add(e);
                else m.delete(e);
                setMarcadas(m);
              }}
            />
            {(refazer ? ROTULO_REFAZER : ROTULO_SEQ)[e]}
            <span className="text-xs text-faint">({falta[e] ? num(falta[e]) : "nada"})</span>
          </label>
        ))}
      </div>
      <label className="mt-3 flex items-start gap-2 text-sm">
        <input type="checkbox" className="mt-1" checked={refazer} onChange={(e) => setRefazer(e.target.checked)} />
        <span>
          Refazer o que já foi feito
          <span className="block text-xs text-muted">Sobrescreve: o resultado anterior não fica guardado.</span>
        </span>
      </label>
      <div className="mt-3">
        <button
          className={clsx("btn", refazer ? REFAZER : "btn-primary")}
          disabled={!escolhidas.length || lancar.isPending}
          onClick={() => lancar.mutate({ etapas: escolhidas, conversa, ...(fontes.length ? { fontes } : {}), refazer, ...paramsInclusoes(inclusoes) })}
        >
          {refazer ? <RotateCcw className="size-4" /> : <Play className="size-4" />} {refazer ? "Refazer" : "Executar"}{" "}
          {escolhidas.length > 1 ? `${escolhidas.length} etapas` : "a etapa"}
          {nasFontes && ` ${nasFontes}`}
        </button>
      </div>
    </section>
  );
}
