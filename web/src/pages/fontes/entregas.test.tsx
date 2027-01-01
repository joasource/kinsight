// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, test, vi } from "vitest";
import { Entregas } from "./entregas";

const resposta = {
  anterior: 1,
  resumo: [{ grupo: "E-mails", antes: 2, depois: 2, iguais: 1, estado: 0, conteudo: 0, so_nova: 0, so_antiga: 1 }],
  total: 1,
  linhas: [
    { categoria: "so_antiga", grupo: "E-mails", titulo: "Assunto sintético", item_anterior: 7, item: null, estado_antes: "Normal", estado_depois: null },
  ],
};

afterEach(() => vi.unstubAllGlobals());

test("mostra o que só a entrega anterior tem, com o aviso de que ausência não prova exclusão", async () => {
  vi.stubGlobal("fetch", async () => new Response(JSON.stringify(resposta), { headers: { "Content-Type": "application/json" } }));
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <Entregas fonte={2} n={2} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Comparar com a entrega anterior" }));
  fireEvent.click(await screen.findByRole("button", { name: "Só na anterior (1)" }));
  expect(await screen.findByText("Assunto sintético")).toBeTruthy();
  expect(screen.getByText(/não prova que foi apagado/)).toBeTruthy();
});
