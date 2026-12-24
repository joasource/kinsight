import clsx from "clsx";
import { ArrowDownUp, ChevronDown, ChevronUp, Eye, EyeOff, GripVertical, Star } from "lucide-react";
import { useState } from "react";
import { arrastarPorToque } from "@/lib/arrastar";
import { GRUPOS, SECOES, useMenu, type Pagina } from "@/lib/paginas";
import { definir, mudadas, travada, usePreferencias, voltarPadrao, type ModoLayout } from "@/lib/preferencias";

// Editor do menu: mostra as páginas como o layout escolhido as organiza (seções do Clássico ou grupos do Abas) e
// deixa ordenar (arrastando ou pelas setas, no celular e pelo teclado), esconder, favoritar e, no modo completo,
// dar nome próprio. A ordem muda só dentro da seção ou grupo; os favoritos têm a ordem deles.

type Linha = Pagina & { nome: string; oculta: boolean; favorita: boolean };
type Lista = { chave: string; rotulo: string; paginas: Linha[]; favoritos?: boolean };

function listas(layout: ModoLayout, todas: Linha[], favoritos: readonly string[]): Lista[] {
  const fav: Lista = {
    chave: "favoritos",
    rotulo: "Favoritos",
    favoritos: true,
    paginas: favoritos.map((id) => todas.find((p) => p.id === id)).filter((p): p is Linha => !!p),
  };
  if (layout === "abas")
    return [...(fav.paginas.length ? [fav] : []), ...GRUPOS.map((g) => ({ chave: g.id, rotulo: g.rotulo, paginas: todas.filter((p) => p.grupo === g.id) }))];
  // No Clássico a favorita sai da seção dela e fica só em Favoritos, como na barra lateral.
  return [
    ...(fav.paginas.length ? [fav] : []),
    ...SECOES.map((s) => ({
      chave: s.id,
      rotulo: s.rotulo || "Início",
      paginas: todas.filter((p) => p.secao === s.id && !p.favorita),
    })).filter((l) => l.paginas.length),
  ];
}

/** Desfaz só a reordenação (favoritos, nomes, escondidas e página inicial ficam). Sem ordem própria, não há o que desfazer. */
export function BotaoOrdemPadrao() {
  usePreferencias(); // redesenha quando a ordem muda
  return (
    <button
      type="button"
      className="btn btn-ghost px-2 py-1 text-xs"
      disabled={travada("navegacao.ordem") || !mudadas().includes("navegacao.ordem")}
      onClick={() => voltarPadrao(["navegacao.ordem"])}
      title="Volta à ordem padrão das páginas, nos dois layouts (Clássico e Abas). Favoritos, nomes, páginas escondidas e página inicial ficam como estão."
    >
      <ArrowDownUp className="size-3.5" /> Ordem padrão
    </button>
  );
}

