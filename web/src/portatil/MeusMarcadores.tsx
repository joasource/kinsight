import { useEffect, useState } from "react";
import { gruposMarcados, type GrupoMarcado } from "./marcasLocais";
import { dataLocal } from "./listas";
import { enderecoLeitor } from "./Destinos";
import { estadoLocal } from "./servidor/revisaoLocal";
import { carregarTabela } from "./servidor/tabela";

/** Os marcadores de quem abre o pacote, cada um com as suas mensagens. A tabela do Explorador só é lida quando esta página abre (e
 * fica guardada para a Análise); cada linha leva à mensagem, no leitor de conversas. */
export default function MeusMarcadores() {
  const [grupos, setGrupos] = useState<GrupoMarcado[] | null>(null);
  const [nomes, setNomes] = useState<Record<string, string>>({});
  const [erro, setErro] = useState<string | null>(null);

  useEffect(() => {
    let vivo = true;
    carregarTabela()
      .then(({ meta, t }) => {
        if (!vivo) return;
        setNomes(meta.conversas);
        setGrupos(gruposMarcados(t, estadoLocal().marcas));
      })
      .catch(() => vivo && setErro("Não foi possível ler as mensagens do pacote."));
    return () => {
      vivo = false;
    };
  }, []);

  return (
    <div className="mx-auto max-w-4xl space-y-3">
      <h1 className="text-lg font-semibold">Meus marcadores</h1>
      <p className="text-sm text-muted">Marcadores seus, guardados só neste navegador. Para marcar, use a Análise ou o leitor de conversas.</p>
      {erro && (
        <p className="text-sm text-warn" role="alert">
          {erro}
        </p>
      )}
      {!erro && !grupos && <p className="text-sm text-muted">Carregando…</p>}
      {grupos && !grupos.length && (
        <p className="card p-4 text-sm text-muted" role="status">
          Você ainda não criou marcadores neste pacote.
        </p>
      )}
      {grupos?.map((g) => (
        <details key={g.marcador.nome} className="card" open={grupos.length === 1}>
          <summary className="flex cursor-pointer items-center gap-2 p-3 text-sm">
            <span className="size-3 rounded-full border border-dashed border-border" style={{ background: g.marcador.cor }} aria-hidden />
            <b>{g.marcador.nome}</b>
            {g.marcador.origem && <span className="text-faint">(era do analista)</span>}
            <span className="text-faint">
              {g.total} {g.total === 1 ? "item" : "itens"}
            </span>
          </summary>
          <ul className="divide-y divide-border border-t border-border text-sm">
            {g.linhas.map((l) => (
              <li key={l.id}>
                <a
                  href={enderecoLeitor(l.conversa, l.id)}
                  className="grid grid-cols-[8.5rem_1fr] gap-x-3 px-3 py-1.5 hover:bg-surface-2 md:grid-cols-[8.5rem_12rem_4rem_1fr]"
                  title="Abrir na conversa, nesta mensagem"
                >
                  <span className="text-faint">{dataLocal(l.ts)}</span>
                  <span className="truncate max-md:hidden">{nomes[String(l.conversa)] ?? `Conversa ${l.conversa}`}</span>
                  <span className="text-faint max-md:hidden">#{l.id}</span>
                  <span className="truncate">{l.previa}</span>
                </a>
              </li>
            ))}
            {g.total > g.linhas.length && (
              <li className="px-3 py-1.5 text-xs text-faint">
                Mostrando os {g.linhas.length} primeiros de {g.total}. Na Análise, o filtro por marcador mostra todos.
              </li>
            )}
          </ul>
        </details>
      ))}
    </div>
  );
}
