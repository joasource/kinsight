// O que a página Análise (e o resto da interface) lembra entre as visitas, por pacote. A interface grava em `localStorage` (cópia das
// preferências, filtros lembrados) e nas preferências do servidor (filtros salvos, combinados, histórico da busca, arranjo das
// abas); no pacote não há servidor, e o `localStorage` de `file://` é um só para todo arquivo local do navegador. Por isso o
// pacote troca `window.localStorage` por este armazém: na memória, por pacote (`pacote_id`), gravado num bloco só do
// `localStorage` verdadeiro (`kinsight.pacote.<id>.estado`), cifrado com a chave da sessão em pacote com senha (como as marcações).
// O código da interface não muda: continua usando `localStorage` e as preferências.
//
// As marcações próprias (`kinsight.marcas.`) e as transcrições escritas à mão (`kinsight.transcricoes.`) têm armazenamento e cifra próprios e passam direto.

import { cifrar, comSenha, decifrar } from "./cofreDoPacote";

const PREFIXOS_PASSAGEM = ["kinsight.marcas.", "kinsight.transcricoes."];
const passa = (k: string) => PREFIXOS_PASSAGEM.some((p) => k.startsWith(p));
const BLOCO = (pacote: string) => `kinsight.pacote.${pacote}.estado`;
const ROTULO_CIFRA = (pacote: string) => `estado:${pacote}`;
const ATRASO_MS = 250;

export interface Situacao {
  /** O que a pessoa muda fica para a próxima visita (há armazenamento e, com senha, cifra). */
  persistente: boolean;
  /** Por que não, ou o que foi deixado de lado. */
  aviso: string | null;
}

export const FORMATO_EXPORTACAO = "kinsight-configuracao-do-pacote";

class Armazem implements Storage {
  #dados = new Map<string, string>();
  #pacote: string | null = null;
  #real: Storage | null = realOuNulo();
  #timer: ReturnType<typeof setTimeout> | undefined;
  #escrevendo: Promise<void> = Promise.resolve();
  situacao: Situacao = { persistente: false, aviso: null };

