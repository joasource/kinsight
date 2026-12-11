// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Etapas } from "./comum";
import { Sequencia } from "./etapas";
import { LinhasFonte } from "./fontes";

const chamadas: { url: string; corpo: unknown }[] = [];

beforeEach(() => {
  chamadas.length = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      chamadas.push({ url: String(url), corpo: init?.body ? JSON.parse(String(init.body)) : null });
      return new Response(JSON.stringify([{ id: 9, titulo: "x" }]), { status: 200, headers: { "content-type": "application/json" } });
    }),
  );
});
afterEach(cleanup);

// Só os campos que a Sequência e as linhas leem.
function situacao(): Etapas {
  return {
    transcricao: { pendentes: 1, elegiveis: 5, com_texto: 4 },
    texto_imagens: { pendentes: 0, elegiveis: 3, com_arquivo: 3, feitos: 3 },
    texto_documentos: { pendentes: 0, elegiveis: 1, com_arquivo: 1, feitos: 1 },
    fala_videos: { pendentes: 0, elegiveis: 0, com_arquivo: 0, feitos: 0 },
    descricao: { pendentes: 0, elegiveis: 0, feitos: 0 },
    classificacao: { pendentes: 0, desatualizados: 0, classificaveis: 9, classificados: 9 },
    sintese: { pendentes: 0, desatualizados: 0, conversas: 2, feitos: 2 },
    busca: { pendentes: 4, com_transcricao: 9, indexados: 5, parametros_mudaram: false, modelo: "m" },
    vozes: { pendentes: 2, com_arquivo: 2, feitos: 0 },
    rostos: { pendentes: 3, erros: 1, com_arquivo: 3, feitos: 0, por_tipo: { imagem: 3, video: 0, perfil: 0 }, rostos: 0, avisos: [] },
    identificadores: { pendentes: 6, com_texto: 6, lidos: 0, ocorrencias: 0 },
  } as unknown as Etapas;
}

function montar(el: React.ReactNode) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>{el}</MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Sequencia", () => {
  it("lista busca, vozes, rostos e identificadores; os pesados começam desmarcados", async () => {
    montar(<Sequencia s={situacao()} fontes={[2]} />);
    expect((screen.getByLabelText(/Ler os identificadores citados/) as HTMLInputElement).checked).toBe(true);
    for (const r of [/Examinar os rostos/, /impressão de voz/, /Indexar a busca/]) expect((screen.getByLabelText(r) as HTMLInputElement).checked).toBe(false);
    fireEvent.click(screen.getByLabelText(/Indexar a busca/));
    fireEvent.click(screen.getByLabelText(/Examinar os rostos/));
    fireEvent.click(screen.getByRole("button", { name: /Executar 4 etapas nesta fonte/ }));
    await waitFor(() => expect(chamadas).toHaveLength(1));
    // na ordem da fila: itens, rostos, identificadores, busca (a síntese não tem o que fazer)
    expect(chamadas[0].corpo).toEqual({ etapas: ["transcricao", "rostos", "identificadores", "busca"], fontes: [2], refazer: false });
  });

  it("numa conversa, as quatro não aparecem (rodam no caso todo ou por fonte)", () => {
    montar(<Sequencia s={situacao()} conversa={7} />);
    expect(screen.queryByLabelText(/Ler os identificadores citados/)).toBeNull();
    expect(screen.getByLabelText(/Transcrever os áudios sem texto/)).toBeTruthy();
  });

  it("por fonte, a busca com o índice a refazer fica sem nada a fazer", () => {
    const s = situacao();
    s.busca!.parametros_mudaram = true;
    montar(<Sequencia s={s} fontes={[2]} />);
    expect((screen.getByLabelText(/Indexar a busca/) as HTMLInputElement).disabled).toBe(true);
  });
});

describe("LinhasFonte", () => {
  const fontes = [
    { ...situacao(), fonte_id: 1, rotulo: "Celular A" },
    { ...situacao(), fonte_id: 2, rotulo: "Celular B", vozes: { pendentes: 0, com_arquivo: 0, feitos: 0 } },
  ] as never;
  const props = { fontes, opcoes: [], escolher: () => {}, podeLancar: true, ocupado: false, naFila: () => undefined };

  it("cada uma das quatro tem ▶ por fonte, só onde falta", () => {
    const lancar = vi.fn();
    montar(<LinhasFonte etapa="vozes" lancar={lancar} {...props} />);
    const botoes = screen.getAllByRole("button", { name: /^Calcular/ });
    expect(botoes).toHaveLength(1);
    fireEvent.click(botoes[0]);
    expect(lancar).toHaveBeenCalledWith("vozes", 1);
  });

  it("rostos mostram os com erro; sem botão quando a etapa não roda por fonte", () => {
    montar(<LinhasFonte etapa="rostos" lancar={vi.fn()} semBotao {...props} />);
    expect(screen.getAllByText("com erro")).toHaveLength(2);
    expect(screen.queryByRole("button", { name: /^Examinar/ })).toBeNull();
  });
});
