// Marcações de quem abre o pacote (21.5, commit B): marcadores próprios, postos em itens, guardados só no navegador (nada é gravado na
// pasta do pacote: o SHA256SUMS continua valendo) e separados dos marcadores do analista. Guardam apenas ids de item e o nome e a cor
// do marcador, nunca texto do item. Este módulo é puro (estado imutável, serialização, máscara); o armazenamento está em
// `armazenamentoMarcas.ts`. As teclas 1 a 9 e 0 seguem a ordem dos marcadores nas páginas de conversa (a Análise e os E-mails usam 4 a 9: `servidor/revisaoLocal.ts`).

import type { TabelaExplorador } from "./listas";

/** v2 (fase 2): o arquivo leva também o `caso` (caso_uid), para valer entre pacotes do mesmo caso. A v1 só valia no pacote que a gerou. */
export const VERSAO_MARCAS = 2;
export const COR_INICIAL = "#2F7DF6";
export const MAX_NOME = 60;
/** Teto para um arquivo importado: ninguém marca mais que o pacote tem, e um arquivo maior que isso não é de marcações. */
export const MAX_ITENS_MARCADOS = 2_000_000;

export interface MarcadorLocal {
  nome: string;
  cor: string;
  /** Só na cópia adotada de um marcador do analista: o nome original dele (para o chip dizer "era do analista" e para Restaurar achá-la). */
  origem?: string;
}
export interface MarcasLocais {
  versao: number;
  /** O pacote a que elas pertencem (`pacote_id` do manifesto). */
  pacote: string;
  marcadores: MarcadorLocal[];
  /** id do item → nomes dos marcadores dele. */
  itens: Record<string, string[]>;
  /** Nomes de marcadores do analista (`trim().toLowerCase()`) que o leitor adotou, editou ou apagou aqui: a interface os esconde da leitura
   * do pacote. A cópia dele, se houver, é o marcador local com `origem`; nome adotado sem cópia = apagado. Opcional: pacote sem edição não o grava. */
  adotados?: string[];
}
export type Resultado<T = MarcasLocais> = { ok: T } | { erro: string };

export const vazias = (pacote: string): MarcasLocais => ({ versao: VERSAO_MARCAS, pacote, marcadores: [], itens: {} });

/** A forma do nome para comparar (e a guardada em `adotados`): sem espaços nas pontas e sem diferença de caixa, como o servidor do analista. */
export const normNome = (n: string) => n.trim().toLowerCase();
const iguais = (a: string, b: string) => normNome(a) === normNome(b);
const corValida = (c: string) => /^#[0-9a-fA-F]{6}$/.test(c);

function validarNome(m: MarcasLocais, nome: string, ignorar?: string): string | null {
  const n = nome.trim();
  if (!n) return "Dê um nome ao marcador.";
  if (n.length > MAX_NOME) return `O nome tem no máximo ${MAX_NOME} letras.`;
  if (m.marcadores.some((x) => iguais(x.nome, n) && !(ignorar && iguais(x.nome, ignorar)))) return "Já existe um marcador com esse nome.";
  return null;
}

export function criarMarcador(m: MarcasLocais, nome: string, cor: string = COR_INICIAL): Resultado {
  const erro = validarNome(m, nome);
  if (erro) return { erro };
  if (!corValida(cor)) return { erro: "A cor precisa ser #RRGGBB." };
  return { ok: { ...m, marcadores: [...m.marcadores, { nome: nome.trim(), cor: cor.toUpperCase() }] } };
}

export function renomear(m: MarcasLocais, de: string, para: string): Resultado {
  if (!m.marcadores.some((x) => x.nome === de)) return { erro: "Esse marcador não existe." };
  const erro = validarNome(m, para, de);
  if (erro) return { erro };
  const novo = para.trim();
  return {
    ok: {
      ...m,
      marcadores: m.marcadores.map((x) => (x.nome === de ? { ...x, nome: novo } : x)),
      itens: Object.fromEntries(Object.entries(m.itens).map(([id, nomes]) => [id, nomes.map((n) => (n === de ? novo : n))])),
    },
  };
}

export function mudarCor(m: MarcasLocais, nome: string, cor: string): Resultado {
  if (!corValida(cor)) return { erro: "A cor precisa ser #RRGGBB." };
  if (!m.marcadores.some((x) => x.nome === nome)) return { erro: "Esse marcador não existe." };
  return { ok: { ...m, marcadores: m.marcadores.map((x) => (x.nome === nome ? { ...x, cor: cor.toUpperCase() } : x)) } };
}

