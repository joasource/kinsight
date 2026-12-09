import clsx from "clsx";
import { ChevronDown, ChevronUp } from "lucide-react";
import { Fragment, useEffect, useMemo, useRef, type ReactNode } from "react";
import type { AudioDetalhe, IdentificadoresDoItem } from "@/api/types";
import { TextoCortado } from "@/components/TextoCortado";
import { ROTULO_EXTRACAO, motor } from "@/components/TextoMidia";
import { Vazio } from "@/components/ui";
import { useAtalhos, useTecla } from "@/lib/atalhos";
import { marcasTermos, num } from "@/lib/format";
import { filtroIdentificador, ROTULO_TIPO } from "@/lib/identificadores";

// Aba Texto do visualizador e aba Ocorrências dos relacionamentos: as duas leem as mesmas seções, na mesma ordem,
// então a ocorrência N da lista é a marca N do texto.

export type SecaoTexto = { id: string; titulo: string; sub?: string; texto: string; cortado?: { anexoId: number; tipo: string; total: number } };
export type Ocorrencia = { n: number; secao: SecaoTexto; inicio: number; fim: number };

/** O texto do item: a mensagem ou a transcrição e, depois, o que foi lido de cada anexo (sem a descrição da IA,
 * que fica na aba IA). Só a versão em uso de cada extração. */
export function secoesTexto(d: AudioDetalhe | undefined): SecaoTexto[] {
  if (!d) return [];
  const out: SecaoTexto[] = [];
  if (d.transcricao)
    out.push({
      id: "transcricao",
      titulo: "Transcrição",
      sub: d.transcricao_manual ? "Transcrição manual" : d.transcricao_versao ? `Transcrição automática · ${d.transcricao_versao}` : undefined,
      texto: d.transcricao,
    });
  if (d.texto) out.push({ id: "texto", titulo: "Mensagem", texto: d.texto });
  for (const n of d.anexos ?? [])
    for (const e of n.extracoes ?? [])
      if (e.em_uso && e.tipo !== "descricao" && e.texto?.trim())
        out.push({
          id: `extracao-${e.id}`,
          titulo: ROTULO_EXTRACAO[e.tipo],
          sub: [n.nome, motor(e.versao)].filter(Boolean).join(" · "),
          texto: e.texto,
          ...(e.texto_total ? { cortado: { anexoId: e.anexo_id, tipo: e.tipo, total: e.texto_total } } : {}),
        });
  return out;
}

export function ocorrenciasDe(secoes: SecaoTexto[], termos: string[]): Ocorrencia[] {
  const out: Ocorrencia[] = [];
  for (const s of secoes) for (const [inicio, fim] of marcasTermos(s.texto, termos)) out.push({ n: out.length, secao: s, inicio, fim });
  return out;
}

type IdentificadorDoItem = IdentificadoresDoItem["identificadores"][number];
/** Um identificador citado numa seção, com a posição no texto dela. */
export type MarcaIdentificador = { inicio: number; fim: number; id: IdentificadorDoItem };

// Cor do sublinhado por tipo (tracejado, para não confundir com o realce amarelo da busca).
const COR_TIPO: Record<string, string> = {
  telefone: "decoration-accent",
  cpf: "decoration-warn",
  cnpj: "decoration-warn",
  chave_aleatoria: "decoration-ok",
};

/** Onde cada identificador do item aparece em cada seção. Mensagem e transcrição: a posição gravada pela leitura
 * (``inicio``/``fim`` no campo), conferida com o texto; se não bater (texto mudou e ainda não foi lido de novo),
 * procura o valor escrito. Texto das mídias: a posição gravada é no texto de todas as mídias juntas, então procura
 * o valor escrito em cada extração. Sem sobreposição: na disputa, fica o que começa antes (e o mais longo). */
