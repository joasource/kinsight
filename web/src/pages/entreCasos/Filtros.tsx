import type { CruzamentoEntreCasos, ForcaCruzada } from "@/api/types";
import { ListaFaceta, type Opcao } from "@/pages/analise/Facetas";
import { emPalavras, type Escolhas, FORCA, FORCAS, FORCAS_PADRAO, ORDEM_DOS_PAPEIS, rotuloTipo, TIPOS } from "./comum";

// Os três painéis de filtro da mesa, com as listas da Análise. Cada contagem é a do resultado atual sem o filtro do
// próprio campo.

type Props = { e: Escolhas; r: CruzamentoEntreCasos | undefined; mudar: (m: Partial<Escolhas>) => void };
type Contagem = { valor: string; n: number };

const inverter = <T extends string>(lista: T[], v: T) => (lista.includes(v) ? lista.filter((x) => x !== v) : [...lista, v]);
const maiuscula = (s: string) => s.replace(/^./, (x) => x.toUpperCase());

function Lista({
  titulo,
  valores,
  contagens,
  marcados,
  rotulo,
  onAlternar,
}: {
  titulo: string;
  valores: string[];
  contagens: Contagem[] | undefined;
  marcados: string[];
  rotulo: (v: string) => string;
  onAlternar: (v: string) => void;
}) {
  const n = new Map(contagens?.map((c) => [c.valor, c.n]));
  // o marcado continua à vista mesmo zerado: é por ele que se desmarca
  const opcoes: Opcao[] = valores
    .filter((v) => marcados.includes(v) || n.has(v))
    .map((v) => ({ valor: v, rotulo: rotulo(v), dica: rotulo(v), n: n.get(v) ?? 0 }));
  return (
    <div role="group" aria-label={titulo}>
      <ListaFaceta titulo={titulo} opcoes={opcoes} selecionados={marcados} onAlternar={onAlternar} vazio="Nada no resultado." />
    </div>
  );
}

export function FiltroTipo({ e, r, mudar }: Props) {
  return (
    <Lista
      titulo="Tipo de dado"
      valores={TIPOS}
      contagens={r?.facetas?.tipos}
      marcados={e.tipos}
      rotulo={rotuloTipo}
      onAlternar={(v) => mudar({ tipos: inverter(e.tipos, v) })}
    />
  );
}

export function FiltroPapel({ e, r, mudar }: Props) {
  return (
    <Lista
      titulo="Como aparece"
      valores={ORDEM_DOS_PAPEIS}
      contagens={r?.facetas?.papeis}
      marcados={e.papeis}
      rotulo={(v) => maiuscula(emPalavras(v))}
      onAlternar={(v) => mudar({ papeis: inverter(e.papeis, v) })}
    />
  );
}

export function FiltroForca({ e, r, mudar }: Props) {
  const ocultos = r ? r.ocultos.servico + r.ocultos.circulacao : 0;
  const mostrar: Opcao[] = [
    {
      valor: "circulacao",
      rotulo: "Serviço e circulação",
      dica: "Mostrar serviço, bancos e arquivos em circulação",
      n: r && !e.circulacao ? ocultos : undefined,
    },
    { valor: "sugestoes", rotulo: "Sugestões não confirmadas", dica: "Mostrar sugestões não confirmadas" },
  ];
  return (
    <>
      <Lista
        titulo="Força"
        valores={FORCAS}
        contagens={r?.facetas?.forcas}
        marcados={e.forcas}
        rotulo={(v) => maiuscula(FORCA[v as ForcaCruzada].rotulo)}
        onAlternar={(v) => mudar({ forcas: inverter(e.forcas, v as ForcaCruzada) })}
      />
      <Lista
        titulo="Decisão"
        valores={["sem_decisao", "confirmado"]}
        contagens={r?.facetas?.decisoes}
        marcados={e.decisao ? [e.decisao] : []}
        rotulo={(v) => (v === "confirmado" ? "Confirmado" : "Sem decisão")}
        onAlternar={(v) => mudar({ decisao: e.decisao === v ? null : (v as Escolhas["decisao"]) })}
      />
      <div role="group" aria-label="Mostrar também">
        <ListaFaceta
          titulo="Mostrar também"
          opcoes={mostrar}
          selecionados={[...(e.circulacao ? ["circulacao"] : []), ...(e.sugestoes ? ["sugestoes"] : [])]}
          // as provas abertas são lidas de novo só se o analista clicar: cada leitura vai para a auditoria
          onAlternar={(v) => mudar(v === "circulacao" ? { circulacao: !e.circulacao } : { sugestoes: !e.sugestoes, chave: null })}
        />
      </div>
    </>
  );
}

const forcaDoPadrao = (e: Escolhas) => e.forcas.join(",") === FORCAS_PADRAO.join(",");

/** O que cada painel está restringindo (aba vermelha) e quantos filtros há para limpar. */
export function filtrosAtivos(e: Escolhas) {
  const forca = [!forcaDoPadrao(e), !!e.decisao, e.circulacao, e.sugestoes];
  return {
    tipo: e.tipos.length > 0,
    forca: forca.includes(true),
    papel: e.papeis.length > 0,
    n: [e.tipos.length > 0, e.papeis.length > 0, ...forca].filter(Boolean).length,
  };
}

export const semFiltros = (e: Escolhas): Partial<Escolhas> => ({
  tipos: [],
  forcas: FORCAS_PADRAO,
  papeis: [],
  decisao: null,
  circulacao: false,
  ...(e.sugestoes ? { sugestoes: false, chave: null } : {}),
});
