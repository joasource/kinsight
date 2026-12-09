import { assentar, expect, test } from "./apoio";

// O caso sintético não tem retorno da Apple: a lista de fontes ganha aqui uma fonte do tipo, só para o bloco
// "Grupos de arquivos" ser desenhado no computador e no celular (a operação em si é testada no pytest).
test("Fontes: bloco Grupos de arquivos de um retorno da Apple", async ({ page }) => {
  await page.route("**/api/fontes", async (rota) => {
    const resposta = await rota.fetch();
    const fontes = await resposta.json();
    const grupo = (g: string, rotulo: string, estado: string) => ({
      grupo: g,
      rotulo,
      estado,
      pasta: "/media/disco/retorno-da-apple/uma-pasta-de-nome-bem-comprido-para-caber",
      zips: 9,
      tamanho: 34_000_000_000,
      livre: 500_000_000_000,
      indisponiveis: estado === "importado" ? 1 : 0,
      sem_sha256: estado === "depois" ? 9 : 0,
    });
    const apple = {
      ...fontes[0],
      id: 999,
      tipo: "apple_telematico",
      rotulo: "Retorno sintético",
      parametros: { alvo: "1234567" },
      grupos: [grupo("fotos", "Fotos e vídeos", "importado"), grupo("backup", "Backup do aparelho", "depois"), grupo("demais", "Demais dados", "importado")],
    };
    await rota.fulfill({ response: resposta, json: [...fontes, apple] });
  });
  await page.goto("/fontes");
  await assentar(page);
  // a fonte do Google do caso sintético também tem o bloco: a da Apple é a última da lista
  const bloco = page.getByTestId("grupos-fonte").last();
  await expect(bloco.getByText("não importado")).toBeVisible();
  await expect(bloco.getByText("Demais dados")).toBeVisible();
  // "Demais dados" importado não oferece Mover: o botão é só o das fotos
  await bloco.getByRole("button", { name: "Mover" }).click();
  await expect(page.getByText("Apagar os zips da origem depois de conferidos")).toBeVisible();
  await page.getByRole("button", { name: "Cancelar" }).click();
  await bloco.getByRole("button", { name: "Importar" }).click();
  await expect(page.getByRole("button", { name: "Conferir a pasta" })).toBeVisible();
  const sobra = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(sobra).toBeLessThanOrEqual(0);
});

test("Importar da Apple: três caixas, como no Google", async ({ page }) => {
  const grupo = (g: string, rotulo: string, pendente = false) => ({
    grupo: g,
    rotulo,
    escolha: "agora",
    zips: 9,
    tamanho: 34_000_000_000,
    segundos: 600,
    pendente,
  });
  await page.route("**/api/operacoes/previa", (rota) =>
    rota.fulfill({
      json: {
        pasta: "/dados",
        valido: true,
        zips: 27,
        membros: 100,
        tamanho: 102_000_000_000,
        ignorados: [],
        avisos: [],
        estimativa: { bytes_a_ler: 102_000_000_000, vazao_bps: 100_000_000, segundos: 1020, espaco_extra_bytes: 0 },
        alvos: [
          {
            alvo: "1234567",
            conta: null,
            zips: 27,
            membros: 100,
            tamanho: 102_000_000_000,
            avisos: [],
            fonte_existente: null,
            categorias: [],
            backup: null,
            grupos: [grupo("fotos", "Fotos e vídeos"), grupo("backup", "Backup do aparelho"), grupo("demais", "Demais dados", true)],
          },
        ],
      },
    }),
  );
  await page.goto("/fontes/importar");
  await assentar(page);
  await page.getByRole("button", { name: /Retorno da Apple/ }).click();
  await page.getByPlaceholder("/caminho/para/Dados_Index").fill("/dados");
  await page.getByRole("button", { name: "Ler o inventário" }).click();
  await page.getByRole("checkbox", { name: "Demais dados" }).uncheck();
  await expect(page.getByRole("checkbox", { name: "Backup do aparelho" })).not.toBeChecked();
  await expect(page.getByRole("checkbox", { name: "Fotos e vídeos" })).toBeChecked();
  const sobra = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(sobra).toBeLessThanOrEqual(0);
});
