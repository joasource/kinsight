// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { AudioItem } from "@/api/types";
import { Envoltorio, fetchFalso } from "@/test/util";
import { alvoDoMenu, estadoEm, filtrosDoItem, linhaDoItem, MenuItem, textoDoItem } from "./MenuItem";

const item = (p: Partial<AudioItem>) =>
  ({
    id: 1,
    tags: [],
    de_titular: 0,
    remetente: null,
    remetente_nome: null,
    item_tipo: "texto",
    texto: null,
    transcricao: null,
    anexos: [],
    conversa_id: 7,
    conversa_nome: "Grupo Obra",
    fonte_id: 1,
    ts_local: "2024-05-06T10:00:00",
    relevancia: null,
    verificado: false,
    tem_arquivo: false,
    ...p,
  }) as unknown as AudioItem;

describe("menu do item: regras", () => {
  it("vale para os selecionados se o clicado está entre eles; senão só para ele", () => {
    expect(alvoDoMenu(new Set([3, 4]), 4)).toEqual([3, 4]);
    expect(alvoDoMenu(new Set([3, 4]), 9)).toEqual([9]);
    expect(alvoDoMenu(new Set(), 9)).toEqual([9]);
  });
  it("marca todos/alguns/nenhum, contando os não carregados como sem", () => {
    const l = [item({ id: 1, tags: ["pix"] }), item({ id: 2, tags: ["pix"] })];
    const pix = (a: AudioItem) => a.tags.includes("pix");
    expect(estadoEm(l, 2, pix)).toBe("todos");
    expect(estadoEm(l, 3, pix)).toBe("alguns");
    expect(estadoEm(l, 2, () => false)).toBe("nenhum");
  });
  it("copia texto e linha com tabulação, sem quebras dentro das colunas", () => {
    const a = item({ id: 12, texto: "oi\ntudo\tbem", remetente: "55@s", remetente_nome: "Ana" });
    expect(textoDoItem(a)).toBe("oi\ntudo\tbem");
    const cols = linhaDoItem(a).split("\t");
    expect(cols[0]).toBe("#12");
    expect(cols[3]).toBe("Grupo Obra");
    expect(cols[4]).toBe("Ana");
    expect(cols[5]).toBe("oi tudo bem");
    expect(textoDoItem(item({ texto: null, anexos: [{ id: 5, tipo: "documento", nome: "nota.pdf" }] as never }))).toBe("nota.pdf");
  });
  it("Filtrar por: fonte só com várias fontes; sem remetente e sem marcador viram os Vazios", () => {
    const cols = filtrosDoItem(item({}), false, () => "x");
    expect(cols.map((c) => c.coluna)).toEqual(["conversa", "remetente", "data", "tipo", "etiquetas"]);
    expect(cols.find((c) => c.coluna === "remetente")!.rotulo).toBe("Sem remetente");
    expect(cols.find((c) => c.coluna === "etiquetas")!.rotulo).toBe("Sem marcador");
    expect(filtrosDoItem(item({ tags: ["pix"] }), true, () => "Moto G").map((c) => c.rotulo)).toContain("Fonte: Moto G");
  });
});

const marcadores = { "/api/marcadores": { marcadores: [{ nome: "pix", cor: "#ff0000", tecla: "4", comentario: null, n: 2 }], paleta: [] } };

function montar(p: Partial<Parameters<typeof MenuItem>[0]> = {}) {
  const props = {
    alvo: { x: 10, y: 10, item: item({ tags: ["pix"] }), ids: [1] },
    itens: [item({ tags: ["pix"] })],
    marcados: new Set<number>(),
    podeEditar: true,
    comFonte: false,
    nomeFonte: () => "fonte",
    set: vi.fn(),
    urlExplorador: (id: number) => `/explorar?audio=${id}`,
    urlConversa: () => "/conversas/7?audio=1",
    onAbrir: vi.fn(),
    onSelecionar: vi.fn(),
    onSelecionarTodos: vi.fn(),
    onLimparSelecao: vi.fn(),
    onGerenciar: vi.fn(),
    onProcessar: vi.fn(),
    onVer: vi.fn(),
    onIr: vi.fn(),
    onFechar: vi.fn(),
    ...p,
  };
  render(<MenuItem {...props} />, { wrapper: Envoltorio });
  return props;
}

const opcao = (nome: RegExp | string) => screen.getByRole("menuitem", { name: nome });

