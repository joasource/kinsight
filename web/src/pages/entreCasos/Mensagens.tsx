import clsx from "clsx";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ChevronDown, ChevronRight, TriangleAlert } from "lucide-react";
import { api } from "@/api/client";
import type {
  CasoDoCruzamento,
  ConversasEmComum,
  Diferenca,
  FiltroDeDiferenca,
  LadoDaMensagem,
  ListaDeMensagensEmComum,
  MensagemCasada,
  MensagensEmComum,
} from "@/api/types";
import { Carregando, Erro, Vazio } from "@/components/ui";
import { data, num } from "@/lib/format";
import { plural } from "./comum";
import { AoItem, LinksDaProva, linksDaProva } from "./Detalhe";
import { Miniaturas } from "./Miniaturas";

export const DIFERENCAS: Record<Diferenca, string> = {
  apagada: "apagada num lado só",
  sem_texto: "sem texto num lado",
  texto: "texto diferente",
  midia: "mídia num lado só",
  transcricao: "transcrição num lado só",
};
const ORDEM = Object.keys(DIFERENCAS) as Diferenca[];
const TIPOS = { grupo: "Grupo do WhatsApp", individual: "Conversa do WhatsApp", email: "E-mail" };
const POR_PAGINA = 50;
const CONVERSAS_POR_VEZ = 50;

/** O que difere, dizendo de que lado: "apagada em Beta, conservada em Alfa". */
export function descreverDiferenca(d: Diferenca, m: MensagemCasada, a: string, b: string): string {
  const [com, sem] =
    d === "apagada"
      ? m.a.apagada
        ? [a, b]
        : [b, a]
      : d === "sem_texto"
        ? m.a.texto
          ? [a, b]
          : [b, a]
        : d === "midia"
          ? m.a.tem_midia
            ? [a, b]
            : [b, a]
          : m.a.transcricao
            ? [a, b]
            : [b, a];
  if (d === "apagada") return `apagada em ${com}, conservada em ${sem}`;
  if (d === "sem_texto") return `sem texto em ${sem}`;
  if (d === "midia") return `mídia só em ${com}`;
  if (d === "transcricao") return `transcrição só em ${com}`;
  // o servidor manda só o começo dos textos longos
  return m.a.texto === m.b.texto ? "texto diferente (depois do trecho mostrado)" : "texto diferente";
}

function Lado({ lado, slug, nome, difere }: { lado: LadoDaMensagem; slug: string; nome: string; difere: Diferenca[] }) {
  const marca = (...d: Diferenca[]) => d.some((x) => difere.includes(x)) && "border-l-2 border-warn pl-2";
  return (
    <div className="min-w-0 rounded-lg border border-border bg-surface-2/40 px-2.5 py-2 text-xs" data-lado={slug}>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
        <span className="font-semibold">{nome}</span>
        <AoItem link={linksDaProva(lado, slug)[0]?.href ?? null} className="text-accent hover:underline">
          <b className="text-sm">#{lado.item}</b>
        </AoItem>
        <LinksDaProva p={lado} slug={slug} />
      </div>
      <div className="mt-0.5 flex flex-wrap gap-x-3 text-muted">
        <span className="tabular-nums">{lado.quando ?? "sem data"}</span>
        {lado.remetente && <span className="break-all">Remetente: {lado.remetente}</span>}
      </div>
      <div className="mt-1 flex flex-wrap gap-1">
        {lado.apagada && <span className="chip border-danger/40 text-danger">apagada</span>}
        {!lado.apagada && difere.includes("apagada") && <span className="chip border-ok/40 text-ok">conservada</span>}
        {(lado.tem_midia || difere.includes("midia")) && (
          <span className={clsx("chip", difere.includes("midia") && "border-warn/40 text-warn")}>{lado.tem_midia ? "com mídia" : "sem mídia"}</span>
        )}
      </div>
      <div className={clsx("mt-1 break-words text-sm", marca("texto", "sem_texto"), !lado.texto && "italic text-faint")}>{lado.texto ?? "sem texto"}</div>
      {(lado.transcricao || difere.includes("transcricao")) && (
        <div className={clsx("mt-1 break-words", marca("transcricao"))}>
          <span className="text-muted">Transcrição: </span>
          {lado.transcricao ?? <span className="italic text-faint">não há</span>}
        </div>
      )}
      <Miniaturas anexos={lado.visuais} item={lado.item} caso={slug} nomeDoCaso={nome} />
      {lado.sha256 && (
        <div className="mt-1 text-faint" title={lado.sha256}>
          SHA-256 {lado.sha256.slice(0, 10)}…{lado.sha256.slice(-6)}
        </div>
      )}
    </div>
  );
}

