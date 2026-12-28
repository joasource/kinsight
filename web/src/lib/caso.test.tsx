// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, getCasoAtual } from "@/api/client";
import { CasoProvider, useCaso } from "./caso";

const CASOS = ["alfa", "beta"].map((slug) => ({ slug, nome: slug, arquivado: false, acesso: "escrita", config: null }));

function Aberto() {
  const { caso, selecionar } = useCaso();
  return (
    <>
      <div data-testid="caso">{caso?.slug}</div>
      <button onClick={() => selecionar("alfa")}>trocar</button>
    </>
  );
}
const montar = () =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <CasoProvider>
        <Aberto />
      </CasoProvider>
    </QueryClientProvider>,
  );
const aberto = (slug: string) => waitFor(() => expect(screen.getByTestId("caso").textContent).toBe(slug));

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  vi.spyOn(api, "get").mockImplementation(async (path: string) => (path === "/casos" ? CASOS : { fuso: "America/Sao_Paulo" }) as never);
});
afterEach(() => {
  vi.restoreAllMocks();
  window.history.replaceState(null, "", "/");
});

describe("caso da aba pelo link (?caso=)", () => {
  it("abre o caso do link sem mudar o das outras abas", async () => {
    localStorage.setItem("kinsight.caso", "alfa");
    window.history.replaceState(null, "", "/explorar?audio=1&caso=beta");
    montar();
    await aberto("beta");
    expect(getCasoAtual()).toBe("beta");
    expect(localStorage.getItem("kinsight.caso")).toBe("alfa");
    expect(sessionStorage.getItem("kinsight.caso.aba")).toBe("beta");
  });

  it("recarregar a aba sem o link continua no caso dela", async () => {
    localStorage.setItem("kinsight.caso", "alfa");
    sessionStorage.setItem("kinsight.caso.aba", "beta");
    montar();
    await aberto("beta");
  });

  it("trocar pela interface grava no navegador e solta a aba do link", async () => {
    window.history.replaceState(null, "", "/?caso=beta");
    montar();
    await aberto("beta");
    fireEvent.click(screen.getByText("trocar"));
    await aberto("alfa");
    expect(localStorage.getItem("kinsight.caso")).toBe("alfa");
    expect(sessionStorage.getItem("kinsight.caso.aba")).toBeNull();
    expect(window.location.search).toBe("");
  });

  it("caso sem acesso: avisa e fica no anterior", async () => {
    localStorage.setItem("kinsight.caso", "beta");
    window.history.replaceState(null, "", "/?caso=outro");
    montar();
    await aberto("beta");
    expect(screen.getByRole("alert").textContent).toContain("não existe ou você não tem acesso");
    expect(sessionStorage.getItem("kinsight.caso.aba")).toBeNull();
    expect(window.location.search).toBe("");
  });
});
