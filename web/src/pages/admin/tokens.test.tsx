// @vitest-environment jsdom
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { PainelTokens, TokenAcesso } from "@/api/types";
import { ToastProvider } from "@/components/ui";
import { Envoltorio, resposta } from "@/test/util";
import { celula, TokensTab } from "./tokens";

vi.mock("@/lib/auth", () => ({ useAuth: () => ({ user: { id: 1, login: "admin", papel: "admin" } }) }));

const TOKEN: TokenAcesso = {
  id: 2,
  login: "admin",
  nome: "Relatórios",
  tipo: "limitado",
  admin: false,
  casos: ["norte"],
  casos_efetivos: ["norte"],
  casos_do_dono: ["norte", "sul"],
  permissoes: ["ler", "rede"],
  criado_em: "2026-01-02T10:00:00Z",
  criado_por: "admin",
  expira_em: null,
  ultimo_uso_em: null,
  final: "Lm71",
  estado: "ativo",
  pausado: false,
};
const NORTE = { slug: "norte", nome: "Caso Norte", autorizacao: "registrada" as const };
const SUL = { slug: "sul", nome: "Caso Sul", autorizacao: "falta" as const };
const PAINEL: PainelTokens = {
  mcp: { habilitado: false, allow_remote: true, suspensos_em: null },
  permissoes: [{ chave: "ler", nome: "Ler mensagens e itens" }],
  usuarios: [{ login: "admin", nome: null, papel: "admin" }],
  casos: [NORTE, SUL],
  tokens: [TOKEN],
};

afterEach(() => vi.unstubAllGlobals());

describe("célula caso × token", () => {
  it("limitado alterna o caso; admin é fixo; sem autorização fica bloqueado", () => {
    expect(celula(TOKEN, NORTE)).toMatchObject({ texto: "Lê", novos: [] });
    expect(celula(TOKEN, SUL)).toMatchObject({ texto: "Não lê", novos: ["norte", "sul"] });
    const admin = { ...TOKEN, tipo: "admin" as const, admin: true, casos: null };
    expect(celula(admin, NORTE)).toMatchObject({ texto: "Tudo", novos: null });
    expect(celula(admin, SUL)).toMatchObject({ texto: "Bloqueado", novos: null });
    expect(celula({ ...TOKEN, casos_do_dono: [] }, SUL)).toMatchObject({ texto: "Sem acesso", novos: null });
  });
});

describe("aba Tokens", () => {
  it("mostra as seções, avisa o MCP desligado e cria um token admin com a senha, mostrando a chave", async () => {
    const enviados: unknown[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        const caminho = url.split("?")[0];
        if (init?.method === "POST" && caminho === "/api/tokens") {
          enviados.push(JSON.parse(init.body as string));
          return resposta({ id: 3, chave: "kst_chave_de_teste" });
        }
        return resposta(caminho === "/api/tokens" ? PAINEL : []);
      }),
    );
    render(
      <ToastProvider>
        <TokensTab />
      </ToastProvider>,
      { wrapper: Envoltorio },
    );
    expect(await screen.findByText(/mcp.habilitado está desligado/)).toBeTruthy();
    expect(screen.getByText("Mensagens, rede")).toBeTruthy();
    expect(screen.getByText("Fica de fora")).toBeTruthy();
    fireEvent.click(screen.getByText("Novo token"));
    fireEvent.click(screen.getByText("Criar token"));
    expect(screen.getByRole("alert").textContent).toBe("Dê um nome ao token.");
    fireEvent.change(screen.getByPlaceholderText(/Onde vai ser usado/), { target: { value: "Claude" } });
    fireEvent.change(screen.getByLabelText("Sua senha"), { target: { value: "senha-forte-123" } });
    fireEvent.click(screen.getByText("Criar token"));
    expect(await screen.findByText("kst_chave_de_teste")).toBeTruthy();
    expect(enviados).toEqual([{ nome: "Claude", tipo: "admin", dias: null, senha: "senha-forte-123", usuario: "admin" }]);
  });
});
