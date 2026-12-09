// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { forwardRef } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { _zerar } from "@/lib/atalhos";
import { Envoltorio, fetchFalso } from "@/test/util";
import AudioDrawer from "./AudioDrawer";

// Teclas da gaveta que mudam dados (v, 0–3), conferidas sem tocar num caso de verdade.
vi.mock("@/lib/auth", () => ({ useAuth: () => ({ podeEditar: true, admin: false, user: { nome: "teste" } }) }));
vi.mock("./AdminAcoes", () => ({ AdminAudio: () => null }));
vi.mock("./Player", () => ({ default: forwardRef(() => null) }));

const ITEM = {
  id: 5,
  conversa_tipo: "individual",
  conversa: "Conversa A",
  conta: "Conta",
  item_tipo: "audio",
  relevancia: null,
  verificado: false,
  nota: "",
  tags: [],
  anexos: [],
  contexto_antes: [],
  contexto_depois: [],
  ocorrencias: [],
  conversa_nome: "Conversa A",
  llm: null,
  detalhes: {},
  regex: {},
  hashes: {},
};

afterEach(() => {
  _zerar();
  vi.unstubAllGlobals();
});

const corpos = (f: ReturnType<typeof fetchFalso>) =>
  (f.mock.calls as unknown as [string, RequestInit | undefined][])
    .filter(([url, init]) => url.includes("/audios/5/revisao") && init?.method === "PUT")
    .map(([, init]) => JSON.parse(String(init!.body)));

describe("atalhos da gaveta de áudio", () => {
  it("v alterna verificado, 2 dá relevância; Ctrl+V e teclas num campo não fazem nada", async () => {
    const f = fetchFalso({ "/api/audios/5": ITEM, "/api/audios/5/revisao": { ok: true } });
    const fechar = vi.fn();
    render(<AudioDrawer id={5} onClose={fechar} onSelect={() => undefined} />, { wrapper: Envoltorio });
    await screen.findByText("Conversa A", { exact: false });

    fireEvent.keyDown(document.body, { key: "v", ctrlKey: true });
    fireEvent.keyDown(screen.getByPlaceholderText(/Nota do analista/), { key: "v" });
    expect(corpos(f)).toEqual([]);

    fireEvent.keyDown(document.body, { key: "v" });
    fireEvent.keyDown(document.body, { key: "2" });
    await waitFor(() => expect(corpos(f)).toEqual([{ verificado: true }, { relevancia: 2 }]));

    fireEvent.keyDown(document.body, { key: "Escape" });
    expect(fechar).toHaveBeenCalledTimes(1);
  });
});
