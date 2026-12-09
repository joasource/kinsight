import clsx from "clsx";
import { useAcertosCortados } from "@/lib/acertosCortados";
import { useQuery } from "@tanstack/react-query";
import { BookOpen, CircleCheck, Copy, ExternalLink, Filter, FolderOpen, Info, MessageCircle, Radio, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api, urlLeitor } from "@/api/client";
import type { Anexo, ColecaoDetalhe, ItemColecao, OrigemColecao } from "@/api/types";
import { Ampliada, Anexos, anexosVisiveis, ItemDrawer, Selos, TextosAnexos } from "@/components/ItemConversa";
import { Carregando, RelBadge, Vazio } from "@/components/ui";
import { VoltarCelular } from "@/lib/celular";
import { useJanela } from "@/lib/janela";
import { data, diaExtenso, hora, nomeConta, nomeConversa, num, semAcento } from "@/lib/format";
import { IaBadge } from "@/lib/llm";
import { useMeta } from "@/components/Layout";
import { nomeFonte } from "@/lib/fontes";
import { SeloFonte, corDaFonte } from "@/components/FontesChips";
import { ChipsMarcadores } from "@/components/Marcadores";

export const ORIGEM_COLECAO: Record<OrigemColecao, { nome: string; plural: string; icone: typeof MessageCircle }> = {
  mensagens: { nome: "Mensagem", plural: "Mensagens", icone: MessageCircle },
  status: { nome: "Status", plural: "Status", icone: Radio },
  aparelho: { nome: "Arquivo do aparelho", plural: "Aparelho", icone: FolderOpen },
};

const remetente = (a: ItemColecao) => (a.de_titular === 1 ? `${nomeConta(a)} (titular)` : a.remetente ? a.remetente_nome || a.remetente.split("@")[0] : null);

