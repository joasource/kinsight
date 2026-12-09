import clsx from "clsx";
import { useQuery } from "@tanstack/react-query";
import { ChevronDown, ChevronUp, ExternalLink, Filter, Link2, Maximize2, Mic, Minimize2, Play, ShieldAlert, TriangleAlert, UserCheck, X } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import type { AudioItem, ConversaDetalhe, PapelVoz, VozDetalhe, VozDoAudio, VozesConversa } from "@/api/types";
import Player from "@/components/Player";
import VozIdentidade from "@/components/VozIdentidade";
import { Avatar } from "@/components/FotoPerfil";
import { Carregando, Modal } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { nomeConta, num } from "@/lib/format";

// ─── Vozes na conversa (falante provável: pista, não perícia de locutor) ─────────

export const nomeVoz = (x: { estado: string; entidade: string | null; rotulo: string }) => (x.estado === "confirmada" && x.entidade ? x.entidade : x.rotulo);

const PAPEL: Record<PapelVoz, { rotulo: string; titulo: string }> = {
  titular: { rotulo: "titular", titulo: "Voz sugerida (ou confirmada) como titular da conta deste backup" },
  contato: { rotulo: "contato", titulo: "Voz do interlocutor: sugestão de contato nesta conversa ou, sem ela, a voz mais frequente que não é de titular" },
  titular_outra: { rotulo: "titular de outra conta", titulo: "Voz sugerida como titular de outra conta apreendida" },
  outra: { rotulo: "outra voz", titulo: "Voz que não é do titular nem do contato desta conversa" },
};

/** Fonte sem remetente (nuvem): o que o analista precisa saber para ler o lado dos balões. Só avisa, não muda lado. */
export function AvisosLadoPorVoz({ v }: { v: VozesConversa }) {
  const titular = v.resumo.find((x) => x.papel === "titular");
  return (
    <div className="mt-2 space-y-1 text-xs text-muted" data-testid="aviso-lado-voz">
      <div>Fonte sem remetente registrado: o lado vem da voz (titular à direita); tracejado = remetente não identificado.</div>
      {titular && v.titular_confirmado === false && (
        <div className="flex flex-wrap items-center gap-1 text-warn">
          <TriangleAlert className="size-3 shrink-0" />
          <span>
            Lado pela voz: titular ainda não confirmado{v.titular_em_varias_contas ? " (a mesma voz foi sugerida como titular de mais de uma conta)" : ""}.
          </span>
          <Link to={`/vozes?voz=${titular.voz_id}`} className="underline hover:brightness-125">
            conferir em Vozes
          </Link>
        </div>
      )}
      {v.um_lado && (
        <div className="flex items-center gap-1">
          <TriangleAlert className="size-3 shrink-0" />
          Só um dos lados tem áudio com voz identificada: não leia a conversa como unilateral.
        </div>
      )}
    </div>
  );
}

export const STATUS_MSG: Record<string, string> = { Read: "lida", Unread: "não lida", Delivered: "entregue", Sent: "enviada", Unsent: "não enviada" };

/** Quem enviou a mensagem, segundo a fonte (UFDR); null quando a fonte não diz (ex.: CSV do IPED). */
export function remetente(a: AudioItem, c: ConversaDetalhe): { chave: string; nome: string; titular: boolean; titulo: string } | null {
  const origem = c.jid.startsWith("backup_google:") ? "pasta Enviados do WhatsApp" : "segundo o relatório";
  if (a.de_titular === 1) return { chave: "titular", nome: nomeConta(c), titular: true, titulo: `Enviada pelo titular da conta (${origem})` };
  if (!a.remetente) return null;
  const nome = a.remetente_nome || a.remetente.split("@")[0];
  return { chave: a.remetente, nome, titular: false, titulo: `Remetente segundo o relatório: ${a.remetente}` };
}

const lado = (x: { papel: PapelVoz }) => (x.papel === "titular" ? "locutor" : "interlocutor");

function Bolinha({ cor }: { cor?: string }) {
  return <span className="inline-block size-2 shrink-0 rounded-full" style={{ background: cor ?? "var(--faint)" }} />;
}

