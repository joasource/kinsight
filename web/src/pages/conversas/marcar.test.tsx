// @vitest-environment jsdom
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AudioItem } from "@/api/types";
import { ToastProvider } from "@/components/ui";
import { Envoltorio, fetchFalso } from "@/test/util";
import { BarraMarcar, FiltroMarcador, SEM_MARCADOR, useMarcacao } from "./marcar";

// Marcadores em Conversas: seleção com Ctrl/Shift, teclas dos marcadores, marcas vindas de /marcadores/marcas e o filtro.
const aplicar = vi.hoisted(() => vi.fn());
vi.mock("@/components/Marcadores", async (orig) => ({
  ...(await orig<typeof import("@/components/Marcadores")>()),
  useAplicarMarcadores: () => ({ aplicar, pendente: false }),
}));

const MARCADORES = {
  marcadores: [
    { nome: "pix", tecla: "5", cor: "#B4B4F0", comentario: null, n: 2 },
    { nome: "revisar", tecla: null, cor: "#F27935", comentario: null, n: 1 },
  ],
  paleta: [],
};
const item = (id: number, tags: string[] = []) => ({ id, tags }) as unknown as AudioItem;
const ITENS = [item(1, ["pix"]), item(2), item(3, ["pix"]), item(4), item(5)];

function Mesa({ podeEditar = true, itens = ITENS, destacado = null }: { podeEditar?: boolean; itens?: AudioItem[]; destacado?: number | null }) {
  const m = useMarcacao({ id: "7", destacado, podeEditar });
  m.ordem.current = itens;
  return (
    <div>
      {itens.map((a) => (
        <div key={a.id} data-item={a.id} data-sel={m.sel.has(a.id)} data-tags={m.tagsDe(a).join(",")} onClick={(e) => m.clique(e, a.id)}>
          {a.id}
        </div>
      ))}
      <output data-testid="alvo">{m.alvo.join(",")}</output>
      <BarraMarcar alvo={m.alvo} selecionadas={m.sel.size} onLimpar={m.limpar} />
      <FiltroMarcador valor={null} onChange={() => undefined} audios={itens} tagsDe={m.tagsDe} />
    </div>
  );
}
const montar = (p: Parameters<typeof Mesa>[0] = {}) =>
  render(
    <Envoltorio>
      <ToastProvider>
        <Mesa {...p} />
      </ToastProvider>
    </Envoltorio>,
  );
const linha = (id: number) => document.querySelector<HTMLElement>(`[data-item="${id}"]`)!;
const marcadas = () => [...document.querySelectorAll<HTMLElement>('[data-sel="true"]')].map((e) => Number(e.dataset.item));
const tecla = (n: string, extra: KeyboardEventInit = {}) => fireEvent.keyDown(document.body, { key: n, code: `Digit${n}`, ...extra });

beforeEach(() => {
  aplicar.mockClear();
  localStorage.clear();
  fetchFalso({
    "/api/marcadores": MARCADORES,
    "/api/marcadores/marcas": { marcadores: MARCADORES.marcadores, marcas: { "1": ["pix"], "3": ["pix", "revisar"] } },
  });
});
afterEach(() => vi.unstubAllGlobals());

describe("Conversas: marcadores", () => {
  it("Ctrl+clique alterna uma mensagem, Shift+clique pega o intervalo e o clique simples não seleciona", async () => {
    montar();
    await screen.findByText("pix (2)", { exact: false });
    fireEvent.click(linha(2));
    expect(marcadas()).toEqual([]);
    fireEvent.click(linha(2), { ctrlKey: true });
    expect(marcadas()).toEqual([2]);
    fireEvent.click(linha(4), { shiftKey: true });
    expect(marcadas()).toEqual([2, 3, 4]);
    fireEvent.click(linha(3), { ctrlKey: true });
    expect(marcadas()).toEqual([2, 4]);
    expect(screen.getByText("2 selecionadas")).toBeInTheDocument();
  });

  it("a tecla do marcador põe nas selecionadas (ou na aberta); Shift tira", async () => {
    montar({ destacado: 5 });
    await screen.findByText("pix (2)", { exact: false });
    tecla("5");
    expect(aplicar).toHaveBeenLastCalledWith([5], ["pix"], false); // sem seleção: a mensagem aberta
    fireEvent.click(linha(1), { ctrlKey: true });
    fireEvent.click(linha(2), { ctrlKey: true });
    tecla("5", { shiftKey: true });
    expect(aplicar).toHaveBeenLastCalledWith([1, 2], ["pix"], true);
  });

  it("sem mensagem aberta nem selecionada avisa o que fazer", async () => {
    montar();
    await screen.findByText("pix (2)", { exact: false });
    tecla("5");
    expect(await screen.findByText(/Abra ou selecione mensagens para pôr “pix”/)).toBeInTheDocument();
    expect(aplicar).not.toHaveBeenCalled();
  });

  it("quem só lê não seleciona nem marca", async () => {
    montar({ podeEditar: false, destacado: 5 });
    await screen.findByText("pix (2)", { exact: false });
    fireEvent.click(linha(2), { ctrlKey: true });
    tecla("5");
    expect(marcadas()).toEqual([]);
    expect(aplicar).not.toHaveBeenCalled();
  });

  it("as marcas da consulta valem mais que as que vieram com a conversa", async () => {
    montar();
    expect(linha(3).dataset.tags).toBe("pix"); // enquanto a consulta não responde
    await waitFor(() => expect(linha(3).dataset.tags).toBe("pix,revisar"));
    expect(linha(1).dataset.tags).toBe("pix");
    expect(linha(2).dataset.tags).toBe("");
  });

  it("voltar para a aba lê as marcas de novo", async () => {
    const f = fetchFalso({ "/api/marcadores": MARCADORES, "/api/marcadores/marcas": { marcadores: MARCADORES.marcadores, marcas: {} } });
    montar();
    await waitFor(() => expect(linha(1).dataset.tags).toBe(""));
    const antes = f.mock.calls.filter((c) => String(c[0]).includes("/marcadores/marcas")).length;
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await waitFor(() => expect(f.mock.calls.filter((c) => String(c[0]).includes("/marcadores/marcas")).length).toBeGreaterThan(antes));
  });

  it("o filtro lista só marcadores que a conversa tem, com as contagens e o [Sem marcador]", async () => {
    montar();
    const caixa = await screen.findByLabelText("Filtrar por marcador");
    await waitFor(() => expect(caixa.textContent).toContain("revisar (1)"));
    expect(caixa.textContent).toContain("pix (2)");
    expect(caixa.textContent).toContain("[Sem marcador] (3)"); // mensagens 2, 4 e 5
    expect([...(caixa as HTMLSelectElement).options].some((o) => o.value === SEM_MARCADOR)).toBe(true);
  });
});
