// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import { enderecoLeitor, temLeitor } from "./Destinos";

// O pacote "só mídias" não leva conversas.html: os atalhos "abrir na conversa" caem no item aberto no Explorador.
const manifesto = (presente: boolean) => {
  (window as unknown as { K: unknown }).K = { dados: { "/portatil/manifesto": { modulos: [{ chave: "conversas", presente }] } } };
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
