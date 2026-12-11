import { AdminAudio } from "./AdminAcoes";
import clsx from "clsx";
import {
  ChevronDown,
  ChevronUp,
  CircleCheck,
  Copy,
  ExternalLink,
  Fingerprint,
  FolderTree,
  Info,
  Link2,
  Mic,
  Sparkles,
  Tag,
  TriangleAlert,
  X,
} from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useAtalhos, useTecla } from "@/lib/atalhos";
import { DicaAtalhos } from "./Atalhos";
import { Link, useLocation } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ehItemDeAcervo, ehItemDeArquivos, urlEmArquivos } from "@/lib/acervos";
import { api } from "@/api/client";
import type { AudioDetalhe, AudioItem } from "@/api/types";
import { useAuth } from "@/lib/auth";
import { dataHora, dur, FONTE_TS, nomeConta, nomeConversa, RELEVANCIA, TIPO_CONVERSA } from "@/lib/format";
import LlmPainel from "./LlmPainel";
import { BlocoAtividade } from "./BlocoAtividade";
import { BlocoBackupGoogle, BlocoDrive } from "./BlocoDrive";
import { BlocoFotos } from "./BlocoFotos";
import { descricaoLigacao, ehAudio, LinkMomento, nomeTipo } from "./ItemConversa";
import Player, { type PlayerHandle } from "./Player";
import { ProcessarItem } from "./Processar";
import { ChipMarcador } from "./Marcadores";
import { useMarcadores } from "@/lib/marcadores";
import { BotaoTranscricaoManual, SeloTranscricao } from "./TranscricaoManual";
import { Carregando, Destaque, RelBadge, StatusBadge, useToast } from "./ui";

function Secao({ titulo, children, icone }: { titulo: string; children: ReactNode; icone?: ReactNode }) {
  return (
    <section className="border-t border-border px-5 py-4">
      <div className="label mb-2.5 flex items-center gap-1.5 [&>svg]:size-3.5">
        {icone}
        {titulo}
      </div>
      {children}
    </section>
  );
}

function LinhaMini({ a, onClick, atual }: { a: AudioItem; onClick: () => void; atual?: boolean }) {
  return (
    <button
      onClick={onClick}
      className={clsx("flex w-full gap-3 rounded-lg px-2 py-1.5 text-left text-sm transition hover:bg-surface-2", atual && "bg-accent-soft")}
    >
      <span className="w-12 shrink-0 font-mono text-xs text-faint tabular-nums">{a.ts_local?.slice(11, 16)}</span>
      <span className="line-clamp-2 min-w-0 flex-1 text-muted">
        {ehAudio(a) ? (
          a.transcricao || <i>sem transcrição</i>
        ) : a.item_tipo === "ligacao" ? (
          <i>{descricaoLigacao(a.ligacao)}</i>
        ) : (
          a.texto || <i>{nomeTipo(a.item_tipo ?? "outro", 1)}</i>
        )}
      </span>
      <RelBadge n={a.relevancia} compacto />
    </button>
  );
}

function Parecidos({ id, onSelect }: { id: number; onSelect: (id: number) => void }) {
  const { data } = useQuery({
    queryKey: ["parecidos", id],
    queryFn: () => api.get<{ indice: boolean; itens: AudioItem[] }>(`/audios/${id}/parecidos`, { limit: 8 }),
    staleTime: 60_000,
  });
  if (!data?.indice || data.itens.length === 0) return null;
  return (
    <Secao titulo="Áudios de conteúdo parecido" icone={<Sparkles />}>
      <p className="mb-2 text-xs text-muted">Pelo sentido da fala (busca por significado), em qualquer conversa. Número = semelhança de 0 a 100.</p>
      <div className="space-y-0.5">
        {data.itens.map((p) => (
          <button
            key={p.id}
            onClick={() => onSelect(p.id)}
            className="flex w-full gap-3 rounded-lg px-2 py-1.5 text-left text-sm transition hover:bg-surface-2"
          >
            <span className="w-8 shrink-0 font-mono text-xs text-accent tabular-nums">
              {p.busca?.similaridade != null ? Math.round(p.busca.similaridade * 100) : ""}
            </span>
            <span className="min-w-0 flex-1">
              <span className="block truncate text-xs text-faint">
                {nomeConversa(p)} · {dataHora(p.ts_local)}
              </span>
              <span className="line-clamp-2 text-muted">
                {p.busca?.inicio != null && p.busca.fim != null
                  ? (p.transcricao || p.texto || "").slice(p.busca.inicio, p.busca.fim)
                  : p.transcricao || p.texto}
              </span>
            </span>
            <RelBadge n={p.relevancia} compacto />
          </button>
        ))}
      </div>
    </Secao>
  );
}

