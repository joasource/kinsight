// Terceiros vistos em mais de um aparelho: busca e filtros sobre a lista que o servidor mandou, 50 por vez.
// No celular a mesma tabela vira um cartão por número (só CSS: um DOM só).
import { Users } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import type { NumeroCruzado } from "@/api/types";
import { num, semAcento } from "@/lib/format";
import { emPacote } from "@/lib/pacote";
import { chaveAparelho, type Fontes, nomeF } from "./comum";
import type { Par } from "./Mapa";

const POR_VEZ = 50;
const CONTA_APARELHOS = "Conta aparelhos: duas extrações do mesmo aparelho valem uma";

const digitos = (s: string) => s.replace(/\D/g, "");

/** Pelo nome (sem acento nem caixa) ou, quando o texto não tem letras, também pelos dígitos do telefone. */
export function casaNumero(n: NumeroCruzado, busca: string): boolean {
  const t = semAcento(busca.trim());
  if (!t) return true;
  const nomes = [n.rotulo ?? "", ...Object.values(n.por_fonte).flatMap((d) => d.nomes)];
  if (nomes.some((x) => semAcento(x).includes(t))) return true;
  const d = digitos(t);
  return !/[a-z]/.test(t) && !!d && [n.numero, n.telefone ?? ""].some((x) => digitos(x).includes(d));
}

/** Em quantos aparelhos o número está; ``comConversa``: só os que têm conversa direta com ele. */
export function aparelhosDo(n: NumeroCruzado, fontes: Fontes, comConversa = false) {
  const ids = Object.entries(n.por_fonte)
    .filter(([, d]) => !comConversa || d.conversas.length)
    .map(([id]) => chaveAparelho(fontes, Number(id)));
  return new Set(ids).size;
}

type Props = {
  lista: NumeroCruzado[];
  total: number;
  fontes: Fontes;
  /** Par escolhido no mapa: a lista já vem só com ele, as colunas ficam só as duas e ``comConversa`` é o número do par. */
  par?: Par | null;
  comConversa?: number;
};

