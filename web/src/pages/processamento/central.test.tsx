// @vitest-environment jsdom
// Leitura da Central: trilha das etapas, inclusões num lugar só, cartões recolhidos, menu ⋯ e pré-requisitos.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Etapas } from "./comum";
import { Etapa, Sequencia } from "./etapas";
import { type Inclusoes, LinhaInclusoes, paramsInclusoes, SEM_INCLUSOES } from "./Inclusoes";
import { ConfirmarRefazer } from "./refazer";
import { ChipRequisitos, JanelaRequisitos } from "./Requisitos";
import { Trilha } from "./Trilha";

const chamadas: { url: string; corpo: unknown }[] = [];
let resposta: unknown = [{ id: 9, titulo: "x" }];

beforeEach(() => {
  chamadas.length = 0;
  resposta = [{ id: 9, titulo: "x" }];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      chamadas.push({ url: String(url), corpo: init?.body ? JSON.parse(String(init.body)) : null });
      return new Response(JSON.stringify(resposta), { status: 200, headers: { "content-type": "application/json" } });
    }),
  );
});
afterEach(cleanup);

function montar(el: React.ReactNode) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>{el}</MemoryRouter>
    </QueryClientProvider>,
  );
}

function situacao(): Etapas {
  return {
    transcricao: { pendentes: 1, elegiveis: 5, com_texto: 4 },
    texto_imagens: { pendentes: 0, elegiveis: 3, com_arquivo: 3, feitos: 3 },
    texto_documentos: { pendentes: 0, elegiveis: 1, com_arquivo: 1, feitos: 1 },
    fala_videos: { pendentes: 0, elegiveis: 0, com_arquivo: 0, feitos: 0 },
    descricao: { pendentes: 0, elegiveis: 0, feitos: 0 },
    classificacao: { pendentes: 2, desatualizados: 0, classificaveis: 9, classificados: 7 },
    sintese: { pendentes: 0, desatualizados: 0, conversas: 2, feitos: 2 },
  } as unknown as Etapas;
}

describe("Trilha", () => {
  const blocos = [
    { etapa: "transcricao" as const, n: 1, curto: "Transcrição", titulo: "Transcrição dos áudios", feito: 4, total: 5, falta: 1 },
    { etapa: "texto_imagens" as const, n: "2a", curto: "OCR", titulo: "Texto das imagens (OCR)", feito: 3, total: 3, falta: 0 },
    { etapa: "descricao" as const, n: 3, curto: "Descrição", titulo: "Descrição por IA", feito: 0, total: 0, falta: 0 },
    { etapa: "rostos" as const, n: 7, curto: "Rostos", titulo: "Rostos", feito: 3, total: 3, falta: 0, alerta: true },
  ];

  it("um bloco por etapa com o quanto falta; clicar leva ao cartão", () => {
    const ir = vi.fn();
    montar(<Trilha blocos={blocos} ir={ir} />);
    const nav = screen.getByRole("navigation", { name: "Etapas do processamento" });
    expect(nav.querySelectorAll("li")).toHaveLength(4);
    expect(screen.getByRole("button", { name: "1. Transcrição dos áudios: falta 1" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "2a. Texto das imagens (OCR): feito" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "3. Descrição por IA: nada a fazer" })).toBeTruthy();
    // erros nos rostos: tudo examinado, mas pede atenção
    fireEvent.click(screen.getByRole("button", { name: "7. Rostos: a conferir" }));
    expect(ir).toHaveBeenCalledWith("rostos");
  });
});

describe("Inclusões", () => {
  function Linha({ contagens, aoMudar }: { contagens: Record<keyof Inclusoes, number>; aoMudar?: (v: Inclusoes) => void }) {
    const [v, setV] = useState(SEM_INCLUSOES);
    return (
      <LinhaInclusoes
        valor={v}
        onChange={(x) => {
          setV(x);
          aoMudar?.(x);
        }}
        contagens={contagens}
      />
    );
  }

  it("só aparecem as que têm o que incluir, começando desmarcadas", () => {
    const aoMudar = vi.fn();
    montar(<Linha contagens={{ googleFotos: 1200, promocoes: 0, atividade: 35 }} aoMudar={aoMudar} />);
    expect(screen.getByRole("group", { name: "Fora por padrão" })).toBeTruthy();
    expect(screen.queryByLabelText(/Promoções/)).toBeNull();
    const fotos = screen.getByLabelText(/Incluir Google Fotos \(1\.200\)/) as HTMLInputElement;
    expect(fotos.checked).toBe(false);
    fireEvent.click(fotos);
    expect(aoMudar).toHaveBeenLastCalledWith({ googleFotos: true, promocoes: false, atividade: false });
  });

  it("nada fora do padrão: a linha não aparece", () => {
    montar(<Linha contagens={{ googleFotos: 0, promocoes: 0, atividade: 0 }} />);
    expect(screen.queryByRole("group", { name: "Fora por padrão" })).toBeNull();
  });

  it("a Sequência e o Refazer mandam as mesmas inclusões que o botão da etapa", async () => {
    const inclusoes = { googleFotos: true, promocoes: true, atividade: false };
    const esperado = { google_fotos: true, promocoes: true };
    expect(paramsInclusoes(inclusoes)).toEqual(esperado);
    expect(paramsInclusoes(SEM_INCLUSOES)).toEqual({});
    montar(
      <>
        <Sequencia s={situacao()} inclusoes={inclusoes} />
        <ConfirmarRefazer alvo="texto_imagens" n={3} inclusoes={inclusoes} onClose={() => {}} />
      </>,
    );
    fireEvent.click(screen.getByRole("button", { name: /^Executar/ }));
    fireEvent.click(screen.getByRole("button", { name: /^Refazer 3/ }));
    await waitFor(() => expect(chamadas).toHaveLength(2));
    for (const c of chamadas) expect(c.corpo).toMatchObject(esperado);
    expect(chamadas[0].corpo).not.toHaveProperty("atividade");
  });
});

