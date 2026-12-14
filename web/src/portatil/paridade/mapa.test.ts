/// <reference types="vite/client" />
// Teste de paridade (etapa 0 da seção 22): a interface não pode ganhar função sem uma classe em `mapa.ts`, e o mapa não pode
// guardar o que já saiu da interface. Lê o código-fonte da Análise e dos componentes que ela monta.
import { describe, expect, it } from "vitest";
import { CHAVES } from "@/lib/filtros";
import { FILTROS as PRONTOS, PRONTOS_SEM_DADO } from "../servidor/combinado";
import { API, API_EMAILS, FILTROS, PAINEIS, PREFERENCIAS } from "./mapa";

/** Código da página Análise e do que ela usa para filtrar, selecionar, marcar e abrir itens (lido como texto, sem tipos do Node). */
const fontes = import.meta.glob(
  [
    "/src/pages/Analise.tsx",
    "/src/pages/analise/*.{ts,tsx}",
    "!/src/pages/analise/*.test.*",
    "!/src/pages/analise/fixtures.ts",
    "/src/components/{FilterBar,FiltroCampos,FiltroCombinado,ComboFiltro,BotaoFiltroRapido,FiltrosSalvos,FiltrosAtivos,SecoesFiltro,CaixaBusca,AcoesLote,Marcadores,GerenciadorMarcadores,Processar,IrParaItem,Layout,Tarefas,Rostos,FiltroRosto,TextoMidia}.tsx",
    "/src/lib/{filtros,marcadores,fontes,atalhos,analise,preferencias}.ts",
    "/src/lib/{llm,caso,auth}.tsx",
  ],
  { query: "?raw", import: "default", eager: true },
) as Record<string, string>;
const codigo = Object.values(fontes).join("\n");

const python = Object.values(
  import.meta.glob("../../../../src/kinsight/filtros_prontos.py", { query: "?raw", import: "default", eager: true }) as Record<string, string>,
)[0];

/** Os prontos do servidor: id e parâmetros, lidos de `FILTROS` em filtros_prontos.py. */
function prontosDoServidor(): [string, Record<string, string>][] {
  const lista = python.slice(python.indexOf("FILTROS:"), python.indexOf("def valor"));
  const re = /\(\s*"([a-z-]+)",\s*"[^"]*",[\s\S]*?(\{[^}]*\}),\s*(?:None|"EXISTS)/g;
  return [...lista.matchAll(re)].map((m) => [m[1], JSON.parse(m[2]) as Record<string, string>]);
}

/** Pontos da API: `api.get/post/put/patch/delete(...)` e `useQuery` com caminho literal (parâmetros viram `{}`). */
export function pontosDaApi(texto: string): string[] {
  const achados = new Set<string>();
  const re = /api\.(get|post|put|patch|delete)\s*(?:<[^(]*?>)?\(\s*(["`])(\/[^"`?]*)/g;
  for (const m of texto.matchAll(re)) {
    // `/audios/combinado${query}`: a interpolação colada ao nome é a query, não um parâmetro de caminho.
    const caminho = m[3]
      .replace(/([a-z-])\$\{.*$/, "$1")
      .replace(/\$\{[^}]*\}/g, "{}")
      .replace(/\/+$/, "");
    // Administração e conta não são da Análise (aparecem em lib/preferencias.ts, que também guarda as preferências do usuário).
    if (/^\/(admin|usuarios)\b/.test(caminho)) continue;
    achados.add(`${m[1].toUpperCase()} ${caminho}`);
  }
  return [...achados].sort();
}

describe("paridade Análise ao vivo × pacote", () => {
  it("toda chave de filtro tem classe, e o mapa não guarda chave que saiu", () => {
    expect(Object.keys(FILTROS).sort()).toEqual([...CHAVES].sort());
  });

  it("todo ponto da API usado pela Análise tem classe e etapa", () => {
    const achados = pontosDaApi(codigo);
    expect(achados.length).toBeGreaterThan(10);
    expect(achados.filter((p) => !(p in API))).toEqual([]);
  });

  it("o mapa não guarda ponto da API que a interface deixou de usar", () => {
    const achados = new Set(pontosDaApi(codigo));
    const faltam = Object.keys(API).filter((p) => !achados.has(p));
    expect(faltam).toEqual([]);
  });

  it("toda preferência analise.* usada tem classe, e o mapa não guarda a que saiu", () => {
    const usadas = new Set([...codigo.matchAll(/["'`](analise\.[a-z.]+)["'`]/g)].map((m) => m[1]));
    expect([...usadas].filter((p) => !(p in PREFERENCIAS)).sort()).toEqual([]);
    expect(Object.keys(PREFERENCIAS).filter((p) => !usadas.has(p))).toEqual([]);
  });

  it("ponto que o pacote responde (B/C) tem etapa; o D não tem", () => {
    for (const [p, v] of Object.entries(API)) {
      if (v.classe === "D") expect(v.etapa, p).toBeNull();
      else expect(v.etapa, p).not.toBeNull();
    }
  });

  it("todo filtro pronto do servidor está no pacote ou registrado como fora, com os mesmos parâmetros e na mesma ordem", () => {
    const servidor = prontosDoServidor();
    expect(servidor.length).toBe((python.match(/^ {8}"[a-z-]+",$|^ {4}\("[a-z-]+",/gm) ?? []).length);
    const fora = new Set(PRONTOS_SEM_DADO.map((p) => p.id));
    expect(PRONTOS.map(([id]) => id).filter((id) => fora.has(id))).toEqual([]);
    expect(PRONTOS.map(([id, , , filtros]) => [id, filtros])).toEqual(servidor.filter(([id]) => !fora.has(id)));
    expect([...fora].filter((id) => !servidor.some(([x]) => x === id))).toEqual([]);
  });

  it("os painéis têm classe e nota", () => {
    for (const [n, v] of Object.entries(PAINEIS)) {
      expect(["A", "B", "C", "D"], n).toContain(v.classe);
      expect(v.nota, n).not.toBe("");
    }
  });
});

describe("paridade da página E-mails × pacote", () => {
  const paginas = import.meta.glob(["/src/pages/Emails.tsx", "/src/pages/emails/*.{ts,tsx}", "!/src/pages/emails/*.test.*"], {
    query: "?raw",
    import: "default",
    eager: true,
  }) as Record<string, string>;
  it("todo ponto da API usado pelos E-mails tem classe, e o mapa não guarda ponto que saiu", () => {
    expect(pontosDaApi(Object.values(paginas).join("\n"))).toEqual(Object.keys(API_EMAILS).sort());
  });
});
