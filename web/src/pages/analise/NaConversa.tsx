import { MessageSquareShare } from "lucide-react";
import { Link } from "react-router-dom";
import type { AudioItem } from "@/api/types";
import { ehItemDeAcervo } from "@/lib/acervos";

// Atalho da tabela e da galeria da Análise: abre a conversa já na mensagem do item (aba nova, para não perder o
// resultado, a seleção e a rolagem). Não aparece para item sem conversa (ex.: arquivo solto do aparelho).
// O clique não pode chegar à linha/célula (selecionaria o item; o duplo clique abriria a mídia).

export function NaConversa({ a, className }: { a: AudioItem; className?: string }) {
  if (a.conversa_id == null || ehItemDeAcervo(a.app)) return null; // acervo não é conversa: ele se vê na página do acervo (LinkAcervo)
  const parar = (e: React.SyntheticEvent) => e.stopPropagation();
  return (
    <Link
      to={`/conversas/${a.conversa_id}?audio=${a.id}`}
      target="_blank"
      onClick={parar}
      onDoubleClick={parar}
      onContextMenu={parar}
      title="Ir para a mensagem na conversa (aba nova)"
      aria-label={`Abrir o item ${a.id} na conversa`}
      className={className ?? "shrink-0 rounded p-0.5 text-faint hover:bg-accent-soft hover:text-accent"}
    >
      <MessageSquareShare className="size-3.5" />
    </Link>
  );
}
