import { assentar, expect, test } from "./apoio";

// Página "Caso portátil" do app: a prévia, o recorte que a muda, gerar como tarefa e baixar o .zip pronto.
test("Caso portátil: prévia, gerar e baixar", async ({ page }) => {
  await page.goto("/portatil");
  await assentar(page);
  const main = page.locator("main");
  await expect(main.getByText("Conversas e mídias").first()).toBeVisible();
  // com a F4 completa não resta módulo desligado ("em breve")
  await expect(main.getByText(/em breve/)).toHaveCount(0);
  await expect(main.getByRole("checkbox", { name: /Painel/ })).toBeEnabled();
  await expect(main.getByRole("checkbox", { name: /Contatos, ligações/ })).toBeEnabled();
  await expect(main.getByRole("checkbox", { name: /Cruzamento e no mesmo momento/ })).toBeEnabled();
  await expect(main.getByRole("checkbox", { name: /Vozes e rostos/ })).toBeEnabled();
  await expect(main.getByRole("checkbox", { name: /Rede de vínculos/ })).toBeEnabled();
  await expect(main.getByRole("checkbox", { name: /Explorador/ })).toBeEnabled();
  // dependência entre módulos: tirar Pessoas tira a Rede junto e a prévia continua carregando (antes: erro "precisa de")
  await main.getByRole("checkbox", { name: /^Pessoas/ }).uncheck();
  await expect(main.getByRole("checkbox", { name: /Rede de vínculos/ })).not.toBeChecked();
  await expect(main.getByText(/precisa de: Pessoas/)).toHaveCount(0);
  await expect(main.getByRole("checkbox", { name: /Painel/ })).toBeEnabled();
  await main.getByRole("checkbox", { name: /Rede de vínculos/ }).check(); // pôr a Rede devolve Pessoas
  await expect(main.getByRole("checkbox", { name: /^Pessoas/ })).toBeChecked();
  // predefinição "Defesa e juízo (sem IA)": tira as camadas de máquina e, com elas, os módulos que dependem delas
  await main.getByLabel("Predefinição").selectOption({ label: "Defesa e juízo (sem IA)" });
  await expect(main.getByText(/Camadas da análise: 3 de/)).toBeVisible();
  await expect(main.getByRole("checkbox", { name: /Síntese da IA/ })).toBeDisabled();
  await expect(main.getByText(/precisa de:/).first()).toBeVisible();
  // o que o analista mexer vale sobre a predefinição: devolve a camada de IA e a Síntese volta
  await main.getByText(/Camadas da análise/).click();
  await main.getByRole("checkbox", { name: /^Fatos/ }).check();
  await expect(main.getByRole("checkbox", { name: /Síntese da IA/ })).toBeEnabled();
  await main.getByLabel("Predefinição").selectOption({ label: "Equipe (com IA)" });
  await expect(main.getByText(/Camadas da análise: 14 de 14/)).toBeVisible();
  // a Equipe leva a camada só do portátil: os módulos de rostos e de vozes valem e a prévia não recusa o pedido (antes ia como "todas")
  await expect(main.getByRole("checkbox", { name: /Grupos de rostos/ }).first()).toBeChecked();
  await expect(main.getByRole("button", { name: "Gerar pacote" })).toBeEnabled();
  // "Só prova" exige marcador: sem ele não gera
  await main.getByLabel("Predefinição").selectOption({ label: "Só prova (marcados)" });
  await expect(main.getByRole("button", { name: "Gerar pacote" })).toBeDisabled();
  await main.getByLabel("Predefinição").selectOption({ label: "Equipe (com IA)" });
  // onde gravar: o padrão do caso vem marcado; "Outra pasta" abre o campo e voltar ao padrão o esconde
  await expect(main.getByRole("radio", { name: /Padrão do caso/ })).toBeChecked();
  await main.getByRole("radio", { name: /Outra pasta no servidor/ }).check();
  await expect(main.getByPlaceholder("/caminho/absoluto/da/pasta")).toBeVisible();
  await main.getByRole("radio", { name: /Padrão do caso/ }).check();
  await expect(main.getByPlaceholder("/caminho/absoluto/da/pasta")).toHaveCount(0);
  // mídias: o padrão é original + miniatura, com todos os tipos marcados e o peso de cada um na prévia
  await expect(main.getByRole("radio", { name: /Original e miniatura/ })).toBeChecked();
  const tipos = main.getByRole("group", { name: "Tipos de mídia" });
  await expect(tipos.getByRole("checkbox")).toHaveCount(6);
  await expect(tipos.getByRole("checkbox", { checked: true })).toHaveCount(6);
  await expect(tipos.getByText(/no recorte ·/).first()).toBeVisible();
  await expect(main.getByText(/\d+ miniaturas/).first()).toBeVisible();
  // só miniaturas: avisa que não serve de prova e que o áudio fica fora; o limite de vídeo (do original) se desliga
  await main.getByRole("radio", { name: /Só miniaturas/ }).check();
  await expect(main.getByText(/NÃO contém os arquivos originais/)).toBeVisible();
  await expect(tipos.getByText(/sem miniatura: fica fora/)).toBeVisible();
  await expect(main.getByLabel("Vídeos até (MB)")).toBeDisabled();
  // sem tipo nenhum não gera; "Sem mídia" tira a escolha de tipos
  for (const c of await tipos.getByRole("checkbox").all()) await c.uncheck();
  await expect(main.getByText(/Escolha ao menos um tipo/)).toBeVisible();
  await expect(main.getByRole("button", { name: "Gerar pacote" })).toBeDisabled();
  await main.getByRole("radio", { name: /Sem mídia/ }).check();
  await expect(main.getByRole("group", { name: "Tipos de mídia" })).toHaveCount(0);
  await expect(main.getByRole("button", { name: "Gerar pacote" })).toBeEnabled();
  // a predefinição preenche o modo e os tipos: "Leve com miniaturas" e "Leve" (sem mídia)
  await main.getByLabel("Predefinição").selectOption({ label: "Leve com miniaturas" });
  await expect(main.getByRole("radio", { name: /Só miniaturas/ })).toBeChecked();
  await expect(main.getByRole("group", { name: "Tipos de mídia" }).getByRole("checkbox", { checked: true })).toHaveCount(6);
  await main.getByLabel("Predefinição").selectOption({ label: "Leve (sem mídia)" });
  await expect(main.getByRole("radio", { name: /Sem mídia/ })).toBeChecked();
  await main.getByLabel("Predefinição").selectOption({ label: "Equipe (com IA)" });
  await expect(main.getByRole("radio", { name: /Original e miniatura/ })).toBeChecked();
  // um tipo desmarcado tira o arquivo da prévia
  const antes = await main
    .getByText(/Arquivos de mídia/)
    .locator("..")
    .innerText();
  await tipos.getByRole("checkbox", { name: /Imagens/ }).uncheck();
  await expect(main.getByText(/Arquivos de mídia/).locator("..")).not.toHaveText(antes);
  await tipos.getByRole("checkbox", { name: /Imagens/ }).check();
  // por celular: a prévia diz o recorte e o outro aparelho sai do pacote
  await main.getByRole("button", { name: "Celular 1", exact: true }).click();
  await expect(main.getByText(/Recorte: só o aparelho Celular 1/)).toBeVisible();
  await main.getByRole("button", { name: "Celular 1", exact: true }).click();
  await expect(main.getByText(/só o aparelho/)).toHaveCount(0);
  // senha: pede 8+ caracteres e a repetição; com senha o pacote não leva mídia
  await main.getByLabel("Senha do pacote").fill("curta");
  await expect(main.getByText("A senha precisa de pelo menos 8 caracteres.")).toBeVisible();
  await expect(main.getByRole("button", { name: "Gerar pacote" })).toBeDisabled();
  await main.getByLabel("Senha do pacote").fill("senha-do-pacote-1");
  await main.getByLabel("Repita a senha").fill("outra-coisa-aqui");
  await expect(main.getByText("As duas senhas não são iguais.")).toBeVisible();
  await main.getByLabel("Repita a senha").fill("senha-do-pacote-1");
  await expect(main.getByRole("button", { name: "Gerar pacote" })).toBeEnabled();
  await expect(main.getByRole("radio", { name: /Original e miniatura/ })).toBeDisabled();
  await expect(main.getByRole("radio", { name: /Sem mídia/ })).toBeChecked();
  await main.getByLabel("Senha do pacote").fill("");
  await expect(main.getByRole("radio", { name: /Original e miniatura/ })).toBeEnabled();
  await expect(main.getByRole("radio", { name: /Original e miniatura/ })).toBeChecked(); // volta ao que estava escolhido
  // um recorte que não pega nada desliga o botão
  await main.getByLabel("De", { exact: true }).fill("2999-01-01");
  await expect(main.getByText(/Nenhuma mensagem dentro do recorte/)).toBeVisible();
  await expect(main.getByRole("button", { name: "Gerar pacote" })).toBeDisabled();
  await main.getByLabel("De", { exact: true }).fill("");
  await expect(main.getByRole("button", { name: "Gerar pacote" })).toBeEnabled();

  await main.getByRole("button", { name: "Gerar pacote" }).click();
  await expect(page).toHaveURL(/\/tarefas\/\d+/);
  await expect(
    page
      .getByText(/portatil-.*|Caso portátil/)
      .filter({ visible: true })
      .first(),
  ).toBeVisible({ timeout: 30_000 });

  await page.goto("/portatil");
  await assentar(page);
  const baixar = page.locator("main a[href*='/api/portatil/pacotes/']").first();
  await expect(baixar).toBeVisible({ timeout: 30_000 });
  const resp = await page.request.get((await baixar.getAttribute("href"))!);
  expect(resp.status()).toBe(200);
  expect(resp.headers()["content-type"]).toContain("zip");
});

