import { describe, expect, it } from "vitest";
import { type MetaExplorador, juntarBlocos } from "./listas";
import {
  TIPO_ARQUIVO,
  adotado,
  adotar,
  apagarMarcador,
  contagem,
  criarMarcador,
  esconder,
  ler,
  marcadorDaTecla,
  marcar,
  mascaraDoMarcador,
  mudarCor,
  nomeDoArquivo,
  renomear,
  restaurar,
  serializar,
  teclaDoMarcador,
  vazias,
  type MarcasLocais,
} from "./marcasLocais";

const ok = (r: { ok: MarcasLocais } | { erro: string }): MarcasLocais => {
  if ("erro" in r) throw new Error(r.erro);
  return r.ok;
};
const base = (): MarcasLocais => ok(criarMarcador(ok(criarMarcador(vazias("p1"), "Suspeito", "#c80000")), "Conferir"));

describe("marcações de quem abre o pacote", () => {
  it("cria marcadores com nome único (sem diferença de caixa), cor válida e limite de tamanho", () => {
    const m = base();
    expect(m.marcadores).toEqual([
      { nome: "Suspeito", cor: "#C80000" },
      { nome: "Conferir", cor: "#2F7DF6" },
    ]);
    expect(criarMarcador(m, "  suspeito ")).toEqual({ erro: "Já existe um marcador com esse nome." });
    expect(criarMarcador(m, "   ")).toEqual({ erro: "Dê um nome ao marcador." });
    expect(criarMarcador(m, "x".repeat(61))).toEqual({ erro: "O nome tem no máximo 60 letras." });
    expect(criarMarcador(m, "Novo", "vermelho")).toEqual({ erro: "A cor precisa ser #RRGGBB." });
  });
  it("põe e tira em vários itens e diz quantos mudaram; o estado anterior não é alterado", () => {
    const m = base();
    const a = marcar(m, [1, 2, 3], "Suspeito", true);
    expect(a.mudaram).toBe(3);
    expect(m.itens).toEqual({}); // imutável
    const b = marcar(a.marcas, [3, 4], "Suspeito", true);
    expect(b.mudaram).toBe(1); // o 3 já tinha
    const c = marcar(b.marcas, [1, 9], "Suspeito", false);
    expect(c.mudaram).toBe(1); // o 9 nunca teve
    expect(c.marcas.itens).toEqual({ "2": ["Suspeito"], "3": ["Suspeito"], "4": ["Suspeito"] });
    expect(marcar(m, [1], "Inexistente", true).mudaram).toBe(0);
    expect(contagem(marcar(c.marcas, [2], "Conferir", true).marcas)).toEqual(
      new Map([
        ["Suspeito", 3],
        ["Conferir", 1],
      ]),
    );
  });
  it("renomear leva os itens junto; apagar tira de todos; a cor muda sem mexer nos itens", () => {
    let m = marcar(base(), [1, 2], "Suspeito", true).marcas;
    m = ok(renomear(m, "Suspeito", "Alvo"));
    expect(m.itens["1"]).toEqual(["Alvo"]);
    expect(renomear(m, "Alvo", "conferir")).toEqual({ erro: "Já existe um marcador com esse nome." });
    expect(ok(renomear(m, "Alvo", "ALVO")).marcadores[0].nome).toBe("ALVO"); // só a caixa: vale
    expect(ok(mudarCor(m, "Alvo", "#00ff00")).marcadores[0].cor).toBe("#00FF00");
    const sem = apagarMarcador(m, "Alvo");
    expect(sem.marcadores.map((x) => x.nome)).toEqual(["Conferir"]);
    expect(sem.itens).toEqual({});
  });
  it("as teclas seguem a ordem da lista (1 a 9 e 0)", () => {
    let m = vazias("p1");
    for (let i = 1; i <= 11; i++) m = ok(criarMarcador(m, `M${i}`));
    expect(marcadorDaTecla(m, "1")).toBe("M1");
    expect(marcadorDaTecla(m, "9")).toBe("M9");
    expect(marcadorDaTecla(m, "0")).toBe("M10");
    expect(marcadorDaTecla(base(), "5")).toBeUndefined();
    expect(marcadorDaTecla(m, "x")).toBeUndefined();
    expect(teclaDoMarcador(m, "M10")).toBe("0");
    expect(teclaDoMarcador(m, "M11")).toBeNull(); // só os dez primeiros têm tecla
  });
  it("exporta e importa; recusa arquivo de outro pacote, de outro tipo e inválido", () => {
    const m = marcar(base(), [5, 6], "Conferir", true).marcas;
    const arquivo = serializar(m, "2026-11-12T00:00:00Z");
    expect(JSON.parse(arquivo)).toMatchObject({ tipo: TIPO_ARQUIVO, versao: 2, caso: null, pacote: "p1", gerado_em: "2026-11-12T00:00:00Z" });
    expect(ok(ler(arquivo, "p1"))).toEqual(m);
    expect(ler(arquivo, "outro")).toEqual({ erro: "Estas marcações são de outro pacote e não podem ser importadas neste." });
    expect(ler("isto não é json", "p1")).toEqual({ erro: "Este arquivo não é de marcações (não é JSON)." });
    expect(ler(JSON.stringify({ tipo: "outra-coisa" }), "p1")).toEqual({ erro: "Este arquivo não é de marcações do kinsight." });
    expect(ler(JSON.stringify({ ...JSON.parse(arquivo), versao: 9 }), "p1")).toEqual({ erro: "Este arquivo é de uma versão que este pacote não entende." });
    expect("erro" in ler(JSON.stringify({ ...JSON.parse(arquivo), itens: { "5": ["Fantasma"] } }), "p1")).toBe(true); // marcador que o arquivo não define
    expect("erro" in ler(JSON.stringify({ ...JSON.parse(arquivo), itens: { abc: ["Conferir"] } }), "p1")).toBe(true);
    expect("erro" in ler(JSON.stringify({ ...JSON.parse(arquivo), marcadores: [{ nome: "A", cor: "azul" }] }), "p1")).toBe(true);
    expect(
      "erro" in
        ler(
          JSON.stringify({
            ...JSON.parse(arquivo),
            marcadores: [
              { nome: "A", cor: "#000000" },
              { nome: "a", cor: "#111111" },
            ],
          }),
          "p1",
        ),
    ).toBe(true);
    expect(nomeDoArquivo("p1")).toBe("marcacoes-p1.json");
  });
  it("v2 vale em outro pacote do mesmo caso e é recusado em outro caso; a v1 continua valendo só no próprio pacote", () => {
    const m = marcar(base(), [5], "Conferir", true).marcas;
    const arquivo = serializar(m, "2026-11-12T00:00:00Z", "caso-A");
    const aqui = ok(ler(arquivo, { pacote: "p2", caso: "caso-A" }));
    expect(aqui).toEqual({ ...m, pacote: "p2" });
    expect(ler(arquivo, { pacote: "p2", caso: "caso-B" })).toEqual({ erro: "Estas marcações são de outro caso e não podem ser importadas neste." });
    expect("erro" in ler(arquivo, { pacote: "p2" })).toBe(true); // pacote sem caso_uid: não dá para saber
    const v1 = JSON.stringify({ tipo: TIPO_ARQUIVO, versao: 1, pacote: "p1", marcadores: m.marcadores, itens: m.itens });
    expect(ok(ler(v1, { pacote: "p1", caso: "caso-A" })).itens).toEqual(m.itens);
    expect("erro" in ler(v1, { pacote: "p2", caso: "caso-A" })).toBe(true);
  });
  it("o arquivo guarda ids e nomes do marcador, nunca texto de item", () => {
    const texto = serializar(marcar(base(), [5], "Conferir", true).marcas);
    expect(Object.keys(JSON.parse(texto)).sort()).toEqual(["caso", "gerado_em", "itens", "marcadores", "pacote", "tipo", "versao"]);
  });

  const meta: MetaExplorador = {
    total: 4,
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
    pessoas: [],
    identificadores_itens: false,
    hashes: false,
    com_midia: 0,
    conversas: { "1": "A" },
  };
  const t = juntarBlocos(meta, [
    {
      ts: ["", "", "", ""],
      id: [10, 11, 12, 13],
      conv: [1, 1, 1, 1],
      tipo: [0, 0, 0, 0],
      app: [0, 0, 0, 0],
      de: [0, 0, 0, 0],
      tit: [0, 0, 0, 0],
      rel: [null, null, null, null],
      apag: [0, 0, 0, 0],
      anexo: [0, 0, 0, 0],
      marc: [[], [], [], []],
      previa: ["a", "b", "c", "d"],
      arq: [null, null, null, null],
    },
  ]);
  const porId = new Map(t.id.map((id, i) => [id, i]));
  it("a máscara de um marcador vira as linhas da tabela (ids de fora da tabela não contam) ", () => {
    const m = marcar(base(), [11, 13, 999], "Suspeito", true).marcas;
    const mascara = mascaraDoMarcador(t, m, "Suspeito", porId);
    expect([...mascara]).toEqual([0, 1, 0, 1]);
  });
});