describe("Cartão da etapa", () => {
  it("concluído fica recolhido numa linha; abre ao clicar e o menu ⋯ continua à mão", () => {
    const refazer = vi.fn();
    montar(
      <Etapa
        n={2}
        titulo="Texto das mídias"
        icone={null}
        descricao="Texto das imagens"
        feito={3}
        total={3}
        menu={[{ rotulo: "Refazer tudo…", onClick: refazer }]}
      >
        <span>detalhe</span>
      </Etapa>,
    );
    expect(screen.queryByText("Texto das imagens")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Mais ações: Texto das mídias" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Refazer tudo…" }));
    expect(refazer).toHaveBeenCalled();
    expect(screen.queryByRole("menu")).toBeNull();
    fireEvent.click(screen.getByRole("button", { expanded: false, name: /Texto das mídias.*3 de 3/ }));
    expect(screen.getByText("Texto das imagens")).toBeTruthy();
    fireEvent.click(screen.getByTitle("Recolher o cartão"));
    expect(screen.queryByText("Texto das imagens")).toBeNull();
  });

  it("com pendência ou alerta, não recolhe; sem itens no menu, não há ⋯", () => {
    montar(
      <>
        <Etapa n={1} titulo="Transcrição" icone={null} descricao="falta um" feito={4} total={5} menu={[null, false]} />
        <Etapa n={7} titulo="Rostos" icone={null} descricao="com erro" feito={3} total={3} alerta />
      </>,
    );
    expect(screen.getByText("falta um")).toBeTruthy();
    expect(screen.getByText("com erro")).toBeTruthy();
    expect(screen.queryByTitle("Recolher o cartão")).toBeNull();
    expect(screen.queryByRole("button", { name: /^Mais ações/ })).toBeNull();
  });

  it("Esc fecha o menu sem escolher", () => {
    const f = vi.fn();
    montar(<Etapa titulo="Vídeos" icone={null} descricao="x" feito={1} total={2} menu={[{ rotulo: "Versões…", onClick: f }]} />);
    fireEvent.click(screen.getByRole("button", { name: "Mais ações: Vídeos" }));
    expect(screen.getByRole("menu")).toBeTruthy();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("menu")).toBeNull();
    expect(f).not.toHaveBeenCalled();
  });
});

describe("Pré-requisitos", () => {
  const lista = [
    { chave: "ollama", titulo: "IA local (Ollama)", ok: false, mensagem: "O Ollama não responde.", comando: "ollama serve" },
    { chave: "whisper", titulo: "Whisper", ok: true, mensagem: "faster-whisper instalado.", comando: null },
  ];

  it("o chip diz quantos faltam e a janela mostra o comando só do que falta", async () => {
    resposta = lista;
    const abrir = vi.fn();
    montar(
      <>
        <ChipRequisitos onAbrir={abrir} />
        <JanelaRequisitos onClose={() => {}} />
      </>,
    );
    fireEvent.click(await screen.findByRole("button", { name: /1 pré-requisito faltando/ }));
    expect(abrir).toHaveBeenCalled();
    expect(chamadas.every((c) => c.url.includes("/api/processamento/requisitos"))).toBe(true);
    expect(screen.getByText("ollama serve")).toBeTruthy();
    expect(screen.getByText("faster-whisper instalado.")).toBeTruthy();
  });

  it("tudo certo: chip verde", async () => {
    resposta = [lista[1]];
    montar(<ChipRequisitos onAbrir={() => {}} />);
    expect(await screen.findByRole("button", { name: "Pré-requisitos ok" })).toBeTruthy();
  });
});
