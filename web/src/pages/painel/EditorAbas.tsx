import clsx from "clsx";
import { ChevronDown, ChevronUp, Eye, EyeOff, Home, Lock } from "lucide-react";
import { alternar, mover } from "@/lib/painel";
import { CHAVES_ABAS_PAINEL, algumaTravada, definir, usePreferencias } from "@/lib/preferencias";
import { abasPainel } from "./registro";

/** Ordem das abas do Painel, as escondidas, a que abre primeiro e o nome da "Minha aba" (no botão Organizar do
 * Painel e em Personalizar). */
export default function EditorAbas() {
  const v = usePreferencias();
  const { todas, inicio, minha } = abasPainel(v);
  const ids = todas.map((a) => a.id as string);
  const ocultas = v["painel.abas.ocultas"];
  const botao =
    "grid size-6 shrink-0 place-items-center rounded text-faint transition hover:bg-surface-3 hover:text-text disabled:pointer-events-none disabled:opacity-30";
  const preso = algumaTravada(CHAVES_ABAS_PAINEL);
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-3">
      {preso && (
        <div className="inline-flex items-center gap-1 text-xs text-warn">
          <Lock className="size-3" /> Abas definidas pelo administrador
        </div>
      )}
      <div className={clsx("grid grid-cols-[minmax(0,1fr)] gap-3", preso && "pointer-events-none opacity-50")}>
        <ul className="grid grid-cols-[minmax(0,1fr)] gap-0.5">
          {todas.map((a, i) => {
            const esc = ocultas.includes(a.id);
            const I = a.icone;
            return (
              <li key={a.id} className="flex min-w-0 items-center gap-1 rounded-lg px-1 py-0.5 hover:bg-surface-2">
                <I className={clsx("size-4 shrink-0", esc ? "text-faint" : "text-muted")} />
                <span className={clsx("min-w-0 flex-1 truncate text-sm", esc && "text-faint line-through")}>{a.rotulo}</span>
                <button
                  type="button"
                  className={clsx(botao, inicio.id === a.id && "text-accent hover:text-accent")}
                  disabled={esc}
                  onClick={() => definir("painel.inicio", a.id)}
                  title={inicio.id === a.id ? "Abre primeiro" : "Abrir primeiro"}
                  aria-pressed={inicio.id === a.id}
                  aria-label={`Abrir ${a.rotulo} primeiro`}
                >
                  <Home className="size-3.5" />
                </button>
                <button
                  type="button"
                  className={botao}
                  disabled={i === 0}
                  onClick={() => definir("painel.abas.ordem", mover(v["painel.abas.ordem"], ids, a.id, i - 1))}
                  aria-label={`Subir ${a.rotulo}`}
                  title="Antes"
                >
                  <ChevronUp className="size-3.5" />
                </button>
                <button
                  type="button"
                  className={botao}
                  disabled={i === todas.length - 1}
                  onClick={() => definir("painel.abas.ordem", mover(v["painel.abas.ordem"], ids, a.id, i + 1))}
                  aria-label={`Descer ${a.rotulo}`}
                  title="Depois"
                >
                  <ChevronDown className="size-3.5" />
                </button>
                <button
                  type="button"
                  className={botao}
                  onClick={() => definir("painel.abas.ocultas", alternar(ocultas, a.id))}
                  aria-label={esc ? `Mostrar ${a.rotulo}` : `Esconder ${a.rotulo}`}
                  title={esc ? "Mostrar" : "Esconder"}
                >
                  {esc ? <EyeOff className="size-3.5" /> : <Eye className="size-3.5" />}
                </button>
              </li>
            );
          })}
        </ul>
        <label className="grid gap-1">
          <span className="label">Nome da aba com os seus blocos</span>
          <input
            className="input h-8 py-0 text-sm"
            defaultValue={v["painel.minha.nome"]}
            key={v["painel.minha.nome"]}
            maxLength={30}
            placeholder="Minha aba"
            onBlur={(e) => {
              const n = e.target.value.replace(/\s+/g, " ").trim();
              definir("painel.minha.nome", n || "Minha aba");
            }}
            onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
          />
          <span className="text-xs text-faint">
            {minha.blocos.length
              ? `${minha.blocos.length} bloco(s). Organizando, a ★ de cada bloco põe ou tira daqui.`
              : "Aparece quando você marcar a ★ de algum bloco, organizando o Painel."}
          </span>
        </label>
      </div>
    </div>
  );
}