  /** As chaves visíveis: as do armazém e as marcações próprias, que ficam no armazenamento do navegador. */
  chaves(): string[] {
    const reais: string[] = [];
    try {
      for (let i = 0; i < (this.#real?.length ?? 0); i++) {
        const k = this.#real!.key(i);
        if (k && passa(k)) reais.push(k);
      }
    } catch {
      /* sem armazenamento */
    }
    return [...this.#dados.keys(), ...reais];
  }
  get length() {
    return this.chaves().length;
  }
  key(i: number) {
    return this.chaves()[i] ?? null;
  }
  getItem(k: string) {
    if (passa(k)) return this.#real?.getItem(k) ?? null;
    return this.#dados.get(k) ?? null;
  }
  setItem(k: string, v: string) {
    if (passa(k)) return void this.#real?.setItem(k, v);
    this.#dados.set(k, String(v));
    this.agendar();
  }
  removeItem(k: string) {
    if (passa(k)) return void this.#real?.removeItem(k);
    if (this.#dados.delete(k)) this.agendar();
  }
  clear() {
    this.#dados.clear();
    for (const k of this.chaves()) this.#real?.removeItem(k); // as marcações próprias também: é a limpeza do armazenamento inteiro
    this.agendar();
  }

  /** Lê o bloco deste pacote (decifrando, se há senha). Chamado uma vez, antes de a interface abrir. */
  async hidratar(pacote: string): Promise<void> {
    this.#pacote = pacote;
    this.#dados.clear();
    if (comSenha() && !(window.Cofre?.cifrarTexto && window.Cofre?.decifrarTexto)) {
      this.situacao = { persistente: false, aviso: "Neste pacote com senha as suas escolhas valem só nesta sessão (a cifra não está disponível)." };
      return;
    }
    if (!this.#real) {
      this.situacao = {
        persistente: false,
        aviso: "Este navegador não guarda dados deste arquivo: as suas escolhas valem só nesta sessão. Exporte para não perder.",
      };
      return;
    }
    this.situacao = { persistente: true, aviso: null };
    let bruto: string | null = null;
    try {
      bruto = this.#real.getItem(BLOCO(pacote));
    } catch {
      bruto = null;
    }
    if (!bruto) return;
    try {
      const texto = comSenha() ? await decifrar(ROTULO_CIFRA(pacote), bruto) : bruto;
      const lido = JSON.parse(texto) as { pacote?: string; dados?: Record<string, unknown> };
      if (lido.pacote !== pacote || typeof lido.dados !== "object" || lido.dados === null) throw new Error("bloco de outro pacote");
      for (const [k, v] of Object.entries(lido.dados)) if (typeof v === "string") this.#dados.set(k, v);
    } catch {
      this.situacao = { persistente: true, aviso: "O que este navegador guardava das suas escolhas neste pacote não pôde ser lido e foi deixado de lado." };
    }
  }

  agendar() {
    if (!this.#pacote || !this.situacao.persistente) return;
    clearTimeout(this.#timer);
    this.#timer = setTimeout(() => void this.gravar(), ATRASO_MS);
  }

  /** Grava já o que está pendente (ao sair da página, nos testes). */
  async gravar(): Promise<void> {
    clearTimeout(this.#timer);
    const pacote = this.#pacote;
    if (!pacote || !this.#real || !this.situacao.persistente) return;
    const real = this.#real;
    const texto = JSON.stringify({ versao: 1, pacote, dados: Object.fromEntries(this.#dados) });
    if (!comSenha()) {
      // Sem cifra a gravação é síncrona: vale mesmo quando a página está sendo fechada.
      try {
        real.setItem(BLOCO(pacote), texto);
      } catch {
        this.situacao = {
          persistente: false,
          aviso: "Não foi possível guardar as suas escolhas neste navegador (armazenamento cheio ou bloqueado). Exporte para não perder.",
        };
      }
      return;
    }
    // Uma gravação por vez, na ordem: a cifra é assíncrona e não pode trocar a ordem das escritas.
    this.#escrevendo = this.#escrevendo.then(async () => {
      try {
        const valor = await cifrar(ROTULO_CIFRA(pacote), texto);
        real.setItem(BLOCO(pacote), valor);
      } catch {
        this.situacao = {
          persistente: false,
          aviso: "Não foi possível guardar as suas escolhas neste navegador (armazenamento cheio ou bloqueado). Exporte para não perder.",
        };
      }
    });
    await this.#escrevendo;
  }

  /** O que se leva para outro computador: tudo o que a interface lembrou neste pacote. */
  exportar(): string {
    return JSON.stringify(
      { formato: FORMATO_EXPORTACAO, versao: 1, pacote_id: this.#pacote, gerado_em: new Date().toISOString(), dados: Object.fromEntries(this.#dados) },
      null,
      2,
    );
  }

  /** Troca o que está lembrado pelo conteúdo do arquivo; recusa arquivo de outro pacote ou de outro tipo. Devolve o motivo da recusa. */
  async importar(texto: string): Promise<string | null> {
    let lido: { formato?: string; pacote_id?: string; dados?: Record<string, unknown> };
    try {
      lido = JSON.parse(texto);
    } catch {
      return "O arquivo não é uma configuração exportada por este pacote.";
    }
    if (lido.formato !== FORMATO_EXPORTACAO || typeof lido.dados !== "object" || lido.dados === null)
      return "O arquivo não é uma configuração exportada por um pacote.";
    if (lido.pacote_id !== this.#pacote) return "Este arquivo é de outro pacote e não foi aplicado.";
    this.#dados.clear();
    for (const [k, v] of Object.entries(lido.dados)) if (typeof v === "string" && !passa(k)) this.#dados.set(k, v);
    await this.gravar();
    return null;
  }
}

function realOuNulo(): Storage | null {
  try {
    const s = window.localStorage;
    s.setItem("kinsight.pacote.sonda", "1");
    s.removeItem("kinsight.pacote.sonda");
    return s;
  } catch {
    return null;
  }
}

let armazem: Armazem | null = null;

const PROPRIOS = new Set([
  "situacao",
  "hidratar",
  "gravar",
  "exportar",
  "importar",
  "chaves",
  "agendar",
  "length",
  "key",
  "getItem",
  "setItem",
  "removeItem",
  "clear",
]);

/** O armazém com cara de `Storage`: `localStorage.chave`, `Object.keys(localStorage)` e `delete localStorage.chave` também valem. */
function comoStorage(a: Armazem): Storage {
  return new Proxy(a, {
    get(alvo, p) {
      if (typeof p === "symbol" || PROPRIOS.has(p)) {
        const v = Reflect.get(alvo, p, alvo);
        return typeof v === "function" ? v.bind(alvo) : v;
      }
      return alvo.getItem(p);
    },
    set(alvo, p, v) {
      if (typeof p === "string" && !PROPRIOS.has(p)) alvo.setItem(p, String(v));
      return true;
    },
    has: (alvo, p) => typeof p === "string" && (PROPRIOS.has(p) || alvo.getItem(p) !== null),
    deleteProperty(alvo, p) {
      if (typeof p === "string") alvo.removeItem(p);
      return true;
    },
    ownKeys: (alvo) => alvo.chaves(),
    getOwnPropertyDescriptor: (alvo, p) =>
      typeof p === "string" && alvo.getItem(p) !== null ? { value: alvo.getItem(p), enumerable: true, configurable: true, writable: true } : undefined,
  }) as unknown as Storage;
}

/** Troca `window.localStorage` pelo armazém do pacote (vazio até `hidratar`). Chamado antes de qualquer módulo da interface ler dele. */
export function instalarArmazem(): Armazem {
  if (armazem) return armazem;
  armazem = new Armazem();
  const fachada = comoStorage(armazem);
  try {
    Object.defineProperty(window, "localStorage", { configurable: true, get: () => fachada });
  } catch {
    /* navegador que não deixa trocar: a interface usa o localStorage do navegador, sem o isolamento por pacote */
  }
  const sair = () => void armazem?.gravar();
  window.addEventListener("pagehide", sair);
  document.addEventListener("visibilitychange", () => document.visibilityState === "hidden" && sair());
  return armazem;
}

export const armazemDoPacote = (): Armazem | null => armazem;
