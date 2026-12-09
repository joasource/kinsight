import clsx from "clsx";
import { ChevronLeft, ChevronRight, Eye, EyeOff, GripVertical, Star, X } from "lucide-react";
import { useState, type PointerEvent as ReactPointerEvent } from "react";
import { Carregando, Erro } from "@/components/ui";
import { arrastarPorToque } from "@/lib/arrastar";
import { alternar, comLargura, largura, LARGURAS, mover, MINHA, ordenar, ROTULO_LARGURA, type Largura } from "@/lib/painel";
import { definir, usePreferencias } from "@/lib/preferencias";
import { useAbas, type Aba, type BlocoAba } from "./comum";
import { ROTULO_ABA, type AbaPainel } from "./registro";

// Grade do Painel: os blocos da aba, na ordem e largura escolhidas (6 colunas no computador largo, uma abaixo
// disso). Organizando, cada bloco ganha uma barra para mover, mudar a largura, esconder e pôr na "Minha aba".

const COLUNAS: Record<Largura, string> = { 2: "xl:col-span-2", 3: "xl:col-span-3", 4: "xl:col-span-4", 6: "xl:col-span-6" };

export default function Grade({ aba, organizando }: { aba: AbaPainel; organizando: boolean }) {
  const v = usePreferencias();
  const minha = aba.id === MINHA;
  const ocultos = v["painel.blocos.ocultos"];
  const lista = minha ? aba.blocos : ordenar(aba.blocos, v["painel.blocos.ordem"]);
  const oculto = (b: BlocoAba) => !minha && ocultos.includes(b.id);
  const visiveis = organizando ? lista : lista.filter((b) => !oculto(b));
  const abas = [...new Set(visiveis.map((b) => b.aba))] as Aba[];
  const q = useAbas(abas);
  const [arrastando, setArrastando] = useState<string | null>(null);
  const [sobre, setSobre] = useState<string | null>(null);

  if (q.error) return <Erro erro={q.error} />;
  if (q.isLoading) return <Carregando />;

  const ids = lista.map((b) => b.id);
  const levar = (id: string, destino: number) => {
    if (minha) definir("painel.minha.blocos", mover([], ids, id, destino));
    else definir("painel.blocos.ordem", mover(v["painel.blocos.ordem"], ids, id, destino));
  };

  const desenhados = visiveis.filter((b) => organizando || !b.mostrar || b.mostrar(q.dados[b.aba]));
  if (!desenhados.length)
    return (
      <div className="card p-8 text-center text-sm text-muted">
        {minha ? "Nenhum bloco nesta aba." : "Todos os blocos desta aba estão escondidos."} Use <b>Organizar</b> para escolher o que aparece.
      </div>
    );

  return (
    <div className="grid grid-cols-1 gap-4 xl:grid-cols-6">
      {desenhados.map((b) => {
        const d = q.dados[b.aba];
        const L = largura(v["painel.blocos.larguras"], b.id, b.largura);
        const esc = oculto(b);
        const vazio = !!b.mostrar && !b.mostrar(d);
        const El = b.el;
        const i = ids.indexOf(b.id);
        return (
          <div
            key={b.id}
            className={clsx(
              "min-w-0",
              COLUNAS[L],
              b.alto && !organizando && "xl:row-span-2",
              organizando && "rounded-2xl border border-dashed p-2 transition",
              organizando && (sobre === b.id && arrastando !== b.id ? "border-accent bg-accent-soft" : "border-border-strong"),
              arrastando === b.id && "opacity-50",
            )}
            data-arrastar={`painel:${b.id}`}
            draggable={organizando}
            onDragStart={(e) => {
              e.dataTransfer.effectAllowed = "move";
              e.dataTransfer.setData("text/plain", b.id);
              setArrastando(b.id);
            }}
            onDragEnd={() => {
              setArrastando(null);
              setSobre(null);
            }}
            onDragOver={(e) => {
              if (!arrastando) return;
              e.preventDefault();
              setSobre(b.id);
            }}
            onDrop={(e) => {
              e.preventDefault();
              if (arrastando && arrastando !== b.id) levar(arrastando, i);
              setArrastando(null);
              setSobre(null);
            }}
          >
            {organizando && (
              <BarraBloco
                b={b}
                minha={minha}
                largura={L}
                escondido={esc}
                primeiro={i === 0}
                ultimo={i === ids.length - 1}
                antes={() => levar(b.id, i - 1)}
                depois={() => levar(b.id, i + 1)}
                pegar={(e) => {
                  if (e.pointerType === "mouse") return; // mouse: draggable
                  setArrastando(b.id);
                  arrastarPorToque(e, "painel", {
                    aoMover: setSobre,
                    aoSoltar: (alvo) => {
                      if (alvo && alvo !== b.id) levar(b.id, ids.indexOf(alvo));
                      setArrastando(null);
                      setSobre(null);
                    },
                  });
                }}
              />
            )}
            {organizando && (esc || vazio) ? (
              <div className="rounded-xl bg-surface-2/60 px-3 py-4 text-center text-xs text-faint">
                {esc ? "Escondido: não aparece no Painel." : "Sem o que mostrar neste caso (ou só para administradores)."}
              </div>
            ) : (
              // Organizando, o conteúdo não responde a cliques: o bloco inteiro serve para arrastar.
              <div className={clsx(organizando && "pointer-events-none select-none")}>
                <El d={d} />
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

function BarraBloco({
  b,
  minha,
  largura: L,
  escondido,
  primeiro,
  ultimo,
  antes,
  depois,
  pegar,
}: {
  b: BlocoAba;
  minha: boolean;
  largura: Largura;
  escondido: boolean;
  primeiro: boolean;
  ultimo: boolean;
  antes: () => void;
  depois: () => void;
  pegar: (e: ReactPointerEvent) => void;
}) {
  const v = usePreferencias();
  const naMinha = v["painel.minha.blocos"].includes(b.id);
  const botao =
    "grid size-7 shrink-0 place-items-center rounded-lg text-muted transition hover:bg-surface-3 hover:text-text disabled:pointer-events-none disabled:opacity-30";
  return (
    <div className="mb-2 flex flex-wrap items-center gap-1 px-1">
      {/* Alça: com mouse o bloco inteiro arrasta; no toque, só por aqui (o resto da tela continua rolando). */}
      <span className="-m-1.5 shrink-0 touch-none p-1.5" onPointerDown={pegar} aria-hidden>
        <GripVertical className="size-4 cursor-grab text-faint" />
      </span>
      <div className={clsx("min-w-0 flex-1 truncate text-xs font-medium", escondido && "text-faint line-through")} title={b.rotulo}>
        {b.rotulo}
        {minha && <span className="ml-1.5 font-normal text-faint">· {ROTULO_ABA[b.aba]}</span>}
      </div>
      <button type="button" className={botao} disabled={primeiro} onClick={antes} title="Antes" aria-label={`Mover ${b.rotulo} para antes`}>
        <ChevronLeft className="size-4" />
      </button>
      <button type="button" className={botao} disabled={ultimo} onClick={depois} title="Depois" aria-label={`Mover ${b.rotulo} para depois`}>
        <ChevronRight className="size-4" />
      </button>
      <div className="hidden rounded-lg border border-border bg-surface-2 p-0.5 xl:inline-flex" role="group" aria-label={`Largura de ${b.rotulo}`}>
        {LARGURAS.map((n) => (
          <button
            key={n}
            type="button"
            aria-pressed={L === n}
            onClick={() => definir("painel.blocos.larguras", comLargura(v["painel.blocos.larguras"], b.id, n, b.largura))}
            className={clsx("rounded-md px-1.5 py-0.5 text-[0.6875rem]", L === n ? "bg-surface-3 font-medium text-text" : "text-muted hover:text-text")}
            title={n === 6 ? "Linha inteira" : `${ROTULO_LARGURA[n]} da linha`}
          >
            {ROTULO_LARGURA[n]}
          </button>
        ))}
      </div>
      {!minha && (
        <button
          type="button"
          className={clsx(botao, naMinha && "text-warn hover:text-warn")}
          onClick={() => definir("painel.minha.blocos", alternar(v["painel.minha.blocos"], b.id))}
          title={naMinha ? `Tirar de ${v["painel.minha.nome"]}` : `Pôr também em ${v["painel.minha.nome"]}`}
          aria-pressed={naMinha}
          aria-label={naMinha ? `Tirar ${b.rotulo} de ${v["painel.minha.nome"]}` : `Pôr ${b.rotulo} em ${v["painel.minha.nome"]}`}
        >
          <Star className={clsx("size-4", naMinha && "fill-current")} />
        </button>
      )}
      {minha ? (
        <button
          type="button"
          className={botao}
          onClick={() =>
            definir(
              "painel.minha.blocos",
              v["painel.minha.blocos"].filter((x) => x !== b.id),
            )
          }
          title="Tirar desta aba (continua na aba de origem)"
          aria-label={`Tirar ${b.rotulo} desta aba`}
        >
          <X className="size-4" />
        </button>
      ) : (
        <button
          type="button"
          className={botao}
          onClick={() => definir("painel.blocos.ocultos", alternar(v["painel.blocos.ocultos"], b.id))}
          title={escondido ? "Mostrar" : "Esconder"}
          aria-label={escondido ? `Mostrar ${b.rotulo}` : `Esconder ${b.rotulo}`}
        >
          {escondido ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
        </button>
      )}
    </div>
  );
}
