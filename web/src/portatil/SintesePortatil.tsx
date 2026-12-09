import { useSearchParams } from "react-router-dom";
import { Segmentado } from "@/components/ui";
import { AbaDossies } from "@/pages/sintese/Dossies";
import { AbaFatos } from "@/pages/sintese/Fatos";
import { AbaFios } from "@/pages/sintese/Fios";
import { AbaLinhaDoTempo } from "@/pages/sintese/LinhaDoTempo";
import { AbaTemas } from "@/pages/sintese/Temas";
import { conversaDoItem, enderecoLeitor } from "./Destinos";
import type { ManifestoPacote } from "./manifesto";

type Aba = "dossies" | "fatos" | "tempo" | "temas" | "fios";
const ROTULOS: Record<Aba, string> = { dossies: "Dossiês", fatos: "Fatos", tempo: "Linha do tempo", temas: "Temas", fios: "Fios abertos" };

// Síntese da IA do pacote: as abas da interface, só leitura. Fatos e Linha do tempo sempre (recalculados sobre o recorte);
// Temas, Fios e Dossiês só no pacote do caso inteiro (export/portatil/sintese.py). A aba vem da URL, como na interface.
export default function SintesePortatil({ m }: { m: ManifestoPacote }) {
  const [sp, setSp] = useSearchParams();
  const abas = (m.sintese_abas ?? ["fatos", "tempo"]) as Aba[];
  const pedida = sp.get("aba") as Aba | null;
  const aba = pedida && abas.includes(pedida) ? pedida : abas[0];
  const conversa = sp.get("conversa") ? Number(sp.get("conversa")) : null;
  const tema = sp.get("tema") ? Number(sp.get("tema")) : null;
  const parametros = (patch: Record<string, string | null>) =>
    setSp(
      (atual) => {
        const n = new URLSearchParams(atual);
        for (const [k, v] of Object.entries(patch)) {
          if (v == null) n.delete(k);
          else n.set(k, v);
        }
        return n;
      },
      { replace: true },
    );
  const abrir = (item: number) => {
    const c = conversaDoItem(item);
    if (c) window.location.assign(enderecoLeitor(c, item));
  };
  return (
    <div className="-m-4 md:-m-8">
      <header className="border-b border-border px-6 py-3">
        <h1 className="text-xl font-semibold tracking-tight">Síntese da IA</h1>
        <p className="mt-0.5 text-sm text-muted">
          Redigida pela IA, só do que está neste pacote. São sugestões: vale o que o analista confirmou.
          {!abas.includes("temas") && " Temas, fios e dossiês descrevem o caso inteiro e só vão no pacote do caso inteiro."}
        </p>
      </header>
      <div className="flex items-center gap-3 border-b border-border px-6 py-2">
        <Segmentado<Aba>
          valor={aba}
          onChange={(v) => parametros({ aba: v === abas[0] ? null : v, tema: null, conversa: null })}
          opcoes={abas.map((v) => ({ valor: v, rotulo: ROTULOS[v] }))}
        />
      </div>
      <div className="flex min-h-0 flex-1 flex-col">
        {aba === "dossies" && <AbaDossies sel={conversa} setSel={(id) => parametros({ conversa: String(id) })} onAudio={abrir} onGerar={() => undefined} />}
        {aba === "fatos" && <AbaFatos onAudio={abrir} />}
        {aba === "tempo" && <AbaLinhaDoTempo onAudio={abrir} />}
        {aba === "temas" && <AbaTemas sel={tema} setSel={(id) => parametros({ tema: String(id) })} onAudio={abrir} />}
        {aba === "fios" && <AbaFios onAudio={abrir} />}
      </div>
    </div>
  );
}
