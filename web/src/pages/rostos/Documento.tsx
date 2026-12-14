import { ExternalLink } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import type { DocumentoDaSugestao } from "@/api/types";
import { msgErro } from "@/components/Rostos";
import { useToast } from "@/components/ui";
import { nomeFonte, useFontes } from "@/lib/fontes";
import { useDetalhe } from "@/pages/analise/Item";
import { MidiaAberta, midiasDoItem } from "@/pages/analise/Midia";

/** O documento de uma sugestão em tela cheia, no visualizador da Análise, já com o texto lido ao lado. */
export function DocumentoDaSugestaoAberto({ doc, nome, onClose }: { doc: DocumentoDaSugestao; nome: string | null; onClose: () => void }) {
  const toast = useToast();
  const { porId } = useFontes();
  const { data: item, error } = useDetalhe(doc.audio_id);
  const [k, setK] = useState<number | null>(null);
  useEffect(() => {
    if (!error) return;
    toast(msgErro(error), "erro");
    onClose();
  }, [error, toast, onClose]);
  if (!item) return null;
  const inicial = Math.max(
    midiasDoItem(item).findIndex((m) => m.anexo?.id === doc.anexo_id),
    0,
  );
  return (
    <MidiaAberta
      itens={[item]}
      aberta={{ item: item.id, k: k ?? inicial }}
      total={1}
      termos={nome?.split(" ").filter((p) => p.length > 2) ?? []}
      nomeFonte={(id) => nomeFonte(porId.get(id), id)}
      temMais={false}
      onMais={() => undefined}
      onTrocar={(a) => setK(a.k)}
      onClose={onClose}
      info
      acoes={
        <Link className="btn btn-ghost px-2 py-0.5 text-xs text-white" to={`/analise?audio=${item.id}`} title="Abrir o item na Análise">
          <ExternalLink className="size-3.5" /> Abrir na Análise
        </Link>
      }
    />
  );
}
