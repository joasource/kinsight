import { useInfiniteQuery } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight } from "lucide-react";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import type { ArestaRede, ItensVinculo } from "@/api/types";
import { RelacaoIA } from "./IA";
import { Carregando, Erro } from "@/components/ui";
import { dataHora, dur, num, TIPO_ITEM } from "@/lib/format";
import { emPacote, pacoteTemIaDaRede } from "@/lib/pacote";
import { APP_AGENDA, CAMADAS, ChipConversa, Gaveta, ItemProva, Kpi, ROTULO_N, SEM_ITENS, SENTIDO, TIPO_FATO, brl, entrePessoas, saidaGrupo } from "./comum";

export function PainelVinculo({
  aresta: e,
  nome,
  query,
  maxDireto,
  sha,
  onNo,
  onFechar,
}: {
  aresta: ArestaRede;
  nome: (id: string) => string;
  query: string;
  maxDireto: number;
  sha?: string | null;
  onNo: (id: string) => void;
  onFechar: () => void;
}) {
  const limite = 50;
  const itens = useInfiniteQuery({
    queryKey: ["rede-vinculo", query, e.source, e.target, e.camada],
    initialPageParam: 0,
    queryFn: ({ pageParam }) =>
      api.get<ItensVinculo>(`/rede/vinculo${query}`, { a: e.source, b: e.target, camada: e.camada, max_direto: maxDireto, limite, offset: pageParam }),
    getNextPageParam: (ult, todas) => (todas.length * limite < ult.total ? todas.length * limite : undefined),
    enabled: !SEM_ITENS.has(e.camada) && !emPacote(),
  });
  const lista = itens.data?.pages.flatMap((p) => p.itens) ?? [];
  const total = itens.data?.pages[0]?.total ?? 0;
  const sentido = SENTIDO[e.camada] ?? "enviou";
  const app = (a: string) => APP_AGENDA[a] ?? a;
  return (
    <Gaveta onFechar={onFechar}>
      <div className="label flex items-center gap-1.5">
        {CAMADAS[e.camada].rotulo}
        {e.origem === "ia" && <span className="chip px-1 py-0 text-[0.625rem] text-warn">IA · sugestão</span>}
      </div>
      <div className="mt-1 space-y-0.5 pr-6 text-base font-semibold">
        {[e.source, e.target].map((id) => (
          <button type="button" key={id} className="block text-left hover:text-accent" onClick={() => onNo(id)}>
            {nome(id)}
          </button>
        ))}
      </div>
      <p className="mt-2 text-xs text-faint">{CAMADAS[e.camada].dica}</p>
      {e.saiu && (
        <div className="mt-2 rounded-lg border border-border px-2 py-1 text-xs text-muted" title="Banco do WhatsApp no UFDR">
          {saidaGrupo(e.saiu)} (antes da extração).
        </div>
      )}
      {e.camada === "membro" ? (
        <div className="mt-3 text-sm text-muted">
          {e.saiu ? "Ex-membro do grupo, " : e.admin ? "Administrador do grupo, " : "Membro do grupo, "}sem mensagens no recorte.
        </div>
      ) : (
        <>
          <div className="mt-3 grid grid-cols-2 gap-2">
            <Kpi rotulo={ROTULO_N[e.camada] ?? "Itens"} valor={num(e.n)} />
            {e.ligacoes > 0 && (
              <Kpi rotulo="Ligações" valor={`${num(e.ligacoes_atendidas)}/${num(e.ligacoes)}`} dica={`Atendidas / total · ${dur(e.ligacoes_seg)} ao todo`} />
            )}
            {e.valor != null && <Kpi rotulo="Valores citados" valor={brl(e.valor)} dica="Soma dos valores que a IA conseguiu interpretar nos fatos" />}
          </div>
          {(e.ab > 0 || e.ba > 0) && e.camada !== "agenda" && (
            <div className="mt-2 space-y-1 text-xs text-muted">
              <div className="flex items-center gap-1">
                <ArrowRight className="size-3.5" /> {nome(e.source)} {sentido}: <b className="text-text">{num(e.ab)}</b>
              </div>
              <div className="flex items-center gap-1">
                <ArrowLeft className="size-3.5" /> {nome(e.target)} {sentido}: <b className="text-text">{num(e.ba)}</b>
              </div>
            </div>
          )}
          {e.via.length > 0 && (
            <div className="mt-3">
              <div className="label mb-1">Quem fez a ponte</div>
              <div className="flex flex-wrap gap-1">
                {e.via.map((v) => (
                  <button type="button" key={v.no} className="chip hover:border-accent" onClick={() => onNo(v.no)}>
                    {nome(v.no)} <span className="font-mono text-faint">{num(v.n)}</span>
                  </button>
                ))}
              </div>
            </div>
          )}
          {e.nomes.length > 0 && (
            <div className="mt-3 space-y-1">
              <div className="label mb-1">Como foi salvo</div>
              {e.nomes.map((x, i) => (
                <div key={i} className="rounded-lg bg-surface-2 px-2.5 py-1.5 text-sm">
                  {x.nome ? <b>“{x.nome}”</b> : <span className="text-faint">sem nome</span>}
                  <div className="text-[0.6875rem] text-faint">
                    na agenda de {nome(x.de)} · {app(x.app)}
                  </div>
                </div>
              ))}
            </div>
          )}
          {e.pix.length > 0 && (
            <div className="mt-3 space-y-1">
              <div className="label mb-1">Chaves Pix</div>
              {e.pix.map((x) => (
                <div key={x.chave} className="rounded-lg bg-surface-2 px-2.5 py-1.5 text-sm">
                  <div className="font-mono text-xs">{x.chave}</div>
                  <div>
                    {x.nome} <span className="font-mono text-xs text-muted">{x.documento}</span>
                  </div>
                  <div className="text-[0.6875rem] text-faint">
                    {[x.status, x.instituicao && `instituição ${x.instituicao}`, x.escolhido && "titular escolhido pelo analista"].filter(Boolean).join(" · ")}
                  </div>
                </div>
              ))}
              {!emPacote() && (
                <Link to="/participantes" className="text-xs text-accent hover:underline">
                  Ver o histórico da chave em Participantes
                </Link>
              )}
            </div>
          )}
          {(e.google?.length ?? 0) > 0 && (
            <div className="mt-3 space-y-1">
              <div className="label mb-1">Por que estão ligados</div>
              {e.google!.map((x, i) => (
                <div key={i} className="rounded-lg bg-surface-2 px-2.5 py-1.5 text-sm">
                  {x.texto}
                  {x.oficio && <div className="text-[0.6875rem] text-faint">ofício {x.oficio}</div>}
                </div>
              ))}
              {!emPacote() && (
                <Link to="/fontes/retornos-google" className="text-xs text-accent hover:underline">
                  Ver os ofícios em Retornos do Google
                </Link>
              )}
            </div>
          )}
          {e.fatos.length > 0 && (
            <div className="mt-3 space-y-1">
              <div className="label mb-1">Fatos extraídos pela IA</div>
              {e.fatos.map((x) => (
                <div key={x.id} className="rounded-lg bg-surface-2 px-2.5 py-1.5 text-sm">
                  <div className="flex items-center gap-1.5 text-[0.6875rem] text-faint">
                    <span>{TIPO_FATO[x.tipo] ?? x.tipo}</span>
                    {x.valor && <span>· {x.valor}</span>}
                    <span className={x.estado === "confirmado" ? "text-ok" : ""}>· {x.estado}</span>
                  </div>
                  {x.descricao}
                </div>
              ))}
            </div>
          )}
          {Object.keys(e.por_tipo).length > 0 && (
            <div className="mt-2 flex flex-wrap gap-1">
              {Object.entries(e.por_tipo)
                .sort((a, b) => b[1] - a[1])
                .map(([t, n]) => (
                  <span key={t} className="chip text-[0.6875rem]">
                    {TIPO_ITEM[t] ?? t} {num(n)}
                  </span>
                ))}
            </div>
          )}
          {e.primeiro && (
            <div className="mt-2 text-xs text-muted">
              De {dataHora(e.primeiro)} a {dataHora(e.ultimo)}
            </div>
          )}
          {sha && (
            <Link to={`/explorar?sha256=${sha}`} className="btn mt-3 w-full justify-center">
              Ver todas as ocorrências do arquivo
            </Link>
          )}
        </>
      )}
      {e.conversas.length > 0 && (
        <>
          <div className="label mb-1 mt-4">{e.conversas.length === 1 ? "Conversa" : `Conversas (${e.conversas.length})`}</div>
          <div className="flex flex-wrap gap-1">
            {e.conversas.map((c) => (
              <ChipConversa key={c} id={c} grupo={e.camada !== "direta"} />
            ))}
          </div>
        </>
      )}
      {entrePessoas(e) && pacoteTemIaDaRede() && <RelacaoIA key={`${e.source}|${e.target}`} a={e.source} b={e.target} />}
      {!SEM_ITENS.has(e.camada) && !emPacote() && (
        <>
          <div className="label mb-1.5 mt-4">Itens que sustentam a ligação{total ? ` (${num(total)})` : ""}</div>
          {itens.isLoading && <Carregando />}
          {itens.error && <Erro erro={itens.error} />}
          <div className="space-y-1">
            {lista.map((it) => (
              <ItemProva key={it.id} it={it} nota={e.camada !== "fato"} />
            ))}
          </div>
          {itens.hasNextPage && (
            <button type="button" className="btn mt-2 w-full justify-center" disabled={itens.isFetchingNextPage} onClick={() => itens.fetchNextPage()}>
              {itens.isFetchingNextPage ? "Carregando…" : `Mostrar mais (${num(total - lista.length)})`}
            </button>
          )}
        </>
      )}
    </Gaveta>
  );
}
