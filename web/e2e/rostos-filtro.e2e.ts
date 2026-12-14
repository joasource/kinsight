import { assentar, celular, expect, test } from "./apoio";

// O caso sintético tem o mesmo rosto em dois itens (um deles uma imagem) e outro rosto num terceiro (servidor_e2e.py).

test("Filtro por rosto: do item destacado, as duas mídias parecidas, com o chip que desfaz", async ({ page }) => {
  const pedido = page.waitForRequest((r) => r.url().includes("/api/audios?"));
  await page.goto("/explorar?itens=imagem");
  const cabecalhos = { "X-Kinsight-Caso": (await pedido).headers()["x-kinsight-caso"], "X-Kinsight": "1" };
  const lista = await (await page.request.get("/api/audios?itens=imagem&limit=200", { headers: cabecalhos })).json();
  let origem: { id: number; rosto: number } | null = null;
  for (const item of lista.itens) {
    for (const anexo of item.anexos ?? []) {
      const r = await (await page.request.get(`/api/rostos/anexo/${anexo.id}`, { headers: cabecalhos })).json();
      if (!origem && r.rostos.length && r.rostos[0].recorte_disponivel !== false) origem = { id: item.id, rosto: r.rostos[0].id };
    }
  }
  expect(origem).not.toBeNull();

  if (celular(page)) {
    // no celular o filtro chega pelo endereço (link ou filtro salvo)
    const f = await (await page.request.post("/api/rostos/filtro", { headers: cabecalhos, data: { rostos: [origem!.rosto] } })).json();
    await page.goto(`/explorar?rostos=${f.itens[0].id}&ordem=similaridade&dir=desc`);
    await assentar(page);
    await expect(page.getByRole("button", { name: "Tirar o filtro Rosto" })).toBeVisible();
    await expect(page.getByText("rosto 100")).toHaveCount(2);
    return;
  }

  await page.goto(`/analise?audio=${origem!.id}`);
  await assentar(page);
  await page.keyboard.press("Shift+F10");
  await page.getByRole("menuitem", { name: /Encontrar rostos semelhantes/ }).click();
  await expect(page.getByText("Rostos selecionados: 1/1")).toBeVisible();
  await page.getByRole("button", { name: "Filtrar", exact: true }).click();
  await expect(page).toHaveURL(/rostos=\d+/);
  await expect(page).toHaveURL(/ordem=similaridade/);
  await assentar(page);
  await expect(page.locator('[data-col="rosto"]')).toHaveText(["100", "100"]);
  await page.getByRole("button", { name: "Tirar o filtro Rosto" }).first().click();
  await expect(page).not.toHaveURL(/rostos=/);
  await expect(page).not.toHaveURL(/ordem=similaridade/);
});

test("Filtro por rosto: a foto colada da área de transferência, pelo teclado e pelo botão", async ({ page, context }) => {
  test.skip(celular(page), "a janela é a mesma; o celular não tem Ctrl+V");
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  // a leitura dos rostos da foto pede os modelos, que o servidor de teste não tem: só essa resposta é de mentira
  const nomes: string[] = [];
  await page.route("**/api/rostos/busca/foto?*", async (rota) => {
    nomes.push(new URL(rota.request().url()).searchParams.get("nome") ?? "");
    await rota.fulfill({
      json: { sha256: "0".repeat(64), nome: nomes.at(-1), rostos: [{ seq: 1, caixa: [0.25, 0.25, 0.75, 0.75], qualidade: "boa", motivos: [], lado_px: 60 }] },
    });
  });
  const miniatura = `<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>`;
  await page.route(`**/${"0".repeat(64)}/**`, (rota) => rota.fulfill({ body: miniatura, contentType: "image/svg+xml" }));
  await page.goto("/analise");
  await assentar(page);
  await page.getByRole("button", { name: "Rosto", exact: true }).click();
  await page.evaluate(async () => {
    const tela = document.createElement("canvas");
    tela.width = tela.height = 120;
    tela.getContext("2d")!.fillRect(30, 30, 60, 60);
    const png = await new Promise<Blob>((ok) => tela.toBlob((b) => ok(b!), "image/png"));
    await navigator.clipboard.write([new ClipboardItem({ "image/png": png })]);
  });
  await page.keyboard.press("Control+V");
  await expect(page.getByText("Rostos selecionados: 1/1")).toBeVisible();
  await expect(page.getByRole("button", { name: "Rosto 1 da imagem" })).toBeVisible();
  await page.getByRole("button", { name: "Colar imagem" }).click();
  await expect.poll(() => nomes).toEqual(["imagem colada.png", "imagem colada.png"]);

  // a busca da página Rostos cola do mesmo jeito
  await page.goto("/rostos?aba=busca");
  await expect(page.getByRole("button", { name: "Colar imagem" })).toBeVisible();
  await page.keyboard.press("Control+V");
  await expect(page.getByText("Rosto encontrado na foto:")).toBeVisible();
  await expect.poll(() => nomes.length).toBe(3);
});
