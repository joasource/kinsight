// O painel do detalhe: a linha escolhida por inteiro, com o que cada fonte sabe e os caminhos para as mensagens.
import { Activity, ArrowLeftRight, Clock, MessageSquare, MessagesSquare, Users, X } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import type { ArquivoCruzado, Dialogo, MomentoForaDoPadrao, NumeroCruzado } from "@/api/types";
import { data, dataHora, num } from "@/lib/format";
import { emPacote, pacoteTemEmVolta } from "@/lib/pacote";
import { IconeArquivo } from "@/pages/arquivos/icone";
import { Ocorrencia, porConversa } from "./Arquivos";
import { type Fontes, nomeDialogo, nomeF, tipoArquivo } from "./comum";
import { SO_NO_PERIODO, TabelaLados, VerJuntos } from "./Dialogos";
import { fontesDoArquivo, fontesDoNumero } from "./escolhas";
import { ABRE, detalheUnidade, urlConversaDoMomento, urlMomento } from "./Momentos";

export type Escolhido =
  | { de: "numero"; x: NumeroCruzado }
  | { de: "dialogo"; x: Dialogo; grupo: boolean }
  | { de: "arquivo"; x: ArquivoCruzado }
  | { de: "momento"; x: MomentoForaDoPadrao };

/** Blocos lado a lado quando o painel é largo, empilhados quando é estreito. */
const BLOCOS = "grid grid-cols-[repeat(auto-fit,minmax(min(16rem,100%),1fr))] items-start gap-3";
const NOME_DO_MOMENTO = { pico: "Pico em vários aparelhos", silencio: "Silêncio em vários aparelhos", apagadas: "Muitas mensagens apagadas" };

function Moldura({ icone, titulo, tipo, onFechar, children }: { icone: ReactNode; titulo: string; tipo: string; onFechar: () => void; children: ReactNode }) {
  return (
    <section className="flex h-full min-h-40 flex-col" aria-label="Detalhe">
      <div className="flex flex-none items-center gap-2 border-b border-border px-3 py-1.5">
        {icone}
        {/* não encolhe junto com o tipo: uma fração de pixel já cortaria o telefone */}
        <strong className="max-w-[calc(100%-4.5rem)] flex-none truncate text-sm" title={titulo}>
          {titulo}
        </strong>
        <span className="min-w-0 flex-[0_99_auto] truncate text-xs text-muted">{tipo}</span>
        <button type="button" className="btn btn-ghost ml-auto flex-none p-1" onClick={onFechar} aria-label="Fechar o detalhe" title="Fechar o detalhe">
          <X className="size-4" />
        </button>
      </div>
      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3">{children}</div>
    </section>
  );
}

function Bloco({ titulo, children }: { titulo: string; children: ReactNode }) {
  return (
    <div className="min-w-0 space-y-1.5 rounded-lg border border-border p-3 text-sm" role="group" aria-label={titulo}>
      <div className="truncate font-medium" title={titulo}>
        {titulo}
      </div>
      {children}
    </div>
  );
}

const ICONE = "size-4 flex-none text-accent";

function Numero({ n, fontes, onFechar }: { n: NumeroCruzado; fontes: Fontes; onFechar: () => void }) {
  return (
    <Moldura
      icone={<Users className={ICONE} />}
      titulo={`${n.telefone ?? n.numero}${n.rotulo ? ` · ${n.rotulo}` : ""}`}
      tipo="número em comum"
      onFechar={onFechar}
    >
      {n.conversas.length > 0 && !emPacote() && (
        <Link
          className="chip border-accent/50 text-accent hover:brightness-125"
          to={`/explorar?conversas=${n.conversas.join(",")}`}
          title="As conversas com este número em todas as fontes, numa linha do tempo só (cada mensagem uma vez)"
        >
          <Clock className="size-3" /> linha do tempo
        </Link>
      )}
      <div className={BLOCOS}>
        {fontesDoNumero(n).map((f) => {
          const d = n.por_fonte[String(f)];
          return (
            <Bloco key={f} titulo={nomeF(fontes.get(f), f)}>
              <div className="break-words">{d.nomes.join(", ") || <span className="text-faint">sem nome</span>}</div>
              <div className="text-xs text-muted tabular-nums">
                {[d.contato ? "na agenda" : "fora da agenda", `${num(d.grupos)} grupo${d.grupos === 1 ? "" : "s"}`, `${num(d.itens)} itens em conversa`].join(
                  " · ",
                )}
              </div>
              {d.conversas.length > 0 && (
                <div className="flex flex-wrap gap-1">
                  {d.conversas.map((id, i) => (
                    <Link key={id} className="chip text-accent hover:brightness-125" to={`/conversas/${id}`}>
                      <MessageSquare className="size-3" /> abrir conversa{d.conversas.length > 1 ? ` ${i + 1}` : ""}
                    </Link>
                  ))}
                </div>
              )}
            </Bloco>
          );
        })}
      </div>
    </Moldura>
  );
}

