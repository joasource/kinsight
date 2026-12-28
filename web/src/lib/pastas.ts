import type { Schemas } from "@/api/types";

// Árvore de pastas da página Análise (aba Fontes), sem React: o parâmetro ``pastas`` da URL, o que um clique num nó muda
// nos filtros e as linhas à vista da árvore. Um nó é (fonte, pasta); a pasta termina sempre em "/" e "" é a raiz.

/** ``so``: só o que está direto na pasta ("fonte=pasta"); sem ele, a pasta com tudo abaixo ("fonte:pasta"). */
export type Marca = { fonte: number; pasta: string; so: boolean };

/** Os dois parâmetros do mesmo filtro: fontes inteiras e pastas dentro delas (o servidor soma um ao outro). */
export type Recorte = { fontes?: string; pastas?: string };

export const chaveNo = (fonte: number, pasta: string) => `${fonte}:${pasta}`;

export function lerPastas(texto: string | undefined): Marca[] {
  const marcas: Marca[] = [];
  for (const parte of (texto ?? "").split(",")) {
    let entrada: string;
    try {
      entrada = decodeURIComponent(parte);
    } catch {
      continue; // link colado pela metade: o servidor recusa e a árvore só não marca
    }
    const m = /^(\d+)([:=])(.*)$/s.exec(entrada);
    if (!m) continue;
    const pasta = m[3] && !m[3].endsWith("/") ? `${m[3]}/` : m[3];
    marcas.push({ fonte: Number(m[1]), pasta, so: m[2] === "=" });
  }
  return marcas;
}

/** Cada entrada codificada por conta própria: o caminho pode ter vírgula, que é o que separa as entradas. */
export function gravarPastas(marcas: Marca[]): string | undefined {
  const entradas = marcas.map((m) => encodeURIComponent(`${m.fonte}${m.so ? "=" : ":"}${m.pasta}`));
  return [...new Set(entradas)].join(",") || undefined;
}

const lerIds = (texto: string | undefined) => (texto ?? "").split(",").filter(Boolean).map(Number);
const gravar = (ids: number[], marcas: Marca[]): Recorte => ({ fontes: ids.join(",") || undefined, pastas: gravarPastas(marcas) });

export function estaMarcado(f: Recorte, fonte: number, pasta: string): boolean {
  return (pasta === "" && lerIds(f.fontes).includes(fonte)) || lerPastas(f.pastas).some((m) => m.fonte === fonte && m.pasta === pasta);
}

/** O clique num nó: marcado, desmarca; novo, soma (OU). A fonte inteira usa o parâmetro ``fontes`` de sempre, então o
 *  botão Fontes da barra continua batendo. Marcar uma pasta tira o que a conteria (a fonte inteira, pastas acima),
 *  para o clique estreitar; marcar um nó com subpastas tira também o que está abaixo dele.
 *  ``inteira``: a raiz vale pela fonte toda mesmo sem subpastas (fonte fora do caso, que só o ``fontes`` mostra). */
export function alternarNo(f: Recorte, fonte: number, pasta: string, subpastas: boolean, inteira = false): Recorte {
  let ids = lerIds(f.fontes);
  let marcas = lerPastas(f.pastas);
  const dela = (m: Marca) => m.fonte === fonte;
  if (estaMarcado(f, fonte, pasta)) {
    marcas = marcas.filter((m) => !(dela(m) && m.pasta === pasta));
    if (pasta === "") ids = ids.filter((id) => id !== fonte);
    return gravar(ids, marcas);
  }
  ids = ids.filter((id) => id !== fonte);
  const comSubpastas = subpastas || (inteira && pasta === "");
  if (comSubpastas) marcas = marcas.filter((m) => !(dela(m) && (m.pasta.startsWith(pasta) || pasta.startsWith(m.pasta))));
  else marcas = marcas.filter((m) => !(dela(m) && !m.so && pasta.startsWith(m.pasta)));
  if (comSubpastas && pasta === "") ids.push(fonte);
  else marcas.push({ fonte, pasta, so: !comSubpastas });
  return gravar(ids, marcas);
}

