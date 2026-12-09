// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Envoltorio, fetchFalso } from "@/test/util";
import { LogTab } from "./Admin";

const LOG = {
  arquivo: "/dados/logs/kinsight.log",
  tamanho: 4096,
  entradas: [
    { ts: "2026-10-03 10:00:00,123", nivel: "WARNING", origem: "kinsight.tarefas", mensagem: "Tarefa #12: anexo 340 sem arquivo" },
    {
      ts: "2026-10-03 10:05:00,456",
      nivel: "ERROR",
      origem: "kinsight.api",
      mensagem: "Erro 500 em GET /api/x\nTraceback (most recent call last):\nValueError",
    },
  ],
};

describe("aba Log da Administração", () => {
  it("mostra as entradas mais novas primeiro, com nível e rastro recolhido", async () => {
    fetchFalso({ "/api/admin/log": LOG });
    render(<LogTab />, { wrapper: Envoltorio });
    const erro = await screen.findByText("Erro 500 em GET /api/x");
    const aviso = screen.getByText("Tarefa #12: anexo 340 sem arquivo");
    expect(erro.compareDocumentPosition(aviso) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getByText("erro")).toBeInTheDocument();
    expect(screen.getByText("aviso")).toBeInTheDocument();
    expect(erro.closest("details")).not.toBeNull();
    expect(screen.getByText("4 KB")).toBeInTheDocument();
  });

  it("filtra pelo texto e pede ao servidor o nível escolhido", async () => {
    const f = fetchFalso({ "/api/admin/log": LOG });
    render(<LogTab />, { wrapper: Envoltorio });
    await screen.findByText("Erro 500 em GET /api/x");
    expect(String(f.mock.calls[0][0])).toContain("nivel=WARNING");

    fireEvent.change(screen.getByPlaceholderText(/Filtrar/), { target: { value: "anexo 340" } });
    expect(screen.queryByText("Erro 500 em GET /api/x")).not.toBeInTheDocument();
    expect(screen.getByText("Tarefa #12: anexo 340 sem arquivo")).toBeInTheDocument();

    fireEvent.change(screen.getByPlaceholderText(/Filtrar/), { target: { value: "nada disso" } });
    expect(screen.getByText("Nenhuma entrada com esse filtro.")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Só erros" }));
    await waitFor(() => expect(f.mock.calls.some(([u]) => String(u).includes("nivel=ERROR"))).toBe(true));
  });
});
