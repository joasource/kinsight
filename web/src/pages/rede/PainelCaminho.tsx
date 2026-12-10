import { useQuery } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { api } from "@/api/client";
import type { CamadaRede, CaminhosRede, NoRede, Rede as DadosRede } from "@/api/types";
import { Carregando, Erro } from "@/components/ui";
import { num } from "@/lib/format";
import { emPacote } from "@/lib/pacote";
import { type CaminhosPortatil, caminhosRede } from "@/lib/rede";
import { CAMADAS, ChipConversa, EscolherNo, Gaveta, ItemProva, traco } from "./comum";

/** As conversas de uma ligação do caminho calculado no pacote (a resposta do servidor não as traz: lá a prova são os itens). */
const conversasDe = (l: object): number[] => ("conversas" in l ? (l.conversas as number[]) : []);

export function PainelCaminho({
  dados,
  nos,
  camadas,
  query,
  maxDireto,
  de,
  ate,
  onDe,
  onAte,
  onDestacar,
  onNo,
  onFechar,
}: {
  dados: Pick<DadosRede, "nos" | "arestas">;
  nos: NoRede[];
  camadas: Set<CamadaRede>;
  query: string;
  maxDireto: number;
  de: string | null;
  ate: string | null;
  onDe: (id: string | null) => void;
  onAte: (id: string | null) => void;
  onDestacar: (nos: string[] | null) => void;
  onNo: (id: string) => void;
  onFechar: () => void;
}) {
  const [soObservado, setSoObservado] = useState(true);
  const [aberto, setAberto] = useState(0);
  // a camada Google nunca entra no caminho (o servidor também a tira): conta e aparelho não são pessoas
  const usar = [...camadas].filter((c) => c !== "google" && (!soObservado || !CAMADAS[c].ia)).sort();
  const pronto = !!de && !!ate && de !== ate && usar.length > 0;
  // No Caso portátil não há servidor: o caminho se calcula aqui, sobre a rede que o pacote traz (mesma regra do servidor).
  const local = useMemo(
    () => (emPacote() && pronto ? caminhosRede(dados, de!, ate!, usar) : null),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [dados, de, ate, usar.join(","), pronto],
  );
  const res = useQuery({
    queryKey: ["rede-caminho", query, de, ate, usar.join(","), maxDireto],
    queryFn: () => api.get<CaminhosRede>(`/rede/caminho${query}`, { a: de!, b: ate!, camadas: usar.join(","), max_direto: maxDireto }),
    enabled: pronto && !emPacote(),
  });
  const dadosCaminho: CaminhosPortatil | CaminhosRede | undefined = local ?? res.data;
  const caminhos = dadosCaminho?.caminhos ?? [];
  const rotulo = (id: string) => dadosCaminho?.rotulos[id] ?? id;
  useEffect(() => setAberto(0), [de, ate]);
  useEffect(() => {
    onDestacar(dadosCaminho?.caminhos[aberto]?.nos ?? null);
  }, [dadosCaminho, aberto, onDestacar]);
  return (
    <Gaveta onFechar={onFechar}>
      <div className="label">Análise</div>
      <div className="mt-1 pr-6 text-lg font-semibold">Caminho entre duas pessoas</div>
      <p className="mt-2 text-xs text-faint">
        Como uma pessoa chega à outra pelas ligações das camadas ligadas na legenda: primeiro o menor número de passos e, entre caminhos do mesmo tamanho, o de
        ligações mais fortes. Cada passo traz as camadas que ligam o par e os primeiros itens como prova.
      </p>
      <p className="mt-2 text-xs text-muted">
        Com esta gaveta aberta, <b>clique nas pessoas no gráfico</b>: o primeiro clique preenche <b>De</b>, o segundo <b>Até</b>; clicar de novo numa delas
        tira. Com as duas preenchidas, o clique troca o <b>Até</b>. Ou busque pelo nome.
      </p>
      <div className="mt-3 space-y-2">
        <EscolherNo nos={nos} valor={de} onEscolher={onDe} rotulo="De" />
        <EscolherNo nos={nos} valor={ate} onEscolher={onAte} rotulo="Até" />
        <label className="flex cursor-pointer items-center gap-2 text-xs text-muted">
          <input type="checkbox" className="accent-[var(--accent)]" checked={soObservado} onChange={(e) => setSoObservado(e.target.checked)} />
          Só o observado no material (sem as camadas inferidas pela IA)
        </label>
      </div>
      {usar.length === 0 && <div className="mt-3 text-sm text-muted">Ligue ao menos uma camada na legenda.</div>}
      {res.isFetching && <Carregando />}
      {res.error && <Erro erro={res.error} />}
      {dadosCaminho && caminhos.length === 0 && (
        <div className="mt-4 text-sm text-muted">
          Não há caminho entre os dois nas camadas ligadas e no recorte atual. Ligue mais camadas ou amplie o período.
        </div>
      )}
      <div className="mt-4 space-y-2">
        {caminhos.map((cm, i) => (
          <div key={cm.nos.join(">")} className={`rounded-lg border p-2.5 text-sm ${aberto === i ? "border-accent" : "border-border"}`}>
            <button type="button" className="w-full text-left" onClick={() => setAberto(i)}>
              <div className="flex items-center gap-2">
                <span className="font-semibold">{i === 0 ? "Mais curto" : `Alternativo ${i}`}</span>
                <span className="text-xs text-faint">
                  {cm.passos.length} {cm.passos.length === 1 ? "passo" : "passos"}
                </span>
              </div>
              <div className="mt-0.5 text-xs text-muted">{cm.nos.map(rotulo).join(" → ")}</div>
            </button>
            {aberto === i && (
              <div className="mt-2 space-y-3 border-t border-border pt-2">
                {cm.passos.map((p, j) => (
                  <div key={j}>
                    <div className="flex items-center gap-1 text-xs font-medium">
                      <span className="font-mono text-faint">{j + 1}.</span>
                      <button type="button" className="hover:text-accent" onClick={() => onNo(p.a)}>
                        {rotulo(p.a)}
                      </button>
                      <ArrowRight className="size-3 text-faint" />
                      <button type="button" className="hover:text-accent" onClick={() => onNo(p.b)}>
                        {rotulo(p.b)}
                      </button>
                    </div>
                    {p.ligacoes.map((l) => (
                      <div key={l.camada} className="ml-4 mt-1">
                        <div className="flex items-center gap-1.5 text-[0.6875rem] text-muted">
                          <span className="w-3.5 shrink-0" style={traco(l.camada)} />
                          {CAMADAS[l.camada].rotulo}
                          {l.origem === "ia" && <span className="chip px-1 py-0 text-[0.625rem] text-warn">IA</span>}
                          <span className="ml-auto font-mono">{num(l.n)}</span>
                        </div>
                        {l.itens.map((it) => (
                          <ItemProva key={it.id} it={it} />
                        ))}
                        {conversasDe(l).length > 0 && (
                          <div className="mt-0.5 flex flex-wrap gap-1">
                            {conversasDe(l).map((c) => (
                              <ChipConversa key={c} id={c} />
                            ))}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                ))}
              </div>
            )}
          </div>
        ))}
      </div>
    </Gaveta>
  );
}
