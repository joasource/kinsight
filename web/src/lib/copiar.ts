/** Copia o texto para a área de transferência. Fora de https (ex.: acesso por Tailscale) a API do navegador não
 *  existe: usa uma caixa de texto escondida e o comando de copiar, que só funciona dentro do clique. */
export function copiarTexto(texto: string): Promise<boolean> {
  if (navigator.clipboard && window.isSecureContext)
    return navigator.clipboard.writeText(texto).then(
      () => true,
      () => copiarAntigo(texto),
    );
  return Promise.resolve(copiarAntigo(texto));
}

function copiarAntigo(texto: string): boolean {
  const el = document.createElement("textarea");
  el.value = texto;
  el.setAttribute("readonly", "");
  el.style.position = "fixed";
  el.style.opacity = "0";
  document.body.appendChild(el);
  el.select();
  let ok = false;
  try {
    ok = document.execCommand("copy");
  } catch {
    ok = false;
  }
  el.remove();
  return ok;
}

/** Copia uma tabela: formatada (HTML) para colar no Word e em texto com tabulações para o Excel. */
export async function copiarTabela(html: string, texto: string): Promise<boolean> {
  if (window.ClipboardItem && navigator.clipboard?.write && window.isSecureContext) {
    try {
      await navigator.clipboard.write([
        new ClipboardItem({ "text/html": new Blob([html], { type: "text/html" }), "text/plain": new Blob([texto], { type: "text/plain" }) }),
      ]);
      return true;
    } catch {
      /* segue pelo comando de copiar */
    }
  }
  const aoCopiar = (e: ClipboardEvent) => {
    e.preventDefault();
    e.clipboardData?.setData("text/html", html);
    e.clipboardData?.setData("text/plain", texto);
  };
  document.addEventListener("copy", aoCopiar);
  try {
    return document.execCommand("copy");
  } catch {
    return false;
  } finally {
    document.removeEventListener("copy", aoCopiar);
  }
}
