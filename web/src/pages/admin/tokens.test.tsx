// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { PainelTokens, TokenAcesso } from "@/api/types";
import { ToastProvider } from "@/components/ui";
import { Envoltorio, resposta } from "@/test/util";
import { celula, TokensTab } from "./tokens";

vi.mock("@/lib/auth", () => ({ useAuth: () => ({ user: { id: 1, login: "admin", papel: "admin" } }) }));
const modo = vi.hoisted(() => ({ ativo: false }));
vi.mock("@/components/ModoAdmin", () => ({
  useModoAdmin: () => ({ ativo: modo.ativo, estado: { motivo: "limpeza" }, executar: (fn: (forcar: boolean) => Promise<unknown>) => fn(false) }),
}));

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

afterEach(() => {
  cleanup();
  modo.ativo = false;
  vi.unstubAllGlobals();
});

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

  it("o guia abre pelo link, troca de programa e usa SUA_CHAVE", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => resposta(url.split("?")[0] === "/api/tokens" ? PAINEL : [])),
    );
    render(
      <ToastProvider>
        <TokensTab />
      </ToastProvider>,
      { wrapper: Envoltorio },
    );
    fireEvent.click(await screen.findByText("Como ligar no Claude e no agy"));
    expect(screen.getByText(/claude mcp add -s user .*SUA_CHAVE/)).toBeTruthy();
    fireEvent.click(screen.getByText("agy"));
    expect(screen.getByText("agy mcp remove kinsight")).toBeTruthy();
  });

  it("apagar só aparece no modo administrador e envia o motivo", async () => {
    const enviados: [string, unknown][] = [];
    const painel = { ...PAINEL, tokens: [{ ...TOKEN, estado: "revogado" as const }] };
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        const caminho = url.split("?")[0];
        if (init?.method === "POST") {
          enviados.push([caminho, JSON.parse(init.body as string)]);
          return resposta({ apagados: 1, registros: 0 });
        }
        return resposta(caminho === "/api/tokens" ? painel : caminho === "/api/tokens/uso/total" ? { registros: 3 } : []);
      }),
    );
    const tela = () => (
      <ToastProvider>
        <TokensTab />
      </ToastProvider>
    );
    render(tela(), { wrapper: Envoltorio });
    await screen.findByText("Não volta a funcionar");
    expect(screen.queryByText("Apagar")).toBeNull();
    expect(screen.queryByText("Apagar todos os revogados e expirados")).toBeNull();
    cleanup();

    modo.ativo = true;
    render(tela(), { wrapper: Envoltorio });
    fireEvent.click(await screen.findByText("Apagar"));
    expect(await screen.findByText(/3 registros/)).toBeTruthy();
    expect(screen.getByText(/não dá para desfazer/)).toBeTruthy();
    fireEvent.click(screen.getByText("Apagar de vez"));
    await waitFor(() => expect(enviados).toEqual([["/api/tokens/2/apagar", { motivo: "limpeza", sem_rastro: false }]]));
  });
});
