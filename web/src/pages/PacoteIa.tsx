import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { Download, FileText } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, previaDe, urlPacoteMarkdown } from "@/api/client";
import type { OpcoesMarkdown, PacoteMarkdown, Tarefa } from "@/api/types";
import { Cabecalho } from "@/components/Layout";
import { usePastaDestino } from "@/components/PastaDestino";
import { Carregando, Erro, useToast } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { dataHora, num, tamanho } from "@/lib/format";
import { Conversas } from "./pacote-ia/Conversas";
import { Modelos } from "./pacote-ia/Modelos";
import { Opcoes } from "./pacote-ia/Opcoes";
import { Previa } from "./pacote-ia/Previa";
import { PADRAO, paraParametros, type Selecao } from "./pacote-ia/tipos";

// Pacote para IA: textos, transcrições e texto extraído de imagens e documentos do caso, em markdown, para servir de
// entrada a outra IA generativa. A prévia diz o tamanho (em tokens) antes de gerar; gerar é uma tarefa como as outras.
export default function PacoteIa() {
  const { podeEditar } = useAuth();
  const nav = useNavigate();
  const toast = useToast();
  const [sel, setSel] = useState<Selecao>(PADRAO);
  const [escolher, setEscolher] = useState(false); // marcar conversas uma a uma
  const mudar = (p: Partial<Selecao>) => setSel((s) => ({ ...s, ...p }));
  const opcoes = useQuery({ queryKey: ["markdown-opcoes"], queryFn: () => api.get<OpcoesMarkdown>("/markdown/opcoes") });
  const params = paraParametros(sel, escolher);
  const semConversa = escolher && sel.conversas.length === 0;
  const previa = useQuery({
    queryKey: ["previa-markdown", params],
    queryFn: () => previaDe("exportar_markdown", params),
    enabled: podeEditar && !semConversa,
    placeholderData: keepPreviousData,
  });
  const lista = useQuery({ queryKey: ["markdown-pacotes"], queryFn: () => api.get<{ itens: PacoteMarkdown[] }>("/markdown/pacotes") });
  const { pasta: pastaDestino, bloco: blocoDestino } = usePastaDestino();
  const gerar = useMutation({
    mutationFn: () => api.post<Tarefa>("/tarefas", { operacao: "exportar_markdown", parametros: { ...params, pasta_destino: pastaDestino } }),
    onSuccess: (t) => nav(`/tarefas/${t.id}`),
    onError: (e) => toast(e instanceof Error ? e.message : String(e), "erro"),
  });
  const pv = previa.data;
  const recusada = sel.destino === "ia_externa" && opcoes.data?.autorizacao_registrada === false;
  return (
    <div className="flex h-full flex-col">
      <Cabecalho titulo="Pacote para IA" sub="Textos, transcrições e texto de imagens do caso em markdown, para outra IA generativa ler.">
        {podeEditar && (
          <button className="btn btn-primary" disabled={!pv || pv.itens === 0 || gerar.isPending || semConversa || recusada} onClick={() => gerar.mutate()}>
            <FileText className="size-4" /> Gerar pacote
          </button>
        )}
      </Cabecalho>
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4 sm:p-6">
        {podeEditar && (
          <div className="grid gap-4 lg:grid-cols-2">
            <div className="space-y-4">
              <Modelos sel={sel} aplicar={(s) => setSel(s)} podeEditar={podeEditar} />
              <Conversas sel={sel} mudar={mudar} escolher={escolher} setEscolher={setEscolher} opcoes={opcoes.data} />
              <Opcoes sel={sel} mudar={mudar} opcoes={opcoes.data} />
            </div>
            <div className="space-y-4 lg:sticky lg:top-0 lg:self-start">
              <Previa pv={pv} carregando={previa.isFetching} destino={sel.destino} setDestino={(destino) => mudar({ destino })} />
              {previa.error && <Erro erro={previa.error} />}
              {blocoDestino}
              {recusada && (
                <div className="text-xs text-warn">Registre a autorização para IA externa nas configurações do caso para poder gerar com este destino.</div>
              )}
            </div>
          </div>
        )}
        {!podeEditar && <div className="text-sm text-muted">Gerar o pacote exige acesso de escrita ao caso. Os pacotes já gerados aparecem abaixo.</div>}

        <div className="card p-4">
          <div className="mb-2 text-sm font-medium">Pacotes gerados</div>
          {lista.isLoading ? (
            <Carregando />
          ) : lista.error ? (
            <Erro erro={lista.error} />
          ) : !lista.data?.itens.length ? (
            <div className="text-sm text-muted">Nenhum pacote gerado ainda.</div>
          ) : (
            <div className="space-y-2">
              {lista.data.itens.map((p) => (
                <div key={p.nome} className="rounded-lg border border-border p-3 text-sm">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-medium">{dataHora(p.gerado_em)}</span>
                    <span className="text-xs text-muted">
                      {p.gerado_por}
                      {p.conteudo && ` · ${num(p.conteudo.conversas)} conversas · ${num(p.conteudo.itens)} itens · ~${num(p.conteudo.tokens_estimados)} tokens`}
                    </span>
                  </div>
                  <div className="mt-2 flex flex-wrap items-center gap-2">
                    <a className="btn px-2 py-0.5 text-xs" href={urlPacoteMarkdown(p.nome)}>
                      <Download className="size-3" /> {p.nome}.zip <span className="text-faint">{tamanho(p.bytes)}</span>
                    </a>
                    <span className="text-xs text-faint">comece pelo LEIAME.md e pelo 00-indice.md</span>
                  </div>
                  <div className="mt-1.5 break-all font-mono text-[0.625rem] text-faint" title="SHA-256 do manifesto">
                    manifesto {p.manifesto_sha256}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
