import { assentar, celular, expect, test } from "./apoio";

// Fotos sobre o caso à parte com o retorno da Apple (``_caso_apple``, com a fototeca do iCloud sintética: uma Live Photo, uma
// foto apagada e uma sem registro de data) e Atividade sobre o do Google (``_caso_gmail``, com a Minha Atividade sintética).
test("Fotos: galeria por mês, filtro de Live Photo e visualizador", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("kinsight.caso", "retorno-apple"));
  await page.goto("/fotos");
  await assentar(page);
  const main = page.locator("main");
  await expect(main.getByRole("heading", { name: /janeiro de 2021/i })).toBeVisible();
  await expect(main.getByTestId("fotos-contagem")).toContainText(/\d+ fotos e vídeos/);
  // Live Photo: as duas metades do iCloud (HEIC e MOV)
  await main.getByRole("combobox", { name: "Tipo" }).selectOption("live");
  await expect(page).toHaveURL(/tipo=live/);
  await expect(main.getByTestId("fotos-contagem")).toHaveText("2 fotos e vídeos");
  const celula = main.getByRole("gridcell", { name: /Foto IMG_0001\.HEIC/ });
  await expect(celula).toBeVisible();
  // a Apple não traz GPS nem lugar: os filtros desses nem aparecem
  await expect(main.getByText(/Com GPS/)).toHaveCount(0);
  await celula.click();
  await expect(page).toHaveURL(/item=\d+/);
  const visualizador = page.getByRole("dialog", { name: /Mídia do item/ });
  await expect(visualizador).toBeVisible();
  await expect(visualizador.getByRole("link", { name: /Abrir na Análise/ })).toHaveAttribute("href", /\/analise\?conteudo=fotos&audio=\d+/);
  await visualizador.getByRole("button", { name: "Fechar" }).click();
  await expect(visualizador).toHaveCount(0);
  await expect(page).not.toHaveURL(/item=/);
  // seleção múltipla com Ctrl+clique (no celular, o toque longo)
  if (!celular(page)) {
    await main.getByRole("combobox", { name: "Tipo" }).selectOption("");
    await main.getByRole("gridcell", { name: /Foto foto\.jpg/ }).click({ modifiers: ["Control"] });
    await main.getByRole("gridcell", { name: /Foto IMG_0001\.HEIC/ }).click({ modifiers: ["Control"] });
    await expect(main.getByText(/2 selecionadas/)).toBeVisible();
  }
});

test("Atividade: corte padrão, mostrar tudo, filtro por produto e lugar consultado só em texto", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("kinsight.caso", "caso-gmail"));
  await page.goto("/atividade");
  await assentar(page);
  const main = page.locator("main");
  const lista = main.getByRole("listbox", { name: "Registros de atividade" });
  await expect(lista.getByRole("option", { name: /placa ABC1D23/ })).toBeVisible();
  // navegação, uso de apps e vídeos ficam escondidos por padrão, como na triagem
  await expect(lista.getByRole("option", { name: /Usou o app: Zap/ })).toHaveCount(0);
  await expect(main.getByTestId("atividade-escondidos")).toContainText("escondidos");
  await main.getByRole("checkbox", { name: /Mostrar tudo/ }).check();
  await expect(page).toHaveURL(/todos=1/);
  await expect(lista.getByRole("option", { name: /Usou o app: Zap/ })).toBeVisible();
  // o resumo por produto filtra
  await main.getByTestId("atividade-produtos").getByRole("button", { name: /^Maps/ }).click();
  await expect(page).toHaveURL(/produto=Maps/);
  await lista.getByRole("option", { name: /Viu no mapa a área de Rua A/ }).click();
  await expect(page).toHaveURL(/item=\d+/);
  const lugar = main.getByTestId("registro-lugar");
  await expect(lugar).toContainText("-20.2254584, -40.2703133");
  await expect(lugar).toContainText("não é a localização do aparelho");
  await expect(lugar.locator("a")).toHaveCount(0); // só texto copiável, nada que abra o mapa
  await expect(main.getByRole("link", { name: /Abrir na Análise/ })).toHaveAttribute("href", /\/analise\?conteudo=atividade&audio=\d+/);
});
