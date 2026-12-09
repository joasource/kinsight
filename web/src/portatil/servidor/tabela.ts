// A tabela do pacote carregada uma vez só, fora de qualquer componente: o servidor emulado (`servidor/`) e a tela do Explorador
// leem a mesma promessa, então abrir a Análise e o Explorador não lê os blocos duas vezes.
import { api } from "@/api/client";
import { type BlocoExplorador, type MetaExplorador, type TabelaExplorador, juntarBlocos } from "../listas";

export interface TabelaCarregada {
  meta: MetaExplorador;
  t: TabelaExplorador;
}

let promessa: Promise<TabelaCarregada> | null = null;

export function carregarTabela(): Promise<TabelaCarregada> {
  promessa ??= (async () => {
    const meta = await api.get<MetaExplorador>("/portatil/explorador");
    const blocos: BlocoExplorador[] = [];
    for (let n = 0; n < meta.blocos; n++) blocos.push(await api.get<BlocoExplorador>(`/portatil/explorador/${n}`));
    return { meta, t: juntarBlocos(meta, blocos) };
  })().catch((e) => {
    promessa = null; // falha de leitura não fica guardada: a próxima tentativa lê de novo
    throw e;
  });
  return promessa;
}

/** Só para os testes: esquece a tabela guardada. */
export function esquecerTabela() {
  promessa = null;
}