export function Mensagem({ m, a, b }: { m: MensagemCasada; a: { slug: string; nome: string }; b: { slug: string; nome: string } }) {
  return (
    <li className="space-y-1" data-mensagem={`${m.a.item}-${m.b.item}`}>
      {m.diferencas.length > 0 && (
        <div className="flex items-start gap-1.5 text-xs text-warn">
          <TriangleAlert className="mt-0.5 size-3.5 flex-none" />
          <span>Difere: {m.diferencas.map((d) => descreverDiferenca(d, m, a.nome, b.nome)).join("; ")}</span>
        </div>
      )}
      <div className="grid gap-2 md:grid-cols-2">
        <Lado lado={m.a} slug={a.slug} nome={a.nome} difere={m.diferencas} />
        <Lado lado={m.b} slug={b.slug} nome={b.nome} difere={m.diferencas} />
      </div>
    </li>
  );
}

type Pedido = { a: string; b: string; vez: number };

function Itens({
  pedido,
  conversa,
  diferenca,
  nomes,
  offset,
  onOffset: setOffset,
}: {
  pedido: Pedido;
  conversa: ConversasEmComum;
  diferenca: FiltroDeDiferenca | null;
  nomes: [string, string];
  offset: number;
  onOffset: (offset: number) => void;
}) {
  const params = {
    caso_a: pedido.a,
    caso_b: pedido.b,
    conversa_a: conversa.conversa_a.id,
    conversa_b: conversa.conversa_b.id,
    diferenca,
    limite: POR_PAGINA,
    offset,
  };
  const q = useQuery({
    queryKey: ["entre-casos-mensagens-itens", pedido.vez, params],
    queryFn: () => api.get<ListaDeMensagensEmComum>("/entre-casos/mensagens/itens", params),
    staleTime: Infinity,
    // o painel escondido é desmontado: voltar a ele não pode pedir (nem registrar) de novo
    gcTime: Infinity,
    retry: false,
  });
  if (q.isLoading) return <Carregando texto="Lendo as mensagens…" />;
  if (q.error) return <Erro erro={q.error} />;
  const r = q.data!;
  return (
    <div className="mt-3 space-y-3">
      <ul className="space-y-3">
        {r.mensagens.map((m) => (
          <Mensagem key={`${m.a.item}-${m.b.item}`} m={m} a={{ slug: pedido.a, nome: nomes[0] }} b={{ slug: pedido.b, nome: nomes[1] }} />
        ))}
      </ul>
      {r.total > POR_PAGINA && (
        <nav className="flex items-center justify-center gap-3 text-xs" aria-label="Páginas das mensagens">
          <button type="button" className="btn text-xs" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - POR_PAGINA))}>
            Anterior
          </button>
          <span className="tabular-nums text-muted">
            {num(offset + 1)}–{num(Math.min(offset + POR_PAGINA, r.total))} de {num(r.total)}
          </span>
          <button type="button" className="btn text-xs" disabled={offset + POR_PAGINA >= r.total} onClick={() => setOffset(offset + POR_PAGINA)}>
            Próxima
          </button>
        </nav>
      )}
    </div>
  );
}

