import { useEffect } from "react";
import { useNavigate } from "react-router-dom";
import { CONTEUDO } from "@/lib/format";

// Acervo não é diálogo: o item tem uma página própria, não é uma "conversa" (a regra está em query.APPS_ACERVO).
// Aqui só o que o navegador precisa: levar o link de uma conversa de acervo para a página dele (Arquivos, Fotos, Atividade, Notas,
// Calendário; todo acervo tem a sua) e listar os atalhos "Também no caso" de Conversas.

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

/** O item é de acervo? Então "abrir na conversa" não existe: ele se vê na página do acervo dele. */
export function ehItemDeAcervo(app: string | null | undefined): boolean {
  return !!app && app in APPS_ACERVO;
}

/** A página própria de cada acervo: o valor de ``conteudo`` → rota e nome. */
export const PAGINAS_DE_ACERVO: Record<string, { rota: string; rotulo: string }> = {
  arquivos: { rota: "/arquivos", rotulo: "Arquivos" },
  fotos: { rota: "/fotos", rotulo: "Fotos" },
  atividade: { rota: "/atividade", rotulo: "Atividade" },
  notas: { rota: "/notas", rotulo: "Notas" },
  calendario: { rota: "/calendario", rotulo: "Calendário" },
};

/** A página própria do acervo do app do item; ``null`` se o item não é de acervo. */
export function paginaDoItem(app: string | null | undefined): { conteudo: string; rota: string; rotulo: string } | null {
  const conteudo = app ? APPS_ACERVO[app] : undefined;
  return conteudo ? { conteudo, ...PAGINAS_DE_ACERVO[conteudo] } : null;
}

/** O item na página do acervo dele (``?item=``; a página descobre sozinha o resto). */
export const urlNaPagina = (rota: string, item: number | string) => `${rota}?item=${item}`;

/** Onde vê o acervo uma conversa de acervo: a página do acervo, que descobre sozinha o resto pela conversa (e pelo item, se dado). */
export function urlDoAcervo(acervo: string, conversa: number | string, item?: number | string | null): string {
  return `${PAGINAS_DE_ACERVO[acervo].rota}?conversa=${conversa}${item ? `&item=${item}` : ""}`;
}

/** Os acervos do caso, na ordem da interface, com a contagem de itens (``meta.conteudos``); só os que existem. */
export function acervosDoCaso(conteudos: Record<string, number> | undefined): { chave: string; rotulo: string; n: number; url: string; pagina: string }[] {
  return ["arquivos", "fotos", "atividade", "notas", "calendario"]
    .filter((k) => (conteudos?.[k] ?? 0) > 0)
    .map((k) => ({
      chave: k,
      rotulo: CONTEUDO[k] ?? k,
      n: conteudos![k],
      url: PAGINAS_DE_ACERVO[k].rota,
      pagina: PAGINAS_DE_ACERVO[k].rotulo,
    }));
}

/** Conversa aberta que é acervo (``acervo`` vem de GET /conversas/{id}): troca a rota pela página do acervo. */
export function useRedirecionarAcervo(acervo: string | null | undefined, conversa: string | undefined, item?: number | null) {
  const nav = useNavigate();
  useEffect(() => {
    if (acervo && conversa) nav(urlDoAcervo(acervo, conversa, item), { replace: true });
  }, [acervo, conversa, item, nav]);
}
