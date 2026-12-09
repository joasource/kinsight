import { useMutation, useQuery } from "@tanstack/react-query";
import { Eye, ScanText } from "lucide-react";
import { useState } from "react";
import { api, previaDe } from "@/api/client";
import type { SituacaoMidia } from "@/api/types";
import SchemaForm, { valoresPadrao } from "@/components/SchemaForm";
import { Modal } from "@/components/ui";
import { num } from "@/lib/format";
import { useIniciar, useOperacoes } from "./janelas";

const NOME_MIDIA = { imagem: "Imagens", documento: "Documentos", video: "Vídeos" } as const;

export function ExtrairMidia({ onClose }: { onClose: () => void }) {
  const { data: ops } = useOperacoes();
  const op = ops?.find((o) => o.nome === "extrair_midia");
  const [v, setV] = useState<Record<string, unknown>>({});
  const iniciar = useIniciar();
  const parametros = { ...(op ? valoresPadrao(op) : {}), ...v };
  const previa = useMutation({
    mutationFn: () => previaDe("extrair_midia", parametros),
  });
  if (!op) return null;
  const r = previa.data;
  const pendentes = r ? Object.values(r.por_tipo).reduce((a, d) => a + (d?.pendentes ?? 0) + (d?.descricao_pendentes ?? 0), 0) : 0;
  return (
    <Modal titulo="Extrair texto das mídias" onClose={onClose}>
      <div className="mb-4 text-sm text-muted">{op.descricao}</div>
      <SchemaForm
        op={op}
        valores={parametros}
        onChange={(x) => {
          setV(x);
          previa.reset();
        }}
        ocultos={["conversas", "anexos", "limite"]}
      />
      {previa.error && <div className="mt-3 text-sm text-danger">{(previa.error as Error).message}</div>}
      {r && (
        <div className="mt-4 rounded-xl border border-border p-3 text-sm">
          <table className="w-full tabular-nums">
            <thead className="text-left text-[0.6875rem] text-faint">
              <tr>
                <th className="font-normal" />
                <th className="text-right font-normal">anexos</th>
                <th className="text-right font-normal">com arquivo</th>
                <th className="text-right font-normal">a processar</th>
                <th className="text-right font-normal" title="Arquivo com menos de 12 KB: quase sempre só a prévia do WhatsApp">
                  prováveis miniaturas
                </th>
              </tr>
            </thead>
            <tbody>
              {(Object.keys(NOME_MIDIA) as (keyof typeof NOME_MIDIA)[])
                .filter((t) => r.por_tipo[t])
                .map((t) => {
                  const d = r.por_tipo[t]!;
                  return (
                    <tr key={t}>
                      <td className="text-muted">{NOME_MIDIA[t]}</td>
                      <td className="text-right">{num(d.anexos)}</td>
                      <td className="text-right">{num(d.com_arquivo)}</td>
                      <td className="text-right text-ok">{num(d.pendentes)}</td>
                      <td className="text-right text-faint">{num(d.provaveis_miniaturas)}</td>
                    </tr>
                  );
                })}
            </tbody>
          </table>
          {r.visao && r.por_tipo.imagem?.descricao_pendentes != null && (
            <div className="mt-2 text-xs text-muted">
              Descrição por IA: {num(r.por_tipo.imagem.descricao_pendentes)} imagens a avaliar (miniaturas são puladas).
            </div>
          )}
          {r.visao && r.por_tipo.video?.descricao_pendentes != null && (
            <div className="mt-1 text-xs text-muted">
              Análise de vídeo por IA: {num(r.por_tipo.video.descricao_pendentes)} vídeos (até 6 quadros de cada, guardados no caso, com o texto na tela e a
              fala; ~25 s por vídeo).
            </div>
          )}
          <div className="mt-2 border-t border-border pt-2 text-xs text-muted">
            Tempo estimado: ~{Math.max(1, Math.round(r.segundos / 60))} min. Conteúdo repetido é lido uma vez; figurinhas ficam de fora.
          </div>
        </div>
      )}
      <div className="mt-5 flex justify-end gap-2">
        <button className="btn" onClick={onClose}>
          Cancelar
        </button>
        {!r ? (
          <button className="btn btn-primary" disabled={previa.isPending} onClick={() => previa.mutate()}>
            <Eye className="size-4" /> {previa.isPending ? "Conferindo…" : "Pré-visualizar"}
          </button>
        ) : (
          <button className="btn btn-primary" disabled={iniciar.isPending || !pendentes} onClick={() => iniciar.mutate({ operacao: op.nome, parametros })}>
            <ScanText className="size-4" /> Extrair
          </button>
        )}
      </div>
    </Modal>
  );
}

const ROTULO_TIPO_EXT = { ocr: "Imagens (OCR)", documento: "Documentos", fala: "Vídeos (fala)", descricao: "Descrições (IA, imagens e vídeos)" } as const;

/** Situação da extração de texto das mídias do caso (OCR, PDF, fala dos vídeos, descrição por IA). */
export function TextoMidias() {
  const { data: s } = useQuery({ queryKey: ["midia-situacao"], queryFn: () => api.get<SituacaoMidia>("/anexos/situacao") });
  if (!s || !Object.values(s.anexos).some(Boolean)) return null;
  const tipos = (Object.keys(ROTULO_TIPO_EXT) as (keyof typeof ROTULO_TIPO_EXT)[]).filter((t) => s.extracoes[t]);
  return (
    <div className="mt-4 border-t border-border pt-3">
      <div className="label">Texto das mídias (todo o caso)</div>
      {!tipos.length ? (
        <div className="text-sm text-muted">
          Ainda não extraído:{" "}
          {Object.entries(s.anexos)
            .map(([k, n]) => `${num(n)} ${k === "imagem" ? "imagens" : k === "video" ? "vídeos" : "documentos"}`)
            .join(" · ")}
          .
        </div>
      ) : (
        <div className="grid gap-x-6 gap-y-1 text-xs sm:grid-cols-2 lg:grid-cols-4">
          {tipos.map((t) => {
            const st = s.extracoes[t]!;
            return (
              <div key={t}>
                <span className="text-muted">{ROTULO_TIPO_EXT[t]}: </span>
                <span className="tabular-nums">
                  {num(st.ok ?? 0)} com texto
                  {!!st.vazia && ` · ${num(st.vazia)} sem texto`}
                  {!!st.miniatura && ` · ${num(st.miniatura)} miniaturas`}
                  {!!st.erro && <span className="text-danger"> · {num(st.erro)} falhas</span>}
                </span>
              </div>
            );
          })}
        </div>
      )}
      {!!s.corrigidas && <div className="mt-1 text-[0.6875rem] text-faint">{num(s.corrigidas)} textos corrigidos pelo analista</div>}
    </div>
  );
}
