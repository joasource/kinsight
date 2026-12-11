import { ExternalLink, Info, Repeat } from "lucide-react";
import { Link } from "react-router-dom";
import type { EventoAcervo } from "@/api/types";
import { MenuMarcadores } from "@/components/AcoesLote";
import { ChipsMarcadores } from "@/components/Marcadores";
import { RelBadge } from "@/components/ui";
import { SeloOrigem } from "@/pages/emails/Lista";
import { diaExtenso } from "./dias";

/** Quando o evento acontece, em palavras: "dia inteiro", "20:00–23:30", ou os dias de um evento de vários dias. */
export function quando(e: EventoAcervo): string {
  if (!e.dia) return "sem data";
  if (e.dia_inteiro) return e.fim_dia ? `${diaExtenso(e.dia)} até ${diaExtenso(e.fim_dia)} (dia inteiro)` : `${diaExtenso(e.dia)} (dia inteiro)`;
  const ini = `${diaExtenso(e.dia)}, ${e.hora}`;
  if (e.fim_dia) return `${ini} até ${diaExtenso(e.fim_dia)}, ${e.fim_hora}`;
  return e.fim_hora ? `${ini}–${e.fim_hora}` : ini;
}

function Campo({ rotulo, children }: { rotulo: string; children: React.ReactNode }) {
  return (
    <div className="flex gap-2 text-sm">
      <span className="w-28 shrink-0 text-faint">{rotulo}</span>
      <span className="min-w-0 break-words">{children}</span>
    </div>
  );
}

/** O evento aberto: título, quando, local, participantes, descrição, calendário, recorrência (só descrita), origem e marcadores. */
export default function Evento({
  e,
  podeEditar,
  onTirar,
  onInfo,
}: {
  e: EventoAcervo;
  podeEditar: boolean;
  onTirar: (nome: string) => void;
  onInfo: () => void;
}) {
  return (
    <article className="min-h-0 flex-1 space-y-3 overflow-y-auto p-4" aria-label="Evento aberto">
      <header className="space-y-2">
        <h2 className="break-words text-lg font-semibold">{e.titulo}</h2>
        <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted">
          <span title={e.ts_utc ? `${e.ts_utc} (UTC)` : undefined} data-testid="evento-quando">
            {quando(e)}
          </span>
          {e.apagado && <SeloOrigem tom="perigo">apagado</SeloOrigem>}
          {e.status && e.status !== "CONFIRMED" && <SeloOrigem tom="aviso">{e.status.toLowerCase()}</SeloOrigem>}
          {e.excecao && <SeloOrigem titulo="Alteração de uma ocorrência de um evento que se repete">exceção da série</SeloOrigem>}
          <span>· item #{e.id}</span>
          <RelBadge n={e.relevancia ?? e.relevancia_ia} compacto />
          <ChipsMarcadores nomes={e.marcadores} onTirar={podeEditar ? onTirar : undefined} />
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <MenuMarcadores ids={[e.id]} desligado={!podeEditar} dica="Põe ou tira marcadores deste evento" />
          <Link className="btn btn-ghost px-2 py-1 text-xs text-accent" to={`/analise?conteudo=calendario&audio=${e.id}`}>
            <ExternalLink className="size-3.5" /> Abrir na Análise
          </Link>
          <button className="btn btn-ghost px-2 py-1 text-xs" onClick={onInfo}>
            <Info className="size-3.5" /> Informações do item
          </button>
        </div>
      </header>
      <div className="space-y-1.5">
        {e.local && <Campo rotulo="Local">{e.local}</Campo>}
        {e.organizador && <Campo rotulo="Organizador">{e.organizador}</Campo>}
        {e.participantes.length > 0 && <Campo rotulo="Participantes">{e.participantes.join(", ")}</Campo>}
        <Campo rotulo="Calendário">
          {e.calendario} · {e.conta}
        </Campo>
        {e.repete && (
          <Campo rotulo="Repete">
            <span className="inline-flex items-center gap-1" title={e.repete}>
              <Repeat className="size-3.5" /> {e.repete_texto}
            </span>
          </Campo>
        )}
        {e.meet && (
          <Campo rotulo="Reunião online">
            <span className="break-all">{e.meet}</span>
          </Campo>
        )}
      </div>
      {e.descricao && (
        <div className="whitespace-pre-wrap break-words text-sm leading-relaxed" data-testid="evento-descricao">
          {e.descricao}
        </div>
      )}
      {e.origem.length > 0 && <p className="break-all text-xs text-faint">Lido de: {e.origem.join("; ")}</p>}
    </article>
  );
}