import { importarMarcas, previaImportacao } from "./marcasLocais";

describe("importar marcações de outro pacote do mesmo caso", () => {
  const entrada = (): MarcasLocais => ({
    versao: 2,
    pacote: "p2",
    marcadores: [
      { nome: "suspeito", cor: "#111111" },
      { nome: "Novo", cor: "#222222" },
      { nome: "Do analista", cor: "#333333" },
    ],
    itens: { "1": ["suspeito", "Novo"], "2": ["Do analista"], "9": ["Novo"] },
  });
  const atual = (): MarcasLocais => ({ ...base(), itens: { "1": ["Suspeito"] } });

  it("a prévia separa novos, juntados, recusados (nome do analista) e marcas de itens fora do pacote", () => {
    const p = previaImportacao(atual(), entrada(), ["Do Analista"], new Set([1, 2]));
    expect(p.novos).toEqual([{ nome: "Novo", cor: "#222222", itens: 1 }]);
    expect(p.juntam).toEqual([{ nome: "Suspeito", itens: 0 }]);
    expect(p.recusados).toEqual(["Do analista"]);
    expect(p.foraDoPacote).toBe(1);
  });
  it("junta sem tirar nada: mantém nome e cor daqui, acrescenta os novos no fim e não repete marcas", () => {
    const r = importarMarcas(atual(), entrada(), ["Do analista"], new Set([1, 2]));
    expect(r.marcadores.map((m) => m.nome)).toEqual(["Suspeito", "Conferir", "Novo"]);
    expect(r.marcadores[0].cor).toBe("#C80000");
    expect(r.itens).toEqual({ "1": ["Suspeito", "Novo"] });
  });
});

