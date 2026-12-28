// O mesmo arquivo (SHA-256) em fontes diferentes: uma etiqueta por fonte e conversa, com as repetições recolhidas.
import { Files } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import type { ArquivoCruzado, ItemArquivo } from "@/api/types";
import { data, num } from "@/lib/format";
import { emPacote } from "@/lib/pacote";
import { type Fontes, nomeF } from "./comum";
import type { Par } from "./Mapa";

const POR_VEZ = 20;

/** Ocorrências da mesma fonte na mesma conversa, na ordem em que vieram (a do horário). */
export function porConversa(itens: ItemArquivo[]): ItemArquivo[][] {
  const grupos = new Map<string, ItemArquivo[]>();
  for (const i of itens) {
    const k = `${i.fonte_id}:${i.conversa_id}`;
    grupos.set(k, [...(grupos.get(k) ?? []), i]);
  }
  return [...grupos.values()];
}

export function Ocorrencia({ i, sha, texto }: { i: ItemArquivo; sha: string; texto: string }) {
  // no pacote, sem conversa não há para onde ir (a busca por arquivo pede o servidor)
  if (emPacote() && !i.conversa_id) return <span className="chip min-w-0 max-w-full whitespace-normal">{texto}</span>;
  return (
    <Link
      className="chip min-w-0 max-w-full whitespace-normal hover:brightness-125"
      to={i.conversa_id ? `/conversas/${i.conversa_id}?audio=${i.id}` : `/explorar?sha256=${sha}`}
    >
      {texto}
    </Link>
  );
}

function Arquivo({ a, fontes }: { a: ArquivoCruzado; fontes: Fontes }) {
  const [aberto, setAberto] = useState<number | null>(null); // id do primeiro item do grupo com as repetições à mostra
  const grupos = porConversa(a.itens);
  const repetidas = grupos.find((g) => g[0].id === aberto);
  return (
    <li className="rounded-lg border border-border p-2">
      <div className="text-xs text-muted">
        {a.tipo} · <span className="font-mono">{a.sha256.slice(0, 16)}…</span> · {a.fontes} fontes
      </div>
      <div className="mt-1 flex flex-wrap items-center gap-1.5">
        {grupos.map((g) => (
          <span key={g[0].id} className="inline-flex max-w-full items-center gap-1">
            <Ocorrencia
              i={g[0]}
              sha={a.sha256}
              texto={`${nomeF(fontes.get(g[0].fonte_id), g[0].fonte_id)} · ${g[0].conversa ?? "—"} · ${data(g[0].ts_local)}`}
            />
            {g.length > 1 && (
              <button
                type="button"
                className="chip shrink-0 font-semibold text-accent"
                aria-expanded={aberto === g[0].id}
                aria-label={`×${g.length}: ver as ${g.length} ocorrências`}
                onClick={() => setAberto(aberto === g[0].id ? null : g[0].id)}
              >
                ×{num(g.length)}
              </button>
            )}
          </span>
        ))}
      </div>
      {repetidas && (
        <div className="mt-2 flex flex-wrap items-center gap-1.5 border-t border-border pt-2">
          <span className="text-xs text-muted">
            {nomeF(fontes.get(repetidas[0].fonte_id), repetidas[0].fonte_id)} · {repetidas[0].conversa ?? "—"}:
          </span>
          {repetidas.map((i) => (
            <Ocorrencia key={i.id} i={i} sha={a.sha256} texto={data(i.ts_local)} />
          ))}
        </div>
      )}
    </li>
  );
}

export function Arquivos({ lista, total, fontes, par }: { lista: ArquivoCruzado[]; total: number; fontes: Fontes; par?: Par | null }) {
  const [visiveis, setVisiveis] = useState(POR_VEZ);
  // trocar de par também volta às primeiras
  const chave = par?.join() ?? "";
  const [anterior, setAnterior] = useState(chave);
  if (anterior !== chave) {
    setAnterior(chave);
    setVisiveis(POR_VEZ);
  }
  const faltam = Math.max(0, lista.length - visiveis);
  return (
    <section id="s-arquivos" className="card space-y-3 p-4">
      <div className="flex items-center gap-2 text-base font-semibold">
        <Files className="size-4 text-accent" /> Arquivos iguais em fontes diferentes <span className="text-sm font-normal text-muted">({num(total)})</span>
      </div>
      <div className="text-xs text-muted">
        O mesmo arquivo (SHA-256) em mais de uma fonte, fora da mesma mensagem: circulou entre os aparelhos ou chegou aos dois por outro caminho. Figurinhas não
        entram.
        {total > lista.length &&
          lista.length > 0 &&
          (par
            ? ` ${num(lista.length)} dos ${num(total)} deste par estão entre os que a página recebe (os mais repetidos do caso).`
            : ` A página recebeu os ${num(lista.length)} mais repetidos de ${num(total)}.`)}
      </div>
      {lista.length === 0 ? (
        <div className="text-sm text-muted">
          {total > 0
            ? `${par ? "Este par" : "O caso"} tem ${num(total)}, mas nenhum está entre os mais repetidos do caso, que a página recebe.`
            : par
              ? "Nada em comum neste par."
              : "Nenhum."}
        </div>
      ) : (
        <ul className="space-y-2 text-sm">
          {lista.slice(0, visiveis).map((a) => (
            <Arquivo key={a.sha256} a={a} fontes={fontes} />
          ))}
        </ul>
      )}
      {faltam > 0 && (
        <button type="button" className="btn btn-ghost text-xs text-accent" onClick={() => setVisiveis(visiveis + POR_VEZ)}>
          Ver mais ({num(faltam)} {faltam === 1 ? "falta" : "faltam"})
        </button>
      )}
    </section>
  );
}
