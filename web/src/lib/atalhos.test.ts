// @vitest-environment jsdom
import { renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ATALHOS, _zerar, comTeclas, conflito, partesTecla, teclaDoEvento, teclasDe, umaTecla, useAtalhos } from "./atalhos";
import { definir, voltarPadrao } from "./preferencias";

const ev = (key: string, mod: Partial<Record<"ctrlKey" | "metaKey" | "altKey" | "shiftKey", boolean>> = {}) => ({
  key,
  ctrlKey: false,
  metaKey: false,
  altKey: false,
  shiftKey: false,
  ...mod,
});
const sem = { "atalhos.teclas": [] as readonly string[] };
const teclar = (key: string, mod: Partial<KeyboardEventInit> = {}, alvo: EventTarget = document.body) => {
  const e = new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true, ...mod });
  alvo.dispatchEvent(e);
  return e;
};

afterEach(() => {
  _zerar();
  voltarPadrao();
  document.body.innerHTML = "";
});

describe("teclas", () => {
  it("lê o evento no formato do registro", () => {
    expect(teclaDoEvento(ev("J", { shiftKey: true }))).toBe("j");
    expect(teclaDoEvento(ev("?", { shiftKey: true }))).toBe("?");
    expect(teclaDoEvento(ev(" "))).toBe("space");
    expect(teclaDoEvento(ev("Escape"))).toBe("esc");
    expect(teclaDoEvento(ev("ArrowDown", { shiftKey: true }))).toBe("shift+arrowdown");
    expect(teclaDoEvento(ev("k", { metaKey: true }))).toBe("ctrl+k");
    expect(teclaDoEvento(ev("v", { ctrlKey: true }))).toBe("ctrl+v");
    expect(teclaDoEvento(ev("Shift", { shiftKey: true }))).toBeNull();
    expect(teclaDoEvento(ev("B", { shiftKey: true }), true)).toBe("shift+b");
    expect(teclaDoEvento(ev("?", { shiftKey: true }), true)).toBe("?");
    expect(partesTecla("shift+b")).toEqual(["Shift+B"]);
  });

  it("rótulos e teclas de uma tecla só", () => {
    expect(partesTecla("ctrl+k")).toEqual(["Ctrl+K"]);
    expect(partesTecla("g e")).toEqual(["g", "e"]);
    expect(partesTecla("space")).toEqual(["espaço"]);
    expect(umaTecla("g e")).toBe(true);
    expect(umaTecla("esc")).toBe(false);
    expect(umaTecla("ctrl+k")).toBe(false);
  });

  it("registro sem ids repetidos e sem conflitos entre os padrões", () => {
    expect(new Set(ATALHOS.map((a) => a.id)).size).toBe(ATALHOS.length);
    for (const a of ATALHOS) for (const t of a.teclas) expect(conflito(a.id, t, sem), `${a.id} ${t}`).toBeNull();
  });

  it("troca guarda só a diferença e conflito vale onde os dois aparecem juntos", () => {
    const v = { "atalhos.teclas": comTeclas(sem, "gaveta.proximo", ["n"]) };
    expect(v["atalhos.teclas"]).toEqual(["gaveta.proximo=n"]);
    expect(teclasDe("gaveta.proximo", v)).toEqual(["n"]);
    expect(comTeclas(v, "gaveta.proximo", ["j", "arrowdown"])).toEqual([]);
    expect(teclasDe("gaveta.fechar", { "atalhos.teclas": comTeclas(sem, "gaveta.fechar", []) })).toEqual([]);
    // "v" já é da gaveta; "c" é da triagem, que aparece junto; na calibração (tela cheia) "c" está livre.
    expect(conflito("gaveta.proximo", "v", sem)?.id).toBe("gaveta.verificado");
    expect(conflito("gaveta.proximo", "c", sem)?.id).toBe("triagem.confirmar");
    expect(conflito("calibracao.nota", "c", sem)).toBeNull();
    // Relevância e verificado valem também na mídia aberta: não podem tomar uma tecla dela.
    expect(conflito("gaveta.verificado", "i", sem)?.id).toBe("imagem.info");
    expect(conflito("imagem.marcadores", "2", sem)?.id).toBe("gaveta.relevancia-2");
    // Começo de sequência choca com a sequência.
    expect(conflito("gaveta.verificado", "g", sem)?.id).toMatch(/^ir\./);
  });
});