export function apagarMarcador(m: MarcasLocais, nome: string): MarcasLocais {
  const itens: Record<string, string[]> = {};
  for (const [id, nomes] of Object.entries(m.itens)) {
    const resto = nomes.filter((n) => n !== nome);
    if (resto.length) itens[id] = resto;
  }
  return { ...m, marcadores: m.marcadores.filter((x) => x.nome !== nome), itens };
}

/** Põe (`pondo`) ou tira o marcador dos itens `ids`; devolve também quantos itens mudaram de fato. */
export function marcar(m: MarcasLocais, ids: Iterable<number>, nome: string, pondo: boolean): { marcas: MarcasLocais; mudaram: number } {
  if (!m.marcadores.some((x) => x.nome === nome)) return { marcas: m, mudaram: 0 };
  const itens = { ...m.itens };
  let mudaram = 0;
  for (const id of ids) {
    const k = String(id);
    const atual = itens[k] ?? [];
    const tem = atual.includes(nome);
    if (pondo === tem) continue;
    mudaram++;
    const novo = pondo ? [...atual, nome] : atual.filter((n) => n !== nome);
    if (novo.length) itens[k] = novo;
    else delete itens[k];
  }
  return mudaram ? { marcas: { ...m, itens }, mudaram } : { marcas: m, mudaram: 0 };
}

/** O marcador da tecla "1".."9" e "0" (a ordem da lista); undefined se a tecla não tem marcador. */
export function marcadorDaTecla(m: MarcasLocais, tecla: string): string | undefined {
  const i = tecla === "0" ? 9 : Number(tecla) - 1;
  return Number.isInteger(i) && i >= 0 && i < 10 ? m.marcadores[i]?.nome : undefined;
}
/** A tecla de um marcador (a posição na lista), para mostrar ao lado do nome. */
export const teclaDoMarcador = (m: MarcasLocais, nome: string): string | null => {
  const i = m.marcadores.findIndex((x) => x.nome === nome);
  return i < 0 || i > 9 ? null : String((i + 1) % 10);
};

/** Quantos itens tem cada marcador. */
export function contagem(m: MarcasLocais): Map<string, number> {
  const c = new Map<string, number>();
  for (const nomes of Object.values(m.itens)) for (const n of nomes) c.set(n, (c.get(n) ?? 0) + 1);
  return c;
}

/** As linhas da tabela que têm o marcador (`nome`); ids de item que não estão na tabela não contam. `porId` é o mapa id → linha. */
export function mascaraDoMarcador(t: TabelaExplorador, m: MarcasLocais, nome: string, porId: Map<number, number>): Uint8Array {
  const mascara = new Uint8Array(t.n);
  for (const [id, nomes] of Object.entries(m.itens)) {
    if (!nomes.includes(nome)) continue;
    const i = porId.get(Number(id));
    if (i !== undefined) mascara[i] = 1;
  }
  return mascara;
}

// ─── Marcadores do analista adotados pelo leitor ────────────────────────────────────────────────────────────────────────────────────
// O pacote não muda (SHA256SUMS): editar um marcador do analista o "adota" na primeira vez, copiando-o (nome, cor e itens) para os do leitor
// e escondendo o original da leitura. Só o que é mexido vira dele, o resto do trabalho do analista segue como veio.

export const adotado = (m: MarcasLocais, nome: string): boolean => !!m.adotados?.includes(normNome(nome));
export const conjuntoAdotados = (m: MarcasLocais): Set<string> => new Set(m.adotados ?? []);

const COR_SEM_COR = "#808080";

/** Adota o marcador do analista `analista.nome`: acrescenta a cópia no fim (as teclas dos que já existem não mudam) com os itens `ids`.
 * Idempotente: se já foi adotado devolve o mesmo estado, sem copiar de novo (o que o leitor tirou ou pôs depois vale). */
