import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { api } from "@/api/client";
import type { FiltrosProntos } from "@/api/types";
import { abrirCombinado } from "@/components/FiltroCombinado";
import { useCaso } from "@/lib/caso";
import { combinadosDoCaso, mesmoCombinado } from "@/lib/combinado";
import { CHAVES, type Filtros, mesmosFiltros, salvosDoCaso } from "@/lib/filtros";
import { num } from "@/lib/format";
import { usePreferencia } from "@/lib/preferencias";

const BUSCA: (keyof Filtros)[] = ["q", "modo"];
const semBusca = (f: Filtros): Filtros => Object.fromEntries(Object.entries(f).filter(([k]) => !BUSCA.includes(k as keyof Filtros)));

/** Combo "Filtro" da página Análise (o pré-definido do IPED): filtros prontos do caso, os salvos e os combinados do usuário. Os
 *  prontos trocam os filtros e mantêm a busca; os salvos trazem tudo o que foi salvo. Fica vermelho quando o
 *  resultado está filtrado (por ele ou por qualquer outro filtro). */
export function ComboFiltro({ filtros, set }: { filtros: Filtros; set: (p: Partial<Filtros>) => void }) {
  const { caso } = useCaso();
  const [lista] = usePreferencia("filtros.salvos");
  const [listaC] = usePreferencia("filtros.combinados");
  const prontos = useQuery({
    queryKey: ["audios", "filtros-prontos"],
    queryFn: () => api.get<FiltrosProntos>("/audios/filtros-prontos"),
    staleTime: 60_000,
  }).data?.filtros;

  const atuais = semBusca(filtros);
  const filtrado = Object.keys(atuais).length > 0;
  const salvos = salvosDoCaso(lista, caso?.slug);
  const pronto = prontos?.find((p) => mesmosFiltros(p.filtros, atuais));
  const salvo = salvos.find((s) => mesmosFiltros(s.filtros, filtros));
  const combinados = combinadosDoCaso(listaC, caso?.slug);
  const combinado = filtros.combinado ? combinados.find((c) => mesmoCombinado(c.combinado, filtros.combinado)) : undefined;
  const valor = pronto ? `p:${pronto.id}` : salvo ? `s:${salvo.texto}` : combinado ? `c:${combinado.texto}` : filtrado ? "outro" : "";
  // Os que não mostram nada no caso ficam de fora (menos o que está em uso).
  const visiveis = (prontos ?? []).filter((p) => p.n > 0 || p === pronto).sort((a, b) => a.nome.localeCompare(b.nome, "pt-BR"));

  const trocar = (novo: Filtros, manterBusca: boolean) =>
    set(Object.fromEntries(CHAVES.map((k) => [k, manterBusca && BUSCA.includes(k) ? filtros[k] : novo[k]])));

  return (
    <select
      className={clsx("input w-auto max-w-56 py-1 text-xs", filtrado && "border-danger bg-danger font-medium text-white")}
      value={valor}
      title={pronto?.dica ?? (filtrado ? "Filtros em uso (escolha [Sem filtro] para tirar todos, menos a busca)" : "Filtros prontos e salvos")}
      aria-label="Filtro"
      onChange={(e) => {
        const v = e.target.value;
        if (!v) trocar({}, true);
        else if (v.startsWith("p:")) trocar(prontos?.find((p) => `p:${p.id}` === v)?.filtros ?? {}, true);
        else if (v.startsWith("s:")) trocar(salvos.find((s) => `s:${s.texto}` === v)?.filtros ?? {}, false);
        // O combinado vale junto com os demais filtros: só ele muda.
        else if (v.startsWith("c:")) set({ combinado: combinados.find((c) => `c:${c.texto}` === v)?.combinado });
        else if (v === "editar") abrirCombinado();
      }}
    >
      <option value="">[Sem filtro]</option>
      {valor === "outro" && (
        <option value="outro" disabled>
          Filtros escolhidos à mão
        </option>
      )}
      {visiveis.length > 0 && (
        <optgroup label="Prontos">
          {visiveis.map((p) => (
            <option key={p.id} value={`p:${p.id}`} title={p.dica}>
              {p.nome} ({num(p.n)})
            </option>
          ))}
        </optgroup>
      )}
      {salvos.length > 0 && (
        <optgroup label="Salvos">
          {salvos.map((s) => (
            <option key={s.texto} value={`s:${s.texto}`}>
              {s.nome}
            </option>
          ))}
        </optgroup>
      )}
      <optgroup label="Combinados (E/OU/NÃO)">
        {combinados.map((c) => (
          <option key={c.texto} value={`c:${c.texto}`}>
            {c.nome}
          </option>
        ))}
        <option value="editar">{filtros.combinado ? "Editar o combinado…" : "Novo filtro combinado…"}</option>
      </optgroup>
    </select>
  );
}
