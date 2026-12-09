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

// A antiga etapa 5 em quatro cartões, cada um com as linhas por fonte; marcando uma fonte, os botões seguem (rodam só
// nela) e some o aviso de que rodavam no caso todo. Vídeos, miniaturas e membros ficam em Manutenção, sem número.
test("Central: busca, vozes, rostos e identificadores em cartões próprios", async ({ page }) => {
  await page.goto("/processamento");
  await assentar(page);
  const cartao = (titulo: string) => page.locator("section.card").filter({ has: page.getByText(titulo, { exact: true }) });
  for (const t of ["Busca por significado", "Vozes", "Rostos", "Identificadores citados", "Síntese (dossiês das conversas)"])
    await expect(cartao(t)).toHaveCount(1);
  // concluído, o cartão fica recolhido: a trilha leva até ele e o abre
  await page
    .getByRole("navigation", { name: "Etapas do processamento" })
    .getByRole("button", { name: /^8\. Identificadores citados/ })
    .click();
  await expect(cartao("Identificadores citados").getByRole("button", { name: "ver por fonte" })).toBeVisible();
  await expect(page.getByText("Busca por significado, vozes, rostos e identificadores")).toHaveCount(0);
  await page.getByRole("button", { name: /^Fontes: todas/ }).click();
  await page.getByRole("listbox", { name: "Fontes da lista" }).getByRole("option").nth(1).click();
  await page.keyboard.press("Escape");
  await expect(page.getByText(/^Só a fonte /)).toBeVisible();
  await assentar(page);
  await expect(cartao("Rostos")).toHaveCount(1);
  await expect(page.getByText(/rodam no caso todo/)).toHaveCount(0);
});

// Por fonte: a tabela fontes × etapas no lugar das linhas por fonte de cada cartão (no celular, uma lista que abre
// ao tocar). A escolha fica nas preferências; o nome da fonte escolhe só ela e a Central volta aos cartões. Nada é
// posto na fila (vozes, rostos e busca carregariam modelos).
test("Central: matriz fontes × etapas", async ({ page }) => {
  await page.goto("/processamento");
  await assentar(page);
  const visao = page.getByRole("group", { name: "Ver a Central" });
  // o menu lateral também tem uma página "Identificadores citados": o cartão é a seção com esse título
  const cartao = page.locator("section.card").filter({ has: page.getByText("Identificadores citados", { exact: true }) });
  // a preferência é gravada 500 ms depois: espera antes de recarregar
  const gravou = page.waitForResponse((r) => r.url().includes("/api/preferencias/") && r.request().method() === "PUT");
  await page
    .getByRole("navigation", { name: "Etapas do processamento" })
    .getByRole("button", { name: /^8\. Identificadores citados/ })
    .click();
  await cartao.getByRole("button", { name: "ver por fonte" }).click();
  await expect(visao.getByRole("button", { name: "Por fonte" })).toHaveAttribute("aria-pressed", "true");
  const tabela = page.getByRole(celular(page) ? "list" : "table", { name: "Etapas por fonte" });
  await expect(tabela).toBeVisible();
  await expect(cartao).toHaveCount(0);
  if (celular(page)) {
    const primeira = tabela.getByRole("button", { expanded: false }).first();
    await primeira.click();
    await expect(tabela.getByRole("button", { name: "Ver só esta fonte" })).toBeVisible();
  } else {
    await expect(tabela.getByRole("columnheader", { name: /Identificadores/ })).toBeVisible();
    expect(await tabela.getByRole("row").count()).toBeGreaterThan(2);
  }
  // lembrada ao voltar à página
  await gravou;
  await page.reload();
  await assentar(page);
  await expect(page.getByRole("group", { name: "Ver a Central" }).getByRole("button", { name: "Por fonte" })).toHaveAttribute("aria-pressed", "true");
  if (celular(page)) {
    await tabela.getByRole("button", { expanded: false }).first().click();
    await tabela.getByRole("button", { name: "Ver só esta fonte" }).click();
  } else {
    await tabela.getByRole("rowheader").first().getByRole("button").click();
  }
  await expect(page).toHaveURL(/fontes=\d+$/);
  await expect(page.getByText(/^Só a fonte /)).toBeVisible();
  await assentar(page);
  await expect(cartao).toBeVisible();
  // volta ao padrão, para os outros testes da mesma sessão
  await page.goto("/processamento");
  await assentar(page);
  const voltou = page.waitForResponse((r) => r.url().includes("/api/preferencias/") && r.request().method() === "PUT");
  await page.getByRole("group", { name: "Ver a Central" }).getByRole("button", { name: "Por etapa" }).click();
  await voltou;
});
