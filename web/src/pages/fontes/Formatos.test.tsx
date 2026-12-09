// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { LerFormatos } from "./Formatos";

let total = 0;
const chamadas: { url: string; corpo: unknown }[] = [];

beforeEach(() => {
  chamadas.length = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const corpo = init?.body ? JSON.parse(String(init.body)) : null;
      chamadas.push({ url: String(url), corpo });
      const resposta = String(url).includes("/operacoes/previa") ? { anexos: total, audios: 0, total } : String(url).includes("/operacoes") ? [] : { id: 9 };
      return new Response(JSON.stringify(resposta), { status: 200, headers: { "content-type": "application/json" } });
    }),
  );
});
afterEach(cleanup);

function montar() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <LerFormatos onClose={() => {}} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("LerFormatos", () => {
  it("sem nada por ler, o botão fica desabilitado", async () => {
    total = 0;
    montar();
    expect(await screen.findByText("Todos os formatos já foram lidos.")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Ler" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("com arquivos por ler, manda a operação", async () => {
    total = 5;
    montar();
    fireEvent.click(await screen.findByRole("button", { name: /Ler 5 arquivo/ }));
    await waitFor(() => expect(chamadas.some((c) => c.url.includes("/tarefas"))).toBe(true));
    expect(chamadas.find((c) => c.url.includes("/tarefas"))!.corpo).toEqual({ operacao: "ler_formatos", parametros: {} });
  });
});
