// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ToastProvider } from "@/components/ui";
import { Envoltorio, fetchFalso } from "@/test/util";
import { FormCalibrar, FormComparar, saidaPara } from "./Janela";

const DET = {
  perfil: "local-gemma",
  tipo: "ollama",
  context_window: 16384,
  calibracao: { recomendacao: { context_window: 32768 }, maximo: { context_window: 65536 }, motivos: [] },
};
const CONVS = Array.from({ length: 25 }, (_, i) => ({ id: i + 1, nome: `Conversa ${i + 1}`, itens: 100 - i }));

const montar = (ui: React.ReactNode) =>
  render(
    <Envoltorio>
      <ToastProvider>{ui}</ToastProvider>
    </Envoltorio>,
  );

const corpoTarefa = (f: ReturnType<typeof fetchFalso>) => {
  const c = f.mock.calls.find(([u]) => String(u).startsWith("/api/tarefas"));
  return c ? JSON.parse(String(((c as unknown[])[1] as RequestInit).body)) : null;
};

describe("saidaPara", () => {
  it("acompanha o cálculo do servidor", () => {
    expect([8192, 16384, 32768, 65536, 131072].map(saidaPara)).toEqual([4096, 6000, 8192, 16384, 16384]);
  });
});

describe("Comparar janelas", () => {
  it("janela livre: começa na recomendada, recusa a atual e fora do intervalo, avisa acima do que cabe", async () => {
    const f = fetchFalso({ "/api/llm/perfis/local-gemma/detectar": DET, "/api/llm/conversas-sintese": CONVS, "/api/tarefas": { id: 9 } });
    montar(<FormComparar perfil="local-gemma" onClose={() => {}} />);
    const campo = (await screen.findByLabelText(/Janela candidata \(comparada com a atual, 16\.384\)/)) as HTMLInputElement;
    await waitFor(() => expect(campo.value).toBe("32768"));
    fireEvent.change(campo, { target: { value: "16384" } });
    expect(screen.getByText("É a janela atual do perfil: escolha outra.")).toBeTruthy();
    fireEvent.change(campo, { target: { value: "2048" } });
    expect(screen.getByText(/Entre 4\.096 e 2\.097\.152/)).toBeTruthy();
    expect((screen.getByText(/Iniciar comparação/).closest("button") as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(campo, { target: { value: "100000" } });
    expect(screen.getByText(/cabe na GPU com folga até 65\.536/)).toBeTruthy();
    fireEvent.change(campo, { target: { value: "49152" } });
    expect(screen.queryByText(/cabe na GPU com folga/)).toBeNull();
    fireEvent.click(screen.getByText(/Iniciar comparação/));
    await waitFor(() => expect(corpoTarefa(f)).toEqual({ operacao: "comparar_janela", parametros: { perfil: "local-gemma", janela: 49152, amostra: 3 } }));
  });

  it("provedor de API (Azure): sem aviso da GPU, avisa que gasta tokens", async () => {
    const det = { ...DET, perfil: "azure-gpt", tipo: "azure", calibracao: null };
    fetchFalso({ "/api/llm/perfis/azure-gpt/detectar": det, "/api/llm/conversas-sintese": CONVS, "/api/tarefas": { id: 9 } });
    montar(<FormComparar perfil="azure-gpt" onClose={() => {}} />);
    const campo = (await screen.findByLabelText(/Janela candidata \(comparada com a atual, 16\.384\)/)) as HTMLInputElement;
    fireEvent.change(campo, { target: { value: "131072" } });
    expect(screen.queryByText(/não foi medida na GPU/)).toBeNull();
    expect(screen.getByText(/gastam tokens/)).toBeTruthy();
    expect(screen.queryByText(/Usa a GPU o tempo todo/)).toBeNull();
  });

  it("escolhe até 20 conversas", async () => {
    const f = fetchFalso({ "/api/llm/perfis/local-gemma/detectar": DET, "/api/llm/conversas-sintese": CONVS, "/api/tarefas": { id: 9 } });
    montar(<FormComparar perfil="local-gemma" onClose={() => {}} />);
    fireEvent.click(await screen.findByLabelText(/Escolher conversas/));
    await screen.findByText(/#25 · Conversa 25/);
    for (let i = 1; i <= 25; i++) fireEvent.click(screen.getByText(new RegExp(`#${i} · Conversa ${i}$`)));
    expect(screen.getByText(/20 marcadas/)).toBeTruthy();
    fireEvent.click(screen.getByText(/Iniciar comparação/));
    await waitFor(() => expect(corpoTarefa(f)?.parametros.conversas).toHaveLength(20));
  });
});

describe("Calibrar", () => {
  it("teto livre entre 8.192 e 1.048.576", async () => {
    const f = fetchFalso({ "/api/tarefas": { id: 9 } });
    montar(<FormCalibrar perfil="local-gemma" onClose={() => {}} />);
    const campo = screen.getByLabelText(/Janela máxima a testar/);
    fireEvent.change(campo, { target: { value: "4096" } });
    expect((screen.getByText(/Iniciar calibração/).closest("button") as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(campo, { target: { value: "98304" } });
    fireEvent.click(screen.getByText(/Iniciar calibração/));
    await waitFor(() => expect(corpoTarefa(f)?.parametros.teto).toBe(98304));
  });
});
