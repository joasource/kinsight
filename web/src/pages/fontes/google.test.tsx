// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Fonte } from "@/api/types";
import { DetalheGoogle } from "./google";

vi.mock("@/lib/auth", () => ({ useAuth: () => ({ podeEditar: true }) }));

const aparelho = {
  fonte_id: 3,
  email: "um@gmail.com",
  android_id: "123",
  modelo: "SM-X000",
  mesmo_aparelho: [{ fonte_id: 1, rotulo: "Celular 1", modelo: "Galaxy", imei: "35693803564380" }],
  citado: [],
  outras_contas: [],
};

const fonte = (parametros: Record<string, unknown>, acessos: number) =>
  ({
    id: 3,
    tipo: "google_telematico",
    tamanho: 1000,
    sha256: null,
    parametros: { email: "um@gmail.com", gaia: "111", ...parametros },
    google: {
      arquivos: 2,
      iguais_pdf: 2,
      divergentes: 0,
      pendentes: 0,
      externos: 2,
      compartilhados: 1,
      tamanho_conta: 500,
      cadastro: 1,
      acessos,
      aparelhos: [aparelho],
      consultas: [],
    },
  }) as unknown as Fonte;

const lidos = {
  dados_lidos: { recusados: [] },
  gmail: {},
  conta: { nome: "Fulano Sintético", criacao: "2019-03-04T05:06:07Z", ultimos_logins: ["2025-08-07T10:00:00Z", "2025-08-06T09:00:00Z"] },
  aparelhos: [{ android_id: "123", modelo: "SM-X000", imeis: ["356938035643809"] }],
  localizacao: { ligada: false, apagada_em: "2025-06-01T12:30:00Z" },
};

const acesso = {
  id: 1,
  fonte_id: 3,
  conta: "um@gmail.com",
  ts_utc: "2025-08-24T21:24:09Z",
  ts_local: "2025-08-24 18:24:09",
  tipo: "falha",
  tipo_original: "Failed Login",
  ip: "203.0.113.9",
  imeis: [],
};

// o telefone de recuperação da conta é o do titular de um UFDR e também recupera outra conta do caso
const noCaso = {
  tipo: "telefone",
  valor: "+5527900000001",
  valor_norm: "552700000001",
  exibir: "(27) 0000-0001",
  papel: "sms_recuperacao",
  itens: 2,
  ligacoes: [
    { tipo: "conta", rotulo: "conta do aparelho em Celular do titular", fonte_id: 1, conversa_id: null, entidade_id: null },
    { tipo: "google", rotulo: "telefone de recuperação da conta Google outra@exemplo.com", fonte_id: 4, conversa_id: null, entidade_id: null },
  ],
  ligacoes_total: 2,
};

const chamadas: { url: string; corpo: unknown }[] = [];

beforeEach(() => {
  chamadas.length = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      chamadas.push({ url: String(url), corpo: init?.body ? JSON.parse(String(init.body)) : null });
      const u = String(url);
      const corpo = u.includes("ips-comuns")
        ? { aviso: "sem porta", itens: [] }
        : u.includes("/google/no-caso")
          ? { contas: [{ fonte_id: 3, itens: [noCaso] }] }
          : u.includes("/google/acessos")
            ? { total: 1, itens: [acesso], fontes: [{ id: 3, email: "um@gmail.com", acessos: 1 }], aparelhos: [], aviso: "sem porta lógica" }
            : { id: 9 };
      return new Response(JSON.stringify(corpo), { status: 200, headers: { "content-type": "application/json" } });
    }),
  );
});
afterEach(cleanup);

const montar = (f: Fonte) =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <DetalheGoogle f={f} />
      </MemoryRouter>
    </QueryClientProvider>,
  );

