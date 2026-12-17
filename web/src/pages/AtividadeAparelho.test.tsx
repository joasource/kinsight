// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { Envoltorio, resposta } from "@/test/util";
import AtividadeAparelho from "./AtividadeAparelho";

vi.mock("@/lib/auth", () => ({ useAuth: () => ({ podeEditar: true, admin: false, user: { nome: "teste" } }) }));

const MAPA = Array.from({ length: 7 }, (_, d) => Array.from({ length: 24 }, (_, h) => (d === 0 && h === 7 ? 3 : 0)));
const PAINEL = (vazio: boolean, lido = true) => ({
  fontes: [{ id: 2, nome: "aparelho.ufdr", n: vazio ? 0 : 13, lido_em: lido ? "2024-05-08T10:00:00Z" : null }],
  resumo: {
    aberturas: vazio ? 0 : 5,
    energia: 2,
    notificacoes: 1,
    conexoes: 1,
    janelas_rede: 2,
    redes_wifi: 1,
    eventos: 1,
    inicio: "2024-05-06",
    fim: "2024-05-07",
    ultimo_desligamento: "2024-05-06",
  },
  mapa: MAPA,
  apps: [
    { app: "com.exemplo.chat", aberturas: 4, bytes_rx: 1000, bytes_tx: 200 },
    { app: "com.exemplo.mapa", aberturas: 1, bytes_rx: 50, bytes_tx: 5 },
  ],
  rede: [{ app: "com.exemplo.mapa", rede: "Movel", modo: "Background", roaming: true, janelas: 1, bytes_rx: 50, bytes_tx: 5 }],
  redes_wifi: [{ rede: "RedeCasa", seguranca: "WPA_PSK" }],
  lacunas: [{ inicio: "2024-05-06 20:00:00", fim: "2024-05-07 20:30:00", horas: 24.5, apos_desligamento: true, janelas_rede: 0 }],
});
const EVENTO = (id: number, tipo: string, texto: string) => ({
  id,
  fonte_id: 2,
  tipo,
  app: "com.exemplo.chat",
  origem: "Digital Wellbeing",
  acao: null,
  texto,
  ts_utc: "2024-05-06T10:00:00Z",
  dia: "2024-05-06",
  hora: "07:00:00",
});

function montar(url = "/atividade-aparelho", { vazio = false, lido = true } = {}) {
  const chamadas: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (u: string | URL | Request) => {
      const href = String(u);
      chamadas.push(href);
      const [caminho, qs = ""] = href.split("?");
      const p = new URLSearchParams(qs);
      if (caminho === "/api/atividade-aparelho") return resposta(PAINEL(vazio, lido));
      if (caminho === "/api/atividade-aparelho/eventos") {
        const eventos = vazio
          ? []
          : p.get("grupo") === "energia"
            ? [EVENTO(9, "energia", "Device: Off")]
            : [EVENTO(1, "app", "BringToFocus"), EVENTO(9, "energia", "Device: Off")];
        return resposta({
          eventos,
          total: eventos.length,
          pagina: 0,
          limite: 200,
          grupos: vazio
            ? []
            : [
                { grupo: "energia", n: 1 },
                { grupo: "app", n: 1 },
              ],
        });
      }
      return resposta({ detail: `rota não prevista no teste: ${caminho}` }, 404);
    }),
  );
  render(
    <Envoltorio url={url}>
      <ToastProvider>
        <AtividadeAparelho />
      </ToastProvider>
    </Envoltorio>,
  );
  return chamadas;
}

afterEach(() => vi.unstubAllGlobals());

describe("Atividade do aparelho", () => {
  it("mostra resumo, avisos de leitura, linha do tempo, rede e lacunas", async () => {
    montar();
    expect(await screen.findByText("Aberturas de app")).toBeTruthy();
    expect(screen.getByText(/silêncio não prova que o aparelho estava parado/)).toBeTruthy();
    expect(await screen.findByText("BringToFocus")).toBeTruthy();
    expect(screen.getByText("roaming")).toBeTruthy();
    expect(screen.getByText(/Começa num desligamento/)).toBeTruthy();
    expect(screen.getByText(/4 aberturas/)).toBeTruthy();
  });

  it("o filtro de grupo e o de app vão para a URL e para a consulta", async () => {
    const chamadas = montar();
    fireEvent.click(await screen.findByRole("button", { name: /Ligar e desligar/ }));
    await waitFor(() => expect(chamadas.some((c) => c.includes("/eventos") && c.includes("grupo=energia"))).toBe(true));
    await waitFor(() => expect(screen.queryByText("BringToFocus")).toBeNull());
    fireEvent.click(screen.getByRole("button", { name: /exemplo.mapa/ }));
    await waitFor(() => expect(chamadas.some((c) => c.includes("app=com.exemplo.mapa"))).toBe(true));
  });

  it("sem registros, explica e oferece ler a fonte", async () => {
    const chamadas = montar("/atividade-aparelho", { vazio: true, lido: false });
    expect(await screen.findByText("Este caso não tem atividade do aparelho")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Ler a fonte #2" })).toBeTruthy();
    expect(chamadas.filter((c) => c.includes("/eventos")).length).toBeGreaterThan(0);
  });
});
