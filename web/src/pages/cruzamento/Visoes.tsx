// As visões em tabela da mesa: números, grupos e conversas entre aparelhos, arquivos e momentos fora do padrão.
import clsx from "clsx";
import type { ReactNode } from "react";
import type { ArquivoCruzado, Cruzamento, Dialogo, MomentosForaDoPadrao, NumeroCruzado } from "@/api/types";
import { Carregando, Segmentado, Vazio } from "@/components/ui";
import { data, dataHora, num } from "@/lib/format";
import { IconeArquivo } from "@/pages/arquivos/icone";
import { type Fontes, nomeDialogo, nomeF, tipoArquivo } from "./comum";
import { SO_NO_PERIODO, FORA_DO_PERIODO } from "./Dialogos";
import {
  chaveArquivo,
  chaveDialogo,
  chaveMomento,
  chaveNumero,
  fontesDoArquivo,
  fontesDoNumero,
  nomeDoNumero,
  resumoArquivo,
  resumoDialogo,
  totalDoEscopo,
} from "./escolhas";
import { type Coluna, type EstadoDaGrade, Grade } from "./Grade";
import { detalheUnidade, EXPLICA, LIMITE_SERVIDOR, type Tipo } from "./Momentos";

/** Até quantas fontes cada uma ganha a sua coluna. */
const MAX_COLUNAS = 5;

function EtiquetasDeFontes({ ids, fontes }: { ids: number[]; fontes: Fontes }) {
  return (
    <div className="flex flex-wrap gap-1">
      {ids.map((f) => (
        <span key={f} className="chip max-w-48 text-text" title={nomeF(fontes.get(f), f)}>
          <span className="truncate">{nomeF(fontes.get(f), f)}</span>
        </span>
      ))}
    </div>
  );
}

const nada = (titulo: string, texto?: string) => <Vazio titulo={titulo}>{texto}</Vazio>;

/** Os avisos de corte e o vazio das duas listas que o servidor corta (números e arquivos). */
function corte(c: Cruzamento, marcadas: number[], campo: "numeros" | "arquivos", noEscopo: number, achados: number): { aviso: ReactNode; vazio: ReactNode } {
  const total = totalDoEscopo(c, marcadas, campo);
  const [recebidos, doCaso] = campo === "numeros" ? [c.numeros?.length ?? 0, c.numeros_total ?? 0] : [c.arquivos?.length ?? 0, c.arquivos_total ?? 0];
  const quais = campo === "numeros" ? "mais relevantes" : "mais repetidos";
  const valemSobreEles = campo === "numeros" ? ": a busca e os filtros valem sobre eles" : "";
  let aviso: string | null = null;
  if (noEscopo > 0 && total !== null && total > noEscopo)
    aviso = marcadas.length
      ? `${num(noEscopo)} dos ${num(total)} deste par estão entre os que a página recebe (os ${quais} do caso)${valemSobreEles}.`
      : `A página recebeu os ${num(noEscopo)} ${quais} de ${num(total)}${valemSobreEles}.`;
  else if (noEscopo > 0 && total === null && doCaso > recebidos)
    aviso = `Só entre os ${num(recebidos)} ${quais} do caso, que a página recebe: a contagem não é o total.`;

  let vazio: ReactNode;
  if (noEscopo > 0 && achados === 0) vazio = nada("Nada com esses filtros");
  else if (total !== null && total > 0)
    vazio = nada(`${marcadas.length ? "Este par" : "O caso"} tem ${num(total)}, mas nenhum está entre os ${quais} do caso, que a página recebe.`);
  else if (total === null && doCaso > recebidos) vazio = nada(`Nada em comum entre os ${quais} do caso, que a página recebe.`);
  else if (campo === "numeros") vazio = nada(marcadas.length ? "Nada em comum nas fontes marcadas" : "Nenhum número em comum");
  else vazio = nada(marcadas.length ? "Nada em comum nas fontes marcadas" : "Nenhum arquivo igual", "Figurinhas não entram.");
  return { aviso, vazio };
}

