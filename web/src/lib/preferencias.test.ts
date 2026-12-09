// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from "vitest";

// O módulo calcula e aplica as preferências ao ser carregado, com a cópia local: cada teste o carrega de novo.
async function carregar() {
  vi.resetModules();
  return import("./preferencias");
}

describe("preferências", () => {
  beforeEach(() => localStorage.clear());

  it("abre com a cópia local (sem quebrar ao carregar) e aplica no <html>", async () => {
    localStorage.setItem(
      "kinsight-preferencias",
      JSON.stringify({
        instalacao: {},
        travas: [],
        usuario: { "aparencia.tema": "contraste", "aparencia.destaque": "ambar" },
        pc: { "aparencia.texto": 125 },
        celular: {},
      }),
    );
    const p = await carregar();
    const html = document.documentElement;
    expect(html.classList.contains("contraste")).toBe(true);
    expect(html.classList.contains("dark")).toBe(true);
    expect(html.dataset.destaque).toBe("ambar");
    expect(html.style.getPropertyValue("--k-texto")).toBe("1.25");
    expect(p.mudadas()).toContain("aparencia.tema");
  });

  it("ignora valor desconhecido e respeita a trava do admin", async () => {
    localStorage.setItem(
      "kinsight-preferencias",
      JSON.stringify({
        instalacao: { "aparencia.tema": "claro" },
        travas: ["aparencia.tema"],
        usuario: { "aparencia.tema": "escuro", "aparencia.cantos": "triangulares" },
        pc: {},
        celular: {},
      }),
    );
    const p = await carregar();
    expect(document.documentElement.classList.contains("light")).toBe(true);
    expect(p.travada("aparencia.tema")).toBe(true);
    p.definir("aparencia.tema", "contraste");
    expect(document.documentElement.classList.contains("contraste")).toBe(false);
  });

  it("guarda só a diferença do padrão", async () => {
    const p = await carregar();
    p.definir("aparencia.cantos", "retos");
    expect(JSON.parse(localStorage.getItem("kinsight-preferencias")!).usuario).toEqual({ "aparencia.cantos": "retos" });
    p.definir("aparencia.cantos", "suaves");
    expect(JSON.parse(localStorage.getItem("kinsight-preferencias")!).usuario).toEqual({});
  });

  it("listas do menu: guarda pelo conteúdo e recusa lista inválida", async () => {
    const p = await carregar();
    p.definir("navegacao.favoritos", ["rede", "vozes"]);
    expect(JSON.parse(localStorage.getItem("kinsight-preferencias")!).usuario).toEqual({ "navegacao.favoritos": ["rede", "vozes"] });
    p.definir("navegacao.favoritos", []);
    expect(JSON.parse(localStorage.getItem("kinsight-preferencias")!).usuario).toEqual({});
    p.definir("navegacao.ocultos", ["rede", "rede"]);
    p.definir("navegacao.nomes", ["explorar"]);
    expect(JSON.parse(localStorage.getItem("kinsight-preferencias")!).usuario).toEqual({});
  });

  it("listas: ordenação e filtros salvos validados", async () => {
    const p = await carregar();
    p.definir("listas.explorador.ordenacao", "llm:desc");
    p.definir("listas.conversas.ordenacao", "nome");
    p.definir("filtros.salvos", ["|Áudios|itens=audio"]);
    p.definir("filtros.salvos", ["sem separador"]);
    p.definir("listas.explorador.ordenacao", "qualquer:asc");
    expect(JSON.parse(localStorage.getItem("kinsight-preferencias")!).usuario).toEqual({
      "listas.explorador.ordenacao": "llm:desc",
      "listas.conversas.ordenacao": "nome",
      "filtros.salvos": ["|Áudios|itens=audio"],
    });
  });

  it("padrão da equipe: vale enquanto o usuário não muda, e a trava ignora o que ele mudou", async () => {
    localStorage.setItem(
      "kinsight-preferencias",
      JSON.stringify({
        instalacao: { "aparencia.destaque": "verde", "navegacao.inicio": "explorador" },
        travas: ["navegacao.inicio"],
        usuario: { "aparencia.destaque": "rosa", "navegacao.inicio": "rede" },
        pc: {},
        celular: {},
      }),
    );
    const p = await carregar();
    expect(document.documentElement.dataset.destaque).toBe("rosa");
    expect(p.valoresProprios(["aparencia.destaque", "navegacao.inicio", "aparencia.tema"])).toEqual({
      "aparencia.destaque": "rosa",
      "navegacao.inicio": "explorador",
    });
    // Voltar ao padrão leva ao da equipe, não ao do código.
    p.voltarPadrao(["aparencia.destaque"]);
    expect(document.documentElement.dataset.destaque).toBe("verde");
  });

  it("arquivo de preferências: ida e volta, e recusa o que não reconhece", async () => {
    const p = await carregar();
    const texto = await p.arquivoPreferencias({ "aparencia.tema": "claro", "navegacao.favoritos": ["rede"] }).text();
    expect(p.lerArquivoPreferencias(texto)).toEqual({ "aparencia.tema": "claro", "navegacao.favoritos": ["rede"] });
    const misturado = JSON.stringify({ tipo: "kinsight-preferencias", versao: 1, dados: { "aparencia.tema": "roxo", "x.y": 1, "aparencia.cantos": "retos" } });
    expect(p.lerArquivoPreferencias(misturado)).toEqual({ "aparencia.cantos": "retos" });
    expect(() => p.lerArquivoPreferencias("{}")).toThrow(/não é de preferências/);
    expect(() => p.lerArquivoPreferencias("não json")).toThrow(/JSON/);
  });

  it("importar respeita as travas", async () => {
    localStorage.setItem("kinsight-preferencias", JSON.stringify({ instalacao: {}, travas: ["aparencia.tema"], usuario: {}, pc: {}, celular: {} }));
    const p = await carregar();
    expect(p.importarPreferencias({ "aparencia.tema": "claro", "aparencia.cantos": "redondos" })).toBe(1);
    expect(JSON.parse(localStorage.getItem("kinsight-preferencias")!).usuario).toEqual({ "aparencia.cantos": "redondos" });
  });

  it("tema Sistema segue o aparelho (escuro ou claro) e o menu lateral começa aberto", async () => {
    const mq = (escuro: boolean) => vi.fn().mockReturnValue({ matches: escuro, addEventListener: vi.fn(), removeEventListener: vi.fn() });
    localStorage.setItem(
      "kinsight-preferencias",
      JSON.stringify({ instalacao: {}, travas: [], usuario: { "aparencia.tema": "sistema" }, pc: { "navegacao.menu": "retraido" }, celular: {} }),
    );
    window.matchMedia = mq(false) as never; // o aparelho está no tema claro
    const p = await carregar();
    expect(document.documentElement.classList.contains("light")).toBe(true);
    expect(p.lerPreferencias()["navegacao.menu"]).toBe("retraido");
    window.matchMedia = mq(true) as never;
    const q = await carregar();
    expect(document.documentElement.classList.contains("dark")).toBe(true);
    expect(q.padraoDoCodigo("navegacao.menu")).toBe("aberto");
  });
});
