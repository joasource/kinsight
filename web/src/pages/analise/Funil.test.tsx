// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { AudioItem } from "@/api/types";
import { Envoltorio, fetchFalso } from "@/test/util";
import { filtroDaCelula, Funil, FUNIS, mesesNoPeriodo, periodoDosMeses } from "./Funil";

const ancora = { left: 10, bottom: 40, width: 200 } as DOMRect;
const facetas = (campo: string, l: { valor: string; n: number; rotulo?: string }[], limitados: string[] = []) => ({
  "/api/audios/facetas": { campos: { [campo]: l }, sem_busca: false, limitados },
});
const caixa = (nome: RegExp) => screen.getByRole("checkbox", { name: nome }) as HTMLInputElement;

describe("funil: mês ↔ período", () => {
  it("do primeiro ao último mês marcado, com o último dia certo", () => {
    expect(periodoDosMeses(["2024-03", "2024-01"])).toEqual({ de: "2024-01-01", ate: "2024-03-31" });
    expect(periodoDosMeses(["2024-02"])).toEqual({ de: "2024-02-01", ate: "2024-02-29" });
    expect(periodoDosMeses([])).toEqual({ de: undefined, ate: undefined });
  });
  it("marca só os meses inteiros dentro do período", () => {
    const meses = ["2024-01", "2024-02", "2024-03"];
    expect(mesesNoPeriodo(meses, "2024-02-01", "2024-03-31")).toEqual(["2024-02", "2024-03"]);
    expect(mesesNoPeriodo(meses, "2024-02-10", undefined)).toEqual(["2024-03"]);
    expect(mesesNoPeriodo(meses)).toEqual([]);
  });
});

describe("Ctrl + clique direito na célula", () => {
  const item = (p: Partial<AudioItem>) => ({ tags: [], de_titular: 0, remetente: null, ...p }) as unknown as AudioItem;
  it("filtra pelo valor e troca o filtro da coluna (inclusive Vazios)", () => {
    expect(filtroDaCelula("remetente", item({ de_titular: 1, remetente: "55@s" }))).toEqual({ remetentes: "titular", com_remetente: undefined });
    expect(filtroDaCelula("remetente", item({}))).toEqual({ remetentes: undefined, com_remetente: "false" });
    expect(filtroDaCelula("etiquetas", item({ tags: ["pix", "obra"] }))).toEqual({ tag: "pix,obra", com_tag: undefined });
    expect(filtroDaCelula("minha", item({ relevancia: null }))).toEqual({ relevancia_min: undefined, com_relevancia: "false" });
    expect(filtroDaCelula("data", item({ ts_local: "2024-05-06T10:00:00" }))).toEqual({ de: "2024-05-06", ate: "2024-05-06" });
    expect(filtroDaCelula("conteudo", item({}))).toBeNull();
  });
});

describe("Funil", () => {
  it("lista os valores com contagem, lembra os marcados e filtra só ao clicar em Filtrar", async () => {
    fetchFalso(
      facetas(
        "remetentes",
        [
          { valor: "titular", n: 9, rotulo: "Titular da conta" },
          { valor: "a@s", n: 5, rotulo: "Ana" },
          { valor: "b@s", n: 2, rotulo: "Beto" },
        ],
        ["remetentes"],
      ),
    );
    const set = vi.fn();
    const fechar = vi.fn();
    render(<Funil def={FUNIS.remetente} titulo="remetente" ancora={ancora} filtros={{ remetentes: "a@s" }} fontes={new Map()} set={set} onFechar={fechar} />, {
      wrapper: Envoltorio,
    });
    await waitFor(() => expect(screen.getByText("(5)")).toBeInTheDocument());
    expect(caixa(/Ana/).checked).toBe(true);
    expect(caixa(/Beto/).checked).toBe(false);
    expect(screen.getByText(/mais frequentes: digite/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Filtrar" })).toBeDisabled();

    fireEvent.click(caixa(/Beto/));
    expect(set).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Filtrar" }));
    expect(set).toHaveBeenCalledWith({ remetentes: "a@s,b@s" });
    expect(fechar).toHaveBeenCalled();
  });

  it("Vazios aplica na hora e Limpar tira os filtros da coluna", async () => {
    fetchFalso(facetas("tag", [{ valor: "pix", n: 3 }]));
    const set = vi.fn();
    const { unmount } = render(
      <Funil def={FUNIS.etiquetas} titulo="etiquetas" ancora={ancora} filtros={{ tag: "pix" }} fontes={new Map()} set={set} onFechar={() => undefined} />,
      { wrapper: Envoltorio },
    );
    fireEvent.click(caixa(/Sem marcador/));
    expect(set).toHaveBeenLastCalledWith({ com_tag: "false" });
    fireEvent.click(screen.getByRole("button", { name: "Limpar" }));
    expect(set).toHaveBeenLastCalledWith({ tag: undefined, com_tag: undefined });
    unmount();
  });

  it("relevância escolhe o mínimo e o mês vira período", async () => {
    fetchFalso(
      facetas(
        "relevancia_min",
        [0, 1, 2, 3].map((v) => ({ valor: String(v), n: v + 1 })),
      ),
    );
    const set = vi.fn();
    const { unmount } = render(
      <Funil def={FUNIS.minha} titulo="minha" ancora={ancora} filtros={{}} fontes={new Map()} set={set} onFechar={() => undefined} />,
      { wrapper: Envoltorio },
    );
    await waitFor(() => expect(caixa(/Média/)).toBeInTheDocument());
    fireEvent.click(caixa(/Média/));
    expect(caixa(/Alta/).checked).toBe(true);
    expect(caixa(/Baixa/).checked).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Filtrar" }));
    expect(set).toHaveBeenCalledWith({ relevancia_min: "2" });
    unmount();

    fetchFalso(
      facetas("mes", [
        { valor: "2024-03", n: 4 },
        { valor: "2024-01", n: 2 },
      ]),
    );
    render(<Funil def={FUNIS.data} titulo="data" ancora={ancora} filtros={{}} fontes={new Map()} set={set} onFechar={() => undefined} />, {
      wrapper: Envoltorio,
    });
    await waitFor(() => expect(caixa(/mar\/2024/)).toBeInTheDocument());
    fireEvent.click(caixa(/mar\/2024/));
    fireEvent.click(caixa(/jan\/2024/));
    fireEvent.click(screen.getByRole("button", { name: "Filtrar" }));
    expect(set).toHaveBeenLastCalledWith({ de: "2024-01-01", ate: "2024-03-31" });
  });
});
