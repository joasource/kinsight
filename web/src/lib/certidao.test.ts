import { describe, expect, it } from "vitest";
import casos from "./certidao.casos.json";
import { estiloDaLinha, htmlDoTexto } from "./certidao";

describe("estiloDaLinha (mesma tabela do servidor)", () => {
  for (const c of casos) {
    it(c.linha.slice(0, 40) || "vazia", () => {
      expect(estiloDaLinha(c.linha)).toEqual({ estilo: c.estilo, recuo: c.recuo, negrito: c.negrito });
    });
  }
});

describe("htmlDoTexto", () => {
  it("negrito no rótulo, hash em monoespaçada e escapa o que o analista digitou", () => {
    const hash = "ab".repeat(64);
    const html = htmlDoTexto(`CERTIDÃO X\n\na) INTEGRIDADE: <b>ok</b> & fim;\n    ${hash} — confere`);
    expect(html).toContain("<b>CERTIDÃO X</b>");
    expect(html).toContain("<b>a) INTEGRIDADE:</b> &lt;b&gt;ok&lt;/b&gt; &amp; fim;");
    expect(html).toContain(`font-family:Consolas,'Courier New',monospace;font-size:8pt">${hash} — confere</span>`);
    expect(html).toContain("margin:10pt 0 0 0");
    expect(html).toContain("1.40cm");
  });
});
