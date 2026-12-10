// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CertidaoGoogle } from "./CertidaoGoogle";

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
let geracoes = 0;

beforeEach(() => {
  chamadas.length = 0;
  geracoes = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const corpo = init?.body ? JSON.parse(String(init.body)) : null;
      chamadas.push({ url: String(url), corpo });
      const resposta = String(url).includes("/certidao")
        ? { texto: `CERTIDÃO GERADA ${++geracoes}\n\na) INTEGRIDADE: ok.`, oficios: [], fuso: "UTC" }
        : { retornos: [oficio(1), oficio(2)], consultas: [], indicios: [] };
      return new Response(JSON.stringify(resposta), { status: 200, headers: { "content-type": "application/json" } });
    }),
  );
});
afterEach(cleanup);

const montar = (inicial?: number[]) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <CertidaoGoogle inicial={inicial} onClose={() => undefined} />
    </QueryClientProvider>,
  );

describe("CertidaoGoogle", () => {
  it("gera só com os ofícios escolhidos e o fuso original, e não descarta a edição sem perguntar", async () => {
    montar([2]);
    fireEvent.click(await screen.findByText("Gerar texto"));
    const caixa = (await screen.findByLabelText("Texto da certidão")) as HTMLTextAreaElement;
    expect(caixa.value).toContain("CERTIDÃO GERADA 1");
    const pedido = chamadas.find((c) => c.url.includes("/certidao"))!.corpo!;
    expect(pedido.retornos).toEqual([2]);
    expect(pedido.fuso).toBeNull();

    fireEvent.change(caixa, { target: { value: "texto ajustado pelo analista" } });
    fireEvent.click(screen.getByText("Gerar de novo"));
    expect(screen.getByText(/gerar de novo substitui a edição/)).toBeTruthy();
    fireEvent.click(screen.getByText("Manter a edição"));
    expect(caixa.value).toBe("texto ajustado pelo analista");
    expect(geracoes).toBe(1);

    fireEvent.click(screen.getByText("Gerar de novo"));
    fireEvent.click(screen.getByText("Substituir"));
    await waitFor(() => expect(caixa.value).toContain("CERTIDÃO GERADA 2"));
  });

  it("sem ofício marcado não gera", async () => {
    montar([]);
    const botao = (await screen.findByText("Gerar texto")).closest("button")!;
    expect(botao.disabled).toBe(true);
    expect(screen.getByText("Marque ao menos um ofício.")).toBeTruthy();
  });
});
