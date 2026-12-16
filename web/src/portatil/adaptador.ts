// Adaptador de dados do Caso portátil: no lugar do servidor, `fetch("/api/...")` é respondido com o que o exportador
// gravou no pacote (dados/*.js → window.K.dados[chave]). O código das páginas é o mesmo da interface; só a origem da
// resposta muda. Nada sai da máquina: o que não é /api/ passa para o fetch de verdade (que a CSP do pacote barra).

import { semAcento } from "@/lib/busca";
import type { ListaIdentificadores } from "@/api/types";
import { responderAnalise, responderEscritaAnalise } from "./servidor";
import { responderEmails } from "./emails";
import { responderAcervos } from "./acervos";
import { responderAoVivo, usarFetchOriginal } from "./aoVivo";
import { filtrarFatos, filtrarFios, filtrarIdentificadores, filtrarLinha } from "./listas";

const CHAVE_PREFERENCIAS = "kinsight.pacote.preferencias";
const CACHE_DA_INTERFACE = "kinsight-preferencias"; // `CACHE` em lib/preferencias.ts
type CamadaPref = Record<string, unknown>;

/** As preferências lembradas neste pacote, no formato do GET /preferencias (sem padrão da instalação nem travas). */
export function lerPreferencias(): { instalacao: CamadaPref; travas: string[]; usuario: CamadaPref; pc: CamadaPref; celular: CamadaPref } {
  let g: Partial<Record<"usuario" | "pc" | "celular", CamadaPref>> = {};
  try {
    // A interface grava a cópia das preferências (`kinsight-preferencias`, no mesmo formato) na hora, a cada mudança; o PUT só sai
    // depois de uma pausa e se perderia com a página fechando logo. A cópia, que é gravada já, vale mais que o PUT.
    g = JSON.parse(localStorage.getItem(CACHE_DA_INTERFACE) ?? localStorage.getItem(CHAVE_PREFERENCIAS) ?? "{}");
  } catch {
    /* ilegível: volta ao padrão */
  }
  return { instalacao: {}, travas: [], usuario: g.usuario ?? {}, pc: g.pc ?? {}, celular: g.celular ?? {} };
}

function guardarPreferencias(escopo: string, dados: CamadaPref) {
  const atual = lerPreferencias();
  const novo = { usuario: atual.usuario, pc: atual.pc, celular: atual.celular, [escopo]: dados };
  try {
    localStorage.setItem(CHAVE_PREFERENCIAS, JSON.stringify(novo));
  } catch {
    /* sem armazenamento: vale na sessão (o armazém avisa) */
  }
}

// O id não pode ser 0: a interface só carrega as preferências de quem tem id (lib/auth.tsx).
const USUARIO = { id: 1, login: "leitor", nome: "Leitor do pacote", papel: "usuario" };

/** O caminho da API num endereço qualquer (`/api/x`, `file:///C:/pasta/api/x`…) ou null se não for da API. Em `file://`
 * um `/api/x` absoluto resolve para a raiz do disco (no Windows, `/C:/api/x`), então se procura o `/api/` no fim. */
export function caminhoDaApi(href: string): { caminho: string; busca: string } | null {
  let url: URL;
  try {
    url = new URL(href, "file:///");
  } catch {
    return null;
  }
  if (url.protocol !== "file:" && !href.startsWith("/")) return null; // endereço de fora: não é nosso
  let caminho = url.pathname;
  try {
    caminho = decodeURIComponent(caminho);
  } catch {
    /* % solto: fica como veio */
  }
  const m = /(?:^|\/)api(\/.*)$/.exec(caminho);
  return m ? { caminho: m[1], busca: url.search } : null;
}

/** Chave de um pedido: caminho + query ordenada, sem `caso` (o pacote tem um caso só). */
export function chaveDoPedido(caminho: string, busca: string): string {
  const q = new URLSearchParams(busca);
  q.delete("caso");
  q.sort();
  const s = q.toString();
  return s ? `${caminho}?${s}` : caminho;
}

const json = (corpo: unknown, status = 200) => new Response(JSON.stringify(corpo), { status, headers: { "Content-Type": "application/json" } });

/** `/entidades?busca=` no pacote: o servidor busca nos identificadores; aqui, na lista já gravada (nome, apelidos e telefones). */
export function buscarEntidades<T extends { nome: string; apelidos: string | null; telefones: string[] }>(itens: T[], busca: string): T[] {
  const q = semAcento(busca.trim());
  const digitos = busca.replace(/\D/g, "");
  if (!q) return itens;
  return itens.filter(
    (e) =>
      semAcento([e.nome, e.apelidos ?? ""].join(" ")).includes(q) || (digitos.length >= 3 && e.telefones.some((t) => t.replace(/\D/g, "").includes(digitos))),
  );
}

