import { useQueryClient } from "@tanstack/react-query";
import { Upload } from "lucide-react";
import { useRef, useState } from "react";
import { api } from "@/api/client";
import type { PreviaImportarTranscricoes, TranscricoesImportadas } from "@/api/types";
import { Modal, useToast } from "@/components/ui";
import { num } from "@/lib/format";

type Acao = "aplicar" | "pular";

const SITUACAO: Record<string, string> = {
  novo: "Nova",
  igual: "Já igual no caso",
  conflito: "Conflito: o caso já tem outra manual",
  outra_midia: "Outra mídia (SHA-256 não confere)",
  fora_do_caso: "O caso não tem este item",
  nao_e_audio: "Não é áudio",
};
const MOTIVO: Record<string, string> = { ...SITUACAO, pulada: "pulada", sem_sha: "sem SHA-256 no arquivo" };

/** Importar no caso as transcrições escritas à mão no leitor ou no Caso portátil (arquivo `transcricoes-….json`, "Levar todas"): vale só
 *  para o mesmo caso; mostra a prévia item a item (nova, igual, conflito, outra mídia), deixa decidir aplicar/pular e, depois, oferece Desfazer
 *  (volta à transcrição automática). O que é de outra mídia nunca entra. Fica na auditoria. */
export function ImportarTranscricoes({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const entrada = useRef<HTMLInputElement>(null);
  const [arquivo, setArquivo] = useState<Record<string, unknown> | null>(null);
  const [previa, setPrevia] = useState<PreviaImportarTranscricoes | null>(null);
  const [decisoes, setDecisoes] = useState<Record<number, Acao>>({});
  const [exigirSha, setExigirSha] = useState(false);
  const [feito, setFeito] = useState<TranscricoesImportadas | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [aviso, setAviso] = useState<string | null>(null);

  const atualizar = () => {
    for (const k of ["audios", "audio", "meta", "conversa", "transcricao", "processamento"]) qc.invalidateQueries({ queryKey: [k] });
  };
  const falha = (e: unknown) => setAviso(e instanceof Error ? e.message : "Erro");

  const ler = async (f: File | undefined) => {
    if (!f) return;
    setAviso(null);
    let json: Record<string, unknown>;
    try {
      json = JSON.parse(await f.text());
    } catch {
      return setAviso("Este arquivo não é de transcrições (não é JSON).");
    }
    setOcupado(true);
    try {
      const p = await api.post<PreviaImportarTranscricoes>("/transcricao/importar/previa", { arquivo: json });
      setArquivo(json);
      setPrevia(p);
      setDecisoes(Object.fromEntries(p.itens.map((i) => [i.id, i.acao_sugerida as Acao])));
    } catch (e) {
      falha(e);
    } finally {
      setOcupado(false);
    }
  };
  const importar = async () => {
    if (!arquivo) return;
    setOcupado(true);
    setAviso(null);
    try {
      const r = await api.post<TranscricoesImportadas>("/transcricao/importar", { arquivo, decisoes, exigir_sha: exigirSha });
      setFeito(r);
      atualizar();
    } catch (e) {
      falha(e);
    } finally {
      setOcupado(false);
    }
  };
  // Só volta à automática o que entrou onde não havia manual; a manual que foi trocada não tem como ser devolvida por aqui.
  const desfaziveis = feito?.itens.filter((i) => i.aplicada && !i.substituiu_manual) ?? [];
  const desfazer = async () => {
    setOcupado(true);
    try {
      for (const i of desfaziveis) await api.delete(`/transcricao/audios/${i.id}/manual`);
      atualizar();
      toast("Importação desfeita.");
      onClose();
    } catch (e) {
      falha(e);
    } finally {
      setOcupado(false);
    }
  };
  const aplicaveis = (s: string) => s === "novo" || s === "conflito";
  const n = (a: Acao) => Object.entries(decisoes).filter(([id, d]) => d === a && aplicaveis(previa?.itens.find((i) => i.id === +id)?.situacao ?? "")).length;

  return (
    <Modal titulo="Importar transcrições de um pacote" onClose={onClose} largura="max-w-3xl">
      {!previa && (
        <div className="text-sm">
          <p className="text-muted">
            Escolha o arquivo de transcrições baixado do leitor ou do Caso portátil (<b>Levar todas</b>). Só vale se for deste mesmo caso. Você verá uma prévia
            antes de qualquer mudança.
          </p>
          <button className="btn btn-primary mt-3 px-3 py-1.5 text-sm" disabled={ocupado} onClick={() => entrada.current?.click()}>
            <Upload className="size-4" /> Escolher arquivo
          </button>
          <input
            ref={entrada}
            type="file"
            accept="application/json,.json"
            className="hidden"
            aria-label="Arquivo de transcrições (.json)"
            onChange={(e) => void ler(e.target.files?.[0])}
          />
        </div>
      )}
      {previa && !feito && (
        <div className="text-sm">
          <p className="text-muted">
            Pacote de origem: {previa.pacote || "—"}.{" "}
            {Object.entries(previa.contagem)
              .map(([k, v]) => `${num(v)} ${(SITUACAO[k] ?? k).toLowerCase()}`)
              .join(" · ")}
            .
          </p>
          {previa.sem_sha > 0 && (
            <p className="mt-1 text-warn">
              {num(previa.sem_sha)} sem o SHA-256 da mídia no arquivo: não dá para conferir que o número do item é da mesma mídia.{" "}
              <label className="inline-flex items-center gap-1">
                <input type="checkbox" checked={exigirSha} onChange={(e) => setExigirSha(e.target.checked)} /> Recusar as sem SHA-256
              </label>
            </p>
          )}
          <ul className="mt-3 max-h-[50vh] space-y-2 overflow-y-auto">
            {previa.itens.map((i) => (
              <li key={i.id} className="rounded-lg border border-border p-2">
                <div className="flex flex-wrap items-center gap-2">
                  <b>item #{i.id}</b>
                  <span className="text-xs text-faint">
                    {SITUACAO[i.situacao] ?? i.situacao}
                    {i.sha_conferido ? " · mídia conferida (SHA-256)" : ""}
                  </span>
                  {aplicaveis(i.situacao) ? (
                    <select
                      className="input ml-auto px-2 py-1 text-xs"
                      aria-label={`O que fazer com o item #${i.id}`}
                      value={decisoes[i.id]}
                      onChange={(e) => setDecisoes((s) => ({ ...s, [i.id]: e.target.value as Acao }))}
                    >
                      <option value="aplicar">{i.situacao === "conflito" ? "Substituir a do caso" : "Gravar como manual"}</option>
                      <option value="pular">{i.situacao === "conflito" ? "Manter a do caso" : "Pular"}</option>
                    </select>
                  ) : (
                    <span className="ml-auto text-xs text-faint">não entra</span>
                  )}
                </div>
                <p className="mt-1 whitespace-pre-wrap">{i.texto}</p>
                {i.situacao === "conflito" && (
                  <p className="mt-1 whitespace-pre-wrap text-xs text-muted">
                    No caso{i.autor_no_caso ? ` (${i.autor_no_caso})` : ""}: {i.texto_no_caso}
                  </p>
                )}
                {i.situacao === "novo" && i.automatica_no_caso && (
                  <p className="mt-1 whitespace-pre-wrap text-xs text-muted">Automática no caso: {i.automatica_no_caso}</p>
                )}
              </li>
            ))}
          </ul>
          <div className="mt-4 flex gap-2">
            <button className="btn btn-primary px-3 py-1.5 text-sm" disabled={ocupado || n("aplicar") === 0} onClick={() => void importar()}>
              Importar {num(n("aplicar"))}
            </button>
            <button className="btn btn-ghost px-3 py-1.5 text-sm" onClick={onClose}>
              Cancelar
            </button>
          </div>
        </div>
      )}
      {feito && (
        <div className="text-sm">
          <p>Importação concluída: {num(feito.aplicadas)} transcrição(ões) manual(is) gravada(s).</p>
          <ul className="mt-2 list-disc pl-5">
            {feito.itens
              .filter((i) => !i.aplicada && i.motivo !== "pulada")
              .map((i) => (
                <li key={i.id}>
                  item #{i.id}: não entrou ({MOTIVO[i.motivo ?? ""] ?? i.motivo})
                </li>
              ))}
          </ul>
          <div className="mt-4 flex gap-2">
            {desfaziveis.length > 0 && (
              <button className="btn px-3 py-1.5 text-sm" disabled={ocupado} onClick={() => void desfazer()}>
                Desfazer ({num(desfaziveis.length)})
              </button>
            )}
            <button className="btn btn-primary px-3 py-1.5 text-sm" onClick={onClose}>
              Fechar
            </button>
          </div>
        </div>
      )}
      {aviso && (
        <p className="mt-3 text-sm text-danger" role="alert">
          {aviso}
        </p>
      )}
    </Modal>
  );
}