export function VisaoNumeros({
  c,
  linhas,
  noEscopo,
  marcadas,
  fontes,
  grade,
}: {
  c: Cruzamento;
  linhas: NumeroCruzado[];
  noEscopo: number;
  marcadas: number[];
  fontes: Fontes;
  grade: EstadoDaGrade;
}) {
  // com uma só marcada, as outras continuam à vista (depois dela): é por elas que se vê com quem o número é comum
  const ids = marcadas.length > 1 ? marcadas : [...marcadas, ...c.fontes.map((f) => f.id).filter((f) => !marcadas.includes(f))];
  const porFonte: Coluna<NumeroCruzado>[] =
    ids.length <= MAX_COLUNAS
      ? ids.map((f) => ({
          id: `f${f}`,
          titulo: (
            <span className="block max-w-44 truncate" title={nomeF(fontes.get(f), f)}>
              {nomeF(fontes.get(f), f)}
            </span>
          ),
          valor: (n) => n.por_fonte[String(f)]?.itens ?? null,
          maiorPrimeiro: true,
          classe: "min-w-28",
          celula: (n) => {
            const d = n.por_fonte[String(f)];
            if (!d) return <span className="text-faint">—</span>;
            const resumo = [
              d.conversas.length ? `${num(d.itens)} itens em conversa` : null,
              d.grupos ? `${num(d.grupos)} grupo${d.grupos > 1 ? "s" : ""}` : null,
              d.contato ? "na agenda" : null,
            ]
              .filter(Boolean)
              .join(" · ");
            return (
              <>
                <div className={clsx("truncate font-medium", ids.length > 2 ? "max-w-32" : "max-w-md")} title={d.nomes.join(", ")}>
                  {d.nomes.slice(0, 3).join(", ") || <span className="font-normal text-faint">sem nome</span>}
                </div>
                <div className="text-[0.6875rem] text-muted tabular-nums">{resumo}</div>
              </>
            );
          },
        }))
      : [
          {
            id: "aparece",
            titulo: "Aparece em",
            valor: (n) => fontesDoNumero(n).length,
            maiorPrimeiro: true,
            celula: (n) => <EtiquetasDeFontes ids={fontesDoNumero(n)} fontes={fontes} />,
          },
        ];
  const colunas: Coluna<NumeroCruzado>[] = [
    {
      id: "numero",
      titulo: "Número",
      valor: (n) => nomeDoNumero(n) ?? n.telefone ?? n.numero,
      classe: "w-px whitespace-nowrap",
      celula: (n) => (
        <>
          <div className="font-mono text-xs font-medium">{n.telefone ?? n.numero}</div>
          {n.rotulo && (
            <div className="max-w-48 truncate text-xs text-accent" title={n.rotulo}>
              {n.rotulo}
            </div>
          )}
        </>
      ),
    },
    ...porFonte,
    {
      id: "itens",
      titulo: "Itens",
      dica: "Itens nas conversas com este número, em todas as fontes",
      valor: (n) => n.itens,
      maiorPrimeiro: true,
      classe: "w-px text-right tabular-nums",
      celula: (n) => num(n.itens),
    },
  ];
  const { aviso, vazio } = corte(c, marcadas, "numeros", noEscopo, linhas.length);
  return (
    <Grade rotulo="Números em comum" dica="Números no resultado" linhas={linhas} colunas={colunas} chave={chaveNumero} aviso={aviso} vazio={vazio} {...grade} />
  );
}

