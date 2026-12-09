import { useQueryClient } from "@tanstack/react-query";
import { Upload } from "lucide-react";
import { useRef, useState } from "react";
import { api } from "@/api/client";
import type { MarcadoresImportados, PreviaImportarMarcas } from "@/api/types";
import { Modal, useToast } from "@/components/ui";
import { num } from "@/lib/format";

type Acao = "criar" | "juntar" | "renomear" | "pular";
type Decisao = { acao: Acao; novo_nome: string };

/** Importar no caso as marcas de um arquivo (Caso portátil, leitor exportado ou "Levar marcas" do próprio caso; arquivo `marcacoes-….json`): vale só para o mesmo caso; mostra a prévia,
 *  deixa escolher criar/juntar/renomear/pular por marcador, e depois da importação oferece Desfazer. Fica na auditoria. */
export function ImportarMarcas({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const entrada = useRef<HTMLInputElement>(null);
  const [arquivo, setArquivo] = useState<Record<string, unknown> | null>(null);
  const [previa, setPrevia] = useState<PreviaImportarMarcas | null>(null);
  const [decisoes, setDecisoes] = useState<Record<string, Decisao>>({});
  const [feito, setFeito] = useState<MarcadoresImportados | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [aviso, setAviso] = useState<string | null>(null);

  const atualizar = () => {
    for (const k of ["marcadores", "audios", "audio", "meta", "conversa"]) qc.invalidateQueries({ queryKey: [k] });
  };
  const falha = (e: unknown) => setAviso(e instanceof Error ? e.message : "Erro");

  const ler = async (f: File | undefined) => {
    if (!f) return;
    setAviso(null);
    let json: Record<string, unknown>;
    try {
      json = JSON.parse(await f.text());
    } catch {
      return setAviso("Este arquivo não é de marcações (não é JSON).");
    }
    setOcupado(true);
    try {
      const p = await api.post<PreviaImportarMarcas>("/marcadores/importar/previa", { arquivo: json });
      setArquivo(json);
      setPrevia(p);
      setDecisoes(Object.fromEntries(p.marcadores.map((m) => [m.nome, { acao: m.acao_sugerida as Acao, novo_nome: "" }])));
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
      const r = await api.post<MarcadoresImportados>("/marcadores/importar", { arquivo, decisoes });
      setFeito(r);
      atualizar();
    } catch (e) {
      falha(e);
    } finally {
      setOcupado(false);
    }
  };
  const desfazer = async () => {
    if (!feito) return;
    setOcupado(true);
    try {
      for (const m of feito.marcadores) {
        if (m.marcador && m.ids.length) await api.post("/marcadores/aplicar", { ids: m.ids, marcadores: [m.marcador], remover: true });
        if (m.marcador && m.criado) await api.delete(`/marcadores/${encodeURIComponent(m.marcador)}`);
      }
      atualizar();
      toast("Importação desfeita.");
      onClose();
    } catch (e) {
      falha(e);
    } finally {
      setOcupado(false);
    }
  };
  const muda = (nome: string, d: Partial<Decisao>) => setDecisoes((s) => ({ ...s, [nome]: { ...s[nome], ...d } }));
  const semNome = previa?.marcadores.some((m) => decisoes[m.nome]?.acao === "renomear" && !decisoes[m.nome].novo_nome.trim());

  return (
    <Modal titulo="Importar marcas de um arquivo" onClose={onClose} largura="max-w-2xl">
      {!previa && (
        <div className="text-sm">
          <p className="text-muted">
            Escolha o arquivo de marcas baixado por <b>Levar marcas</b> (Caso portátil, leitor ou aqui). Só vale se for deste mesmo caso. Você verá uma prévia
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
            aria-label="Arquivo de marcas (.json)"
            onChange={(e) => void ler(e.target.files?.[0])}
          />
        </div>
      )}
      {previa && !feito && (
        <div className="text-sm">
          <p className="text-muted">
            Origem: {previa.pacote === "ao-vivo" ? "kinsight (Levar marcas)" : `pacote ${previa.pacote || "—"}`}. Marcas de {num(previa.itens_fora_do_caso)}{" "}
            item(ns) que o caso não tem ficam de fora.
          </p>
          <ul className="mt-3 space-y-2">
            {previa.marcadores.map((m) => {
              const d = decisoes[m.nome];
              return (
                <li key={m.nome} className="rounded-lg border border-border p-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="size-3 rounded-[4px]" style={{ background: m.cor }} />
                    <b>{m.nome}</b>
                    <span className="text-xs text-faint">
                      {num(m.itens)} item(ns){m.existe ? ` · o caso já tem “${m.nome_no_caso}” (${num(m.ja_marcados)} já marcados)` : " · marcador novo"}
                    </span>
                    <select
                      className="input ml-auto px-2 py-1 text-xs"
                      aria-label={`O que fazer com ${m.nome}`}
                      value={d?.acao}
                      onChange={(e) => muda(m.nome, { acao: e.target.value as Acao })}
                    >
                      <option value="criar" disabled={m.existe}>
                        Criar
                      </option>
                      <option value="juntar" disabled={!m.existe}>
                        Juntar ao existente
                      </option>
                      <option value="renomear">Criar com outro nome</option>
                      <option value="pular">Pular</option>
                    </select>
                  </div>
                  {d?.acao === "renomear" && (
                    <input
                      className="input mt-2 w-full px-2 py-1 text-xs"
                      placeholder="Novo nome do marcador"
                      value={d.novo_nome}
                      maxLength={60}
                      onChange={(e) => muda(m.nome, { novo_nome: e.target.value })}
                    />
                  )}
                </li>
              );
            })}
          </ul>
          <div className="mt-4 flex gap-2">
            <button className="btn btn-primary px-3 py-1.5 text-sm" disabled={ocupado || semNome} onClick={() => void importar()}>
              Importar
            </button>
            <button className="btn btn-ghost px-3 py-1.5 text-sm" onClick={onClose}>
              Cancelar
            </button>
          </div>
        </div>
      )}
      {feito && (
        <div className="text-sm">
          <p>Importação concluída.</p>
          <ul className="mt-2 list-disc pl-5">
            {feito.marcadores.map((m) => (
              <li key={m.nome}>
                {m.marcador ? `${m.marcador}: ${num(m.ids.length)} item(ns) marcado(s)${m.criado ? " (marcador criado)" : ""}` : `${m.nome}: pulado`}
              </li>
            ))}
          </ul>
          <div className="mt-4 flex gap-2">
            <button className="btn px-3 py-1.5 text-sm" disabled={ocupado} onClick={() => void desfazer()}>
              Desfazer
            </button>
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
