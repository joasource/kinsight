// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ImportarGoogle } from "./Google";

const conta = (chave: string, email: string) => ({
  chave,
  email,
  gaia: chave,
  android_ids: [],
  arquivos: 2,
  tamanho: 2000,
  fonte_existente: null,
  entregas: [],
  produtos: [
    { produto: "Mail", rotulo: "Gmail", arquivos: 1, vazios: 0, duplicados: 0, tamanho: 2000 },
    { produto: "Keep", rotulo: "Keep (notas)", arquivos: 1, vazios: 1, duplicados: 0, tamanho: 600 },
  ],
});

const previa = {
  pasta: "/dados",
  valido: true,
  externos: 2,
  tamanho: 9000,
  contas: [conta("111", "um@gmail.com"), conta("222", "dois@gmail.com")],
  grupos: [
    { grupo: "fotos", rotulo: "Fotos", escolha: "agora", arquivos: 1, tamanho: 5000 },
    { grupo: "backup", rotulo: "Backup", escolha: "agora", arquivos: 1, tamanho: 100 },
    { grupo: "demais", rotulo: "Demais dados", escolha: "agora", arquivos: 2, tamanho: 3900 },
  ],
  estimativa_zips: 2,
  pdf: { nome: "Valores de Hash.pdf", total: 4, sem_hash: 0, nao_entregues: [] },
  ignorados: [],
  avisos: [],
  retornos: [],
  indicios: [],
  estimativa: { bytes_a_ler: 9000, vazao_bps: null, segundos: null, espaco_extra_bytes: 100 },
};

const oficio = {
  rotulo: "OF-001/2026 - Google 100000001",
  ref_interna: "100000001",
  data_carta: "2026-12-25",
  autos: "000/2026",
  carta: "Carta 100000001.pdf",
  anexo: "Anexo 100000001.pdf",
  hashes: 4,
  arquivos: 4,
  sem_hash: 0,
  nao_entregues: [],
  consultas: { imeis: 4, contas: 0, com_registros: 0, sem_registros: 4, nao_localizados: 2, ligadas: 0 },
};

let corpoPrevia: object = previa;
const chamadas: { url: string; corpo: unknown }[] = [];

beforeEach(() => {
  chamadas.length = 0;
  corpoPrevia = previa;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      chamadas.push({ url: String(url), corpo: init?.body ? JSON.parse(String(init.body)) : null });
      const corpo = String(url).includes("/operacoes/previa") ? corpoPrevia : { id: 7 };
      return new Response(JSON.stringify(corpo), { status: 200, headers: { "content-type": "application/json" } });
    }),
  );
});

describe("ImportarGoogle", () => {
  it("mostra as contas, marca o que veio vazio e inicia só as marcadas", async () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <ImportarGoogle rotulo="" />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    fireEvent.change(screen.getByPlaceholderText("/caminho/para/retorno-google"), { target: { value: "/dados" } });
    fireEvent.click(screen.getByRole("button", { name: "Ler o inventário" }));
    expect(await screen.findByText("um@gmail.com")).toBeTruthy();
    expect(screen.getAllByText("Keep (notas) · sem registros").length).toBe(2);
    fireEvent.click(screen.getAllByRole("checkbox")[1]); // desmarca a 2ª conta
    fireEvent.click(screen.getByRole("checkbox", { name: "Backup" }));
    await waitFor(() => expect((screen.getByRole("button", { name: /Iniciar/ }) as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(screen.getByRole("button", { name: /Iniciar importação \(1 conta\)/ }));
    await waitFor(() => expect(chamadas.some((c) => c.url.includes("/tarefas"))).toBe(true));
    const t = chamadas.find((c) => c.url.includes("/tarefas"))!.corpo as { operacao: string; parametros: Record<string, unknown> };
    expect(t.operacao).toBe("importar_google");
    expect(t.parametros).toMatchObject({ pasta: "/dados", contas: ["111"], fotos: "agora", backup: "depois", demais: "agora" });
  });

  const abrir = async () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <ImportarGoogle rotulo="" />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    fireEvent.change(screen.getByPlaceholderText("/caminho/para/retorno-google"), { target: { value: "/dados" } });
    fireEvent.click(screen.getByRole("button", { name: "Ler o inventário" }));
  };

  it("ofício só de IMEI: mostra o ofício e os indícios e inicia sem conta marcada", async () => {
    corpoPrevia = {
      ...previa,
      contas: [],
      grupos: previa.grupos.map((g) => ({ ...g, arquivos: 0, tamanho: 0 })),
      retornos: [oficio],
      indicios: ["O aparelho de Android ID 3000000000000000029 foi alcançado por 2 IMEIs (1, 2): provável aparelho com dois chips."],
    };
    await abrir();
    expect(await screen.findByText("OF-001/2026 - Google 100000001")).toBeTruthy();
    expect(screen.getByText("4 IMEIs pedidos")).toBeTruthy();
    expect(screen.getByText("2 não localizados pela Google")).toBeTruthy();
    expect(screen.getByTestId("indicios-previa").textContent).toContain("provável aparelho com dois chips");
    expect(screen.queryByText("Importar agora")).toBeNull(); // sem conta, não há o que escolher
    const iniciar = screen.getByRole("button", { name: /Iniciar importação \(1 ofício\)/ }) as HTMLButtonElement;
    expect(iniciar.disabled).toBe(false);
    fireEvent.click(iniciar);
    await waitFor(() => expect(chamadas.some((c) => c.url.includes("/tarefas"))).toBe(true));
    const t = chamadas.find((c) => c.url.includes("/tarefas"))!.corpo as { parametros: Record<string, unknown> };
    expect(t.parametros).toMatchObject({ pasta: "/dados", contas: [] });
  });

  it("pasta com ofícios e contas: desmarcar todas as contas não vira 'todas' (Iniciar fica desligado)", async () => {
    corpoPrevia = { ...previa, retornos: [oficio] };
    await abrir();
    await screen.findByText("um@gmail.com");
    for (const caixa of screen.getAllByRole("checkbox").slice(0, 2)) fireEvent.click(caixa);
    await waitFor(() => expect((screen.getByRole("button", { name: /Iniciar/ }) as HTMLButtonElement).disabled).toBe(true));
  });
});
