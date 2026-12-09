import { describe, expect, it } from "vitest";
import {
  type ItemPacote,
  type Registro,
  arquivoDoAnexo,
  blocoProvavel,
  lerItem,
  metadadosDoItem,
  partirPorBusca,
  respostasA,
  secoesDoItem,
} from "./itemCompleto";

const item = (id: number, o: Partial<ItemPacote> = {}): ItemPacote => ({ id, tipo: "texto", ...o });

/** Uma conversa de 3 blocos de 2 itens, com o registro e o "leitor de arquivo" simulados (conta o que foi lido). */
function cenario() {
  const blocos: Record<string, ItemPacote[]> = {
    "7-0": [item(1), item(2)],
    "7-1": [item(3, { texto: "olá" }), item(4, { resposta: 3 })],
    "7-2": [item(5, { resposta: 3 }), item(6)],
  };
  const reg: Registro = { c: {}, b: {}, i: {} };
  const lidos: string[] = [];
  const ler = async (arq: string) => {
    lidos.push(arq);
    const m = /conversas\/(\d+)(?:-(\d+))?\.js$/.exec(arq);
    if (!m) throw new Error("arquivo ausente");
    if (m[2] == null) reg.c[m[1]] = { blocos: 3 };
    else reg.b[`${m[1]}-${m[2]}`] = blocos[`${m[1]}-${m[2]}`];
  };
  return { reg, ler, lidos, todos: Object.values(blocos).flat() };
}

describe("lerItem", () => {
  it("lê só o bloco que tem o item (a posição diz por onde começar)", async () => {
    const { reg, ler, lidos } = cenario();
    // com blocos de 2 itens no teste, a posição 2 cai no bloco 1; o real usa 5.000
    expect((await lerItem(7, 3, 5000 * 1, ler, reg))?.texto).toBe("olá");
    expect(lidos).toEqual(["dados/conversas/7.js", "dados/conversas/7-1.js"]);
  });
  it("se a posição errou, procura nos outros blocos, do mais perto ao mais longe; já lido não se lê de novo", async () => {
    const { reg, ler, lidos } = cenario();
    expect((await lerItem(7, 6, 0, ler, reg))?.id).toBe(6);
    expect(lidos).toEqual(["dados/conversas/7.js", "dados/conversas/7-0.js", "dados/conversas/7-1.js", "dados/conversas/7-2.js"]);
    await lerItem(7, 1, 0, ler, reg);
    expect(lidos).toHaveLength(4);
  });
  it("item que o pacote não tem devolve null (e posição além do fim não quebra)", async () => {
    const { reg, ler } = cenario();
    expect(await lerItem(7, 999, 999999, ler, reg)).toBeNull();
  });
  it("conversa sem arquivo no pacote: o erro sobe para o painel mostrar", async () => {
    await expect(
      lerItem(9, 1, 0, async () => Promise.reject(new Error("Arquivo ausente neste pacote: dados/conversas/9.js")), { c: {}, b: {}, i: {} }),
    ).rejects.toThrow(/ausente/);
  });
});

describe("blocoProvavel", () => {
  it("divide pela quantidade de itens do bloco", () => {
    expect(blocoProvavel(0)).toBe(0);
    expect(blocoProvavel(4999)).toBe(0);
    expect(blocoProvavel(5000)).toBe(1);
    expect(blocoProvavel(58922)).toBe(11);
  });
});

describe("respostasA", () => {
  it("lista as que respondem ao item", () => {
    const { todos } = cenario();
    expect(respostasA(todos, 3).map((x) => x.id)).toEqual([4, 5]);
    expect(respostasA(todos, 1)).toEqual([]);
  });
});

describe("secoesDoItem", () => {
  it("transcrição, mensagem e o que foi lido dos anexos; a descrição da IA fica de fora", () => {
    const s = secoesDoItem(
      item(1, {
        transcricao: "fala",
        texto: "legenda",
        anexos: [
          {
            id: 9,
            seq: 1,
            tipo: "imagem",
            nome: "a.jpg",
            extr: [
              { tipo: "ocr", rotulo: "Texto da imagem", motor: "tesseract", texto: "PLACA" },
              { tipo: "descricao", rotulo: "Descrição", texto: "uma foto" },
            ],
          },
        ],
      }),
    );
    expect(s.map((x) => x.titulo)).toEqual(["Transcrição", "Mensagem", "Texto da imagem"]);
    expect(s[2].sub).toBe("a.jpg · tesseract");
    expect(secoesDoItem(item(2))).toEqual([]);
  });
});

describe("partirPorBusca", () => {
  it("marca os termos sem acento nem caixa e mantém o texto original", () => {
    const p = partirPorBusca("A Ação de Maria", ["acao"]);
    expect(p.map((x) => x.texto).join("")).toBe("A Ação de Maria");
    expect(p.filter((x) => x.marca).map((x) => x.texto)).toEqual(["Ação"]);
    expect(partirPorBusca("sem termos", [])).toEqual([{ texto: "sem termos", marca: false }]);
  });
});

describe("metadadosDoItem e arquivoDoAnexo", () => {
  it("só os campos que existem", () => {
    const m = metadadosDoItem(item(5, { de: "Ana", sha256: "ab", de_titular: 1, origem: { app: "whatsapp" } }));
    expect(m).toContainEqual(["Remetente", "Ana"]);
    expect(m).toContainEqual(["SHA-256", "ab"]);
    expect(m).toContainEqual(["Enviado pelo titular", "sim"]);
    expect(m).toContainEqual(["Origem: app", "whatsapp"]);
    expect(m.find(([k]) => k === "MD5")).toBeUndefined();
  });
  it("HEIC sem cópia para o navegador não tem arquivo à vista; com cópia, usa a cópia", () => {
    expect(arquivoDoAnexo({ arquivo: "a.heic", fmt: "heic" })).toBeNull();
    expect(arquivoDoAnexo({ arquivo: "a.heic", fmt: "heic", exibicao: "a.jpg" })).toBe("a.jpg");
    expect(arquivoDoAnexo({ arquivo: "a.jpg", fmt: "jpeg" })).toBe("a.jpg");
  });
});

describe("IA do item no pacote", () => {
  it("os trechos vêm como {texto, confere}, como o leitor os grava", () => {
    const it = item(1, { ia: { rel: 3, trechos: [{ texto: "citação", confere: 1 }] } });
    expect(it.ia?.trechos?.[0].texto).toBe("citação");
  });
});
