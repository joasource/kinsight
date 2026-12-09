import { MessagesSquare } from "lucide-react";
import type { ManifestoPacote } from "./manifesto";

const n = (v: number | undefined) => (v ?? 0).toLocaleString("pt-BR");
const dataHora = (iso: string) => {
  const d = new Date(iso);
  return isNaN(d.getTime()) ? iso : d.toLocaleString("pt-BR");
};

export default function Inicio({ m }: { m: ManifestoPacote }) {
  const c = m.conteudo;
  const conversas = m.modulos.find((x) => x.chave === "conversas");
  const fora = m.modulos.filter((x) => x.pronto && !x.presente).length;
  return (
    <div className="mx-auto max-w-4xl space-y-4">
      <header>
        <h1 className="text-xl font-semibold tracking-tight">{m.caso}</h1>
        <p className="mt-1 text-sm text-muted">
          Gerado em {dataHora(m.gerado_em)}
          {m.gerado_por ? ` por ${m.gerado_por}` : ""} · kinsight {m.versao_kinsight}
        </p>
      </header>

      <div className="card p-4 text-sm text-muted">
        Material sigiloso. Este pacote é <b>somente leitura</b> e funciona sem internet e sem o kinsight. O que foi gerado por IA é sugestão: só o que o
        analista confirmou conta como achado.
      </div>

      <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4" aria-label="Conteúdo">
        {[
          ["Conversas", c.conversas],
          ["Itens", c.itens],
          ["Arquivos de mídia", c.arquivos_copiados],
          ["Palavras indexadas", c.palavras_indexadas],
        ].map(([r, v]) => (
          <div key={r as string} className="card p-4">
            <div className="label">{r}</div>
            <div className="mt-1 text-2xl font-semibold">{n(v as number)}</div>
          </div>
        ))}
      </section>

      {(c.copias_de_outra_fonte ?? 0) > 0 && (
        <div className="card p-3 text-xs text-muted" role="note">
          {n(c.copias_de_outra_fonte)} {c.copias_de_outra_fonte === 1 ? "item é cópia" : "itens são cópias"} de mensagem registrada por outro aparelho que
          também está no pacote: as conversas mostram as duas, e o Painel e as contagens por mensagem contam uma só vez.
        </div>
      )}

      {conversas?.presente && conversas.pagina && (
        <a className="btn btn-primary inline-flex" href={conversas.pagina}>
          <MessagesSquare className="size-4" /> Abrir as conversas
        </a>
      )}

      <section className="card p-4">
        <h2 className="text-sm font-semibold">Recorte aplicado</h2>
        {m.recorte.predefinicao && (
          <p className="mt-2 text-sm">
            Predefinição: <strong>{m.recorte.predefinicao.titulo}</strong>
            {m.recorte.predefinicao.alterada && <span className="chip ml-2 py-0 text-[0.625rem]">alterada pelo analista</span>}
          </p>
        )}
        {m.recorte.parcial ? (
          <>
            <ul className="mt-2 list-disc space-y-1 pl-5 text-sm">
              {m.recorte.descricao.map((x) => (
                <li key={x}>{x}</li>
              ))}
            </ul>
            <p className="mt-2 text-xs text-faint">O que ficou fora do recorte não está no pacote; as lacunas aparecem nas conversas.</p>
          </>
        ) : (
          <p className="mt-2 text-sm text-muted">Caso inteiro, sem recorte.</p>
        )}
      </section>

      <section className="card p-4">
        <h2 className="text-sm font-semibold">Módulos</h2>
        <ul className="mt-2 divide-y divide-border text-sm">
          {m.modulos
            .filter((x) => x.pronto && x.presente)
            .map((x) => (
              <li key={x.chave} className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 py-2">
                <span className="font-medium">{x.titulo}</span>
                <span className="w-full text-xs text-muted">{x.descricao}</span>
              </li>
            ))}
        </ul>
        {fora > 0 && (
          <p className="mt-2 text-xs text-faint">{fora === 1 ? "1 módulo não foi incluído" : `${fora} módulos não foram incluídos`} neste pacote.</p>
        )}
      </section>
    </div>
  );
}
