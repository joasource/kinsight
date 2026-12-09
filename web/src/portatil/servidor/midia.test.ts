// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from "vitest";
import { type BlocoExplorador, type MetaExplorador, juntarBlocos } from "../listas";
import { ARQUIVO_AUSENTE, enderecoDoPacote, instalarRoteadorDeMidia, registrarAnexo, registrarAudio, usarTabela } from "./midia";
import { itemDaLinha } from "./itens";

const META = {
  tipos: ["imagem", "audio"],
  apps: [],
  remetentes: [],
  marcadores: [],
  conversas: {},
  fontes: [],
  contas: [],
  tconvs: [],
  status: [],
  cats: [],
  imgs: [],
  triagens: [],
  exts: [],
  transcricoes: [],
} as unknown as MetaExplorador;
const n = 3;
const bloco = {
  ts: ["2024-03-10 09:00:00", "2024-03-10 09:01:00", "2024-03-10 09:02:00"],
  id: [10, 11, 12],
  conv: [1, 1, 1],
  tipo: [0, 0, 1],
  app: Array(n).fill(null),
  de: Array(n).fill(null),
  tit: Array(n).fill(0),
  rel: Array(n).fill(null),
  apag: Array(n).fill(0),
  anexo: [1, 1, 0],
  marc: [[], [], []],
  previa: ["", "", ""],
  // 10: miniatura e original; 11: só a miniatura; 12 (áudio): sem imagem
  arq: ["midia/10.mini.jpg", "midia/11.mini.jpg", null],
  orig: ["midia/10.jpg", null, null],
} as unknown as BlocoExplorador;
const t = juntarBlocos(META, [bloco]);

beforeEach(() => usarTabela(t));

describe("mídia do pacote", () => {
  it("a lista dá um anexo de id negativo ao item que tem imagem, e só a ele", () => {
    expect(itemDaLinha(t, META, 0).anexos).toMatchObject([{ id: -10, tipo: "imagem", tem_arquivo: true }]);
    expect(itemDaLinha(t, META, 2).anexos).toBeUndefined();
  });

  it("miniatura e original do anexo da lista vêm da tabela; sem original no pacote, o pedido de original cai na miniatura", () => {
    expect(enderecoDoPacote("/api/anexos/-10/miniatura?caso=pacote")).toBe("midia/10.mini.jpg");
    expect(enderecoDoPacote("/api/anexos/-10/arquivo")).toBe("midia/10.jpg");
    expect(enderecoDoPacote("/api/anexos/-11/arquivo")).toBe("midia/11.mini.jpg");
    expect(enderecoDoPacote("/api/anexos/-12/miniatura")).toBe(ARQUIVO_AUSENTE); // item sem imagem
    expect(enderecoDoPacote("/api/anexos/-999/miniatura")).toBe(ARQUIVO_AUSENTE); // item que o recorte tirou
  });

  it("anexos do detalhe (id real): o arquivo que o detalhe leu; miniatura é a da tabela do item", () => {
    registrarAnexo(500, { item: 10, arquivo: "midia/10.jpg" });
    registrarAnexo(501, { item: 11, arquivo: null }); // o original ficou de fora do pacote
    expect(enderecoDoPacote("/api/anexos/500/arquivo")).toBe("midia/10.jpg");
    expect(enderecoDoPacote("/api/anexos/500/imagem")).toBe("midia/10.jpg");
    expect(enderecoDoPacote("/api/anexos/500/video/arquivo")).toBe("midia/10.jpg");
    expect(enderecoDoPacote("/api/anexos/500/miniatura")).toBe("midia/10.mini.jpg");
    expect(enderecoDoPacote("/api/anexos/501/arquivo")).toBe(ARQUIVO_AUSENTE);
    expect(enderecoDoPacote("/api/anexos/777/arquivo")).toBe(ARQUIVO_AUSENTE); // detalhe nunca lido
  });

  it("o áudio da mensagem", () => {
    registrarAudio(12, "midia/12.ogg");
    expect(enderecoDoPacote("/api/audios/12/arquivo?caso=x")).toBe("midia/12.ogg");
    expect(enderecoDoPacote("/api/audios/13/arquivo")).toBe(ARQUIVO_AUSENTE);
  });

  it("endereço que não é de mídia fica como veio", () => {
    expect(enderecoDoPacote("/api/audios/12")).toBeNull();
    expect(enderecoDoPacote("https://exemplo.com/a.jpg")).toBeNull();
    expect(enderecoDoPacote("midia/10.jpg")).toBeNull();
  });

  it("imagem, vídeo, áudio, fonte, link e window.open passam pela troca; outros atributos não", () => {
    instalarRoteadorDeMidia();
    const img = document.createElement("img");
    img.src = "/api/anexos/-10/miniatura";
    expect(img.getAttribute("src")).toBe("midia/10.mini.jpg");
    const v = document.createElement("video");
    v.setAttribute("src", "/api/anexos/-10/arquivo");
    expect(v.getAttribute("src")).toBe("midia/10.jpg");
    const s = document.createElement("source");
    s.src = "/api/audios/12/arquivo";
    expect(s.getAttribute("src")).toBe("midia/12.ogg"); // registrado no teste do áudio
    const a = document.createElement("a");
    a.setAttribute("href", "/api/anexos/-11/arquivo");
    expect(a.getAttribute("href")).toBe("midia/11.mini.jpg");
    const div = document.createElement("div");
    div.setAttribute("src", "/api/anexos/-10/arquivo"); // só os elementos de mídia
    expect(div.getAttribute("src")).toBe("/api/anexos/-10/arquivo");
    img.setAttribute("alt", "/api/anexos/-10/arquivo");
    expect(img.getAttribute("alt")).toBe("/api/anexos/-10/arquivo");
  });
});
