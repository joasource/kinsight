// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { LevarResultados, ReapontarCaminhos } from "./Resultados";

const reapontar = {
  prefixos: [{ antigo: "/media/analista/DiscoA/kinsight/op", novo: "/home/analista/casos/op", motivo: "pasta do caso" }],
  exatos: [],
  amostrados: 200,
  abririam: 200,
  raizes: [],
  fontes_sem_arquivo: 1,
  zips_sem_arquivo: 0,
};

const importar = {
  pacote: { gerado_em: "2026-11-10T10:00:00Z", gerado_por: "ana", kinsight: "0.9.0", esquema: 36, caso: "Op", computador: "gpu" },
  fontes: [{ sha256: "AB".repeat(32), tipo: "ufdr", rotulo: "iPhone", arquivo: "x.ufdr", itens: 10, no_caso: true }],
  por_dominio: { transcricoes: { lidos: 5, novos: 4, iguais: 0, conflitos: 1, sem_correspondencia: 0, arquivo_diferente: 0 } },
  conflitos_exemplos: [],
  itens_tocados: 0,
};

const pacote = () => within(screen.getByTestId("campo-pacote")).getByRole("textbox");

const chamadas: { url: string; corpo: unknown }[] = [];

beforeEach(() => {
  chamadas.length = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const corpo = init?.body ? JSON.parse(String(init.body)) : null;
      chamadas.push({ url: String(url), corpo });
      const previas: Record<string, unknown> = { reapontar_caminhos: reapontar, importar_resultados: importar };
      const resposta = String(url).includes("/operacoes/previa") ? previas[corpo.operacao] : { id: 9 };
      return new Response(JSON.stringify(resposta), { status: 200, headers: { "content-type": "application/json" } });
    }),
  );
});

function montar(el: React.ReactElement) {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>{el}</MemoryRouter>
    </QueryClientProvider>,
  );
}

const tarefa = () => chamadas.find((c) => c.url.includes("/tarefas"))!.corpo as { operacao: string; parametros: Record<string, unknown> };

describe("ReapontarCaminhos", () => {
  it("só habilita depois da prévia e manda a operação", async () => {
    montar(<ReapontarCaminhos onClose={() => {}} />);
    const aplicar = screen.getByRole("button", { name: /Reapontar$/ }) as HTMLButtonElement;
    expect(aplicar.disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Ver o que muda" }));
    expect((await screen.findByTestId("previa-reapontar")).textContent).toMatch(/200.*passariam a abrir/);
    fireEvent.click(aplicar);
    await waitFor(() => expect(chamadas.some((c) => c.url.includes("/tarefas"))).toBe(true));
    expect(tarefa().operacao).toBe("reapontar_caminhos");
  });
});

describe("LevarResultados", () => {
  it("exporta com os domínios padrão (embeddings desligados)", async () => {
    montar(<LevarResultados onClose={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: "Exportar" }));
    await waitFor(() => expect(chamadas.some((c) => c.url.includes("/tarefas"))).toBe(true));
    expect(tarefa().operacao).toBe("exportar_resultados");
    expect(tarefa().parametros).toMatchObject({
      transcricoes: true,
      extracoes: true,
      classificacoes: true,
      fatos: true,
      temas: true,
      dossies: true,
      fios: true,
      decisoes: false,
      vozes: true,
      rostos: true,
      embeddings: false,
    });
  });

  it("deixa as decisões do analista desmarcadas e as leva quando marcadas", async () => {
    montar(<LevarResultados onClose={() => {}} />);
    const caixa = screen.getByRole("checkbox", { name: /Decisões do analista/ }) as HTMLInputElement;
    expect(caixa.checked).toBe(false);
    fireEvent.click(caixa);
    fireEvent.click(screen.getByRole("button", { name: "Exportar" }));
    await waitFor(() => expect(chamadas.some((c) => c.url.includes("/tarefas"))).toBe(true));
    expect(tarefa().parametros).toMatchObject({ decisoes: true });
  });

  it("importa depois de mostrar a prévia da mescla", async () => {
    montar(<LevarResultados onClose={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: /Importar para cá/ }));
    expect((screen.getByRole("button", { name: "Importar" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(pacote(), { target: { value: "/tmp/resultados.zip" } });
    await waitFor(() => expect(screen.getByTestId("previa-resultados").textContent).toMatch(/4 novos.*1 em conflito/));
    fireEvent.click(screen.getByRole("button", { name: "Importar" }));
    await waitFor(() => expect(chamadas.some((c) => c.url.includes("/tarefas"))).toBe(true));
    expect(tarefa().operacao).toBe("importar_resultados");
    expect(tarefa().parametros).toMatchObject({ arquivo: "/tmp/resultados.zip", transcricoes: true });
  });

  it("avisa que vozes e rostos chegam sem grupos só quando há novos", async () => {
    const original = importar.por_dominio;
    montar(<LevarResultados onClose={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: /Importar para cá/ }));
    fireEvent.change(pacote(), { target: { value: "/tmp/resultados.zip" } });
    await screen.findByTestId("previa-resultados");
    await waitFor(() => expect(screen.getByTestId("previa-resultados").textContent).toMatch(/4 novos/));
    expect(screen.queryByTestId("aviso-agrupar")).toBeNull();
    (importar as { por_dominio: Record<string, unknown> }).por_dominio = {
      ...original,
      vozes: { lidos: 2, novos: 2, iguais: 0, conflitos: 0, sem_correspondencia: 0, arquivo_diferente: 0 },
    };
    try {
      fireEvent.change(pacote(), { target: { value: "/tmp/outro.zip" } });
      expect((await screen.findByTestId("aviso-agrupar")).textContent).toMatch(/Agrupar vozes/);
    } finally {
      importar.por_dominio = original;
    }
  });

  it("lista cada conflito com o alvo, mostra o título do domínio e explica o conflito para qualquer domínio", async () => {
    const original = { por_dominio: importar.por_dominio, conflitos_exemplos: importar.conflitos_exemplos };
    const zero = { lidos: 3, novos: 0, iguais: 1, sem_correspondencia: 0, arquivo_diferente: 0 };
    Object.assign(importar, {
      por_dominio: { dossies: { ...zero, conflitos: 1 }, decisoes: { ...zero, conflitos: 2 } },
      conflitos_exemplos: [
        { dominio: "dossies", conversa: 7 },
        { dominio: "decisoes", tipo: "marcador", nome: "Urgente" },
        { dominio: "decisoes", tipo: "revisao", item: 42 },
      ],
    });
    try {
      montar(<LevarResultados onClose={() => {}} />);
      fireEvent.click(screen.getByRole("button", { name: /Importar para cá/ }));
      fireEvent.change(pacote(), { target: { value: "/tmp/resultados.zip" } });
      const lista = await screen.findByTestId("conflitos-exemplos");
      expect(lista.textContent).toMatch(/Dossiês das conversas.*conversa 7/i);
      expect(lista.textContent).toMatch(/Decisões do analista.*“Urgente”/);
      expect(lista.textContent).toMatch(/Decisões do analista.*item 42/i);
      const previa = screen.getByTestId("previa-resultados").textContent ?? "";
      expect(previa).not.toMatch(/\bdossies\b|\bdecisoes\b/); // a chave do domínio não aparece, só o título
      expect(previa).toMatch(/Dossiês das conversas:/);
      expect(previa).not.toMatch(/mesma versão existe aqui com texto diferente/);
      expect(previa).toMatch(/Conflito = .*conteúdo diferente/);
    } finally {
      Object.assign(importar, original);
    }
  });
});
