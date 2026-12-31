import type { QueryClient } from "@tanstack/react-query";

/** Consultas que gravam auditoria nos casos a cada ida ao servidor: o fim de uma tarefa (ou um "tudo mudou") não as
 * repete; o cruzamento entre casos se refaz sozinho quando o índice de um caso muda, pela chave da consulta. */
export const AUDITADAS = ["entre-casos-cruzar", "entre-casos-chave", "entre-casos-mensagens", "entre-casos-mensagens-itens"];

/** "Tudo mudou": refaz as consultas do caso, menos as auditadas. */
export function invalidarTudo(qc: QueryClient) {
  return qc.invalidateQueries({ predicate: (x) => !AUDITADAS.includes(String(x.queryKey[0])) });
}