export function marcasIdentificadores(secoes: SecaoTexto[], ids: IdentificadorDoItem[]): Map<string, MarcaIdentificador[]> {
  const out = new Map<string, MarcaIdentificador[]>();
  for (const s of secoes) {
    const campo = s.id === "texto" || s.id === "transcricao" ? s.id : "midia";
    const achadas: MarcaIdentificador[] = [];
    const vistos = new Set<string>();
    for (const id of ids) {
      if (id.campo !== campo || !id.valor) continue;
      if (campo !== "midia" && s.texto.slice(id.inicio, id.fim) === id.valor) {
        achadas.push({ inicio: id.inicio, fim: id.fim, id });
        continue;
      }
      if (vistos.has(id.valor)) continue;
      vistos.add(id.valor);
      for (let i = s.texto.indexOf(id.valor); i >= 0; i = s.texto.indexOf(id.valor, i + id.valor.length))
        achadas.push({ inicio: i, fim: i + id.valor.length, id });
    }
    achadas.sort((a, b) => a.inicio - b.inicio || b.fim - a.fim);
    const sem: MarcaIdentificador[] = [];
    for (const m of achadas) if (!sem.length || m.inicio >= sem[sem.length - 1].fim) sem.push(m);
    if (sem.length) out.set(s.id, sem);
  }
  return out;
}

function dicaIdentificador(x: IdentificadorDoItem): string {
  const partes = [`${ROTULO_TIPO[x.tipo] ?? x.tipo} ${x.exibir}`, `${num(x.itens)} ${x.itens === 1 ? "item" : "itens"}`];
  if (x.conversas > 1) partes.push(`${num(x.conversas)} conversas`);
  if (x.fontes > 1) partes.push(`${num(x.fontes)} aparelhos`);
  if (x.decisao) partes.push(x.decisao);
  const lig = x.ligacoes.length ? `\nLigado a: ${x.ligacoes.map((l) => l.rotulo).join("; ")}` : "";
  return `${partes.join(" · ")}${lig}\nClique: filtrar a tabela pelos itens que citam o mesmo`;
}

/** Trecho em volta da ocorrência, para a lista: ±60 caracteres, com o termo realçado. */
export function Trecho({ o }: { o: Ocorrencia }) {
  const t = o.secao.texto;
  const ini = Math.max(0, o.inicio - 60);
  const fim = Math.min(t.length, o.fim + 60);
  const limpo = (s: string) => s.replace(/\s+/g, " ");
  return (
    <>
      {ini > 0 && "…"}
      {limpo(t.slice(ini, o.inicio))}
      <mark>{t.slice(o.inicio, o.fim)}</mark>
      {limpo(t.slice(o.fim, fim))}
      {fim < t.length && "…"}
    </>
  );
}

/** Texto inteiro do item em fonte fixa, termos realçados; F3/Shift+F3 (ou as setas da barra) passam de um a outro.
 * ``identificadores``: os citados no item, sublinhados (tracejado, cor por tipo); o clique chama
 * ``onIdentificador`` com o filtro tipo:valor. */
