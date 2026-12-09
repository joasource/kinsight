// Versões da transcrição: qual está em uso, adotar outra ou voltar à original da fonte.
import { useQuery } from "@tanstack/react-query";
import { ArrowLeftRight, Undo2 } from "lucide-react";
import { api } from "@/api/client";
import type { SituacaoTranscricao } from "@/api/types";
import { AdminApagarVersao } from "@/components/AdminAcoes";
import { Carregando, Erro, Modal } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { dataHora, num } from "@/lib/format";

export function VersoesTranscricao({ onAdotar, onClose }: { onAdotar: (versao: string) => void; onClose: () => void }) {
  const { podeEditar } = useAuth();
  const { data: s, error } = useQuery({ queryKey: ["transcricao"], queryFn: () => api.get<SituacaoTranscricao>("/transcricao") });
  // "iped" é o nome interno da versão original, qualquer que seja a fonte do caso.
  const originais = s?.em_uso.iped ?? 0;
  return (
    <Modal titulo="Versões da transcrição" onClose={onClose} largura="max-w-2xl">
      {error ? (
        <Erro erro={error} />
      ) : !s ? (
        <Carregando />
      ) : (
        <>
          <table className="w-full text-sm">
            <thead className="text-left text-xs text-muted">
              <tr>
                <th className="pb-2">Versão</th>
                <th className="pb-2 text-right">Áudios</th>
                <th className="pb-2 text-right">Em uso</th>
                <th />
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              <tr>
                <td className="py-2">Original da fonte</td>
                <td className="py-2 text-right">{num(s.audios)}</td>
                <td className="py-2 text-right">{num(originais)}</td>
                <td className="py-2 text-right">
                  {podeEditar && originais < s.audios && (
                    <button className="btn px-2 py-0.5 text-xs" onClick={() => onAdotar("iped")}>
                      <Undo2 className="size-3" /> Voltar
                    </button>
                  )}
                </td>
              </tr>
              {s.versoes.map((v) => (
                <tr key={v.versao}>
                  <td className="py-2">
                    <span className="break-all">{v.versao}</span>
                    <div className="text-xs text-faint">
                      {num(v.suspeitas)} suspeitas · {num(v.vazias)} sem fala · {dataHora(v.atualizado_em)}
                    </div>
                  </td>
                  <td className="py-2 text-right">{num(v.audios)}</td>
                  <td className="py-2 text-right">{num(s.em_uso[v.versao] ?? 0)}</td>
                  <td className="py-2 text-right">
                    {podeEditar && (
                      <button className="btn px-2 py-0.5 text-xs" onClick={() => onAdotar(v.versao)}>
                        <ArrowLeftRight className="size-3" /> Adotar
                      </button>
                    )}
                    <AdminApagarVersao versao={v.versao} audios={v.audios} emUso={s.em_uso[v.versao] ?? 0} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {!s.versoes.length && <div className="mt-3 text-sm text-muted">Nenhuma transcrição nova ainda.</div>}
          <div className="mt-3 text-xs text-faint">
            {num(s.com_arquivo)} de {num(s.audios)} áudios têm o arquivo localizado. Modelo padrão: {s.modelo_padrao}.
          </div>
        </>
      )}
    </Modal>
  );
}
