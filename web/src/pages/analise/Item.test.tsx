// @vitest-environment jsdom
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { AudioDetalhe, AudioItem, Momento } from "@/api/types";
import { Envoltorio } from "@/test/util";
import { nomeDoMomento, Relacionamentos } from "./Item";

const it_ = (id: number) =>
  ({ id, item_tipo: "texto", texto: `mensagem ${id}`, ts_local: "2026-01-01 10:00:00", tags: [], anexos: [], tambem_fontes: [] }) as unknown as AudioItem;

const detalhe = {
  ...it_(2),
  contexto_antes: [it_(1)],
  contexto_depois: [it_(3), it_(4)],
  ocorrencias: [],
  respondido_por: [],
  outras_fontes: [],
} as unknown as AudioDetalhe;

function montar() {
  const p = { onAbrir: vi.fn(), onMenu: vi.fn(), onOcorrencia: vi.fn(), onAnexo: vi.fn(), onMenuAnexo: vi.fn(), onMenuOcorrencia: vi.fn() };
  render(
    <Relacionamentos
      detalhe={detalhe}
      aba="contexto"
      vendo={2}
      termos={[]}
      ocorrencias={[]}
      ocorrenciaAtual={-1}
      parecidos={undefined}
      nomeFonte={String}
      {...p}
    />,
    { wrapper: Envoltorio },
  );
  return { ...p, lista: screen.getByRole("table") };
}

describe("teclado no painel de relacionamentos", () => {
  it("↓ ↑ End andam, Enter abre a linha do cursor, sem passar a tecla para a página", () => {
    const p = montar();
    p.lista.focus();
    fireEvent.keyDown(p.lista, { key: "ArrowDown" });
    fireEvent.keyDown(p.lista, { key: "ArrowDown" });
    const enter = fireEvent.keyDown(p.lista, { key: "Enter" });
    expect(p.onAbrir).toHaveBeenLastCalledWith(2);
    expect(enter).toBe(false); // preventDefault: o Enter da tabela (abrir mídia) não age
    fireEvent.keyDown(p.lista, { key: "End" });
    fireEvent.keyDown(p.lista, { key: "ArrowDown" });
    fireEvent.keyDown(p.lista, { key: "Enter" });
    expect(p.onAbrir).toHaveBeenLastCalledWith(4);
    fireEvent.keyDown(p.lista, { key: "k" });
    fireEvent.keyDown(p.lista, { key: "Enter" });
    expect(p.onAbrir).toHaveBeenLastCalledWith(3);
  });

  it("Shift+F10 abre o menu da linha com a lista da aba; clique põe o cursor; Esc solta o foco", () => {
    const p = montar();
    fireEvent.click(screen.getByText("mensagem 3"));
    expect(p.onAbrir).toHaveBeenCalledWith(3);
    p.lista.focus();
    fireEvent.keyDown(p.lista, { key: "F10", shiftKey: true });
    expect(p.onMenu).toHaveBeenCalledTimes(1);
    const [, item, lista] = p.onMenu.mock.calls[0];
    expect(item.id).toBe(3);
    expect(lista.map((i: AudioItem) => i.id)).toEqual([1, 2, 3, 4]);
    fireEvent.keyDown(p.lista, { key: "Escape" });
    expect(document.activeElement).not.toBe(p.lista);
  });
});

