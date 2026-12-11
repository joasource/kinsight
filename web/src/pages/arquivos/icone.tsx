import { File, FileText, Film, Folder, Image, Music } from "lucide-react";

/** Ícone do arquivo pelo tipo do item. */
export function IconeArquivo({ tipo, className = "size-4 shrink-0 text-muted" }: { tipo: string; className?: string }) {
  const I = tipo === "pasta" ? Folder : tipo === "imagem" ? Image : tipo === "video" ? Film : tipo === "audio" ? Music : tipo === "documento" ? FileText : File;
  return <I className={tipo === "pasta" ? "size-4 shrink-0 text-accent" : className} aria-hidden />;
}
