import { assentar, celular, expect, test } from "./apoio";

// Documento com texto maior que o limite da tela: vai só o começo, e a busca na conversa ainda acha o que ficou de
// fora (quem responde é o servidor).
test("Texto cortado: Conversas avisa e a busca acha o fim do documento", async ({ page }) => {
  test.skip(celular(page), "a busca na conversa de Conversas é a do PC");
  await page.goto("/conversas");
  await assentar(page);
  await page.getByText("Grupo da obra").first().click();
  await expect(page.getByText(/Só o começo: o texto inteiro tem/).first()).toBeVisible();
  await page.getByPlaceholder("Destacar na conversa…").fill("xilofonecortado");
  await expect(page.getByTestId("contador-busca")).toHaveText("1 de 1");
});

test("Texto cortado: Leitor avisa e a busca acha o fim do documento", async ({ page }) => {
  await page.goto("/leitor?caso=caso-e2e");
  await assentar(page);
  await page.getByText("Grupo da obra").first().click();
  await expect(page.getByText(/Só o começo: o texto inteiro tem/)).toBeVisible();
  await page.locator(celular(page) ? "#buscaMsgM" : "#buscaMsg").fill("xilofonecortado");
  await expect(page.locator(celular(page) ? "#buscaInfoM" : "#buscaInfo")).toHaveText("1/1");
});