/** Nome do falante provável no topo do balão, na cor da voz (como o remetente num grupo do WhatsApp). */
export function NomeFalante({ f, cor, avatar }: { f: VozDoAudio; cor?: string; avatar?: boolean }) {
  const conf = f.estado === "confirmada" && f.entidade;
  const nome = conf ? f.entidade! : f.rotulo;
  return (
    <Link
      to={`/vozes?voz=${f.voz_id}`}
      onClick={(e) => e.stopPropagation()}
      className={clsx("mb-0.5 flex w-fit items-center gap-1 text-xs hover:underline", conf ? "font-semibold" : "opacity-70")}
      style={{ color: cor }}
      title={`Falante provável pela semelhança de voz${conf ? " (identidade confirmada por analista)" : " (voz sem identidade confirmada)"}: pista, não perícia de locutor. Clique para abrir em Vozes.`}
    >
      {avatar ? <Avatar chaves={[`voz:${f.voz_id}`]} nome={nome} className="size-5 text-[0.5625rem]" /> : <Mic className="size-3" />} {nome}
    </Link>
  );
}

/** Quantas vozes a coluna mostra sem pedir "mostrar todas". */
export const VOZES_VISIVEIS = 15;

/** Coluna à esquerda das mensagens, com rolagem própria: dentro do cabeçalho ela empurrava a conversa para fora da tela
 * (43 vozes no backup de notas de voz do Google). No celular vira folha na metade de baixo. */
