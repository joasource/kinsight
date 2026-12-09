import { expect, test as preparo } from "@playwright/test";

// Entra uma vez como admin e guarda a sessão (cookie + caso escolhido) para os outros testes.
preparo("entrar como admin", async ({ page }) => {
  await page.goto("/");
  await page.getByPlaceholder("Usuário").fill("admin");
  await page.getByPlaceholder("Senha").fill("senha-forte-123");
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.getByPlaceholder("Senha")).toHaveCount(0);
  await page.waitForLoadState("networkidle");
  await page.context().storageState({ path: "e2e/.sessao/admin.json" });
});
