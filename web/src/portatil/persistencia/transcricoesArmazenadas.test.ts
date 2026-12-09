// @vitest-environment jsdom
import { afterEach, describe, expect, it } from "vitest";
import {
  definirTranscricoesEmMemoria,
  esquecerTranscricoesEmMemoria,
  hidratarTranscricoes,
  lerTranscricoes,
  transcricoesDoPacote,
} from "./transcricoesArmazenadas";

const arquivo = (itens: unknown, pacote = "p1", caso: string | null = null) =>
  JSON.stringify({ tipo: "kinsight-transcricoes-do-pacote", versao: 1, caso, pacote, itens });

describe("transcrições escritas à mão", () => {
  afterEach(() => {
    esquecerTranscricoesEmMemoria();
    window.localStorage.clear();
  });
  it("só aceita o arquivo do próprio pacote (ou caso) e descarta ids e textos inválidos", () => {
    const itens = { "7": { texto: "olá", em: "2026-11-30" }, x: { texto: "a" }, "8": { texto: "  " }, "9": { texto: 5 } };
    expect(lerTranscricoes(arquivo(itens), "p1", null)).toEqual({ "7": { texto: "olá", em: "2026-11-30" } });
    expect(lerTranscricoes(arquivo(itens, "outro"), "p1", null)).toBeNull();
    expect(lerTranscricoes(arquivo(itens, "outro", "c1"), "p1", "c1")).not.toBeNull();
    expect(lerTranscricoes("{", "p1", null)).toBeNull();
  });
  it("hidrata do localStorage e responde por id", async () => {
    window.localStorage.setItem("kinsight.transcricoes.p1", arquivo({ "3": { texto: "disse isto" } }));
    await hidratarTranscricoes("p1");
    expect(transcricoesDoPacote("p1")["3"]?.texto).toBe("disse isto");
    expect(transcricoesDoPacote("p2")).toEqual({});
  });
  it("memória de teste", () => {
    definirTranscricoesEmMemoria("p1", { "1": { texto: "a", em: null } });
    expect(transcricoesDoPacote("p1")["1"]?.texto).toBe("a");
  });
});