export function Numeros({ lista, total, fontes, par, comConversa }: Props) {
  const [busca, setBusca] = useState("");
  const [conversa, setConversa] = useState(false);
  const [tres, setTres] = useState(false);
  const [visiveis, setVisiveis] = useState(POR_VEZ);
  // trocar de par também volta às primeiras
  const chave = par?.join() ?? "";
  const [anterior, setAnterior] = useState(chave);
  if (anterior !== chave) {
    setAnterior(chave);
    setVisiveis(POR_VEZ);
  }
  const mudar = (f: () => void) => {
    f();
    setVisiveis(POR_VEZ);
  };
  // dentro de um par, "conversa em 2+" é conversa nas duas do par (a contagem do mapa)
  const temConversa = (n: NumeroCruzado) => (par ? par.every((f) => n.por_fonte[String(f)]?.conversas.length) : aparelhosDo(n, fontes, true) > 1);
  const achados = lista.filter((n) => casaNumero(n, busca) && (!conversa || temConversa(n)) && (!tres || aparelhosDo(n, fontes) > 2));
  const faltam = Math.max(0, achados.length - visiveis);
  const colunas = [...fontes.values()].filter((f) => !par || par.includes(f.id));
  const filtro = (ligado: boolean, alternar: () => void, rotulo: string) => (
    <button
      type="button"
      aria-pressed={ligado}
      title={CONTA_APARELHOS}
      className={ligado ? "btn btn-primary text-xs" : "btn text-xs"}
      onClick={() => mudar(alternar)}
    >
      {rotulo}
    </button>
  );
  return (
    <section id="s-numeros" className="card space-y-3 p-4">
      <div className="flex items-center gap-2 text-base font-semibold">
        <Users className="size-4 text-accent" /> Números em comum{" "}
        <span className="text-sm font-normal text-muted">
          ({achados.length === total ? num(total) : `${num(achados.length)} de ${num(total)}`}
          {par && ` neste par, ${num(comConversa ?? 0)} com conversa nas duas`})
        </span>
      </div>
      <div className="text-xs text-muted">
        Cada coluna mostra o que aquela fonte sabe do número: o nome que o aparelho dá a ele, as conversas e os grupos.
        {total > lista.length &&
          lista.length > 0 &&
          (par
            ? ` ${num(lista.length)} dos ${num(total)} deste par estão entre os que a página recebe (os mais relevantes do caso): a busca e os filtros valem sobre eles.`
            : ` A página recebeu os ${num(lista.length)} mais relevantes de ${num(total)}: a busca e os filtros valem sobre eles.`)}
      </div>
      {lista.length === 0 ? (
        <div className="text-sm text-muted">
          {total > 0
            ? `${par ? "Este par" : "O caso"} tem ${num(total)}, mas nenhum está entre os mais relevantes do caso, que a página recebe.`
            : "Nenhum número em comum."}
        </div>
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="search"
              className="input w-60 max-sm:w-full"
              placeholder="Nome ou telefone"
              aria-label="Buscar nome ou telefone"
              value={busca}
              onChange={(e) => mudar(() => setBusca(e.target.value))}
            />
            {filtro(conversa, () => setConversa(!conversa), "Conversa em 2+ fontes")}
            {filtro(tres, () => setTres(!tres), "Em 3+ fontes")}
          </div>
          {achados.length === 0 ? (
            <div className="text-sm text-muted">Nenhum número com esses filtros.</div>
          ) : (
            <div className="overflow-x-auto rounded-lg border border-border">
              <table className="w-full text-sm max-md:block">
                <thead className="bg-surface-2/60 text-left text-xs text-muted max-md:hidden">
                  <tr>
                    <th className="px-3 py-1.5">Número</th>
                    {colunas.map((f) => (
                      <th key={f.id} className="px-3 py-1.5">
                        <div className="max-w-48 truncate" title={nomeF(f, f.id)}>
                          {nomeF(f, f.id)}
                        </div>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="max-md:block">
                  {achados.slice(0, visiveis).map((n) => (
                    <tr key={n.numero} className="border-t border-border align-top max-md:block max-md:py-1.5">
                      <td className="px-3 py-1.5 max-md:block">
                        <div className="whitespace-nowrap font-mono text-xs">{n.telefone}</div>
                        {n.rotulo && (
                          <div className="max-w-48 truncate text-xs text-accent" title={n.rotulo}>
                            {n.rotulo}
                          </div>
                        )}
                        {n.conversas.length > 0 && !emPacote() && (
                          <Link
                            className="whitespace-nowrap text-xs text-accent hover:underline"
                            to={`/explorar?conversas=${n.conversas.join(",")}`}
                            title="As conversas com este número em todas as fontes, numa linha do tempo só (cada mensagem uma vez)"
                          >
                            linha do tempo
                          </Link>
                        )}
                      </td>
                      {colunas.map((f) => {
                        const d = n.por_fonte[String(f.id)];
                        const nomes = d?.nomes.slice(0, 3).join(", ");
                        return (
                          <td key={f.id} className={d ? "px-3 py-1.5 max-md:block max-md:py-0.5" : "px-3 py-1.5 max-md:hidden"}>
                            {d ? (
                              <>
                                <div className="hidden text-xs font-medium text-muted max-md:block">{nomeF(f, f.id)}</div>
                                <div className="max-w-48 truncate max-md:max-w-full" title={d.nomes.join(", ")}>
                                  {nomes || <span className="text-faint">sem nome</span>}
                                </div>
                                <div className="text-xs text-muted">
                                  {[
                                    d.conversas.length ? `${num(d.itens)} itens em conversa` : null,
                                    d.grupos ? `${num(d.grupos)} grupo${d.grupos > 1 ? "s" : ""}` : null,
                                    d.contato ? "na agenda" : null,
                                  ]
                                    .filter(Boolean)
                                    .join(" · ")}
                                </div>
                              </>
                            ) : (
                              <span className="text-faint">—</span>
                            )}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {faltam > 0 && (
            <button type="button" className="btn btn-ghost text-xs text-accent" onClick={() => setVisiveis(visiveis + POR_VEZ)}>
              Ver mais ({num(faltam)} {faltam === 1 ? "falta" : "faltam"})
            </button>
          )}
        </>
      )}
    </section>
  );
}
