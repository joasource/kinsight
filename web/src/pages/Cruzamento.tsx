import { useQuery } from "@tanstack/react-query";
import { ArrowLeftRight, Copy, Files, KeyRound, MessagesSquare, Smartphone, Users } from "lucide-react";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import type { Cruzamento, DadosGoogle, Dialogo, FonteCruzada } from "@/api/types";
import { Cabecalho } from "@/components/Layout";
import { Carregando, Kpi, Vazio } from "@/components/ui";
import { data, num } from "@/lib/format";
import { emPacote, pacoteTemMomentosForaDoPadrao } from "@/lib/pacote";
import { LigacoesDoAparelho } from "./fontes/google";
import { Momentos } from "./cruzamento/Momentos";

const CRITERIO: Record<string, string> = {
  msg_uid: "mesmo identificador da mensagem",
  sha256_horario: "mesmo arquivo em horário próximo",
  sha256_backup: "mesmo arquivo no backup do Google Drive",
  conteudo_horario: "mesmo conteúdo no mesmo segundo",
  conteudo_ordem: "mesmo conteúdo sem horário, na mesma ordem",
  analista: "decisão do analista",
};

const RESULTADO: Record<string, string> = { com_registros: "com registros", sem_registros: "sem registros", nao_localizado: "não localizado" };

