import type { Page } from "@playwright/test";
import { assentar, celular, expect, test } from "./apoio";

const foto = (page: Page, nome: string, inteira = false) =>
  page.screenshot({ path: test.info().outputPath(`${nome}.png`), fullPage: inteira, animations: "disabled" });

// O caso sintético é dividido com os outros testes: o token é limitado, leva o nome do projeto do navegador (PC e
// celular rodam no mesmo servidor) e termina apagado, no modo administrador.
test("Administração › Tokens: criar, ver a chave, editar, pausar e revogar", async ({ page }) => {
  const nome = `E2E ${celular(page) ? "celular" : "pc"} ${Date.now()}`;
  await page.goto("/admin");
  await page.getByRole("button", { name: "Tokens" }).click();
  await assentar(page);
  for (const secao of ["Tokens", "Quem lê o quê", "O que cada token leu"]) {
    await expect(page.getByRole("heading", { name: secao, exact: true })).toBeVisible();
  }

  await page.getByRole("button", { name: "Como ligar no Claude e no agy" }).click();
  const janela = page.locator(".k-modal");
  await expect(janela).toContainText("claude mcp add -s user --transport http kinsight");
  await expect(janela).toContainText("Bearer SUA_CHAVE");
  await janela.getByRole("button", { name: "agy", exact: true }).click();
  await expect(janela).toContainText("agy mcp remove kinsight");
  await foto(page, "guia");
  await janela.getByRole("button", { name: "Fechar" }).last().click();

  await page.getByRole("button", { name: "Novo token" }).click();
  await page.getByPlaceholder("Onde vai ser usado", { exact: false }).fill(nome);
  await page.getByRole("radio", { name: /Limitado/ }).check();
  await page.getByRole("group", { name: "Casos" }).getByRole("checkbox", { name: "Caso E2E" }).check();
  await page.getByRole("button", { name: "Criar token" }).click();
  await expect(page.locator("[data-chave]")).toContainText("kst_");
  const chave = (await page.locator("[data-chave]").innerText()).trim();
  await expect(page.locator("[data-comandos]")).toContainText(`Bearer ${chave}`);
  await foto(page, "chave");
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
  await foto(page, "lista", true);

  await linha.getByRole("button", { name: "Revogar" }).click();
  await page.locator(".k-modal").getByRole("button", { name: "Revogar" }).click();
  await expect(linha).toContainText("Revogado");
  await expect(linha.getByRole("button", { name: "Apagar" })).toHaveCount(0);

  // Pelo servidor, e não pelo botão da barra lateral, que no celular fica dentro do menu. A sessão é dividida com os
  // outros testes: o modo é desligado no fim.
  const escrita = { headers: { "X-Kinsight": "1" } };
  expect((await page.request.post("/api/admin/modo", { ...escrita, data: { senha: "senha-forte-123", motivo: "limpeza do teste" } })).ok()).toBe(true);
  await page.reload();
  await page.getByRole("button", { name: "Tokens" }).click();
  await assentar(page);
  await expect(linha.getByRole("button", { name: "Apagar" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Apagar todos os revogados e expirados" })).toBeVisible();
  await foto(page, "lista-modo", true);

  await linha.getByRole("button", { name: "Apagar" }).click();
  await expect(page.locator(".k-modal")).toContainText("não dá para desfazer");
  await foto(page, "apagar");
  await page.locator(".k-modal").getByRole("button", { name: "Apagar de vez" }).click();
  await expect(linha).toHaveCount(0);
  await page.request.post("/api/admin/modo/sair", escrita);
});
