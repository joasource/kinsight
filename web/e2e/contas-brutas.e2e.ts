import { assentar, expect, test } from "./apoio";

// A prévia roda de verdade sobre o retorno do Google do caso sintético; a cópia em si é testada no pytest.
test("Fontes: exportar o conteúdo bruto de contas do Google", async ({ page }) => {
  await page.goto("/fontes");
  await assentar(page);
  await page.getByRole("button", { name: "Exportar conteúdo bruto" }).first().click();
  const janela = page.locator(".k-modal");
  await expect(janela.getByRole("checkbox").first()).toBeVisible();
  await expect(janela.getByRole("button", { name: "Exportar", exact: true })).toBeDisabled();
  await janela.getByRole("button", { name: "Conferir" }).click();
  await expect(janela.getByText(/livre no disco/)).toBeVisible();
  await expect(janela.getByRole("button", { name: "Exportar", exact: true })).toBeEnabled();
  const sobra = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(sobra).toBeLessThanOrEqual(0);
});