describe("DetalheGoogle", () => {
  it("mostra conta, aparelhos com o aviso de mesmo aparelho e abre os acessos com filtros", async () => {
    montar(fonte(lidos, 1));
    expect(screen.getByText("Fulano Sintético")).toBeTruthy();
    expect(screen.getByText(/2 zips externos, compartilhados com outras contas/)).toBeTruthy();
    expect(screen.getByText(/desta conta:/)).toBeTruthy();
    expect(screen.getByText(/inclui 1 de cadastro/)).toBeTruthy();
    expect(screen.getByText(/Mesmo aparelho \(IMEI\) da fonte #1/)).toBeTruthy();
    expect(screen.getByText(/apagada em/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Ler dados" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Acessos (1)" }));
    expect(await screen.findByText("sem porta lógica")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Tipo"), { target: { value: "falha" } });
    await waitFor(() => expect(chamadas.some((c) => c.url.includes("tipo=falha") && c.url.includes("fonte=3"))).toBe(true));
    expect(screen.getByRole("link", { name: "Exportar planilha" }).getAttribute("href")).toContain("/api/google/acessos.xlsx?");
    fireEvent.click(screen.getByRole("button", { name: "IPs em comum" }));
    expect(await screen.findByText("Nenhum IP usado por mais de uma conta do caso.")).toBeTruthy();
  });

  it("mostra no caso o telefone de recuperação que bate com o UFDR e com outra conta", async () => {
    montar(fonte(lidos, 1));
    expect(await screen.findByText("+5527900000001")).toBeTruthy();
    expect(screen.getByText("conta do aparelho em Celular do titular")).toBeTruthy();
    expect(screen.getByText("telefone de recuperação da conta Google outra@exemplo.com")).toBeTruthy();
    expect(screen.getByText("citado em 2 itens").closest("a")?.getAttribute("href")).toContain("identificador=telefone%3A552700000001");
  });

  it("fonte ainda não lida oferece Ler dados", async () => {
    montar(fonte({}, 0));
    fireEvent.click(screen.getByRole("button", { name: "Ler dados" }));
    await waitFor(() => expect(chamadas.length).toBe(1));
    expect(chamadas[0].corpo).toEqual({ operacao: "ler_dados_google", parametros: { fonte_id: 3 } });
  });

  it("mostra a linha do Gmail e o tipo Ação no Gmail com atalho para o e-mail", async () => {
    const f = fonte(lidos, 1);
    f.google!.acoes_email = 2;
    f.google!.gmail = {
      emails: 12,
      enviados: 3,
      lixeira: 1,
      apagados: 4,
      anexos: 5,
      acoes_ip: 2,
      inicio: "2025-01-02T10:00:00Z",
      fim: "2025-03-04T10:00:00Z",
      sem_informacao: true,
      repetidos: 0,
      alterados: 0,
    };
    montar(f);
    expect(screen.getByText("12 e-mails")).toBeTruthy();
    expect(screen.getByText(/4 apagados definitivamente/)).toBeTruthy();
    expect(screen.getByText(/Sem MessageInformation/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Acessos (1 + 2 no Gmail)" }));
    fireEvent.change(await screen.findByLabelText("Tipo"), { target: { value: "email" } });
    await waitFor(() => expect(chamadas.some((c) => c.url.includes("tipo=email"))).toBe(true));
  });
});

describe("Google Fotos no cartão", () => {
  it("resume as mídias, avisa o recorte por data de envio e a exclusão em massa", () => {
    const f = fonte(lidos, 0);
    f.google!.fotos = {
      conversa_id: 5,
      midias: 10,
      fotos: 8,
      videos: 2,
      videos_live: 1,
      excluidas: 1,
      sem_ficha: 0,
      com_local: 3,
      com_ip_envio: 9,
      com_lugar_reconhecido: 2,
      captura_inicio: null,
      captura_fim: null,
      envio_inicio: null,
      envio_fim: null,
      cadastro: { fotos: 100, videos: 7 },
      aparelhos: [],
      exclusoes: { registros: 1200, sem_data: 0, por_dia: { "2025-01-02": 1200 }, massa: [{ dia: "2025-01-02", quantas: 1200 }] },
      incompleto: true,
    };
    montar(f);
    expect(screen.getByRole("link", { name: "10 mídias" }).getAttribute("href")).toBe("/conversas/5");
    expect(screen.getByText(/pela data de envio ao Google/).textContent).toContain("100 fotos e 7 vídeos");
    expect(screen.getByText(/Exclusão em massa/)).toBeTruthy();
    expect(screen.getByText(/Lidas sem alguma das partes/)).toBeTruthy();
    expect(screen.getByRole("button", { name: /Acessos/ })).toBeTruthy();
  });

  it("fonte cadastral: últimos acessos só com a data, pedidos da conta e sem Ler dados do Gmail", () => {
    const f = fonte({ ...lidos, gmail: undefined, modalidade: "cadastral" }, 0);
    f.google!.consultas = [
      {
        oficio: "OF-001/2026",
        tipo: "imei",
        valor: "351111110000017",
        android_id: "123",
        caminho: [
          ["351111110000017", "IMEI"],
          ["123", "Android ID"],
        ],
        resultado: "sem_registros",
      },
    ];
    montar(f);
    expect(screen.getByText("Últimos acessos")).toBeTruthy();
    expect(screen.getByText(/o retorno cadastral não traz o IP/)).toBeTruthy();
    expect(screen.getByText("Pedidos que chegaram a esta conta")).toBeTruthy();
    expect(screen.getByText("IMEI 351111110000017 → Android ID 123")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Ler dados" })).toBeNull(); // cadastral não tem Gmail por ler
  });
});