describe("no mesmo momento", () => {
  const item = (id: number, conversa: number, delta: number, extra = {}) => ({
    ...it_(id),
    conversa_id: conversa,
    fonte_id: conversa,
    delta,
    horario_aproximado: false,
    ...extra,
  });
  const dados = {
    centro_id: 2,
    centro_ts: 1,
    centro_local: "2026-01-01 10:00:00",
    centro_aproximado: false,
    de_local: "2026-01-01 09:45:00",
    ate_local: "2026-01-01 10:15:00",
    antes: 15,
    depois: 15,
    aproximados: false,
    total: 3,
    cortado: false,
    resumo: { itens: 3, fontes: 2, conversas: 2, ligacoes: 0, apagados: 1 },
    itens: [item(1, 7, -40), item(2, 7, 0), item(9, 8, 180, { deleted: true, horario_aproximado: true })],
  } as unknown as Momento;

  it("lista o intervalo com a distância, a fonte e o resumo; trocar o intervalo chama de volta", () => {
    const onMinutos = vi.fn();
    const onAbrir = vi.fn();
    const onMarcar = vi.fn();
    render(
      <Relacionamentos
        detalhe={detalhe}
        aba="momento"
        vendo={2}
        termos={[]}
        ocorrencias={[]}
        ocorrenciaAtual={-1}
        parecidos={undefined}
        momento={{ dados, minutos: 15, aproximados: false, onMinutos, onAproximados: vi.fn(), onMarcar }}
        nomeFonte={(id) => `Fonte ${id}`}
        onAbrir={onAbrir}
        onMenu={vi.fn()}
        onOcorrencia={vi.fn()}
        onAnexo={vi.fn()}
        onMenuAnexo={vi.fn()}
        onMenuOcorrencia={vi.fn()}
      />,
      { wrapper: Envoltorio },
    );
    expect(screen.getByText(/2 em volta · 2 fontes · 2 conversas · 1 apagado/)).toBeTruthy();
    expect(screen.getByText("−40 s")).toBeTruthy();
    expect(screen.getByText("+3 min")).toBeTruthy();
    expect(screen.getByText("Fonte 8")).toBeTruthy();
    expect(screen.getByTitle("Horário do arquivo, não da mensagem")).toBeTruthy();
    fireEvent.click(screen.getByText("±30 min"));
    expect(onMinutos).toHaveBeenCalledWith(30);
    fireEvent.click(screen.getByText("mensagem 9"));
    expect(onAbrir).toHaveBeenCalledWith(9);
    fireEvent.click(screen.getByText("Marcar o intervalo…"));
    expect((screen.getByLabelText("Nome do marcador") as HTMLInputElement).value).toBe("momento 01/01/2026 10h00");
    fireEvent.click(screen.getByText("Pôr em 3"));
    expect(onMarcar).toHaveBeenCalledWith("momento 01/01/2026 10h00", [1, 2, 9]);
  });

  it("item sozinho no intervalo mostra os últimos acessos do cadastro da conta Google, sem IP", () => {
    const so = {
      ...dados,
      total: 1,
      resumo: { itens: 1, fontes: 1, conversas: 1, ligacoes: 0, apagados: 0 },
      itens: [item(2, 7, 0)],
      acessos: [],
      total_acessos: 0,
      logins_google: [{ fonte_id: 3, conta: "fulano@exemplo.com", ts_utc: "2026-01-01T13:05:00Z", ts_local: "2026-01-01 10:05:00" }],
    } as unknown as Momento;
    render(
      <Relacionamentos
        detalhe={detalhe}
        aba="momento"
        vendo={2}
        termos={[]}
        ocorrencias={[]}
        ocorrenciaAtual={-1}
        parecidos={undefined}
        momento={{ dados: so, minutos: 15, aproximados: false, onMinutos: vi.fn(), onAproximados: vi.fn() }}
        nomeFonte={(id) => `Fonte ${id}`}
        onAbrir={vi.fn()}
        onMenu={vi.fn()}
        onOcorrencia={vi.fn()}
        onAnexo={vi.fn()}
        onMenuAnexo={vi.fn()}
        onMenuOcorrencia={vi.fn()}
      />,
      { wrapper: Envoltorio },
    );
    expect(screen.getByText(/Acessos às contas Google informados no cadastro \(1\)/)).toBeTruthy();
    expect(screen.getByText("fulano@exemplo.com · sem IP")).toBeTruthy();
    expect(screen.getByText("01/01/2026 10:05")).toBeTruthy();
  });

  it("nome sugerido do marcador", () => {
    expect(nomeDoMomento("2024-03-12 14:02:33")).toBe("momento 12/03/2024 14h02");
    expect(nomeDoMomento(null)).toBe("momento");
  });
});
