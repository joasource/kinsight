import { assentar, expect, test } from "./apoio";

// Modal "Relatório do caso" em /sintese: bloco "Onde gravar" (padrão ou outra pasta no servidor).
test("Relatório do caso: escolher pasta de destino", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("kinsight.caso", "caso-e2e"));
  await page.goto("/sintese");
  await assentar(page);

  await page.getByRole("button", { name: "Relatório", exact: true }).click();
  const modal = page.locator(".k-modal-card");
  await expect(modal).toBeVisible();

  const onde = modal.getByRole("group", { name: "Onde gravar" });
  await expect(onde).toBeVisible();
  const padrao = onde.getByRole("radio", { name: /Padrão do caso/ });
  const outra = onde.getByRole("radio", { name: /Outra pasta no servidor/ });
  await expect(padrao).toBeChecked();

  const gerar = modal.getByRole("button", { name: "Gerar relatório" });
  await expect(gerar).toBeEnabled();

  await outra.check();
  const campo = onde.getByPlaceholder("/caminho/absoluto/da/pasta");
  await expect(campo).toBeVisible();
  await expect(gerar).toBeDisabled();

  await campo.fill("/tmp/destino-relatorio-e2e");
  await expect(gerar).toBeEnabled();

  await padrao.check();
  await expect(campo).toBeHidden();
  await expect(gerar).toBeEnabled();
});
