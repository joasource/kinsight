// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ImportarApple } from "./Apple";

const previa = {
  pasta: "/dados",
  valido: true,
  zips: 3,
  membros: 12,
  tamanho: 3000,
  ignorados: [],
  avisos: [],
  estimativa: { bytes_a_ler: 3000, vazao_bps: 1_000_000, segundos: 3, espaco_extra_bytes: 0 },
  alvos: [1, 2].map((n) => ({
    alvo: `123456${n}`,
    conta: { apple_id: `conta${n}@icloud.com`, ds_id: null, nome: null, tipo: null, situacao: null, fuso: null, pais: null, telefones: [] },
    zips: 1,
    membros: 6,
    tamanho: 1500,
    avisos: [],
    fonte_existente: null,
    grupos: [
      { grupo: "fotos", rotulo: "Fotos e vídeos", escolha: "agora", zips: 0, tamanho: 0, segundos: null, pendente: false },
      { grupo: "backup", rotulo: "Backup do aparelho", escolha: "agora", zips: 1, tamanho: 1500, segundos: 2, pendente: false },
      { grupo: "demais", rotulo: "Demais dados", escolha: "agora", zips: 2, tamanho: 500, segundos: 1, pendente: true },
    ],
    backup:
      n === 1
        ? {
            zip_manifesto: "1234561-BACKUP-9.zip",
            fichas: 1000,
            midias: 400,
            audios: 300,
            imagens: 50,
            figurinhas: 30,
            videos: 10,
            documentos_whatsapp: 10,
            conversas: 12,
            bytes_midia: 5000,
            miniaturas_sem_midia: 90,
            ja_no_drive_por_caminho: 250,
            documentos_usuario: 7,
            perfil: 20,
            status_miniaturas: 5,
            apps: 40,
          }
        : null,
    categorias: [{ categoria: "BACKUP", rotulo: "Backup do iCloud", zips: 1, membros: 6, tamanho: 1500, extensoes: [{ extensao: ".jpg", n: 6 }] }],
  })),
};

const chamadas: { url: string; corpo: unknown }[] = [];

beforeEach(() => {
  chamadas.length = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      chamadas.push({ url: String(url), corpo: init?.body ? JSON.parse(String(init.body)) : null });
      const corpo = String(url).includes("/operacoes/previa") ? previa : { id: 7 };
      return new Response(JSON.stringify(corpo), { status: 200, headers: { "content-type": "application/json" } });
    }),
  );
});

function montar() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <ImportarApple rotulo="Apreensão 1" />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("ImportarApple", () => {
  it("mostra o inventário por alvo e inicia só os alvos marcados", async () => {
    montar();
    fireEvent.change(screen.getByPlaceholderText("/caminho/para/Dados_Index"), { target: { value: "/dados" } });
    fireEvent.click(screen.getByRole("button", { name: "Ler o inventário" }));
    expect(await screen.findByText(/conta1@icloud.com/)).toBeTruthy();
    expect(screen.getAllByText("Backup do iCloud").length).toBe(2);
    fireEvent.click(screen.getAllByRole("checkbox")[1]); // desmarca o 2º alvo
    fireEvent.click(screen.getByRole("button", { name: /Iniciar importação \(1 alvo\)/ }));
    await waitFor(() => expect(chamadas.some((c) => c.url.includes("/tarefas"))).toBe(true));
    const t = chamadas.find((c) => c.url.includes("/tarefas"))!.corpo as { operacao: string; parametros: Record<string, unknown> };
    expect(t.operacao).toBe("importar_apple");
    expect(t.parametros).toMatchObject({ pasta: "/dados", alvos: ["1234561"], rotulo: "Apreensão 1" });
  });

  it("escolhe importar depois: refaz a prévia e manda a escolha", async () => {
    montar();
    fireEvent.change(screen.getByPlaceholderText("/caminho/para/Dados_Index"), { target: { value: "/dados" } });
    fireEvent.click(screen.getByRole("button", { name: "Ler o inventário" }));
    await screen.findByText(/conta1@icloud.com/);
    expect(screen.getByText(/nenhum zip nesta pasta/)).toBeTruthy();
    fireEvent.click(screen.getByRole("checkbox", { name: "Backup do aparelho" })); // desmarca: depois
    await waitFor(() => expect(chamadas.filter((c) => c.url.includes("/operacoes/previa")).length).toBe(2));
    fireEvent.click(screen.getByRole("button", { name: /Iniciar importação/ }));
    await waitFor(() => expect(chamadas.some((c) => c.url.includes("/tarefas"))).toBe(true));
    const t = chamadas.find((c) => c.url.includes("/tarefas"))!.corpo as { parametros: Record<string, unknown> };
    expect(t.parametros).toMatchObject({ fotos: "agora", backup: "depois", demais: "agora" });
    expect(t.parametros).not.toHaveProperty("itens");
  });

  it("o backup leva os Demais dados junto, e sem nenhuma caixa não inicia", async () => {
    montar();
    fireEvent.change(screen.getByPlaceholderText("/caminho/para/Dados_Index"), { target: { value: "/dados" } });
    fireEvent.click(screen.getByRole("button", { name: "Ler o inventário" }));
    await screen.findByText(/conta1@icloud.com/);
    const caixa = (nome: string) => screen.getByRole("checkbox", { name: nome }) as HTMLInputElement;
    fireEvent.click(caixa("Demais dados")); // desmarcar os demais tira o backup junto
    expect([caixa("Backup do aparelho").checked, caixa("Demais dados").checked]).toEqual([false, false]);
    fireEvent.click(caixa("Fotos e vídeos"));
    expect(screen.getByText("Marque ao menos um.")).toBeTruthy();
    expect((screen.getByRole("button", { name: /Iniciar importação/ }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(caixa("Backup do aparelho")); // marcar o backup traz os demais
    expect(caixa("Demais dados").checked).toBe(true);
  });

  it("mostra a prévia do backup pelo manifesto e manda os interruptores do backup (miniaturas desligadas por padrão)", async () => {
    montar();
    fireEvent.change(screen.getByPlaceholderText("/caminho/para/Dados_Index"), { target: { value: "/dados" } });
    fireEvent.click(screen.getByRole("button", { name: "Ler o inventário" }));
    const bloco = await screen.findByTestId("previa-backup");
    expect(bloco.textContent).toMatch(/1\.000 arquivos com caminho e data/);
    expect(bloco.textContent).toMatch(/Ao menos 250 já estão no Drive/);
    fireEvent.click(screen.getByLabelText(/Documentos do usuário/)); // desliga os documentos
    fireEvent.click(screen.getByRole("button", { name: /Iniciar importação/ }));
    await waitFor(() => expect(chamadas.some((c) => c.url.includes("/tarefas"))).toBe(true));
    const t = chamadas.find((c) => c.url.includes("/tarefas"))!.corpo as { parametros: Record<string, unknown> };
    expect(t.parametros).toMatchObject({ fotos: "agora", backup: "agora", backup_documentos: false, backup_miniaturas: false });
  });
});
