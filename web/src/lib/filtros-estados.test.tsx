// @vitest-environment jsdom
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { frase } from "@/components/FiltrosAtivos";
import { ListaFaceta } from "@/pages/analise/Facetas";
import { estadosDe, marcarEstado, porCampo, semCampo } from "./filtros";

describe("marcar valor a valor (OU, E, NÃO)", () => {
  it("um valor fica em um estado só, e marcar de novo tira", () => {
    const f = { na_imagem: "a,b", e_na_imagem: "c" };
    expect(marcarEstado(f, "na_imagem", "a", "nao")).toEqual({ na_imagem: "b", e_na_imagem: "c", nao_na_imagem: "a" });
    expect(marcarEstado(f, "na_imagem", "c", "e")).toEqual({ na_imagem: "a,b", e_na_imagem: undefined, nao_na_imagem: undefined });
    expect(estadosDe(f, "na_imagem")).toEqual({ ou: ["a", "b"], e: ["c"], nao: [] });
  });

  it("tipo de item não tem E; pedir um marcador tira o 'sem marcador', excluir não", () => {
    expect(marcarEstado({}, "itens", "texto", "nao")).toEqual({ itens: undefined, nao_itens: "texto" });
    expect(marcarEstado({ com_tag: "false" }, "tag", "pix", "e")).toHaveProperty("com_tag", undefined);
    expect(marcarEstado({ com_tag: "false" }, "tag", "pix", "nao")).not.toHaveProperty("com_tag");
  });

  it("os três parâmetros são um filtro só: um chip, um ✕, uma frase", () => {
    expect(porCampo(["q", "nao_tag", "tag", "e_tag"])).toEqual(["q", "tag"]);
    expect(semCampo("tag")).toEqual({ tag: undefined, e_tag: undefined, nao_tag: undefined });
    const nome = (_k: unknown, v: string) => v.split(",").join(" ou ");
    expect(frase(nome, "tag", { tag: "a,b", e_tag: "c", nao_tag: "d,e" })).toBe("(a ou b) e c, exceto d e e");
    expect(frase(nome, "tag", { nao_tag: "d" })).toBe("exceto d");
    expect(frase(nome, "tag", { tag: "a,b" })).toBe("a ou b");
  });
});

describe("ListaFaceta com E e NÃO", () => {
  it("cada opção ganha os dois botões; as fixas, não", () => {
    const onMarcar = vi.fn();
    const onAlternar = vi.fn();
    render(
      <ListaFaceta
        titulo="Na imagem"
        opcoes={[
          { valor: "arma", rotulo: "arma" },
          { valor: "[sem]", rotulo: "sem" },
        ]}
        selecionados={[]}
        onAlternar={onAlternar}
        estados={{ e: [], nao: ["arma"], onMarcar, fixos: ["[sem]"] }}
      />,
    );
    expect(screen.getByRole("button", { name: "Excluir arma" }).getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "Exigir arma" }));
    expect(onMarcar).toHaveBeenCalledWith("arma", "e");
    expect(onAlternar).not.toHaveBeenCalled();
    expect(screen.queryByRole("button", { name: "Excluir sem" })).toBeNull();
  });
});
