import { AudioLines, File, FileText, Image, Video } from "lucide-react";
import { useState } from "react";
import { urlMiniatura } from "@/api/client";
import type { GrupoRepetido } from "@/api/types";

const ICONE: Record<string, typeof File> = { audio: AudioLines, imagem: Image, video: Video, documento: FileText };

export function Miniatura({ g }: { g: GrupoRepetido }) {
  const [falhou, setFalhou] = useState(false);
  const Icone = ICONE[g.tipo] ?? File;
  const temImagem = g.anexo && g.anexo.tipo !== "audio" && !falhou;
  return (
    <span className="flex size-11 shrink-0 items-center justify-center overflow-hidden rounded-md bg-surface-3 text-muted">
      {temImagem ? (
        <img src={urlMiniatura(g.anexo!.id)} alt="" loading="lazy" className="size-full object-cover" onError={() => setFalhou(true)} />
      ) : (
        <Icone className="size-5" />
      )}
    </span>
  );
}
