import { assentar, celular, expect, test } from "./apoio";

// O caso sintético é dividido com os outros testes: o token é limitado, leva o nome do projeto do navegador (PC e
// celular rodam no mesmo servidor) e termina revogado.
test("Administração › Tokens: criar, ver a chave, editar, pausar e revogar", async ({ page }) => {
  const nome = `E2E ${celular(page) ? "celular" : "pc"} ${Date.now()}`;
  await page.goto("/admin");
  await page.getByRole("button", { name: "Tokens" }).click();
  await assentar(page);
  for (const secao of ["Tokens", "Quem lê o quê", "O que cada token leu"]) {
    await expect(page.getByRole("heading", { name: secao, exact: true })).toBeVisible();
  }

  await page.getByRole("button", { name: "Novo token" }).click();
  await page.getByPlaceholder("Onde vai ser usado", { exact: false }).fill(nome);
  await page.getByRole("radio", { name: /Limitado/ }).check();
  await page.getByRole("group", { name: "Casos" }).getByRole("checkbox", { name: "Caso E2E" }).check();
  await page.getByRole("button", { name: "Criar token" }).click();
  await expect(page.locator("[data-chave]")).toContainText("kst_");
  await page.getByRole("button", { name: "Já copiei" }).click();

  const linha = page.locator(`tr[data-token="${nome}"]`);
  await expect(linha).toContainText("Ativo");
  await linha.getByRole("button", { name: "Editar" }).click();
  await page.getByRole("checkbox", { name: "Vozes e rostos" }).check();
  await page.getByRole("button", { name: "Salvar" }).click();
  await expect(linha).toContainText("vozes e rostos");

  await linha.getByRole("button", { name: "Pausar" }).click();
  await expect(linha).toContainText("Pausado");
  await assentar(page);
  const sobra = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(sobra, "largura que sobra para fora da tela").toBeLessThanOrEqual(0);
  await page.screenshot({ path: test.info().outputPath("tokens.png"), fullPage: true });

  await linha.getByRole("button", { name: "Revogar" }).click();
  await page.locator(".k-modal").getByRole("button", { name: "Revogar" }).click();
  await expect(linha).toContainText("Revogado");
});