function Conversa({
  c,
  pedido,
  diferenca,
  nomes,
  fuso,
  offset,
  onOffset,
}: {
  c: ConversasEmComum;
  pedido: Pedido;
  diferenca: FiltroDeDiferenca | null;
  nomes: [string, string];
  fuso: string | null;
  /** Primeira mensagem à vista; sem número, a conversa está fechada. */
  offset: number | undefined;
  onOffset: (offset: number | undefined) => void;
}) {
  const aberta = offset !== undefined;
  const dia = (s: number) => data(new Date(s * 1000).toISOString(), fuso ?? undefined);
  const de = c.primeira == null ? null : dia(c.primeira);
  const ate = c.ultima == null ? de : dia(c.ultima);
  return (
    <article className="card p-3" data-conversa={`${c.conversa_a.id}-${c.conversa_b.id}`}>
      <button type="button" className="flex w-full items-start gap-2 text-left" aria-expanded={aberta} onClick={() => onOffset(aberta ? undefined : 0)}>
        {aberta ? <ChevronDown className="mt-0.5 size-4 flex-none" /> : <ChevronRight className="mt-0.5 size-4 flex-none" />}
        <span className="min-w-0 flex-1">
          <span className="block text-[0.6875rem] uppercase tracking-wide text-faint">{TIPOS[c.tipo]}</span>
          {[c.conversa_a, c.conversa_b].map((x, i) => (
            <span key={i} className="block text-sm [overflow-wrap:anywhere]">
              <span className="text-muted">{nomes[i]}: </span>
              <b className="font-semibold">{x.nome ?? "sem conversa"}</b>
            </span>
          ))}
          <span className="mt-1 block text-xs text-muted tabular-nums">
            {plural(c.mensagens, "mensagem", "mensagens")}
            {de && ` · ${de === ate ? de : `${de} a ${ate}`}`}
          </span>
          <span className="mt-1 flex flex-wrap gap-1">
            {ORDEM.filter((d) => c.diferencas[d] > 0).map((d) => (
              <span key={d} className="chip border-warn/40 text-warn">
                {num(c.diferencas[d])} {DIFERENCAS[d]}
              </span>
            ))}
            {c.diferencas.qualquer === 0 && <span className="chip">sem diferença</span>}
          </span>
        </span>
      </button>
      {aberta && <Itens pedido={pedido} conversa={c} diferenca={diferenca} nomes={nomes} offset={offset} onOffset={onOffset} />}
    </article>
  );
}

const FORA = { sem_autorizacao: "sem autorização registrada", sem_indice: "sem índice", indisponivel: "indisponível" };

function Resultado({ pedido, estado, onEstado }: { pedido: Pedido; estado: Comparando; onEstado: (e: Comparando) => void }) {
  const { diferenca, abertas = {}, quantas = CONVERSAS_POR_VEZ } = estado;
  const onDiferenca = (d: FiltroDeDiferenca | null) => onEstado({ ...estado, diferenca: d, abertas: {} });
  const params = { caso_a: pedido.a, caso_b: pedido.b, diferenca };
  // Cada consulta grava auditoria nos dois casos: só se repete quando o analista pede.
  const q = useQuery({
    queryKey: ["entre-casos-mensagens", pedido.vez, params],
    queryFn: () => api.get<MensagensEmComum>("/entre-casos/mensagens", params),
    staleTime: Infinity,
    gcTime: Infinity,
    retry: false,
    placeholderData: keepPreviousData,
  });
  if (q.isLoading) return <Carregando texto="Procurando as mensagens nos dois casos…" />;
  if (q.error) return <Erro erro={q.error} />;
  const r = q.data!;
  if (!r.comparado)
    return (
      <Vazio titulo="Não deu para comparar">
        {(Object.keys(FORA) as (keyof typeof FORA)[]).flatMap((m) => r.fora[m].map((c) => <p key={c.slug}>{`${c.nome}: ${FORA[m]}`}</p>))}
      </Vazio>
    );
  const info = [pedido.a, pedido.b].map((s) => r.casos.find((c) => c.slug === s)!);
  const nomes: [string, string] = [info[0].nome, info[1].nome];
  const opcoes: { valor: FiltroDeDiferenca | null; rotulo: string; n: number }[] = [
    { valor: null, rotulo: "Todas", n: r.casadas },
    { valor: "qualquer", rotulo: "Com alguma diferença", n: r.diferencas.qualquer },
    ...ORDEM.map((d) => ({ valor: d, rotulo: DIFERENCAS[d].replace(/^./, (x) => x.toUpperCase()), n: r.diferencas[d] })),
  ];
  return (
    <>
      <div className="flex items-start gap-2 text-xs text-muted">
        <TriangleAlert className="mt-0.5 size-4 flex-none text-warn" /> {r.aviso}
      </div>
      {r.pares_mesma_extracao.map((p) => (
        <div key={p.casos.join()} role="status" className="card border-warn/40 p-3 text-sm">
          Mesma extração nos dois casos ({p.motivos.join(", ")}): quase tudo coincide, e isso não é vínculo.
        </div>
      ))}
      {r.descartadas > 0 && (
        <div className="text-xs text-muted">
          {plural(r.descartadas, "identificador igual foi descartado", "identificadores iguais foram descartados")}: a hora, o grupo ou o remetente não
          conferem.
        </div>
      )}
      {r.casadas === 0 ? (
        <Vazio titulo="Nenhuma mensagem em comum">Só há quando os dois casos estão no mesmo grupo ou conversaram entre si, no WhatsApp ou por e-mail.</Vazio>
      ) : (
        <>
          <div className="flex flex-wrap gap-1" role="group" aria-label="Filtrar pela diferença">
            {opcoes.map((o) => (
              <button
                type="button"
                key={o.rotulo}
                aria-pressed={diferenca === o.valor}
                disabled={o.n === 0 && diferenca !== o.valor}
                onClick={() => onDiferenca(o.valor)}
                className={clsx("chip", diferenca === o.valor ? "border-accent text-accent" : "enabled:hover:text-text", o.n === 0 && "opacity-50")}
              >
                {o.rotulo} <span className="tabular-nums text-muted">{num(o.n)}</span>
              </button>
            ))}
          </div>
          <div className="text-xs text-muted">
            {plural(r.total, "mensagem", "mensagens")} em {plural(r.total_conversas, "conversa", "conversas")}
          </div>
          {r.total === 0 && <Vazio titulo="Nada com essa diferença" />}
          {r.conversas.slice(0, quantas).map((c) => (
            <Conversa
              key={`${diferenca}-${c.conversa_a.id}-${c.conversa_b.id}`}
              c={c}
              pedido={pedido}
              diferenca={diferenca}
              nomes={nomes}
              fuso={info[0].fuso}
              offset={abertas[`${c.conversa_a.id}-${c.conversa_b.id}`]}
              onOffset={(offset) => {
                const novas = { ...abertas };
                const k = `${c.conversa_a.id}-${c.conversa_b.id}`;
                if (offset === undefined) delete novas[k];
                else novas[k] = offset;
                onEstado({ ...estado, abertas: novas });
              }}
            />
          ))}
          {r.conversas.length > quantas && (
            <button type="button" className="btn mx-auto text-xs" onClick={() => onEstado({ ...estado, quantas: quantas + CONVERSAS_POR_VEZ })}>
              Mostrar mais conversas
            </button>
          )}
        </>
      )}
    </>
  );
}