function Meta({ k, v, mono, copiar }: { k: string; v: ReactNode; mono?: boolean; copiar?: string | null }) {
  const toast = useToast();
  return (
    <div className="grid grid-cols-[110px_1fr] gap-2 py-1 text-xs">
      <div className="text-faint">{k}</div>
      <div className={clsx("min-w-0 break-all text-muted", mono && "font-mono text-[0.6875rem]")}>
        {v}
        {copiar && (
          <button
            className="ml-1.5 inline-flex align-middle text-faint hover:text-accent"
            title="Copiar"
            onClick={() => navigator.clipboard.writeText(copiar).then(() => toast("Copiado."))}
          >
            <Copy className="size-3" />
          </button>
        )}
      </div>
    </div>
  );
}

export default function AudioDrawer({
  id,
  onClose,
  onSelect,
  onPrev,
  onNext,
  termos = [],
  embutido,
}: {
  id: number;
  /** Dentro de uma região da página Análise: ocupa a região toda, sem a borda e a largura fixa da gaveta. */
  embutido?: boolean;
  onClose: () => void;
  onSelect: (id: number) => void;
  onPrev?: () => void;
  onNext?: () => void;
  termos?: string[];
}) {
  const { podeEditar } = useAuth();
  const emArquivos = useLocation().pathname.startsWith("/arquivos");
  const qc = useQueryClient();
  const toast = useToast();
  const player = useRef<PlayerHandle>(null);
  const { data: a, isLoading } = useQuery({
    queryKey: ["audio", id],
    queryFn: () => api.get<AudioDetalhe>(`/audios/${id}`),
  });
  const [nota, setNota] = useState("");
  const [novaTag, setNovaTag] = useState("");
  const [meta, setMeta] = useState(false);

  useEffect(() => setNota(a?.nota ?? ""), [a?.id, a?.nota]);

  const invalidar = () => {
    qc.invalidateQueries({ queryKey: ["audio", id] });
    qc.invalidateQueries({ queryKey: ["audios"] });
    qc.invalidateQueries({ queryKey: ["conversa"] });
  };

  const revisar = useMutation({
    mutationFn: (body: { relevancia?: number | null; verificado?: boolean; nota?: string }) => api.put(`/audios/${id}/revisao`, body),
    onSuccess: invalidar,
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  const tags = useMutation({
    mutationFn: (t: string[]) => api.put(`/audios/${id}/tags`, { tags: t }),
    onSuccess: () => {
      invalidar();
      qc.invalidateQueries({ queryKey: ["meta"] });
      qc.invalidateQueries({ queryKey: ["marcadores"] });
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  const marcadores = useMarcadores();

  // Atalhos de teclado (lib/atalhos.ts; teclas trocáveis em Personalizar).
  useAtalhos("gaveta", {
    "gaveta.fechar": onClose,
    "gaveta.tocar": () => player.current?.alternar(),
    "gaveta.proximo": onNext && (() => onNext()),
    "gaveta.anterior": onPrev && (() => onPrev()),
    ...(podeEditar && a
      ? {
          ...Object.fromEntries([0, 1, 2, 3].map((n) => [`gaveta.relevancia-${n}`, () => revisar.mutate({ relevancia: n })])),
          "gaveta.verificado": () => revisar.mutate({ verificado: !a.verificado }),
        }
      : {}),
  });
  const comTecla = useTecla();

  return (
    <aside
      className={
        embutido
          ? "flex h-full min-w-0 flex-1 flex-col bg-surface"
          : "k-gaveta slide-in flex h-full w-[480px] shrink-0 flex-col border-l border-border bg-surface"
      }
    >
      <div className="flex items-center gap-2 border-b border-border px-5 py-3">
        <div className="min-w-0 flex-1">
          <div className="truncate font-semibold">{a ? nomeConversa(a) : "…"}</div>
          <div className="truncate text-xs text-muted">
            {a && (
              <>
                {TIPO_CONVERSA[a.conversa_tipo]} · conta {nomeConta(a)}
              </>
            )}
          </div>
        </div>
        {onPrev && (
          <button className="btn btn-ghost p-1.5" onClick={onPrev} title={comTecla("Anterior", "gaveta.anterior")}>
            <ChevronUp className="size-4" />
          </button>
        )}
        {onNext && (
          <button className="btn btn-ghost p-1.5" onClick={onNext} title={comTecla("Próximo", "gaveta.proximo")}>
            <ChevronDown className="size-4" />
          </button>
        )}
        <button className="btn btn-ghost p-1.5" onClick={onClose} title={comTecla("Fechar", "gaveta.fechar")}>
          <X className="size-4" />
        </button>
      </div>

      {isLoading || !a ? (
        <Carregando />
      ) : (
        <div className="min-h-0 flex-1 overflow-y-auto">
          <div className="space-y-3 px-5 py-4">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="chip font-mono text-text">#{a.id}</span>
              <span className="chip" title={FONTE_TS[a.ts_fonte]}>
                {dataHora(a.ts_local, true)}
              </span>
              <span className="chip">{dur(a.duracao)}</span>
              {a.confianca != null && <span className="chip">conf. {a.confianca.toFixed(2)}</span>}
              <StatusBadge s={a.status_transcricao} />
              {a.n_ocorrencias > 1 && (
                <span className="chip border-accent-2/40 text-accent-2">
                  <Link2 className="size-3" /> {a.n_ocorrencias} ocorrências
                </span>
              )}
              {a.verificado && (
                <span className="chip border-ok/40 text-ok">
                  <CircleCheck className="size-3" /> verificado
                </span>
              )}
              {a.falante && (
                <Link
                  to={`/vozes?voz=${a.falante.id}`}
                  className={clsx("chip hover:border-accent", a.falante.estado === "confirmada" ? "border-accent/40 text-accent" : "text-muted")}
                  title="Falante provável pela semelhança de voz (pista, não perícia de locutor)"
                >
                  <Mic className="size-3" /> {a.falante.estado === "confirmada" && a.falante.entidade ? a.falante.entidade : a.falante.rotulo}
                </Link>
              )}
              {ehAudio(a) && <SeloTranscricao manual={a.transcricao_manual} tem={!!a.transcricao} />}
              {a.transcricao_versao && (
                <span className="chip" title="Versão da transcrição em uso (a do IPED fica guardada)">
                  {a.transcricao_versao}
                </span>
              )}
            </div>
            <AdminAudio a={a} onApagado={onClose} />
            <ProcessarItem a={a} />
            {a.tem_arquivo ? (
              <Player ref={player} id={a.id} />
            ) : (
              <div className="rounded-xl border border-warn/40 p-3 text-sm text-warn">Arquivo de áudio não localizado.</div>
            )}
            <div className="rounded-xl bg-surface-2/60 p-4 text-[0.9375rem] leading-relaxed">
              {a.transcricao ? <Destaque texto={a.transcricao} termos={termos} /> : <i className="text-faint">Sem transcrição.</i>}
            </div>
            {podeEditar && (ehAudio(a) || a.item_tipo === "video") && <BotaoTranscricaoManual id={a.id} manual={a.transcricao_manual} />}
            {a.status_transcricao === "baixa_confianca" && !a.transcricao_manual && (
              <div className="flex items-start gap-2 text-xs text-warn">
                <TriangleAlert className="mt-0.5 size-3.5 shrink-0" />
                Transcrição de baixa confiança: confirme ouvindo o áudio antes de usar o conteúdo.
              </div>
            )}
          </div>

          {a.llm && <LlmPainel llm={a.llm} id={a.id} />}

          <Secao titulo="Revisão do analista" icone={<CircleCheck />}>
            <div className="flex flex-wrap items-center gap-2">
              <div className="inline-flex rounded-[10px] border border-border bg-surface-2 p-0.5">
                {RELEVANCIA.map((r, i) => (
                  <button
                    key={r}
                    disabled={!podeEditar}
                    onClick={() => revisar.mutate({ relevancia: a.relevancia === i ? null : i })}
                    className={clsx(
                      "rounded-lg px-2.5 py-1 text-xs font-medium transition",
                      a.relevancia === i ? "text-[#04121a]" : "text-muted hover:text-text",
                    )}
                    style={a.relevancia === i ? { background: `var(--rel-${i})` } : undefined}
                    title={comTecla(r, `gaveta.relevancia-${i}`)}
                  >
                    {r}
                  </button>
                ))}
              </div>
              <button
                disabled={!podeEditar}
                className={clsx("btn", a.verificado && "border-ok/50 text-ok")}
                onClick={() => revisar.mutate({ verificado: !a.verificado })}
                title={comTecla("Marcar como verificado", "gaveta.verificado")}
              >
                <CircleCheck className="size-4" /> {a.verificado ? "Verificado" : "Marcar verificado"}
              </button>
            </div>
            <textarea
              className="input mt-3 min-h-20 w-full resize-y"
              placeholder={podeEditar ? "Nota do analista (salva ao sair do campo)…" : "Sem permissão de edição"}
              disabled={!podeEditar}
              value={nota}
              onChange={(e) => setNota(e.target.value)}
              onBlur={() => nota !== (a.nota ?? "") && revisar.mutate({ nota })}
            />
            <div className="mt-2 flex flex-wrap items-center gap-1.5">
              <Tag className="size-3.5 text-faint" />
              {a.tags.map((t) => (
                <ChipMarcador key={t} nome={t} cor={marcadores.cor(t)} texto={marcadores.texto(t)} dica={marcadores.porNome.get(t)?.comentario}>
                  {podeEditar && (
                    <button
                      onClick={() => tags.mutate(a.tags.filter((x) => x !== t))}
                      className="opacity-70 hover:opacity-100"
                      aria-label={`Tirar o marcador ${t}`}
                    >
                      <X className="size-3" />
                    </button>
                  )}
                </ChipMarcador>
              ))}
              {podeEditar && (
                <input
                  className="input w-36 py-1 text-xs"
                  placeholder="+ marcador"
                  list={`k-marcadores-${a.id}`}
                  value={novaTag}
                  onChange={(e) => setNovaTag(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && novaTag.trim()) {
                      tags.mutate([...a.tags, novaTag.trim()]);
                      setNovaTag("");
                    }
                  }}
                />
              )}
              <datalist id={`k-marcadores-${a.id}`}>
                {marcadores.lista
                  .filter((m) => !a.tags.includes(m.nome))
                  .map((m) => (
                    <option key={m.nome} value={m.nome} />
                  ))}
              </datalist>
            </div>
            {a.revisado_por && (
              <div className="mt-2 text-[0.6875rem] text-faint">
                Última revisão: {a.revisado_por} em {dataHora(a.revisado_em)}
              </div>
            )}
          </Secao>

          <Secao titulo={`Contexto na conversa · sessão ${a.sessao}`}>
            <div className="space-y-0.5">
              {a.contexto_antes.map((c) => (
                <LinhaMini key={c.id} a={c} onClick={() => onSelect(c.id)} />
              ))}
              <LinhaMini a={a} atual onClick={() => undefined} />
              {a.contexto_depois.map((c) => (
                <LinhaMini key={c.id} a={c} onClick={() => onSelect(c.id)} />
              ))}
            </div>
            {!ehItemDeAcervo(a.app) && (
              <Link to={`/conversas/${a.conversa_id}?audio=${a.id}`} className="btn btn-ghost mt-2 px-2 text-xs text-accent">
                <ExternalLink className="size-3.5" /> {a.app === "email" ? "Abrir no leitor de e-mails" : "Abrir conversa completa"}
              </Link>
            )}
            {ehItemDeArquivos(a.app) && !emArquivos && (
              <Link to={urlEmArquivos(a.id)} className="btn btn-ghost mt-2 px-2 text-xs text-accent">
                <FolderTree className="size-3.5" /> Abrir em Arquivos
              </Link>
            )}
            {!embutido && <LinkMomento a={a} className="mt-2" />}
          </Secao>

          {a.ocorrencias.length > 0 && (
            <Secao titulo="Mesmo conteúdo (SHA-256) em outros locais" icone={<Link2 />}>
              <p className="mb-2 text-xs text-muted">Arquivo idêntico em outra conversa ou conta: espelho entre os aparelhos ou encaminhamento.</p>
              {a.ocorrencias.map((o) => (
                <button
                  key={o.id}
                  onClick={() => onSelect(o.id)}
                  className="flex w-full items-center justify-between gap-2 rounded-lg px-2 py-1.5 text-left text-sm hover:bg-surface-2"
                >
                  <span className="truncate">
                    {nomeConversa(o)} <span className="text-faint">· conta {nomeConta(o)}</span>
                  </span>
                  <span className="shrink-0 font-mono text-xs text-faint">{dataHora(o.ts_local)}</span>
                </button>
              ))}
            </Secao>
          )}

          <Parecidos id={a.id} onSelect={onSelect} />

          {Object.keys(a.regex).length > 0 && (
            <Secao titulo="Padrões detectados pelo IPED (pistas)" icone={<Info />}>
              <p className="mb-2 text-xs text-muted">Detectados por expressão regular sobre o texto — sujeitos a falso positivo.</p>
              {Object.entries(a.regex).map(([k, v]) => (
                <Meta key={k} k={k} v={v} mono />
              ))}
            </Secao>
          )}

          <BlocoFotos a={a} />
          <BlocoAtividade a={a} />
          <BlocoDrive a={a} />
          <BlocoBackupGoogle a={a} />

          <Secao titulo="Cadeia de custódia" icone={<Fingerprint />}>
            <Meta k="SHA-256" v={a.sha256} mono copiar={a.sha256} />
            <Meta
              k="Hash conferido"
              v={
                a.hash_ok === 1 ? (
                  <span className="text-ok">confere com o arquivo</span>
                ) : a.hash_ok === 0 ? (
                  <span className="text-danger">DIVERGENTE</span>
                ) : (
                  "não verificado"
                )
              }
            />
            {a.iped_id != null && <Meta k="ID no IPED" v={a.iped_id} mono copiar={String(a.iped_id)} />}
            <Meta k="Arquivo" v={a.nome} mono />
            {meta && (
              <>
                <Meta k="MD5" v={a.md5} mono />
                <Meta k="Tamanho" v={`${a.tamanho?.toLocaleString("pt-BR")} bytes`} />
                <Meta k="Data/hora UTC" v={a.ts_utc} mono />
                <Meta k="Fonte da data" v={FONTE_TS[a.ts_fonte] ?? a.ts_fonte} />
                <Meta k="Conversa (JID)" v={a.jid} mono copiar={a.jid} />
                <Meta k="Origem" v={a.origem} />
                {a.container && <Meta k="Contêiner .zip" v={a.container} mono />}
                <Meta k="Caminho IPED" v={a.path} mono copiar={a.path} />
              </>
            )}
            <button className="btn btn-ghost mt-1 px-2 text-xs" onClick={() => setMeta((m) => !m)}>
              {meta ? "Menos detalhes" : "Mais detalhes"}
            </button>
          </Secao>
          <DicaAtalhos
            className="px-5 pb-5"
            ids={[
              ["gaveta.tocar", "tocar"],
              ["gaveta.proximo", "próximo"],
              ["gaveta.anterior", "anterior"],
              ["gaveta.relevancia-0", "gaveta.relevancia-3", "relevância"],
              ["gaveta.verificado", "verificado"],
              ...(a.llm && !a.llm.triagem
                ? [
                    ["triagem.confirmar", "confirmar IA"],
                    ["triagem.descartar", "descartar IA"],
                  ]
                : []),
              ["gaveta.fechar", "fechar"],
            ]}
          />
        </div>
      )}
    </aside>
  );
}
