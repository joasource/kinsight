import clsx from "clsx";
import { Search, Smartphone, X } from "lucide-react";
import { Carregando, Erro, Vazio } from "@/components/ui";
import { data, num } from "@/lib/format";
import { useAuth } from "@/lib/auth";
import { useIniciar } from "@/pages/fontes/janelas";
import { Apps, Cartoes, Lacunas, MapaDeCalor, Rede } from "./atividadeAparelho/Painel";
import { GRUPOS, nomeApp } from "./atividadeAparelho/rotulos";
import { useAtividadeAparelho } from "./atividadeAparelho/useAtividadeAparelho";

/** O que o próprio aparelho registrou, lido do UFDR: ligar e desligar, apps em primeiro plano, notificações, Bluetooth e tráfego de
 *  rede. Não são mensagens: ficam numa tabela própria, fora das contagens e da triagem pela IA. Os dois avisos da página são parte do
 *  resultado: o registro de uso guarda poucas semanas (silêncio não prova que o aparelho estava parado) e a rede vem em janelas de
 *  horas (não prova que alguém abriu o app). */
export default function AtividadeAparelho() {
  const a = useAtividadeAparelho();
  const { ir, fonte, grupo, app, de, ate, texto, setTexto, painel, lista, eventos, total, grupos } = a;
  const { podeEditar } = useAuth();
  const iniciar = useIniciar();
  const p = painel.data;
  if (painel.isLoading) return <Carregando tela />;
  if (painel.isError) return <Erro erro={painel.error} />;
  if (!p) return null;
  const comDados = p.fontes.filter((f) => f.n > 0);
  const naoLidas = p.fontes.filter((f) => !f.lido_em);
  const vazio = comDados.length === 0;
  const filtrado = !!(fonte || grupo || app || de || ate || a.q);

  return (
    <div className="h-full overflow-y-auto" data-testid="atividade-aparelho">
      <div className="mx-auto max-w-[82rem] space-y-5 p-4 md:p-6">
        <header className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h1 className="flex items-center gap-2 text-xl font-semibold">
              <Smartphone className="size-5 text-accent" /> Atividade do aparelho
            </h1>
            <p className="mt-1 text-sm text-muted">
              {vazio
                ? "Registros de uso que o próprio aparelho guardou."
                : `${comDados.length} fonte${comDados.length > 1 ? "s" : ""} com registros · ${data(p.resumo.inicio)} a ${data(p.resumo.fim)}`}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            {p.fontes.length > 1 && (
              <select className="input w-auto" aria-label="Fonte" value={fonte} onChange={(e) => ir({ fonte: e.target.value || null })}>
                <option value="">Todas as fontes</option>
                {p.fontes.map((f) => (
                  <option key={f.id} value={f.id}>
                    #{f.id} {f.nome} ({num(f.n)})
                  </option>
                ))}
              </select>
            )}
            <label className="flex items-center gap-1.5 text-muted">
              de
              <input type="date" className="input w-auto" value={de} onChange={(e) => ir({ de: e.target.value || null })} />
            </label>
            <label className="flex items-center gap-1.5 text-muted">
              até
              <input type="date" className="input w-auto" value={ate} onChange={(e) => ir({ ate: e.target.value || null })} />
            </label>
          </div>
        </header>

        {naoLidas.length > 0 && podeEditar && (
          <div className="card flex flex-wrap items-center justify-between gap-3 p-3 text-sm">
            <span>
              {vazio ? "Este caso ainda não leu a atividade do aparelho." : "Há fontes cuja atividade ainda não foi lida."} O UFDR guarda esses registros; ler
              não altera as mensagens.
            </span>
            <span className="flex flex-wrap gap-2">
              {naoLidas.map((f) => (
                <button
                  key={f.id}
                  type="button"
                  className="btn"
                  disabled={iniciar.isPending}
                  onClick={() => iniciar.mutate({ operacao: "importar_atividade_aparelho", parametros: { fonte_id: f.id } })}
                >
                  Ler a fonte #{f.id}
                </button>
              ))}
            </span>
          </div>
        )}

        {vazio ? (
          <div className="card">
            <Vazio titulo="Este caso não tem atividade do aparelho">
              Só aparecem registros de aparelhos importados de um relatório UFDR com extração de sistema (ligar e desligar, uso de apps, rede).
            </Vazio>
          </div>
        ) : (
          <>
            <Cartoes r={p.resumo} />
            <div className="rounded-xl border border-warn/40 bg-warn/10 p-3 text-sm leading-relaxed">
              <b>Leia com cuidado.</b> O registro de uso do aparelho guarda poucas semanas e falha com a bateria em economia:{" "}
              <b>silêncio não prova que o aparelho estava parado</b>. O tráfego de rede vem em janelas de horas, com bytes por app:{" "}
              <b>não é prova de que alguém abriu o app</b>.
            </div>

            <div className="grid gap-4 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
              <section className="card space-y-3 p-4">
                <h2 className="text-base font-semibold">Uso por hora do dia</h2>
                <MapaDeCalor mapa={p.mapa} />
              </section>
              <section className="card space-y-3 p-4">
                <h2 className="text-base font-semibold">Apps mais usados</h2>
                <Apps apps={p.apps} ativo={app} onApp={(x) => ir({ app: x || null })} />
              </section>
            </div>

            <section className="card p-4" aria-label="Linha do tempo do aparelho">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <h2 className="text-base font-semibold">Linha do tempo do aparelho</h2>
                <div className="relative">
                  <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-faint" />
                  <input className="input pl-8" placeholder="Buscar na linha do tempo" value={texto} onChange={(e) => setTexto(e.target.value)} />
                </div>
              </div>
              <div className="mt-3 flex flex-wrap gap-1.5">
                <button type="button" className={clsx("chip", !grupo && "ring-1 ring-accent")} onClick={() => ir({ grupo: null })}>
                  Tudo
                </button>
                {grupos.map((g) => (
                  <button
                    key={g.grupo}
                    type="button"
                    className={clsx("chip", grupo === g.grupo && "ring-1 ring-accent")}
                    onClick={() => ir({ grupo: grupo === g.grupo ? null : g.grupo })}
                  >
                    {GRUPOS[g.grupo]?.rotulo ?? g.grupo} · {num(g.n)}
                  </button>
                ))}
                {app && (
                  <button type="button" className="chip ring-1 ring-accent" onClick={() => ir({ app: null })}>
                    {nomeApp(app)} <X className="size-3" />
                  </button>
                )}
              </div>
              <div className="mt-3" role="list">
                {lista.isLoading ? (
                  <Carregando />
                ) : lista.isError && !eventos.length ? (
                  <Erro erro={lista.error} />
                ) : eventos.length === 0 ? (
                  <Vazio titulo={filtrado ? "Nada com esses filtros" : "Sem eventos"} />
                ) : (
                  eventos.map((e) => (
                    <div key={e.id} role="listitem" className="flex flex-wrap items-baseline gap-x-3 gap-y-1 border-t border-border/60 py-2 text-sm">
                      <span className="w-36 shrink-0 text-xs tabular-nums text-muted">{e.dia ? `${data(e.dia)} ${e.hora?.slice(0, 8)}` : "sem data"}</span>
                      <span className={clsx("chip min-w-24 justify-center text-[0.6875rem]", GRUPOS[e.tipo]?.classe)}>{GRUPOS[e.tipo]?.rotulo ?? e.tipo}</span>
                      <span className="min-w-0 flex-1 break-words">
                        {e.texto}
                        {e.app && e.tipo !== "energia" && <span className="ml-2 text-xs text-muted">{nomeApp(e.app)}</span>}
                      </span>
                      {e.origem && <span className="text-xs text-faint">{e.origem}</span>}
                    </div>
                  ))
                )}
              </div>
              <div className="mt-2 flex items-center justify-between text-xs text-muted">
                <span>
                  {num(eventos.length)} de {num(total)}
                </span>
                {lista.hasNextPage && (
                  <button type="button" className="btn" disabled={lista.isFetchingNextPage} onClick={() => lista.fetchNextPage()}>
                    Mostrar mais
                  </button>
                )}
              </div>
            </section>

            <div className="grid gap-4 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
              <section className="card space-y-3 p-4">
                <h2 className="text-base font-semibold">Rede por app e por Wi-Fi</h2>
                <Rede rede={p.rede} />
                {p.redes_wifi.length > 0 && (
                  <details className="text-sm">
                    <summary className="cursor-pointer text-muted">{num(p.redes_wifi.length)} redes Wi-Fi conhecidas pelo aparelho</summary>
                    <ul className="mt-2 columns-2 gap-4 text-xs text-muted">
                      {p.redes_wifi.map((w, i) => (
                        <li key={i}>
                          {w.rede ?? "—"}
                          {w.seguranca ? ` · ${w.seguranca}` : ""}
                        </li>
                      ))}
                    </ul>
                  </details>
                )}
              </section>
              <section className="card space-y-1 p-4">
                <h2 className="text-base font-semibold">Lacunas</h2>
                <Lacunas lacunas={p.lacunas} fontes={p.fontes} minimo={a.lacuna} onMinimo={(h) => ir({ lacuna: h || null })} />
              </section>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