function DoDialogo({ d, grupo, fontes, onFechar }: { d: Dialogo; grupo: boolean; fontes: Fontes; onFechar: () => void }) {
  const Icone = grupo ? MessagesSquare : ArrowLeftRight;
  return (
    <Moldura icone={<Icone className={ICONE} />} titulo={nomeDialogo(d)} tipo={grupo ? "grupo em comum" : "conversa entre os aparelhos"} onFechar={onFechar}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="chip">{num(d.comuns)} mensagens nos dois lados</span>
        <VerJuntos d={d} />
      </div>
      <TabelaLados d={d} fontes={fontes} />
      <p className="text-xs text-muted">Falta no outro, no período comum: {SO_NO_PERIODO}</p>
    </Moldura>
  );
}

function Arquivo({ a, fontes, onFechar }: { a: ArquivoCruzado; fontes: Fontes; onFechar: () => void }) {
  const grupos = porConversa(a.itens);
  return (
    <Moldura
      icone={<IconeArquivo tipo={a.tipo} className={ICONE} />}
      titulo={`${tipoArquivo(a.tipo)} em ${num(a.fontes)} fontes`}
      tipo={`${num(a.itens.length)} ocorrências`}
      onFechar={onFechar}
    >
      <div className="text-xs">
        <span className="text-muted">SHA-256 </span>
        <span className="break-all font-mono">{a.sha256}</span>
      </div>
      <div className={BLOCOS}>
        {fontesDoArquivo(a).map((f) => (
          <Bloco key={f} titulo={nomeF(fontes.get(f), f)}>
            {grupos
              .filter((g) => g[0].fonte_id === f)
              .map((g) => (
                <div key={g[0].id} className="space-y-1">
                  <div className="truncate text-xs text-muted" title={g[0].conversa ?? undefined}>
                    {g[0].conversa ?? "sem conversa"}
                  </div>
                  <div className="flex flex-wrap gap-1">
                    {g.map((i) => (
                      <Ocorrencia key={i.id} i={i} sha={a.sha256} texto={data(i.ts_local)} />
                    ))}
                  </div>
                </div>
              ))}
          </Bloco>
        ))}
      </div>
    </Moldura>
  );
}

function Momento({ m, onFechar }: { m: MomentoForaDoPadrao; onFechar: () => void }) {
  const quando = `${dataHora(m.inicio_local)}${m.tipo === "pico" ? ` – ${m.fim_local.slice(11, 16)}` : ""}`;
  return (
    <Moldura icone={<Activity className={ICONE} />} titulo={quando} tipo={NOME_DO_MOMENTO[m.tipo]} onFechar={onFechar}>
      {(!emPacote() || pacoteTemEmVolta()) && (
        <Link
          className="chip border-accent/50 text-accent hover:brightness-125"
          to={urlMomento(m)}
          title="Tudo o que aconteceu em volta deste momento, em todas as conversas e aparelhos"
        >
          <Clock className="size-3" /> o que aconteceu em volta
        </Link>
      )}
      <div className={BLOCOS}>
        {m.unidades.map((u) => {
          const conversa = urlConversaDoMomento(u);
          return (
            <Bloco key={u.id} titulo={u.rotulo}>
              <div className="text-xs text-muted">{detalheUnidade(m.tipo, u)}</div>
              {conversa && (
                <Link className="chip text-accent hover:brightness-125" to={conversa} title={ABRE[m.tipo]}>
                  <MessageSquare className="size-3" /> abrir conversa
                </Link>
              )}
            </Bloco>
          );
        })}
      </div>
    </Moldura>
  );
}

export function Detalhe({ escolhido, fontes, onFechar }: { escolhido: Escolhido | null; fontes: Fontes; onFechar: () => void }) {
  if (!escolhido)
    return (
      <section className="flex h-full items-center justify-center p-4 text-center text-xs text-muted" aria-label="Detalhe">
        Escolha uma linha para ver o detalhe
      </section>
    );
  if (escolhido.de === "numero") return <Numero n={escolhido.x} fontes={fontes} onFechar={onFechar} />;
  if (escolhido.de === "dialogo") return <DoDialogo d={escolhido.x} grupo={escolhido.grupo} fontes={fontes} onFechar={onFechar} />;
  if (escolhido.de === "arquivo") return <Arquivo a={escolhido.x} fontes={fontes} onFechar={onFechar} />;
  return <Momento m={escolhido.x} onFechar={onFechar} />;
}
