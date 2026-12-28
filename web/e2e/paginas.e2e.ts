import { assentar, celular, expect, test } from "./apoio";

// Toda página do menu abre com o caso sintético, no computador e no celular, sem erro no console, sem resposta
// de erro da API e sem cair no aviso "Não foi possível abrir esta página". `marca` é um texto que só aparece
// quando a página desenhou o conteúdo (não só a moldura); `noCelular`, quando lá o conteúdo é outro.
const PAGINAS: { rota: string; marca: string | RegExp; noCelular?: string }[] = [
  { rota: "/", marca: "Painel" },
  { rota: "/explorar", marca: "Vou entregar amanhã" },
  { rota: "/analise", marca: /25 itens/, noCelular: "A Análise é feita para a tela do computador" },
  { rota: "/triagem", marca: "Triagem por IA" },
  { rota: "/calibracao", marca: "Calibração da IA" },
  { rota: "/sintese", marca: "Síntese" },
  { rota: "/pessoas", marca: "Pessoas" },
  { rota: "/vozes", marca: "Vozes" },
  { rota: "/rostos", marca: "Rostos" },
  { rota: "/conversas", marca: "Grupo da obra" },
  { rota: "/emails", marca: "Este caso não tem e-mails" },
  { rota: "/arquivos", marca: "Este caso não tem arquivos de Drive, backup ou aparelho" },
  { rota: "/notas", marca: "Este caso não tem notas" },
  { rota: "/calendario", marca: "Este caso não tem eventos de calendário" },
  { rota: "/fotos", marca: "Este caso não tem fotos da nuvem" },
  { rota: "/atividade", marca: "Este caso não tem atividade do Google" },
  { rota: "/atividade-aparelho", marca: "Este caso não tem atividade do aparelho" },
  { rota: "/participantes", marca: "Participantes" },
  { rota: "/rede", marca: "Comunidades (1)" },
  { rota: "/cruzamento", marca: "Cruzamento de fontes" },
  { rota: "/entre-casos", marca: "Casos" },
  { rota: "/identificadores", marca: "Identificadores citados" },
  { rota: "/espelhos", marca: "Conteúdo repetido" },
  { rota: "/portatil", marca: "Pacotes gerados" },
  { rota: "/pacote-ia", marca: "Pacotes gerados" },
  { rota: "/fontes", marca: "Relatório UFDR (Cellebrite)" },
  { rota: "/fontes/importar", marca: "Importar dados" },
  { rota: "/fontes/retornos-google", marca: "Nenhum retorno de dados cadastrais" },
  { rota: "/processamento", marca: "Central de processamento" },
  { rota: "/tarefas", marca: "Importar relatorio.ufdr" },
  { rota: "/casos", marca: "Novo caso" },
  { rota: "/caso", marca: "Configurações do caso" },
  { rota: "/personalizar", marca: "Personalizar" },
  { rota: "/admin", marca: "Administração" },
  { rota: "/consumo-ia", marca: "Consumo de IA" },
];

for (const { rota, marca, noCelular } of PAGINAS) {
  test(`abre ${rota}`, async ({ page }) => {
    await page.goto(rota);
    await assentar(page);
    // /pessoas abre a primeira pessoa (?id=…) quando o caso tem alguma
    await expect(page).toHaveURL(new RegExp(`${rota.replace(/\//g, "\\/")}(\\?id=\\d+)?$`));
    await expect(page.getByText("Não foi possível abrir esta página.")).toHaveCount(0);
    await expect(
      page
        .locator("main")
        .getByText((celular(page) && noCelular) || marca)
        .first(),
    ).toBeVisible();
    // A página não vaza para os lados (rolagem horizontal da tela inteira é sempre defeito, mais ainda no celular).
    const sobra = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(sobra, "largura que sobra para fora da tela").toBeLessThanOrEqual(0);
  });
}
