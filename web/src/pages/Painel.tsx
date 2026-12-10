import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { Activity, Check, ChevronDown, Crosshair, Database, LayoutGrid, Lock, Plus, RotateCcw, Smartphone } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "@/api/client";
import type { PainelCaso } from "@/api/types";
import { Cabecalho, useMeta } from "@/components/Layout";
import FilterBar from "@/components/FilterBar";
import { data, dataHora, num } from "@/lib/format";
import { useCaso } from "@/lib/caso";
import { useFiltros, useLembrarFiltros } from "@/lib/filtros";
import { useLayout } from "@/lib/layout";
import { MINHA } from "@/lib/painel";
import { CHAVES_BLOCOS, algumaTravada, definir, usePreferencias } from "@/lib/preferencias";
import EditorAbas from "./painel/EditorAbas";
import Grade from "./painel/Grade";
import { abasPainel, type AbaPainel, type IdAba } from "./painel/registro";

function FaixaCaso() {
  const { data: c } = useQuery({ queryKey: ["painel", "caso"], queryFn: () => api.get<PainelCaso>("/stats/painel/caso"), staleTime: 60_000 });
  if (!c) return null;
  const aparelhos = c.aparelhos.map((a) => [a.fabricante, a.modelo].filter(Boolean).join(" ") || a.nome).filter(Boolean);
  return (
    <div className="card flex flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3 text-sm fade-in">
      <div className="min-w-0">
        <div className="font-semibold">{c.nome}</div>
        <div className="text-xs text-muted">
          {[c.procedimento, c.orgao].filter(Boolean).join(" · ") || (
            <Link to="/caso" className="hover:text-accent">
              Informe procedimento e órgão em Configurações do caso
            </Link>
          )}
        </div>
      </div>
      <div className="flex items-center gap-1.5 text-xs">
        <Crosshair className="size-3.5 text-danger" />
        {c.alvos.length ? (
          <span className="flex flex-wrap gap-1">
            {c.alvos.map((a) => (
              <Link key={a.id} to={`/pessoas?id=${a.id}`} className="chip hover:border-accent">
                {a.nome}
              </Link>
            ))}
          </span>
        ) : (
          <span className="text-faint">nenhum alvo marcado</span>
        )}
      </div>
      <div className="flex items-center gap-1.5 text-xs text-muted" title={c.fontes.map((f) => f.rotulo || f.tipo).join(", ")}>
        <Smartphone className="size-3.5" />
        {aparelhos.length ? aparelhos.join(", ") : `${c.fontes.length} fonte(s)`}
      </div>
      <div className="flex items-center gap-1.5 text-xs text-muted">
        <Activity className="size-3.5" />
        {data(c.inicio)} – {data(c.fim)} · {num(c.itens)} itens
      </div>
      {!!c.fontes_fora?.length && (
        <Link
          to="/fontes"
          className="chip border-warn/50 bg-warn/10 text-warn hover:brightness-125"
          title={c.fontes_fora.map((f) => f.rotulo || `Fonte #${f.id}`).join("\n")}
        >
          {c.fontes_fora.length === 1
            ? `1 fonte fora do caso (${c.fontes_fora[0].rotulo || `#${c.fontes_fora[0].id}`})`
            : `${c.fontes_fora.length} fontes fora do caso`}{" "}
          — não entra nos números
        </Link>
      )}
      {c.ultima_importacao && <div className="text-xs text-faint sm:ml-auto">última importação {dataHora(c.ultima_importacao)}</div>}
    </div>
  );
}