export function VisaoDialogos({
  qual,
  linhas,
  noEscopo,
  marcadas,
  fontes,
  grade,
}: {
  qual: "grupos" | "entre";
  linhas: Dialogo[];
  noEscopo: number;
  marcadas: number[];
  fontes: Fontes;
  grade: EstadoDaGrade;
}) {
  const numero = (id: string, titulo: ReactNode, valor: (d: Dialogo) => number, extra: Partial<Coluna<Dialogo>> = {}): Coluna<Dialogo> => ({
    id,
    titulo,
    valor,
    maiorPrimeiro: true,
    classe: "w-px text-right tabular-nums",
    celula: (d) => num(valor(d)),
    ...extra,
  });
  const colunas: Coluna<Dialogo>[] = [
    {
      id: "nome",
      titulo: "Nome",
      valor: (d) => nomeDialogo(d),
      classe: "min-w-40",
      celula: (d) => (
        <div className="max-w-56 truncate font-medium" title={nomeDialogo(d)}>
          {nomeDialogo(d)}
        </div>
      ),
    },
    {
      id: "fontes",
      titulo: "Fontes",
      valor: (d) => d.fontes.length,
      maiorPrimeiro: true,
      classe: "min-w-56",
      celula: (d) => <EtiquetasDeFontes ids={d.fontes} fontes={fontes} />,
    },
    numero("comuns", <span className="whitespace-nowrap">Em comum</span>, (d) => d.comuns),
    numero("faltam", <span className="block w-20">Falta no período comum</span>, (d) => resumoDialogo(d).faltam, {
      dica: SO_NO_PERIODO,
      celula: (d) => {
        const n = resumoDialogo(d).faltam;
        return <span className={n ? "font-semibold text-warn" : "text-muted"}>{num(n)}</span>;
      },
    }),
    numero("fora", <span className="block w-16">Fora do período</span>, (d) => resumoDialogo(d).fora, {
      dica: FORA_DO_PERIODO,
      classe: "w-px text-right tabular-nums text-muted",
    }),
    {
      id: "periodo",
      titulo: "Período",
      valor: (d) => resumoDialogo(d).de,
      maiorPrimeiro: true,
      classe: "w-px whitespace-nowrap text-xs text-muted tabular-nums",
      celula: (d) => {
        const r = resumoDialogo(d);
        // em duas linhas, para a coluna caber sem rolar de lado
        return (
          <>
            <div>{data(r.de)} –</div>
            <div>{data(r.ate)}</div>
          </>
        );
      },
    },
  ];
  const vazio =
    noEscopo > 0
      ? nada("Nada com esses filtros")
      : marcadas.length
        ? nada("Nada em comum nas fontes marcadas")
        : nada(qual === "grupos" ? "Nenhum grupo em comum" : "Nenhuma conversa direta entre os titulares das fontes");
  return (
    <Grade
      rotulo={qual === "grupos" ? "Grupos em comum" : "Entre os aparelhos"}
      dica={qual === "grupos" ? "Grupos no resultado" : "Conversas no resultado"}
      linhas={linhas}
      colunas={colunas}
      chave={chaveDialogo}
      vazio={vazio}
      {...grade}
    />
  );
}

export function VisaoArquivos({
  c,
  linhas,
  noEscopo,
  marcadas,
  fontes,
  grade,
}: {
  c: Cruzamento;
  linhas: ArquivoCruzado[];
  noEscopo: number;
  marcadas: number[];
  fontes: Fontes;
  grade: EstadoDaGrade;
}) {
  const colunas: Coluna<ArquivoCruzado>[] = [
    {
      id: "tipo",
      titulo: "Arquivo",
      valor: (a) => a.tipo,
      classe: "w-px whitespace-nowrap",
      celula: (a) => (
        <div className="flex items-center gap-2">
          <IconeArquivo tipo={a.tipo} />
          <div>
            <div className="font-medium">{tipoArquivo(a.tipo)}</div>
            <div className="font-mono text-[0.6875rem] text-muted">{a.sha256.slice(0, 12)}…</div>
          </div>
        </div>
      ),
    },
    {
      id: "fontes",
      titulo: "Fontes",
      valor: (a) => a.fontes,
      maiorPrimeiro: true,
      celula: (a) => <EtiquetasDeFontes ids={fontesDoArquivo(a)} fontes={fontes} />,
    },
    {
      id: "conversas",
      titulo: "Conversas",
      valor: (a) => resumoArquivo(a).conversas.length,
      maiorPrimeiro: true,
      classe: "w-full max-w-0",
      celula: (a) => {
        const nomes = [...new Set(resumoArquivo(a).conversas.map((g) => g[0].conversa ?? "—"))].join(", ");
        return (
          <div className="truncate" title={nomes}>
            {nomes}
          </div>
        );
      },
    },
    {
      id: "vezes",
      titulo: "Ocorrências",
      valor: (a) => a.itens.length,
      maiorPrimeiro: true,
      classe: "w-px text-right tabular-nums",
      celula: (a) => `×${num(a.itens.length)}`,
    },
    {
      id: "data",
      titulo: <span className="whitespace-nowrap">Primeira data</span>,
      valor: (a) => resumoArquivo(a).primeira,
      classe: "w-px whitespace-nowrap text-xs text-muted tabular-nums",
      celula: (a) => data(resumoArquivo(a).primeira),
    },
  ];
  const { aviso, vazio } = corte(c, marcadas, "arquivos", noEscopo, linhas.length);
  return (
    <Grade
      rotulo="Arquivos iguais"
      dica="Arquivos no resultado"
      linhas={linhas}
      colunas={colunas}
      chave={chaveArquivo}
      aviso={aviso}
      vazio={vazio}
      {...grade}
    />
  );
}

