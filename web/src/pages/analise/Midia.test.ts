// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import type { Anexo, AudioItem } from "@/api/types";
import { documentoDoItem, midiasDoItem, vizinha } from "./Midia";

const anexo = (id: number, tipo: Anexo["tipo"], extra: Partial<Anexo> = {}): Anexo =>
  ({ id, tipo, nome: null, mime: null, tamanho: null, url: null, hash_ok: null, tem_arquivo: true, ...extra }) as Anexo;
const item = (id: number, anexos: Anexo[], item_tipo = "imagem", tem_arquivo = false) => ({ id, item_tipo, anexos, tem_arquivo }) as unknown as AudioItem;

describe("mídia aberta da Análise", () => {
  it("mídias do item: voz primeiro, só com arquivo, sem link nem documento", () => {
    expect(midiasDoItem(item(1, [anexo(1, "audio", { mime: "audio/ogg" })], "audio", true))).toEqual([{ tipo: "audio", anexo: null }]);
    expect(midiasDoItem(item(1, [], "audio", false))).toEqual([]);
    const m = midiasDoItem(
      item(1, [
        anexo(1, "link"),
        anexo(2, "imagem", { tem_arquivo: false }),
        anexo(3, "video"),
        anexo(4, "documento", { mime: "image/png" }),
        anexo(5, "documento"),
      ]),
    );
    expect(m.map((x) => [x.tipo, x.anexo?.id])).toEqual([
      ["video", 3],
      ["imagem", 4],
    ]);
    expect(midiasDoItem(item(1, [anexo(1, "figurinha")]))[0].tipo).toBe("imagem");
  });

  it("documento só quando há arquivo que não é mídia", () => {
    expect(documentoDoItem(item(1, [anexo(1, "documento", { nome: "a.pdf" })]))?.id).toBe(1);
    expect(documentoDoItem(item(1, [anexo(1, "documento", { tem_arquivo: false }), anexo(2, "link")]))).toBeNull();
  });

  it("← → passam pelas mídias do item e pulam os itens sem mídia", () => {
    const itens = [item(10, [anexo(1, "imagem"), anexo(2, "video")]), item(11, [], "texto"), item(12, [anexo(3, "imagem")]), item(13, [], "texto")];
    expect(vizinha(itens, { item: 10, k: 0 }, 1)).toEqual({ item: 10, k: 1 });
    expect(vizinha(itens, { item: 10, k: 1 }, 1)).toEqual({ item: 12, k: 0 });
    expect(vizinha(itens, { item: 12, k: 0 }, -1)).toEqual({ item: 10, k: 1 });
    expect(vizinha(itens, { item: 12, k: 0 }, 1)).toBeNull();
    expect(vizinha(itens, { item: 10, k: 0 }, -1)).toBeNull();
    expect(vizinha(itens, { item: 99, k: 0 }, 1)).toBeNull();
  });
});