export function Falantes({
  v,
  cores,
  filtro,
  onFiltro,
  onIdentificar,
  porVoz = false,
  onFechar,
}: {
  porVoz?: boolean;
  onFechar: () => void;
  v: VozesConversa;
  cores: Map<number, string>;
  filtro: number | "sem" | "diverge" | null;
  onFiltro: (f: number | "sem" | "diverge") => void;
  onIdentificar: (vozId: number) => void;
}) {
  const { podeEditar } = useAuth();
  const [tocar, setTocar] = useState<number | null>(null);
  const [todasAtipicas, setTodasAtipicas] = useState(false);
  const atipicas = todasAtipicas ? v.atipicas : v.atipicas.slice(0, 5);
  const [todasVozes, setTodasVozes] = useState(false);
  // Sempre visível a voz filtrada, mesmo fora das primeiras.
  const lista = todasVozes ? v.resumo : v.resumo.filter((x, i) => i < VOZES_VISIVEIS || x.voz_id === filtro);
  // Até dois avisos aparecem abertos; mais que isso viraria uma coluna só de avisos.
  const nAvisos = v.atipicas.length + (v.divergentes > 0 ? 1 : 0);
  const [verAvisos, setVerAvisos] = useState(false);
  const avisosAbertos = nAvisos <= 2 || verAvisos;
  const [cheia, setCheia] = useState(false);
  const semVoz = v.total - v.com_voz;
  const partes = [
    [v.sem_voz.pouca_fala, "pouca fala"],
    [v.sem_voz.ilegivel, "ilegível"],
    [v.sem_voz.fora_de_grupo, "fora de grupo"],
    [v.sem_voz.nao_processado, "não processado"],
  ].filter(([n]) => n) as [number, string][];
  return (
    <aside
      aria-label="Quem fala nesta conversa (pela voz)"
      className="k-gaveta k-vozes flex w-[22rem] shrink-0 flex-col border-r border-border bg-surface"
      data-cheia={cheia}
    >
      <div className="flex shrink-0 items-center gap-2 border-b border-border px-3 py-2">
        <Mic className="size-4 shrink-0 text-accent" />
        <div className="min-w-0 flex-1 truncate text-sm font-medium">Quem fala (pela voz)</div>
        <Link to="/vozes" className="btn btn-ghost shrink-0 px-2 py-1 text-xs">
          <ExternalLink className="size-3.5" /> Vozes
        </Link>
        <button
          type="button"
          className="btn btn-ghost k-so-cel shrink-0 p-1"
          onClick={() => setCheia(!cheia)}
          title={cheia ? "Mostrar a conversa" : "Tela cheia"}
        >
          {cheia ? <Minimize2 className="size-4" /> : <Maximize2 className="size-4" />}
        </button>
        <button type="button" className="btn btn-ghost shrink-0 p-1" onClick={onFechar} title="Fechar o painel de vozes">
          <X className="size-4" />
        </button>
      </div>
      <div className="min-h-0 flex-1 space-y-2 overflow-y-auto overscroll-contain p-2">
        {nAvisos > 2 && (
          <button
            type="button"
            className="flex w-full items-center gap-2 rounded-lg border border-warn/40 bg-warn/10 px-3 py-1.5 text-left text-xs"
            onClick={() => setVerAvisos(!verAvisos)}
            aria-expanded={verAvisos}
          >
            <TriangleAlert className="size-3.5 shrink-0 text-warn" />
            <span className="flex-1">{num(nAvisos)} avisos de voz</span>
            {verAvisos ? <ChevronUp className="size-3.5" /> : <ChevronDown className="size-3.5" />}
          </button>
        )}
        {avisosAbertos && v.divergentes > 0 && (
          <div className="flex items-start gap-2 rounded-lg border border-warn/40 bg-warn/10 px-3 py-2 text-xs">
            <TriangleAlert className="mt-0.5 size-3.5 shrink-0 text-warn" />
            <div className="flex-1">
              <b>
                {num(v.divergentes)} {v.divergentes === 1 ? "áudio original" : "áudios originais"} com voz diferente da do remetente
              </b>{" "}
              <span className="text-muted">
                (a voz da maioria dos áudios que ele enviou, sem contar encaminhados): outra pessoa usando o aparelho, encaminhamento sem marca ou erro do
                agrupamento.
              </span>
            </div>
            <button className="btn btn-ghost shrink-0 px-1.5 py-0.5 text-xs" onClick={() => onFiltro("diverge")}>
              <Filter className="size-3.5" /> ver
            </button>
          </div>
        )}
        {avisosAbertos &&
          atipicas.map((a) => (
            <div key={a.voz_id} className="flex items-start gap-2 rounded-lg border border-warn/40 bg-warn/10 px-3 py-2 text-xs">
              <TriangleAlert className="mt-0.5 size-3.5 shrink-0 text-warn" />
              <div className="flex-1">
                <b>{a.entidade ?? a.rotulo}</b>: terceira voz, {num(a.n_audios)} {a.n_audios === 1 ? "áudio" : "áudios"}.{" "}
                {a.leitura === "encaminhamento" ? (
                  <span className="text-muted">Todos também estão em conversa com outra pessoa: provável encaminhamento.</span>
                ) : (
                  <span>
                    {a.originais === a.n_audios ? "Nenhum encaminhado" : `${num(a.n_audios - a.originais)} de ${num(a.n_audios)} encaminhados`}: possível outra
                    pessoa usando o aparelho ou ao lado de um dos interlocutores.
                  </span>
                )}
              </div>
              <button className="btn btn-ghost shrink-0 px-1.5 py-0.5 text-xs" onClick={() => onFiltro(a.voz_id)}>
                <Filter className="size-3.5" /> ver
              </button>
            </div>
          ))}
        {avisosAbertos && v.atipicas.length > atipicas.length && (
          <button className="text-xs text-warn hover:underline" onClick={() => setTodasAtipicas(true)}>
            + {num(v.atipicas.length - atipicas.length)} outras vozes atípicas
          </button>
        )}
        <div className="space-y-0.5">
          {lista.map((x, i) => (
            <div key={x.voz_id}>
              {porVoz && (i === 0 || lado(x) !== lado(lista[i - 1])) && (
                <div className="px-2 pb-0.5 pt-1.5 text-[0.625rem] uppercase tracking-widest text-faint">
                  {lado(x) === "locutor" ? "Locutor (titular da conta)" : "Interlocutores"}
                </div>
              )}
              <div className={clsx("rounded-lg px-2 py-1 text-sm", filtro === x.voz_id ? "bg-accent/15" : "hover:bg-surface-2")}>
                <div className="flex items-center gap-2">
                  <button
                    className="grid size-6 shrink-0 place-items-center rounded-full bg-surface-3 text-accent hover:bg-accent hover:text-accent-ink disabled:opacity-40"
                    disabled={x.amostra == null}
                    onClick={() => setTocar((t) => (t === x.voz_id ? null : x.voz_id))}
                    title="Ouvir a amostra desta voz nesta conversa"
                  >
                    {tocar === x.voz_id ? <X className="size-3" /> : <Play className="ml-0.5 size-3" />}
                  </button>
                  <button
                    className="flex min-w-0 flex-1 items-center gap-2 text-left"
                    onClick={() => onFiltro(x.voz_id)}
                    aria-pressed={filtro === x.voz_id}
                    title={`${nomeVoz(x)} — mostrar só os áudios desta voz`}
                  >
                    <Bolinha cor={cores.get(x.voz_id)} />
                    <span className={clsx("truncate", x.estado === "confirmada" && x.entidade ? "font-medium" : "text-muted")}>{nomeVoz(x)}</span>
                    {x.estado === "confirmada" && x.entidade && <UserCheck className="size-3.5 shrink-0 text-ok" />}
                  </button>
                  <span
                    className="shrink-0 font-mono text-xs text-muted"
                    title={`No caso: ${num(x.n_audios_total)} áudios em ${num(x.n_conversas_total)} conversas`}
                  >
                    {num(x.n_audios)} · {x.fracao < 0.01 ? "<1" : Math.round(x.fracao * 100)}%
                  </span>
                </div>
                <div className="flex items-center gap-1 pl-8">
                  <div className="flex min-w-0 flex-1 flex-wrap items-center gap-1">
                    <span className="chip py-0 text-[0.625rem]" title={PAPEL[x.papel].titulo}>
                      {PAPEL[x.papel].rotulo}
                      {x.conta_titular ? ` ${x.conta_titular}` : ""}
                    </span>
                    {x.parecida_com && (
                      <span
                        className="chip py-0 text-[0.625rem] text-faint"
                        title={`Voz parecida (${Math.round(x.parecida_com.similaridade * 100)}%) com a do ${v.resumo.find((r) => r.voz_id === x.parecida_com!.voz_id)?.papel === "titular" ? "titular" : "contato"}: talvez a mesma pessoa em outro ambiente. Compare em Vozes e, se for, funda as duas.`}
                      >
                        ≈ {x.parecida_com.entidade ?? x.parecida_com.rotulo}
                      </span>
                    )}
                    {x.divergentes > 0 && (
                      <span className="chip py-0 text-[0.625rem] text-warn" title="Áudios originais desta voz enviados por um remetente que tem outra voz">
                        <TriangleAlert className="size-3" /> {num(x.divergentes)}
                      </span>
                    )}
                    {x.encaminhados > 0 && (
                      <span className="chip py-0 text-[0.625rem] text-accent-2" title="Áudios desta voz aqui que também estão em conversa com outra pessoa">
                        <Link2 className="size-3" /> {num(x.encaminhados)}
                      </span>
                    )}
                  </div>
                  {podeEditar && (
                    <button className="btn btn-ghost shrink-0 p-1" onClick={() => onIdentificar(x.voz_id)} title="Identificar esta voz">
                      <UserCheck className="size-3.5" />
                    </button>
                  )}
                  <Link to={`/vozes?voz=${x.voz_id}`} className="btn btn-ghost shrink-0 p-1" title="Abrir em Vozes">
                    <ExternalLink className="size-3.5" />
                  </Link>
                </div>
              </div>
              {tocar === x.voz_id && x.amostra != null && (
                <div className="px-2 pb-2 pl-8">
                  <Player id={x.amostra} autoPlay />
                </div>
              )}
            </div>
          ))}
          {v.resumo.length > lista.length && (
            <button className="px-2 py-1 text-xs text-accent hover:underline" onClick={() => setTodasVozes(true)}>
              mostrar todas as {num(v.resumo.length)} vozes
            </button>
          )}
          {semVoz > 0 && (
            <button
              className={clsx(
                "flex w-full items-center gap-2 rounded-lg px-2 py-1 text-left text-sm text-faint",
                filtro === "sem" ? "bg-accent/15" : "hover:bg-surface-2",
              )}
              onClick={() => onFiltro("sem")}
              title="Mostrar só os áudios sem falante pela voz"
            >
              <span className="size-6 shrink-0" />
              <span className="flex-1">sem voz{partes.length > 0 && ` (${partes.map(([n, t]) => `${t} ${num(n)}`).join(" · ")})`}</span>
              <span className="font-mono text-xs">{num(semVoz)}</span>
            </button>
          )}
        </div>
        {!v.processadas && <div className="text-xs text-muted">As vozes deste caso ainda não foram processadas: rode o agrupamento na página Vozes.</div>}
        <div className="flex items-start gap-1.5 text-[0.6875rem] text-faint">
          <ShieldAlert className="mt-0.5 size-3.5 shrink-0" /> {v.aviso} Só vozes com identidade confirmada saem desta tela (TXT, IA e relatório).
        </div>
      </div>
    </aside>
  );
}

export function IdentificarVoz({ vozId, amostra, onClose }: { vozId: number; amostra: number | null; onClose: () => void }) {
  const q = useQuery({ queryKey: ["voz", vozId], queryFn: () => api.get<VozDetalhe>(`/vozes/${vozId}`) });
  return (
    <Modal titulo={q.data ? `Identificar ${q.data.rotulo}` : "Identificar voz"} onClose={onClose} largura="max-w-xl">
      {!q.data ? (
        <Carregando />
      ) : (
        <div className="-mx-5 -mb-5 space-y-3">
          <div className="space-y-2 px-5">
            <div className="text-xs text-muted">
              {num(q.data.n_audios)} áudios em {num(q.data.n_conversas)} conversas no caso.{" "}
              <Link to={`/vozes?voz=${vozId}`} className="text-accent hover:underline">
                Ver todas as amostras em Vozes
              </Link>
            </div>
            {amostra != null && <Player id={amostra} />}
          </div>
          <VozIdentidade v={q.data} />
        </div>
      )}
    </Modal>
  );
}
