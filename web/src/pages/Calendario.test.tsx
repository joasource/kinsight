// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { Envoltorio, resposta } from "@/test/util";
import Calendario from "./Calendario";
import { diaExtenso, limitesDoMes, semanasDoMes, somarMeses } from "./calendario/dias";

vi.mock("@/lib/auth", () => ({ useAuth: () => ({ podeEditar: true, admin: false, user: { nome: "teste" } }) }));
vi.mock("@/components/AudioDrawer", () => ({ default: ({ id }: { id: number }) => <div data-testid="gaveta">item {id}</div> }));

const evento = (id: number, titulo: string, dia: string | null, extra = {}) => ({
  id,
  titulo,
  dia,
  hora: "20:00",
  fim_dia: null,
  fim_hora: "23:30",
  dia_inteiro: false,
  ts_utc: "2021-04-20T23:00:00Z",
  local: "Sala 3",
  descricao: "Pauta\nlinha 2",
  organizador: "Chefe",
  participantes: ["Ana"],
  repete: "FREQ=WEEKLY",
  repete_texto: "toda semana",
  excecao: false,
  meet: null,
  status: "CONFIRMED",
  apagado: false,
  calendario_id: 3,
  calendario: "Trabalho",
  conta: "a@x.com",
  origem: ["zip › ev.ics"],
  relevancia: null,
  relevancia_ia: null,
  marcadores: [],
  ...extra,
});
const REUNIAO = evento(1, "Reunião", "2021-04-20");
const FERIADO = evento(2, "Feriado", "2021-04-21", { dia_inteiro: true, hora: null, fim_hora: null, repete: null, repete_texto: null, local: null });
const SEM = evento(3, "Sem data", null, { hora: null, fim_hora: null });
const CALS = { calendarios: [{ id: 3, nome: "Trabalho", conta: "a@x.com", nota: null, n: 3 }], primeiro_dia: "2021-04-20", ultimo_dia: "2021-04-21" };

function montar(url = "/calendario", { vazio = false } = {}) {
  const chamadas: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (u: string | URL | Request) => {
      const href = String(u);
      chamadas.push(href);
      const [caminho, qs = ""] = href.split("?");
      const p = new URLSearchParams(qs);
      if (caminho === "/api/calendario/calendarios") return resposta(vazio ? { calendarios: [], primeiro_dia: null, ultimo_dia: null } : CALS);
      if (caminho === "/api/calendario/localizar") return resposta({ calendario: 3, dia: "2021-04-21", item: p.get("item") ? Number(p.get("item")) : null });
      if (caminho === "/api/calendario/eventos") {
        const todos = [REUNIAO, FERIADO, SEM];
        const itens = p.get("de") ? todos.filter((e) => e.dia && e.dia >= p.get("de")! && e.dia <= (p.get("ate") ?? "9999")) : todos;
        return resposta({ itens, total: itens.length, pagina: 0, limite: 200, marcadores: [] });
      }
      if (caminho === "/api/marcadores") return resposta({ marcadores: [], paleta: [] });
      return resposta({ detail: `rota não prevista no teste: ${caminho}` }, 404);
    }),
  );
  function Rota() {
    const l = useLocation();
    return <span data-testid="rota">{l.pathname + l.search}</span>;
  }
  render(
    <Envoltorio url={url}>
      <ToastProvider>
        <Calendario />
        <Rota />
      </ToastProvider>
    </Envoltorio>,
  );
  return chamadas;
}

afterEach(() => vi.unstubAllGlobals());

describe("dias do calendário (em UTC, sem fuso do navegador)", () => {
  it("monta o mês de domingo a sábado", () => {
    expect(limitesDoMes("2021-02")).toEqual({ de: "2021-02-01", ate: "2021-02-28" });
    expect(limitesDoMes("2024-02").ate).toBe("2024-02-29");
    const s = semanasDoMes("2021-04"); // 1º de abril de 2021 foi quinta-feira
    expect(s[0].slice(0, 5)).toEqual([null, null, null, null, "2021-04-01"]);
    expect(s.flat().filter(Boolean)).toHaveLength(30);
    expect(s.every((x) => x.length === 7)).toBe(true);
    expect(somarMeses("2021-12", 1)).toBe("2022-01");
    expect(somarMeses("2021-01", -1)).toBe("2020-12");
    expect(diaExtenso("2021-04-20")).toBe("ter, 20 de abril de 2021");
  });
});

