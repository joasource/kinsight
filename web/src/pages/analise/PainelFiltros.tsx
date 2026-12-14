import clsx from "clsx";
import { RotateCcw, X } from "lucide-react";
import { abrirCombinado } from "@/components/FiltroCombinado";
import { ReferenciasRosto } from "@/components/FiltroRosto";
import { frase, ROTULOS_FILTRO, useNomeFiltro } from "@/components/FiltrosAtivos";
import { CHAVES, type Filtros, porCampo, semCampo } from "@/lib/filtros";

// Painel Filtros (como o do IPED): tudo o que está restringindo o resultado, cada filtro com o seu ✕.

/** Um por filtro: o OU, o E e o NÃO do mesmo campo contam uma vez (o texto é o da ``frase``; o ✕ usa ``semCampo``). */
export const ativosDe = (f: Filtros) => porCampo(CHAVES.filter((k) => k !== "modo" && f[k]));

export function PainelFiltros({ filtros, set, limpar }: { filtros: Filtros; set: (p: Partial<Filtros>) => void; limpar: () => void }) {
  const nomeValor = useNomeFiltro();
  const ativos = ativosDe(filtros);
  if (!ativos.length)
    return <p className="px-3 py-3 text-xs text-faint">Nenhum filtro: a tabela mostra todos os itens do caso (cada mensagem repetida entre fontes uma vez).</p>;
  return (
    <div className="py-1">
      <ul>
        {ativos.map((k) => (
          <li key={k} className="group flex items-start gap-2 px-3 py-1 text-[0.8125rem] hover:bg-surface-2">
            <span className="mt-1.5 size-1.5 shrink-0 rounded-full bg-danger" />
            <span className="min-w-0 flex-1">
              <span className="text-faint">{ROTULOS_FILTRO[k] ?? k}</span>{" "}
              <span className="break-words">
                {k === "combinado" ? (
                  <button type="button" className="text-left hover:text-accent hover:underline" onClick={abrirCombinado} title="Editar o filtro combinado">
                    {nomeValor(k, filtros[k]!)}
                  </button>
                ) : k === "q" && filtros.modo && filtros.modo !== "exata" ? (
                  `${filtros.q} (por significado)`
                ) : k === "rostos" ? (
                  <ReferenciasRosto filtros={filtros} />
                ) : (
                  frase(nomeValor, k, filtros)
                )}
              </span>
            </span>
            <button className="mt-0.5 text-faint hover:text-danger" onClick={() => set(semCampo(k))} title="Tirar este filtro">
              <X className="size-3.5" />
            </button>
          </li>
        ))}
      </ul>
      <div className="px-3 pt-2">
        <BotaoLimpar n={ativos.length} onLimpar={limpar} />
      </div>
    </div>
  );
}

/** "Limpar filtros (N)": some sem filtro; discreto com um; vermelho com dois ou mais (como no IPED). */
export function BotaoLimpar({ n, onLimpar }: { n: number; onLimpar: () => void }) {
  if (!n) return null;
  return (
    <button
      className={clsx("btn px-2 py-1 text-xs", n >= 2 ? "border-danger bg-danger text-white hover:opacity-90" : "btn-ghost")}
      onClick={onLimpar}
      title="Tira todos os filtros de uma vez"
    >
      <RotateCcw className="size-3.5" /> {n >= 2 ? `Limpar filtros (${n})` : "Limpar filtro"}
    </button>
  );
}
