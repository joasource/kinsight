// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { Sugestoes } from "@/api/types";
import { Envoltorio, fetchFalso } from "@/test/util";
import { AplicarSugestoes } from "./pessoas/AplicarSugestoes";

const base = { estado: "sugerido", decidido_por: null, decidido_em: null, criado_em: "2026-10-01T00:00:00Z", evidencias: [], alvo: false };
const res = (id: number, valor: string, origem: string, confianca: "alta" | "media" | "baixa", estado = "ativa") => ({
  ...base,
  id,
  entidade_id: 100 + id,
  mencao_tipo: "pessoa",
  mencao_norm: valor.toLowerCase(),
  valor,
  conversa_id: 1,
  conversa: "Grupo A",
  n: 3,
  origem,
  confianca,
  justificativa: null,
  entidade_nome: `Pessoa ${id}`,
  entidade_estado: estado,
  entidade_tipo: "pessoa",
});
const DADOS = {
  entidades: [
    { id: 7, nome: "Fulano PIX", tipo: "pessoa", origem: "pix", estado: "sugerida", alvo: false, ids: [{ id: 70, tipo: "telefone", valor: "5511999990000" }] },
  ],
  ids: [{ id: 50, entidade_id: 1, entidade_nome: "Beltrano", tipo: "apelido", valor: "Bel", origem: "fonte", estado: "sugerido", alvo: 0 }],
  resolucoes: [res(1, "11 99999-0000", "regra", "alta"), res(2, "Zé", "regra", "media"), res(3, "Chefe", "llm", "alta", "sugerida")],
  total: 5,
} as unknown as Sugestoes;

const caixas = () => screen.getAllByRole("checkbox") as HTMLInputElement[];

describe("Aplicar sugestões em lote", () => {
  it("pré-marca só a regra de confiança alta e envia cadastros antes das resoluções", async () => {
    const f = fetchFalso({ "/api/entidades/decidir": { ok: true, n: 2 } });
    const fechar = vi.fn();
    render(<AplicarSugestoes data={DADOS} onFechar={fechar} />, { wrapper: Envoltorio });

    // [Todas, res1, res2, res3, id50, ent7]
    expect(caixas().map((c) => c.checked)).toEqual([false, true, false, false, false, false]);
    expect(caixas()[0].indeterminate).toBe(true);
    expect(screen.getByText("cadastro novo")).toBeInTheDocument();

    // Filtro por tipo: "Todas as filtradas" marca só os cadastros.
    fireEvent.change(screen.getByDisplayValue("Qualquer tipo"), { target: { value: "Cadastro" } });
    fireEvent.click(screen.getByLabelText(/Todas as filtradas \(1\)/));
    fireEvent.click(screen.getByRole("button", { name: /Confirmar 2 sugest/ }));

    await waitFor(() => expect(fechar).toHaveBeenCalled());
    const [, init] = f.mock.calls[0] as unknown as [string, RequestInit];
    const corpo = JSON.parse(String(init.body));
    expect(corpo.itens).toEqual([
      { objeto: "entidade", id: 7, decisao: "confirmar" },
      { objeto: "resolucao", id: 1, decisao: "confirmar" },
    ]);
  });

  it("Todas, Nenhuma e Só confiáveis", () => {
    fetchFalso({});
    render(<AplicarSugestoes data={DADOS} onFechar={() => undefined} />, { wrapper: Envoltorio });
    fireEvent.click(screen.getByRole("button", { name: "Todas" }));
    expect(caixas().every((c) => c.checked)).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Nenhuma" }));
    expect(caixas().some((c) => c.checked)).toBe(false);
    expect(screen.getByRole("button", { name: /Confirmar 0/ })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Só confiáveis" }));
    expect(caixas().filter((c) => c.checked)).toHaveLength(1);
  });
});
