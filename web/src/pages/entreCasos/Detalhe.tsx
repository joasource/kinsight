import clsx from "clsx";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Ban, Check, ExternalLink, TriangleAlert, Undo2, X } from "lucide-react";
import { api } from "@/api/client";
import { APARELHO } from "@/lib/preferencias";
import type { ChaveComProvas, OndeAparece, ParDeCasos, Prova } from "@/api/types";
import { Carregando, Erro, Modal, useToast } from "@/components/ui";
import { AVISO, ChipForca, curto, emPalavras, IconeTipo, resumoDoPapel, rotuloTipo, SINAIS, valorDaChave } from "./comum";
import { Miniaturas } from "./Miniaturas";

type Alvo = { item: number | null; conversa_id: number | null };

/** Onde a prova se abre na aplicação, já no caso dela (a aba nova não troca o caso das outras). A conversa vem primeiro: é onde se lê o que veio
 *  antes e depois. E-mail e item de acervo saem dali para a página própria (a de Conversas redireciona). */
export function linksDaProva(p: Alvo, slug: string): { rotulo: "Conversa" | "Explorador" | "Análise"; href: string }[] {
  const caso = `caso=${encodeURIComponent(slug)}`;
  const links: ReturnType<typeof linksDaProva> = [];
  if (p.conversa_id != null) links.push({ rotulo: "Conversa", href: `/conversas/${p.conversa_id}?${p.item != null ? `audio=${p.item}&` : ""}${caso}` });
  if (p.item != null) {
    links.push({ rotulo: "Explorador", href: `/explorar?audio=${p.item}&${caso}` });
    // a Análise é só do computador: no celular o link levaria a um aviso
    if (APARELHO !== "celular") links.push({ rotulo: "Análise", href: `/analise?audio=${p.item}&${caso}` });
  }
  return links;
}

export function LinksDaProva({ p, slug }: { p: Alvo; slug: string }) {
  const links = linksDaProva(p, slug);
  if (!links.length) return null;
  return (
    <span className="ml-auto inline-flex flex-wrap items-center gap-x-2">
      <ExternalLink className="size-3.5 text-muted" />
      <span className="text-muted">Abrir:</span>
      {links.map((l) => (
        <a key={l.rotulo} className="text-accent hover:underline" href={l.href} target="_blank" rel="noopener" aria-label={`Abrir em ${l.rotulo}`}>
          {l.rotulo}
        </a>
      ))}
    </span>
  );
}

/** O número e o trecho também abrem o item: é neles que se clica. */
export function AoItem({ link, className, children }: { link: string | null; className?: string; children: React.ReactNode }) {
  if (!link) return <>{children}</>;
  return (
    <a className={className} href={link} target="_blank" rel="noopener">
      {children}
    </a>
  );
}

export function UmaProva({ p, slug, nomeDoCaso = slug }: { p: Prova; slug: string; nomeDoCaso?: string }) {
  const link = linksDaProva(p, slug)[0]?.href ?? null;
  const origem = [p.origem?.contentor, p.origem?.caminho, p.origem?.msg_uid].filter(Boolean).join(" · ");
  return (
    <li className="rounded-lg border border-border px-2.5 py-2 text-xs">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
        {p.item != null && (
          <AoItem link={link} className="text-accent hover:underline">
            <b className="text-sm">#{p.item}</b>
          </AoItem>
        )}
        {p.registro && <span className="font-medium">{p.registro}</span>}
        {p.quando && <span className="text-muted tabular-nums">{p.quando}</span>}
        <LinksDaProva p={p} slug={slug} />
      </div>
      {/* logo no alto: o painel das provas é baixo, e a imagem ficava cortada */}
      <Miniaturas anexos={p.visuais.flatMap((id) => p.anexos.filter((a) => a.id === id))} item={p.item} caso={slug} nomeDoCaso={nomeDoCaso} />
      {(p.conversa || p.remetente) && (
        <div className="mt-0.5 flex flex-wrap gap-x-3 text-muted">
          {p.conversa && <span>Conversa: {p.conversa}</span>}
          {p.remetente && <span>Remetente: {p.remetente}</span>}
        </div>
      )}
      {p.trecho && (
        <AoItem link={link} className="block rounded hover:bg-surface-2">
          <blockquote className="mt-1 break-words border-l-2 border-border-strong pl-2 text-sm">{p.trecho}</blockquote>
        </AoItem>
      )}
      <div className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 text-faint">
        {p.sha256 && <span title={p.sha256}>SHA-256 {curto(p.sha256)}</span>}
        {p.anexos.map((a) => (
          <span key={a.id} title={a.sha256 ?? undefined} className="break-all">
            Anexo {a.nome ?? a.tipo}
            {a.sha256 && ` · SHA-256 ${curto(a.sha256)}`}
          </span>
        ))}
        {p.fonte && (
          <span title={[p.fonte.sha256 && `SHA-256 ${p.fonte.sha256}`, origem].filter(Boolean).join("\n") || undefined}>
            Fonte: {p.fonte.rotulo ?? "sem nome"}
          </span>
        )}
      </div>
    </li>
  );
}

