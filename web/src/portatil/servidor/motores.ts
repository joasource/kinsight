// Os motores de busca por item e de máscaras (pessoa, identificador, hash) sobre os dados reais do pacote: fatias lidas sob demanda pelo
// `K.carga` (com o cofre, se houver senha) e conversas lidas pelo leitor. Usados pelo servidor emulado (`mascaras.ts`, `itens.ts`).

import { carregar } from "../adaptador";
import { lerConversa } from "../analise/itemCompleto";
import { type Fatia, type Fonte, MotorBusca, chavePrefixo } from "../buscaItens";
import { type DadosPessoa, type FatiaValores, type FonteMascaras, MotorMascaras, nomeSeguro } from "../mascarasItens";

/** Os dados reais do pacote: fatias pelo `K.carga` (com o cofre, se houver senha) e conversas pelo leitor. */
export const FONTE_DO_PACOTE: Fonte = {
  async fatia(pre) {
    const chave = `/portatil/busca-itens/${pre}`;
    const dados = window.K?.dados ?? {};
    if (!(chave in dados) && !(await carregar(chave))) return null; // nenhuma palavra com esse começo
    return (window.K?.dados?.[chave] as Fatia | undefined) ?? null;
  },
  async textosDaConversa(conv) {
    const m = new Map<number, string>();
    for (const it of await lerConversa(conv))
      m.set(it.id, [it.texto, it.transcricao, ...(it.anexos ?? []).flatMap((a) => (a.extr ?? []).map((e) => e.texto))].filter(Boolean).join("\n"));
    return m;
  },
};

export const motor = new MotorBusca(FONTE_DO_PACOTE);

/** Lê do pacote (com o cofre, se houver senha) o dado de uma chave; null se o pacote não tem essa fatia. */
async function dado<T>(chave: string): Promise<T | null> {
  const dados = window.K?.dados ?? {};
  if (!(chave in dados) && !(await carregar(chave))) return null;
  return (window.K?.dados?.[chave] as T | undefined) ?? null;
}

/** Os dados dos filtros por pessoa, identificador e hash: fatias pelo `K.carga`, só as que o filtro pede. */
export const FONTE_DAS_MASCARAS: FonteMascaras = {
  pessoa: (id) => dado<DadosPessoa>(`/portatil/pessoa-itens/${id}`),
  identificador: (tipo, valor) => dado<FatiaValores>(`/portatil/ident-itens/${nomeSeguro(tipo)}/${chavePrefixo(valor)}`),
  hash: (pre) => dado<FatiaValores>(`/portatil/busca-hash/${pre}`),
};
export const motorMascaras = new MotorMascaras(FONTE_DAS_MASCARAS);