export function PainelTexto({
  detalhe,
  termos,
  atual,
  onAtual,
  identificadores,
  onIdentificador,
}: {
  detalhe: AudioDetalhe;
  termos: string[];
  atual: number;
  onAtual: (n: number) => void;
  identificadores?: IdentificadorDoItem[];
  onIdentificador?: (filtro: string) => void;
}) {
  const secoes = useMemo(() => secoesTexto(detalhe), [detalhe]);
  const ocorrencias = useMemo(() => ocorrenciasDe(secoes, termos), [secoes, termos]);
  const marcasId = useMemo(() => marcasIdentificadores(secoes, identificadores ?? []), [secoes, identificadores]);
  const nIds = new Set((identificadores ?? []).map((x) => `${x.tipo}:${x.valor_norm}`)).size;
  const caixa = useRef<HTMLDivElement>(null);
  const total = ocorrencias.length;
  const ir = (d: number) => {
    if (total) onAtual((((atual + d) % total) + total) % total);
  };
  useAtalhos("analise", { "analise.proxima-ocorrencia": total > 0 && (() => ir(1)), "analise.ocorrencia-anterior": total > 0 && (() => ir(-1)) });
  const comTecla = useTecla();

  useEffect(() => {
    caixa.current?.querySelector(`[data-ocorrencia="${atual}"]`)?.scrollIntoView({ block: "center" });
  }, [atual, detalhe.id]);

  if (!secoes.length) return <Vazio titulo="Sem texto">Este item não tem mensagem, transcrição nem texto lido dos anexos.</Vazio>;
  let n = 0;
  return (
    <div className="absolute inset-0 flex flex-col">
      {termos.length > 0 && (
        <div className="flex shrink-0 items-center gap-2 border-b border-border px-3 py-1 text-xs text-muted">
          {total ? (
            <>
              <span className="tabular-nums">
                Ocorrência <b className="text-text">{Math.min(atual, total - 1) + 1}</b> de {total}
              </span>
              <button className="btn btn-ghost p-0.5" onClick={() => ir(-1)} title={comTecla("Anterior", "analise.ocorrencia-anterior")}>
                <ChevronUp className="size-3.5" />
              </button>
              <button className="btn btn-ghost p-0.5" onClick={() => ir(1)} title={comTecla("Próxima", "analise.proxima-ocorrencia")}>
                <ChevronDown className="size-3.5" />
              </button>
            </>
          ) : (
            "Os termos da busca não aparecem no texto deste item."
          )}
        </div>
      )}
      {nIds > 0 && (
        <div className="shrink-0 border-b border-border px-3 py-1 text-xs text-muted">
          {nIds === 1 ? "1 identificador citado" : `${num(nIds)} identificadores citados`} (sublinhado tracejado)
          {onIdentificador && ": clique filtra a tabela pelos itens que citam o mesmo"}
        </div>
      )}
      <div ref={caixa} className="min-h-0 flex-1 overflow-auto">
        {secoes.map((s) => {
          const base = n;
          const termosSec = marcasTermos(s.texto, termos);
          n += termosSec.length;
          return (
            <section key={s.id} className="border-b border-border/60 px-3 py-2">
              <div className="label mb-1">
                {s.titulo}
                {s.sub && <span className="ml-1.5 font-normal normal-case tracking-normal text-faint">{s.sub}</span>}
              </div>
              <pre className="whitespace-pre-wrap break-words font-mono text-[0.75rem] leading-relaxed text-text/90">
                {partesTexto(s.texto, termosSec, base, marcasId.get(s.id) ?? [], atual, onAtual, onIdentificador)}
              </pre>
              {s.cortado && <TextoCortado {...s.cortado} />}
            </section>
          );
        })}
      </div>
    </div>
  );
}

/** Corta o texto nos limites dos termos da busca e dos identificadores: o termo vira <mark> (numerado como as
 * ocorrências) e o identificador, um sublinhado tracejado; os dois podem se cruzar (o termo "98111" dentro do
 * telefone), então cada pedaço leva os dois. */
function partesTexto(
  texto: string,
  termos: [number, number][],
  base: number,
  ids: MarcaIdentificador[],
  atual: number,
  onAtual: (n: number) => void,
  onIdentificador?: (filtro: string) => void,
): ReactNode[] {
  const cortes = new Set<number>([0, texto.length]);
  for (const [a, b] of termos) cortes.add(a).add(b);
  for (const m of ids) cortes.add(m.inicio).add(m.fim);
  const pos = [...cortes].sort((a, b) => a - b);
  const partes: ReactNode[] = [];
  let t = 0;
  let i = 0;
  for (let k = 0; k < pos.length - 1; k++) {
    const [ini, fim] = [pos[k], pos[k + 1]];
    while (t < termos.length && termos[t][1] <= ini) t++;
    while (i < ids.length && ids[i].fim <= ini) i++;
    const termo = t < termos.length && termos[t][0] <= ini ? base + t : null;
    const id = i < ids.length && ids[i].inicio <= ini ? ids[i].id : null;
    let no: ReactNode = texto.slice(ini, fim);
    if (id)
      no = (
        <span
          data-identificador={`${id.tipo}:${id.valor_norm}`}
          title={dicaIdentificador(id)}
          onClick={
            onIdentificador &&
            ((e) => {
              e.stopPropagation();
              onIdentificador(filtroIdentificador(id.tipo, id.valor_norm));
            })
          }
          className={clsx(
            "underline decoration-dashed decoration-2 underline-offset-[3px]",
            COR_TIPO[id.tipo] ?? "decoration-accent-2",
            id.decisao === "descartado" && "opacity-60",
            onIdentificador && "cursor-pointer",
          )}
        >
          {no}
        </span>
      );
    if (termo != null) {
      const n = termo;
      no = (
        <mark data-ocorrencia={n} onClick={() => onAtual(n)} className={clsx("cursor-pointer", n === atual && "outline outline-2 outline-accent")}>
          {no}
        </mark>
      );
    }
    partes.push(<Fragment key={ini}>{no}</Fragment>);
  }
  return partes;
}
