// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AudioItem } from "@/api/types";
import { _zerar } from "@/lib/atalhos";
import { Envoltorio, fetchFalso } from "@/test/util";
import { MidiaAberta } from "./Midia";

const auth = { podeEditar: true };
vi.mock("@/lib/auth", () => ({ useAuth: () => auth }));

const item = {
  id: 5,
  item_tipo: "imagem",
  ts_local: "2026-01-01 10:00:00",
  fonte_id: 1,
  conversa_id: 3,
  tags: ["Prova"],
  relevancia: null,
  verificado: false,
  tambem_fontes: [],
  anexos: [{ id: 7, tipo: "imagem", nome: "IMG-001.jpg", mime: "image/jpeg", tem_arquivo: true, extracoes: [] }],
} as unknown as AudioItem;
const marcador = (nome: string, tecla: string | null) => ({ nome, cor: "#336699", tecla, comentario: null, total: 0 });

afterEach(() => {
  cleanup();
  _zerar();
  auth.podeEditar = true;
  vi.unstubAllGlobals();
});

function montar() {
  const f = fetchFalso({
    "/api/audios/5": { ...item, anexos: item.anexos, regex: {}, detalhes: null },
    "/api/marcadores": { marcadores: [marcador("Prova", "4"), marcador("Rever", "5")], paleta: [] },
    "/api/marcadores/aplicar": { ids: [5] },
    "/api/audios/lote": { n: 1 },
  });
  const onClose = vi.fn();
  render(
    <MidiaAberta
      itens={[item]}
      aberta={{ item: 5, k: 0 }}
      total={1}
      termos={[]}
      nomeFonte={() => "Aparelho"}
      temMais={false}
      onMais={vi.fn()}
      onTrocar={vi.fn()}
      onClose={onClose}
    />,
    { wrapper: Envoltorio },
  );
  const enviados = () => f.mock.calls.flatMap((c) => (c[1 as never] as RequestInit | undefined)?.body ?? []).map((b) => JSON.parse(String(b)));
  return { enviados, onClose };
}

const tecla = (key: string, code = "") => fireEvent.keyDown(window, { key, code });

describe("revisão na mídia aberta", () => {
  it("botões e teclas dão relevância e verificam o item da tela", async () => {
    const { enviados } = montar();
    fireEvent.click(screen.getByRole("button", { name: /Alta/ }));
    tecla("1", "Digit1");
    tecla("v");
    await waitFor(() =>
      expect(enviados()).toEqual([
        { ids: [5], relevancia: 3 },
        { ids: [5], relevancia: 1 },
        { ids: [5], verificado: true },
      ]),
    );
  });

  it("a tecla do marcador põe no item da tela e a página por baixo a encontra tratada", async () => {
    const porBaixo = vi.fn((e: KeyboardEvent) => e.defaultPrevented);
    window.addEventListener("keydown", porBaixo);
    const { enviados } = montar();
    await screen.findByRole("button", { name: /Marcador/ });
    await waitFor(() => {
      tecla("5", "Digit5");
      expect(enviados()).toContainEqual({ ids: [5], marcadores: ["Rever"], remover: false });
    });
    expect(porBaixo).toHaveLastReturnedWith(true);
    window.removeEventListener("keydown", porBaixo);
  });

  it("t abre o menu com o que está posto; Esc fecha só o menu", async () => {
    const { enviados, onClose } = montar();
    await screen.findByText("Prova");
    tecla("t");
    const posto = await screen.findByRole("menuitemcheckbox", { name: /Prova/ });
    expect(posto.getAttribute("aria-checked")).toBe("true");
    fireEvent.click(screen.getByRole("menuitemcheckbox", { name: /Rever/ }));
    await waitFor(() => expect(enviados()).toContainEqual({ ids: [5], marcadores: ["Rever"], remover: false }));
    fireEvent.keyDown(posto, { key: "Escape" });
    expect(screen.queryByRole("menu")).toBeNull();
    expect(onClose).not.toHaveBeenCalled();
  });

  it("n cria um marcador e põe no item", async () => {
    const { enviados } = montar();
    tecla("n");
    const campo = await screen.findByRole("textbox", { name: "Novo marcador" });
    expect(document.activeElement).toBe(campo);
    fireEvent.change(campo, { target: { value: "Novo assunto" } });
    fireEvent.submit(campo.closest("form")!);
    await waitFor(() => expect(enviados()).toContainEqual({ ids: [5], marcadores: ["Novo assunto"], remover: false }));
    expect(screen.queryByRole("menu")).toBeNull();
  });

  it("sem escrita no caso, só mostra o que o item tem", async () => {
    auth.podeEditar = false;
    const { enviados } = montar();
    expect(await screen.findByText("Prova")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Marcador|Verificar|Alta/ })).toBeNull();
    tecla("v");
    tecla("2", "Digit2");
    expect(enviados()).toEqual([]);
  });
});
