import { assentar, celular, expect, test } from "./apoio";

// Ler formato dos arquivos pelo botão de Fontes: no PC, da contagem ao resultado; no celular, só que a janela cabe
// (o caso é o mesmo e o PC já leu tudo).
test("Formatos: janela em Fontes e leitura", async ({ page }) => {
  await page.goto("/fontes");
  await assentar(page);
  await page.getByRole("button", { name: "Ler formatos" }).click();
  const previa = page.getByTestId("previa-formatos");
  await expect(previa).toBeVisible();
  const largura = page.viewportSize()!.width;
  const caixa = (await previa.boundingBox())!;
  expect(caixa.x).toBeGreaterThanOrEqual(0);
  expect(caixa.x + caixa.width).toBeLessThanOrEqual(largura + 1);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
  if (celular(page)) return;

  await page.getByRole("button", { name: /Ler [\d.]+ arquivo/ }).click();
  await expect(page).toHaveURL(/\/tarefas\/\d+/);
  await expect(page.getByText("Não abriram").filter({ visible: true }).first()).toBeVisible({ timeout: 30_000 });
});
