import { assentar, expect, test } from "./apoio";

// Modal "Pacote do caso" em /casos: bloco "Onde gravar" (padrão ou outra pasta no servidor).
test("Pacote do caso: escolher pasta de destino", async ({ page }) => {
  await page.goto("/casos");
  await assentar(page);

  await page.getByRole("button", { name: "Pacote", exact: true }).first().click();
  const modal = page.locator(".k-modal-card");
  await expect(modal).toBeVisible();

  const onde = modal.getByRole("group", { name: "Onde gravar" });
  await expect(onde).toBeVisible();
  const padrao = onde.getByRole("radio", { name: /Padrão do caso/ });
  const outra = onde.getByRole("radio", { name: /Outra pasta no servidor/ });
  await expect(padrao).toBeChecked();

  const gerar = modal.getByRole("button", { name: "Gerar pacote" });
  await modal.getByLabel("Motivo").fill("backup de teste");
  await expect(gerar).toBeEnabled();

  await outra.check();
  const campo = onde.getByPlaceholder("/caminho/absoluto/da/pasta");
  await expect(campo).toBeVisible();
  await expect(gerar).toBeDisabled();

  await campo.fill("/tmp/destino-pacote-e2e");
  await expect(gerar).toBeEnabled();

  await padrao.check();
  await expect(campo).toBeHidden();
  await expect(gerar).toBeEnabled();
});
