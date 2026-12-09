// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PrepararMiniaturas } from "./Miniaturas";

const chamadas: { url: string; corpo: unknown }[] = [];

beforeEach(() => {
  chamadas.length = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      chamadas.push({ url: String(url), corpo: init?.body ? JSON.parse(String(init.body)) : null });
      const resposta = String(url).includes("/operacoes/previa")
        ? { miniaturas: 77, ja_existem: 3, com_senha: 0, segundos: 22000, bytes: 1_048_576 }
        : { id: 9, titulo: "x" };
      return new Response(JSON.stringify(resposta), { status: 200, headers: { "content-type": "application/json" } });
    }),
  );
});
afterEach(cleanup);

describe("PrepararMiniaturas", () => {
  it("mostra a prévia da fonte e põe a tarefa na fila só dela", async () => {
    const fechar = vi.fn();
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <PrepararMiniaturas fontes={[2]} onClose={fechar} />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect((await screen.findByTestId("previa-miniaturas")).textContent).toContain("6,1 h");
    fireEvent.click(screen.getByRole("button", { name: "Preparar 77" }));
    await waitFor(() => expect(fechar).toHaveBeenCalled());
    expect(chamadas.at(-1)?.corpo).toEqual({ operacao: "preparar_miniaturas", parametros: { fonte_id: 2 } });
  });
});
