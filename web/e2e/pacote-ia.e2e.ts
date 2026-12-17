import { assentar, expect, test } from "./apoio";

// Página "Pacote para IA": escolher o que entra, ver a prévia (tokens), guardar a seleção como modelo, gerar como tarefa
// e baixar o .zip pronto. Vale no computador e no celular.
test("Pacote para IA: seleção, prévia, modelo salvo, gerar e baixar", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("kinsight.caso", "caso-e2e")); // o caso com conversas, não o só de atividade
  await page.goto("/pacote-ia");
  await assentar(page);
  const main = page.locator("main");
  const gerar = main.getByRole("button", { name: "Gerar pacote" });
  await expect(main.getByText("Tokens (estimados)")).toBeVisible();
  await expect(gerar).toBeEnabled();

  // tipo de item: a prévia refaz e passa a contar só os áudios
  await main.getByRole("group", { name: "Tipos de item" }).getByRole("button", { name: "Áudio" }).click();
  await expect(main.getByText(/\d+ áudios$/)).toBeVisible();

  // lista das conversas, estilo planilha: ordena pelo título, filtra pela caixa; sem nenhuma marcada não gera
  await main.getByRole("button", { name: "Ordenar por Itens" }).click();
  await main.getByRole("button", { name: "Ordenar por Itens" }).click();
  await main.getByLabel("Filtrar Conversa").fill("zzz-nenhuma");
  await expect(main.getByText(/Nenhuma conversa com esses filtros/)).toBeVisible();
  await main.getByRole("button", { name: "limpar filtros" }).click();
  await main.getByRole("button", { name: "limpar marcação" }).click();
  await expect(main.getByText(/Marque ao menos uma conversa/)).toBeVisible();
  await expect(gerar).toBeDisabled();
  await main.getByRole("button", { name: "marcar as listadas", exact: true }).click();
  await expect(gerar).toBeEnabled();

  // IA externa: sem a autorização registrada no caso, não gera
  await main.getByLabel("Para onde o pacote vai").selectOption("ia_externa");
  await expect(main.getByText(/Registre a autorização para IA externa/)).toBeVisible();
  await expect(gerar).toBeDisabled();
  await main.getByLabel("Para onde o pacote vai").selectOption("arquivo");
  await expect(gerar).toBeEnabled();

  // modelo salvo: guarda a seleção, a tela volta ao padrão e abrir o modelo traz a seleção de volta
  await main.getByLabel("Nome do modelo").fill("Só áudios");
  await main.getByRole("button", { name: /Salvar seleção/ }).click();
  await expect(main.getByRole("option", { name: "Só áudios" })).toBeAttached();
  await main.getByRole("group", { name: "Tipos de item" }).getByRole("button", { name: "Áudio" }).click();
  await expect(main.getByRole("button", { name: "Áudio" })).toHaveAttribute("aria-pressed", "false");
  await main.getByLabel("Modelo salvo").selectOption("Só áudios");
  await main.getByRole("button", { name: "Abrir", exact: true }).click();
  await expect(main.getByRole("button", { name: "Áudio" })).toHaveAttribute("aria-pressed", "true");

  await gerar.click();
  await expect(page).toHaveURL(/\/tarefas\/\d+/);
  await page.goto("/pacote-ia");
  await assentar(page);
  const baixar = page.locator("main a[href*='/api/markdown/pacotes/']").first();
  await expect(baixar).toBeVisible({ timeout: 30_000 });
  const resp = await page.request.get((await baixar.getAttribute("href"))!);
  expect(resp.status()).toBe(200);
  expect(resp.headers()["content-type"]).toContain("zip");
});
