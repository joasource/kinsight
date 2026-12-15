import { expect, test } from "@playwright/test";
import { spawn, type ChildProcess } from "node:child_process";
import { readFileSync } from "node:fs";

// O Caso portátil aberto pelo servidor local mínimo (servir.py, só biblioteca padrão): http://127.0.0.1, com o token da sessão.
// O mesmo pacote que abre do disco (portatil.e2e.ts) tem de abrir igual por HTTP, sem erro e sem pedir nada de fora da máquina.
const pasta = () => `${test.info().config.rootDir}/.sessao/portatil/pacote-grupos`;

let servidor: ChildProcess | null = null;

test.afterEach(() => {
  servidor?.kill();
  servidor = null;
});

/** Sobe o servir.py do próprio pacote e devolve o endereço que ele mostrou. */
async function subir(): Promise<string> {
  servidor = spawn("python", [`${pasta()}/servir.py`, pasta(), "--sem-navegador"], { stdio: ["ignore", "pipe", "pipe"] });
  return await new Promise<string>((resolve, reject) => {
    const t = setTimeout(() => reject(new Error("o servidor não respondeu")), 15000);
    let saida = "";
    servidor!.stdout!.on("data", (d: { toString(): string }) => {
      saida += d.toString();
      const m = /(http:\/\/127\.0\.0\.1:\d+\/\?t=[\w-]+)/.exec(saida);
      if (m) {
        clearTimeout(t);
        resolve(m[1]);
      }
    });
    servidor!.on("exit", () => reject(new Error(`servidor encerrou: ${saida}`)));
  });
}

test("Servidor local do pacote: sem o token não lê, com o token abre a casca, Rostos e Vozes e não pede nada de fora", async ({ page, request }) => {
  const endereco = await subir();
  const origem = new URL(endereco).origin;
  const problemas: string[] = [];
  page.on("pageerror", (e) => problemas.push(`erro de JavaScript: ${e.message}`));
  page.on("console", (m) => m.type() === "error" && problemas.push(`console: ${m.text().slice(0, 300)}`));
  page.on("request", (r) => {
    if (!r.url().startsWith(origem) && !/^(data|blob):/.test(r.url())) problemas.push(`requisição de fora do servidor: ${r.url()}`);
  });
  // outro programa da máquina que descubra a porta, mas não o token, não lê nada
  expect((await request.get(`${origem}/`)).status()).toBe(403);
  expect((await request.get(`${origem}/dados/manifesto-modulos.js`)).status()).toBe(403);
  expect((await request.post(endereco)).status()).toBe(405);

  await page.goto(endereco);
  await expect(page.getByText("somente leitura").first()).toBeVisible();
  await page.getByRole("link", { name: "Grupos de rostos", exact: true }).click();
  await expect(page.getByText("Rosto 1").first()).toBeVisible();
  await page.getByText("Rosto 1").first().click();
  const img = page.locator('img[src*="rostos/"]:visible').first();
  await expect(img).toBeVisible();
  await expect.poll(() => img.evaluate((e: HTMLImageElement) => e.naturalWidth)).toBeGreaterThan(0);
  await page.getByRole("link", { name: "Grupos de vozes", exact: true }).click();
  await expect(page.getByText("Voz 1").first()).toBeVisible();
  expect(await page.evaluate(() => (window as unknown as { K?: { faltas?: string[] } }).K?.faltas ?? [])).toEqual([]);
  expect(problemas).toEqual([]);
});

test("Servidor local do pacote: busca por rosto do próprio pacote, o filtro por rosto na Análise e o registro no auditoria.log", async ({ page }) => {
  const endereco = await subir();
  const origem = new URL(endereco).origin;
  const problemas: string[] = [];
  page.on("pageerror", (e) => problemas.push(`erro de JavaScript: ${e.message}`));
  page.on("console", (m) => m.type() === "error" && problemas.push(`console: ${m.text().slice(0, 300)}`));
  page.on("request", (r) => {
    if (!r.url().startsWith(origem) && !/^(data|blob):/.test(r.url())) problemas.push(`requisição de fora do servidor: ${r.url()}`);
  });
  await page.goto(endereco);
  await page.getByRole("link", { name: "Grupos de rostos", exact: true }).click();
  await page.getByText("Rosto 1").first().click();
  await page.getByText("0,90").click(); // o rosto do grupo abre a janela dele
  await page.getByRole("button", { name: /Buscar este rosto no caso/ }).click();
  await page.getByRole("button", { name: /Buscar no caso/ }).click();
  await expect(page.getByText(/Busca #1/)).toBeVisible();
  // a busca já fica no histórico da sessão e abre a Análise filtrada, ordenada por semelhança
  await page.getByRole("link", { name: /Abrir na Análise/ }).click();
  await expect(page).toHaveURL(/rostos=1/);
  await expect(
    page
      .getByText("Pessoa E2E")
      .first()
      .or(page.getByText(/Análise|Explorador/).first()),
  ).toBeVisible();
  // a mídia que o pacote não copiou aponta, de propósito, para um arquivo que não existe (o 404 é o aviso "não incluído")
  expect(readFileSync(`${pasta()}/auditoria.log`, "utf8")).toMatch(/busca-rosto +rosto \d+ mínimo/);
  expect(problemas.filter((p) => !p.includes("Failed to load resource"))).toEqual([]);
});

test("Servidor local do pacote: a janela Filtrar por rosto abre do rosto em Rostos e aplica o filtro na Análise", async ({ page }) => {
  const endereco = await subir();
  const problemas: string[] = [];
  page.on("pageerror", (e) => problemas.push(`erro de JavaScript: ${e.message}`));
  await page.goto(endereco);
  await page.getByRole("link", { name: "Grupos de rostos", exact: true }).click();
  await page.getByText("Rosto 1").first().click();
  await page.getByText("0,90").click();
  // antes a janela não estava montada no pacote: o botão do menu da Análise e este não faziam nada
  await page.getByRole("button", { name: /Filtrar por este rosto/ }).click();
  await expect(page.getByText("Filtrar por rosto").first()).toBeVisible();
  await page.getByRole("button", { name: /^Filtrar$/ }).click();
  await expect(page).toHaveURL(/rostos=\d+/);
  expect(problemas).toEqual([]);
});

test("Servidor local do pacote: Conversas e mídias abre por HTTP", async ({ page }) => {
  const endereco = await subir();
  const falhas: string[] = [];
  page.on("requestfailed", (r) => r.failure()?.errorText === "csp" && falhas.push(r.url()));
  await page.goto(new URL(`/conversas.html${new URL(endereco).search}`, endereco).href);
  // a página só aceitava script de file:, e por HTTP os dados do leitor eram bloqueados
  await expect.poll(() => page.evaluate(() => document.scripts.length > 1)).toBe(true);
  await expect(page.getByText("Não foi possível abrir o leitor")).toBeHidden();
  await expect(page.getByText("Contato Um").filter({ visible: true }).first()).toBeVisible();
  expect(falhas).toEqual([]);
});