/** Botões das abas do Painel; ``enxuto``: só as principais e um menu "Mais" com o resto. */
function AbasPainel({
  abas,
  principais,
  aba,
  trocar,
  enxuto,
}: {
  abas: AbaPainel[];
  principais: IdAba[];
  aba: IdAba;
  trocar: (id: IdAba) => void;
  enxuto: boolean;
}) {
  const [mais, setMais] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!mais) return;
    const fora = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setMais(false);
    document.addEventListener("mousedown", fora);
    return () => document.removeEventListener("mousedown", fora);
  }, [mais]);
  const classe = (ativa: boolean) =>
    clsx(
      "flex shrink-0 items-center gap-1.5 rounded-lg border px-3 py-1.5 text-sm transition",
      ativa ? "border-accent/50 bg-accent-soft font-medium text-accent" : "border-transparent text-muted hover:bg-surface-2 hover:text-text",
    );
  const visiveis = enxuto ? abas.filter((a) => principais.includes(a.id)) : abas;
  const outras = enxuto ? abas.filter((a) => !principais.includes(a.id)) : [];
  const outraAtual = outras.find((a) => a.id === aba);
  return (
    <nav className={clsx("-mx-1 flex min-w-0 flex-1 items-center gap-1 px-1 pb-1", enxuto && "flex-wrap")} role="tablist">
      {/* Enxuto: poucas abas, quebram linha em vez de rolar (celular). */}
      <div className={clsx("flex min-w-0 gap-1", enxuto ? "flex-wrap" : "overflow-x-auto")}>
        {visiveis.map(({ id, rotulo, icone: I }) => (
          <button key={id} role="tab" aria-selected={aba === id} onClick={() => trocar(id)} className={classe(aba === id)}>
            <I className="size-4" />
            {rotulo}
          </button>
        ))}
      </div>
      {!!outras.length && (
        <div ref={ref} className="relative shrink-0">
          <button className={classe(!!outraAtual)} onClick={() => setMais((m) => !m)} aria-expanded={mais}>
            {outraAtual ? (
              <>
                <outraAtual.icone className="size-4" />
                {outraAtual.rotulo}
              </>
            ) : (
              "Mais"
            )}
            <ChevronDown className="size-3.5" />
          </button>
          {mais && (
            <div className="card absolute right-0 top-full z-30 mt-1 w-60 overflow-hidden py-1 fade-in" style={{ boxShadow: "var(--shadow)" }}>
              {outras.map(({ id, rotulo, icone: I }) => (
                <button
                  key={id}
                  role="tab"
                  aria-selected={aba === id}
                  onClick={() => {
                    setMais(false);
                    trocar(id);
                  }}
                  className={clsx("flex w-full items-center gap-2 px-3 py-2 text-left text-sm hover:bg-surface-2", aba === id && "text-accent")}
                >
                  <I className="size-4" />
                  {rotulo}
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </nav>
  );
}

/** Botão Organizar e, organizando, a faixa com as abas do Painel, o padrão da aba e Concluir. */
function Organizar({ aba, organizando, setOrganizando }: { aba: AbaPainel; organizando: boolean; setOrganizando: (v: boolean) => void }) {
  const v = usePreferencias();
  const [abas, setAbas] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!abas) return;
    const fora = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setAbas(false);
    document.addEventListener("mousedown", fora);
    return () => document.removeEventListener("mousedown", fora);
  }, [abas]);
  const preso = algumaTravada(CHAVES_BLOCOS);
  if (!organizando)
    return (
      <button
        type="button"
        className="btn shrink-0 px-2 py-1 text-xs"
        disabled={preso}
        onClick={() => setOrganizando(true)}
        title={preso ? "Definido pelo administrador" : "Escolher os blocos, a ordem e a largura de cada um, e as abas do Painel"}
      >
        {preso ? <Lock className="size-3.5" /> : <LayoutGrid className="size-3.5" />} Organizar
      </button>
    );
  const ids = aba.blocos.map((b) => b.id);
  const mudou =
    aba.id === MINHA
      ? false
      : (["painel.blocos.ordem", "painel.blocos.ocultos"] as const).some((k) => v[k].some((x) => ids.includes(x))) ||
        v["painel.blocos.larguras"].some((x) => ids.includes(x.split("=")[0]));
  const padrao = () => {
    for (const k of ["painel.blocos.ordem", "painel.blocos.ocultos"] as const)
      definir(
        k,
        v[k].filter((x) => !ids.includes(x)),
      );
    definir(
      "painel.blocos.larguras",
      v["painel.blocos.larguras"].filter((x) => !ids.includes(x.split("=")[0])),
    );
  };
  return (
    <div className="card flex w-full flex-wrap items-center gap-x-3 gap-y-2 border-accent/40 bg-accent-soft px-3 py-2 text-xs fade-in">
      <LayoutGrid className="size-4 shrink-0 text-accent" />
      <span className="min-w-0 grow basis-64 text-muted">
        <b className="text-text">Organizando {aba.rotulo}.</b> Arraste os blocos ou use as setas; o olho esconde, ★ põe também em {v["painel.minha.nome"]}
        <span className="hidden xl:inline">, e ⅓ ½ ⅔ Inteira muda a largura</span>. Vale em todos os seus aparelhos.
      </span>
      <div ref={ref} className="relative">
        <button
          type="button"
          className={clsx("btn px-2 py-1 text-xs", abas && "border-accent text-accent")}
          onClick={() => setAbas((x) => !x)}
          aria-expanded={abas}
        >
          Abas do Painel <ChevronDown className="size-3.5" />
        </button>
        {abas && (
          <div className="fade-in absolute left-0 top-full sm:left-auto sm:right-0 z-30 mt-1 w-80 max-w-[calc(100vw-2rem)] rounded-xl border border-border bg-surface p-3 shadow-xl">
            <EditorAbas />
          </div>
        )}
      </div>
      {aba.id !== MINHA && (
        <button type="button" className="btn btn-ghost px-2 py-1 text-xs" disabled={!mudou} onClick={padrao} title="Volta os blocos desta aba ao padrão">
          <RotateCcw className="size-3.5" /> Padrão desta aba
        </button>
      )}
      <button type="button" className="btn btn-primary px-2 py-1 text-xs" onClick={() => setOrganizando(false)}>
        <Check className="size-3.5" /> Concluir
      </button>
    </div>
  );
}

export default function Painel() {
  const { filtros, set, limpar } = useFiltros();
  const { caso: casoAberto } = useCaso();
  useLembrarFiltros("painel", casoAberto?.slug, filtros, set);
  const { data: meta } = useMeta();
  const enxuto = useLayout().modo === "abas";
  const v = usePreferencias();
  const { todas, visiveis, inicio, principais } = abasPainel(v);
  const [sp, setSp] = useSearchParams();
  // Aba escondida continua abrindo pelo endereço (links de outras páginas).
  const atual = todas.find((a) => a.id === sp.get("aba")) ?? inicio;
  const abas = visiveis.includes(atual) ? visiveis : [...visiveis, atual];
  const [organizando, setOrganizando] = useState(() => sp.has("organizar"));
  useEffect(() => {
    if (sp.has("organizar"))
      setSp(
        (prev) => {
          const n = new URLSearchParams(prev);
          n.delete("organizar");
          return n;
        },
        { replace: true },
      );
  }, [sp, setSp]);
  const trocar = (id: IdAba) =>
    setSp(
      (prev) => {
        const n = new URLSearchParams(prev);
        if (id === inicio.id) n.delete("aba");
        else n.set("aba", id);
        return n;
      },
      { replace: true },
    );

  return (
    <div className="flex h-full flex-col">
      <Cabecalho
        titulo="Painel"
        sub="Visão do caso inteiro: pessoas, conteúdo, tempo, dinheiro, comunicação, andamento e custódia. Os filtros valem para todas as abas."
      />
      <FilterBar filtros={filtros} set={set} limpar={limpar} />
      <div className="min-h-0 flex-1 overflow-y-auto p-6">
        {/* a Integridade tem o que mostrar sem itens (retorno só de dados cadastrais) */}
        {meta && meta.total === 0 && atual.id !== "custodia" ? (
          <div className="card mx-auto mt-6 flex max-w-lg flex-col items-center p-10 text-center fade-in">
            <div className="rounded-2xl bg-accent-soft p-4 text-accent">
              <Database className="size-7" />
            </div>
            <div className="mt-4 text-lg font-semibold">Este caso ainda não tem dados</div>
            <div className="mt-1 text-sm text-muted">
              Importe uma extração (IPED, Cellebrite UFDR ou iPhone). Você verá uma pré-visualização antes de gravar qualquer coisa.
            </div>
            <Link to="/fontes/importar" className="btn btn-primary mt-5">
              <Plus className="size-4" /> Importar dados
            </Link>
          </div>
        ) : (
          <div className="space-y-4">
            <FaixaCaso />
            <div className="flex flex-wrap items-start gap-2">
              <AbasPainel abas={abas} principais={principais} aba={atual.id} trocar={trocar} enxuto={enxuto} />
              {!organizando && <Organizar aba={atual} organizando={false} setOrganizando={setOrganizando} />}
            </div>
            {organizando && <Organizar aba={atual} organizando setOrganizando={setOrganizando} />}
            <Grade key={atual.id} aba={atual} organizando={organizando} />
            <div className="pb-2 text-center text-[0.6875rem] text-faint">
              Horários convertidos para {meta?.timezone}. Blocos marcados “caso todo” não mudam com os filtros.
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
