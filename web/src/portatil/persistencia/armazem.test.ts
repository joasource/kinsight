// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from "vitest";

const BLOCO = (id: string) => `kinsight.pacote.${id}.estado`;
type W = Omit<Window, "Cofre"> & { COFRE_CFG?: unknown; Cofre?: unknown };
const DESCRITOR = Object.getOwnPropertyDescriptor(window, "localStorage")!; // o do jsdom, antes de o armazém trocá-lo

/** Um módulo novo (e um armazém novo) com o localStorage verdadeiro do jsdom, que o módulo guarda antes de trocá-lo. */
async function novo() {
  vi.resetModules();
  Object.defineProperty(window, "localStorage", DESCRITOR);
  const real = window.localStorage;
  const m = await import("./armazem");
  const a = m.instalarArmazem();
  return { a, real, m };
}

beforeEach(() => {
  Object.defineProperty(window, "localStorage", DESCRITOR);
  window.localStorage.clear();
  delete (window as W).COFRE_CFG;
  delete (window as W).Cofre;
});

describe("armazém do pacote", () => {
  it("guarda por pacote, num bloco só, e a visita seguinte o encontra", async () => {
    const { a, real } = await novo();
    await a.hidratar("p1");
    a.setItem("filtros", "tipos=audio");
    a.setItem("prefs", "{}");
    await a.gravar();
    expect(JSON.parse(real.getItem(BLOCO("p1"))!)).toEqual({ versao: 1, pacote: "p1", dados: { filtros: "tipos=audio", prefs: "{}" } });
    expect(real.getItem("filtros")).toBeNull(); // nada solto no localStorage do navegador

    const outra = await novo(); // outra visita: armazém vazio que lê o bloco
    await outra.a.hidratar("p1");
    expect(outra.a.getItem("filtros")).toBe("tipos=audio");
    expect(outra.a.length).toBe(2);
  });

  it("window.localStorage vira o armazém, com a cara de Storage (chaves, propriedades e delete)", async () => {
    const { a } = await novo();
    await a.hidratar("p1");
    const ls = window.localStorage;
    ls.setItem("a", "1");
    (ls as unknown as Record<string, string>).b = "2";
    expect(Object.keys(ls).sort()).toEqual(["a", "b"]);
    expect(ls.length).toBe(2);
    expect((ls as unknown as Record<string, string>).a).toBe("1");
    delete (ls as unknown as Record<string, string>).a;
    expect(ls.getItem("a")).toBeNull();
    expect(JSON.stringify(Object.entries(ls))).toBe('[["b","2"]]');
  });

  it("um pacote não vê o que o outro guardou", async () => {
    const { a } = await novo();
    await a.hidratar("p1");
    a.setItem("x", "1");
    await a.gravar();
    const outra = await novo();
    await outra.a.hidratar("p2");
    expect(outra.a.getItem("x")).toBeNull();
  });

  it("as marcações próprias passam direto para o localStorage verdadeiro (têm armazenamento e cifra próprios)", async () => {
    const { a, real } = await novo();
    await a.hidratar("p1");
    a.setItem("kinsight.marcas.v1.p1", "{}");
    expect(real.getItem("kinsight.marcas.v1.p1")).toBe("{}");
    expect(Object.keys(window.localStorage)).toEqual(["kinsight.marcas.v1.p1"]); // aparecem na enumeração, como num Storage
    window.localStorage.clear();
    expect(real.getItem("kinsight.marcas.v1.p1")).toBeNull();
  });

  it("bloco de outro pacote ou ilegível é deixado de lado, com aviso", async () => {
    const { a, real } = await novo();
    real.setItem(BLOCO("p1"), "{lixo");
    await a.hidratar("p1");
    expect(a.length).toBe(0);
    expect(a.situacao.aviso).toMatch(/não pôde ser lido/);
    real.setItem(BLOCO("p1"), JSON.stringify({ versao: 1, pacote: "outro", dados: { x: "1" } }));
    await a.hidratar("p1");
    expect(a.getItem("x")).toBeNull();
  });

  it("exportar e importar: recusa arquivo de outro pacote ou de outro tipo e troca o que estava lembrado", async () => {
    const { a } = await novo();
    await a.hidratar("p1");
    a.setItem("a", "1");
    const arquivo = a.exportar();
    expect(JSON.parse(arquivo)).toMatchObject({ formato: "kinsight-configuracao-do-pacote", pacote_id: "p1", dados: { a: "1" } });

    const b = await novo();
    await b.a.hidratar("p2");
    expect(await b.a.importar(arquivo)).toMatch(/outro pacote/);
    expect(await b.a.importar("nao json")).toMatch(/não é uma configuração/);
    expect(await b.a.importar('{"formato":"outro"}')).toMatch(/não é uma configuração/);

    const c = await novo();
    await c.a.hidratar("p1");
    c.a.setItem("velho", "1");
    expect(await c.a.importar(arquivo)).toBeNull();
    expect(c.a.getItem("a")).toBe("1");
    expect(c.a.getItem("velho")).toBeNull();
  });

  it("sem armazenamento (aba privada) vale na sessão, com aviso", async () => {
    vi.resetModules();
    const antes = DESCRITOR;
    Object.defineProperty(window, "localStorage", {
      configurable: true,
      get: () => {
        throw new Error("bloqueado");
      },
    });
    try {
      const m = await import("./armazem");
      const a = m.instalarArmazem();
      await a.hidratar("p1");
      a.setItem("x", "1");
      expect(a.getItem("x")).toBe("1");
      expect(a.situacao.persistente).toBe(false);
      expect(a.situacao.aviso).toMatch(/não guarda dados/);
    } finally {
      if (antes) Object.defineProperty(window, "localStorage", antes);
    }
  });

  describe("pacote com senha", () => {
    const cifra = {
      cifrarTexto: async (r: string, t: string) => `CIFRADO[${r}]${btoa(unescape(encodeURIComponent(t)))}`,
      decifrarTexto: async (r: string, e: string) => decodeURIComponent(escape(atob(e.replace(`CIFRADO[${r}]`, "")))),
    };

    it("o bloco vai cifrado, sem o nome de nenhum filtro em claro, e volta com a senha", async () => {
      (window as W).COFRE_CFG = {};
      (window as W).Cofre = cifra;
      const { a, real } = await novo();
      await a.hidratar("p1");
      a.setItem("filtro-secreto", "busca por Fulano");
      await a.gravar();
      const gravado = real.getItem(BLOCO("p1"))!;
      expect(gravado.startsWith("CIFRADO[estado:p1]")).toBe(true);
      expect(gravado).not.toContain("Fulano");
      const outra = await novo();
      await outra.a.hidratar("p1");
      expect(outra.a.getItem("filtro-secreto")).toBe("busca por Fulano");
    });

    it("sem como cifrar, nada é gravado e o analista é avisado", async () => {
      (window as W).COFRE_CFG = {};
      const { a, real } = await novo();
      await a.hidratar("p1");
      a.setItem("x", "segredo");
      await a.gravar();
      expect(real.getItem(BLOCO("p1"))).toBeNull();
      expect(a.situacao).toMatchObject({ persistente: false });
      expect(a.situacao.aviso).toMatch(/cifra não está disponível/);
    });
  });
});
