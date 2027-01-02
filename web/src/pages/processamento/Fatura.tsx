// Senha de fatura: tenta os CPFs/CNPJs do caso do jeito que o e-mail que trouxe o arquivo explica (primeiros dígitos,
// número inteiro, data de nascimento). O analista pode informar números e datas a mais.
import { useState } from "react";
import { ReceiptText } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { previaDe } from "@/api/client";
import { Carregando, Erro, Modal } from "@/components/ui";
import { num } from "@/lib/format";
import { useOperacao } from "./comum";

const linhas = (t: string) =>
  t
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean);

export function TentarFatura({ onClose }: { onClose: () => void }) {
  const [documentos, setDocumentos] = useState("");
  const [datas, setDatas] = useState("");
  const [minutos, setMinutos] = useState(10);
  const previa = useQuery({
    queryKey: ["previa", "senha_fatura", "caso"],
    queryFn: () => previaDe("senha_fatura", {}),
    gcTime: 0,
  });
  const operacao = useOperacao();
  const r = previa.data;
  const temNumero = !!r?.documentos || linhas(documentos).length > 0 || linhas(datas).length > 0;

  return (
    <Modal titulo="Senha de fatura (CPF)" onClose={onClose}>
      <p className="text-sm text-muted">
        Testa os CPFs e CNPJs já conhecidos no caso do jeito que o e-mail que trouxe o arquivo explica (os primeiros dígitos, o número inteiro, a data de
        nascimento). Arquivo sem e-mail recebe os recortes mais comuns.
      </p>
      {previa.isLoading && <Carregando texto="Contando os arquivos protegidos…" />}
      {previa.error && <Erro erro={previa.error} />}
      {r && (
        <div className="mt-3 rounded-lg bg-surface-2 p-3 text-sm">
          {r.protegidos ? (
            <>
              <b>{num(r.protegidos)}</b> arquivo(s) protegido(s) sem senha conhecida, <b>{num(r.com_regra)}</b> com a regra explicada em e-mail.{" "}
              <b>{num(r.documentos)}</b> CPF/CNPJ conhecido(s) no caso.
            </>
          ) : (
            "Nenhum arquivo do caso está protegido por senha sem uma já conhecida."
          )}
        </div>
      )}
      <div className="mt-3 flex flex-col gap-2 text-sm">
        <label className="flex flex-col gap-1">
          CPF/CNPJ a mais (um por linha, opcional)
          <textarea className="input" rows={2} value={documentos} onChange={(e) => setDocumentos(e.target.value)} />
        </label>
        <label className="flex flex-col gap-1">
          Datas de nascimento (dd/mm/aaaa, uma por linha, opcional)
          <textarea className="input" rows={2} value={datas} onChange={(e) => setDatas(e.target.value)} />
        </label>
        <label className="flex items-center gap-2">
          Prazo por arquivo (minutos)
          <input
            type="number"
            className="input w-20"
            min={1}
            max={1440}
            value={minutos}
            onChange={(e) => setMinutos(Math.max(1, Math.min(1440, Number(e.target.value) || 1)))}
          />
        </label>
      </div>
      <div className="mt-4 flex justify-end gap-2">
        <button className="btn" onClick={onClose}>
          Cancelar
        </button>
        <button
          className="btn btn-primary"
          disabled={!r?.protegidos || !temNumero || operacao.isPending}
          onClick={() =>
            operacao.mutate({ operacao: "senha_fatura", parametros: { documentos: linhas(documentos), datas: linhas(datas), minutos } }, { onSuccess: onClose })
          }
        >
          <ReceiptText className="size-4" /> Tentar
        </button>
      </div>
    </Modal>
  );
}
