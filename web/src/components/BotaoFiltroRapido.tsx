import clsx from "clsx";
import { BookmarkPlus, Check } from "lucide-react";
import { ativosDe } from "@/pages/analise/PainelFiltros";
import { frase, ROTULOS_FILTRO, useNomeFiltro } from "@/components/FiltrosAtivos";
import { useToast } from "@/components/ui";
import { useCaso } from "@/lib/caso";
import { type Filtros, mesmosFiltros, salvoParaTexto, salvosDoCaso } from "@/lib/filtros";
import { travada, usePreferencia } from "@/lib/preferencias";

/** Filtro rápido: guarda os filtros em uso com um clique, já com nome (o resumo deles), sem abrir a janela de Salvos.
 *  Aparece no combo "Filtro" em Salvos (pode ser apagado ou renomeado salvando outro com o mesmo nome). Só aparece
 *  quando há filtro; some o "+" quando os mesmos filtros já estão salvos. */
export function BotaoFiltroRapido({ filtros, compacto = false }: { filtros: Filtros; compacto?: boolean }) {
  const { caso } = useCaso();
  const toast = useToast();
  const nomeFiltro = useNomeFiltro();
  const [lista, setLista] = usePreferencia("filtros.salvos");
  const ativos = ativosDe(filtros);
  if (!ativos.length || travada("filtros.salvos")) return null;
  const salvo = salvosDoCaso(lista, caso?.slug).find((s) => mesmosFiltros(s.filtros, filtros));
  const nome = ativos.map((k) => `${ROTULOS_FILTRO[k] ?? k}: ${frase(nomeFiltro, k, filtros)}`).join(" · ");
  const criar = () => {
    const texto = salvoParaTexto(nome, filtros, caso?.slug ?? "");
    if (!texto) return;
    const [alcance, novo] = texto.split("|");
    setLista([...lista.filter((x) => !x.startsWith(`${alcance}|${novo}|`)), texto].slice(-100));
    toast("Filtro rápido criado: ele está em Filtro > Salvos.", "ok");
  };
  return (
    <button
      type="button"
      className={clsx("btn btn-ghost text-xs", compacto ? "px-2 py-0.5" : "px-2 py-1", salvo && "text-accent")}
      disabled={!!salvo}
      onClick={criar}
      title={salvo ? `Já salvo como "${salvo.nome}"` : `Criar filtro rápido com os filtros em uso: ${nome}`}
    >
      {salvo ? <Check className="size-3.5" /> : <BookmarkPlus className="size-3.5" />}
      <span className={compacto ? "k-so-pc" : undefined}>{salvo ? "Salvo" : "Filtro rápido"}</span>
    </button>
  );
}
