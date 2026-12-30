// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useLocation } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { ToastProvider } from "@/components/ui";
import { Envoltorio, fetchFalso } from "@/test/util";
import { CampoIrParaItem, ComLinksDeItem, lerAlvo, lerAlvoExplicito, lerHash } from "./IrParaItem";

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

const SHA = "ab".repeat(32);
const MD5 = "CD".repeat(16);

describe("lerHash", () => {
  it("MD5 e SHA-256, com ou sem o prefixo; o resto é texto", () => {
    expect(lerHash(` ${SHA} `)).toBe(SHA);
    expect(lerHash(`MD5: ${MD5}`)).toBe(MD5);
    expect(lerHash(`sha-256:${SHA}`)).toBe(SHA);
    expect(lerHash(`"${MD5}"`)).toBeNull();
    expect(lerHash("a".repeat(40))).toBeNull();
    expect(lerHash("12345")).toBeNull();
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
  const colarHash = async (total: number) => {
    fetchFalso({ "/api/audios": { total, itens: total ? [{ id: 42 }] : [] }, "/api/audios/42": { id: 42 } });
    montar(<CampoIrParaItem />);
    const campo = screen.getByLabelText("Ir para item ou anexo");
    fireEvent.change(campo, { target: { value: SHA } });
    fireEvent.submit(campo);
  };
  it("hash de um item só abre o item", async () => {
    await colarHash(1);
    await waitFor(() => expect(screen.getByTestId("onde").textContent).toBe("/explorar?audio=42"));
  });
  it("hash de vários itens abre a lista filtrada", async () => {
    await colarHash(3);
    await waitFor(() => expect(screen.getByTestId("onde").textContent).toBe(`/explorar?sha256=${SHA}`));
  });
  it("hash sem item avisa e não sai da página", async () => {
    await colarHash(0);
    await screen.findByText(/Nenhum item das fontes ativas tem esse hash/);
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
