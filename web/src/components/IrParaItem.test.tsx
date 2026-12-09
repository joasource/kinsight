// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useLocation } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { ToastProvider } from "@/components/ui";
import { Envoltorio, fetchFalso } from "@/test/util";
import { CampoIrParaItem, ComLinksDeItem, lerAlvo, lerAlvoExplicito } from "./IrParaItem";

describe("lerAlvo", () => {
  it("aceita número, #número, item e anexo", () => {
    expect(lerAlvo("12345")).toEqual({ tipo: "item", id: 12345 });
    expect(lerAlvo(" #12345 ")).toEqual({ tipo: "item", id: 12345 });
    expect(lerAlvo("Item 7")).toEqual({ tipo: "item", id: 7 });
    expect(lerAlvo("anexo 678")).toEqual({ tipo: "anexo", id: 678 });
    expect(lerAlvo("anexo #678")).toEqual({ tipo: "anexo", id: 678 });
    expect(lerAlvo("pix 300")).toBeNull();
    expect(lerAlvo("")).toBeNull();
  });
  it("na busca, o número solto continua sendo texto", () => {
    expect(lerAlvoExplicito("11999990000")).toBeNull();
    expect(lerAlvoExplicito("#12")).toEqual({ tipo: "item", id: 12 });
    expect(lerAlvoExplicito("anexo 5")).toEqual({ tipo: "anexo", id: 5 });
    expect(lerAlvoExplicito("itemizado 5")).toBeNull();
  });
});

function Onde() {
  const l = useLocation();
  return <div data-testid="onde">{l.pathname + l.search}</div>;
}

const montar = (ui: React.ReactNode) =>
  render(
    <Envoltorio>
      <ToastProvider>
        {ui}
        <Onde />
      </ToastProvider>
    </Envoltorio>,
  );

describe("Ir para item", () => {
  it("o número do anexo abre o item a que ele pertence", async () => {
    fetchFalso({ "/api/anexos/678/item": { item: 12345 }, "/api/audios/12345": { id: 12345 } });
    montar(<CampoIrParaItem />);
    const campo = screen.getByLabelText("Ir para item ou anexo");
    fireEvent.change(campo, { target: { value: "anexo 678" } });
    fireEvent.submit(campo);
    await waitFor(() => expect(screen.getByTestId("onde").textContent).toBe("/explorar?audio=12345"));
  });
  it("item que não existe avisa e não sai da página", async () => {
    fetchFalso({});
    montar(<CampoIrParaItem />);
    const campo = screen.getByLabelText("Ir para item ou anexo");
    fireEvent.change(campo, { target: { value: "#5" } });
    fireEvent.submit(campo);
    await screen.findByText("Item #5 não existe neste caso.");
    expect(screen.getByTestId("onde").textContent).toBe("/");
  });
  it("título de tarefa com item e anexo clicáveis", async () => {
    fetchFalso({ "/api/audios/42": { id: 42 } });
    montar(<ComLinksDeItem texto="Processar item #42 · descrição (anexo 9)" />);
    expect(screen.getByRole("button", { name: "anexo 9" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "item #42" }));
    await waitFor(() => expect(screen.getByTestId("onde").textContent).toBe("/explorar?audio=42"));
  });
});