import { importarMarcas as importar } from "./marcasLocais";

describe("marcadores do analista adotados", () => {
  const adotada = () => adotar(base(), { nome: "Pagamento", cor: "#c80000" }, [10, 11]);

  it("adotar copia o marcador no fim (as teclas não mudam), com a cor em maiúsculas, a origem e os itens; é idempotente", () => {
    const m = adotada();
    expect(m.marcadores.map((x) => x.nome)).toEqual(["Suspeito", "Conferir", "Pagamento"]);
    expect(m.marcadores[2]).toEqual({ nome: "Pagamento", cor: "#C80000", origem: "Pagamento" });
    expect(m.itens).toEqual({ "10": ["Pagamento"], "11": ["Pagamento"] });
    expect(m.adotados).toEqual(["pagamento"]);
    expect(adotado(m, "  PAGAMENTO ")).toBe(true);
    expect(marcadorDaTecla(m, "1")).toBe("Suspeito");
    expect(adotar(m, { nome: "Pagamento", cor: "#000000" }, [12])).toBe(m); // já adotado: nada se copia de novo
  });
  it("cor nula ou inválida cai no cinza", () => {
    expect(adotar(base(), { nome: "X", cor: null }, []).marcadores[2].cor).toBe("#808080");
    expect(adotar(base(), { nome: "X", cor: "vermelho" }, []).marcadores[2].cor).toBe("#808080");
  });
  it("esconder só acrescenta o nome a adotados, sem cópia", () => {
    const m = esconder(base(), "Pagamento");
    expect(m.adotados).toEqual(["pagamento"]);
    expect(m.marcadores).toEqual(base().marcadores);
    expect(esconder(m, "pagamento")).toBe(m);
  });
  it("restaurar tira de adotados e apaga a cópia (mesmo renomeada) com as marcas dela; recusa se há marcador próprio com o nome", () => {
    const renomeada = ok(renomear(adotada(), "Pagamento", "Dinheiro"));
    const r = ok(restaurar(renomeada));
    expect(r.adotados).toBeUndefined();
    expect(r.marcadores.map((x) => x.nome)).toEqual(["Suspeito", "Conferir"]);
    expect(r.itens).toEqual({});
    expect(ok(restaurar(esconder(base(), "Pagamento"), ["Pagamento"])).adotados).toBeUndefined();
    const conflito = ok(renomear(adotada(), "Pagamento", "Dinheiro"));
    const comProprio = ok(criarMarcador(conflito, "Pagamento")); // aceito: o original está escondido
    expect(restaurar(comProprio)).toEqual({ erro: expect.stringContaining("Renomeie ou apague") });
  });
  it("o arquivo volta com adotados e origem; sem adotados sai igual ao de antes; adotados malformado é erro", () => {
    const m = adotada();
    const volta = ok(ler(serializar(m), "p1"));
    expect(volta.adotados).toEqual(["pagamento"]);
    expect(volta.marcadores[2].origem).toBe("Pagamento");
    const sem = JSON.parse(serializar(base(), "t", null));
    expect(Object.keys(sem)).toEqual(["tipo", "versao", "caso", "pacote", "marcadores", "itens", "gerado_em"]);
    const bruto = JSON.parse(serializar(m));
    for (const ruim of ["x", [1], ["a".repeat(61)]])
      expect(ler(JSON.stringify({ ...bruto, adotados: ruim }), "p1")).toEqual({ erro: "O arquivo está incompleto." });
    // adotados repetido e com caixa: normaliza; a origem da cópia entra sozinha
    const norm = ok(ler(JSON.stringify({ ...bruto, adotados: [" PAGAMENTO", "pagamento"] }), "p1"));
    expect(norm.adotados).toEqual(["pagamento"]);
    expect(ok(ler(JSON.stringify({ ...bruto, adotados: undefined }), "p1")).adotados).toEqual(["pagamento"]);
  });
  it("importar só acrescenta: ignora adotados do arquivo e tira a origem dos marcadores que entram", () => {
    const entrada = adotada();
    const r = importar(base(), { ...entrada, pacote: "p2" }, [], null);
    expect(r.adotados).toBeUndefined();
    expect(r.marcadores[2]).toEqual({ nome: "Pagamento", cor: "#C80000" });
  });
});

