import clsx from "clsx";
import { Check, ChevronDown, FolderOpen, RefreshCw } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { CasoDoCruzamento } from "@/api/types";
import { dataHora, num, semAcento } from "@/lib/format";
import { PALETA } from "@/lib/theme";
import { useIndexacao } from "./Casos";
import { pendencias } from "./comum";

/** A partir de quantos casos a lista ganha a caixa de busca. */
const BUSCA_A_PARTIR_DE = 8;
const BOLINHAS_A_VISTA = 4;

/** Cor fixa de cada caso: a posição dele entre todos (não muda ao marcar ou desmarcar). */
export const corDoCaso = (casos: { slug: string }[], slug: string) =>
  PALETA[
    Math.max(
      0,
      casos.findIndex((c) => c.slug === slug),
    ) % PALETA.length
  ];

export function Bolinha({ cor }: { cor: string }) {
  return <span className="inline-block size-2 shrink-0 rounded-full" style={{ background: cor }} aria-hidden />;
}

/** Escolha dos casos num botão que abre a lista. ``escolhidos`` vazio = todos os que participam. */
export function SeletorCasos({ casos, escolhidos, onChange }: { casos: CasoDoCruzamento[]; escolhidos: string[]; onChange: (v: string[]) => void }) {
  const [aberto, setAberto] = useState(false);
  const [busca, setBusca] = useState("");
  const ref = useRef<HTMLDivElement>(null);
  const { indexar, pedindo, pendentes } = useIndexacao();
  useEffect(() => {
    if (!aberto) return;
    const fora = (e: MouseEvent) => {
      if (!ref.current?.contains(e.target as Node)) setAberto(false);
    };
    const tecla = (e: KeyboardEvent) => {
      if (e.key === "Escape") setAberto(false);
    };
    document.addEventListener("mousedown", fora);
    document.addEventListener("keydown", tecla);
    return () => {
      document.removeEventListener("mousedown", fora);
      document.removeEventListener("keydown", tecla);
    };
  }, [aberto]);
  const participantes = casos.filter((c) => c.participa);
  const andando = pendentes.length > 0 || pedindo;
  const podeIndexar = (c: CasoDoCruzamento) => c.nivel === "escrita" && c.situacao !== "indisponivel";
  const indexaveis = casos.filter((c) => podeIndexar(c) && (!escolhidos.length || escolhidos.includes(c.slug)));
  // Marcar todos é o mesmo que nenhum: volta para "Todos".
  const alternar = (slug: string) => {
    const novo = escolhidos.includes(slug) ? escolhidos.filter((s) => s !== slug) : [...escolhidos, slug];
    onChange(novo.length === participantes.length ? [] : participantes.map((c) => c.slug).filter((s) => novo.includes(s)));
  };
  const t = semAcento(busca);
  // Quem participa vem antes.
  const visiveis = [...casos].sort((a, b) => Number(b.participa) - Number(a.participa)).filter((c) => !t || semAcento(c.nome).includes(t));
  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        className={clsx("input flex w-56 items-center gap-2 py-1.5 text-left", (aberto || escolhidos.length > 0) && "border-accent")}
        onClick={() => {
          setAberto(!aberto);
          setBusca("");
        }}
        aria-expanded={aberto}
        aria-haspopup="listbox"
        title="Escolher os casos do cruzamento"
      >
        {escolhidos.length > 0 ? (
          <span className="flex shrink-0 items-center gap-0.5">
            {escolhidos.slice(0, BOLINHAS_A_VISTA).map((s) => (
              <Bolinha key={s} cor={corDoCaso(casos, s)} />
            ))}
            {escolhidos.length > BOLINHAS_A_VISTA && <span className="text-[0.6875rem] text-muted">+{escolhidos.length - BOLINHAS_A_VISTA}</span>}
          </span>
        ) : (
          <FolderOpen className="size-3.5 shrink-0 text-faint" />
        )}
        <span className="min-w-0 flex-1 truncate">
          {escolhidos.length ? `Casos: ${escolhidos.length} de ${participantes.length}` : `Casos: todos (${participantes.length})`}
        </span>
        {andando && <RefreshCw className="size-3.5 shrink-0 animate-spin text-accent" aria-label="Atualizando índice" />}
        <ChevronDown className={clsx("size-3.5 shrink-0 text-faint transition", aberto && "rotate-180")} />
      </button>
      {aberto && (
        <div className="fade-in absolute left-0 top-full z-30 mt-1 w-[26rem] rounded-xl border border-border bg-surface p-2 shadow-xl">
          {casos.length >= BUSCA_A_PARTIR_DE && (
            <input
              className="input mb-1.5 w-full py-1 text-xs"
              placeholder="Buscar caso…"
              aria-label="Buscar caso"
              value={busca}
              onChange={(e) => setBusca(e.target.value)}
              autoFocus
            />
          )}
          <ul className="max-h-[50vh] overflow-y-auto overscroll-contain" role="listbox" aria-multiselectable aria-label="Casos do cruzamento">
            {!t && (
              <li>
                <button
                  type="button"
                  role="option"
                  aria-selected={!escolhidos.length}
                  className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-sm hover:bg-surface-2"
                  onClick={() => onChange([])}
                >
                  {escolhidos.length ? <span className="size-3.5 shrink-0" /> : <Check className="size-3.5 shrink-0 text-accent" />}
                  Todos os casos
                </button>
              </li>
            )}
            {visiveis.map((c) => {
              const on = escolhidos.includes(c.slug);
              const cor = corDoCaso(casos, c.slug);
              const indexavel = podeIndexar(c) && (c.situacao === "sem_indice" || c.situacao === "desatualizado");
              const detalhe = [
                c.atualizado_em && `índice de ${dataHora(c.atualizado_em)}`,
                c.atualizado_em && c.chaves != null && `${num(c.chaves)} ${c.chaves === 1 ? "chave" : "chaves"}`,
                c.nivel === "leitura" && "só leitura",
              ]
                .filter(Boolean)
                .join(" · ");
              return (
                <li key={c.slug} data-caso={c.slug} className="group rounded-lg hover:bg-surface-2">
                  <div className="flex items-center">
                    <button
                      type="button"
                      role="option"
                      aria-selected={on}
                      disabled={!c.participa}
                      className="flex min-w-0 flex-1 items-center gap-2 px-2 py-1.5 text-left text-sm disabled:opacity-50"
                      onClick={() => alternar(c.slug)}
                    >
                      <span
                        className={clsx("grid size-3.5 shrink-0 place-items-center rounded border", !on && "border-border-strong")}
                        style={on ? { background: cor, borderColor: cor } : undefined}
                      >
                        {on && <Check className="size-3 text-black/70" strokeWidth={3.5} />}
                      </span>
                      <Bolinha cor={cor} />
                      <span className="min-w-0 flex-1">
                        <span className="block wrap-anywhere">{c.nome}</span>
                        {detalhe && <span className="block truncate text-[0.6875rem] text-faint">{detalhe}</span>}
                      </span>
                    </button>
                    {c.participa && (
                      <button
                        type="button"
                        className="shrink-0 px-2 py-1 text-[0.6875rem] text-accent opacity-0 focus-visible:opacity-100 group-hover:opacity-100 [@media(hover:none)]:opacity-100"
                        onClick={() => {
                          onChange(participantes.length === 1 ? [] : [c.slug]);
                          setAberto(false);
                        }}
                        aria-label={`Só ${c.nome}`}
                      >
                        só este
                      </button>
                    )}
                  </div>
                  {(!c.participa || c.situacao === "desatualizado") && (
                    <div className="flex flex-wrap items-center gap-x-2 gap-y-1 pb-1.5 pl-12 pr-2 text-[0.6875rem]">
                      <span className="text-warn">{[...pendencias(c), ...(c.situacao === "desatualizado" ? ["índice desatualizado"] : [])].join(" · ")}</span>
                      {pendentes.some((p) => p.caso === c.slug) && <span className="text-accent">atualizando…</span>}
                      {c.autorizado === false && (
                        <a
                          className="text-accent hover:underline"
                          href={`/caso?caso=${encodeURIComponent(c.slug)}`}
                          target="_blank"
                          rel="noopener"
                          title={`Abre as Configurações de ${c.nome} em outra aba`}
                        >
                          registrar autorização
                        </a>
                      )}
                      {indexavel && (
                        <button type="button" className="text-accent hover:underline" disabled={andando} onClick={() => void indexar([c])}>
                          indexar
                        </button>
                      )}
                    </div>
                  )}
                </li>
              );
            })}
            {visiveis.length === 0 && <li className="px-2 py-2 text-xs text-faint">Nenhum caso com esse nome.</li>}
          </ul>
          <div className="mt-1.5 flex justify-end border-t border-border px-2 pt-2">
            <button
              type="button"
              className="btn text-xs"
              disabled={andando || !indexaveis.length}
              onClick={() => void indexar(indexaveis)}
              title="Relê os casos em que você pode alterar (os marcados, ou todos) e refaz o índice de chaves (sem IA; nada sai do caso)"
            >
              <RefreshCw className={clsx("size-3.5", andando && "animate-spin")} />
              {andando ? "Atualizando índice…" : `Atualizar índices (${indexaveis.length})`}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
