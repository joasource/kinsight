import { assentar, celular, expect, test } from "./apoio";

// A árvore de pastas da aba Fontes. A Análise só existe no computador.
test("Análise: abrir a árvore de pastas, filtrar por uma pasta e limpar", async ({ page }) => {
  test.skip(celular(page), "a Análise é do computador");
  await page.goto("/analise");
  await assentar(page);
  const rodape = page.getByText(/de \d+ itens do caso$/);
  const tudo = (await rodape.textContent())!;
  const aba = page.locator(".k-aba").filter({ hasText: /^Fontes$/ });
  await aba.click();
  const arvore = page.getByRole("tree", { name: "Pastas das fontes" });
  const linha = (nome: RegExp) => arvore.getByRole("treeitem", { name: nome });
  // a primeira fonte é o UFDR sintético: data › media › 0 › … abre em cadeia até onde há mais de uma pasta
  await arvore.getByRole("treeitem").first().locator("[data-seta]").click();
  await linha(/^data\s*\(/)
    .locator("[data-seta]")
    .click();
  await linha(/^media\s*\(/)
    .first()
    .locator("[data-seta]")
    .click();
  const pasta = linha(/^WhatsApp Voice Notes/);
  await expect(pasta).toBeVisible();
  await expect(page).not.toHaveURL(/pastas=/);

  await pasta.click();
  await expect(page).toHaveURL(/pastas=/);
  await expect(pasta).toHaveAttribute("aria-selected", "true");
  await assentar(page);
  await expect(rodape).toHaveText(/^1 de /);
  await expect(aba).toHaveClass(/k-aba-filtrando/);
  await expect(page.getByRole("button", { name: "Tirar o filtro Pasta" })).toBeVisible();

  await page.getByRole("button", { name: "Limpar seleção" }).click();
  await expect(page).not.toHaveURL(/pastas=/);
  await expect(pasta).toHaveAttribute("aria-selected", "false");
  await assentar(page);
  await expect(rodape).toHaveText(tudo);
  await expect(aba).not.toHaveClass(/k-aba-filtrando/);
});