describe("MenuItem", () => {
  it("Filtrar por abre o submenu e filtra pelo valor do item", () => {
    fetchFalso({ ...marcadores, "/api/audios/1": { id: 1 } });
    const p = montar();
    expect(screen.getByText("Item #1")).toBeInTheDocument();
    fireEvent.mouseEnter(opcao(/Filtrar por/));
    fireEvent.click(opcao(/Conversa: Grupo Obra/));
    expect(p.set).toHaveBeenCalledWith(expect.objectContaining({ conversas: "7" }));
    expect(p.onFechar).toHaveBeenCalled();
  });

  it("teclado: ↓ anda, → abre o submenu com o foco na 1ª opção, ← volta, Esc fecha", () => {
    fetchFalso({ ...marcadores, "/api/audios/1": { id: 1 } });
    const p = montar();
    // "Abrir a mídia" fica desligada (item sem arquivo): o foco começa na seguinte
    expect(document.activeElement).toBe(opcao("Abrir na conversa"));
    const copiar = opcao(/^Copiar/);
    copiar.focus();
    fireEvent.keyDown(copiar, { key: "ArrowRight" });
    expect(document.activeElement).toBe(opcao("Número do item"));
    fireEvent.keyDown(document.activeElement!, { key: "ArrowDown" });
    // "Texto" fica desligada (item sem texto): ↓ pula para a seguinte
    expect(document.activeElement).toBe(opcao(/Linha da tabela/));
    fireEvent.keyDown(document.activeElement!, { key: "ArrowLeft" });
    expect(document.activeElement).toBe(copiar);
    expect(screen.queryByRole("menuitem", { name: "Número do item" })).toBeNull();
    fireEvent.keyDown(copiar, { key: "Escape" });
    expect(p.onFechar).toHaveBeenCalled();
  });

  it("marcador que todos têm vem marcado e o clique tira", async () => {
    const f = fetchFalso({ ...marcadores, "/api/audios/1": { id: 1 }, "/api/marcadores/aplicar": { ids: [1] } });
    montar();
    fireEvent.mouseEnter(opcao(/^Marcadores/));
    const pix = await screen.findByRole("menuitemcheckbox", { name: /pix/ });
    expect(pix).toHaveAttribute("aria-checked", "true");
    fireEvent.click(pix);
    await waitFor(() => expect(f.mock.calls.some(([u]) => String(u).includes("/marcadores/aplicar"))).toBe(true));
    const [, init] = f.mock.calls.find(([u]) => String(u).includes("/marcadores/aplicar")) as unknown as [string, RequestInit];
    expect(JSON.parse(String(init.body))).toMatchObject({ ids: [1], marcadores: ["pix"], remover: true });
  });

  it("vários selecionados: título com a quantidade, baixar só de um por vez; sem escrita não grava nada", () => {
    fetchFalso(marcadores);
    montar({
      alvo: { x: 10, y: 10, item: item({ id: 1 }), ids: [1, 2] },
      itens: [item({ id: 1 }), item({ id: 2 })],
      marcados: new Set([1, 2]),
      podeEditar: false,
    });
    expect(screen.getByText("2 itens selecionados")).toBeInTheDocument();
    expect(opcao(/Baixar o original/)).toBeDisabled();
    expect(opcao(/Limpar a seleção \(2\)/)).toBeInTheDocument();
    for (const n of [/^Marcadores/, /Minha relevância/, /verificado/, /Processar/]) expect(screen.queryByRole("menuitem", { name: n })).toBeNull();
  });

  it("de um relacionamento: só o clicado, sem Selecionar todos; fora do resultado, Destacar apagado e Ir para o item", () => {
    fetchFalso(marcadores);
    const fora = item({ id: 9 });
    const p = montar({
      alvo: { x: 10, y: 10, item: fora, ids: [9], rel: { rotulo: "Contexto", lista: [fora] } },
      itens: [item({ id: 1 })],
      marcados: new Set([1]),
      onDestacar: vi.fn(),
      onIrItem: vi.fn(),
    });
    expect(screen.getByText("Item #9 · Contexto")).toBeInTheDocument();
    expect(screen.queryByRole("menuitem", { name: /Selecionar todos/ })).toBeNull();
    expect(screen.queryByRole("menuitem", { name: /Limpar a seleção/ })).toBeNull();
    expect(opcao("Destacar na tabela")).toBeDisabled();
    fireEvent.click(opcao("Selecionar"));
    expect(p.onSelecionar).toHaveBeenCalledWith(9);
    fireEvent.click(opcao("Ir para o item"));
    expect(p.onIrItem).toHaveBeenCalledWith(9);
  });

  it("de um relacionamento, item no resultado: Destacar na tabela destaca", () => {
    fetchFalso(marcadores);
    const a = item({ id: 1 });
    const p = montar({ alvo: { x: 10, y: 10, item: a, ids: [1], rel: { rotulo: "Respostas", lista: [a] } }, itens: [a], onDestacar: vi.fn() });
    fireEvent.click(opcao("Destacar na tabela"));
    expect(p.onDestacar).toHaveBeenCalledWith(1);
  });

  it("de um relacionamento, item ainda não carregado (tabela por partes): Destacar fica ligado e procura", () => {
    fetchFalso(marcadores);
    const a = item({ id: 9 });
    const p = montar({
      alvo: { x: 10, y: 10, item: a, ids: [9], rel: { rotulo: "Respostas", lista: [a] } },
      itens: [],
      naTabela: () => null,
      onDestacar: vi.fn(),
    });
    expect(opcao("Destacar na tabela")).toBeEnabled();
    fireEvent.click(opcao("Destacar na tabela"));
    expect(p.onDestacar).toHaveBeenCalledWith(9);
  });
});