export function adotar(m: MarcasLocais, analista: { nome: string; cor?: string | null }, ids: Iterable<number>): MarcasLocais {
  if (adotado(m, analista.nome)) return m;
  const nome = analista.nome;
  const cor = analista.cor && corValida(analista.cor) ? analista.cor.toUpperCase() : COR_SEM_COR;
  const jaTem = m.marcadores.some((x) => iguais(x.nome, nome)); // defensivo: nome igual ao de um próprio (arquivo antigo): só junta os itens
  const itens: Record<string, string[]> = { ...m.itens };
  for (const id of ids) {
    const k = String(id);
    const atual = itens[k] ?? [];
    if (!atual.some((n) => iguais(n, nome))) itens[k] = [...atual, jaTem ? (m.marcadores.find((x) => iguais(x.nome, nome))?.nome ?? nome) : nome];
  }
  return {
    ...m,
    marcadores: jaTem ? m.marcadores : [...m.marcadores, { nome, cor, origem: nome }],
    itens,
    adotados: [...(m.adotados ?? []), normNome(nome)],
  };
}

/** Apaga o marcador do analista só para o leitor: some da leitura, sem cópia. O pacote não muda e Restaurar o traz de volta. */
export function esconder(m: MarcasLocais, nome: string): MarcasLocais {
  return adotado(m, nome) ? m : { ...m, adotados: [...(m.adotados ?? []), normNome(nome)] };
}

/** Devolve os marcadores do analista (`nomes`, ou todos os adotados): tira de `adotados` e descarta a cópia, com as marcas dela. Recusa o
 * nome que tem um marcador próprio comum (sem `origem`) igual, para a volta do original não se misturar com ele. */
export function restaurar(m: MarcasLocais, nomes?: string[]): Resultado {
  const alvo = new Set((nomes ?? m.adotados ?? []).map(normNome).filter((n) => adotado(m, n)));
  if (!alvo.size) return { ok: m };
  const conflito = m.marcadores.find((x) => !x.origem && alvo.has(normNome(x.nome)));
  if (conflito) return { erro: `Renomeie ou apague seu marcador “${conflito.nome}” antes de restaurar o do analista.` };
  let novo: MarcasLocais = m;
  for (const x of m.marcadores) if (x.origem && alvo.has(normNome(x.origem))) novo = apagarMarcador(novo, x.nome);
  const resto = (novo.adotados ?? []).filter((n) => !alvo.has(n));
  const { adotados: _a, ...semAdotados } = novo;
  return { ok: resto.length ? { ...semAdotados, adotados: resto } : semAdotados };
}

export const chaveMarcaLocal = (nome: string) => `minha:${nome}`;

// ─── Arquivo de marcações (cópia de segurança e jeito de passar a outro computador) ─────────────────────────────────────────────────

export const TIPO_ARQUIVO = "kinsight-marcacoes-do-pacote";
export const nomeDoArquivo = (pacote: string) => `marcacoes-${pacote}.json`;

/** O arquivo v2: `caso` é o `caso_uid` do manifesto (null em pacote antigo, que não o traz); `pacote`, o de onde as marcações saem. */
export function serializar(m: MarcasLocais, geradoEm: string = new Date().toISOString(), caso: string | null = null): string {
  return JSON.stringify(
    {
      tipo: TIPO_ARQUIVO,
      versao: VERSAO_MARCAS,
      caso,
      pacote: m.pacote,
      marcadores: m.marcadores,
      itens: m.itens,
      // só quando há: o arquivo de quem nunca editou um marcador do analista sai igual ao de antes
      ...(m.adotados?.length ? { adotados: m.adotados } : {}),
      gerado_em: geradoEm,
    },
    null,
    2,
  );
}

/** Para onde o arquivo vai: o pacote aberto e, se o manifesto o traz, o caso dele. */
export interface Destino {
  pacote: string;
  caso?: string | null;
}

