// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { VersoesTranscricao } from "./Versoes";

vi.mock("@/lib/auth", () => ({ useAuth: () => ({ podeEditar: true }) }));
vi.mock("@/components/AdminAcoes", () => ({ AdminApagarVersao: () => null }));

afterEach(cleanup);

describe("VersoesTranscricao", () => {
  it("lista a original e as novas, e devolve a versão escolhida", async () => {
    const situacao = {
      audios: 10,
      com_arquivo: 9,
      em_uso: { iped: 4, "whisper:large-v3": 6 },
      versoes: [{ versao: "whisper:large-v3", audios: 7, suspeitas: 1, vazias: 0, atualizado_em: "2026-12-01T10:00:00Z" }],
      modelo_padrao: "large-v3",
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify(situacao), { status: 200, headers: { "content-type": "application/json" } })),
    );
    const adotar = vi.fn();
    render(
      <QueryClientProvider client={new QueryClient()}>
        <VersoesTranscricao onAdotar={adotar} onClose={() => {}} />
      </QueryClientProvider>,
    );
    expect(await screen.findByText("Original da fonte")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Adotar" }));
    expect(adotar).toHaveBeenLastCalledWith("whisper:large-v3");
    fireEvent.click(screen.getByRole("button", { name: "Voltar" }));
    expect(adotar).toHaveBeenLastCalledWith("iped");
  });
});
