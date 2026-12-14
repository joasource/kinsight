import { ClipboardPaste } from "lucide-react";
import { useEffect, useRef } from "react";
import { useToast } from "@/components/ui";

/**
 * A imagem colada vira arquivo. O que vem de um print ou de "copiar imagem" não tem nome de verdade ("image.png" ou
 * nenhum), e o nome fica no registro da busca: diz-se que foi colada.
 */
export function arquivoColado(dados: Blob, nome = "") {
  if (nome && !/^image\.\w+$/i.test(nome)) return new File([dados], nome, { type: dados.type });
  return new File([dados], `imagem colada.${dados.type.split("/")[1] || "png"}`, { type: dados.type });
}

/**
 * Ctrl+V com uma imagem, em qualquer ponto da tela. Texto colado num campo segue normal, porque só a imagem é tomada
 * aqui. Numa página (``naPagina``), não vale enquanto há uma janela aberta por cima: a colagem é dela ou de ninguém.
 */
export function useColarImagem(ativo: boolean, usar: (f: File) => void, naPagina = false) {
  const atual = useRef(usar);
  atual.current = usar;
  useEffect(() => {
    if (!ativo) return;
    const colar = (e: ClipboardEvent) => {
      if (naPagina && document.querySelector(".k-modal")) return;
      const img = [...(e.clipboardData?.files ?? [])].find((f) => f.type.startsWith("image/"));
      if (!img) return;
      e.preventDefault();
      atual.current(arquivoColado(img, img.name));
    };
    document.addEventListener("paste", colar);
    return () => document.removeEventListener("paste", colar);
  }, [ativo, naPagina]);
}

/**
 * Para quem não tem Ctrl+V (celular). Só aparece em página segura (https ou localhost), onde o navegador deixa ler a
 * área de transferência. Fica dentro da área de soltar a foto, por isso o clique não sobe (abriria a escolha de arquivo).
 */
export function BotaoColarImagem({ usar, desativado }: { usar: (f: File) => void; desativado?: boolean }) {
  const toast = useToast();
  if (!navigator.clipboard?.read) return null;
  const colar = async () => {
    try {
      for (const item of await navigator.clipboard.read()) {
        const tipo = item.types.find((t) => t.startsWith("image/"));
        if (tipo) return usar(arquivoColado(await item.getType(tipo)));
      }
      toast("Não há imagem na área de transferência", "erro");
    } catch {
      toast("O navegador não deixou ler a área de transferência: use Ctrl+V", "erro");
    }
  };
  return (
    <button
      type="button"
      className="btn mt-1 px-2 py-1 text-xs"
      disabled={desativado}
      onClick={(e) => {
        e.stopPropagation();
        void colar();
      }}
    >
      <ClipboardPaste className="size-3.5" /> Colar imagem
    </button>
  );
}
