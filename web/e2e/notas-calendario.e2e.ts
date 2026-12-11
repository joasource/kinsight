import { assentar, celular, expect, test } from "./apoio";

// Notas e Calendário sobre o caso à parte com o retorno da Apple (``_caso_apple``): duas notas (uma com imagem), um evento
// com hora e um de dia inteiro. O Google do ``caso-gmail`` traz dois eventos de agenda com repetição.
test("Notas: lista, nota inteira com anexo e item na URL", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("kinsight.caso", "retorno-apple"));
  await page.goto("/notas");
  await assentar(page);
  const main = page.locator("main");
  const lista = main.getByRole("listbox", { name: "Notas" });
  await expect(lista.getByRole("option", { name: /Lista de compras/ })).toBeVisible();
  await lista.getByRole("option", { name: /Lista de compras/ }).click();
  await expect(page).toHaveURL(/item=\d+/);
  await expect(main.getByTestId("nota-texto")).toContainText("leite e pão");
  await expect(main.getByTestId("nota-imagem")).toBeVisible();
  await expect(main.getByText("data aproximada")).toBeVisible();
  // a busca no texto traz só a nota que o tem
  if (celular(page)) await main.getByRole("button", { name: "Notas" }).click();
  await main.getByRole("textbox", { name: "Buscar notas" }).fill("leite");
  await expect(lista.getByRole("option")).toHaveCount(1);
});

test("Calendário: agenda por dia, dia inteiro, mês e clique no dia", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("kinsight.caso", "retorno-apple"));
  await page.goto("/calendario");
  await assentar(page);
  const main = page.locator("main");
  const lista = main.getByRole("listbox", { name: "Eventos" });
  await expect(lista.getByRole("option", { name: /Reunião com o cliente/ })).toBeVisible();
  await expect(main.getByRole("heading", { name: "seg, 19 de abril de 2021" })).toBeVisible();
  // o evento de dia inteiro fica no dia marcado, sem hora
  await lista.getByRole("option", { name: /Feriado/ }).click();
  await expect(page).toHaveURL(/item=\d+/);
  await expect(main.getByTestId("evento-quando")).toHaveText("qua, 21 de abril de 2021 (dia inteiro)");
  if (celular(page)) await main.getByRole("button", { name: "Calendário" }).click();
  // mês: a grade tem o evento no dia dele; clicar no dia filtra a lista
  await main.getByRole("button", { name: /Mês/ }).click();
  const celula = main.getByTestId("calendario-mes").locator('[data-dia="2021-04-21"]');
  await expect(celula).toBeVisible();
  await celula.click();
  await expect(page).toHaveURL(/de=2021-04-21&ate=2021-04-21/);
  await expect(lista.getByRole("option")).toHaveCount(1);
});

test("Calendário do Google: evento com repetição descrita", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("kinsight.caso", "caso-gmail"));
  await page.goto("/calendario");
  await assentar(page);
  const main = page.locator("main");
  const lista = main.getByRole("listbox", { name: "Eventos" });
  await expect(lista.getByRole("option").first()).toBeVisible();
  await lista.getByRole("option").first().click();
  await expect(main.getByText(/toda semana/)).toBeVisible();
});