function Par({
  par,
  nome,
  podeDecidir,
  ocupado,
  onDecidir,
}: {
  par: ParDeCasos;
  nome: (s: string) => string;
  podeDecidir: boolean;
  ocupado: boolean;
  onDecidir: (decisao: "confirmado" | "descartado" | null, nota: string | null) => void;
}) {
  const [nota, setNota] = useState("");
  const quem = par.casos.map(nome).join(" e ");
  return (
    <li className="rounded-lg border border-border px-2.5 py-2" data-par={par.casos.join(",")}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="min-w-0 flex-1 text-sm font-medium">{quem}</span>
        <ChipForca forca={par.forca} />
      </div>
      {par.decisao ? (
        <div className="mt-1 flex flex-wrap items-center gap-2 text-xs">
          <span className={par.decisao === "confirmado" ? "text-ok" : "text-danger"}>
            {par.decisao === "confirmado" ? "Confirmado pelo analista" : "Descartado pelo analista (fora da lista)"}
            {par.nota && `: ${par.nota}`}
          </span>
          {podeDecidir && (
            <button type="button" className="btn text-xs" disabled={ocupado} onClick={() => onDecidir(null, null)}>
              <Undo2 className="size-3.5" /> Desfazer
            </button>
          )}
        </div>
      ) : podeDecidir ? (
        <div className="mt-1.5 flex flex-wrap gap-2">
          <input
            className="input h-8 min-w-0 flex-1 basis-48 py-1 text-sm"
            placeholder="Nota (opcional)"
            aria-label={`Nota sobre ${quem}`}
            maxLength={2000}
            value={nota}
            onChange={(e) => setNota(e.target.value)}
          />
          <button type="button" className="btn text-xs" disabled={ocupado} onClick={() => onDecidir("confirmado", nota.trim() || null)}>
            <Check className="size-3.5 text-ok" /> Confirmar
          </button>
          <button type="button" className="btn text-xs" disabled={ocupado} onClick={() => onDecidir("descartado", nota.trim() || null)}>
            <X className="size-3.5 text-danger" /> Descartar
          </button>
        </div>
      ) : (
        <div className="mt-1 text-xs text-muted">Sem decisão. Para decidir é preciso poder alterar os dois casos.</div>
      )}
    </li>
  );
}

const erroDe = (e: unknown) => (e instanceof Error ? e.message : "Erro");

/** Confirmar, descartar, desfazer e ignorar uma chave; depois de cada um, o que foi lido é pedido de novo. */
export function useAcoesDaChave(c: ChaveComProvas) {
  const qc = useQueryClient();
  const toast = useToast();
  const refazer = () =>
    Promise.all(
      ["entre-casos-cruzar", "entre-casos-chave", "entre-casos-ignorados", "entre-casos-descartados"].map((k) => qc.invalidateQueries({ queryKey: [k] })),
    );
  const erro = (e: unknown) => toast(erroDe(e), "erro");
  const decidir = useMutation({
    mutationFn: (b: { casos: string[]; decisao: "confirmado" | "descartado" | null; nota: string | null }) =>
      api.post("/entre-casos/decisao", { ...b, chave: c.uso }),
    onSuccess: refazer,
    onError: erro,
  });
  // com o motivo, ignora; sem ele, deixa de ignorar
  const ignorar = useMutation({
    mutationFn: (motivo: string | null) =>
      motivo ? api.post("/entre-casos/ignorados", { chave: c.uso, motivo }) : api.delete(`/entre-casos/ignorados?chave=${encodeURIComponent(c.uso)}`),
    onSuccess: refazer,
    onError: erro,
  });
  return { decidir, ignorar };
}
type Acoes = ReturnType<typeof useAcoesDaChave>;

