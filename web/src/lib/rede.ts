import type { ArestaRede, CamadaRede, CaminhosRede, NoRede } from "@/api/types";

const CAMADAS_IA = new Set<CamadaRede>(["citacao", "fato"]); // inferidas pela IA (sugestão); `CAMADAS_IA` do servidor
// O "mín. itens" vale para as camadas de conversa; as outras (arquivo, agenda, Pix, IA…) aparecem sempre.
export const COM_MINIMO = new Set<CamadaRede>(["direta", "grupo", "resposta"]);

export interface FocoRede {
  no: string;
  saltos: 1 | 2;
  /** Atravessar o titular do aparelho (vizinho de todos) no 2º passo. */
  titular?: boolean;
}

type No = Pick<NoRede, "id" | "tipo" | "titular" | "comunidade">;
type Aresta = Pick<ArestaRede, "source" | "target" | "camada" | "n">;

/**
 * O pedaço da rede que a figura mostra. É o mesmo recorte do servidor (`kinsight.rede_saidas.recortar`, usado na
 * exportação e no anexo do relatório): os dois lados passam pelo mesmo caso de teste (`rede_recorte.fixture.json`).
 * A comunidade destacada só entra na exportação; na tela, os outros nós ficam apagados.
 */
export function recortarRede<N extends No, A extends Aresta>(
  dados: { nos: N[]; arestas: A[] },
  camadas: Set<CamadaRede>,
  minimo: number,
  foco: FocoRede | null,
  comunidade: number | null = null,
): { nos: N[]; arestas: A[] } {
  const arestas = dados.arestas.filter((e) => camadas.has(e.camada) && (!COM_MINIMO.has(e.camada) || e.n >= minimo));
  const usados = new Set(arestas.flatMap((e) => [e.source, e.target]));
  // Arquivo (estrela) só aparece se ligar ao menos duas pessoas visíveis.
  const pontas = new Map<string, number>();
  for (const e of arestas) if (e.source.startsWith("h:")) pontas.set(e.source, (pontas.get(e.source) ?? 0) + 1);
  let nos = dados.nos.filter((n) => (n.tipo === "conteudo" ? (pontas.get(n.id) ?? 0) >= 2 : usados.has(n.id) || n.titular));
  const ids = new Set(nos.map((n) => n.id));
  let visiveis = arestas.filter((e) => ids.has(e.source) && ids.has(e.target));
  if (foco) {
    // Rede do alvo: só quem está a até N passos dele pelas ligações visíveis (o grupo conta como um passo).
    const titulares = new Set(nos.filter((n) => n.titular).map((n) => n.id));
    const viz = new Map<string, string[]>();
    for (const e of visiveis) {
      viz.set(e.source, [...(viz.get(e.source) ?? []), e.target]);
      viz.set(e.target, [...(viz.get(e.target) ?? []), e.source]);
    }
    const dist = new Map<string, number>([[foco.no, 0]]);
    let borda = [foco.no];
    for (let d = 1; d <= foco.saltos; d++) {
      const prox: string[] = [];
      for (const x of borda)
        if (foco.titular || x === foco.no || !titulares.has(x))
          for (const y of viz.get(x) ?? [])
            if (!dist.has(y)) {
              dist.set(y, d);
              prox.push(y);
            }
      borda = prox;
    }
    nos = nos.filter((n) => dist.has(n.id));
    visiveis = visiveis.filter((e) => dist.has(e.source) && dist.has(e.target));
  }
  if (comunidade != null) {
    nos = nos.filter((n) => n.comunidade === comunidade);
    const m = new Set(nos.map((n) => n.id));
    visiveis = visiveis.filter((e) => m.has(e.source) && m.has(e.target));
  }
  return { nos, arestas: visiveis };
}

// ─── Caminho entre duas pessoas ───────────────────────────────────────────────────────────────────────────────────────────

/** Camadas que o caminho usa por padrão e o teto de passos: os mesmos de `kinsight.rede.base` (CAMADAS_CAMINHO, MAX_PASSOS_CAMINHO). */
export const MAX_PASSOS_CAMINHO = 8;