/** Lê um arquivo de marcações e confere tudo antes de aceitar: o tipo, a versão, que é deste pacote, a forma de cada campo. Nunca lança. */
export function ler(texto: string, destino: string | Destino): Resultado {
  const { pacote, caso = null } = typeof destino === "string" ? { pacote: destino } : destino;
  let bruto: unknown;
  try {
    bruto = JSON.parse(texto);
  } catch {
    return { erro: "Este arquivo não é de marcações (não é JSON)." };
  }
  const o = bruto as Record<string, unknown> | null;
  if (!o || typeof o !== "object" || o.tipo !== TIPO_ARQUIVO) return { erro: "Este arquivo não é de marcações do kinsight." };
  if (o.versao !== 1 && o.versao !== VERSAO_MARCAS) return { erro: "Este arquivo é de uma versão que este pacote não entende." };
  // v1 só vale no pacote que a gerou. v2 vale em qualquer pacote do mesmo caso; sem o caso dos dois lados não há como saber, e recusa.
  if (o.versao === 1 ? o.pacote !== pacote : o.pacote !== pacote && !(typeof o.caso === "string" && caso && o.caso === caso)) {
    return {
      erro:
        o.versao === 2 && typeof o.caso === "string" && caso
          ? "Estas marcações são de outro caso e não podem ser importadas neste."
          : "Estas marcações são de outro pacote e não podem ser importadas neste.",
    };
  }
  if (!Array.isArray(o.marcadores) || typeof o.itens !== "object" || o.itens === null || Array.isArray(o.itens)) return { erro: "O arquivo está incompleto." };
  const marcadores: MarcadorLocal[] = [];
  for (const x of o.marcadores as unknown[]) {
    const mk = x as Record<string, unknown> | null;
    if (!mk || typeof mk.nome !== "string" || typeof mk.cor !== "string" || !corValida(mk.cor) || !mk.nome.trim() || mk.nome.length > MAX_NOME)
      return { erro: "Há um marcador inválido no arquivo." };
    if (marcadores.some((y) => iguais(y.nome, mk.nome as string))) return { erro: "O arquivo repete o nome de um marcador." };
    const origem = typeof mk.origem === "string" && mk.origem.trim() && mk.origem.length <= MAX_NOME ? mk.origem.trim() : undefined;
    marcadores.push({ nome: mk.nome.trim(), cor: mk.cor.toUpperCase(), ...(origem ? { origem } : {}) });
  }
  let adotados: string[] | undefined;
  if (o.adotados !== undefined) {
    if (!Array.isArray(o.adotados) || o.adotados.some((n) => typeof n !== "string" || n.length > MAX_NOME)) return { erro: "O arquivo está incompleto." };
    adotados = [...new Set((o.adotados as string[]).map(normNome).filter(Boolean))];
  }
  const itens: Record<string, string[]> = {};
  const entradas = Object.entries(o.itens as Record<string, unknown>);
  if (entradas.length > MAX_ITENS_MARCADOS) return { erro: "O arquivo tem itens demais." };
  for (const [id, nomes] of entradas) {
    if (!/^\d+$/.test(id) || !Array.isArray(nomes)) return { erro: "Há um item inválido no arquivo." };
    const validos = (nomes as unknown[]).filter((n): n is string => typeof n === "string" && marcadores.some((mk) => mk.nome === n));
    if (validos.length !== nomes.length) return { erro: "Um item usa um marcador que o arquivo não define." };
    if (validos.length) itens[id] = [...new Set(validos)];
  }
  // a cópia adotada só faz sentido com o original escondido: a origem sempre entra em `adotados`
  const todos = new Set([...(adotados ?? []), ...marcadores.flatMap((x) => (x.origem ? [normNome(x.origem)] : []))]);
  return { ok: { versao: VERSAO_MARCAS, pacote, marcadores, itens, ...(todos.size ? { adotados: [...todos] } : {}) } };
}

// ─── Importar o arquivo de outro pacote do mesmo caso (fase 5): prévia e junção ────────────────────────────────────────────────────

export interface PreviaImportacao {
  /** Marcadores do arquivo que não existem aqui: entram com a cor do arquivo. */
  novos: { nome: string; cor: string; itens: number }[];
  /** Marcadores de mesmo nome (sem diferença de caixa): juntam-se ao daqui, que mantém nome e cor; `itens` = marcas que ainda não estavam. */
  juntam: { nome: string; itens: number }[];
  /** Marcadores do arquivo com o nome de um marcador do analista: não entram (o chip se confundiria), nem as marcas deles. */
  recusados: string[];
  /** Marcas de itens que este pacote não leva (recorte diferente): ficam de fora. */
  foraDoPacote: number;
}

/** Os itens do arquivo que contam: só os que este pacote leva (`idsPacote`). Vazio de `idsPacote` = não conferir (usado nos testes). */
function marcasQueEntram(atual: MarcasLocais, entrada: MarcasLocais, nomesAnalista: string[], idsPacote: Set<number> | null) {
  const ana = new Set(nomesAnalista.map((n) => n.trim().toLowerCase()));
  const aqui = new Map(atual.marcadores.map((m) => [m.nome.trim().toLowerCase(), m.nome]));
  const recusados = entrada.marcadores.filter((m) => ana.has(m.nome.trim().toLowerCase())).map((m) => m.nome);
  const nomeAqui = (n: string) => aqui.get(n.trim().toLowerCase()) ?? n;
  const pares = new Map<string, Set<string>>(); // nome final → ids novos
  let fora = 0;
  for (const [id, nomes] of Object.entries(entrada.itens)) {
    for (const n of nomes) {
      if (recusados.includes(n)) continue;
      if (idsPacote && !idsPacote.has(Number(id))) {
        fora++;
        continue;
      }
      const final = nomeAqui(n);
      if ((atual.itens[id] ?? []).includes(final)) continue;
      if (!pares.has(final)) pares.set(final, new Set());
      pares.get(final)!.add(id);
    }
  }
  return { recusados, nomeAqui, pares, fora, aqui };
}