/** Dado gravado em arquivo à parte (`K.carga`): carrega o script na primeira vez que a página o pede. */
export function carregar(chave: string): Promise<boolean> {
  const arquivo = window.K?.carga?.[chave];
  if (!arquivo) return Promise.resolve(false);
  return new Promise((resolve) => {
    const s = document.createElement("script");
    s.src = arquivo;
    // Pacote com senha: o arquivo chegou cifrado; o cofre o decifra e executa antes de a chave existir em `K.dados`.
    s.onload = () =>
      (window.Cofre?.abrir(arquivo) ?? Promise.resolve()).then(
        () => resolve(chave in (window.K?.dados ?? {})),
        () => resolve(false),
      );
    s.onerror = () => resolve(false);
    document.head.appendChild(s);
  });
}

/** A variante de `/rede` que tem os mesmos parâmetros do pedido (sem `caso`, em qualquer ordem): o exportador gravou a rede do
 * recorte (sem parâmetros) e uma por visão salva (ver export/portatil/rede.py); filtros e aparelhos escolhidos na hora não existem. */
export function variantePorParametros(variantes: { p: Record<string, string>; k: string }[], busca: string): string | null {
  const q = new URLSearchParams(busca);
  q.delete("caso");
  const pedido = JSON.stringify([...q.entries()].sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0)));
  const achada = variantes.find((v) => JSON.stringify(Object.entries(v.p).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))) === pedido);
  return achada?.k ?? null;
}

/** A chave do arquivo da IA da rede (`export/portatil/rede.py`): só existe no pacote do caso inteiro com a camada de IA. */
export const CHAVE_IA_REDE = "/portatil/rede-ia#ia";

type IaDoPacote = {
  relacoes: Record<string, Record<string, unknown>>;
  papeis: Record<string, Record<string, unknown>>;
  lista: unknown;
};

/** `/rede/ia`, `/rede/relacao` e `/rede/papel` no pacote: o que a IA já descreveu, como a rota devolveria; o par ou a pessoa que a IA não
 * descreveu (ou que o analista descartou) volta "ainda não gerada", sem material para pedir de novo (não há servidor para gerar). */
export function respostaIaRede(ia: IaDoPacote, caminho: string, q: URLSearchParams): unknown {
  if (caminho === "/rede/ia") return ia.lista;
  if (caminho === "/rede/relacao") {
    const [a, b] = [q.get("a") ?? "", q.get("b") ?? ""].sort();
    return (
      ia.relacoes[`${a}|${b}`] ?? {
        a,
        b,
        rotulos: { a, b },
        relacao: null,
        desatualizado: false,
        material: { itens: 0, total: 0, ligacoes: 0, contexto: [], chamadas: 0 },
        itens: {},
      }
    );
  }
  const no = q.get("no") ?? "";
  return (
    ia.papeis[no] ?? {
      no,
      rotulo: no,
      papel: null,
      desatualizado: false,
      material: null,
      motivo: "A IA não sugeriu papel para esta pessoa.",
      metricas: null,
      itens: {},
    }
  );
}

