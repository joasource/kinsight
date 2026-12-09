// Onde ficam as marcações de quem abre o pacote: uma chave só delas, `kinsight.marcas.<pacote_id>`, no armazenamento verdadeiro do
// navegador (o armazém da interface a deixa passar direto). Fora do bloco de "escolhas" do armazém para que qualquer página do mesmo
// pacote (a Análise e, adiante, o Leitor) leia e grave as mesmas marcações. O conteúdo é o arquivo de marcações v2 (`serializar`), então
// o que está guardado já é o que se exporta; em pacote com senha vai cifrado com a chave da sessão (Cofre), como o armazém.
// Leitura é síncrona (a interface a usa em cada linha); a decifragem acontece uma vez, em `hidratarMarcas`, antes de a interface abrir.

import { type MarcasLocais, ler, serializar } from "../marcasLocais";
import { armazenamentoDoNavegador, cifrar, comSenha, decifrar, podeCifrar } from "./cofreDoPacote";

const CHAVE = (pacote: string) => `kinsight.marcas.${pacote}`;
const ROTULO = (pacote: string) => `marcas:${pacote}`;

const cache = new Map<string, MarcasLocais>();
let escrevendo: Promise<void> = Promise.resolve();

const lerTexto = (texto: string, pacote: string, caso: string | null) => {
  const r = ler(texto, { pacote, caso });
  return "ok" in r ? { ...r.ok, pacote } : null;
};

/** Lê (e, com senha, decifra) as marcações guardadas deste pacote. Chamado uma vez antes de a interface abrir; nunca lança. */
export async function hidratarMarcas(pacote: string, caso: string | null = null): Promise<void> {
  cache.delete(pacote);
  let bruto: string | null = null;
  try {
    bruto = armazenamentoDoNavegador()?.getItem(CHAVE(pacote)) ?? null;
  } catch {
    bruto = null;
  }
  if (!bruto) return;
  try {
    const texto = comSenha() ? await decifrar(ROTULO(pacote), bruto) : bruto;
    const m = lerTexto(texto, pacote, caso);
    if (m) cache.set(pacote, m);
  } catch {
    /* ilegível (outra senha, outro formato): começa vazio; o arquivo guardado só é trocado na próxima marcação */
  }
}

/** As marcações guardadas deste pacote, ou null se nunca houve (a primeira leitura sem senha é direta; com senha vale o que a hidratação leu). */
export function marcasGuardadas(pacote: string, caso: string | null = null): MarcasLocais | null {
  const c = cache.get(pacote);
  if (c) return c;
  if (comSenha()) return null;
  try {
    const bruto = armazenamentoDoNavegador()?.getItem(CHAVE(pacote));
    const m = bruto ? lerTexto(bruto, pacote, caso) : null;
    if (m) cache.set(pacote, m);
    return m;
  } catch {
    return null;
  }
}

/** Guarda as marcações: na memória já; no navegador na hora (sem senha) ou em fila, uma cifragem por vez (com senha). */
export function guardarMarcas(m: MarcasLocais, caso: string | null = null): Promise<void> {
  cache.set(m.pacote, m);
  const armazenamento = armazenamentoDoNavegador();
  if (!armazenamento) return Promise.resolve();
  const texto = serializar(m, new Date().toISOString(), caso);
  if (!comSenha()) {
    try {
      armazenamento.setItem(CHAVE(m.pacote), texto);
    } catch {
      /* cheio ou bloqueado: vale na sessão */
    }
    return Promise.resolve();
  }
  if (!podeCifrar()) return Promise.resolve();
  escrevendo = escrevendo.then(async () => {
    try {
      armazenamento.setItem(CHAVE(m.pacote), await cifrar(ROTULO(m.pacote), texto));
    } catch {
      /* idem */
    }
  });
  return escrevendo;
}

/** Só para os testes. */
export function esquecerMarcasEmMemoria() {
  cache.clear();
}
