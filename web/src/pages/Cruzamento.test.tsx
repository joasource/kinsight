// @vitest-environment jsdom
import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Cruzamento as TCruzamento, Dialogo, FonteCruzada, MomentoForaDoPadrao, NumeroCruzado, ParFontes } from "@/api/types";
import { Envoltorio, resposta } from "@/test/util";
import Cruzamento from "./Cruzamento";

const fonte = (id: number): FonteCruzada => ({
  id,
  tipo: "ufdr",
  rotulo: `Celular ${id}`,
  itens: 10,
  modelo: null,
  aparelho: null,
  imei: `11${id}`,
  titulares: [],
});

const lado = (id: number, f: number) => ({
  id,
  jid: `${id}@g.us`,
  tipo: "grupo" as const,
  nome: null,
  conta: `55279000001${id}`,
  conta_nome: `Conta ${id}`,
  conta_telefone: null,
  itens: 5,
  de: "2024-03-01 10:00:00",
  ate: "2024-03-09 10:00:00",
  apagadas: 0,
  so_neste: 5,
  so_no_periodo: 2,
  fontes: [f],
});

const dialogo = (id: number, fontes: number[], nome: string): Dialogo => ({
  dialogo_id: id,
  comuns: 3,
  lados: fontes.map((f, i) => lado(id * 10 + i, f)),
  fontes,
  jid: `${id}@g.us`,
  nome,
});

const momento = (i: number): MomentoForaDoPadrao => ({
  tipo: "pico",
  inicio_ts: i * 600,
  inicio_local: `2024-03-${String(i + 1).padStart(2, "0")}T21:40:00`,
  fim_local: `2024-03-${String(i + 1).padStart(2, "0")}T21:50:00`,
  item_id: i,
  forca: 100 - i,
  unidades: [{ id: 1, rotulo: "Celular 1", itens: 20, normal: 2, horas: null, item_id: i, conversa_id: 1 }],
});

export const BASE: TCruzamento = {
  fontes: [fonte(1), fonte(2)],
  varias: true,
  entre_aparelhos: [],
  grupos: [],
  numeros_total: 0,
  numeros: [],
  arquivos_total: 0,
  arquivos: [],
  duplicatas: { msg_uid: 2 },
};

const numero = (i: number, nome: string, fontes: number[], comConversa = fontes): NumeroCruzado => ({
  numero: `55270000${String(i).padStart(4, "0")}`,
  telefone: `+55 (27) 0000-${String(i).padStart(4, "0")}`,
  rotulo: null,
  por_fonte: Object.fromEntries(
    fontes.map((f) => [
      f,
      { nomes: [nome], conversas: comConversa.includes(f) ? [i * 10 + f] : [], grupos: 0, itens: comConversa.includes(f) ? 4 : 0, contato: true },
    ]),
  ),
  conversas: comConversa.map((f) => i * 10 + f),
  fontes_com_conversa: comConversa.length,
  itens: 4,
});

const ocorrencia = (id: number, fonte_id: number, conversa_id: number) => ({
  id,
  fonte_id,
  conversa_id,
  ts_local: "2024-03-10 09:00:00",
  tipo: "imagem" as const,
  conversa: `Conversa ${conversa_id}`,
});