/** Custo de um passo do caminho: 1 + 0,1/log₂(itens + 2), sempre entre 1 e 1,1 (igual a `custo_passo` do servidor). */
export const custoPasso = (itens: number) => 1 + 0.1 / Math.log2(itens + 2);

type Entrada = [number, string[]];
const antes = (x: Entrada, y: Entrada) => {
  if (x[0] !== y[0]) return x[0] < y[0];
  const n = Math.min(x[1].length, y[1].length);
  for (let i = 0; i < n; i++) if (x[1][i] !== y[1][i]) return x[1][i] < y[1][i];
  return x[1].length < y[1].length;
};

/** Fila de prioridade (menor custo primeiro; empate pela lista de nós, como a tupla do Python). */
class Fila {
  private h: Entrada[] = [];
  get tamanho() {
    return this.h.length;
  }
  push(x: Entrada) {
    const h = this.h;
    h.push(x);
    let i = h.length - 1;
    while (i > 0) {
      const p = (i - 1) >> 1;
      if (!antes(h[i], h[p])) break;
      [h[i], h[p]] = [h[p], h[i]];
      i = p;
    }
  }
  pop(): Entrada {
    const h = this.h;
    const topo = h[0];
    const ultimo = h.pop()!;
    if (h.length) {
      h[0] = ultimo;
      let i = 0;
      for (;;) {
        const l = 2 * i + 1;
        const r = l + 1;
        let m = i;
        if (l < h.length && antes(h[l], h[m])) m = l;
        if (r < h.length && antes(h[r], h[m])) m = r;
        if (m === i) break;
        [h[i], h[m]] = [h[m], h[i]];
        i = m;
      }
    }
    return topo;
  }
}

const mesma = (x: string[], y: string[]) => x.length === y.length && x.every((v, i) => v === y[i]);

/**
 * Até `k` caminhos simples de `a` a `b` (Yen sobre Dijkstra), do mais barato ao mais caro. `pares` dá, para cada par de nós (a chave é
 * `x|y` com x < y), o total de itens das ligações. É a mesma conta de `menores_caminhos` (`kinsight.rede.saida`): custo somado em inteiros
 * e empate desfeito pela lista de nós; os dois lados passam pelo caso de teste `rede_caminho.fixture.json`.
 */
export function menoresCaminhos(pares: Map<string, number>, a: string, b: string, k: number): string[][] {
  const viz = new Map<string, Map<string, number>>();
  for (const [chave, n] of pares) {
    const [x, y] = chave.split("|");
    const c = Math.round(custoPasso(n) * 1e9);
    if (!viz.has(x)) viz.set(x, new Map());
    if (!viz.has(y)) viz.set(y, new Map());
    viz.get(x)!.set(y, c);
    viz.get(y)!.set(x, c);
  }
  if (a === b || !viz.has(a) || !viz.has(b)) return [];
  const custoDe = (c: string[]) => c.slice(1).reduce((s, y, i) => s + viz.get(c[i])!.get(y)!, 0);
  const dijkstra = (origem: string, nosFora: Set<string>, arestasFora: Set<string>): string[] | null => {
    const fila = new Fila();
    fila.push([0, [origem]]);
    const fechados = new Set<string>();
    while (fila.tamanho) {
      const [custo, caminho] = fila.pop();
      const no = caminho[caminho.length - 1];
      if (fechados.has(no)) continue;
      if (no === b) return caminho;
      fechados.add(no);
      for (const [v, c] of viz.get(no)!) if (!fechados.has(v) && !nosFora.has(v) && !arestasFora.has(`${no}\0${v}`)) fila.push([custo + c, [...caminho, v]]);
    }
    return null;
  };
  const primeiro = dijkstra(a, new Set(), new Set());
  if (!primeiro) return [];
  const achados = [primeiro];
  const candidatos = new Fila();
  const vistos = new Set([primeiro.join("\0")]);
  while (achados.length < k) {
    const anterior = achados[achados.length - 1];
    for (let i = 0; i < anterior.length - 1; i++) {
      const raiz = anterior.slice(0, i + 1);
      const proibidas = new Set(achados.filter((p) => mesma(p.slice(0, i + 1), raiz)).map((p) => `${p[i]}\0${p[i + 1]}`));
      const resto = dijkstra(raiz[i], new Set(raiz.slice(0, -1)), proibidas);
      if (resto) {
        const novo = [...raiz.slice(0, -1), ...resto];
        const id = novo.join("\0");
        if (!vistos.has(id)) {
          vistos.add(id);
          candidatos.push([custoDe(novo), novo]);
        }
      }
    }
    if (!candidatos.tamanho) break;
    const proximo = candidatos.pop()[1];
    if (proximo.length - 1 > MAX_PASSOS_CAMINHO) break;
    achados.push(proximo);
  }
  return achados.filter((c) => c.length - 1 <= MAX_PASSOS_CAMINHO);
}

