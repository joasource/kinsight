// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { AudioDetalhe } from "@/api/types";
import { BlocoBackupGoogle, BlocoDrive } from "./BlocoDrive";

afterEach(cleanup);

const item = (detalhes: Record<string, unknown>) => ({ detalhes }) as unknown as AudioDetalhe;

describe("BlocoDrive", () => {
  it("mostra compartilhamento, versões, IP de envio e a atividade com IP", () => {
    const { container } = render(
      <BlocoDrive
        a={item({
          drive: {
            dono: "dono@gmail.com",
            ip_envio: "203.0.113.9",
            compartilhamento: { link_publico: "leitor", pessoas: [{ email: "ciclana@x.com", papel: "editor", apagada: true }] },
            versoes: [{ data: "2025-03-01T09:00:00Z", fixada: false, igual: false }],
            atividade: [{ data: "2025-03-03T11:00:00Z", acao: "abriu", quem: "ciclana@x.com", ip: "198.51.100.7" }],
          },
        })}
      />,
    );
    expect(screen.getByText("qualquer pessoa com o link (leitor)")).toBeTruthy();
    expect(screen.getByText(/ciclana@x.com \(editor\) · conta apagada/)).toBeTruthy();
    expect(screen.getByText("1 diferentes da atual (nos arquivos do item)")).toBeTruthy();
    expect(container.textContent).toContain("198.51.100.7");
    expect(container.textContent).toContain("203.0.113.9");
  });

  it("some em item que não é do Drive", () => {
    const { container } = render(<BlocoDrive a={item({})} />);
    expect(container.textContent).toBe("");
  });
});

describe("BlocoBackupGoogle", () => {
  it("mostra o número e o MD5 conferido", () => {
    render(<BlocoBackupGoogle a={item({ backup_google: { telefone: "5527999990000", md5: "abc", md5_conferido: true, business: true } })} />);
    expect(screen.getByText("5527999990000 (Business)")).toBeTruthy();
    expect(screen.getByText(/conferido com o do Google/)).toBeTruthy();
  });
});
