import { expect, test } from "@playwright/test";
import { spawn, type ChildProcess } from "node:child_process";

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
