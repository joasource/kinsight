import { useEffect } from "react";
import { useNavigate } from "react-router-dom";
import { CONTEUDO } from "@/lib/format";

// Acervo não é diálogo: o item tem a Análise como casa, não uma "conversa" (a regra está em query.APPS_ACERVO).
// Aqui só o que o navegador precisa: levar o link de uma conversa de acervo para a Análise filtrada e listar os
// atalhos "Também no caso" de Conversas.

/** O app do item que é de acervo (espelho de ``query.APPS_ACERVO``) e o valor de ``conteudo`` dele. */
export const APPS_ACERVO: Record<string, string> = {
  icloud_drive: "arquivos",
  google_drive: "arquivos",
  google_one: "arquivos",
  icloud_backup: "arquivos",
  aparelho: "arquivos",
  fotos_icloud: "fotos",
  google_fotos: "fotos",
  google_atividade: "atividade",
  knowledgec: "atividade",
  biome: "atividade",
  notas: "notas",
  calendario: "calendario",
};

/** O item é de acervo? Então "abrir na conversa" não existe: ele se vê na Análise. */
export function ehItemDeAcervo(app: string | null | undefined): boolean {
  return !!app && app in APPS_ACERVO;
}

/** A Análise filtrada pelo acervo e já na conversa (ou no item, se dado). */
export function urlDoAcervo(acervo: string, conversa: number | string, item?: number | string | null): string {
  const q = new URLSearchParams({ conteudo: acervo, conversas: String(conversa) });
  if (item) q.set("audio", String(item));
  return `/analise?${q}`;
}

/** Os acervos do caso, na ordem da interface, com a contagem de itens (``meta.conteudos``); só os que existem. */
export function acervosDoCaso(conteudos: Record<string, number> | undefined): { chave: string; rotulo: string; n: number; url: string }[] {
  return ["arquivos", "fotos", "atividade", "notas", "calendario"]
    .filter((k) => (conteudos?.[k] ?? 0) > 0)
    .map((k) => ({ chave: k, rotulo: CONTEUDO[k] ?? k, n: conteudos![k], url: `/analise?conteudo=${k}` }));
}

/** Conversa aberta que é acervo (``acervo`` vem de GET /conversas/{id}): troca a rota pela Análise filtrada. */
export function useRedirecionarAcervo(acervo: string | null | undefined, conversa: string | undefined, item?: number | null) {
  const nav = useNavigate();
  useEffect(() => {
    if (acervo && conversa) nav(urlDoAcervo(acervo, conversa, item), { replace: true });
  }, [acervo, conversa, item, nav]);
}