/** O que foi pedido fica na página, para trocar de aba sem perder nem repetir a consulta. */
export type Comparando = {
  a: string;
  b: string;
  pedido: Pedido | null;
  diferenca: FiltroDeDiferenca | null;
  /** Conversas abertas (com a primeira mensagem à vista) e quantas conversas a lista mostra. */
  abertas?: Record<string, number>;
  quantas?: number;
};
export const SEM_COMPARACAO: Comparando = { a: "", b: "", pedido: null, diferenca: null };

export function Mensagens({ casos, estado, onEstado }: { casos: CasoDoCruzamento[]; estado: Comparando; onEstado: (e: Comparando) => void }) {
  const existe = (s: string) => casos.some((c) => c.slug === s);
  const dois = casos.length === 2;
  const a = existe(estado.a) ? estado.a : dois ? casos[0].slug : "";
  const b = existe(estado.b) ? estado.b : dois ? casos[1].slug : "";
  const pedido = estado.pedido && existe(estado.pedido.a) && existe(estado.pedido.b) ? estado.pedido : null;
  const escolher = (rotulo: string, valor: string, outro: string, muda: (s: string) => Partial<Comparando>) => (
    <label className="min-w-0 flex-1 basis-48">
      <span className="label mb-1 block">{rotulo}</span>
      <select className="input w-full text-sm" value={valor} onChange={(e) => onEstado({ ...estado, a, b, ...muda(e.target.value) })}>
        <option value="">Escolha…</option>
        {casos.map((c) => (
          <option key={c.slug} value={c.slug} disabled={c.slug === outro}>
            {c.nome}
          </option>
        ))}
      </select>
    </label>
  );
  return (
    <>
      <form
        className="card flex flex-wrap items-end gap-2 p-3"
        onSubmit={(e) => {
          e.preventDefault();
          if (a && b) onEstado({ a, b, diferenca: null, pedido: { a, b, vez: Date.now() } });
        }}
      >
        {escolher("Primeiro caso", a, b, (s) => ({ a: s }))}
        {escolher("Segundo caso", b, a, (s) => ({ b: s }))}
        <button className="btn btn-primary" disabled={!a || !b || a === b}>
          Comparar mensagens
        </button>
        <p className="w-full text-xs text-muted">Procura as mesmas mensagens do WhatsApp e de e-mail nos dois casos. Cada consulta fica na auditoria deles.</p>
      </form>
      {pedido && <Resultado key={pedido.vez} pedido={pedido} estado={estado} onEstado={onEstado} />}
    </>
  );
}