export function VisaoMomentos({
  d,
  erro,
  tipo,
  onTipo,
  marcadas,
  grade,
}: {
  d: MomentosForaDoPadrao | undefined;
  erro: Error | null;
  tipo: Tipo;
  onTipo: (t: Tipo) => void;
  marcadas: number[];
  grade: EstadoDaGrade;
}) {
  if (erro) return <div className="p-3 text-sm text-danger">{erro.message}</div>;
  if (!d) return <Carregando texto="Procurando picos e silêncios…" />;
  const lista = d[tipo];
  const colunas: Coluna<(typeof lista)[number]>[] = [
    {
      id: "quando",
      titulo: "Quando",
      valor: (m) => m.inicio_ts,
      maiorPrimeiro: true,
      classe: "w-px whitespace-nowrap tabular-nums",
      celula: (m) => (
        <>
          {dataHora(m.inicio_local)}
          {m.tipo === "pico" && <span className="text-muted"> – {m.fim_local.slice(11, 16)}</span>}
        </>
      ),
    },
    {
      id: "unidades",
      titulo: d.unidade === "fonte" ? "Aparelhos e o que cada um fez" : "Conversas e o que houve em cada uma",
      celula: (m) => (
        <div className="flex flex-wrap gap-x-4 gap-y-0.5">
          {m.unidades.map((u) => (
            <span key={u.id}>
              <span className="font-medium">{u.rotulo}</span> <span className="text-muted">· {detalheUnidade(m.tipo, u)}</span>
            </span>
          ))}
        </div>
      ),
    },
  ];
  return (
    <div className="flex h-full flex-col">
      <div className="flex-none space-y-1 border-b border-border px-3 py-2">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <Segmentado<Tipo>
            valor={tipo}
            onChange={onTipo}
            opcoes={[
              { valor: "pico", rotulo: `Picos juntos (${num(d.pico.length)})` },
              { valor: "silencio", rotulo: `Silêncios juntos (${num(d.silencio.length)})` },
              { valor: "apagadas", rotulo: `Muitas apagadas (${num(d.apagadas.length)})` },
            ]}
          />
          <span className="text-xs text-muted">
            <strong className="font-medium text-text">Momentos fora do padrão</strong> entre {num(d.unidades)}{" "}
            {d.unidade === "fonte" ? "aparelhos" : "conversas maiores (o caso tem uma fonte só)"}
            {marcadas.length > 0 && <span className="text-warn"> · não são filtrados pelas fontes marcadas</span>}
          </span>
        </div>
        <p className="text-xs text-muted">
          {EXPLICA[tipo]}
          {lista.length >= LIMITE_SERVIDOR && ` A lista para nos ${LIMITE_SERVIDOR} mais fortes.`}
        </p>
      </div>
      <div className="min-h-0 flex-1">
        <Grade
          rotulo="Momentos"
          dica="Momentos deste tipo"
          linhas={lista}
          colunas={colunas}
          chave={chaveMomento}
          vazio={nada("Nada fora do padrão deste tipo")}
          {...grade}
        />
      </div>
    </div>
  );
}
