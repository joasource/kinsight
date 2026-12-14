import { assentar, expect, test } from "./apoio";

// Só leitura: o caso sintético é dividido com os outros testes, então nada é zerado aqui.
test("Administração › Produtos lista o que dá para zerar", async ({ page }) => {
  await page.goto("/admin");
  await page.getByRole("button", { name: "Produtos" }).click();
  await assentar(page);
  for (const titulo of ["Transcrições por IA", "Texto das mídias", "Busca por significado", "Rostos", "Pergunte à IA", "Reabrir decisões"]) {
    await expect(page.locator(`[data-produto="${titulo}"]`)).toBeVisible();
  }
  const sobra = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(sobra, "largura que sobra para fora da tela").toBeLessThanOrEqual(0);
  await page.screenshot({ path: test.info().outputPath("produtos.png"), fullPage: true });
});
