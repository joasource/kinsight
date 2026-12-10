import clsx from "clsx";
import { Check, Play, RotateCcw, Wand2 } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Barra } from "@/components/Tarefas";
import { num } from "@/lib/format";
import { type Escopo, type Etapas, useLancar } from "./comum";

/** As etapas que o lançador da Central põe na fila, na ordem da Sequência (a da fila no servidor). */
export type Etapa = "transcricao" | "midia" | "descricao" | "classificacao" | "rostos" | "vozes" | "identificadores" | "busca" | "sintese";

/** As que o Explorador sabe filtrar por "pendente" (itens que faltam numa etapa de itens). */
export type EtapaItens = "transcricao" | "midia" | "descricao" | "classificacao";

export function Etapa({
  n,
  titulo,
  icone,
  descricao,
  feito,
  total,
  children,
  acoes,
  porFonte,
  acoesAbaixo = false,
}: {
  /** Sem número: tarefa de manutenção, fora da ordem das etapas. */
  n?: number;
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
}) {
  const completo = total > 0 && feito >= total;
  return (
    <section className="card p-4">
      <div className="flex flex-wrap items-start gap-3">
        <div
          className={clsx(
            "flex size-8 shrink-0 items-center justify-center rounded-full border text-sm font-semibold",
            completo ? "border-ok/50 text-ok" : "border-border text-muted",
          )}
        >
          {completo ? <Check className="size-4" /> : (n ?? <span className="size-1.5 rounded-full bg-current" />)}
        </div>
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
        </div>
        {acoes && !acoesAbaixo && <div className="flex flex-wrap items-center gap-2">{acoes}</div>}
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
  midia: "Ler o texto das imagens, documentos e vídeos",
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
  midia: "Ler de novo o texto das imagens, documentos e vídeos",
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
const MARCADAS: Etapa[] = ["transcricao", "midia", "classificacao", "identificadores"];

export const REFAZER = "border-warn/50 text-warn hover:bg-warn/10";

/** Quantos itens (ou conversas, na síntese) "refazer tudo" processa em cada etapa. Busca, vozes, rostos e
 * identificadores não vêm numa conversa (rodam no caso todo ou por fonte). */
export function elegiveis(s: Etapas): Record<Etapa, number> {
  return {
    transcricao: s.transcricao.elegiveis,
    midia: s.midia.elegiveis,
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
    midia: s.midia.pendentes,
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
export function Sequencia({ s, conversa, fontes = [], rotulo, googleFotos }: { s: Etapas; rotulo?: string; googleFotos?: boolean } & Escopo) {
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
          onClick={() =>
            lancar.mutate({ etapas: escolhidas, conversa, ...(fontes.length ? { fontes } : {}), refazer, ...(googleFotos ? { google_fotos: true } : {}) })
          }
        >
          {refazer ? <RotateCcw className="size-4" /> : <Play className="size-4" />} {refazer ? "Refazer" : "Executar"}{" "}
          {escolhidas.length > 1 ? `${escolhidas.length} etapas` : "a etapa"}
          {nasFontes && ` ${nasFontes}`}
        </button>
      </div>
    </section>
  );
}
