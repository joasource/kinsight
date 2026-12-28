import { assentar, celular, expect, test } from "./apoio";

// Layout em abas. A preferência só é trocada na resposta que a página recebe: gravada no servidor, valeria também
// para os outros testes, que usam o Clássico.
test.beforeEach(async ({ page }) => {
  await page.route(/\/api\/preferencias$/, async (rota) => {
    if (rota.request().method() !== "GET") return rota.continue();
    const r = await rota.fetch();
    const dados = await r.json();
    const abas = { "navegacao.layout": "abas" };
    await rota.fulfill({ response: r, json: { ...dados, pc: { ...dados.pc, ...abas }, celular: { ...dados.celular, ...abas } } });
  });
});

for (const [grupo, rota, sub] of [
  ["Conversas", "/analise", "Análise"],
  ["Acervos", "/atividade-aparelho", "Aparelho"],
  ["Rede", "/espelhos", "Conteúdo repetido"],
  ["Caso", "/admin", "Administração"],
] as const) {
  test(`${rota}: marca o grupo ${grupo} e mostra a sub-aba inteira`, async ({ page }) => {
    await page.goto(rota);
    await assentar(page);
    const fila = page.getByRole("navigation", { name: grupo, exact: true });
    await expect(fila.getByRole("link", { name: sub })).toHaveAttribute("aria-current", "page");
    await expect(fila.getByRole("link", { name: sub })).toBeInViewport({ ratio: 1 });
    // No computador cabem todas, sem rolar.
    if (!celular(page)) expect(await fila.evaluate((e) => e.scrollWidth - e.clientWidth)).toBeLessThanOrEqual(0);
    // Os nomes dos grupos cabem (nenhum cortado com reticências).
    const cortados = await page
      .getByRole("navigation", { name: "Seções" })
      .locator("span")
      .evaluateAll((l) => l.filter((e) => e.scrollWidth > e.clientWidth).map((e) => e.textContent));
    expect(cortados).toEqual([]);
  });
}