// Escolher conversas e levar só as mídias: a seção "Quais conversas" e o pacote sem o módulo Conversas.
test("Caso portátil: escolher conversas e pacote só de mídias", async ({ page }) => {
  await page.goto("/portatil");
  await assentar(page);
  const main = page.locator("main");
  const gerar = main.getByRole("button", { name: "Gerar pacote" });
  await expect(main.getByRole("radio", { name: /Todas as conversas do caso/ })).toBeChecked();
  await expect(gerar).toBeEnabled();

  // só as escolhidas: sem nenhuma marcada não gera; com uma, a prévia passa a contar essa conversa
  await main.getByRole("radio", { name: /Só as que eu escolher/ }).check();
  await expect(main.getByText(/Escolha ao menos uma conversa/)).toBeVisible();
  await expect(gerar).toBeDisabled();
  const lista = main.getByPlaceholder("Filtrar conversas…").locator("xpath=following-sibling::div[1]");
  await lista.getByRole("checkbox").first().check();
  await expect(main.getByText("1 escolhida(s)")).toBeVisible();
  await expect(gerar).toBeEnabled();
  await main.getByRole("button", { name: "limpar" }).click();
  await expect(gerar).toBeDisabled();
  await main.getByRole("button", { name: "marcar as listadas" }).click();
  await expect(gerar).toBeEnabled();
  await main.getByRole("radio", { name: /Todas as conversas do caso/ }).check();
  await expect(gerar).toBeEnabled();

  // sem o módulo Conversas o pacote é só de mídias: sai o que depende do texto e o Explorador vira a porta
  await main.getByRole("checkbox", { name: /^Conversas e mídias/ }).uncheck();
  await expect(main.getByText(/Pacote só de mídias/)).toBeVisible();
  await expect(main.getByText("De quais conversas vêm as mídias")).toBeVisible();
  await expect(main.getByRole("checkbox", { name: /^Pessoas/ })).not.toBeChecked();
  await expect(main.getByRole("checkbox", { name: /Rede de vínculos/ })).not.toBeChecked();
  await expect(main.getByRole("checkbox", { name: /Explorador/ })).toBeChecked();
  await expect(gerar).toBeEnabled();

  // sem o Explorador não há onde ver as mídias: não gera
  await main.getByRole("checkbox", { name: /Explorador/ }).uncheck();
  await expect(main.getByText(/as mídias só aparecem no Explorador e Análise/)).toBeVisible();
  await expect(gerar).toBeDisabled();
  await main.getByRole("checkbox", { name: /Explorador/ }).check();
  await expect(gerar).toBeEnabled();

  // pôr as conversas de volta tira o aviso
  await main.getByRole("checkbox", { name: /^Conversas e mídias/ }).check();
  await expect(main.getByText(/Pacote só de mídias/)).toHaveCount(0);
  await expect(main.getByText("Quais conversas")).toBeVisible();
});
