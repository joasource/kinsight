// Atalhos de teclado na tela: teclas atuais de um atalho (<Teclas>), a linha de dica das telas, a janela "?" com
// todos, os atalhos globais (ir para página, busca, Ir para item) e o editor de Personalizar › Atalhos.
import clsx from "clsx";
import { Keyboard, RotateCcw, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Modal, useToast } from "@/components/ui";
import {
  ATALHOS,
  CONTEXTOS,
  atalho,
  conflito,
  partesTecla,
  pausarAtalhos,
  teclaDoEvento,
  teclasDe,
  trocarTeclas,
  umaTecla,
  useAtalhos,
  useTeclas,
  type Atalho,
} from "@/lib/atalhos";
import { useAuth } from "@/lib/auth";
import { porId } from "@/lib/paginas";
import { APARELHO, usePreferencias } from "@/lib/preferencias";

function Kbd({ tecla }: { tecla: string }) {
  const partes = partesTecla(tecla);
  return (
    <span className="inline-flex items-center gap-0.5 whitespace-nowrap">
      {partes.map((p, i) => (
        <kbd key={i} className="kbd">
          {p}
        </kbd>
      ))}
    </span>
  );
}

/** Teclas que valem agora para o atalho (nada, se ele não tiver tecla). */
export function Teclas({ id, className, todas }: { id: string; className?: string; todas?: boolean }) {
  const teclas = useTeclas(id);
  if (!teclas.length) return null;
  return (
    <span className={clsx("inline-flex items-center gap-1", className)}>
      {(todas ? teclas : teclas.slice(0, 1)).map((t, i) => (
        <span key={t} className="inline-flex items-center gap-1">
          {i > 0 && <span className="text-faint">ou</span>}
          <Kbd tecla={t} />
        </span>
      ))}
    </span>
  );
}

/** Linha "Atalhos: espaço tocar · j próximo …"; cada item é [id, rótulo] ou [id, id, rótulo] (faixa, como 0–3). */
export function DicaAtalhos({ ids, className, semTodos }: { ids: string[][]; className?: string; semTodos?: boolean }) {
  const v = usePreferencias();
  const vale = (id: string) => teclasDe(id, v).some((t) => v["atalhos.simples"] || !umaTecla(t));
  const itens = ids.filter((x) => x.slice(0, -1).every(vale));
  if (!itens.length) return null;
  return (
    <div className={clsx("text-[0.6875rem] text-faint", className)}>
      Atalhos:{" "}
      {itens.map((x, i) => (
        <span key={x[0]}>
          {i > 0 && " · "}
          <Teclas id={x[0]} />
          {x.length === 3 && (
            <>
              –<Teclas id={x[1]} />
            </>
          )}{" "}
          {x[x.length - 1]}
        </span>
      ))}
      {APARELHO === "pc" && !semTodos && (
        <>
          {" · "}
          <Teclas id="global.ajuda" /> todos
        </>
      )}
    </div>
  );
}

const grupos = (lista: Atalho[]) => CONTEXTOS.map((c) => ({ ...c, atalhos: lista.filter((a) => a.contexto === c.id) })).filter((g) => g.atalhos.length);

