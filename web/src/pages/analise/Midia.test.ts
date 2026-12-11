// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import type { Anexo, AudioItem } from "@/api/types";
import { arquivoDoItem, documentoDoItem, midiasDoItem, vizinha } from "./Midia";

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

  it("modo arquivo: o item é um arquivo só (o primeiro anexo), documento incluído, e ← → andam de arquivo em arquivo", () => {
    const docx = item(1, [anexo(1, "documento", { nome: "a.docx" }), anexo(2, "imagem", { nome: "embutida.png" })], "documento");
    expect(midiasDoItem(docx).map((x) => x.anexo?.id)).toEqual([2]); // fora do modo arquivo só a imagem embutida abre; o documento não
    expect(midiasDoItem(docx, true).map((x) => [x.tipo, x.anexo?.id])).toEqual([["documento", 1]]);
    expect(arquivoDoItem(item(2, [anexo(3, "imagem")])).tipo).toBe("imagem");
    expect(arquivoDoItem(item(3, [anexo(4, "video")])).tipo).toBe("video");
    expect(arquivoDoItem(item(4, [anexo(5, "audio", { mime: "audio/mpeg" })])).tipo).toBe("audio");
    // sem arquivo no caso (ou sem anexo): documento sem anexo, para a tela dizer que só o registro foi importado
    expect(arquivoDoItem(item(5, [anexo(6, "documento", { tem_arquivo: false })]))).toEqual({ tipo: "documento", anexo: expect.anything() });
    expect(arquivoDoItem(item(6, []))).toEqual({ tipo: "documento", anexo: null });
    const itens = [docx, item(2, [anexo(3, "imagem")]), item(6, [])];
    expect(vizinha(itens, { item: 1, k: 0 }, 1, true)).toEqual({ item: 2, k: 0 });
    expect(vizinha(itens, { item: 2, k: 0 }, 1, true)).toEqual({ item: 6, k: 0 });
    expect(vizinha(itens, { item: 6, k: 0 }, 1, true)).toBeNull();
    expect(vizinha(itens, { item: 1, k: 0 }, -1, true)).toBeNull();
  });
});
