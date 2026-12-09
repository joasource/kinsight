// Transcrição manual: selo (manual × automática) e editor de segmentos com tempo opcional e "colar texto corrido".
// A manual sempre prepondera sobre a automática (regra do backend, transcricao/manual.py); descartar volta à automática.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ClipboardPaste, Pencil, Plus, Trash2, Undo2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { Carregando, Erro, Modal, useToast } from "@/components/ui";

type Schemas = components["schemas"];
type ManualDoItem = Schemas["ManualDoItem"];
type SegmentoManual = Schemas["SegmentoManual"];

/** Um segmento no editor: os tempos ficam como texto digitado ("1:23", "83,5" ou vazio). */
export type LinhaSegmento = { inicio: string; fim: string; texto: string };

/** "1:23" → 83; "83,5" → 83.5; vazio → null; inválido → undefined. */
export function lerTempo(s: string): number | null | undefined {
  const t = s.trim().replace(",", ".");
  if (!t) return null;
  const m = /^(?:(\d+):)?(\d+(?:\.\d+)?)$/.exec(t.replace(/^(\d+):(\d+):/, (_, h, mi) => `${Number(h) * 60 + Number(mi)}:`));
  if (!m) return undefined;
  return (m[1] ? Number(m[1]) * 60 : 0) + Number(m[2]);
}

/** 83 → "1:23"; 83.5 → "1:23,5"; null → "". */
export function formatarTempo(v: number | null | undefined): string {
  if (v == null) return "";
  const min = Math.floor(v / 60);
  const seg = v - min * 60;
  const s = Number.isInteger(seg) ? String(seg).padStart(2, "0") : seg.toFixed(1).replace(".", ",").padStart(4, "0");
  return `${min}:${s}`;
}

export const linhasDe = (segs: SegmentoManual[]): LinhaSegmento[] =>
  segs.map((s) => ({ inicio: formatarTempo(s.inicio), fim: formatarTempo(s.fim), texto: s.texto }));

/** Linhas do editor → corpo do PUT. Devolve o erro (texto) se algum tempo for inválido. Linhas sem texto saem. */
export function segmentosDe(linhas: LinhaSegmento[]): { segmentos: { inicio: number | null; fim: number | null; texto: string }[] } | { erro: string } {
  const segmentos: { inicio: number | null; fim: number | null; texto: string }[] = [];
  for (const [i, l] of linhas.entries()) {
    if (!l.texto.trim()) continue;
    const inicio = lerTempo(l.inicio);
    const fim = lerTempo(l.fim);
    if (inicio === undefined || fim === undefined) return { erro: `Trecho ${i + 1}: tempo inválido (use 1:23 ou segundos).` };
    if (inicio != null && fim != null && fim < inicio) return { erro: `Trecho ${i + 1}: o fim vem antes do início.` };
    segmentos.push({ inicio, fim, texto: l.texto.trim() });
  }
  return { segmentos };
}

/** Selo de origem do texto: só aparece quando há transcrição. */
export function SeloTranscricao({ manual, tem = true }: { manual: boolean; tem?: boolean }) {
  if (!tem) return null;
  return manual ? (
    <span className="chip border-accent/40 text-accent" title="Texto digitado ou corrigido pelo analista; prevalece sobre a transcrição automática.">
      <Pencil className="size-3" /> Transcrição manual
    </span>
  ) : (
    <span className="chip" title="Texto gerado pela máquina (Whisper ou IPED): confirme ouvindo o áudio.">
      Transcrição automática
    </span>
  );
}

const msgErro = (e: unknown) => (e instanceof Error ? e.message : "Erro");