/** O caminho do navegador: igual ao do servidor, e cada ligação traz também as conversas que a sustentam (no pacote não há itens a listar). */
export type CaminhosPortatil = Omit<CaminhosRede, "caminhos"> & {
  caminhos: (Omit<CaminhosRede["caminhos"][number], "passos"> & {
    passos: (Omit<CaminhosRede["caminhos"][number]["passos"][number], "ligacoes"> & {
      ligacoes: (CaminhosRede["caminhos"][number]["passos"][number]["ligacoes"][number] & { conversas: number[] })[];
    })[];
  })[];
};

/** `GET /api/rede/caminho` feito no navegador, sobre a rede já carregada (Caso portátil): os caminhos de `a` a `b` pelas `camadas` e, em
 * cada passo, as ligações do par (observadas antes das inferidas pela IA, a mais forte primeiro) com as conversas que as sustentam. */
export function caminhosRede(
  dados: { nos: Pick<NoRede, "id" | "label">[]; arestas: ArestaRede[] },
  a: string,
  b: string,
  camadas: string[],
  k = 4,
): CaminhosPortatil {
  const usar = new Set(camadas.filter((c) => c !== "google")); // como `CAMADAS_SEM_CAMINHO` do servidor
  const porPar = new Map<string, ArestaRede[]>();
  for (const e of dados.arestas) {
    if (!usar.has(e.camada)) continue;
    const chave = e.source < e.target ? `${e.source}|${e.target}` : `${e.target}|${e.source}`;
    porPar.set(chave, [...(porPar.get(chave) ?? []), e]);
  }
  const total = new Map([...porPar].map(([chave, es]) => [chave, es.reduce((s, e) => s + e.n, 0)]));
  const rotulo = new Map(dados.nos.map((n) => [n.id, n.label]));
  const nosNoRede = rotulo.has(a) && rotulo.has(b);
  const caminhos = nosNoRede ? menoresCaminhos(total, a, b, k) : [];
  const ids = new Set([a, b, ...caminhos.flat()]);
  return {
    a,
    b,
    rotulos: Object.fromEntries([...ids].map((id) => [id, rotulo.get(id) ?? id])),
    caminhos: caminhos.map((nos) => ({
      nos,
      passos: nos.slice(1).map((y, i) => {
        const x = nos[i];
        const es = [...(porPar.get(x < y ? `${x}|${y}` : `${y}|${x}`) ?? [])].sort(
          (p, q) => Number(CAMADAS_IA.has(p.camada)) - Number(CAMADAS_IA.has(q.camada)) || q.n - p.n,
        );
        return {
          a: x,
          b: y,
          ligacoes: es.map((e) => ({
            camada: e.camada,
            n: e.n,
            origem: CAMADAS_IA.has(e.camada) ? ("ia" as const) : ("observado" as const),
            primeiro: e.primeiro,
            ultimo: e.ultimo,
            itens: [],
            conversas: e.conversas,
          })),
        };
      }),
    })),
  };
}
