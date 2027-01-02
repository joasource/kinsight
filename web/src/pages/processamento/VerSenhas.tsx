// "Ver arquivos" do cartão de senha: cada anexo protegido, o item, a situação e a senha que o abriu. As senhas não
// ficam no cache depois de fechar (gcTime 0) e cada abertura é auditada no servidor.
import { useState } from "react";
import { Copy } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import type { Schemas } from "@/api/types";
import { LinkItem } from "@/components/IrParaItem";
import { Carregando, Erro, Modal, useToast } from "@/components/ui";
import { num } from "@/lib/format";

const SITUACAO: Record<string, string> = { aberto: "Aberto", sem_sucesso: "Não abriu", protegido: "Sem tentativa ou não lido" };

export function VerArquivosSenha({ onClose }: { onClose: () => void }) {
  const [estado, setEstado] = useState("");
  const toast = useToast();
  const consulta = useQuery({
    queryKey: ["senhas-arquivos"],
    queryFn: () => api.get<Schemas["ArquivoProtegido"][]>("/processamento/senhas"),
    gcTime: 0,
    staleTime: Infinity, // cada consulta grava auditoria: não repetir sozinha
    refetchOnWindowFocus: false,
  });
  const linhas = (consulta.data ?? []).filter((l) => !estado || l.estado === estado);

  return (
    <Modal titulo="Arquivos protegidos por senha" onClose={onClose} largura="max-w-4xl">
      {consulta.isLoading && <Carregando texto="Lendo a lista…" />}
      {consulta.error && <Erro erro={consulta.error} />}
      {consulta.data && (
        <>
          <div className="mb-3 flex items-center justify-between gap-3 text-sm">
            <select className="input" aria-label="Situação" value={estado} onChange={(e) => setEstado(e.target.value)}>
              <option value="">Todas as situações</option>
              {Object.entries(SITUACAO).map(([v, rotulo]) => (
                <option key={v} value={v}>
                  {rotulo}
                </option>
              ))}
            </select>
            <span className="text-muted">{num(linhas.length)} arquivo(s)</span>
          </div>
          <table className="w-full text-sm">
            <thead className="text-left text-muted">
              <tr>
                <th className="py-1 pr-3">Item</th>
                <th className="pr-3">Arquivo</th>
                <th className="pr-3">Situação</th>
                <th>Senha</th>
              </tr>
            </thead>
            <tbody>
              {linhas.map((l) => (
                <tr key={l.anexo_id} className="border-t border-border">
                  <td className="py-1 pr-3 whitespace-nowrap">
                    <LinkItem alvo={{ tipo: "item", id: l.item }}>#{l.item}</LinkItem>
                  </td>
                  <td className="pr-3 break-all">{l.nome ?? "(sem nome)"}</td>
                  <td className="pr-3 whitespace-nowrap">{SITUACAO[l.estado] ?? l.estado}</td>
                  <td className="whitespace-nowrap">
                    {l.senha && (
                      <span className="flex items-center gap-1 font-mono">
                        {l.senha}
                        <button
                          type="button"
                          className="btn btn-ghost p-1"
                          aria-label={`Copiar a senha do item ${l.item}`}
                          onClick={() => navigator.clipboard.writeText(l.senha!).then(() => toast("Senha copiada."))}
                        >
                          <Copy className="size-3.5" />
                        </button>
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </Modal>
  );
}
