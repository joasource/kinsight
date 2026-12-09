// @vitest-environment jsdom
import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { juntarLista, lerLista, ListaMarcar, type Opcao, Opcoes } from "./FiltroCampos";

function Teste({ unico, inicial = "", opcoes, longa }: { unico?: boolean; inicial?: string; opcoes: Opcao[]; longa?: boolean }) {
  const [v, setV] = useState<string | undefined>(inicial || undefined);
  const onChange = (l: string[]) => setV(juntarLista(l));
  return (
    <>
      {longa ? (
        <ListaMarcar buscar="Procurar" opcoes={opcoes} valor={lerLista(v)} onChange={onChange} />
      ) : (
        <Opcoes unico={unico} opcoes={opcoes} valor={lerLista(v)} onChange={onChange} />
      )}
      <output>{v ?? "(nada)"}</output>
    </>
  );
}

const DIAS: Opcao[] = ["Dom", "Seg", "Sáb"].map((d, i) => ({ v: String(i), rotulo: d }));

describe("filtros com várias opções", () => {
  it("marca várias e desmarca", () => {
    render(<Teste opcoes={DIAS} />);
    fireEvent.click(screen.getByText("Dom"));
    fireEvent.click(screen.getByText("Sáb"));
    expect(screen.getByRole("status").textContent).toBe("0,2");
    fireEvent.click(screen.getByText("Dom"));
    expect(screen.getByRole("status").textContent).toBe("2");
    fireEvent.click(screen.getByText("Sáb"));
    expect(screen.getByRole("status").textContent).toBe("(nada)");
  });

  it("único troca a escolha e a opção padrão limpa", () => {
    render(
      <Teste
        unico
        inicial="todas"
        opcoes={[
          { v: "", rotulo: "Uma vez" },
          { v: "todas", rotulo: "Todas" },
          { v: "so", rotulo: "Só cópias" },
        ]}
      />,
    );
    expect(screen.getByText("Todas").closest("button")!.getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(screen.getByText("Só cópias"));
    expect(screen.getByRole("status").textContent).toBe("so");
    fireEvent.click(screen.getByText("Uma vez"));
    expect(screen.getByRole("status").textContent).toBe("(nada)");
  });

  it("lista longa procura sem acento e mantém as marcadas à vista", () => {
    const opcoes = ["ameaça", "drogas", "dinheiro", "veículo", "arma", "pix", "obra", "carro", "imóvel"].map((t) => ({ v: t, rotulo: t }));
    render(<Teste longa opcoes={opcoes} />);
    fireEvent.click(screen.getByLabelText("pix"));
    fireEvent.change(screen.getByPlaceholderText("Procurar"), { target: { value: "veiculo" } });
    expect(screen.getByLabelText("veículo")).toBeTruthy();
    expect(screen.getByLabelText("pix")).toBeTruthy();
    expect(screen.queryByLabelText("arma")).toBeNull();
    fireEvent.click(screen.getByLabelText("veículo"));
    expect(screen.getByRole("status").textContent).toBe("pix,veículo");
  });
});
