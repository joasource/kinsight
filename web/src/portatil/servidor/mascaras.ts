// A parte assíncrona do filtro: o texto da busca (`q`), a pessoa (`entidade`), o identificador e o hash não estão na tabela; vêm
// de fatias do pacote lidas sob demanda (`buscaItens.ts`, `mascarasItens.ts`). Antes de filtrar, as máscaras que o pedido usa
// são resolvidas e guardadas na tabela (`t.mascaras`, `t.mascarasItens`), de onde as cláusulas de `filtros.ts` as leem.

import type { MetaExplorador, TabelaExplorador } from "../listas";
import { chaveMascara, normalizarHash } from "../mascarasItens";
import { motor, motorMascaras } from "./motores";
import { blocosDoCombinado, lerCombinado } from "./filtros";

/** As chaves de máscara (`pessoa:`, `ident:`, `sha:`) que os parâmetros do pedido precisam. */
export function chavesDoPedido(q: URLSearchParams): string[] {
  const chaves: string[] = [];
  const pessoa = q.get("entidade");
  if (pessoa && /^\d+$/.test(pessoa.trim())) chaves.push(chaveMascara.pessoa(Number(pessoa)));
  const ident = (q.get("identificador") ?? "").trim();
  if (ident.includes(":")) chaves.push(chaveMascara.identificador(ident));
  const sha = normalizarHash(q.get("sha256") ?? "");
  if (sha) chaves.push(chaveMascara.sha(sha));
  return chaves;
}

/** Os pedidos de filtro do pedido: a barra e cada bloco do filtro combinado (cada bloco também pode ter busca, pessoa, identificador, hash). */
function pedidosDeFiltro(q: URLSearchParams): URLSearchParams[] {
  const combinado = q.get("combinado");
  if (!combinado?.trim()) return [q];
  try {
    return [q, ...blocosDoCombinado(lerCombinado(combinado)).map((b) => new URLSearchParams(b.f))];
  } catch {
    return [q]; // combinado inválido: quem filtra responde o erro
  }
}

/** Resolve o que o pedido precisa e ainda não está na tabela. Fatia ausente no pacote: a máscara fica sem existir (o filtro não acha nada). */
export async function prepararMascaras(pedido: URLSearchParams, t: TabelaExplorador, meta: MetaExplorador): Promise<void> {
  await Promise.all(pedidosDeFiltro(pedido).map((q) => prepararUm(q, t, meta)));
}

async function prepararUm(q: URLSearchParams, t: TabelaExplorador, meta: MetaExplorador): Promise<void> {
  // Texto bruto: o `NÃO` só vale em MAIÚSCULAS, e a análise (`analisar`) já tira acento e caixa.
  const texto = (q.get("q") ?? "").trim();
  const tarefas: Promise<unknown>[] = [];
  if (texto && !t.mascaras.has(texto))
    tarefas.push(
      motor
        .buscar(texto, t, meta)
        .then((r) => {
          if (r.mascara) t.mascaras.set(texto, r.mascara);
        })
        .catch(() => undefined), // sem índice no pacote (formato antigo): fica a procura pela prévia
    );
  for (const chave of chavesDoPedido(q))
    if (!t.mascarasItens.has(chave))
      tarefas.push(
        motorMascaras
          .resolver(chave, t)
          .then((m) => void t.mascarasItens.set(chave, m))
          .catch(() => undefined),
      );
  await Promise.all(tarefas);
}
