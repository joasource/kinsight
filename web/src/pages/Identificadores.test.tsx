// @vitest-environment jsdom
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { IdentificadorCitado } from "@/api/types";
import { Envoltorio } from "@/test/util";
import { Linha, urlItens } from "./Identificadores";

const ID = {
  tipo: "cpf",
  valor_norm: "52998224725",
  exibir: "529.982.247-25",
  exemplo: "529.982.247-25",
  itens: 3,
  conversas: 2,
  fontes: 2,
  fontes_ids: [1, 2],
  so_servico: false,
  primeira: "2024-03-12 14:02:00",
  ultima: "2024-03-20 09:00:00",
  decisao: null,
  nota: null,
  ligacoes_total: 2,
  ligacoes: [
    { tipo: "conversa", rotulo: "conversa individual em Celular B", fonte_id: 2, conversa_id: 9, entidade_id: null },
    { tipo: "pessoa", rotulo: "Fulano", fonte_id: null, conversa_id: null, entidade_id: 4 },
  ],
} as IdentificadorCitado;

describe("identificadores citados", () => {
  it("mostra contagens, aparelhos e ligações; confirmar e desfazer", () => {
    const onDecidir = vi.fn();
    const { rerender } = render(<Linha i={ID} nomeF={(id) => `Celular ${id}`} podeEditar onDecidir={onDecidir} />, { wrapper: Envoltorio });
    expect(screen.getByText("529.982.247-25")).toBeTruthy();
    expect(screen.getByText("Celular 2")).toBeTruthy();
    expect(screen.getByText("conversa individual em Celular B").getAttribute("href")).toBe("/conversas/9");
    expect(screen.getByText("Pessoa: Fulano").getAttribute("href")).toBe("/pessoas?id=4");
    expect(screen.getByText("ver itens").closest("a")?.getAttribute("href")).toBe("/analise?identificador=cpf%3A52998224725");
    fireEvent.click(screen.getByTitle("Confirmar: vai ao relatório"));
    expect(onDecidir).toHaveBeenLastCalledWith(ID, "confirmado");
    rerender(<Linha i={{ ...ID, decisao: "confirmado" }} nomeF={(id) => `Celular ${id}`} podeEditar onDecidir={onDecidir} />);
    fireEvent.click(screen.getByTitle("Voltar a pendente"));
    expect(onDecidir).toHaveBeenLastCalledWith({ ...ID, decisao: "confirmado" }, null);
  });

  it("sem permissão de escrita não decide", () => {
    render(<Linha i={ID} nomeF={String} podeEditar={false} onDecidir={vi.fn()} />, { wrapper: Envoltorio });
    expect(screen.queryByTitle("Confirmar: vai ao relatório")).toBeNull();
    expect(urlItens({ tipo: "telefone", valor_norm: "552799990104" })).toBe("/analise?identificador=telefone%3A552799990104");
  });
});
