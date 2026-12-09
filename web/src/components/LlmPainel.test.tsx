// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { LlmResultado } from "@/api/types";
import { Envoltorio, fetchFalso } from "@/test/util";
import LlmPainel from "./LlmPainel";

let podeEditar = true;
vi.mock("@/lib/auth", () => ({ useAuth: () => ({ podeEditar, admin: false, user: { nome: "teste" } }) }));
vi.mock("./Processar", () => ({ VersoesClassificacao: () => null }));

const LLM = {
  audio_id: 7,
  bloco_id: 1,
  analise_id: 2,
  relevancia: 2,
  categorias: ["drogas"],
  resumo: "OCR identifica a palavra crack.",
  trechos: [],
  trechos_ok: null,
  herdado_de: null,
  texto_hash: null,
  triagem: "ajustado",
  triagem_por: "ana",
  triagem_em: "2026-11-11T01:26:50Z",
  atualizado_em: "2026-11-11T01:19:29Z",
  modelo: "m",
  perfil: "p",
  remoto: false,
  analise_em: "2026-11-11T01:19:29Z",
  prompt_versao: "1",
  mencoes: [{ tipo: "outro", valor: "crack", confere: 0, entidade_id: null, entidade_nome: null, entidade_alvo: null }],
  ajustes: [],
} as unknown as LlmResultado;

const CASO = {
  slug: "c",
  config: {
    categorias: [
      { chave: "drogas", descricao: "d" },
      { chave: "armas", descricao: "a" },
    ],
  },
};

afterEach(() => {
  podeEditar = true;
  vi.unstubAllGlobals();
});

const puts = (f: ReturnType<typeof fetchFalso>) =>
  (f.mock.calls as unknown as [string, RequestInit | undefined][])
    .filter(([url, init]) => url.includes("/audios/7/llm/ajustes") && init?.method === "PUT")
    .map(([, init]) => JSON.parse(String(init!.body)));

describe("ajustes da análise da IA", () => {
  it("tira a menção e a categoria, acrescenta categoria e menção", async () => {
    const f = fetchFalso({ "/api/caso": CASO, "/api/audios/7/llm/ajustes": { ok: true, llm: LLM } });
    render(<LlmPainel llm={LLM} id={7} />, { wrapper: Envoltorio });

    fireEvent.click(await screen.findByLabelText("Tirar a menção crack"));
    fireEvent.click(screen.getByLabelText("Tirar a categoria Drogas"));
    await waitFor(() =>
      expect(puts(f)).toEqual([
        { campo: "mencao", acao: "remover", tipo: "outro", valor: "crack" },
        { campo: "categoria", acao: "remover", valor: "drogas" },
      ]),
    );

    fireEvent.change(await screen.findByLabelText("Acrescentar categoria"), { target: { value: "armas" } });
    fireEvent.click(screen.getByText("menção"));
    fireEvent.change(screen.getByLabelText("Valor da menção"), { target: { value: "Fulano" } });
    fireEvent.click(screen.getByText("Pôr"));
    await waitFor(() => expect(puts(f)).toHaveLength(4));
    expect(puts(f)[2]).toEqual({ campo: "categoria", acao: "adicionar", valor: "armas" });
    expect(puts(f)[3]).toEqual({ campo: "mencao", acao: "adicionar", tipo: "pessoa", valor: "Fulano" });
  });

  it("edita e oculta o resumo; desfaz ajustes só aparece com ajuste do analista", async () => {
    const f = fetchFalso({ "/api/caso": CASO, "/api/audios/7/llm/ajustes": { ok: true, llm: LLM } });
    const { rerender } = render(<LlmPainel llm={LLM} id={7} />, { wrapper: Envoltorio });
    expect(screen.queryByText("Desfazer ajustes")).toBeNull();

    fireEvent.click(await screen.findByText("Ocultar"));
    await waitFor(() => expect(puts(f)).toEqual([{ campo: "resumo", acao: "substituir", valor: "" }]));

    fireEvent.click(screen.getByText("Editar resumo"));
    fireEvent.change(screen.getByLabelText("Resumo da IA"), { target: { value: "Anotação sem relação com droga." } });
    fireEvent.click(screen.getByText("Salvar"));
    await waitFor(() => expect(puts(f)[1]).toEqual({ campo: "resumo", acao: "substituir", valor: "Anotação sem relação com droga." }));

    const ajustado = {
      ...LLM,
      ajustes: [{ campo: "categoria", acao: "remover", tipo: "", valor: "drogas", original: "drogas", origem: "analista", por: "j", em: "x" }],
    } as unknown as LlmResultado;
    rerender(<LlmPainel llm={ajustado} id={7} />);
    fireEvent.click(await screen.findByText("Desfazer ajustes"));
    await waitFor(() => expect(puts(f)[2]).toEqual({ campo: "categoria", acao: "desfazer" }));
  });

  it("quem só lê não vê os botões de ajuste", async () => {
    podeEditar = false;
    fetchFalso({ "/api/caso": CASO });
    render(<LlmPainel llm={LLM} id={7} />, { wrapper: Envoltorio });
    await screen.findByText("OCR identifica a palavra crack.");
    expect(screen.queryByLabelText("Tirar a menção crack")).toBeNull();
    expect(screen.queryByText("Editar resumo")).toBeNull();
    expect(screen.queryByLabelText("Acrescentar categoria")).toBeNull();
  });
});
