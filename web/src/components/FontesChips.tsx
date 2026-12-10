import clsx from "clsx";
import { Check, ChevronDown, Smartphone, X } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { cortarNoMeio, semAcento } from "@/lib/format";
import { PALETA } from "@/lib/theme";

export interface FonteChip {
  id: number;
  nome: string;
  /** Em segundo plano, cortado no meio: o resto do rótulo (o protocolo da entrega) e o arquivo. */
  detalhe?: string | null;
}

/** O nome com o detalhe, para a dica (title). */
const dica = (f: FonteChip) => (f.detalhe ? `${f.nome}\n${f.detalhe}` : f.nome);

/** Cor fixa de cada fonte: a posição dela entre as fontes ativas do caso (a mesma nos chips e nos selos). */
export const corDaFonte = (fontes: { id: number }[], id: number) => {
  const i = fontes.findIndex((f) => f.id === id);
  return PALETA[(i < 0 ? id : i) % PALETA.length];
};

/** Lê "1,3" (do endereço) como lista de fontes. */
export const lerFontes = (v: string | null) =>
  (v ?? "")
    .split(",")
    .map(Number)
    .filter((n) => Number.isInteger(n) && n > 0);

interface PropsFontes {
  fontes: FonteChip[];
  valor: number[];
  onChange: (v: number[]) => void;
  /** Com mais fontes do que isto, os chips viram um seletor suspenso de altura fixa (coluna estreita de
   * Conversas: muitas fontes em chips tomavam metade da altura e a lista de conversas ficava achatada). */
  suspensoAcima?: number;
}

interface PropsSuspenso extends PropsFontes {
  /** Na barra de filtros: botão de largura fixa na própria linha dos filtros, sem a linha das escolhidas embaixo
   * (quem usa mostra as escolhidas junto dos outros filtros ativos). */
  embutido?: boolean;
  /** Para abrir a lista de fora (o "+N" das escolhidas na barra de filtros). */
  aberto?: boolean;
  onAberto?: (v: boolean) => void;
}

/** Marca ou desmarca uma fonte; marcar todas é o mesmo que nenhuma: volta para "Todas". */
const alternarFonte = (fontes: FonteChip[], valor: number[], id: number) => {
  const novo = valor.includes(id) ? valor.filter((x) => x !== id) : [...valor, id];
  return novo.length === fontes.length ? [] : novo.sort((a, b) => a - b);
};

/** Escolha de uma ou várias fontes (aparelhos): "Todas" + um chip por fonte, cada um com a sua cor.
 * No celular a fileira rola para o lado; no PC quebra linha. */
export function FontesChips({ fontes, valor, onChange, suspensoAcima }: PropsFontes) {
  if (suspensoAcima != null && fontes.length > suspensoAcima) return <FontesSuspenso fontes={fontes} valor={valor} onChange={onChange} />;
  const alternar = (id: number) => onChange(alternarFonte(fontes, valor, id));
  const base = "inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium transition max-w-56";
  return (
    <div className="k-fontes flex flex-wrap gap-1.5" role="group" aria-label="Fontes da lista">
      <button
        type="button"
        onClick={() => onChange([])}
        aria-pressed={!valor.length}
        className={clsx(base, !valor.length ? "border-accent bg-accent/15 text-accent" : "border-border bg-surface-2 text-muted hover:text-text")}
        title="Conversas de todas as fontes do caso"
      >
        Todas
      </button>
      {fontes.map((f) => {
        const on = valor.includes(f.id);
        const cor = corDaFonte(fontes, f.id);
        return (
          <button
            key={f.id}
            type="button"
            onClick={() => alternar(f.id)}
            aria-pressed={on}
            className={clsx(base, on ? "text-text" : "border-border bg-surface-2 text-muted hover:text-text")}
            style={on ? { borderColor: cor, background: `${cor}26` } : undefined}
            title={`${dica(f)}\nClique para ${on ? "tirar" : "incluir"} (dá para escolher várias)`}
          >
            <span className="grid size-3 shrink-0 place-items-center rounded-full" style={{ background: cor }}>
              {on && <Check className="size-2.5 text-black/70" strokeWidth={3.5} />}
            </span>
            <span className="truncate">{f.nome}</span>
          </button>
        );
      })}
    </div>
  );
}