/** Janela "?": todos os atalhos com as teclas atuais. */
function JanelaAtalhos({ onClose }: { onClose: () => void }) {
  const v = usePreferencias();
  const { admin } = useAuth();
  const visiveis = ATALHOS.filter((a) => teclasDe(a.id, v).length && !(a.id.startsWith("ir.") && porId(a.id.slice(3))?.admin && !admin));
  return (
    <Modal titulo="Atalhos de teclado" onClose={onClose} largura="max-w-3xl">
      {!v["atalhos.simples"] && (
        <p className="mb-3 rounded-lg border border-warn/40 px-3 py-2 text-xs text-warn">
          Os atalhos de uma tecla só estão desligados: valem só Esc e os com Ctrl ou Alt.
        </p>
      )}
      <div className="grid max-h-[65vh] gap-x-8 gap-y-4 overflow-y-auto pr-1 md:grid-cols-2">
        {grupos(visiveis).map((g) => (
          <div key={g.id}>
            <div className="label mb-1">{g.rotulo}</div>
            <ul className="text-sm">
              {g.atalhos.map((a) => (
                <li
                  key={a.id}
                  className={clsx("flex items-center justify-between gap-3 py-1", !v["atalhos.simples"] && teclasDe(a.id, v).every(umaTecla) && "opacity-40")}
                >
                  <span className="min-w-0">{a.descricao}</span>
                  <span className="inline-flex shrink-0 items-center gap-1">
                    {teclasDe(a.id, v).map((t, i) => (
                      <span key={t} className="inline-flex items-center gap-1">
                        {i > 0 && <span className="text-xs text-faint">ou</span>}
                        <Kbd tecla={t} />
                      </span>
                    ))}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
      <div className="mt-4 flex items-center justify-between gap-3 border-t border-border pt-3 text-xs text-faint">
        <span>Num campo de texto só valem os com Ctrl ou Alt. Sequências como “g e”: g e, em seguida, e.</span>
        <Link to="/personalizar#atalhos" className="btn shrink-0 text-xs" onClick={onClose}>
          <Keyboard className="size-3.5" /> Trocar teclas
        </Link>
      </div>
    </Modal>
  );
}

/** Elemento visível marcado com data-atalho (o campo do layout em abas existe em duas versões, PC e celular). */
function focar(alvo: string): boolean {
  const el = [...document.querySelectorAll<HTMLInputElement | HTMLButtonElement>(`[data-atalho="${alvo}"]`)].find(
    (x) => x.getClientRects().length && !x.disabled,
  );
  if (!el) return false;
  // Barra recolhida: o "campo" é a lupa, que reabre o menu e leva o cursor ao campo.
  if (el instanceof HTMLButtonElement) {
    el.click();
    return true;
  }
  el.focus();
  el.select?.();
  return true;
}

/** Atalhos de qualquer página (montado uma vez, na moldura dos dois layouts). */
export function AtalhosGlobais() {
  const nav = useNavigate();
  const { admin } = useAuth();
  const [ajuda, setAjuda] = useState(false);
  useAtalhos("global", {
    "global.ajuda": () => setAjuda(true),
    "global.busca": () => focar("busca"),
    "global.ir-item": () => focar("ir-item"),
    ...Object.fromEntries(
      ATALHOS.filter((a) => a.id.startsWith("ir.")).map((a) => {
        const p = porId(a.id.slice(3));
        return [a.id, () => (!p || (p.admin && !admin) ? false : void nav(p.to))];
      }),
    ),
  });
  return ajuda ? <JanelaAtalhos onClose={() => setAjuda(false)} /> : null;
}

// ─── Personalizar › Atalhos ──────────────────────────────────────────────────

/** Espera a tecla (ou sequência de duas, como "g e"); Esc cancela. */
function Captura({ id, onFim }: { id: string; onFim: () => void }) {
  const v = usePreferencias();
  const toast = useToast();
  const [passos, setPassos] = useState<string[]>([]);
  useEffect(() => {
    const soltar = pausarAtalhos();
    let teclas: string[] = [];
    let timer: ReturnType<typeof setTimeout> | undefined;
    const gravar = () => {
      const t = teclas.join(" ");
      const outro = conflito(id, t, v);
      if (outro) {
        const ctx = CONTEXTOS.find((c) => c.id === outro.contexto)!;
        toast(`A tecla ${partesTecla(t).join(" ")} já é de “${outro.descricao}” (${ctx.rotulo.toLowerCase()}).`, "erro");
      } else trocarTeclas(id, [t]);
      onFim();
    };
    const h = (e: KeyboardEvent) => {
      const t = teclaDoEvento(e, true);
      if (!t) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      if (t === "esc" && !teclas.length) return onFim();
      teclas = [...teclas, t];
      setPassos(teclas);
      clearTimeout(timer);
      // Uma tecla só sem Ctrl/Alt pode começar uma sequência: espera um pouco pela segunda.
      if (teclas.length === 1 && umaTecla(t) && t.length === 1) timer = setTimeout(gravar, 900);
      else gravar();
    };
    window.addEventListener("keydown", h, true);
    return () => {
      clearTimeout(timer);
      window.removeEventListener("keydown", h, true);
      soltar();
    };
    // v lido na hora de gravar; a captura recomeça só ao trocar de atalho.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);
  return (
    <span className="inline-flex items-center gap-1 text-xs text-accent">
      {passos.length ? passos.map((p, i) => <Kbd key={i} tecla={p} />) : "Aperte a tecla…"}
      <span className="text-faint">(Esc cancela)</span>
    </span>
  );
}

export function EditorAtalhos() {
  const v = usePreferencias();
  const toast = useToast();
  const { admin } = useAuth();
  const [capturando, setCapturando] = useState<string | null>(null);
  const visiveis = ATALHOS.filter((a) => !(a.id.startsWith("ir.") && porId(a.id.slice(3))?.admin && !admin));
  return (
    <div className="grid gap-4">
      {grupos(visiveis).map((g) => (
        <div key={g.id}>
          <div className="text-sm font-medium">{g.rotulo}</div>
          <div className="mb-1 text-xs text-faint">{g.sub}</div>
          <ul>
            {g.atalhos.map((a) => {
              const teclas = teclasDe(a.id, v);
              const padrao = JSON.stringify(teclas) === JSON.stringify(atalho(a.id)!.teclas);
              return (
                <li key={a.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-border py-1.5 first:border-t-0">
                  <span className="min-w-0 flex-1 text-sm">{a.descricao}</span>
                  {capturando === a.id ? (
                    <Captura id={a.id} onFim={() => setCapturando(null)} />
                  ) : (
                    <span className={clsx("inline-flex flex-wrap items-center gap-1", !v["atalhos.simples"] && teclas.every(umaTecla) && "opacity-40")}>
                      {teclas.length ? teclas.map((t) => <Kbd key={t} tecla={t} />) : <span className="text-xs text-faint">sem tecla</span>}
                    </span>
                  )}
                  <span className="inline-flex shrink-0 gap-0.5">
                    <button type="button" className="btn btn-ghost px-2 py-0.5 text-xs" onClick={() => setCapturando(a.id)} disabled={capturando === a.id}>
                      Trocar
                    </button>
                    <button
                      type="button"
                      className="btn btn-ghost p-1"
                      disabled={!teclas.length}
                      onClick={() => trocarTeclas(a.id, [])}
                      title="Tirar a tecla"
                      aria-label={`Tirar a tecla de ${a.descricao}`}
                    >
                      <X className="size-3.5" />
                    </button>
                    <button
                      type="button"
                      className="btn btn-ghost p-1"
                      disabled={padrao}
                      onClick={() => {
                        const t = atalho(a.id)!.teclas;
                        const outro = t.map((x) => conflito(a.id, x, v)).find(Boolean);
                        if (outro) toast(`A tecla padrão está em uso em “${outro.descricao}”: troque aquela primeiro.`, "erro");
                        else trocarTeclas(a.id, t);
                      }}
                      title={
                        padrao
                          ? "Já está com a tecla padrão"
                          : `Voltar à padrão (${
                              atalho(a.id)!
                                .teclas.map((t) => partesTecla(t).join(" "))
                                .join(" ou ") || "sem tecla"
                            })`
                      }
                      aria-label={`Tecla padrão de ${a.descricao}`}
                    >
                      <RotateCcw className="size-3.5" />
                    </button>
                  </span>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </div>
  );
}