import { gruposMarcados } from "./marcasLocais";

describe("painel Meus marcadores", () => {
  // só as colunas que o painel lê
  const t = {
    n: 4,
    id: [10, 11, 12, 13],
    ts: ["2026-01-02 10:00", "2026-01-01 09:00", "2026-01-01 09:00", "2026-01-03 08:00"],
    conv: [1, 1, 2, 2],
    previa: ["a", "b", "c", "d"],
  };
  const m: MarcasLocais = { ...base(), itens: { "10": ["Suspeito"], "11": ["Suspeito", "Conferir"], "12": ["Suspeito"], "99": ["Suspeito"] } };

  it("agrupa por marcador, do mais antigo ao mais novo (empate pelo id), e ignora itens que o pacote não leva", () => {
    const g = gruposMarcados(t as never, m);
    expect(g.map((x) => [x.marcador.nome, x.total])).toEqual([
      ["Suspeito", 3],
      ["Conferir", 1],
    ]);
    expect(g[0].linhas.map((l) => l.id)).toEqual([11, 12, 10]);
  });
  it("corta a lista no limite, mas o total continua inteiro", () => {
    const g = gruposMarcados(t as never, m, 2);
    expect(g[0].linhas).toHaveLength(2);
    expect(g[0].total).toBe(3);
  });
});
