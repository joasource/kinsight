import { assentar, celular, expect, test } from "./apoio";

// Página Arquivos sobre o caso à parte com o Gmail, que também tem Drive e backup do Google One (``_caso_gmail``).
test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("kinsight.caso", "caso-gmail"));
});

test("Arquivos: raiz, pasta, trilha, busca e arquivo aberto na URL", async ({ page }) => {
  await page.goto("/arquivos");
  await assentar(page);
  const main = page.locator("main");
  const lista = main.getByRole("listbox", { name: "Arquivos" });
  await expect(lista.getByRole("option", { name: /contrato\.pdf/ }).first()).toBeVisible();
  await expect(page).toHaveURL(/raiz=google_drive/);
  if (celular(page)) {
    await main.getByRole("button", { name: "Pastas" }).click();
    await expect(page.getByRole("navigation", { name: "Pastas" }).getByText(/Google Drive/)).toBeVisible();
    await page.getByRole("button", { name: "Fechar as pastas" }).click();
  } else {
    await expect(main.getByRole("navigation", { name: "Pastas" }).getByText(/Google Drive/)).toBeVisible();
  }
  // entrar na pasta pela lista: o caminho vai para a URL e a trilha mostra onde estamos
  await lista.locator('[data-pasta="Obra"]').click();
  await expect(page).toHaveURL(/caminho=Obra/);
  await expect(main.getByRole("navigation", { name: "Caminho" })).toContainText("Obra");
  // o botão Voltar volta uma pasta
  await page.goBack();
  await expect(page).not.toHaveURL(/caminho=Obra/);
  await expect(lista.getByRole("option", { name: /contrato\.pdf/ }).first()).toBeVisible();
  // busca pelo nome em toda a raiz: o acerto traz a pasta dele
  await main.getByRole("textbox", { name: "Buscar arquivos" }).fill("foto");
  await expect(lista.getByRole("option", { name: /foto\.jpg/ })).toBeVisible();
  await expect(lista.getByRole("option", { name: /Obra\/Fotos/ })).toBeVisible();
  // abrir o arquivo põe o item na URL
  await lista.getByRole("option", { name: /foto\.jpg/ }).click();
  await expect(page).toHaveURL(/item=\d+/);
});