export function instalarAdaptador() {
  const original = window.fetch.bind(window);
  usarFetchOriginal(original);
  window.fetch = async (entrada: RequestInfo | URL, init?: RequestInit) => {
    const href = typeof entrada === "string" ? entrada : entrada instanceof URL ? entrada.href : entrada.url;
    const api = caminhoDaApi(href);
    if (!api) return original(entrada, init);
    const metodo = (init?.method ?? "GET").toUpperCase();
    // O arranjo das abas e as preferências de tela (inclusive filtros salvos, combinados e histórico da busca) não são dado do
    // caso: ficam no armazém do pacote (`persistencia/armazem.ts`), por pacote, e voltam no GET.
    if (metodo === "PUT" && api.caminho.startsWith("/preferencias/")) {
      const escopo = api.caminho.slice("/preferencias/".length);
      const dados = JSON.parse(String(init?.body ?? "{}")).dados ?? {};
      if (["usuario", "pc", "celular"].includes(escopo)) guardarPreferencias(escopo, dados);
      return json({ dados });
    }
    let corpo: Record<string, unknown> = {};
    if (metodo !== "GET") {
      try {
        corpo = JSON.parse(String(init?.body ?? "{}"));
      } catch {
        /* sem corpo */
      }
    }
    // Aberto pelo servir.py com o arquivo de vetores: a busca de rosto (filtro da Análise, aba Buscar) roda no servidor local.
    const vivo = await responderAoVivo(metodo, api.caminho, new URLSearchParams(api.busca), corpo, init?.body);
    if (vivo) return json(vivo.corpo, vivo.status);
    if (metodo !== "GET") {
      // O que o leitor revisa na Análise (a relevância, o verificado, os marcadores dele) fica no navegador; o resto é somente leitura.
      const local = await responderEscritaAnalise(metodo, api.caminho, corpo);
      if (local) return json(local.corpo, local.status);
      return json({ detail: "Este pacote é somente leitura." }, 403);
    }
    if (api.caminho === "/auth/me") return json(USUARIO);
    if (api.caminho === "/preferencias") return json(lerPreferencias());
    const dados = window.K?.dados ?? {};
    const chave = chaveDoPedido(api.caminho, api.busca);
    const q = new URLSearchParams(api.busca);
    // A lista de identificadores é gravada inteira e filtrada aqui (o servidor que filtraria não existe).
    if (api.caminho === "/identificadores" && api.caminho in dados) return json(filtrarIdentificadores(dados[api.caminho] as ListaIdentificadores, q));
    if (api.caminho === "/sintese/fatos" && api.caminho in dados) return json(filtrarFatos(dados[api.caminho] as Parameters<typeof filtrarFatos>[0], q));
    if (api.caminho === "/sintese/linha-do-tempo" && api.caminho in dados)
      return json(filtrarLinha(dados[api.caminho] as Parameters<typeof filtrarLinha>[0], q));
    if (api.caminho === "/sintese/fios" && api.caminho in dados) return json(filtrarFios(dados[api.caminho] as Parameters<typeof filtrarFios>[0], q));
    if (api.caminho === "/rede" && "/portatil/rede" in dados) {
      const k = variantePorParametros(dados["/portatil/rede"] as Parameters<typeof variantePorParametros>[0], api.busca);
      if (k && (k in dados || (await carregar(k)))) return json(dados[k]);
    }
    if (api.caminho === "/rede/intermediarios" && "/portatil/rede/intermediarios" in dados) {
      const sem = new URLSearchParams(api.busca);
      sem.delete("max_direto");
      const k = variantePorParametros(dados["/portatil/rede"] as Parameters<typeof variantePorParametros>[0], sem.toString());
      const lista = dados["/portatil/rede/intermediarios"] as Record<string, unknown>;
      if (k && k in lista) return json(lista[k]);
    }
    if (
      ["/rede/ia", "/rede/relacao", "/rede/papel"].includes(api.caminho) &&
      window.K?.carga?.[CHAVE_IA_REDE] &&
      (CHAVE_IA_REDE in dados || (await carregar(CHAVE_IA_REDE)))
    )
      return json(respostaIaRede(dados[CHAVE_IA_REDE] as IaDoPacote, api.caminho, q));
    // A página E-mails: a lista, os fios e o original são lidos dos blocos do pacote (as caixas já estão em `K.dados`).
    const emails = await responderEmails(api.caminho, q, { carregar });
    if (emails) return json(emails.corpo, emails.status);
    // Notas, Calendário, Arquivos, Atividade e Fotos: as listas gravadas, filtradas e paginadas aqui.
    const acervo = await responderAcervos(api.caminho, q, { carregar });
    if (acervo) return json(acervo.corpo, acervo.status);
    // A página Análise (`#/analise`): o servidor emulado sobre a tabela do pacote responde antes de procurar dado gravado.
    const analise = await responderAnalise(api.caminho, q);
    if (analise) return json(analise.corpo, analise.status);
    if (chave in dados) return json(dados[chave]);
    if (await carregar(chave)) return json(dados[chave]);
    const busca = q.get("busca");
    if (api.caminho === "/entidades" && busca && "/entidades" in dados) {
      const lista = dados["/entidades"] as { itens: Parameters<typeof buscarEntidades>[0]; pendentes: number };
      return json({ ...lista, itens: buscarEntidades(lista.itens, busca) });
    }
    // Pedido sem resposta no pacote: fica registrado (o teste de file:// exige que não haja nenhum nas páginas do pacote).
    (window.K ??= { dados }).faltas = [...(window.K.faltas ?? []), chave];
    return json({ detail: "Não incluído neste pacote." }, 404);
  };
}
