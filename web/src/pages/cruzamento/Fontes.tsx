// Painel das fontes: cada uma numa linha inteira, clicável como as das listas de filtro da Análise.
import clsx from "clsx";
import type { FonteCruzada } from "@/api/types";
import { num } from "@/lib/format";
import { nomeF, tipoFonte } from "./comum";

export function PainelFontes({ lista, marcadas, onMarcar }: { lista: FonteCruzada[]; marcadas: number[]; onMarcar?: (ids: number[]) => void }) {
  return (
    <div className="py-1" role="group" aria-label="Fontes">
      <ul>
        {lista.map((f) => {
          const sel = marcadas.includes(f.id);
          const titulares = f.titulares.map((t) => `${t.nome ? `${t.nome} ` : ""}${t.telefone ?? t.numero}`).join("; ");
          const Caixa = onMarcar ? "button" : "div";
          return (
            <li key={f.id} className={clsx("transition", sel ? "bg-accent-soft" : onMarcar && "hover:bg-surface-2")}>
              <Caixa
                type={onMarcar ? "button" : undefined}
                aria-pressed={onMarcar ? sel : undefined}
                onClick={onMarcar && (() => onMarcar(sel ? marcadas.filter((x) => x !== f.id) : [...marcadas, f.id].sort((a, b) => a - b)))}
                className="block w-full min-w-0 px-3 py-1.5 text-left"
              >
                <span className={clsx("block truncate text-[0.8125rem]", sel ? "font-semibold text-accent" : "font-medium")} title={nomeF(f, f.id)}>
                  {nomeF(f, f.id)}
                </span>
                <span className="block truncate text-[0.6875rem] text-muted tabular-nums">
                  {tipoFonte(f)} · {num(f.itens)} itens
                </span>
                {f.imei && (
                  <span className="block truncate text-[0.6875rem] text-muted tabular-nums" title={`IMEI ${f.imei}`}>
                    IMEI {f.imei}
                  </span>
                )}
                <span className="block truncate text-[0.6875rem] text-muted" title={titulares || undefined}>
                  Titular: {titulares || "—"}
                </span>
              </Caixa>
            </li>
          );
        })}
      </ul>
      {onMarcar && (
        <p className="px-3 pt-2 text-[0.6875rem] leading-snug text-faint">
          Marque uma para ver o que ela tem em comum com as outras; duas ou mais, só o que está em todas.
        </p>
      )}
    </div>
  );
}
