// Natureza do conteúdo do item (filtro `conteudo`): espelha `SQL_CONTEUDO` (src/kinsight/query.py). A primeira regra que casar vale;
// app novo cai em "conversa". Sem a coluna do aplicativo ou do tipo da conversa no pacote, a regra que dependia dela não casa.

import type { MetaExplorador, TabelaExplorador } from "../listas";

const FOTOS = ["fotos_icloud", "google_fotos"];
const ATIVIDADE = ["google_atividade", "knowledgec", "biome"];
const ARQUIVOS = ["aparelho", "icloud_drive", "google_drive", "google_one", "icloud_backup"];

export function conteudoDoItem(t: TabelaExplorador, m: MetaExplorador, i: number): string {
  const app = t.app[i] == null ? "" : (m.apps[t.app[i] as number] ?? "");
  const tipo = t.tipo[i] == null ? "" : m.tipos[t.tipo[i] as number];
  const tconv = t.tconv[i] == null ? "" : (m.tconvs[t.tconv[i] as number] ?? "");
  if (app === "email") return "email";
  if (tipo === "ligacao") return "ligacao";
  if (FOTOS.includes(app)) return "fotos";
  if (ATIVIDADE.includes(app)) return "atividade";
  if (app === "notas") return "notas";
  if (app === "calendario") return "calendario";
  if (tconv === "arquivos" || ARQUIVOS.includes(app)) return "arquivos";
  return "conversa";
}
