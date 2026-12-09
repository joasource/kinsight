// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Envoltorio, fetchFalso } from "@/test/util";
import { EditorTranscricaoManual, SeloTranscricao, formatarTempo, lerTempo, segmentosDe } from "./TranscricaoManual";

afterEach(() => vi.unstubAllGlobals());

describe("tempos do editor", () => {
  it("lê minutos:segundos, segundos com vírgula, vazio e rejeita lixo", () => {
    expect(lerTempo("1:23")).toBe(83);
    expect(lerTempo("83,5")).toBe(83.5);
    expect(lerTempo("  ")).toBeNull();
    expect(lerTempo("1:02:03")).toBe(3723);
    expect(lerTempo("abc")).toBeUndefined();
  });
  it("formata de volta", () => {
    expect(formatarTempo(83)).toBe("1:23");
    expect(formatarTempo(5)).toBe("0:05");
    expect(formatarTempo(null)).toBe("");
  });
  it("monta o corpo: ignora trecho sem texto e acusa tempo inválido ou fim antes do início", () => {
    expect(
      segmentosDe([
        { inicio: "", fim: "", texto: " oi " },
        { inicio: "1", fim: "2", texto: "" },
      ]),
    ).toEqual({ segmentos: [{ inicio: null, fim: null, texto: "oi" }] });
    expect(segmentosDe([{ inicio: "x", fim: "", texto: "a" }])).toHaveProperty("erro");
    expect(segmentosDe([{ inicio: "5", fim: "2", texto: "a" }])).toHaveProperty("erro");
  });
});

describe("selos", () => {
  it("manual e automática; sem transcrição não mostra nada", () => {
    const { rerender } = render(<SeloTranscricao manual />);
    expect(screen.getByText("Transcrição manual")).toBeTruthy();
    rerender(<SeloTranscricao manual={false} />);
    expect(screen.getByText("Transcrição automática")).toBeTruthy();
    rerender(<SeloTranscricao manual={false} tem={false} />);
    expect(screen.queryByText(/Transcrição/)).toBeNull();
  });
});

describe("editor", () => {
  it("parte da automática, deixa corrigir e salva os segmentos com tempo opcional", async () => {
    const f = fetchFalso({
      "/api/transcricao/audios/7/manual": {
        audio_id: 7,
        tipo: "audio",
        anexo_id: null,
        anexos_video: [],
        duracao: 20,
        tem_manual: false,
        manual: null,
        base_versao: "large-v3",
        base_texto: "oi tudo bem",
        base_segmentos: [{ inicio: 0, fim: 3, texto: "oi tudo bem" }],
      },
    });
    const fechar = vi.fn();
    render(<EditorTranscricaoManual id={7} onClose={fechar} />, { wrapper: Envoltorio });
    const texto = await screen.findByLabelText("Texto do trecho 1");
    fireEvent.change(texto, { target: { value: "oi, tudo bem?" } });
    fireEvent.change(screen.getByLabelText("Fim do trecho 1"), { target: { value: "" } });
    fireEvent.click(screen.getByText("Salvar transcrição manual"));
    await waitFor(() => expect(fechar).toHaveBeenCalled());
    const put = (f.mock.calls as unknown as [string, RequestInit][]).find(([, i]) => i?.method === "PUT")!;
    expect(JSON.parse(String(put[1].body))).toEqual({ segmentos: [{ inicio: 0, fim: null, texto: "oi, tudo bem?" }], anexo_id: null });
  });

  it("com mais de um vídeo no item, deixa escolher qual transcrever", async () => {
    const f = fetchFalso({
      "/api/transcricao/audios/9/manual": {
        audio_id: 9,
        tipo: "video",
        anexo_id: 31,
        anexos_video: [
          { id: 31, nome: "a.mp4" },
          { id: 32, nome: "b.mp4" },
        ],
        duracao: 20,
        tem_manual: false,
        manual: null,
        base_versao: null,
        base_texto: null,
        base_segmentos: [],
      },
    });
    render(<EditorTranscricaoManual id={9} onClose={vi.fn()} />, { wrapper: Envoltorio });
    const seletor = await screen.findByLabelText("Vídeo");
    fireEvent.change(seletor, { target: { value: "32" } });
    await waitFor(() => expect((f.mock.calls as unknown as [string][]).some(([u]) => u.includes("anexo_id=32"))).toBe(true));
  });

  it("uma nova resposta da consulta não apaga o que está sendo digitado", async () => {
    const resposta = {
      audio_id: 7,
      tipo: "audio",
      anexo_id: null,
      anexos_video: [],
      duracao: 20,
      tem_manual: false,
      manual: null,
      base_versao: "large-v3",
      base_texto: "oi",
      base_segmentos: [{ inicio: 0, fim: 3, texto: "oi" }],
    };
    const rotas: Record<string, unknown> = { "/api/transcricao/audios/7/manual": resposta };
    fetchFalso(rotas);
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <EditorTranscricaoManual id={7} onClose={vi.fn()} />
      </QueryClientProvider>,
    );
    const texto = (await screen.findByLabelText("Texto do trecho 1")) as HTMLTextAreaElement;
    fireEvent.change(texto, { target: { value: "oi, corrigido" } });
    rotas["/api/transcricao/audios/7/manual"] = { ...resposta, base_segmentos: [{ inicio: 0, fim: 3, texto: "outra automática" }] };
    // o React Query avisa os observadores num setTimeout: sem esperar, a resposta nova nem chega à tela
    await act(async () => {
      await qc.refetchQueries();
      await new Promise((r) => setTimeout(r, 20));
    });
    expect(texto.value).toBe("oi, corrigido");
  });
});
