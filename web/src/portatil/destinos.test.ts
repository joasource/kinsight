// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import { ehConversaDeAcervo, enderecoLeitor, temLeitor, urlDoAcervoNoPacote } from "./Destinos";

// O pacote "só mídias" não leva conversas.html: os atalhos "abrir na conversa" caem no item aberto no Explorador.
const manifesto = (presente: boolean, acervo?: number[]) => {
  (window as unknown as { K: unknown }).K = {
    dados: { "/portatil/manifesto": { modulos: [{ chave: "conversas", presente }], conversas_acervo: acervo } },
  };
};

describe("enderecoLeitor", () => {
  afterEach(() => delete (window as unknown as { K?: unknown }).K);

  it("com o módulo Conversas, vai para a página do leitor, na conversa e no item", () => {
    manifesto(true);
    expect(temLeitor()).toBe(true);
    expect(enderecoLeitor(7, 42)).toBe("conversas.html#conversa=7&item=42");
  });

  it("sem o módulo Conversas, abre o item no Explorador", () => {
    manifesto(false);
    expect(temLeitor()).toBe(false);
    expect(enderecoLeitor(7, 42)).toBe("#/explorador?audio=42");
    expect(enderecoLeitor(7)).toBe("#/explorador");
  });
});

describe("conversa de acervo no pacote", () => {
  afterEach(() => delete (window as unknown as { K?: unknown }).K);

  it("vai para o Explorador, na conversa e no item, e não para o leitor que não a tem", () => {
    manifesto(true, [9]);
    expect(enderecoLeitor(9, 42)).toBe("#/explorador?conversas=9&audio=42");
    expect(enderecoLeitor(7, 42)).toBe("conversas.html#conversa=7&item=42");
    expect(urlDoAcervoNoPacote("9", null)).toBe("/explorador?conversas=9");
  });

  it("pacote anterior, sem a lista, não tem acervo", () => {
    manifesto(true);
    expect(ehConversaDeAcervo({}, "9")).toBe(false);
    expect(ehConversaDeAcervo(null, "9")).toBe(false);
    expect(enderecoLeitor(9, 42)).toBe("conversas.html#conversa=9&item=42");
  });
});
