// @vitest-environment jsdom
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { FontesChips, FontesSuspenso } from "./FontesChips";

const fontes = (n: number) => Array.from({ length: n }, (_, i) => ({ id: i + 1, nome: `Celular ${i + 1}` }));

describe("FontesChips", () => {
  it("até o limite, um chip por fonte", () => {
    render(<FontesChips fontes={fontes(4)} valor={[]} onChange={() => {}} suspensoAcima={4} />);
    expect(screen.getByRole("button", { name: /Celular 4/ })).toBeTruthy();
    expect(screen.queryByText(/Fontes: todas/)).toBeNull();
  });

  it("acima do limite, um botão só que abre a lista; as escolhidas ficam à vista", () => {
    const onChange = vi.fn();
    const { rerender } = render(<FontesChips fontes={fontes(11)} valor={[]} onChange={onChange} suspensoAcima={4} />);
    expect(screen.queryByText("Celular 7")).toBeNull();
    fireEvent.click(screen.getByText("Fontes: todas (11)"));
    fireEvent.click(screen.getByRole("option", { name: "Celular 7" }));
    expect(onChange).toHaveBeenLastCalledWith([7]);

    // a busca (a partir de 8 fontes) ignora acento e caixa
    fireEvent.change(screen.getByLabelText("Buscar fonte"), { target: { value: "celular 11" } });
    expect(screen.getAllByRole("option")).toHaveLength(1);

    rerender(<FontesChips fontes={fontes(11)} valor={[2, 5, 7]} onChange={onChange} suspensoAcima={4} />);
    expect(screen.getByText("Fontes: 3 de 11")).toBeTruthy();
    expect(screen.getByText("+1")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Tirar Celular 2" }));
    expect(onChange).toHaveBeenLastCalledWith([5, 7]);

    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("listbox")).toBeNull();
  });

  it("embutido na barra de filtros: sem linha das escolhidas e com atalho para ficar só com uma", () => {
    const onChange = vi.fn();
    render(<FontesSuspenso embutido fontes={fontes(11)} valor={[2, 5]} onChange={onChange} />);
    expect(screen.queryByRole("button", { name: "Tirar Celular 2" })).toBeNull();
    fireEvent.click(screen.getByText("Fontes: 2 de 11"));
    fireEvent.click(screen.getByRole("button", { name: "Só Celular 7" }));
    expect(onChange).toHaveBeenLastCalledWith([7]);
    expect(screen.queryByRole("listbox")).toBeNull();
  });

  it("marcar todas volta para Todas", () => {
    const onChange = vi.fn();
    render(<FontesChips fontes={fontes(5)} valor={[1, 2, 3, 4]} onChange={onChange} suspensoAcima={4} />);
    fireEvent.click(screen.getByText("Fontes: 4 de 5"));
    fireEvent.click(screen.getByRole("option", { name: "Celular 5" }));
    expect(onChange).toHaveBeenLastCalledWith([]);
  });
});
