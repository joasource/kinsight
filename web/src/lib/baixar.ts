/** Entrega um arquivo gerado no navegador. O endereço do blob é liberado depois, para o navegador já ter começado a baixar. */
export function baixar(blob: Blob, nome: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = nome;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
