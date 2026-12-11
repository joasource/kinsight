import { ExternalLink, Info, Paperclip } from "lucide-react";
import { Link } from "react-router-dom";
import { urlAnexo, urlImagemAnexo } from "@/api/client";
import type { AnexoNota, NotaCompleta } from "@/api/types";
import { MenuMarcadores } from "@/components/AcoesLote";
import { ChipsMarcadores } from "@/components/Marcadores";
import { RelBadge } from "@/components/ui";
import { dataHora, dicaUtc, tamanho } from "@/lib/format";
import { SeloOrigem } from "@/pages/emails/Lista";

function Anexo({ n }: { n: AnexoNota }) {
  const nome = n.nome || `${n.tipo} #${n.id}`;
  if (!n.tem_arquivo)
    return (
      <span className="chip max-w-64 gap-1.5 border border-border-strong opacity-60" title="O arquivo não está no caso (só o registro do anexo)">
        <Paperclip className="size-3.5 shrink-0" />
        <span className="truncate">{nome}</span>
      </span>
    );
  if (n.tipo === "imagem")
    return (
      <a href={urlAnexo(n.id)} target="_blank" rel="noreferrer" title={`${nome}${n.sha256 ? ` · SHA-256 ${n.sha256}` : ""}`} data-testid="nota-imagem">
        <img src={urlImagemAnexo(n)} alt={nome} loading="lazy" className="max-h-56 max-w-full rounded-lg border border-border object-contain" />
      </a>
    );
  return (
    <a
      className="chip max-w-64 gap-1.5 border border-border-strong hover:bg-surface-3"
      href={urlAnexo(n.id)}
      target="_blank"
      rel="noreferrer"
      title={n.sha256 ? `SHA-256 ${n.sha256}` : undefined}
    >
      <Paperclip className="size-3.5 shrink-0" />
      <span className="truncate">{nome}</span>
      {n.tamanho != null && <span className="text-faint">{tamanho(n.tamanho)}</span>}
    </a>
  );
}

/** A nota aberta: título, texto inteiro com as quebras, data (aproximada: é a do arquivo no zip), anexos, origem e marcadores. */
export default function Nota({
  n,
  podeEditar,
  onTirar,
  onInfo,
}: {
  n: NotaCompleta;
  podeEditar: boolean;
  onTirar: (nome: string) => void;
  onInfo: () => void;
}) {
  return (
    <article className="min-h-0 flex-1 space-y-3 overflow-y-auto p-4" aria-label="Nota aberta">
      <header className="space-y-2">
        <h2 className="break-words text-lg font-semibold">{n.titulo}</h2>
        <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted">
          <span title={dicaUtc(n.ts_utc)}>{dataHora(n.ts_utc, true)}</span>
          {n.data_aproximada && (
            <SeloOrigem tom="aviso" titulo={n.aviso_data ?? "A data é a do arquivo dentro do zip"}>
              data aproximada
            </SeloOrigem>
          )}
          {n.apagada && <SeloOrigem tom="perigo">apagada</SeloOrigem>}
          <span>· {n.conta}</span>
          <span>· item #{n.id}</span>
          <RelBadge n={n.relevancia ?? n.relevancia_ia} compacto />
          <ChipsMarcadores nomes={n.marcadores} onTirar={podeEditar ? onTirar : undefined} />
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <MenuMarcadores ids={[n.id]} desligado={!podeEditar} dica="Põe ou tira marcadores desta nota" />
          <Link className="btn btn-ghost px-2 py-1 text-xs text-accent" to={`/analise?conteudo=notas&audio=${n.id}`}>
            <ExternalLink className="size-3.5" /> Abrir na Análise
          </Link>
          <button className="btn btn-ghost px-2 py-1 text-xs" onClick={onInfo}>
            <Info className="size-3.5" /> Informações do item
          </button>
        </div>
      </header>
      {n.texto ? (
        <div className="whitespace-pre-wrap break-words text-sm leading-relaxed" data-testid="nota-texto">
          {n.texto}
        </div>
      ) : (
        <p className="text-sm text-faint">Nota sem texto.</p>
      )}
      {n.anexos.length > 0 && (
        <section className="flex flex-wrap items-start gap-2" aria-label="Anexos">
          {n.anexos.map((a) => (
            <Anexo key={a.id} n={a} />
          ))}
        </section>
      )}
      {n.origem.length > 0 && (
        <p className="break-all text-xs text-faint" title={n.sha256 ? `SHA-256 ${n.sha256}` : undefined}>
          Lido de: {n.origem.join("; ")}
        </p>
      )}
    </article>
  );
}
