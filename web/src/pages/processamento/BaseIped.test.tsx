// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { BaseIped } from "./BaseIped";

const base = {
  arquivo: "/tmp/transcriptions.db",
  valido: true,
  na_base: 1720,
  audios: 12,
  casam: 7,
  gravadas: 7,
  iguais: 0,
  mantidas: 0,
  guardadas: 0,
  sem_arquivo: 0,
  sem_transcricao: 2,
  md5_calculados: 0,
  md5_a_calcular: 3,
  ilegiveis: 0,
  amostra: 3,
  amostra_casam: 3,
  nao_usadas: 1713,
  por_status: {},
  por_fonte: [
    { fonte_id: 1, rotulo: "iPhone", audios: 9, casam: 7, gravadas: 7, md5_a_calcular: 0, amostra: 0, amostra_casam: 0 },
    { fonte_id: 2, rotulo: "iCloud", audios: 3, casam: 0, gravadas: 0, md5_a_calcular: 3, amostra: 3, amostra_casam: 3 },
  ],
};

const chamadas: { url: string; corpo: unknown }[] = [];

beforeEach(() => {
  chamadas.length = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      chamadas.push({ url: String(url), corpo: init?.body ? JSON.parse(String(init.body)) : null });
      const resposta = String(url).includes("/operacoes/previa") ? base : { id: 9 };
      return new Response(JSON.stringify(resposta), { status: 200, headers: { "content-type": "application/json" } });
    }),
  );
});

describe("BaseIped", () => {
  it("mostra a prévia de cada fonte e só então importa", async () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <BaseIped onClose={() => {}} />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    const importar = screen.getByRole("button", { name: "Importar" }) as HTMLButtonElement;
    expect(importar.disabled).toBe(true);
    fireEvent.change(within(screen.getByTestId("campo-base-iped")).getByRole("textbox"), { target: { value: "/tmp/transcriptions.db" } });
    await waitFor(() => expect(screen.getByTestId("previa-base-iped").textContent).toMatch(/iPhone: 7 de 9 casam.*iCloud: 0 de 3 casam · 3 sem MD5/));
    expect(screen.getByTestId("previa-base-iped").textContent).toContain("Amostra: MD5 de 3 áudios calculado agora — 3 casam (100%)");
    expect(screen.getByTestId("previa-base-iped").textContent).toContain("amostra: 3/3 casam");
    fireEvent.click(importar);
    await waitFor(() => expect(chamadas.some((c) => c.url.includes("/tarefas"))).toBe(true));
    expect(chamadas.find((c) => c.url.includes("/tarefas"))!.corpo).toEqual({
      operacao: "importar_transcricoes",
      parametros: { base: "/tmp/transcriptions.db", sobrescrever: false },
    });
  });
});