export function EditorTranscricaoManual({ id, anexoId: anexoInicial, onClose }: { id: number; anexoId?: number | null; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [anexoId, setAnexoId] = useState<number | null | undefined>(anexoInicial);
  const consulta = anexoId != null ? { anexo_id: anexoId } : undefined;
  const { data, error, isLoading } = useQuery({
    queryKey: ["transcricao-manual", id, anexoId ?? null],
    queryFn: () => api.get<ManualDoItem>(`/transcricao/audios/${id}/manual`, consulta),
  });
  const [linhas, setLinhas] = useState<LinhaSegmento[]>([]);
  const [colando, setColando] = useState(false);
  const [corrido, setCorrido] = useState("");
  const [distribuir, setDistribuir] = useState(true);
  const [aviso, setAviso] = useState<string | null>(null);

  // Ponto de partida: a manual, se já existe; senão a automática em uso (para corrigir); senão uma linha em branco.
  // Uma vez por item/anexo: uma nova resposta da consulta não pode apagar o que está sendo digitado.
  const preenchido = useRef("");
  useEffect(() => {
    const chave = `${id}:${anexoId ?? ""}`;
    if (!data || preenchido.current === chave) return;
    preenchido.current = chave;
    const base = data.manual?.segmentos ?? data.base_segmentos;
    if (base.length) setLinhas(linhasDe(base));
    else setLinhas([{ inicio: "", fim: "", texto: data.manual?.texto ?? data.base_texto ?? "" }]);
  }, [data, id, anexoId]);

  const invalidar = () => {
    qc.invalidateQueries({ queryKey: ["transcricao-manual", id] });
    qc.invalidateQueries({ queryKey: ["audio", id] });
    qc.invalidateQueries({ queryKey: ["audios"] });
    qc.invalidateQueries({ queryKey: ["conversa"] });
  };

  const salvar = useMutation({
    mutationFn: (segmentos: unknown[]) => api.put(`/transcricao/audios/${id}/manual`, { segmentos, anexo_id: anexoId ?? null }),
    onSuccess: () => {
      invalidar();
      toast("Transcrição manual salva");
      onClose();
    },
    onError: (e) => setAviso(msgErro(e)),
  });
  const descartar = useMutation({
    mutationFn: () => api.delete(`/transcricao/audios/${id}/manual${anexoId != null ? `?anexo_id=${anexoId}` : ""}`),
    onSuccess: () => {
      invalidar();
      toast("Transcrição manual descartada; voltou a automática");
      onClose();
    },
    onError: (e) => setAviso(msgErro(e)),
  });
  const dividir = useMutation({
    mutationFn: () => api.post<{ segmentos: SegmentoManual[] }>("/transcricao/manual/dividir", { texto: corrido, duracao: data?.duracao ?? null, distribuir }),
    onSuccess: (r) => {
      if (r.segmentos.length) setLinhas(linhasDe(r.segmentos));
      setColando(false);
      setCorrido("");
    },
    onError: (e) => setAviso(msgErro(e)),
  });

  const muda = (i: number, campo: keyof LinhaSegmento, v: string) => setLinhas((ls) => ls.map((l, k) => (k === i ? { ...l, [campo]: v } : l)));

  const aoSalvar = () => {
    const r = segmentosDe(linhas);
    if ("erro" in r) return setAviso(r.erro);
    if (!r.segmentos.length) return setAviso("Escreva ao menos um trecho de texto.");
    setAviso(null);
    salvar.mutate(r.segmentos);
  };

  return (
    <Modal titulo={data?.tem_manual ? "Editar transcrição manual" : "Transcrever manualmente"} onClose={onClose} largura="max-w-3xl">
      {isLoading ? (
        <Carregando />
      ) : error ? (
        <Erro erro={error} />
      ) : (
        <div className="space-y-3">
          {(data?.anexos_video.length ?? 0) > 1 && (
            <label className="flex items-center gap-2 text-sm">
              Vídeo
              <select className="input" value={data?.anexo_id ?? ""} onChange={(e) => setAnexoId(Number(e.target.value))}>
                {data?.anexos_video.map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.nome}
                  </option>
                ))}
              </select>
            </label>
          )}
          <p className="text-sm text-muted">
            {data?.tem_manual
              ? "Esta é a transcrição do analista; ela prevalece sobre a automática."
              : data?.base_versao
                ? `Ponto de partida: a transcrição automática (${data.base_versao}). Corrija o que estiver errado; ao salvar, o seu texto passa a valer.`
                : "Sem transcrição automática: digite o que se ouve."}{" "}
            O tempo de cada trecho é opcional.
          </p>

          {colando ? (
            <div className="rounded-xl border border-border p-3">
              <textarea
                className="input min-h-32 w-full resize-y"
                placeholder="Cole aqui o texto corrido; ele é dividido por frase."
                value={corrido}
                onChange={(e) => setCorrido(e.target.value)}
                autoFocus
              />
              <label className="mt-2 flex items-center gap-2 text-sm">
                <input type="checkbox" className="accent-[var(--accent)]" checked={distribuir} onChange={(e) => setDistribuir(e.target.checked)} />
                Distribuir os tempos pela duração do áudio (estimativa; ajuste o que precisar)
              </label>
              <div className="mt-2 flex justify-end gap-2">
                <button className="btn" onClick={() => setColando(false)}>
                  Cancelar
                </button>
                <button className="btn btn-primary" disabled={!corrido.trim() || dividir.isPending} onClick={() => dividir.mutate()}>
                  Dividir em trechos
                </button>
              </div>
              <div className="mt-1 text-xs text-warn">Substitui os trechos que estão no editor agora.</div>
            </div>
          ) : (
            <button className="btn" onClick={() => setColando(true)}>
              <ClipboardPaste className="size-4" /> Colar texto corrido
            </button>
          )}

          <ul className="space-y-2">
            {linhas.map((l, i) => (
              <li key={i} className="flex items-start gap-2">
                <input
                  className="input w-16 shrink-0 font-mono text-xs tabular-nums"
                  placeholder="início"
                  aria-label={`Início do trecho ${i + 1}`}
                  value={l.inicio}
                  onChange={(e) => muda(i, "inicio", e.target.value)}
                />
                <input
                  className="input w-16 shrink-0 font-mono text-xs tabular-nums"
                  placeholder="fim"
                  aria-label={`Fim do trecho ${i + 1}`}
                  value={l.fim}
                  onChange={(e) => muda(i, "fim", e.target.value)}
                />
                <textarea
                  className="input min-h-10 min-w-0 flex-1 resize-y"
                  aria-label={`Texto do trecho ${i + 1}`}
                  rows={2}
                  value={l.texto}
                  onChange={(e) => muda(i, "texto", e.target.value)}
                />
                <button className="btn btn-ghost p-1.5" title="Remover trecho" onClick={() => setLinhas((ls) => ls.filter((_, k) => k !== i))}>
                  <Trash2 className="size-4" />
                </button>
              </li>
            ))}
          </ul>
          <button className="btn btn-ghost" onClick={() => setLinhas((ls) => [...ls, { inicio: "", fim: "", texto: "" }])}>
            <Plus className="size-4" /> Adicionar trecho
          </button>

          {aviso && <div className="text-sm text-warn">{aviso}</div>}
          <div className="flex flex-wrap justify-between gap-2 border-t border-border pt-3">
            {data?.tem_manual ? (
              <button
                className="btn"
                disabled={descartar.isPending}
                onClick={() => descartar.mutate()}
                title="Apaga o texto do analista e volta à transcrição automática"
              >
                <Undo2 className="size-4" /> Descartar e voltar à automática
              </button>
            ) : (
              <span />
            )}
            <div className="flex gap-2">
              <button className="btn" onClick={onClose}>
                Cancelar
              </button>
              <button className="btn btn-primary" disabled={salvar.isPending} onClick={aoSalvar}>
                Salvar transcrição manual
              </button>
            </div>
          </div>
        </div>
      )}
    </Modal>
  );
}

/** Botão que abre o editor (só para quem pode editar). */
export function BotaoTranscricaoManual({ id, anexoId, manual }: { id: number; anexoId?: number | null; manual: boolean }) {
  const [aberto, setAberto] = useState(false);
  return (
    <>
      <button className="btn" onClick={() => setAberto(true)}>
        <Pencil className="size-4" /> {manual ? "Editar transcrição manual" : "Transcrever manualmente"}
      </button>
      {aberto && <EditorTranscricaoManual id={id} anexoId={anexoId} onClose={() => setAberto(false)} />}
    </>
  );
}
