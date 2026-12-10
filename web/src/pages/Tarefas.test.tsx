// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Tarefa } from "@/api/types";
import { Resultado } from "./Tarefas";

// Fim da importação do retorno de dados cadastrais do Google: o botão abre a certidão já com os ofícios desta
// importação (o caso pode ter outros, de importações anteriores).
const oficio = (id: number) => ({
  id,
  ref_interna: `10000000${id}`,
  rotulo: `OF-00${id}-2026 - Google 10000000${id}`,
  autos: null,
  data_carta: "2026-12-25",
  inicio: null,
  fim: null,
  carta_nome: null,
  anexo_nome: null,
  hashes_carta: null,
  nao_localizados: [],
  arquivos: 1,
  consultas: 1,
});
const chamadas: { url: string; corpo: Record<string, unknown> | null }[] = [];

beforeEach(() => {
  chamadas.length = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const corpo = init?.body ? JSON.parse(String(init.body)) : null;
      chamadas.push({ url: String(url), corpo });
      const resposta = String(url).includes("/certidao")
        ? { texto: "CERTIDÃO DOS OFÍCIOS DESTA IMPORTAÇÃO", oficios: [], fuso: "UTC" }
        : { retornos: [oficio(1), oficio(2), oficio(3)], consultas: [], indicios: [] };
      return new Response(JSON.stringify(resposta), { status: 200, headers: { "content-type": "application/json" } });
    }),
  );
});
afterEach(cleanup);

const tarefa = (resultado: Record<string, unknown>) => ({ id: 7, operacao: "importar_google", estado: "concluida", resultado }) as unknown as Tarefa;

const montar = (t: Tarefa) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <Resultado t={t} />
      </MemoryRouter>
    </QueryClientProvider>,
  );

describe("resultado da importação do Google", () => {
  it("o botão Certidão de recebimento abre a janela só com os ofícios desta importação", async () => {
    montar(tarefa({ fontes: [], retornos: [{ retorno_id: 2 }, { retorno_id: 3 }] }));
    expect(screen.getByText("Retornos do Google").closest("a")?.getAttribute("href")).toBe("/fontes/retornos-google");
    fireEvent.click(screen.getByText("Certidão de recebimento"));
    fireEvent.click(await screen.findByText("Gerar texto"));
    const caixa = (await screen.findByLabelText("Texto da certidão")) as HTMLTextAreaElement;
    await waitFor(() => expect(caixa.value).toContain("CERTIDÃO DOS OFÍCIOS DESTA IMPORTAÇÃO"));
    expect(chamadas.find((c) => c.url.includes("/certidao"))!.corpo!.retornos).toEqual([2, 3]);
  });

  it("a importação telemática (sem ofícios) não mostra o botão", () => {
    montar(tarefa({ fontes: [1], retornos: [] }));
    expect(screen.queryByText("Certidão de recebimento")).toBeNull();
  });
});
