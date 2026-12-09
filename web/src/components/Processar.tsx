// Menu "Processar" dos itens: transcrição/texto, descrição pela IA de visão e classificação, só nos itens
// escolhidos (operação processar_itens). Um item: um clique lança a tarefa e o andamento aparece no painel.
// Vários itens (seleção do Explorador): janela com os passos e a opção de refazer o que já foi feito.
import clsx from "clsx";
import { useMutation, useQuery } from "@tanstack/react-query";
import { ChevronDown, Cog, History, LoaderCircle, Play } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "@/api/client";
import type { AudioDetalhe, Tarefa, VersaoClassificacao } from "@/api/types";
import { useAuth } from "@/lib/auth";
import { dataHora, num, RELEVANCIA } from "@/lib/format";
import { rotuloChave } from "@/lib/llm";
import { textoProgresso, useTarefasAtivas } from "./Tarefas";
import { Modal, useToast } from "./ui";

export type Passo = "texto" | "descricao" | "classificar";

interface Opcao {
  rotulo: string;
  dica: string;
  passos: Passo[];
}

const CLASSIFICAR: Opcao = {
  rotulo: "Classificar com IA",
  dica: "Triagem por IA só deste item, com as mensagens anteriores da conversa como contexto.",
  passos: ["classificar"],
};

/** O que faz sentido para um item, conforme o tipo e os arquivos que ele tem. */
export function opcoesDoItem(a: Pick<AudioDetalhe, "item_tipo" | "tem_arquivo" | "anexos">): Opcao[] {
  const tipo = a.item_tipo ?? "audio";
  const midias = (a.anexos ?? []).filter((n) => n.tem_arquivo && ["imagem", "documento", "video"].includes(n.tipo));
  const tem = (t: string) => midias.some((n) => n.tipo === t);
  if (tipo === "audio") {
    if (!a.tem_arquivo) return [CLASSIFICAR];
    return [
      {
        rotulo: "Transcrever (Whisper)",
        dica: "Transcreve de novo e passa a usar o texto novo (substitui o anterior; o original da fonte fica).",
        passos: ["texto"],
      },
      { rotulo: "Transcrever e classificar", dica: "Transcreve com o Whisper e, em seguida, classifica com a IA.", passos: ["texto", "classificar"] },
      CLASSIFICAR,
    ];
  }
  if (tipo === "texto") return [CLASSIFICAR];
  const out: Opcao[] = [];
  if (tem("imagem")) {
    out.push({ rotulo: "Ler o texto da imagem (OCR)", dica: "Lê o texto que aparece na imagem.", passos: ["texto"] });
    out.push({ rotulo: "Descrever com IA", dica: "O modelo de visão descreve a imagem (sugestão para revisar).", passos: ["descricao"] });
  }
  if (tem("documento")) out.push({ rotulo: "Ler o texto do documento", dica: "Texto do PDF; páginas escaneadas passam pelo OCR.", passos: ["texto"] });
  if (tem("video")) {
    out.push({ rotulo: "Transcrever a fala do vídeo", dica: "Fala do vídeo transcrita com o Whisper.", passos: ["texto"] });
    out.push({
      rotulo: "Analisar o vídeo com IA",
      dica: "Fala, quadros e texto na tela juntos; aponta itens de interesse com o instante.",
      passos: ["texto", "descricao"],
    });
  }
  if (out.length)
    out.push({
      rotulo: "Tudo e classificar",
      dica: "Texto, descrição pela IA e, em seguida, a classificação.",
      passos: tem("documento") && !tem("imagem") && !tem("video") ? ["texto", "classificar"] : ["texto", "descricao", "classificar"],
    });
  if (["imagem", "video", "documento"].includes(tipo)) out.push(CLASSIFICAR);
  return out;
}

