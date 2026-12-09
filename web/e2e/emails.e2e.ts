import { assentar, celular, expect, test } from "./apoio";

// Leitor de e-mails sobre o caso à parte com o Gmail (``_caso_gmail`` no servidor de teste).
test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("kinsight.caso", "caso-gmail"));
});

test("E-mails: caixas, lista, fio aberto e busca", async ({ page }) => {
  await page.goto("/emails");
  await assentar(page);
  const main = page.locator("main");
  const lista = main.getByRole("listbox", { name: "Fios de e-mail" });
  await expect(lista.getByRole("option", { name: /Enviado/ }).first()).toBeVisible();
  if (celular(page)) {
    // celular: as caixas ficam numa gaveta; escolher uma fecha a gaveta e filtra a lista
    await main.getByRole("button", { name: "Caixas" }).click();
    await expect(page.getByRole("navigation", { name: "Caixas de e-mail" }).getByText("Entrada")).toBeVisible();
    await page.getByRole("navigation", { name: "Caixas de e-mail" }).getByText("Rascunhos").click();
    await expect(page.getByRole("navigation", { name: "Caixas de e-mail" })).toHaveCount(0);
    await expect(lista.getByRole("option", { name: /Rascunho/ })).toBeVisible();
    await expect(lista.getByRole("option", { name: /Enviado/ })).toHaveCount(0);
    await main.getByRole("button", { name: "Caixas" }).click();
    await page.getByRole("navigation", { name: "Caixas de e-mail" }).getByText("Todos os e-mails").click();
    // toque longo seleciona o fio; tocar em outro soma; ✕ limpa
    const linha = lista.getByRole("option", { name: /Enviado/ });
    const caixaLinha = (await linha.boundingBox())!;
    await page.evaluate(
      ([x, y]) => {
        const el = document.elementFromPoint(x, y)!;
        const ev = (t: string) => new PointerEvent(t, { bubbles: true, pointerType: "touch", clientX: x, clientY: y });
        el.dispatchEvent(ev("pointerdown"));
      },
      [caixaLinha.x + 40, caixaLinha.y + 10],
    );
    await expect(main.getByText(/1 selecionado/)).toBeVisible({ timeout: 3000 });
    await expect(main.getByRole("button", { name: "Marcador" })).toBeVisible();
    await main.getByRole("button", { name: "Limpar a seleção" }).click();
    await expect(main.getByText(/\d selecionados?/)).toHaveCount(0);
  } else {
    await expect(main.getByRole("navigation", { name: "Caixas de e-mail" }).getByText("Entrada")).toBeVisible();
    await main.getByRole("navigation", { name: "Caixas de e-mail" }).getByText("Rascunhos").click();
    await expect(lista.getByRole("option", { name: /Rascunho/ })).toBeVisible();
    await expect(lista.getByRole("option", { name: /Enviado/ })).toHaveCount(0);
    await main.getByRole("navigation", { name: "Caixas de e-mail" }).getByText("Todos os e-mails").click();
  }
  // busca no estilo do Gmail: só os com anexo
  await main.getByLabel("Buscar e-mails").fill("tem:anexo");
  await expect(lista.getByRole("option", { name: /Enviado/ })).toBeVisible();
  await expect(lista.getByRole("option", { name: /Rascunho/ })).toHaveCount(0);
  await lista.getByRole("option", { name: /Enviado/ }).click();
  await expect(main.getByRole("heading", { name: "Enviado" })).toBeVisible();
  await expect(main.getByLabel("Anexos").first()).toBeVisible();
  if (celular(page)) await main.getByRole("button", { name: /E-mails/ }).click();
  else {
    // PC: o fio ocupa o lugar da lista; "Lista" volta a ela, ainda filtrada
    await expect(lista).toHaveCount(0);
    await expect(main.getByTestId("emails-posicao")).toContainText(" de ");
    await main.getByRole("button", { name: "Voltar à lista" }).click();
    await expect(lista.getByRole("option", { name: /Enviado/ })).toBeVisible();
    await expect(main.getByTestId("emails-contagem")).toContainText("1–");
    // ao pousar o mouse: marcar, Análise e abrir o fio — e nada de arquivar, apagar ou adiar
    const linha = lista.getByRole("option", { name: /Enviado/ });
    await linha.hover();
    await expect(linha.getByRole("link", { name: "Abrir na Análise" })).toBeVisible();
    await expect(linha.getByRole("button", { name: "Abrir o fio" })).toBeVisible();
    await expect(linha.getByRole("button", { name: /arquivar|apagar|adiar/i })).toHaveCount(0);
  }
  const sobra = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(sobra).toBeLessThanOrEqual(0);
});

