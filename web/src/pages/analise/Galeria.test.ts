// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import type { Anexo, AudioItem } from "@/api/types";
import { anexoDaMiniatura } from "./Galeria";

const anexo = (id: number, tipo: Anexo["tipo"], extra: Partial<Anexo> = {}): Anexo =>
  ({ id, tipo, nome: null, mime: null, tamanho: null, url: null, hash_ok: null, tem_arquivo: true, ...extra }) as Anexo;
const item = (anexos: Anexo[], item_tipo = "imagem") => ({ id: 1, item_tipo, anexos }) as unknown as AudioItem;

describe("miniatura da galeria", () => {
  it("primeira mídia com arquivo; senão o PDF; senão nada", () => {
    expect(anexoDaMiniatura(item([anexo(1, "link"), anexo(2, "imagem", { tem_arquivo: false }), anexo(3, "video")]))?.id).toBe(3);
    expect(anexoDaMiniatura(item([anexo(1, "documento", { nome: "a.pdf" }), anexo(2, "documento", { mime: "image/jpeg" })]))?.id).toBe(2);
    expect(anexoDaMiniatura(item([anexo(1, "documento", { nome: "a.PDF" })]))?.id).toBe(1);
    expect(anexoDaMiniatura(item([anexo(1, "documento", { nome: "a.docx" })]))).toBeNull();
    // Áudio do próprio item de áudio não é mídia de miniatura.
    expect(anexoDaMiniatura(item([anexo(1, "audio", { mime: "audio/ogg" })], "audio"))).toBeNull();
  });
});