export function AvisoIgnorada({ ignorar, admin }: { ignorar: Acoes["ignorar"]; admin: boolean }) {
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-lg border border-warn/40 p-2.5 text-sm">
      <Ban className="size-4 text-warn" />
      <span className="min-w-0 flex-1">Ignorada em todos os casos: não aparece no cruzamento.</span>
      {admin && (
        <button type="button" className="btn text-xs" disabled={ignorar.isPending} onClick={() => ignorar.mutate(null)}>
          Deixar de ignorar
        </button>
      )}
    </div>
  );
}

/** O que o caso tem da chave: como a escreve, o papel dela e as provas. */
export function BlocoDoCaso({ c, b, r, className }: { c: ChaveComProvas; b: ChaveComProvas["casos"][number]; r: OndeAparece; className?: string }) {
  const info = r.casos.find((x) => x.slug === b.slug);
  return (
    <div className={clsx("rounded-xl border border-border bg-surface-2/40 p-3", className)} data-bloco={b.slug}>
      <div className="flex flex-wrap items-baseline gap-x-2">
        <h3 className="text-sm font-semibold">{info?.nome ?? b.slug}</h3>
        {b.gravado.length > 0 && c.tipo !== "arquivo" && <span className="break-all text-xs text-muted">gravado como {b.gravado.join(", ")}</span>}
      </div>
      {b.aviso && <div className="mt-1 text-xs text-warn">{b.aviso}</div>}
      {b.papeis.map((p) => (
        <div key={p.papel} className="mt-2">
          <div className="text-xs">
            <span className="font-medium text-accent">{emPalavras(p.papel)}</span>
            {p.sinal && <span className="text-warn"> ({SINAIS[p.sinal]})</span>}
            <span className="text-muted tabular-nums"> {resumoDoPapel(p, info?.fuso)}</span>
          </div>
          {p.vivo === false && <div className="mt-1 text-xs text-muted">Nada encontrado agora: o índice deste papel está velho.</div>}
          <ul className="mt-1 space-y-1.5">
            {p.provas.map((prova, i) => (
              <UmaProva key={prova.item ?? i} p={prova} slug={b.slug} nomeDoCaso={info?.nome} />
            ))}
          </ul>
        </div>
      ))}
    </div>
  );
}

export function DecisoesDaChave({ c, r, escrita, decidir }: { c: ChaveComProvas; r: OndeAparece; escrita: Set<string>; decidir: Acoes["decidir"] }) {
  const nome = (s: string) => r.casos.find((x) => x.slug === s)?.nome ?? s;
  return (
    <div>
      <h3 className="mb-1 text-sm font-semibold">Sua decisão sobre a coincidência</h3>
      <ul className="space-y-1.5">
        {c.pares.map((par) => (
          <Par
            key={par.casos.join()}
            par={par}
            nome={nome}
            podeDecidir={par.casos.every((s) => escrita.has(s))}
            ocupado={decidir.isPending}
            onDecidir={(decisao, nota) => decidir.mutate({ casos: par.casos, decisao, nota })}
          />
        ))}
      </ul>
    </div>
  );
}

export function IgnorarEmTodos({ ignorar }: { ignorar: Acoes["ignorar"] }) {
  const [ignorando, setIgnorando] = useState(false);
  const [motivo, setMotivo] = useState("");
  return ignorando ? (
    <form
      className="flex flex-wrap gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        if (motivo.trim()) ignorar.mutate(motivo.trim());
      }}
    >
      <input
        className="input h-8 min-w-0 flex-1 basis-56 py-1 text-sm"
        placeholder="Motivo (ex.: número do órgão)"
        aria-label="Motivo para ignorar"
        maxLength={500}
        value={motivo}
        onChange={(e) => setMotivo(e.target.value)}
        autoFocus
      />
      <button className="btn btn-primary text-xs" disabled={!motivo.trim() || ignorar.isPending}>
        Ignorar
      </button>
      <button type="button" className="btn text-xs" onClick={() => setIgnorando(false)}>
        Cancelar
      </button>
    </form>
  ) : (
    <button
      type="button"
      className="btn text-xs"
      onClick={() => setIgnorando(true)}
      title="Para número do órgão, do analista ou de comércio: sai do cruzamento na instalação inteira"
    >
      <Ban className="size-3.5" /> Ignorar em todos os casos
    </button>
  );
}

