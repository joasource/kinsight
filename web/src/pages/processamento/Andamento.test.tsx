// @vitest-environment jsdom
// Andamento na Central: tarefa rodando no cartão, estimativa do botão e última execução.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AndamentoCentral, Tarefa } from "@/api/types";
import { estimativa, TarefaNoCartao, tarefasPorEtapa, tempoAprox, UltimaExecucaoLinha } from "./Andamento";
import { Trilha } from "./Trilha";

vi.mock("@/lib/auth", () => ({ useAuth: () => ({ podeEditar: true, admin: false, user: { login: "ana" } }) }));

const chamadas: string[] = [];
beforeEach(() => {
  chamadas.length = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      chamadas.push(`${init?.method ?? "GET"} ${url}`);
      return new Response("{}", { status: 200, headers: { "content-type": "application/json" } });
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

function tarefa(t: Partial<Tarefa>): Tarefa {
  return {
    id: 5,
    titulo: "Processar itens",
    operacao: "processar_itens",
    estado: "executando",
    etapa: "Transcrevendo",
    feito: 30,
    total: 120,
    usuario: "ana",
    cancelar: false,
    ...t,
  } as Tarefa;
}

describe("estimativa", () => {
  it("sempre aproximada, e nada sem ritmo", () => {
    expect(tempoAprox(30)).toBe("~1 min");
    expect(tempoAprox(40 * 60)).toBe("~40 min");
    expect(tempoAprox(3 * 3600 + 600)).toBe("~3 h");
    expect(tempoAprox(20 * 3600)).toBe("~20 h");
    expect(tempoAprox(5 * 86400)).toBe("~5 dias");
    expect(estimativa(null, 100)).toBeNull();
    expect(estimativa({ segundos_por_item: 2, base: "historico" }, 0)).toBeNull();
    const e = estimativa({ segundos_por_item: 0.5, base: "previa" }, 9800);
    expect(e?.texto).toBe("~1,5 h");
    expect(e?.dica).toMatch(/prévia/);
  });
});

describe("tarefa ativa por etapa", () => {
  it("a que executa passa à frente da que está na fila", () => {
    const andamento = {
      etapas: {},
      ativas: [
        { tarefa_id: 1, etapas: ["transcricao"] },
        { tarefa_id: 2, etapas: ["transcricao", "classificacao", "texto_imagens"] },
      ],
    } as unknown as AndamentoCentral;
    const ativas = [tarefa({ id: 1, estado: "fila" }), tarefa({ id: 2 })];
    const r = tarefasPorEtapa(andamento, ativas);
    expect(r.transcricao?.id).toBe(2);
    expect(r.classificacao?.id).toBe(2);
    expect(r.texto_imagens?.id).toBe(2);
    expect(r.texto_documentos).toBeUndefined();
    expect(r.fala_videos).toBeUndefined();
  });
});

describe("TarefaNoCartao", () => {
  it("mostra a fase, o quanto andou e cancela", async () => {
    montar(<TarefaNoCartao tarefa={tarefa({})} />);
    const caixa = screen.getByRole("status", { name: /Tarefa rodando/ });
    expect(caixa.textContent).toContain("Transcrevendo");
    expect(caixa.textContent).toContain("30 de 120 (25%)");
    fireEvent.click(screen.getByRole("button", { name: /Cancelar/ }));
    await waitFor(() => expect(chamadas).toContain("POST /api/tarefas/5/cancelar"));
  });

  it("na fila, sem barra; de outro usuário, sem Cancelar", () => {
    montar(<TarefaNoCartao tarefa={tarefa({ estado: "fila", usuario: "bia", feito: null, total: null })} />);
    expect(screen.getByRole("status").textContent).toContain("Na fila");
    expect(screen.queryByRole("button", { name: /Cancelar/ })).toBeNull();
  });
});

describe("UltimaExecucaoLinha", () => {
  it("data, duração, quem rodou, escopo e resultado, com link para a tarefa", () => {
    montar(
      <UltimaExecucaoLinha
        u={{
          tarefa_id: 12,
          operacao: "detectar_rostos",
          estado: "parcial",
          iniciado_em: "2026-01-02T13:00:00Z",
          finalizado_em: "2026-01-02T14:30:00Z",
          usuario: "ana",
          fontes: [1, 2],
        }}
      />,
    );
    const link = screen.getByRole("link", { name: /Última execução/ });
    expect(link.getAttribute("href")).toBe("/tarefas/12");
    expect(link.textContent).toContain("1 h 30 min");
    expect(link.textContent).toContain("ana");
    expect(link.textContent).toContain("só em 2 fontes");
    expect(link.textContent).toContain("parcial");
  });

  it("sem tarefa na instalação, só o texto", () => {
    montar(
      <UltimaExecucaoLinha
        u={{ tarefa_id: null, operacao: "sintese", estado: "falhou", iniciado_em: "2026-01-02T13:00:00Z", finalizado_em: null, usuario: null, fontes: [] }}
      />,
    );
    expect(screen.queryByRole("link")).toBeNull();
    expect(screen.getByText(/Última execução/).textContent).toContain("falhou");
  });
});

describe("Trilha com tarefa rodando", () => {
  it("marca a etapa como rodando", () => {
    montar(<Trilha blocos={[{ etapa: "rostos", n: 7, curto: "Rostos", titulo: "Rostos", feito: 1, total: 9, falta: 8, rodando: true }]} ir={() => {}} />);
    expect(screen.getByRole("button", { name: "7. Rostos: rodando" })).toBeTruthy();
  });
});
