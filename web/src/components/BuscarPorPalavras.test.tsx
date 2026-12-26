// @vitest-environment jsdom
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "@/api/client";
import BuscarPorPalavras from "./BuscarPorPalavras";

const erro = (status: number) => Object.assign(Object.create(ApiError.prototype) as ApiError, { status });
const botao = () => screen.queryByRole("button", { name: "Buscar só por palavras" });

describe("BuscarPorPalavras", () => {
  it.each([503, 409])("com o erro %i na busca por significado, troca para palavras", (status) => {
    const set = vi.fn();
    render(<BuscarPorPalavras erro={erro(status)} filtros={{ q: "arma", modo: "hibrida" }} set={set} />);
    fireEvent.click(botao()!);
    expect(set).toHaveBeenCalledWith({ modo: "exata" });
  });

  it("não aparece em outro erro nem na busca por palavras", () => {
    const { rerender } = render(<BuscarPorPalavras erro={erro(500)} filtros={{ q: "arma", modo: "hibrida" }} set={vi.fn()} />);
    expect(botao()).toBeNull();
    rerender(<BuscarPorPalavras erro={erro(503)} filtros={{ q: "arma" }} set={vi.fn()} />);
    expect(botao()).toBeNull();
  });
});
