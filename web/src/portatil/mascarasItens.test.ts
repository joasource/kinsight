import { describe, expect, it, vi } from "vitest";
import { type MetaExplorador, juntarBlocos } from "./listas";
import {
  type FonteMascaras,
  MotorMascaras,
  chaveMascara,
  decodificar,
  mascaraHash,
  mascaraIdentificador,
  mascaraPessoa,
  nomeSeguro,
  normalizarHash,
  partirIdentificador,
} from "./mascarasItens";

const meta: MetaExplorador = {
  total: 5,
  blocos: 1,
  tipos: ["texto"],
  apps: ["whatsapp"],
  remetentes: ["Ana"],
  marcadores: [],
  marcadores_info: [],
  marcadores_paleta: [],
  fontes: [],
  contas: [],
  tconvs: [],
  status: [],
  cats: [],
  imgs: [],
  triagens: [],
  analisados: 0,
  com_voz: 0,
  exts: [],
  transcricoes: [],
  com_rev: 0,
  verificados: 0,
  midia_pacote: false,
  so_miniatura_backup: 0,
  pessoas: [{ id: 7, nome: "Ana", n: 4 }],
  identificadores_itens: true,
  hashes: true,
  com_midia: 0,
  conversas: { "1": "A", "2": "B" },
};
// ids 10, 11 na conversa 1; 12 na conversa 2; 13 e 14 na conversa 3
const t = juntarBlocos(meta, [
  {
    ts: ["", "", "", "", ""],
    id: [10, 11, 12, 13, 14],
    conv: [1, 1, 2, 3, 3],
    tipo: [0, 0, 0, 0, 0],
    app: [0, 0, 0, 0, 0],
    de: [0, 0, 0, 0, 0],
    tit: [0, 0, 0, 0, 0],
    rel: [null, null, null, null, null],
    apag: [0, 0, 0, 0, 0],
    anexo: [0, 0, 0, 0, 0],
    marc: [[], [], [], [], []],
    previa: ["a", "b", "c", "d", "e"],
    arq: [null, null, null, null, null],
  },
]);
const linhas = (m: Uint8Array) => [...m].flatMap((v, i) => (v ? [t.id[i]] : []));

describe("máscaras dos filtros por pessoa, identificador e hash", () => {
  it("decodifica a diferença", () => {
    expect(decodificar([10, 2, 5])).toEqual([10, 12, 17]);
    expect(decodificar([])).toEqual([]);
  });
  it("pessoa: itens das conversas dela mais os que a citam; id fora da tabela não conta", () => {
    expect(linhas(mascaraPessoa(t, { conversas: [1], itens: [] }))).toEqual([10, 11]);
    expect(linhas(mascaraPessoa(t, { conversas: [1], itens: [13, 1] }))).toEqual([10, 11, 13, 14]); // 13 e 14 (em diferença)
    expect(linhas(mascaraPessoa(t, { conversas: [], itens: [12, 999 - 12] }))).toEqual([12]); // 999 não está na tabela
  });
  it("hash: normaliza, exige 8 caracteres e casa pelo começo", () => {
    expect(normalizarHash("  AB01CD02EF03  ")).toBe("ab01cd02ef03");
    expect(normalizarHash("ab01cd02" + "0".repeat(60))).toBe("ab01cd02" + "0".repeat(56)); // o hash inteiro (64 caracteres)
    expect(normalizarHash("ab01cd02" + "0".repeat(70))).toBe("ab01cd02" + "0".repeat(56)); // e nada além disso
    expect(normalizarHash("ab01")).toBeNull();
    expect(normalizarHash("zz01cd02")).toBeNull();
    const fatia = { ab01cd02ef031122: [10, 3], ab99ffffffffffff: [14] };
    expect(linhas(mascaraHash(t, fatia, "ab01cd02"))).toEqual([10, 13]);
    expect(linhas(mascaraHash(t, fatia, "ab01cd02ef031122"))).toEqual([10, 13]);
    expect(linhas(mascaraHash(t, fatia, "ab0"))).toEqual([10, 13]);
    expect(linhas(mascaraHash(t, null, "ab01cd02"))).toEqual([]);
    // pacote da etapa 8: a chave da fatia é o hash inteiro, que casa pelo começo (8 caracteres ou mais) ou inteiro
    const inteira = { ["ab01cd02ef031122" + "0".repeat(48)]: [10, 3], ["ab99ffffffffffff" + "0".repeat(48)]: [14] };
    expect(linhas(mascaraHash(t, inteira, "ab01cd02"))).toEqual([10, 13]);
    expect(linhas(mascaraHash(t, inteira, "ab01cd02ef031122" + "0".repeat(48)))).toEqual([10, 13]);
    expect(linhas(mascaraHash(t, inteira, "ab01cd02ef031122" + "1".repeat(48)))).toEqual([]); // outro hash com o mesmo começo de 16
  });
  it("identificador: o valor exato na fatia", () => {
    const fatia = { "12345678909": [11, 2], "98765432100": [14] };
    expect(linhas(mascaraIdentificador(t, fatia, "12345678909"))).toEqual([11, 13]);
    expect(linhas(mascaraIdentificador(t, fatia, "123"))).toEqual([]); // não é prefixo: é o valor
    expect(partirIdentificador("cpf:123:45")).toEqual({ tipo: "cpf", valor: "123:45" });
    expect(partirIdentificador("cpf:")).toBeNull();
    expect(partirIdentificador("semtipo")).toBeNull();
    expect(nomeSeguro("Chave Aleatória")).toBe("chave_aleat_ria");
  });
  it("o motor lê só a fatia que a chave pede e guarda o que leu", async () => {
    const fonte: FonteMascaras = {
      pessoa: vi.fn(async () => ({ conversas: [2], itens: [] })),
      identificador: vi.fn(async () => ({ "12345678909": [10] })),
      hash: vi.fn(async () => ({ ab01cd02ef031122: [14] })),
    };
    const motor = new MotorMascaras(fonte);
    expect(linhas(await motor.resolver(chaveMascara.pessoa(7), t))).toEqual([12]);
    expect(linhas(await motor.resolver(chaveMascara.pessoa(7), t))).toEqual([12]);
    expect(fonte.pessoa).toHaveBeenCalledTimes(1); // a segunda vem do que já foi lido
    expect(linhas(await motor.resolver(chaveMascara.identificador("cpf:12345678909"), t))).toEqual([10]);
    expect(fonte.identificador).toHaveBeenCalledWith("cpf", "12345678909");
    expect(linhas(await motor.resolver(chaveMascara.sha("ab01cd02"), t))).toEqual([14]);
    expect(fonte.hash).toHaveBeenCalledWith("ab");
    expect(fonte.pessoa).toHaveBeenCalledTimes(1);
  });
  it("fatia que o pacote não tem: ninguém passa", async () => {
    const motor = new MotorMascaras({ pessoa: async () => null, identificador: async () => null, hash: async () => null });
    expect(linhas(await motor.resolver(chaveMascara.pessoa(1), t))).toEqual([]);
    expect(linhas(await motor.resolver(chaveMascara.identificador("cpf:1"), t))).toEqual([]);
    expect(linhas(await motor.resolver(chaveMascara.identificador("semtipo"), t))).toEqual([]);
    expect(linhas(await motor.resolver(chaveMascara.sha("ab01cd02"), t))).toEqual([]);
  });
});