test("E-mails: o link antigo de /conversas/<id> vai para o fio e e-mail não aparece em Conversas", async ({ page }) => {
  const cab = { headers: { "X-Kinsight-Caso": "caso-gmail" } };
  const fios = await (await page.request.get("/api/emails", cab)).json();
  const item = fios.itens[0].ids_recente[0];
  const conversa = (await (await page.request.get(`/api/audios/${item}`, cab)).json()).conversa_id;
  await page.goto(`/conversas/${conversa}?audio=${item}`);
  await expect(page).toHaveURL(/\/emails\?fio=/);
  await expect(page.locator("main").getByRole("heading", { name: fios.itens[0].assunto })).toBeVisible(); // fio aberto (PC e celular)
  const lista = await (await page.request.get("/api/conversas", cab)).json();
  expect(lista.map((c: { id: number }) => c.id)).not.toContain(conversa);
});

test("E-mails: o corpo abre em HTML (imagem remota bloqueada), Texto alterna e as teclas passam do quadro", async ({ page }) => {
  const cab = { headers: { "X-Kinsight-Caso": "caso-gmail" } };
  const fios = await (await page.request.get("/api/emails?busca=Oferta", cab)).json();
  const fio = fios.itens.find((f: { assunto: string }) => f.assunto === "Oferta");
  expect(fio).toBeTruthy();
  await page.goto(`/emails?fio=${encodeURIComponent(fio.fio)}`);
  await assentar(page);
  const main = page.locator("main");
  if (celular(page)) {
    // celular intocado: texto e o botão Original (HTML) em janela, como antes
    await expect(main.getByRole("button", { name: "Original (HTML)" })).toBeVisible();
    await expect(main.locator("iframe")).toHaveCount(0);
    return;
  }
  const quadro = main.locator('iframe[title="E-mail em HTML"]');
  await expect(quadro).toBeVisible();
  await expect(quadro).toHaveAttribute("sandbox", "allow-same-origin");
  await expect(main.getByText(/Imagens remotas bloqueadas: 1/)).toBeVisible();
  // lê o quadro pelo documento do pai (frameLocator injeta script, que o sandbox bloqueia por desenho)
  const doQuadro = () =>
    quadro.evaluate((el) => {
      const d = (el as HTMLIFrameElement).contentDocument!;
      return { negrito: d.querySelector("b")?.textContent, imagens: d.querySelectorAll("img").length, altura: el.getBoundingClientRect().height };
    });
  const lido = await doQuadro();
  expect(lido.negrito).toBe("oferta");
  expect(lido.imagens).toBe(0); // a imagem remota nem entra no quadro
  expect(lido.altura).toBeGreaterThan(20);
  expect(lido.altura).toBeLessThan(400); // a altura é a do e-mail, não a de uma janela de rolagem
  // as teclas de dentro do quadro chegam à página (onde ficam os atalhos e o ↑/↓ entre fios)
  await page.evaluate(() => {
    (window as unknown as { teclas: string[] }).teclas = [];
    window.addEventListener("keydown", (e) => (window as unknown as { teclas: string[] }).teclas.push(e.key));
  });
  await quadro.evaluate((el) => {
    (el as HTMLIFrameElement).contentDocument!.dispatchEvent(new KeyboardEvent("keydown", { key: "2", bubbles: true }));
  });
  expect(await page.evaluate(() => (window as unknown as { teclas: string[] }).teclas)).toContain("2");
  // Texto ↔ HTML
  await main.getByRole("button", { name: "Texto", exact: true }).click();
  await expect(quadro).toHaveCount(0);
  await expect(main.getByText("Corpo do e-mail sintético.")).toBeVisible();
  await main.getByRole("button", { name: "HTML", exact: true }).click();
  await expect(quadro).toBeVisible();
});