/** IMEI consultado num ofício que é de aparelho extraído; telefone ou e-mail de recuperação em comum entre contas. */
function DadosDoGoogle({ d }: { d: DadosGoogle }) {
  return (
    <section className="card space-y-2 p-4" data-testid="dados-google">
      <div className="flex items-center gap-2 text-base font-semibold">
        <KeyRound className="size-4 text-accent" /> Dados do Google
      </div>
      <div className="text-xs text-muted">
        Aviso, não junção: IMEI consultado num ofício que é de aparelho extraído no caso (14 primeiros dígitos) e telefone ou e-mail de recuperação em comum
        entre contas Google.
      </div>
      {d.imeis_ufdr.map((i) => (
        <div key={i.imei} className="border-t border-border pt-2 text-sm">
          <div className="font-medium break-all">
            IMEI {i.imei} é do aparelho extraído em {i.ufdr.map((u) => `${u.rotulo ?? `fonte #${u.fonte_id}`}${u.modelo ? ` (${u.modelo})` : ""}`).join(", ")}
          </div>
          <div className="text-xs break-words text-muted">
            Consultado{" "}
            {i.consultas
              .map((q) => `no ofício ${q.oficio} (${RESULTADO[q.resultado] ?? q.resultado})${q.email ? `, aparelho da conta ${q.email}` : ""}`)
              .join("; ")}
            {" · "}
            <Link to="/fontes/retornos-google" className="text-accent hover:underline">
              Retornos do Google
            </Link>
          </div>
        </div>
      ))}
      {d.recuperacao.map((r) => (
        <div key={`${r.tipo}:${r.chave}`} className="border-t border-border pt-2 text-sm">
          <div className="font-medium break-all">
            {r.e_conta ? "E-mail de recuperação que é outra conta do caso" : `Mesmo ${r.tipo === "telefone" ? "telefone" : "e-mail"} em contas diferentes`}:{" "}
            {r.valor}
          </div>
          <ul className="text-xs break-words text-muted">
            {r.contas.map((x) => (
              <li key={`${x.fonte_id}-${x.papel}`}>
                {x.rotulo} (#{x.fonte_id})
              </li>
            ))}
          </ul>
        </div>
      ))}
    </section>
  );
}

/** Os avisos do Google valem também com uma fonte de aparelho só (o ofício só de IMEI não cria fonte). */
function AvisosGoogle({ c }: { c: Cruzamento }) {
  return (
    <>
      {c.dados_google && <DadosDoGoogle d={c.dados_google} />}
      {!!c.aparelhos_google?.length && (
        <section className="card space-y-2 p-4">
          <div className="flex items-center gap-2 text-base font-semibold">
            <Smartphone className="size-4 text-accent" /> Aparelhos das contas Google
          </div>
          <div className="text-xs text-muted">Aviso, não junção: o mesmo IMEI (14 primeiros dígitos) ou outra conta no mesmo aparelho.</div>
          {c.aparelhos_google.map((a) => (
            <div key={`${a.fonte_id}-${a.android_id}`} className="border-t border-border pt-2 text-sm">
              <div className="font-medium break-all">
                {a.modelo ?? "Aparelho Android"} · {a.email} (#{a.fonte_id})
              </div>
              <LigacoesDoAparelho a={a} />
            </div>
          ))}
        </section>
      )}
    </>
  );
}

function nomeF(f: FonteCruzada | undefined, id: number) {
  return f ? f.rotulo || f.modelo || f.aparelho || `fonte #${id}` : `fonte #${id}`;
}

const nomeDialogo = (d: Dialogo) => d.nome ?? d.lados.map((l) => l.conta_nome ?? l.conta_telefone).join(" ↔ ");

/** Conversa ou grupo que duas contas do mesmo aparelho veem: não é cruzamento, fica recolhido e fora da contagem. */
function MesmoAparelho({ lista, fontes }: { lista: Dialogo[]; fontes: Map<number, FonteCruzada> }) {
  return (
    <details className="card p-4">
      <summary className="cursor-pointer text-base font-semibold">
        Contas diferentes no mesmo aparelho{" "}
        <span className="text-sm font-normal text-muted">
          ({num(lista.length)} {lista.length === 1 ? "conversa" : "conversas"}, fora da contagem)
        </span>
      </summary>
      <div className="mt-3 space-y-3">
        <div className="text-xs text-muted">
          Conversas e grupos vistos por duas contas do mesmo aparelho (dois WhatsApps no mesmo celular, por exemplo). Não é cruzamento entre aparelhos.
        </div>
        {lista.map((d) => (
          <div key={d.dialogo_id} className="space-y-1.5">
            <div className="text-sm font-medium">{nomeDialogo(d)}</div>
            <TabelaLados d={d} fontes={fontes} semSoNeste />
          </div>
        ))}
      </div>
    </details>
  );
}

function TabelaLados({ d, fontes, semSoNeste }: { d: Dialogo; fontes: Map<number, FonteCruzada>; semSoNeste?: boolean }) {
  return (
    <div className="overflow-x-auto rounded-lg border border-border">
      <table className="w-full text-sm">
        <thead className="bg-surface-2/60 text-left text-xs text-muted">
          <tr>
            <th className="px-3 py-1.5">Visto no aparelho de</th>
            <th className="px-3 py-1.5 text-right">Itens</th>
            {!semSoNeste && (
              <th
                className="px-3 py-1.5 text-right"
                title="Mensagens que o outro lado não tem: podem ter sido apagadas no outro aparelho ou ficar fora do período da outra extração"
              >
                Só neste lado
              </th>
            )}
            <th className="px-3 py-1.5">Período</th>
            <th className="px-3 py-1.5" />
          </tr>
        </thead>
        <tbody>
          {d.lados.map((l) => (
            <tr key={l.id} className="border-t border-border">
              <td className="px-3 py-1.5">
                <div>{l.conta_nome ?? l.conta_telefone ?? l.conta}</div>
                <div className="text-xs text-muted">{l.fontes.map((f) => nomeF(fontes.get(f), f)).join(", ")}</div>
              </td>
              <td className="px-3 py-1.5 text-right tabular-nums">{num(l.itens)}</td>
              {!semSoNeste && (
                <td className={`px-3 py-1.5 text-right tabular-nums ${l.so_neste ? "font-semibold text-warn" : "text-muted"}`}>
                  {num(l.so_neste)}
                  {l.apagadas > 0 && <div className="text-xs font-normal text-muted">{num(l.apagadas)} apagadas recuperadas</div>}
                </td>
              )}
              <td className="whitespace-nowrap px-3 py-1.5 text-xs text-muted">
                {data(l.de)} – {data(l.ate)}
              </td>
              <td className="whitespace-nowrap px-3 py-1.5 text-right">
                <Link className="text-xs text-accent hover:underline" to={`/conversas/${l.id}`}>
                  abrir
                </Link>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Dialogos({
  titulo,
  icone,
  lista,
  fontes,
  vazio,
}: {
  titulo: string;
  icone: React.ReactNode;
  lista: Dialogo[];
  fontes: Map<number, FonteCruzada>;
  vazio: string;
}) {
  return (
    <section className="card space-y-3 p-4">
      <div className="flex items-center gap-2 text-base font-semibold">
        {icone} {titulo} <span className="text-sm font-normal text-muted">({num(lista.length)})</span>
      </div>
      {lista.length === 0 ? (
        <div className="text-sm text-muted">{vazio}</div>
      ) : (
        lista.map((d) => (
          <div key={d.dialogo_id} className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <span className="font-medium">{nomeDialogo(d)}</span>
              <span className="chip">{num(d.comuns)} mensagens nos dois lados</span>
              {!emPacote() && (
                <Link className="chip border-accent/50 text-accent hover:brightness-125" to={`/conversas/${d.lados[0].id}?juntos=1`}>
                  <ArrowLeftRight className="size-3" /> ver os lados juntos
                </Link>
              )}
            </div>
            <TabelaLados d={d} fontes={fontes} />
          </div>
        ))
      )}
    </section>
  );
}

export default function Cruzamento() {
  const q = useQuery({ queryKey: ["cruzamento"], queryFn: () => api.get<Cruzamento>("/cruzamento") });
  const c = q.data;
  const fontes = new Map((c?.fontes ?? []).map((f) => [f.id, f]));
  return (
    <div className="flex h-full flex-col">
      <Cabecalho titulo="Cruzamento de fontes" sub="O que os aparelhos e backups do caso têm em comum: conversas entre eles, grupos, números e arquivos." />
      <div className="min-h-0 flex-1 overflow-y-auto p-6">
        <div className="mx-auto max-w-6xl space-y-4">
          {q.isLoading ? (
            <Carregando texto="Cruzando as fontes…" />
          ) : q.error ? (
            <div className="card border-danger/40 p-5 text-sm text-danger">{(q.error as Error).message}</div>
          ) : !c?.varias ? (
            <>
              <Vazio titulo="Uma fonte só">O caso tem uma fonte. Importe outra em Fontes de dados → Importar para cruzar os aparelhos.</Vazio>
              {c && <AvisosGoogle c={c} />}
              {pacoteTemMomentosForaDoPadrao() && <Momentos />}
            </>
          ) : (
            <>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {c.fontes.map((f) => (
                  <div key={f.id} className="card p-3">
                    <div className="flex items-center gap-2 font-medium">
                      <Smartphone className="size-4 text-accent" /> {nomeF(f, f.id)}
                    </div>
                    <div className="text-xs text-muted">
                      #{f.id} · {f.tipo === "ufdr" ? "UFDR" : f.tipo === "apple_telematico" ? "Apple" : f.tipo === "google_telematico" ? "Google" : "IPED"} ·{" "}
                      {num(f.itens)} itens
                      {f.imei ? ` · IMEI ${f.imei}` : ""}
                    </div>
                    <div className="mt-1 text-xs">
                      Titular: {f.titulares.map((t) => `${t.nome ? `${t.nome} ` : ""}${t.telefone ?? t.numero}`).join("; ") || "—"}
                    </div>
                  </div>
                ))}
              </div>
              <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                <Kpi
                  rotulo="Entre os aparelhos"
                  valor={num(c.entre_aparelhos?.length ?? 0)}
                  detalhe="conversas de um titular com o outro"
                  icone={<ArrowLeftRight />}
                />
                <Kpi
                  rotulo="Grupos em comum"
                  valor={num(c.grupos?.length ?? 0)}
                  detalhe="o mesmo grupo em mais de um aparelho"
                  icone={<MessagesSquare />}
                  tom="accent-2"
                />
                <Kpi rotulo="Números em comum" valor={num(c.numeros_total ?? 0)} detalhe="terceiros vistos em mais de uma fonte" icone={<Users />} />
                <Kpi
                  rotulo="Mensagens repetidas"
                  valor={num(Object.values(c.duplicatas ?? {}).reduce((a, b) => a + b, 0))}
                  detalhe="registradas por mais de uma fonte (contam uma vez)"
                  icone={<Copy />}
                />
              </div>
              {!!c.emails_em_contas?.length && (
                <section className="card space-y-2 p-4">
                  <div className="text-base font-semibold">Mesmo e-mail em contas diferentes</div>
                  <div className="text-xs text-muted">O mesmo identificador de mensagem (Message-ID): um item em cada conta, sem juntar.</div>
                  {c.emails_em_contas.map((e, i) => (
                    <div key={i} className="text-xs break-words">
                      {e.ts_local ? `${data(e.ts_local)} · ` : ""}
                      {e.assunto ?? "(sem assunto)"}
                      {e.contas.map((x) => (
                        <Link key={x.item_id} to={`/explorar?audio=${x.item_id}`} className="ml-2 text-accent hover:underline">
                          {x.conta ?? `fonte #${x.fonte_id}`}
                        </Link>
                      ))}
                    </div>
                  ))}
                </section>
              )}
              <AvisosGoogle c={c} />
              <Dialogos
                titulo="Entre os aparelhos"
                icone={<ArrowLeftRight className="size-4 text-accent" />}
                lista={c.entre_aparelhos ?? []}
                fontes={fontes}
                vazio="Nenhuma conversa direta entre os titulares das fontes."
              />
              <Dialogos
                titulo="Grupos em comum"
                icone={<MessagesSquare className="size-4 text-accent" />}
                lista={c.grupos ?? []}
                fontes={fontes}
                vazio="Nenhum grupo em comum."
              />
              <section className="card space-y-3 p-4">
                <div className="flex items-center gap-2 text-base font-semibold">
                  <Users className="size-4 text-accent" /> Números em comum{" "}
                  <span className="text-sm font-normal text-muted">
                    ({num(c.numeros_total ?? 0)}
                    {(c.numeros_total ?? 0) > (c.numeros?.length ?? 0) ? `; os ${c.numeros?.length} mais relevantes` : ""})
                  </span>
                </div>
                <div className="text-xs text-muted">
                  Cada coluna mostra o que aquela fonte sabe do número: o nome que o aparelho dá a ele, as conversas e os grupos.
                </div>
                {c.numeros?.length ? (
                  <div className="max-h-[32rem] overflow-auto rounded-lg border border-border">
                    <table className="w-full text-sm">
                      <thead className="sticky top-0 bg-surface-2 text-left text-xs text-muted">
                        <tr>
                          <th className="px-3 py-1.5">Número</th>
                          {c.fontes.map((f) => (
                            <th key={f.id} className="px-3 py-1.5">
                              {nomeF(f, f.id)}
                            </th>
                          ))}
                          <th className="px-3 py-1.5" />
                        </tr>
                      </thead>
                      <tbody>
                        {c.numeros.map((n) => (
                          <tr key={n.numero} className="border-t border-border align-top">
                            <td className="whitespace-nowrap px-3 py-1.5">
                              <div className="font-mono text-xs">{n.telefone}</div>
                              {n.rotulo && <div className="text-xs text-accent">{n.rotulo}</div>}
                            </td>
                            {c.fontes.map((f) => {
                              const d = n.por_fonte[String(f.id)];
                              return (
                                <td key={f.id} className="px-3 py-1.5">
                                  {d ? (
                                    <>
                                      <div>{d.nomes.slice(0, 3).join(", ") || <span className="text-faint">sem nome</span>}</div>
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
                            <td className="whitespace-nowrap px-3 py-1.5 text-right">
                              {n.conversas.length > 0 && !emPacote() && (
                                <Link
                                  className="text-xs text-accent hover:underline"
                                  to={`/explorar?conversas=${n.conversas.join(",")}`}
                                  title="As conversas com este número em todas as fontes, numa linha do tempo só (cada mensagem uma vez)"
                                >
                                  linha do tempo
                                </Link>
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <div className="text-sm text-muted">Nenhum número em comum.</div>
                )}
              </section>
              <section className="card space-y-3 p-4">
                <div className="flex items-center gap-2 text-base font-semibold">
                  <Files className="size-4 text-accent" /> Arquivos iguais em fontes diferentes{" "}
                  <span className="text-sm font-normal text-muted">({num(c.arquivos_total ?? 0)})</span>
                </div>
                <div className="text-xs text-muted">
                  O mesmo arquivo (SHA-256) em mais de uma fonte, fora da mesma mensagem: circulou entre os aparelhos ou chegou aos dois por outro caminho.
                  Figurinhas não entram.
                </div>
                {c.arquivos?.length ? (
                  <ul className="space-y-2 text-sm">
                    {c.arquivos.map((a) => (
                      <li key={a.sha256} className="rounded-lg border border-border p-2">
                        <div className="text-xs text-muted">
                          {a.tipo} · <span className="font-mono">{a.sha256.slice(0, 16)}…</span> · {a.fontes} fontes
                        </div>
                        <div className="mt-1 flex flex-wrap gap-1.5">
                          {a.itens.map((i) =>
                            emPacote() && !i.conversa_id ? (
                              <span key={i.id} className="chip">
                                {nomeF(fontes.get(i.fonte_id), i.fonte_id)} · {i.conversa ?? "—"} · {data(i.ts_local)}
                              </span>
                            ) : (
                              <Link
                                key={i.id}
                                className="chip hover:brightness-125"
                                to={i.conversa_id ? `/conversas/${i.conversa_id}?audio=${i.id}` : `/explorar?sha256=${a.sha256}`}
                              >
                                {nomeF(fontes.get(i.fonte_id), i.fonte_id)} · {i.conversa ?? "—"} · {data(i.ts_local)}
                              </Link>
                            ),
                          )}
                        </div>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <div className="text-sm text-muted">Nenhum.</div>
                )}
              </section>
              {!!c.mesmo_aparelho?.length && <MesmoAparelho lista={c.mesmo_aparelho} fontes={fontes} />}
              {!!Object.keys(c.duplicatas ?? {}).length && (
                <div className="text-xs text-muted">
                  Mensagens repetidas entre as fontes (ficam no caso, cada uma com a sua origem, e contam uma vez):{" "}
                  {Object.entries(c.duplicatas ?? {})
                    .map(([k, v]) => `${num(v)} pelo ${CRITERIO[k] ?? k}`)
                    .join("; ")}
                  .
                </div>
              )}
              {pacoteTemMomentosForaDoPadrao() && <Momentos />}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