describe("despachante", () => {
  it("Shift + letra: o atalho dela, ou a letra sozinha quando não há", () => {
    const desfoque = vi.fn();
    const proximo = vi.fn();
    renderHook(() => useAtalhos("analise", { "analise.desfoque": desfoque }));
    renderHook(() => useAtalhos("gaveta", { "gaveta.proximo": proximo }));
    teclar("B", { shiftKey: true });
    teclar("b");
    expect(desfoque).toHaveBeenCalledTimes(1);
    teclar("J", { shiftKey: true });
    expect(proximo).toHaveBeenCalledTimes(1);
  });

  it("ignora campos de texto e Ctrl (Ctrl+V na gaveta não alterna verificado)", () => {
    const f = vi.fn();
    renderHook(() => useAtalhos("gaveta", { "gaveta.verificado": f }));
    teclar("v", { ctrlKey: true });
    const campo = document.body.appendChild(document.createElement("input"));
    teclar("v", {}, campo);
    const sel = document.body.appendChild(document.createElement("select"));
    teclar("v", {}, sel);
    expect(f).not.toHaveBeenCalled();
    expect(teclar("v").defaultPrevented).toBe(true);
    expect(f).toHaveBeenCalledTimes(1);
  });

  it("sequência, tecla trocada, janela aberta e uma tecla desligada", () => {
    const ir = vi.fn();
    const ajuda = vi.fn();
    renderHook(() => useAtalhos("global", { "ir.explorar": ir, "global.ajuda": ajuda }));
    teclar("g");
    teclar("e");
    expect(ir).toHaveBeenCalledTimes(1);
    teclar("e");
    expect(ir).toHaveBeenCalledTimes(1);

    definir("atalhos.teclas", ["global.ajuda=h"]);
    teclar("?", { shiftKey: true });
    expect(ajuda).not.toHaveBeenCalled();
    teclar("h");
    expect(ajuda).toHaveBeenCalledTimes(1);

    const modal = document.body.appendChild(document.createElement("div"));
    modal.className = "k-modal";
    teclar("h");
    expect(ajuda).toHaveBeenCalledTimes(1);
    modal.remove();

    definir("atalhos.simples", false);
    teclar("h");
    expect(ajuda).toHaveBeenCalledTimes(1);
  });

  it("tela cheia corta os de baixo; ação que devolve false deixa a tecla seguir", () => {
    const fechar = vi.fn();
    const sair = vi.fn();
    const gaveta = renderHook(() => useAtalhos("gaveta", { "gaveta.fechar": fechar, "gaveta.verificado": () => false }));
    expect(teclar("v").defaultPrevented).toBe(false);
    const cal = renderHook(() => useAtalhos("calibracao", { "calibracao.sair": sair }));
    teclar("Escape");
    expect(sair).toHaveBeenCalledTimes(1);
    expect(fechar).not.toHaveBeenCalled();
    // A gaveta de trás se registrando de novo (trocou de item) não passa por cima da tela cheia.
    const gaveta2 = renderHook(() => useAtalhos("gaveta", { "gaveta.fechar": fechar }));
    teclar("Escape");
    expect(sair).toHaveBeenCalledTimes(2);
    expect(fechar).not.toHaveBeenCalled();
    gaveta2.unmount();
    cal.unmount();
    teclar("Escape");
    expect(fechar).toHaveBeenCalledTimes(1);
    gaveta.unmount();
  });

  it("imagem ampliada e menu aberto: Esc é deles, não fecha a gaveta de trás", () => {
    const gaveta = vi.fn();
    const imagem = vi.fn();
    const menu = vi.fn();
    renderHook(() => useAtalhos("gaveta", { "gaveta.fechar": gaveta }));
    const amp = renderHook(() => useAtalhos("imagem", { "imagem.fechar": imagem }));
    teclar("Escape");
    amp.unmount();
    const m = renderHook(() => useAtalhos("menu", { "menu.fechar": menu }));
    teclar("Escape");
    m.unmount();
    expect([imagem.mock.calls.length, menu.mock.calls.length, gaveta.mock.calls.length]).toEqual([1, 1, 0]);
  });
});