/** A caixa "Incluir subpastas" mudou: as marcações passam para a outra forma. ``inteiras``: fontes que ficam em
 *  ``fontes`` de qualquer jeito (fora do caso). */
export function converterRecorte(f: Recorte, subpastas: boolean, inteiras: ReadonlySet<number> = new Set()): Recorte {
  const ids = lerIds(f.fontes);
  const marcas = lerPastas(f.pastas);
  if (!subpastas) {
    const raizes = ids.filter((id) => !inteiras.has(id)).map((fonte) => ({ fonte, pasta: "", so: true }));
    return gravar(
      ids.filter((id) => inteiras.has(id)),
      [...marcas.map((m) => ({ ...m, so: true })), ...raizes],
    );
  }
  const todas = [...new Set([...ids, ...marcas.filter((m) => m.pasta === "").map((m) => m.fonte)])];
  // o que já está dentro de outra marcação sai
  const resto = marcas.filter(
    (m) => !todas.includes(m.fonte) && !marcas.some((o) => o.fonte === m.fonte && o.pasta !== m.pasta && m.pasta.startsWith(o.pasta)),
  );
  return gravar(
    todas,
    resto.map((m) => ({ ...m, so: false })),
  );
}

// ─── A árvore ───────────────────────────────────────────────────────────────

export type No = { nome: string; pasta: string; n: number; diretos: number; filhos: No[] };
export type Raiz = { fonte: number; no: No };

/** Pasta sintética do servidor para o item sem caminho no relatório (vai sempre por último). */
export const SEM_CAMINHO = "(sem caminho no relatório)";

const comCaminho = (n: Schemas["NoPasta"], pai: string): No => {
  const pasta = `${pai}${n.nome}/`;
  return { nome: n.nome, pasta, n: n.n, diretos: n.diretos, filhos: n.filhos.map((f) => comCaminho(f, pasta)) };
};

const depois = (a: string, b: string) => a === SEM_CAMINHO || (b !== SEM_CAMINHO && a.toLowerCase() > b.toLowerCase());

/** A resposta do servidor com o caminho de cada nó. A pasta marcada que não veio (zerada pelos outros filtros) entra
 *  com zero, para continuar à vista e poder ser desmarcada. ``ids``: as fontes que viram raiz, na ordem. */
export function montarArvore(resposta: Schemas["PastasFonte"][], ids: number[], marcas: Marca[]): Raiz[] {
  const porFonte = new Map(resposta.map((r) => [r.fonte_id, r]));
  return ids.map((fonte) => {
    const r = porFonte.get(fonte);
    const no: No = { nome: "", pasta: "", n: r?.n ?? 0, diretos: r?.diretos ?? 0, filhos: (r?.filhos ?? []).map((f) => comCaminho(f, "")) };
    for (const m of marcas) {
      if (m.fonte !== fonte) continue;
      let atual = no;
      for (const nome of m.pasta.split("/").slice(0, -1)) {
        const pasta = `${atual.pasta}${nome}/`;
        let filho = atual.filhos.find((f) => f.pasta === pasta);
        if (!filho) {
          filho = { nome, pasta, n: 0, diretos: 0, filhos: [] };
          const i = atual.filhos.findIndex((f) => depois(f.nome, nome));
          atual.filhos.splice(i < 0 ? atual.filhos.length : i, 0, filho);
        }
        atual = filho;
      }
    }
    return { fonte, no };
  });
}

export type Linha = {
  chave: string;
  fonte: number;
  pasta: string;
  nome: string;
  /** 1 = a raiz da fonte. */
  nivel: number;
  n: number;
  no: No;
  temFilhos: boolean;
  aberto: boolean;
  marcado: boolean;
  /** Posição da linha do pai na lista (-1 na raiz). */
  pai: number;
};

/** Pastas sem item no resultado atual somem, mas a marcada (e o caminho até ela) continua. */
const filhosVisiveis = (no: No, fonte: number, marcas: Marca[]) =>
  no.filhos.filter((f) => f.n > 0 || marcas.some((m) => m.fonte === fonte && m.pasta.startsWith(f.pasta)));