const OPCOES_LOTE: Opcao[] = [
  {
    rotulo: "Transcrever / ler o texto",
    dica: "Áudios (Whisper, passa a usar o texto novo), imagens e documentos (OCR/PDF) e fala dos vídeos.",
    passos: ["texto"],
  },
  { rotulo: "Descrever com IA", dica: "Imagens descritas e vídeos analisados pelo modelo de visão (sugestão para revisar).", passos: ["descricao"] },
  { rotulo: "Classificar com IA", dica: "Triagem por IA de cada item, com as mensagens anteriores da conversa como contexto.", passos: ["classificar"] },
  { rotulo: "Texto e depois classificar", dica: "Transcreve/lê o texto e, em seguida, classifica.", passos: ["texto", "classificar"] },
  { rotulo: "Tudo", dica: "Texto, descrição pela IA e classificação, nesta ordem.", passos: ["texto", "descricao", "classificar"] },
];

function useLancar(aoLancar?: (t: Tarefa) => void) {
  const toast = useToast();
  return useMutation({
    mutationFn: (b: { itens: number[]; passos: Passo[]; refazer: boolean }) => api.post<Tarefa>("/tarefas", { operacao: "processar_itens", parametros: b }),
    onSuccess: (t) => {
      toast(`Na fila: ${t.titulo}`);
      aoLancar?.(t);
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
}

/** Tarefas ativas de processar_itens que incluem o item. */
function useProcessando(id: number) {
  const { data } = useTarefasAtivas();
  return (data ?? []).filter((t) => t.operacao === "processar_itens" && Array.isArray(t.parametros?.itens) && (t.parametros.itens as number[]).includes(id));
}

/** Botão "Processar" de um item, com o andamento da tarefa logo abaixo. */
export function ProcessarItem({ a, className }: { a: AudioDetalhe; className?: string }) {
  const { podeEditar } = useAuth();
  const [aberto, setAberto] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const lancar = useLancar();
  const ativas = useProcessando(a.id);
  useEffect(() => {
    if (!aberto) return;
    const fora = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setAberto(false);
    document.addEventListener("mousedown", fora);
    return () => document.removeEventListener("mousedown", fora);
  }, [aberto]);
  const opcoes = opcoesDoItem(a);
  if (!podeEditar || !opcoes.length) return null;
  return (
    <div className={clsx("space-y-1.5", className)}>
      <div ref={ref} className="relative inline-block">
        <button className="btn px-2.5 py-1 text-xs" onClick={() => setAberto(!aberto)} disabled={lancar.isPending}>
          <Cog className="size-3.5" /> Processar <ChevronDown className="size-3" />
        </button>
        {aberto && (
          <div className="card absolute left-0 top-full z-40 mt-1 w-72 overflow-hidden py-1 fade-in" style={{ boxShadow: "var(--shadow)" }}>
            {opcoes.map((o) => (
              <button
                key={o.rotulo}
                className="block w-full px-3 py-2 text-left hover:bg-surface-2"
                onClick={() => {
                  setAberto(false);
                  lancar.mutate({ itens: [a.id], passos: o.passos, refazer: true });
                }}
              >
                <div className="text-sm">{o.rotulo}</div>
                <div className="text-[0.6875rem] leading-snug text-faint">{o.dica}</div>
              </button>
            ))}
          </div>
        )}
      </div>
      {ativas.map((t) => (
        <Link key={t.id} to={`/tarefas/${t.id}`} className="flex items-center gap-1.5 text-xs text-accent hover:underline">
          <LoaderCircle className={clsx("size-3.5", t.estado === "executando" && "animate-spin")} />
          {t.estado === "fila" ? "Na fila (aguarda a tarefa em andamento no caso)" : textoProgresso(t)}
        </Link>
      ))}
    </div>
  );
}

/** Janela para processar vários itens (seleção). */
export function ProcessarLote({ ids, onClose }: { ids: number[]; onClose: () => void }) {
  const nav = useNavigate();
  const [opcao, setOpcao] = useState(0);
  const [refazer, setRefazer] = useState(false);
  const lancar = useLancar((t) => nav(`/tarefas/${t.id}`));
  return (
    <Modal titulo={`Processar ${num(ids.length)} ${ids.length === 1 ? "item" : "itens"}`} onClose={onClose}>
      <div className="space-y-2">
        {OPCOES_LOTE.map((o, i) => (
          <label
            key={o.rotulo}
            className={clsx(
              "flex cursor-pointer gap-2.5 rounded-xl border px-3 py-2.5 transition",
              opcao === i ? "border-accent bg-accent-soft/40" : "border-border hover:border-border-strong",
            )}
          >
            <input type="radio" className="mt-1" checked={opcao === i} onChange={() => setOpcao(i)} />
            <span>
              <span className="block text-sm font-medium">{o.rotulo}</span>
              <span className="block text-xs text-muted">{o.dica}</span>
            </span>
          </label>
        ))}
      </div>
      <label className="mt-4 flex items-start gap-2 text-sm">
        <input type="checkbox" className="mt-1" checked={refazer} onChange={(e) => setRefazer(e.target.checked)} />
        <span>
          Refazer o que já foi feito
          <span className="block text-xs text-muted">
            O resultado novo substitui o anterior (o original da fonte e as correções do analista ficam). Desmarcado: só o que falta (itens sem transcrição,
            texto, descrição ou classificação).
          </span>
        </span>
      </label>
      <p className="mt-3 text-xs text-faint">
        Cada passo vale só para os itens a que se aplica (ex.: o Whisper só nos áudios). Itens sem texto não são classificados.
      </p>
      <div className="mt-5 flex justify-end gap-2">
        <button className="btn btn-ghost" onClick={onClose}>
          Cancelar
        </button>
        <button
          className="btn btn-primary"
          disabled={lancar.isPending}
          onClick={() => lancar.mutate({ itens: ids, passos: OPCOES_LOTE[opcao].passos, refazer })}
        >
          <Play className="size-4" /> Processar
        </button>
      </div>
    </Modal>
  );
}

/** Classificações anteriores do item (a atual fica no painel). */
export function VersoesClassificacao({ id }: { id: number }) {
  const [aberto, setAberto] = useState(false);
  const { data } = useQuery({
    queryKey: ["audio", id, "versoes-llm"],
    queryFn: () => api.get<VersaoClassificacao[]>(`/llm/itens/${id}/versoes`),
  });
  const outras = (data ?? []).filter((v) => !v.atual);
  if (!outras.length) return null;
  return (
    <div className="mt-2.5">
      <button className="btn btn-ghost -ml-2 px-2 py-0.5 text-xs text-muted" onClick={() => setAberto(!aberto)}>
        <History className="size-3.5" /> {aberto ? "Ocultar" : "Ver"} classificações anteriores ({outras.length})
      </button>
      {aberto && (
        <div className="mt-1.5 space-y-2">
          {outras.map((v) => (
            <div key={v.bloco_id} className="rounded-lg border border-border px-3 py-2 text-xs">
              <div className="flex flex-wrap items-center gap-1.5 text-faint">
                <span>{dataHora(v.em)}</span>·<span>{v.modelo}</span>·<span>{v.avulso ? "item avulso" : `análise #${v.analise_id}`}</span>
                {v.usuario && <span>· {v.usuario}</span>}
              </div>
              <div className="mt-1 flex flex-wrap items-center gap-1">
                {v.relevancia != null && (
                  <span className="chip py-0 text-[0.6875rem]" style={{ color: `var(--rel-${v.relevancia})` }}>
                    {RELEVANCIA[v.relevancia]}
                  </span>
                )}
                {v.categorias.map((c) => (
                  <span key={c} className="chip py-0 text-[0.6875rem]">
                    {rotuloChave(c)}
                  </span>
                ))}
              </div>
              {v.resumo && <p className="mt-1 text-muted">{v.resumo}</p>}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
