// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AcoesRostos } from "./Rostos";

const chamadas: { url: string; corpo: unknown }[] = [];

beforeEach(() => {
  chamadas.length = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      chamadas.push({ url: String(url), corpo: init?.body ? JSON.parse(String(init.body)) : null });
      return new Response(JSON.stringify({ id: 9, titulo: "x" }), { status: 200, headers: { "content-type": "application/json" } });
    }),
  );
});
afterEach(cleanup);

const rostos = { com_arquivo: 40, feitos: 10, pendentes: 30, erros: 0, por_tipo: { imagem: 20, video: 10, perfil: 0 }, rostos: 5, avisos: [] };

function montar(googleFotos: boolean, r = rostos, fontes?: number[]) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <AcoesRostos rostos={r} googleFotos={googleFotos} fontes={fontes} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("AcoesRostos", () => {
  it("manda só os tipos marcados e o Google Fotos quando a caixa do topo está marcada", async () => {
    montar(true);
    expect(screen.queryByLabelText(/Fotos de perfil/)).toBeNull(); // sem pendente, sem caixa
    fireEvent.click(screen.getByLabelText("Vídeos (10)"));
    fireEvent.click(screen.getByRole("button", { name: "Rostos de 20" }));
    await waitFor(() => expect(chamadas).toHaveLength(1));
    expect(chamadas[0].corpo).toEqual({
      operacao: "detectar_rostos",
      parametros: { imagens: true, videos: false, perfis: true, incluir_google_fotos: true },
    });
  });

  it("sem o Google Fotos não manda o parâmetro; Agrupar roda só o agrupamento", async () => {
    montar(false);
    fireEvent.click(screen.getByRole("button", { name: "Rostos de 30" }));
    await waitFor(() => expect(chamadas).toHaveLength(1));
    expect(chamadas[0].corpo).toEqual({ operacao: "detectar_rostos", parametros: { imagens: true, videos: true, perfis: true } });
    fireEvent.click(screen.getByRole("button", { name: "Agrupar rostos" }));
    await waitFor(() => expect(chamadas).toHaveLength(2));
    expect(chamadas[1].corpo).toEqual({ operacao: "agrupar_rostos", parametros: {} });
  });

  it("com fontes escolhidas no seletor, a detecção roda só nelas", async () => {
    montar(false, rostos, [2, 5]);
    fireEvent.click(screen.getByRole("button", { name: "Rostos de 30" }));
    await waitFor(() => expect(chamadas).toHaveLength(1));
    expect(chamadas[0].corpo).toEqual({ operacao: "detectar_rostos", parametros: { imagens: true, videos: true, perfis: true, fontes: [2, 5] } });
  });

  it("tudo desmarcado desliga o botão; sem rostos achados não há Agrupar", () => {
    montar(false, { ...rostos, rostos: 0 });
    fireEvent.click(screen.getByLabelText("Imagens (20)"));
    fireEvent.click(screen.getByLabelText("Vídeos (10)"));
    expect((screen.getByRole("button", { name: "Rostos de 0" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.queryByRole("button", { name: "Agrupar rostos" })).toBeNull();
  });
});
