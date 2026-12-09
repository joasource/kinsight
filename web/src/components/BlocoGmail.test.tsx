// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { AudioDetalhe } from "@/api/types";
import { BlocoGmail } from "./BlocoGmail";

afterEach(cleanup);

const item = (detalhes: Record<string, unknown>) => ({ detalhes }) as unknown as AudioDetalhe;

describe("BlocoGmail", () => {
  it("mostra rótulos, ações com IP, o aviso do IP de conexão e a outra conta; não fala em lido em", () => {
    const { container } = render(
      <BlocoGmail
        a={item({
          tambem_nas_contas: ["outra@gmail.com"],
          gmail: {
            categoria: "Pessoal",
            rotulos: ["Caixa de entrada"],
            read_ts: "123",
            entrega: { ip_conexao: "198.51.100.20", spf_resultado: 1 },
            historico: [{ data: "2025-02-01T10:00:00Z", acao: "moveu para a Lixeira", ip: "203.0.113.5" }],
          },
        })}
      />,
    );
    expect(screen.getByText("Pessoal")).toBeTruthy();
    expect(screen.getByText("outra@gmail.com")).toBeTruthy();
    expect(screen.getByText("198.51.100.20")).toBeTruthy();
    expect(screen.getByText(/não o do remetente/)).toBeTruthy();
    expect(container.textContent).toContain("moveu para a Lixeira");
    expect(container.textContent).toContain("203.0.113.5");
    expect(container.textContent).not.toMatch(/lido em/i);
  });

  it("some em item que não é do Gmail", () => {
    const { container } = render(<BlocoGmail a={item({})} />);
    expect(container.textContent).toBe("");
  });
});
