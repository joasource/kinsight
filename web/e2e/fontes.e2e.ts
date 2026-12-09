import { assentar, celular, expect, test } from "./apoio";

// Com várias fontes, a barra de filtros tem um botão só: a lista abre dentro da tela (PC e celular) e filtra.
test("seletor de fontes na barra de filtros", async ({ page }) => {
  await page.goto("/explorar");
  await assentar(page);
  const botao = page.getByRole("button", { name: /^Fontes: todas/ });
  await botao.click();
  const lista = page.getByRole("listbox", { name: "Fontes da lista" });
  const caixa = (await lista.boundingBox())!;
  expect(caixa.x).toBeGreaterThanOrEqual(0);
  expect(caixa.x + caixa.width).toBeLessThanOrEqual(page.viewportSize()!.width);
  await lista.getByRole("option").nth(1).click();
  await expect(page).toHaveURL(/fontes=\d+/);
  await page.keyboard.press("Escape");
  await expect(lista).toHaveCount(0);
  await assentar(page);
  await page.getByRole("button", { name: /^Tirar / }).click();
  await expect(page).not.toHaveURL(/fontes=/);
});

// Na Análise os painéis vêm logo abaixo da barra, e na janela Combinar o seletor fica dentro de um modal.
test("seletor de fontes na Análise e na janela Combinar", async ({ page }) => {
  const lista = page.getByRole("listbox", { name: "Fontes da lista" });
  // a Análise é só de computador; no celular a janela Combinar é conferida no Explorador
  await page.goto(celular(page) ? "/explorar" : "/analise");
  await assentar(page);
  if (!celular(page)) {
    await page.getByRole("button", { name: /^Fontes: todas/ }).click();
    await lista.getByRole("option").last().click({ trial: true }); // nada por cima da lista
    await page.keyboard.press("Escape");
  }
  await page.getByTitle(/^Filtro combinado:/).click();
  const janela = page.locator(".k-modal");
  await janela
    .locator("select", { has: page.locator('option[value="condicao"]') })
    .first()
    .selectOption("condicao");
  await janela.getByRole("button", { name: /^Fontes: todas/ }).click();
  await lista.getByRole("option").last().click();
});

// Na Central o mesmo botão: vem em todas, aceita várias e restringe as contagens e os botões às marcadas.
test("seletor de fontes na Central de processamento", async ({ page }) => {
  await page.goto("/processamento");
  await assentar(page);
  const lista = page.getByRole("listbox", { name: "Fontes da lista" });
  await page.getByRole("button", { name: /^Fontes: todas/ }).click();
  await lista.getByRole("option").nth(1).click();
  await lista.getByRole("option").nth(2).click();
  await expect(page).toHaveURL(/fontes=\d+(,|%2C)\d+/);
  await expect(page.getByText(/^Só 2 fontes/)).toBeVisible();
  await assentar(page);
  await page.keyboard.press("Escape");
  await page
    .getByRole("button", { name: /^Tirar / })
    .first()
    .click();
  await expect(page.getByText(/^Só a fonte /)).toBeVisible();
  await assentar(page);
  await page.getByRole("button", { name: /^Tirar / }).click();
  await expect(page).not.toHaveURL(/fontes=/);
});