function montar(c: TCruzamento, momentos = 0) {
  // a coluna é a tela do telefone (a mesa do computador tem os testes em pages/cruzamento/)
  vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener: () => {}, removeEventListener: () => {} }));
  vi.stubGlobal(
    "fetch",
    vi.fn(async (u: string | URL | Request) =>
      resposta(
        String(u).includes("fora-do-padrao")
          ? { unidade: "fonte", unidades: 2, pico: Array.from({ length: momentos }, (_, i) => momento(i)), silencio: [], apagadas: [] }
          : c,
      ),
    ),
  );
  return render(
    <Envoltorio url="/cruzamento">
      <Cruzamento />
    </Envoltorio>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("Cruzamento", () => {
  it("põe os momentos no fim, mostra 5 e traz mais 10 por clique", async () => {
    montar({ ...BASE, mesmo_aparelho: [dialogo(9, [1], "Grupo de um celular só")] }, 18);
    const titulo = await screen.findByText("Momentos fora do padrão");
    const bloco = titulo.closest("section")!;
    await within(bloco).findByText(/Picos juntos/);
    expect(bloco.nextElementSibling).toBeNull();
    expect(screen.getByText("Contas diferentes no mesmo aparelho").compareDocumentPosition(bloco) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    const abrir = () => within(bloco).getAllByText("abrir conversa");
    expect(abrir()).toHaveLength(5);
    fireEvent.click(within(bloco).getByText("Ver mais (13 faltam)"));
    expect(abrir()).toHaveLength(15);
    fireEvent.click(within(bloco).getByText(/Silêncios juntos/));
    fireEvent.click(within(bloco).getByText(/Picos juntos/));
    expect(abrir()).toHaveLength(5);
    expect(within(bloco).queryByText(/mais fortes/)).toBeNull();
  });

  it("diz quando a lista é a dos 50 mais fortes", async () => {
    montar(BASE, 50);
    expect(await screen.findByText(/A lista para nos 50 mais fortes/)).toBeVisible();
  });

  it("contas no mesmo aparelho ficam recolhidas e sem a coluna só neste lado", async () => {
    montar({ ...BASE, mesmo_aparelho: [dialogo(9, [1], "Grupo de um celular só")] });
    const bloco = (await screen.findByText("Contas diferentes no mesmo aparelho")).closest("details")!;
    expect(bloco.open).toBe(false);
    expect(within(bloco).getByText("(1 conversa, fora da contagem)")).toBeInTheDocument();
    expect(within(bloco).queryByText("Só neste lado")).toBeNull();
  });

  it("mostra uma linha por grupo com o que falta no período comum", async () => {
    montar({ ...BASE, grupos: [dialogo(5, [1, 2], "Grupo da obra")] });
    const linha = (await screen.findByText("Grupo da obra")).closest("details")!;
    expect(linha.open).toBe(false);
    expect(within(linha).getByText("4 faltam no período comum")).toBeInTheDocument();
    expect(within(linha).getByText("Fora do período comum")).toBeInTheDocument();
  });

  it("busca os números por nome ou telefone e filtra por aparelhos, 50 por vez", async () => {
    const lista = [
      numero(1, "Oficina Ação", [1, 2]),
      numero(2, "Beto", [1, 2], [1]),
      numero(3, "Lúcia", [1, 2, 3], []),
      ...Array.from({ length: 50 }, (_, i) => numero(100 + i, `Contato ${i}`, [1, 2])),
    ];
    const tres = [fonte(1), fonte(2), fonte(3)];
    montar({ ...BASE, fontes: tres, numeros: lista, numeros_total: 4000 });
    const bloco = (await screen.findByLabelText("Buscar nome ou telefone")).closest("section")!;
    const linhas = () => bloco.querySelectorAll("tbody tr").length;
    expect(linhas()).toBe(50);
    expect(within(bloco).getByText(/A página recebeu os 53 mais relevantes de 4\.000/)).toBeInTheDocument();
    fireEvent.click(within(bloco).getByText("Ver mais (3 faltam)"));
    expect(linhas()).toBe(53);
    const busca = within(bloco).getByLabelText("Buscar nome ou telefone");
    fireEvent.change(busca, { target: { value: "acao" } });
    expect(linhas()).toBe(1);
    fireEvent.change(busca, { target: { value: "0000-0002" } });
    expect(linhas()).toBe(1);
    fireEvent.change(busca, { target: { value: "" } });
    fireEvent.click(within(bloco).getByText("Conversa em 2+ fontes"));
    expect(linhas()).toBe(50);
    expect(within(bloco).queryByText("Beto")).toBeNull();
    fireEvent.click(within(bloco).getByText("Conversa em 2+ fontes"));
    fireEvent.click(within(bloco).getByText("Em 3+ fontes"));
    expect(linhas()).toBe(1);
  });

  it("duas extrações do mesmo aparelho não contam como três fontes", async () => {
    const fontes = [fonte(1), { ...fonte(2), imei: "111" }, fonte(3)];
    montar({ ...BASE, fontes, numeros: [numero(1, "Beto", [1, 2, 3])], numeros_total: 1 });
    fireEvent.click(await screen.findByText("Em 3+ fontes"));
    expect(screen.getByText("Nenhum número com esses filtros.")).toBeInTheDocument();
  });

  it("junta as ocorrências do arquivo por conversa, com ×N", async () => {
    const itens = [ocorrencia(1, 1, 7), ocorrencia(2, 1, 7), ocorrencia(3, 1, 7), ocorrencia(4, 2, 8)];
    montar({ ...BASE, arquivos: [{ sha256: "A".repeat(64), tipo: "imagem", fontes: 2, itens }], arquivos_total: 1 });
    const bloco = (await screen.findByText("Arquivos iguais em fontes diferentes")).closest("section")!;
    expect(within(bloco).getAllByRole("link")).toHaveLength(2);
    fireEvent.click(within(bloco).getByRole("button", { name: /×3/ }));
    expect(within(bloco).getAllByRole("link")).toHaveLength(5);
  });

  it("os totais levam ao bloco sem mexer no endereço", async () => {
    const rolar = vi.fn();
    Element.prototype.scrollIntoView = rolar;
    montar(BASE);
    fireEvent.click((await screen.findByText("terceiros vistos em mais de uma fonte")).closest("button")!);
    expect(rolar).toHaveBeenCalledOnce();
    expect((rolar.mock.contexts[0] as Element).id).toBe("s-numeros");
  });

  const par = (a: number, b: number, extra: Partial<ParFontes> = {}): ParFontes => ({
    a,
    b,
    numeros: 0,
    numeros_com_conversa: 0,
    grupos: 0,
    entre: 0,
    arquivos: 0,
    ...extra,
  });
  const tres: TCruzamento = {
    ...BASE,
    fontes: [fonte(1), fonte(2), fonte(3)],
    grupos: [dialogo(5, [1, 2], "Grupo da obra"), dialogo(6, [2, 3], "Grupo do frete")],
    numeros: [numero(1, "Oficina", [1, 2]), numero(2, "Beto", [1, 2], [1]), numero(3, "Lúcia", [2, 3])],
    numeros_total: 3,
    pares: [par(1, 2, { numeros: 2, numeros_com_conversa: 1, grupos: 1 }), par(1, 3), par(2, 3, { numeros: 1, numeros_com_conversa: 1, grupos: 1 })],
  };

  it("sem o mapa com duas fontes", async () => {
    montar(BASE);
    await screen.findByText("Nenhum grupo em comum.");
    expect(screen.queryByText("Mapa das fontes")).toBeNull();
  });

  it("o par do mapa filtra as listas e as colunas, e o segundo clique limpa", async () => {
    montar(tres);
    const mapa = (await screen.findByText("Mapa das fontes")).closest("section")!;
    expect(mapa.querySelectorAll("svg line.stroke-border-strong")).toHaveLength(2); // o par sem nada não tem linha
    const numeros = () => document.getElementById("s-numeros")!;
    const botao = within(mapa).getByRole("button", { name: /Celular 1 ↔ Celular 2/ });
    fireEvent.click(botao);
    expect(botao).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("status")).toHaveTextContent("os Momentos não são filtrados");
    expect(screen.queryByText("Grupo do frete")).toBeNull();
    expect(within(numeros()).getByText(/2 neste par, 1 com conversa nas duas/)).toBeInTheDocument();
    expect(within(numeros()).getAllByRole("columnheader")).toHaveLength(3); // número e as duas fontes
    expect(numeros().querySelectorAll("tbody tr")).toHaveLength(2);
    fireEvent.click(within(numeros()).getByText("Conversa em 2+ fontes"));
    expect(numeros().querySelectorAll("tbody tr")).toHaveLength(1);
    fireEvent.click(botao);
    expect(screen.queryByRole("status")).toBeNull();
    expect(screen.getByText("Grupo do frete")).toBeInTheDocument();
  });

  it("par cujos itens ficaram fora do corte não vira nada em comum", async () => {
    montar({ ...tres, numeros_total: 9, arquivos_total: 9, pares: [par(1, 3, { numeros: 4, arquivos: 5 }), par(1, 2), par(2, 3)] });
    const mapa = (await screen.findByText("Mapa das fontes")).closest("section")!;
    fireEvent.click(within(mapa).getByRole("button", { name: /Celular 1 ↔ Celular 3/ }));
    const arquivos = document.getElementById("s-arquivos")!;
    expect(arquivos).toHaveTextContent("Este par tem 5, mas nenhum está entre os mais repetidos do caso");
    expect(arquivos).not.toHaveTextContent("Nada em comum neste par.");
    expect(document.getElementById("s-numeros")!).toHaveTextContent("Este par tem 4, mas nenhum está entre os mais relevantes do caso");
  });
});