function UmaChave({ c, r, escrita, admin }: { c: ChaveComProvas; r: OndeAparece; escrita: Set<string>; admin: boolean }) {
  const { decidir, ignorar } = useAcoesDaChave(c);
  const v = valorDaChave(c);
  return (
    <section className="space-y-3" data-detalhe={c.uso}>
      <div className="flex flex-wrap items-start gap-3">
        <div className="mt-0.5 rounded-lg bg-accent-soft p-1.5 text-accent">
          <IconeTipo tipo={c.tipo} />
        </div>
        <div className="min-w-0 flex-1 basis-40">
          <div className="text-[0.6875rem] uppercase tracking-wide text-faint">{rotuloTipo(c.tipo)}</div>
          <div className="font-semibold [overflow-wrap:anywhere]">{v.titulo}</div>
          {v.sub && <div className="break-all text-xs text-muted">{v.sub}</div>}
        </div>
        {c.forca && <ChipForca forca={c.forca} />}
      </div>
      {c.ignorado && <AvisoIgnorada ignorar={ignorar} admin={admin} />}
      {c.casos.length === 1 && <div className="text-sm text-muted">Aparece em um caso só: não há coincidência entre casos.</div>}
      {c.casos.map((b) => (
        <BlocoDoCaso key={b.slug} c={c} b={b} r={r} />
      ))}
      {!c.ignorado && c.pares.length > 0 && <DecisoesDaChave c={c} r={r} escrita={escrita} decidir={decidir} />}
      {admin && !c.ignorado && (
        <div className="border-t border-border pt-3">
          <IgnorarEmTodos ignorar={ignorar} />
        </div>
      )}
    </section>
  );
}

export type ConsultaDaChave = { chave: string; casos: string | undefined; sugestoes: boolean; versao: string };

/** Cada consulta grava auditoria nos casos: só se repete quando algo muda de verdade. */
export function useOndeAparece({ chave, casos, sugestoes, versao }: ConsultaDaChave, gcTime?: number) {
  const params = { chave, casos, incluir_sugestoes: sugestoes || undefined };
  return useQuery({
    queryKey: ["entre-casos-chave", versao, params],
    queryFn: () => api.get<OndeAparece>("/entre-casos/chave", params),
    staleTime: Infinity,
    retry: false,
    ...(gcTime === undefined ? {} : { gcTime }),
  });
}

/** O que ressalva o que foi lido: índice velho e casos que são a mesma extração. */
export function AvisosDaConsulta({ r }: { r: OndeAparece }) {
  const velhos = r.casos.filter((c) => c.desatualizado);
  return (
    <>
      {velhos.length > 0 && (
        <div className="rounded-lg border border-warn/40 p-2.5 text-xs">Índice desatualizado em {velhos.map((c) => c.nome).join(", ")}: pode faltar coisa.</div>
      )}
      {r.pares_mesma_extracao.map((p) => (
        <div key={p.casos.join()} className="rounded-lg border border-warn/40 p-2.5 text-xs">
          Mesma extração em {p.casos.map((s) => r.casos.find((c) => c.slug === s)?.nome ?? s).join(" e ")} ({p.motivos.join(", ")}): quase tudo coincide, e isso
          não é vínculo.
        </div>
      ))}
    </>
  );
}

export function SemResultado({ r }: { r: OndeAparece }) {
  const fora = [...r.fora.sem_autorizacao, ...r.fora.sem_indice, ...r.fora.indisponivel];
  return (
    <div className="py-6 text-center text-sm">
      <div className="font-medium">Não apareceu em nenhum dos casos consultados.</div>
      <div className="mt-1 text-muted">
        Consultados: {r.casos.map((c) => c.nome).join(", ") || "nenhum"}.{fora.length > 0 && ` Ficaram de fora: ${fora.map((c) => c.nome).join(", ")}.`}
      </div>
    </div>
  );
}

export function Detalhe({
  escrita,
  admin,
  onClose,
  ...consulta
}: ConsultaDaChave & {
  escrita: Set<string>;
  admin: boolean;
  onClose: () => void;
}) {
  const q = useOndeAparece(consulta);
  const r = q.data;
  return (
    <Modal titulo="Onde aparece" onClose={onClose} largura="max-w-3xl">
      {q.isLoading ? (
        <Carregando texto="Lendo as provas…" />
      ) : q.error ? (
        <Erro erro={q.error} />
      ) : (
        r && (
          <div className="space-y-4">
            <div className="flex items-start gap-2 text-xs text-muted">
              <TriangleAlert className="size-4 flex-none text-warn" /> {AVISO}
            </div>
            <AvisosDaConsulta r={r} />
            {r.chaves.length === 0 ? <SemResultado r={r} /> : r.chaves.map((c) => <UmaChave key={c.uso} c={c} r={r} escrita={escrita} admin={admin} />)}
          </div>
        )
      )}
    </Modal>
  );
}
