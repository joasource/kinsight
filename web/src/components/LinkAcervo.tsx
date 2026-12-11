import { Activity, CalendarDays, FolderTree, Images, StickyNote } from "lucide-react";
import { Link, useLocation } from "react-router-dom";
import { paginaDoItem, urlNaPagina } from "@/lib/acervos";
import { emPacote } from "@/lib/pacote";

const ICONES = { arquivos: FolderTree, fotos: Images, atividade: Activity, notas: StickyNote, calendario: CalendarDays } as const;

/** "Abrir em Arquivos / Fotos / Atividade / Notas / Calendário": o item de acervo na página própria dele. Não aparece em itens sem página própria
 *  nem quando a pessoa já está nela. ``curto`` troca "Abrir em X" por "Em X" (cabeçalho do painel de informações). */
export function LinkAcervo({
  app,
  id,
  className,
  curto,
  novaAba,
}: {
  app: string | null | undefined;
  id: number;
  className: string;
  curto?: boolean;
  novaAba?: boolean;
}) {
  const { pathname } = useLocation();
  const p = paginaDoItem(app);
  if (!p || pathname.startsWith(p.rota) || emPacote()) return null; // o Caso portátil não tem as páginas de acervo: o item se vê no Explorador
  const Icone = ICONES[p.conteudo as keyof typeof ICONES];
  return (
    <Link className={className} to={urlNaPagina(p.rota, id)} {...(novaAba ? { target: "_blank", title: `Abrir o item na página ${p.rotulo} (aba nova)` } : {})}>
      <Icone className="size-3.5" /> {curto ? "Em" : "Abrir em"} {p.rotulo}
    </Link>
  );
}
