// @vitest-environment jsdom
import { act, render, renderHook, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it } from "vitest";
import { Envoltorio } from "@/test/util";
import { filtrosParaQuery, lerSalvo, mesmosFiltros, salvoParaTexto, salvosDoCaso, useFiltros, useLembrarFiltros } from "./filtros";

describe("filtrosParaQuery", () => {
  it("monta a query só com os filtros preenchidos", () => {
    expect(filtrosParaQuery({ q: "pix", de: "", contas: "1,2" })).toBe("?q=pix&contas=1%2C2");
    expect(filtrosParaQuery({})).toBe("");
  });
});

describe("useFiltros", () => {
  const usar = (url: string) =>
    renderHook(() => ({ f: useFiltros(), loc: useLocation() }), {
      wrapper: ({ children }: { children: ReactNode }) => <Envoltorio url={url}>{children}</Envoltorio>,
    });

  it("lê da URL só as chaves de filtro, e o modo da busca não conta como filtro ativo", () => {
    const { result } = usar("/audios?q=pix&modo=semantica&aba=2");
    expect(result.current.f.filtros).toEqual({ q: "pix", modo: "semantica" });
    expect(result.current.f.ativos).toBe(1);
  });

  it("set acrescenta e remove (valor vazio) sem tocar no resto", () => {
    const { result } = usar("/audios?q=pix&aba=2");
    act(() => result.current.f.set({ de: "2024-01-01", q: "" }));
    const sp = new URLSearchParams(result.current.loc.search);
    expect(sp.get("de")).toBe("2024-01-01");
    expect(sp.has("q")).toBe(false);
    expect(sp.get("aba")).toBe("2");
  });

  it("limpar tira os filtros e preserva o que não é filtro (aba, seleção)", () => {
    const { result } = usar("/audios?q=pix&contas=3&aba=2&audio=10");
    act(() => result.current.f.limpar());
    expect(result.current.f.filtros).toEqual({});
    const sp = new URLSearchParams(result.current.loc.search);
    expect(sp.get("aba")).toBe("2");
    expect(sp.get("audio")).toBe("10");
  });
});

describe("filtros salvos", () => {
  it("modo exata é o mesmo que sem modo", () => {
    expect(mesmosFiltros({ q: "pix", modo: "exata" }, { q: "pix" })).toBe(true);
    expect(mesmosFiltros({ q: "pix", modo: "hibrida" }, { q: "pix" })).toBe(false);
  });

  it("sem nada de um caso, vale em todos; com conta ou marcador, só no caso em que foi salvo", () => {
    const geral = salvoParaTexto("  Áudios | março ", { itens: "audio", de: "2026-03-15" }, "op-x")!;
    expect(geral).toBe("|Áudios / março|itens=audio&de=2026-03-15");
    const doCaso = salvoParaTexto("Do alvo", { contas: "3", q: "pix" }, "op-x")!;
    expect(doCaso.startsWith("op-x|Do alvo|")).toBe(true);
    expect(lerSalvo(doCaso)!.filtros).toEqual({ contas: "3", q: "pix" });
    expect(salvosDoCaso([geral, doCaso], "op-x").map((s) => s.nome)).toEqual(["Áudios / março", "Do alvo"]);
    expect(salvosDoCaso([geral, doCaso], "outro").map((s) => s.nome)).toEqual(["Áudios / março"]);
  });

  it("não salva sem filtro ou sem nome, e compara filtros sem olhar a ordem", () => {
    expect(salvoParaTexto("x", {}, "c")).toBeNull();
    expect(salvoParaTexto("  ", { q: "a" }, "c")).toBeNull();
    expect(mesmosFiltros({ q: "a", de: "2026-01-01" }, { de: "2026-01-01", q: "a" })).toBe(true);
    expect(mesmosFiltros({ q: "a" }, { q: "a", tag: "x" })).toBe(false);
  });
});

describe("useLembrarFiltros", () => {
  const Pagina = () => {
    const { filtros, set } = useFiltros();
    useLembrarFiltros("teste", "caso1", filtros, set);
    return <div data-testid="f">{JSON.stringify(filtros)}</div>;
  };
  const montar = (url: string) =>
    render(
      <MemoryRouter initialEntries={[url]}>
        <Pagina />
      </MemoryRouter>,
    );
  beforeEach(() => localStorage.clear());

  it("grava os filtros e restaura quando a página abre sem filtro", async () => {
    const a = montar("/x?conversas=7&q=oi");
    await waitFor(() => expect(localStorage.getItem("kinsight.filtros.teste.caso1")).toContain("conversas"));
    a.unmount();
    montar("/x");
    await waitFor(() => expect(screen.getByTestId("f").textContent).toContain('"conversas":"7"'));
  });

  it("endereço com item pedido não restaura e sem filtro apaga o lembrado", async () => {
    localStorage.setItem("kinsight.filtros.teste.caso1", JSON.stringify({ conversas: "7" }));
    montar("/x?audio=5");
    await waitFor(() => expect(localStorage.getItem("kinsight.filtros.teste.caso1")).toBeNull());
    expect(screen.getByTestId("f").textContent).toBe("{}");
  });
});
