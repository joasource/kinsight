import { assentar, celular, expect, test } from "./apoio";

// Cada valor de uma lista pode ser OU (o clique), E (tem que ter) ou NÃO (não pode ter).
const EXCLUIR = /^Excluir Marcador E2E/;
const EXIGIR = /^Exigir Marcador E2E/;

test("Análise: excluir um marcador na lista, passar para E e tirar", async ({ page }) => {
  test.skip(celular(page), "a Análise é do computador");
  await page.goto("/analise");
  await assentar(page);
  const excluir = page.getByRole("button", { name: EXCLUIR }).first();
  if (!(await excluir.isVisible())) await page.getByText("Minha análise", { exact: true }).first().click();
  const linha = page.getByRole("listitem").filter({ has: excluir });
  await linha.hover(); // na lista estreita, os botões só aparecem (e ocupam espaço) com o mouse na linha
  await excluir.click();
  await expect(page).toHaveURL(/nao_tag=Marcador/);
  await expect(excluir).toHaveAttribute("aria-pressed", "true");
  await assentar(page);

  // O mesmo valor passa de NÃO para E: um estado só.
  const exigir = page.getByRole("button", { name: EXIGIR }).first();
  await linha.hover();
  await exigir.click();
  await expect(page).toHaveURL(/e_tag=Marcador/);
  await expect(page).not.toHaveURL(/nao_tag/);
  await assentar(page);
  await exigir.click();
  await expect(page).not.toHaveURL(/e_tag/);
});

test("Barra de filtros: excluir um marcador mostra 'exceto' no filtro ativo", async ({ page }) => {
  await page.goto("/explorar");
  await assentar(page);
  await page.getByRole("button", { name: "Filtros", exact: true }).click();
  const excluir = page.getByRole("button", { name: EXCLUIR }).first();
  if (!(await excluir.isVisible())) await page.getByRole("button", { name: "Minha análise" }).click();
  await excluir.click();
  await expect(page).toHaveURL(/nao_tag=Marcador/);
  await expect(page.getByText(/exceto Marcador E2E/).first()).toBeVisible();
  await assentar(page);
  await page.getByRole("button", { name: "Tirar o filtro Marcador" }).click();
  await expect(page).not.toHaveURL(/nao_tag/);
});
