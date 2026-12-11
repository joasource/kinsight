import { FileText } from "lucide-react";
import { useState } from "react";
import { urlAnexo, urlCapa } from "@/api/client";
import type { Anexo, AudioItem } from "@/api/types";
import { TextoExtraido } from "@/components/TextoMidia";
import { Carregando } from "@/components/ui";
import { tamanho } from "@/lib/format";
import { useDetalhe } from "./Item";

// Documento aberto no visualizador de mídia (modo arquivo, página Arquivos): o navegador não embute o PDF (a página proíbe
// quadros), então o que se mostra é a primeira página (PDF), o texto que o caso já extraiu dele e o botão que abre o
// original numa aba nova (o PDF o navegador lê; DOCX e planilhas ele baixa).

const ehPdf = (n: Anexo) => /pdf/i.test(n.mime ?? "") || /\.pdf$/i.test(n.nome ?? "");

export function DocumentoAberto({ a, anexo, termos }: { a: AudioItem; anexo: Anexo | null; termos: string[] }) {
  const { data: d, isLoading } = useDetalhe(a.id);
  const [semCapa, setSemCapa] = useState(false);
  if (!anexo?.tem_arquivo)
    return (
      <div className="w-[min(36rem,90vw)] rounded-lg bg-surface p-6 text-center text-sm text-muted">
        <FileText className="mx-auto mb-2 size-10 text-faint" />O arquivo não está no caso: só o registro dele foi importado.
      </div>
    );
  const n = d?.anexos?.find((x) => x.id === anexo.id) ?? anexo; // o do detalhe traz o texto extraído
  const tem = (n.extracoes ?? []).some((e) => e.status === "ok" && e.texto);
  return (
    <div className="flex max-h-[84vh] w-[min(52rem,92vw)] flex-col gap-3 rounded-lg bg-surface p-4 text-text">
      <div className="flex items-start gap-3">
        {ehPdf(n) && !semCapa ? (
          <img
            src={urlCapa(n.id)}
            alt=""
            onError={() => setSemCapa(true)}
            className="h-40 w-auto shrink-0 rounded border border-border bg-white object-cover object-top"
          />
        ) : (
          <FileText className="size-12 shrink-0 text-faint" />
        )}
        <div className="min-w-0 flex-1">
          <div className="break-words font-medium">{n.nome || "Documento"}</div>
          <div className="mt-0.5 text-xs text-muted">{[n.mime, n.tamanho != null ? tamanho(n.tamanho) : null].filter(Boolean).join(" · ")}</div>
          <a className="btn mt-2 inline-flex text-xs" href={urlAnexo(n.id)} target="_blank" rel="noopener noreferrer">
            Abrir o arquivo numa aba nova
          </a>
        </div>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto" data-testid="documento-texto">
        {isLoading && !tem ? (
          <Carregando />
        ) : tem ? (
          <TextoExtraido n={n} termos={termos} />
        ) : (
          <p className="text-sm text-muted">Sem texto extraído deste arquivo.</p>
        )}
      </div>
    </div>
  );
}