describe("Calendário", () => {
  it("lista agrupada por dia, o dia inteiro marcado e os sem data no fim", async () => {
    montar();
    expect(await screen.findByText("Reunião")).toBeTruthy();
    const dias = [...document.querySelectorAll("h3[data-dia]")].map((h) => h.textContent);
    expect(dias).toEqual(["ter, 20 de abril de 2021", "qua, 21 de abril de 2021", "Sem data"]);
    expect(screen.getByText("dia inteiro")).toBeTruthy();
    expect(screen.getByText("20:00")).toBeTruthy();
    expect(screen.getByTestId("calendario-contagem").textContent).toContain("3 eventos");
  });

  it("abrir um evento mostra quando, local, participantes, descrição e a repetição descrita", async () => {
    montar();
    fireEvent.click(await screen.findByText("Reunião"));
    expect(await screen.findByTestId("evento-descricao")).toBeTruthy();
    expect(screen.getByTestId("evento-quando").textContent).toBe("ter, 20 de abril de 2021, 20:00–23:30");
    expect(within(screen.getByLabelText("Evento aberto")).getByText("Sala 3")).toBeTruthy();
    expect(screen.getByText("Ana")).toBeTruthy();
    expect(screen.getByText("toda semana")).toBeTruthy();
    expect(screen.getByTestId("rota").textContent).toContain("item=1");
    expect(screen.getByText(/item #1/)).toBeTruthy();
    expect(screen.getByRole("link", { name: /Abrir na Análise/ }).getAttribute("href")).toBe("/analise?conteudo=calendario&audio=1");
    fireEvent.click(screen.getByRole("button", { name: /Informações do item/ }));
    expect((await screen.findByTestId("gaveta")).textContent).toBe("item 1");
  });

  it("o evento de dia inteiro diz 'dia inteiro' e não mostra hora", async () => {
    montar();
    fireEvent.click(await screen.findByText("Feriado"));
    await waitFor(() => expect(screen.getByTestId("evento-quando").textContent).toBe("qua, 21 de abril de 2021 (dia inteiro)"));
  });

  it("o mês mostra os eventos no dia e clicar no dia filtra a lista", async () => {
    const chamadas = montar("/calendario?visao=mes&mes=2021-04");
    const grade = await screen.findByTestId("calendario-mes");
    const celula = await waitFor(() => {
      const c = grade.querySelector('[data-dia="2021-04-20"]') as HTMLElement;
      expect(within(c).getByText(/Reunião/)).toBeTruthy();
      return c;
    });
    expect(chamadas.some((c) => c.includes("de=2021-04-01") && c.includes("ate=2021-04-30"))).toBe(true);
    fireEvent.click(celula);
    await waitFor(() => expect(screen.getByTestId("rota").textContent).toContain("de=2021-04-20&ate=2021-04-20"));
    expect(screen.getByTestId("rota").textContent).not.toContain("visao=mes");
    fireEvent.click(screen.getByRole("button", { name: /Mês/ }));
    fireEvent.click(await screen.findByLabelText("Próximo mês"));
    await waitFor(() => expect(screen.getByTestId("rota").textContent).toContain("mes=2021-05"));
  });

  it("link de item de acervo: o servidor diz o calendário e o dia, e a lista mostra esse dia", async () => {
    montar("/calendario?item=2");
    await waitFor(() => expect(screen.getByTestId("rota").textContent).toContain("de=2021-04-21&ate=2021-04-21"));
    expect(screen.getByTestId("rota").textContent).toContain("calendario=3");
    expect(await screen.findByTestId("evento-quando")).toBeTruthy();
  });

  it("caso sem calendário: estado vazio amigável", async () => {
    montar("/calendario", { vazio: true });
    expect(await screen.findByText("Este caso não tem eventos de calendário")).toBeTruthy();
  });
});