export function EditorMenu({ layout, compacto }: { layout: ModoLayout; compacto?: boolean }) {
  const v = usePreferencias();
  const { todas } = useMenu(layout);
  const [arrastando, setArrastando] = useState<{ lista: string; id: string } | null>(null);
  const [sobre, setSobre] = useState<string | null>(null);

  /** Põe ``id`` na posição ``destino`` da lista e grava a ordem completa (ou a dos favoritos). */
  function mover(l: Lista, id: string, destino: number) {
    const ids = l.paginas.map((p) => p.id).filter((x) => x !== id);
    ids.splice(Math.max(0, Math.min(destino, ids.length)), 0, id);
    if (l.favoritos) return definir("navegacao.favoritos", ids);
    // A lista reordenada entra no lugar dela dentro da ordem de todas as páginas.
    const fila = [...ids];
    definir(
      "navegacao.ordem",
      todas.map((p) => (ids.includes(p.id) ? fila.shift()! : p.id)),
    );
  }

  const alternar = (chave: "navegacao.ocultos" | "navegacao.favoritos", id: string) => {
    const atual = v[chave];
    definir(chave, atual.includes(id) ? atual.filter((x) => x !== id) : [...atual, id]);
  };

  function renomear(id: string, nome: string) {
    const resto = v["navegacao.nomes"].filter((x) => !x.startsWith(`${id}=`));
    const limpo = nome.replace(/\s+/g, " ").trim().slice(0, 40);
    definir("navegacao.nomes", limpo ? [...resto, `${id}=${limpo}`] : resto);
  }

  const proprio = (id: string) => v["navegacao.nomes"].find((x) => x.startsWith(`${id}=`))?.slice(id.length + 1) ?? "";
  const botao = clsx(
    compacto ? "size-5" : "size-6",
    "grid shrink-0 place-items-center rounded text-faint transition hover:bg-surface-3 hover:text-text disabled:pointer-events-none disabled:opacity-30",
  );

  return (
    <div className={clsx("grid", compacto ? "gap-3" : "gap-4")}>
      {listas(layout, todas, v["navegacao.favoritos"]).map((l) => (
        <div key={l.chave}>
          <div className={clsx("label mb-1", compacto && "px-1")}>{l.rotulo}</div>
          <ul className="grid grid-cols-[minmax(0,1fr)] gap-0.5">
            {l.paginas.map((p, i) => {
              const I = p.icone;
              const chaveLinha = `${l.chave}:${p.id}`;
              return (
                <li
                  key={p.id}
                  data-arrastar={`menu-${l.chave}:${p.id}`}
                  draggable
                  onDragStart={(e) => {
                    e.dataTransfer.effectAllowed = "move";
                    e.dataTransfer.setData("text/plain", p.id);
                    setArrastando({ lista: l.chave, id: p.id });
                  }}
                  onDragEnd={() => {
                    setArrastando(null);
                    setSobre(null);
                  }}
                  onDragOver={(e) => {
                    if (arrastando?.lista !== l.chave) return;
                    e.preventDefault();
                    setSobre(chaveLinha);
                  }}
                  onDrop={(e) => {
                    e.preventDefault();
                    if (arrastando?.lista === l.chave && arrastando.id !== p.id) mover(l, arrastando.id, i);
                    setArrastando(null);
                    setSobre(null);
                  }}
                  className={clsx(
                    "flex min-w-0 items-center rounded-lg border py-1 text-sm",
                    compacto ? "gap-1 px-1" : "gap-1.5 px-1.5",
                    sobre === chaveLinha && arrastando?.id !== p.id ? "border-accent bg-accent-soft" : "border-transparent hover:bg-surface-2",
                    arrastando?.id === p.id && arrastando.lista === l.chave && "opacity-50",
                  )}
                >
                  <span
                    className="-my-1 shrink-0 touch-none py-1"
                    aria-hidden
                    onPointerDown={(e) => {
                      if (e.pointerType === "mouse") return; // mouse: draggable
                      setArrastando({ lista: l.chave, id: p.id });
                      arrastarPorToque(e, `menu-${l.chave}`, {
                        aoMover: (alvo) => setSobre(alvo && `${l.chave}:${alvo}`),
                        aoSoltar: (alvo) => {
                          if (alvo && alvo !== p.id)
                            mover(
                              l,
                              p.id,
                              l.paginas.findIndex((x) => x.id === alvo),
                            );
                          setArrastando(null);
                          setSobre(null);
                        },
                      });
                    }}
                  >
                    <GripVertical className="size-4 cursor-grab text-faint" />
                  </span>
                  {!compacto && <I className={clsx("size-4 shrink-0", p.oculta ? "text-faint" : "text-muted")} />}
                  {compacto ? (
                    <span className={clsx("min-w-0 flex-1 truncate", p.oculta && "text-faint line-through")}>{p.nome}</span>
                  ) : (
                    <input
                      className={clsx("input h-7 min-w-0 flex-1 px-2 py-0 text-sm", p.oculta && "text-faint line-through")}
                      defaultValue={proprio(p.id)}
                      key={proprio(p.id)}
                      placeholder={layout === "abas" ? (p.curto ?? p.rotulo) : p.rotulo}
                      maxLength={40}
                      aria-label={`Nome de ${p.rotulo} no menu`}
                      title="Nome no menu (vazio: o nome padrão)"
                      onBlur={(e) => renomear(p.id, e.target.value)}
                      onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
                    />
                  )}
                  <button
                    type="button"
                    className={clsx(botao, p.favorita && "text-warn hover:text-warn")}
                    title={p.favorita ? "Tirar dos favoritos" : "Favoritar (fica no topo do menu)"}
                    aria-label={`${p.favorita ? "Tirar dos favoritos" : "Favoritar"} ${p.nome}`}
                    aria-pressed={p.favorita}
                    onClick={() => alternar("navegacao.favoritos", p.id)}
                  >
                    <Star className={clsx("size-3.5", p.favorita && "fill-current")} />
                  </button>
                  <button
                    type="button"
                    className={botao}
                    title={p.oculta ? "Mostrar no menu" : "Esconder do menu (continua abrindo por links e pelo endereço)"}
                    aria-label={`${p.oculta ? "Mostrar" : "Esconder"} ${p.nome}`}
                    aria-pressed={p.oculta}
                    onClick={() => alternar("navegacao.ocultos", p.id)}
                  >
                    {p.oculta ? <EyeOff className="size-3.5" /> : <Eye className="size-3.5" />}
                  </button>
                  <button type="button" className={botao} disabled={i === 0} aria-label={`Subir ${p.nome}`} onClick={() => mover(l, p.id, i - 1)}>
                    <ChevronUp className="size-3.5" />
                  </button>
                  <button
                    type="button"
                    className={botao}
                    disabled={i === l.paginas.length - 1}
                    aria-label={`Descer ${p.nome}`}
                    onClick={() => mover(l, p.id, i + 1)}
                  >
                    <ChevronDown className="size-3.5" />
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </div>
  );
}
