import { assentar, expect, test } from "./apoio";

// O caso sintético tem um grupo sem identidade com uma sugestão de documento gravada sem nome (servidor_e2e.py).
test("a sugestão de documento mostra o nome lido e abre o documento", async ({ page }) => {
  await page.goto("/rostos");
  await assentar(page);
  await page.getByRole("button", { name: /documento: Fulana Exemplo Sintética/ }).click();
  await page.getByRole("button", { name: "Ver documento" }).click();
  const tela = page.getByRole("dialog", { name: /Mídia do item/ });
  await expect(tela.getByText("Texto extraído")).toBeVisible();
  await expect(tela.getByText("CARTEIRA DE IDENTIDADE")).toBeVisible();
  await expect(tela.getByRole("link", { name: "Abrir na Análise" })).toBeVisible();
  await assentar(page);
  await page.screenshot({ path: `e2e/.sessao/documento-${page.viewportSize()!.width}.png` });
  await page.keyboard.press("Escape");
  await expect(tela).toBeHidden();
});
