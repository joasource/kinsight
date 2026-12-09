import { expect, test } from "@playwright/test";

// Sem a sessão guardada: é a tela de login que está em teste. (Sem a vigia de apoio.ts: aqui o 401 é o esperado.)
test.use({ storageState: { cookies: [], origins: [] } });

test("sem sessão, qualquer endereço cai no login", async ({ page }) => {
  await page.goto("/explorar");
  await expect(page.getByPlaceholder("Senha")).toBeVisible();
  await expect(page.getByText("Vou entregar amanhã")).toHaveCount(0);
});

test("senha errada não entra e avisa; a certa entra", async ({ page }) => {
  await page.goto("/");
  await page.getByPlaceholder("Usuário").fill("analista");
  await page.getByPlaceholder("Senha").fill("senha-errada-123");
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.locator(".text-danger")).toBeVisible();
  await expect(page.getByPlaceholder("Senha")).toBeVisible();

  await page.getByPlaceholder("Senha").fill("senha-forte-123");
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.getByPlaceholder("Senha")).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Painel" })).toBeVisible();
});

test("usuário comum não abre a Administração nem recebe os dados dela", async ({ page }) => {
  await page.goto("/");
  await page.getByPlaceholder("Usuário").fill("analista");
  await page.getByPlaceholder("Senha").fill("senha-forte-123");
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.getByRole("heading", { name: "Painel" })).toBeVisible();

  for (const rota of ["/admin", "/consumo-ia"]) {
    await page.goto(rota);
    await expect(page).toHaveURL(/\/$/); // volta ao Painel
    await expect(page.getByRole("heading", { name: "Painel" })).toBeVisible();
  }
  // A proteção de verdade é a da API, com ou sem a interface.
  expect((await page.request.get("/api/usuarios")).status()).toBe(403);
  expect((await page.request.get("/api/auditoria", { headers: { "X-Kinsight-Caso": "caso-e2e" } })).status()).toBe(403);
});