/** Pastas em sequência, uma dentro da outra e sem nada mais, numa linha só ("data/…/Media"): os caminhos do Android têm
 *  uma dezena de níveis, e o recuo escondia o nome na coluna estreita. Para na pasta marcada, que precisa da sua linha. */
function juntarSequencia(no: No, fonte: number, marcas: Marca[]): { no: No; nome: string } {
  const nomes = [no.nome];
  let atual = no;
  while (atual.diretos === 0 && !marcas.some((m) => m.fonte === fonte && m.pasta === atual.pasta)) {
    const filhos = filhosVisiveis(atual, fonte, marcas);
    if (filhos.length !== 1) break;
    atual = filhos[0];
    nomes.push(atual.nome);
  }
  return { no: atual, nome: nomes.length > 2 ? `${nomes[0]}/…/${atual.nome}` : nomes.join("/") };
}

export function linhasDaArvore(raizes: Raiz[], abertos: ReadonlySet<string>, f: Recorte, subpastas: boolean): Linha[] {
  const ids = lerIds(f.fontes);
  const marcas = lerPastas(f.pastas);
  const marcadas = new Set(marcas.map((m) => chaveNo(m.fonte, m.pasta)));
  const linhas: Linha[] = [];
  const descer = (fonte: number, no: No, nome: string, nivel: number, pai: number) => {
    const chave = chaveNo(fonte, no.pasta);
    const filhos = filhosVisiveis(no, fonte, marcas);
    const aberto = filhos.length > 0 && abertos.has(chave);
    const marcado = marcadas.has(chave) || (no.pasta === "" && ids.includes(fonte));
    const i = linhas.length;
    const n = subpastas ? no.n : no.diretos;
    linhas.push({ chave, fonte, pasta: no.pasta, nome, nivel, n, no, temFilhos: filhos.length > 0, aberto, marcado, pai });
    if (!aberto) return;
    for (const filho of filhos) {
      const junto = juntarSequencia(filho, fonte, marcas);
      descer(fonte, junto.no, junto.nome, nivel + 1, i);
    }
  };
  for (const r of raizes) descer(r.fonte, r.no, r.no.nome, 1, -1);
  return linhas;
}

/** O que abrir junto com o nó: enquanto a única filha for uma pasta sem itens diretos, segue (os caminhos longos do
 *  Android, data/data/…, abririam um clique por nível). */
export function abrirEmCadeia(fonte: number, no: No): string[] {
  const chaves = [chaveNo(fonte, no.pasta)];
  let atual = no;
  for (;;) {
    const filhos = atual.filhos.filter((f) => f.n > 0);
    if (filhos.length !== 1 || filhos[0].diretos > 0) return chaves;
    atual = filhos[0];
    chaves.push(chaveNo(fonte, atual.pasta));
  }
}

/** Abertos da árvore e as marcações já vistas (o caminho até cada marcação nova se abre sozinho, uma vez: fechado
 *  depois pelo analista, fica fechado). Fica na página, para sobreviver à troca de aba. */
export type EstadoArvore = { abertos: ReadonlySet<string>; vistas: ReadonlySet<string> };
export const ARVORE_FECHADA: EstadoArvore = { abertos: new Set(), vistas: new Set() };

export function abrirMarcadas(e: EstadoArvore, pastas: string | undefined): EstadoArvore {
  const marcas = lerPastas(pastas);
  const vistas = new Set(marcas.map((m) => chaveNo(m.fonte, m.pasta)));
  if (vistas.size === e.vistas.size && [...vistas].every((v) => e.vistas.has(v))) return e;
  const abertos = new Set(e.abertos);
  for (const m of marcas) {
    if (e.vistas.has(chaveNo(m.fonte, m.pasta)) || !m.pasta) continue;
    let pai = "";
    for (const nome of m.pasta.split("/").slice(0, -1)) {
      abertos.add(chaveNo(m.fonte, pai));
      pai += `${nome}/`;
    }
  }
  return { abertos, vistas };
}
