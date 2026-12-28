// Painel de filtros da mesa, com as listas da Análise. Cada contagem é a do resultado atual sem o filtro do próprio campo.
import { ListaFaceta, type Opcao } from "@/pages/analise/Facetas";
import { type Fontes, tipoArquivo } from "./comum";
import { atendeNumero, type Escolhas, type FiltroDeNumero, filtrar, resumoDialogo } from "./escolhas";
import type { Visao } from "./paineis";

const DE_NUMERO: { valor: FiltroDeNumero; rotulo: string; dica: string }[] = [
  { valor: "conversa", rotulo: "Conversa em 2+ fontes", dica: "Conta aparelhos: duas extrações do mesmo aparelho valem uma" },
  { valor: "tres", rotulo: "Em 3+ fontes", dica: "Conta aparelhos: duas extrações do mesmo aparelho valem uma" },
  { valor: "agenda", rotulo: "Na agenda", dica: "Número guardado como contato na agenda de alguma fonte" },
];

const inverter = <T,>(lista: T[], v: T) => (lista.includes(v) ? lista.filter((x) => x !== v) : [...lista, v]);

export function PainelFiltrosDoCruzamento({
  e,
  r,
  fontes,
  mudar,
}: {
  e: Escolhas;
  r: ReturnType<typeof filtrar>;
  fontes: Fontes;
  /** ``ver``: a visão a que o filtro se aplica, que vem à vista. */
  mudar: (m: Partial<Escolhas> & { ver: Visao }) => void;
}) {
  const numeros: Opcao[] = DE_NUMERO.map((o) => ({ ...o, n: r.buscados.filter((n) => atendeNumero(n, o.valor, fontes, e.fontes)).length }));
  const comFalta = [...r.escopo.grupos, ...r.escopo.entre].filter((d) => resumoDialogo(d).faltam > 0).length;
  // o tipo marcado continua à vista mesmo zerado: é por ele que se desmarca
  const tipos: Opcao[] = [...new Set([...r.escopo.arquivos.map((a) => a.tipo), ...e.tipos])]
    .sort()
    .map((t) => ({ valor: t, rotulo: tipoArquivo(t), n: r.escopo.arquivos.filter((a) => a.tipo === t).length }));
  return (
    <>
      <div role="group" aria-label="Números">
        <ListaFaceta
          titulo="Números"
          opcoes={numeros}
          selecionados={e.numeros}
          onAlternar={(v) => mudar({ numeros: inverter(e.numeros, v as FiltroDeNumero), ver: "numeros" })}
        />
      </div>
      <div role="group" aria-label="Grupos e conversas">
        <ListaFaceta
          titulo="Grupos e conversas"
          opcoes={[
            { valor: "faltam", rotulo: "Falta no período comum", dica: "Há mensagem que só um lado tem, dentro do período que o outro cobre", n: comFalta },
          ]}
          selecionados={e.faltam ? ["faltam"] : []}
          onAlternar={() => mudar({ faltam: !e.faltam, ver: e.ver === "entre" ? "entre" : "grupos" })}
        />
      </div>
      <div role="group" aria-label="Tipo do arquivo">
        <ListaFaceta
          titulo="Tipo do arquivo"
          opcoes={tipos}
          selecionados={e.tipos}
          onAlternar={(v) => mudar({ tipos: inverter(e.tipos, v), ver: "arquivos" })}
          vazio="Nenhum arquivo no resultado."
        />
      </div>
    </>
  );
}
