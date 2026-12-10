// Certidão de recebimento do retorno de dados cadastrais do Google: o "Copiar para o Word" monta o HTML do texto que o
// analista editou na janela, com as mesmas regras por linha que o servidor usa no DOCX do relatório
// (src/kinsight/export/google_cadastral.py, estilo_da_linha). As duas implementações conferem a mesma tabela de casos,
// `certidao.casos.json` (certidao.test.ts e tests/test_google_certidao.py); mudou a regra, muda a tabela.

export type EstiloLinha = { estilo: "titulo" | "anexo" | "alinea" | "hash" | "normal"; recuo: number; negrito: string };

const ALINEA = /^([a-z]\) [A-ZÀ-Ý][A-ZÀ-Ý ]*:)/;
const ANEXO = /^ANEXO [IVXLC]+\b/;
const HASH = /^[0-9a-f]{64}(?:[0-9a-f]{64})?\b/;

export function estiloDaLinha(linha: string): EstiloLinha {
  const semInicio = linha.replace(/^ +/, "");
  const recuo = linha.length - semInicio.length;
  const texto = semInicio.trimEnd();
  if (!texto) return { estilo: "normal", recuo: 0, negrito: "" };
  if (ANEXO.test(texto)) return { estilo: "anexo", recuo, negrito: texto };
  if (recuo === 0 && texto.startsWith("CERTIDÃO") && texto === texto.toUpperCase()) return { estilo: "titulo", recuo: 0, negrito: texto };
  const m = ALINEA.exec(texto);
  if (m) return { estilo: "alinea", recuo, negrito: m[1] };
  if (HASH.test(texto)) return { estilo: "hash", recuo, negrito: "" };
  return { estilo: "normal", recuo, negrito: "" };
}

const escapar = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

/** HTML para colar no Word: um parágrafo por linha (linha em branco = espaço entre parágrafos), negrito no título, nos
 *  anexos e no rótulo das alíneas, hashes em fonte monoespaçada, recuo pelos espaços do começo. */
export function htmlDoTexto(texto: string): string {
  const partes: string[] = [];
  let espaco = false;
  for (const linha of texto.replace(/\r\n?/g, "\n").split("\n")) {
    const e = estiloDaLinha(linha);
    const t = linha.trim();
    if (!t) {
      espaco = true;
      continue;
    }
    const estilos = [`margin:${espaco && partes.length ? "10pt" : "0"} 0 0 ${e.recuo ? `${(e.recuo * 0.35).toFixed(2)}cm` : "0"}`];
    if (e.estilo === "normal" || e.estilo === "alinea") estilos.push("text-align:justify");
    if (e.estilo === "titulo") estilos.push("text-align:center");
    const resto = t.slice(e.negrito.length);
    let corpo = (e.negrito ? `<b>${escapar(e.negrito)}</b>` : "") + escapar(resto);
    if (e.estilo === "hash") corpo = `<span style="font-family:Consolas,'Courier New',monospace;font-size:8pt">${corpo}</span>`;
    partes.push(`<p style="${estilos.join(";")}">${corpo}</p>`);
    espaco = false;
  }
  return `<div style="font-family:Arial,sans-serif;font-size:11pt">${partes.join("")}</div>`;
}
