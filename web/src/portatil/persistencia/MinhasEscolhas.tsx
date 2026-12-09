import { baixar } from "@/lib/baixar";
import { Download, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { armazemDoPacote } from "./armazem";

/** Guardar e levar as escolhas de quem abre o pacote (filtros salvos, combinados, histórico da busca, arranjo das abas, preferências): ficam neste
 * navegador, por pacote (`armazem.ts`); o arquivo é a cópia de segurança e o jeito de levar para outro computador. */
export default function MinhasEscolhas({ pacote }: { pacote: string }) {
  const arquivo = useRef<HTMLInputElement>(null);
  const [mensagem, setMensagem] = useState<string | null>(null);
  const armazem = armazemDoPacote();
  if (!armazem) return null;
  const aviso = mensagem ?? armazem.situacao.aviso;

  const exportar = () => {
    baixar(new Blob([armazem.exportar()], { type: "application/json" }), `analise-${pacote}.json`);
  };
  const importar = async (f: File | undefined) => {
    if (!f) return;
    const erro = await armazem.importar(await f.text());
    if (erro) return setMensagem(erro);
    window.location.reload(); // a interface relê as preferências e os filtros do que acabou de entrar
  };

  return (
    <section className="mt-4 border-t border-border px-2 pt-3" aria-label="Minhas escolhas">
      <div className="text-xs font-medium uppercase tracking-wider text-faint">Minhas escolhas</div>
      <p className="mt-1 text-xs text-faint">Filtros salvos, histórico da busca, arranjo das abas e preferências ficam neste navegador, só para este pacote.</p>
      {aviso && (
        <p className="mt-1 text-xs text-warn" role="status">
          {aviso}
        </p>
      )}
      <div className="mt-2 flex flex-wrap gap-1">
        <button
          className="btn btn-ghost px-2 py-1 text-xs"
          onClick={exportar}
          title="Baixar um arquivo com as escolhas deste pacote, para guardar ou levar a outro computador"
        >
          <Download className="size-3.5" /> Levar
        </button>
        <button
          className="btn btn-ghost px-2 py-1 text-xs"
          onClick={() => arquivo.current?.click()}
          title="Trazer as escolhas de um arquivo baixado deste pacote"
        >
          <Upload className="size-3.5" /> Trazer
        </button>
        <input
          ref={arquivo}
          type="file"
          accept="application/json,.json"
          className="hidden"
          aria-label="Escolhas em arquivo (.json)"
          onChange={(x) => void importar(x.target.files?.[0])}
        />
      </div>
    </section>
  );
}