/** Quantas fontes escolhidas aparecem pelo nome embaixo do botão; o resto vira "+N". */
const ESCOLHIDAS_A_VISTA = 2;
/** Bolinhas das cores escolhidas dentro do botão embutido; o resto vira "+N". */
const BOLINHAS_A_VISTA = 4;
/** Largura da lista do botão embutido (26rem): sem esse espaço à direita, ela abre alinhada pela direita. */
const LARGURA_LISTA = 416;
/** A partir de quantas fontes a lista suspensa ganha a caixa de busca. */
const BUSCA_A_PARTIR_DE = 8;

/** As mesmas escolhas dos chips, num botão que abre a lista (para casos com muitas fontes): ocupa uma linha,
 * ou duas quando há fontes escolhidas, com 5 fontes ou com 50. */
export function FontesSuspenso({ fontes, valor, onChange, embutido, aberto: abertoFora, onAberto }: PropsSuspenso) {
  const [abertoAqui, setAbertoAqui] = useState(false);
  const aberto = abertoFora ?? abertoAqui;
  const setAberto = onAberto ?? setAbertoAqui;
  const [busca, setBusca] = useState("");
  const [aDireita, setADireita] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    if (aberto && embutido) setADireita((ref.current?.getBoundingClientRect().left ?? 0) + LARGURA_LISTA > window.innerWidth);
  }, [aberto, embutido]);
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
  }, [aberto, setAberto]);
  const t = semAcento(busca);
  const visiveis = fontes.filter((f) => !t || semAcento(`${f.nome} ${f.detalhe ?? ""}`).includes(t));
  const escolhidas = fontes.filter((f) => valor.includes(f.id));
  return (
    <div ref={ref} className={clsx("relative", embutido ? "k-fb-fontes" : "space-y-1.5")}>
      <button
        type="button"
        className={clsx(
          "input flex items-center gap-2 text-left",
          embutido ? "w-56 max-[900px]:w-full" : "w-full py-1 text-xs",
          (aberto || valor.length > 0) && "border-accent",
        )}
        onClick={() => setAberto(!aberto)}
        aria-expanded={aberto}
        aria-haspopup="listbox"
        title={embutido ? "Escolher de quais fontes (aparelhos e contas) aparecem os itens" : "Escolher de quais fontes a lista mostra as conversas"}
      >
        {embutido && escolhidas.length > 0 ? (
          <span className="flex shrink-0 items-center gap-0.5" aria-hidden>
            {escolhidas.slice(0, BOLINHAS_A_VISTA).map((f) => (
              <span key={f.id} className="size-2 rounded-full" style={{ background: corDaFonte(fontes, f.id) }} />
            ))}
            {escolhidas.length > BOLINHAS_A_VISTA && <span className="text-[0.6875rem] text-muted">+{escolhidas.length - BOLINHAS_A_VISTA}</span>}
          </span>
        ) : (
          <Smartphone className="size-3.5 shrink-0 text-faint" />
        )}
        <span className="min-w-0 flex-1 truncate">{valor.length ? `Fontes: ${valor.length} de ${fontes.length}` : `Fontes: todas (${fontes.length})`}</span>
        <ChevronDown className={clsx("size-3.5 shrink-0 text-faint transition", aberto && "rotate-180")} />
      </button>
      {!embutido && escolhidas.length > 0 && (
        <div className="flex items-center gap-1.5">
          {escolhidas.slice(0, ESCOLHIDAS_A_VISTA).map((f) => (
            <button
              key={f.id}
              type="button"
              onClick={() => onChange(valor.filter((x) => x !== f.id))}
              className="inline-flex min-w-0 items-center gap-1 rounded-full border px-2 py-0.5 text-[0.6875rem] font-medium text-text"
              style={{ borderColor: corDaFonte(fontes, f.id), background: `${corDaFonte(fontes, f.id)}26` }}
              title={`${f.nome} — clique para tirar`}
              aria-label={`Tirar ${f.nome}`}
            >
              <span className="size-2 shrink-0 rounded-full" style={{ background: corDaFonte(fontes, f.id) }} />
              <span className="truncate">{f.nome}</span>
              <X className="size-3 shrink-0 text-muted" />
            </button>
          ))}
          {escolhidas.length > ESCOLHIDAS_A_VISTA && (
            <button
              type="button"
              className="shrink-0 text-[0.6875rem] text-muted hover:text-text"
              onClick={() => setAberto(true)}
              title={escolhidas
                .slice(ESCOLHIDAS_A_VISTA)
                .map((f) => f.nome)
                .join(", ")}
            >
              +{escolhidas.length - ESCOLHIDAS_A_VISTA}
            </button>
          )}
        </div>
      )}
      {aberto && (
        <div
          className={clsx(
            "fade-in absolute top-full z-30 rounded-xl border border-border bg-surface p-2 shadow-xl",
            !embutido ? "inset-x-0" : clsx("mt-1 w-[26rem] max-[900px]:inset-x-0 max-[900px]:w-auto", aDireita ? "right-0" : "left-0"),
          )}
        >
          {fontes.length >= BUSCA_A_PARTIR_DE && (
            <input
              className="input mb-1.5 w-full py-1 text-xs"
              placeholder="Buscar fonte…"
              value={busca}
              onChange={(e) => setBusca(e.target.value)}
              aria-label="Buscar fonte"
              autoFocus
            />
          )}
          <ul className="max-h-[50vh] overflow-y-auto overscroll-contain" role="listbox" aria-multiselectable aria-label="Fontes da lista">
            {!t && (
              <li>
                <button
                  type="button"
                  role="option"
                  aria-selected={!valor.length}
                  className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-sm hover:bg-surface-2"
                  onClick={() => onChange([])}
                >
                  {valor.length ? <span className="size-3.5 shrink-0" /> : <Check className="size-3.5 shrink-0 text-accent" />}
                  Todas as fontes
                </button>
              </li>
            )}
            {visiveis.map((f) => {
              const on = valor.includes(f.id);
              const cor = corDaFonte(fontes, f.id);
              return (
                <li key={f.id} className="group flex items-center rounded-lg hover:bg-surface-2">
                  <button
                    type="button"
                    role="option"
                    aria-selected={on}
                    className="flex min-w-0 flex-1 items-center gap-2 px-2 py-1.5 text-left text-sm"
                    onClick={() => onChange(alternarFonte(fontes, valor, f.id))}
                    title={dica(f)}
                  >
                    <span
                      className={clsx("grid size-3.5 shrink-0 place-items-center rounded border", !on && "border-border")}
                      style={on ? { background: cor, borderColor: cor } : undefined}
                    >
                      {on && <Check className="size-3 text-black/70" strokeWidth={3.5} />}
                    </span>
                    <span className="size-2 shrink-0 rounded-full" style={{ background: cor }} />
                    {/* Na lista embutida o nome vai inteiro: contas parecidas só se distinguem pelo fim. */}
                    <span className="min-w-0 flex-1">
                      <span className={clsx("block", embutido ? "wrap-anywhere" : "truncate")}>{f.nome}</span>
                      {f.detalhe && <span className="block truncate text-[0.6875rem] text-faint">{cortarNoMeio(f.detalhe, 48)}</span>}
                    </span>
                  </button>
                  {embutido && (
                    <button
                      type="button"
                      className="shrink-0 px-2 py-1 text-[0.6875rem] text-accent opacity-0 focus-visible:opacity-100 group-hover:opacity-100 [@media(hover:none)]:opacity-100"
                      onClick={() => {
                        onChange([f.id]);
                        setAberto(false);
                      }}
                      aria-label={`Só ${f.nome}`}
                    >
                      só esta
                    </button>
                  )}
                </li>
              );
            })}
            {visiveis.length === 0 && <li className="px-2 py-2 text-xs text-faint">Nenhuma fonte com esse nome.</li>}
          </ul>
        </div>
      )}
    </div>
  );
}

/** Selo com o nome da fonte, na cor dela. */
export function SeloFonte({ nome, cor, className }: { nome: string; cor: string; className?: string }) {
  return (
    <span
      className={clsx(
        "inline-flex min-w-0 max-w-full shrink items-center gap-1 rounded-full border px-1.5 py-px text-[0.6875rem] font-medium text-text",
        className,
      )}
      style={{ borderColor: `${cor}99`, background: `${cor}1f` }}
      title={`Fonte: ${nome}`}
    >
      <span className="size-2 shrink-0 rounded-full" style={{ background: cor }} />
      <span className="truncate">{nome}</span>
    </span>
  );
}
