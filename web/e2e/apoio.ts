import { expect, test as base, type Page } from "@playwright/test";

// 404 que fazem parte do funcionamento: a interface pede e trata a falta.
const ESPERADOS = [
  /\/api\/anexos\/\d+\/miniatura/, // as fotos sintéticas da fototeca do iCloud não são imagens que o servidor consiga reduzir (a página mostra o aviso)
  /\/api\/anexos\/\d+\/imagem/, // o visualizador pede a cópia JPEG do HEIC; o HEIC sintético da fototeca é só bytes de mentira (sem pillow-heif no ambiente)
  /\/api\/anexos\/\d+\/capa/, // documento sem miniatura (o PDF sintético não tem página para desenhar)
  /\/api\/transcricao\/importar\/previa/, // idem para Importar transcrições (outro caso, 400)
  /\/api\/marcadores\/importar\/previa/, // o teste de Importar marcas manda de propósito um arquivo de outro caso (400)
];

/** Anota tudo o que não deveria acontecer numa página que abriu bem: erro de JavaScript, erro no console,
 * resposta 5xx de qualquer endereço e 4xx da API. */
export function vigiar(page: Page): string[] {
  const problemas: string[] = [];
  page.on("pageerror", (e) => problemas.push(`erro de JavaScript: ${e.message}`));
  page.on("console", (m) => {
    // "Failed to load resource" repete a resposta, já anotada abaixo com o endereço.
    // O quadro do e-mail em HTML é um sandbox sem `allow-scripts` de propósito: o Chromium avisa quando o próprio
    // Playwright tenta injetar nele o script de apoio (prova de que script ali não roda).
    if (m.text().startsWith("Blocked script execution in 'about:srcdoc'")) return;
    if (m.type() === "error" && !m.text().startsWith("Failed to load resource")) problemas.push(`console: ${m.text().slice(0, 300)}`);
  });
  page.on("response", (r) => {
    const caminho = new URL(r.url()).pathname;
    if (ESPERADOS.some((e) => e.test(caminho))) return;
    if (r.status() >= 500 || (r.status() >= 400 && caminho.startsWith("/api/"))) problemas.push(`HTTP ${r.status()} em ${caminho}`);
  });
  return problemas;
}

/** `test` com a vigia ligada: o teste falha se a página registrar qualquer problema, mesmo que o resto passe. */
export const test = base.extend<{ problemas: string[] }>({
  problemas: [
    async ({ page }, usar) => {
      const problemas = vigiar(page);
      await usar(problemas);
      expect(problemas, "problemas registrados pela página").toEqual([]);
    },
    { auto: true },
  ],
});

export { expect };

export const celular = (page: Page) => (page.viewportSize()?.width ?? 0) < 768;

/** Espera a página assentar: sem pedidos em andamento e sem "Carregando…" na tela. */
export async function assentar(page: Page) {
  await page.waitForLoadState("networkidle");
  await expect(page.getByText("Carregando…").locator("visible=true")).toHaveCount(0);
}

// No PC, relevância, marcador e Análise da IA ficam no painel "Filtros ▾" da barra; abre se ainda não estiver aberto (no celular não existe).
export async function filtros(page: Page) {
  const botao = page.locator("[data-menufiltros]");
  if ((await botao.isVisible()) && (await botao.getAttribute("aria-expanded")) !== "true") await botao.click();
}
