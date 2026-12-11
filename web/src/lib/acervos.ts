import { useEffect } from "react";
import { useNavigate } from "react-router-dom";
import { CONTEUDO } from "@/lib/format";

// Acervo não é diálogo: o item tem a Análise como casa, não uma "conversa" (a regra está em query.APPS_ACERVO).
// Aqui só o que o navegador precisa: levar o link de uma conversa de acervo para a página dele (Arquivos, Notas, Calendário) ou a Análise filtrada
// e listar os atalhos "Também no caso" de Conversas.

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

/** O item é de acervo de arquivos (Drive, backup, aparelho)? Então ele também se vê em Arquivos. */
export function ehItemDeArquivos(app: string | null | undefined): boolean {
  return !!app && APPS_ACERVO[app] === "arquivos";
}

/** Os acervos que têm página própria (o resto se vê na Análise filtrada): o valor de ``conteudo`` → rota e nome. */
export const PAGINAS_DE_ACERVO: Record<string, { rota: string; rotulo: string }> = {
  arquivos: { rota: "/arquivos", rotulo: "Arquivos" },
  notas: { rota: "/notas", rotulo: "Notas" },
  calendario: { rota: "/calendario", rotulo: "Calendário" },
};

/** A página própria do acervo do app do item (Arquivos, Notas, Calendário); ``null`` se o item não tem. */
export function paginaDoItem(app: string | null | undefined): { conteudo: string; rota: string; rotulo: string } | null {
  const conteudo = app ? APPS_ACERVO[app] : undefined;
  return conteudo && conteudo in PAGINAS_DE_ACERVO ? { conteudo, ...PAGINAS_DE_ACERVO[conteudo] } : null;
}

/** O arquivo na página Arquivos (que descobre sozinha a raiz e a pasta). */
export const urlEmArquivos = (item: number | string) => `/arquivos?item=${item}`;

/** O item na página do acervo dele (``?item=``; a página descobre sozinha o resto). */
export const urlNaPagina = (rota: string, item: number | string) => `${rota}?item=${item}`;

/** Onde vê o acervo uma conversa de acervo: Arquivos (pasta e item) ou a Análise filtrada pela conversa (e pelo item, se dado). */
export function urlDoAcervo(acervo: string, conversa: number | string, item?: number | string | null): string {
  const pagina = PAGINAS_DE_ACERVO[acervo];
  if (pagina) return `${pagina.rota}?conversa=${conversa}${item ? `&item=${item}` : ""}`;
  const q = new URLSearchParams({ conteudo: acervo, conversas: String(conversa) });
  if (item) q.set("audio", String(item));
  return `/analise?${q}`;
}

/** Os acervos do caso, na ordem da interface, com a contagem de itens (``meta.conteudos``); só os que existem. */
export function acervosDoCaso(conteudos: Record<string, number> | undefined): { chave: string; rotulo: string; n: number; url: string; pagina: string }[] {
  return ["arquivos", "fotos", "atividade", "notas", "calendario"]
    .filter((k) => (conteudos?.[k] ?? 0) > 0)
    .map((k) => ({
      chave: k,
      rotulo: CONTEUDO[k] ?? k,
      n: conteudos![k],
      url: PAGINAS_DE_ACERVO[k]?.rota ?? `/analise?conteudo=${k}`,
      pagina: PAGINAS_DE_ACERVO[k]?.rotulo ?? "a Análise",
    }));
}

/** Conversa aberta que é acervo (``acervo`` vem de GET /conversas/{id}): troca a rota pela página do acervo (Arquivos, Notas, Calendário) ou pela Análise filtrada. */
export function useRedirecionarAcervo(acervo: string | null | undefined, conversa: string | undefined, item?: number | null) {
  const nav = useNavigate();
  useEffect(() => {
    if (acervo && conversa) nav(urlDoAcervo(acervo, conversa, item), { replace: true });
  }, [acervo, conversa, item, nav]);
}
