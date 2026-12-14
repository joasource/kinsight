import { assentar, expect, test } from "./apoio";

// A Análise só existe no computador. O caso sintético não tem nudez: a contagem da faceta é simulada.
test("Análise: filtrar pela prioridade de revisão desfoca as imagens", async ({ page }) => {
  test.skip(test.info().project.name === "celular", "A Análise não abre no celular");
  await page.route("**/api/audios/facetas*", async (rota) => {
    const resposta = await rota.fetch();
    const corpo = await resposta.json();
    if (corpo.campos.possivel_menor) corpo.campos.possivel_menor = [{ valor: "marcado", n: 2 }];
    await rota.fulfill({ response: resposta, json: corpo });
  });
  await page.goto("/analise");
  await assentar(page);
  await expect(page.locator(".k-desfoque")).toHaveCount(0);
  await page.goto("/analise?possivel_menor=marcado");
  await assentar(page);
  await expect(page.locator(".k-desfoque").first()).toBeAttached();
  // O botão tira o desfoque de tudo e põe de volta.
  const botao = page.getByRole("button", { name: "Desfoque", exact: true });
  await botao.click();
  await expect(page.locator(".k-desfoque")).toHaveCount(0);
  await botao.click();
  await expect(page.locator(".k-desfoque").first()).toBeAttached();
});
