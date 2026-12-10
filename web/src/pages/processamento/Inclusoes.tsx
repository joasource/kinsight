// Inclusões da Central num lugar só: o Google Fotos, as Promoções e Social do Gmail e a navegação da Minha Atividade
// ficam fora do que roda sozinho. Marcadas aqui, valem para todas as etapas, a Sequência, o Refazer e o ▶ por fonte.
// Não ficam salvas: começam desmarcadas toda vez, para ninguém deixar o Google Fotos ligado sem perceber.
import { num } from "@/lib/format";

export type Inclusoes = { googleFotos: boolean; promocoes: boolean; atividade: boolean };

export const SEM_INCLUSOES: Inclusoes = { googleFotos: false, promocoes: false, atividade: false };

/** Os campos do lançador (/processamento/lancar e a situação) para as inclusões marcadas; desmarcadas não vão. */
export function paramsInclusoes(i?: Inclusoes): { google_fotos?: true; promocoes?: true; atividade?: true } {
  return {
    ...(i?.googleFotos ? { google_fotos: true as const } : {}),
    ...(i?.promocoes ? { promocoes: true as const } : {}),
    ...(i?.atividade ? { atividade: true as const } : {}),
  };
}

const CAIXAS: { chave: keyof Inclusoes; rotulo: string; dica: string }[] = [
  {
    chave: "googleFotos",
    rotulo: "Google Fotos",
    dica: "Fotos e vídeos do Google Fotos: entram no texto das mídias, na descrição, na classificação e nos rostos",
  },
  { chave: "promocoes", rotulo: "Promoções e Social do Gmail", dica: "E-mails do Gmail nas categorias Promoções e Social: entram na classificação" },
  { chave: "atividade", rotulo: "Navegação, apps e vídeos", dica: "Navegação, uso de apps e vídeos da Minha Atividade do Google: entram na classificação" },
];

export function LinhaInclusoes({
  valor,
  onChange,
  contagens,
}: {
  valor: Inclusoes;
  onChange: (v: Inclusoes) => void;
  contagens: Record<keyof Inclusoes, number>;
}) {
  const visiveis = CAIXAS.filter((c) => contagens[c.chave] > 0 || valor[c.chave]);
  if (!visiveis.length) return null;
  return (
    <div
      className="flex flex-wrap items-center gap-x-4 gap-y-1.5 rounded-xl border border-border px-4 py-2.5 text-xs text-muted"
      role="group"
      aria-label="Fora por padrão"
      title="Ficam fora do que roda sozinho. Marcadas, valem para todas as etapas, a Sequência e o Refazer, até sair desta página."
    >
      <span className="font-medium text-text">Fora por padrão:</span>
      {visiveis.map((c) => (
        <label key={c.chave} className="flex items-center gap-1.5" title={c.dica}>
          <input
            type="checkbox"
            className="size-4 accent-[var(--accent)]"
            checked={valor[c.chave]}
            onChange={(e) => onChange({ ...valor, [c.chave]: e.target.checked })}
          />
          Incluir {c.rotulo} ({num(contagens[c.chave])})
        </label>
      ))}
    </div>
  );
}