export function previaImportacao(atual: MarcasLocais, entrada: MarcasLocais, nomesAnalista: string[], idsPacote: Set<number> | null = null): PreviaImportacao {
  const { recusados, nomeAqui, pares, fora, aqui } = marcasQueEntram(atual, entrada, nomesAnalista, idsPacote);
  const novos: PreviaImportacao["novos"] = [];
  const juntam: PreviaImportacao["juntam"] = [];
  for (const m of entrada.marcadores) {
    if (recusados.includes(m.nome)) continue;
    const itens = pares.get(nomeAqui(m.nome))?.size ?? 0;
    if (aqui.has(m.nome.trim().toLowerCase())) juntam.push({ nome: nomeAqui(m.nome), itens });
    else novos.push({ nome: m.nome, cor: m.cor, itens });
  }
  return { novos, juntam, recusados, foraDoPacote: fora };
}

/** O resultado da junção (sem tirar nada do que já há). A ordem dos marcadores daqui não muda; os novos entram no fim. */
export function importarMarcas(atual: MarcasLocais, entrada: MarcasLocais, nomesAnalista: string[], idsPacote: Set<number> | null = null): MarcasLocais {
  const { recusados, pares, aqui } = marcasQueEntram(atual, entrada, nomesAnalista, idsPacote);
  // Só acrescenta: `adotados` do arquivo não entra (a escolha de esconder é de cada navegador) e o que vem não leva `origem`: é marcador comum.
  const novos = entrada.marcadores.filter((m) => !recusados.includes(m.nome) && !aqui.has(m.nome.trim().toLowerCase())).map(({ origem: _o, ...m }) => m);
  const marcadores = [...atual.marcadores, ...novos];
  const itens: Record<string, string[]> = Object.fromEntries(Object.entries(atual.itens).map(([id, ns]) => [id, [...ns]]));
  for (const [nome, ids] of [...pares].sort(([a], [b]) => a.localeCompare(b))) for (const id of ids) (itens[id] ??= []).push(nome);
  return { ...atual, marcadores, itens };
}

// ─── Painel "Meus marcadores" ───────────────────────────────────────────────────────────────────────────────────────────────────────

export interface LinhaMarcada {
  id: number;
  ts: string;
  conversa: number;
  previa: string;
}
export interface GrupoMarcado {
  marcador: MarcadorLocal;
  /** Quantos itens o marcador tem de fato neste pacote (ids que o pacote não leva não contam). */
  total: number;
  /** Os primeiros `limite`, do mais antigo ao mais novo (empate pelo id: a ordem não muda de uma abertura para outra). */
  linhas: LinhaMarcada[];
}

/** Cada marcador próprio com os seus itens, lidos da tabela do Explorador (só quando o painel abre). */
export function gruposMarcados(t: TabelaExplorador, m: MarcasLocais, limite = 200): GrupoMarcado[] {
  const porId = new Map<number, number>();
  for (let i = 0; i < t.n; i++) porId.set(t.id[i], i);
  const linhasDe = new Map<string, number[]>();
  for (const [id, nomes] of Object.entries(m.itens)) {
    const i = porId.get(Number(id));
    if (i === undefined) continue;
    for (const n of nomes) (linhasDe.get(n) ?? linhasDe.set(n, []).get(n)!).push(i);
  }
  return m.marcadores.map((marcador) => {
    const idx = (linhasDe.get(marcador.nome) ?? []).sort((a, b) => (t.ts[a] < t.ts[b] ? -1 : t.ts[a] > t.ts[b] ? 1 : t.id[a] - t.id[b]));
    return {
      marcador,
      total: idx.length,
      linhas: idx.slice(0, limite).map((i) => ({ id: t.id[i], ts: t.ts[i], conversa: t.conv[i], previa: t.previa[i] })),
    };
  });
}