/** Coleção do aparelho (todos os vídeos, fotos ou documentos) no lugar da conversa, na página Conversas. */
export default function ColecaoView({ chave }: { chave: string }) {
  const nav = useNavigate();
  const [sp, setSp] = useSearchParams();
  const sel = sp.get("audio") ? Number(sp.get("audio")) : null;
  const [origem, setOrigem] = useState<OrigemColecao | null>(null);
  const [semCopias, setSemCopias] = useState(false);
  const [conversa, setConversa] = useState<number | null>(null);
  const [de, setDe] = useState("");
  const [ate, setAte] = useState("");
  const [busca, setBusca] = useState("");
  const [ampliar, setAmpliar] = useState<Anexo | null>(null);
  const q = useQuery({ queryKey: ["colecao", chave], queryFn: () => api.get<ColecaoDetalhe>(`/colecoes/${chave}`) });
  const c = q.data;
  const { data: meta } = useMeta();
  const fontesMeta = meta?.fontes ?? [];
  const nomeDaFonte =
    c?.fonte != null
      ? nomeFonte(
          fontesMeta.find((f) => f.id === c.fonte),
          c.fonte,
        )
      : null;

  useEffect(() => {
    setOrigem(null);
    setConversa(null);
    setDe("");
    setAte("");
  }, [chave]);

  // De onde vêm os itens (conversas e pastas do aparelho), com quantos itens cada.
  const fontes = useMemo(() => {
    const m = new Map<number, { id: number; nome: string; n: number; origem: OrigemColecao }>();
    for (const a of c?.audios ?? []) {
      const x = m.get(a.conversa_id) ?? { id: a.conversa_id, nome: nomeConversa(a), n: 0, origem: a.colecao_origem };
      x.n++;
      m.set(a.conversa_id, x);
    }
    return [...m.values()].sort((x, y) => y.n - x.n || x.nome.localeCompare(y.nome));
  }, [c]);

  const noCortado = useAcertosCortados(c?.audios, busca);
  const itens = useMemo(() => {
    const t = semAcento(busca.trim());
    return (c?.audios ?? []).filter(
      (a) =>
        (!origem || a.colecao_origem === origem) &&
        (!semCopias || a.copia_de == null) &&
        (conversa == null || a.conversa_id === conversa) &&
        (!de || (a.ts_local ?? "") >= de) &&
        (!ate || (a.ts_local ?? "").slice(0, 10) <= ate) &&
        (!t ||
          noCortado.has(a.id) ||
          semAcento(
            [a.texto, nomeConversa(a), remetente(a), ...anexosVisiveis(a).flatMap((n) => [n.nome, ...(n.extracoes ?? []).map((e) => e.texto)])]
              .filter(Boolean)
              .join(" "),
          ).includes(t)),
    );
  }, [c, origem, semCopias, conversa, de, ate, busca, noCortado]);
  const filtrando = !!origem || semCopias || conversa != null || !!de || !!ate || !!busca.trim();
  const imagens = useMemo(() => itens.flatMap((a) => anexosVisiveis(a).filter((n) => n.tipo === "imagem" && n.tem_arquivo)), [itens]);
  const idx = sel != null ? itens.findIndex((a) => a.id === sel) : -1;
  // Só um trecho fica desenhado (coleções têm milhares de itens).
  const jan = useJanela(itens, idx);

  useEffect(() => {
    if (sel && c) document.getElementById(`msg-${sel}`)?.scrollIntoView({ block: "center" });
    // Rola até o item da URL só quando os dados chegam, não a cada clique (o clique já está à vista).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [c]);

  const selecionar = (id: number | null) =>
    setSp(
      (p) => {
        const n = new URLSearchParams(p);
        if (id == null) n.delete("audio");
        else n.set("audio", String(id));
        return n;
      },
      { replace: true },
    );
  const limpar = () => {
    setOrigem(null);
    setSemCopias(false);
    setConversa(null);
    setDe("");
    setAte("");
    setBusca("");
  };

  if (q.isLoading || !c)
    return (
      <div className="k-md-detalhe flex min-w-0 flex-1 flex-col justify-center">
        {q.isLoading ? <Carregando /> : <Vazio titulo="Coleção não encontrada">Ela some quando o caso não tem itens deste tipo.</Vazio>}
      </div>
    );

  return (
    <>
      <div className="k-md-detalhe flex min-w-0 flex-1 flex-col">
        <div className="k-conv-cab border-b border-border px-6 py-4">
          <VoltarCelular rotulo="Conversas" onClick={() => nav(`/conversas${sp.get("fonte") ? `?fonte=${sp.get("fonte")}` : ""}`)} />
          <div className="flex flex-wrap items-start gap-3">
            <div className="grid size-12 shrink-0 place-items-center rounded-full bg-accent/15 text-2xl">{c.icone}</div>
            <div className="min-w-0 flex-1">
              <div className="flex min-w-0 flex-wrap items-center gap-2">
                <h1 className="truncate text-lg font-semibold">{c.nome}</h1>
                {fontesMeta.length > 1 && nomeDaFonte && <SeloFonte nome={nomeDaFonte} cor={corDaFonte(fontesMeta, c.fonte!)} className="text-xs" />}
              </div>
              <div className="mt-1 flex flex-wrap items-center gap-1.5 text-xs">
                <span className="chip">coleção do aparelho{c.aparelho && ` · ${c.aparelho}`}</span>
                <span className="chip">
                  {num(c.n)} {c.curto}
                </span>
                {(Object.keys(ORIGEM_COLECAO) as OrigemColecao[])
                  .filter((o) => c.origens[o])
                  .map((o) => (
                    <button
                      key={o}
                      onClick={() => setOrigem((x) => (x === o ? null : o))}
                      className={clsx("chip hover:brightness-125", origem === o && "border-accent bg-accent/15 text-accent")}
                      title={`Mostrar só ${o === "mensagens" ? "os anexos de mensagens" : o === "status" ? "os status" : "os arquivos do aparelho sem mensagem"} (clique de novo para tirar o filtro)`}
                    >
                      {ORIGEM_COLECAO[o].plural}: {num(c.origens[o]!)}
                    </button>
                  ))}
                {c.copias > 0 && (
                  <button
                    onClick={() => setSemCopias((x) => !x)}
                    className={clsx("chip hover:brightness-125", semCopias && "border-accent-2 bg-accent-2/15 text-accent-2")}
                    title="O mesmo arquivo (SHA-256) em mais de um lugar aparece uma vez só, no primeiro"
                  >
                    <Copy className="size-3" /> ocultar {num(c.copias)} {c.copias === 1 ? "cópia" : "cópias"}
                  </button>
                )}
                <span className="chip">
                  {data(c.inicio)} – {data(c.fim)}
                </span>
              </div>
            </div>
            <a className="btn" href={urlLeitor(c.id, sel)} target="_blank" rel="noopener" title="Abrir a coleção no leitor (visual de aplicativo de mensagens)">
              <BookOpen className="size-4" /> Leitor
            </a>
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-2 text-xs">
            <select
              className="input min-w-0 max-w-72 truncate py-1 text-xs"
              value={conversa ?? ""}
              onChange={(e) => setConversa(e.target.value ? Number(e.target.value) : null)}
              title="Só os itens de uma conversa ou pasta do aparelho"
            >
              <option value="">Todas as conversas e pastas ({num(fontes.length)})</option>
              {fontes.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.origem === "aparelho" ? "📁 " : ""}
                  {f.nome} ({num(f.n)})
                </option>
              ))}
            </select>
            <label className="flex items-center gap-1 text-faint">
              de <input type="date" className="input py-1 text-xs" value={de} onChange={(e) => setDe(e.target.value)} />
            </label>
            <label className="flex items-center gap-1 text-faint">
              até <input type="date" className="input py-1 text-xs" value={ate} onChange={(e) => setAte(e.target.value)} />
            </label>
            <input className="input w-48 py-1 text-xs" placeholder="Buscar legenda, nome, texto…" value={busca} onChange={(e) => setBusca(e.target.value)} />
          </div>
          {filtrando && (
            <div className="mt-3 flex items-center gap-2 rounded-lg border border-accent-2/40 bg-accent-2/10 px-3 py-1.5 text-xs">
              <Filter className="size-3.5 shrink-0 text-accent-2" />
              <span className="flex-1">
                Mostrando {num(itens.length)} de {num(c.audios.length)}
              </span>
              <button className="btn btn-ghost px-1.5 py-0.5 text-xs" onClick={limpar}>
                <X className="size-3.5" /> limpar
              </button>
            </div>
          )}
          <div className="mt-3 flex items-center gap-2 rounded-lg bg-surface-2/60 px-3 py-1.5 text-[0.6875rem] text-muted">
            <Info className="size-3.5 shrink-0" />
            Reúne, em ordem de data, os itens deste tipo de todas as conversas (inclusive status) e os arquivos encontrados no aparelho sem mensagem. Nenhum
            item muda de lugar: cada um mostra de onde veio, com o link para abrir na conversa. Nos arquivos do aparelho, o horário é o do sistema de arquivos,
            não o de envio.
          </div>
        </div>
        <div ref={jan.rolagem} className="min-h-0 flex-1 overflow-y-auto px-6 py-4 [overflow-anchor:none]">
          {!itens.length && <Vazio titulo="Nenhum item com esses filtros" />}
          {jan.haAntes && <div ref={jan.topo} className="h-px" />}
          {jan.visiveis.map((a, j) => {
            const i = jan.ini + j;
            const ant = itens[i - 1];
            const novoDia = !ant || ant.ts_local?.slice(0, 10) !== a.ts_local?.slice(0, 10);
            const O = ORIGEM_COLECAO[a.colecao_origem];
            const quem = remetente(a);
            return (
              <div key={a.id}>
                {novoDia && (
                  <div className="sticky top-0 z-10 my-3 flex justify-center">
                    <span className="chip bg-surface text-text shadow-sm">{a.ts_local ? diaExtenso(a.ts_local) : "sem data"}</span>
                  </div>
                )}
                <div
                  id={`msg-${a.id}`}
                  onClick={() => selecionar(a.id)}
                  className={clsx(
                    "group mb-2 w-fit min-w-[16rem] max-w-3xl cursor-pointer rounded-2xl border px-3 py-2 transition",
                    a.id === sel ? "border-accent bg-accent-soft" : "border-border bg-surface hover:border-border-strong",
                    a.copia_de != null && "opacity-80",
                  )}
                >
                  <div className="mb-1 flex flex-wrap items-center gap-1.5 text-xs text-muted">
                    <O.icone className="size-3.5 shrink-0" />
                    <span>{O.nome}</span>
                    <span className="text-faint">·</span>
                    <Link
                      to={`/conversas/${a.conversa_id}?audio=${a.id}`}
                      onClick={(e) => e.stopPropagation()}
                      className="inline-flex min-w-0 items-center gap-1 font-medium text-accent hover:underline"
                      title="Abrir na conversa, nesta mensagem"
                    >
                      <span className="truncate">{nomeConversa(a)}</span> <ExternalLink className="size-3 shrink-0" />
                    </Link>
                  </div>
                  {quem && <div className={clsx("mb-0.5 text-xs font-semibold", a.de_titular === 1 ? "text-accent" : "text-accent-2")}>{quem}</div>}
                  <Anexos a={a} onAmpliar={setAmpliar} />
                  {a.texto && <div className="whitespace-pre-wrap break-words text-sm leading-relaxed">{a.texto}</div>}
                  {!anexosVisiveis(a).length && !a.texto && <i className="text-sm text-faint">arquivo não disponível na extração</i>}
                  <TextosAnexos a={a} />
                  {a.llm_resumo && <div className="mt-1 text-xs text-accent-2">{a.llm_resumo}</div>}
                  <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[0.6875rem] text-faint">
                    <span className="font-mono">{hora(a.ts_local)}</span>
                    <Selos a={a} />
                    {a.copias > 1 && (
                      <span
                        className="chip py-0 text-accent-2"
                        title={`O mesmo arquivo (SHA-256) aparece ${a.copias} vezes nesta coleção${a.copia_de != null ? ` — a primeira é o item #${a.copia_de}` : ""}`}
                      >
                        <Copy className="size-3" /> {a.copia_de != null ? "cópia · " : ""}
                        {a.copias}×
                      </span>
                    )}
                    <IaBadge n={a.llm_relevancia} triagem={a.llm_triagem} />
                    <RelBadge n={a.relevancia} />
                    {a.verificado && <CircleCheck className="size-3.5 text-ok" />}
                    <ChipsMarcadores nomes={a.tags} />
                  </div>
                </div>
              </div>
            );
          })}
          {jan.haDepois && (
            <div ref={jan.fundo}>
              <Carregando texto="Carregando mais itens…" />
            </div>
          )}
        </div>
      </div>
      {sel != null && c.audios.some((a) => a.id === sel) && (
        <ItemDrawer
          key={sel}
          id={sel}
          comLinkConversa
          remetente={(a) => (a.de_titular === 1 ? nomeConta(a) : a.remetente ? a.remetente_nome || a.remetente.split("@")[0] : null)}
          onClose={() => selecionar(null)}
          onPrev={idx > 0 ? () => selecionar(itens[idx - 1].id) : undefined}
          onNext={idx >= 0 && idx < itens.length - 1 ? () => selecionar(itens[idx + 1].id) : undefined}
        />
      )}
      {ampliar && <Ampliada lista={imagens} atual={ampliar} onTrocar={setAmpliar} onClose={() => setAmpliar(null)} />}
    </>
  );
}
