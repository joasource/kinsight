import clsx from "clsx";
import { Archive, ChevronDown, ChevronRight, Inbox, Mail, Paperclip, Send, Tag, Trash2, TriangleAlert } from "lucide-react";
import { useState } from "react";
import type { CaixasEmail } from "@/api/types";
import { num } from "@/lib/format";

/** O que a caixa escolhida filtra: ``pasta:entrada``, ``rotulo:x``, ``categoria:x`` ou ``marcador:x``; vazio = tudo. */
export type Caixa = string;

export function caixaParaFiltro(caixa: Caixa): Record<string, string> {
  const i = caixa.indexOf(":");
  return i < 0 ? {} : { [caixa.slice(0, i)]: caixa.slice(i + 1) };
}

type Item = { nome: string; n: number; cor?: string };
type No = { nome: string; rotulo: string; nivel: number; item?: Item; filhos: boolean };

/** Hierarquia só na exibição: "Financeiro/PIX" fica sob "Financeiro" (agrupador, mesmo sem itens próprios); o filtro usa o nome inteiro. */
export function arvore(itens: Item[]): No[] {
  const porNome = new Map(itens.map((i) => [i.nome, i]));
  const todos = new Set<string>();
  for (const i of itens) {
    const p = i.nome.split("/");
    for (let k = 1; k <= p.length; k++) todos.add(p.slice(0, k).join("/"));
  }
  return [...todos]
    .sort((a, b) => a.localeCompare(b, "pt-BR"))
    .map((nome) => ({
      nome,
      rotulo: nome.slice(nome.lastIndexOf("/") + 1),
      nivel: nome.split("/").length - 1,
      item: porNome.get(nome),
      filhos: [...todos].some((t) => t.startsWith(nome + "/")),
    }));
}

const ICONES: Record<string, typeof Mail> = { entrada: Inbox, enviados: Send, lixeira: Trash2, spam: TriangleAlert, apagados: Trash2 };

function Linha({
  ativo,
  onClick,
  icone: Icone,
  nome,
  n,
  cor,
  cinza,
  nivel = 0,
  alternar,
  aberto = true,
}: {
  ativo: boolean;
  onClick: () => void;
  icone?: typeof Mail;
  nome: string;
  n?: number;
  cor?: string;
  cinza?: boolean;
  nivel?: number;
  /** Só nos nós com filhos da hierarquia: recolhe/expande. */
  alternar?: () => void;
  aberto?: boolean;
}) {
  return (
    <div className="flex items-center" style={{ paddingLeft: `${nivel * 0.875}rem` }}>
      {alternar ? (
        <button
          type="button"
          aria-label={aberto ? `Recolher ${nome}` : `Expandir ${nome}`}
          className="rounded p-0.5 text-faint hover:bg-surface-3"
          onClick={alternar}
        >
          {aberto ? <ChevronDown className="size-3" /> : <ChevronRight className="size-3" />}
        </button>
      ) : (
        <span className={clsx("w-4 shrink-0", nivel === 0 && "w-2")} />
      )}
      <button
        type="button"
        onClick={onClick}
        aria-current={ativo ? "true" : undefined}
        className={clsx(
          "flex min-w-0 flex-1 items-center gap-2 rounded-r-full py-1.5 pl-2 pr-3 text-left text-sm transition",
          ativo ? "bg-accent-soft font-semibold text-accent" : "text-muted hover:bg-surface-3 hover:text-text",
        )}
      >
        {cor ? (
          <span className="size-3 shrink-0 rounded-full" style={{ background: cor }} />
        ) : Icone ? (
          <Icone className="size-4 shrink-0" />
        ) : (
          <Tag className={clsx("size-4 shrink-0", !cinza && "opacity-0")} />
        )}
        <span className="min-w-0 flex-1 truncate">{nome}</span>
        {n != null && <span className="font-mono text-xs tabular-nums text-faint">{num(n)}</span>}
      </button>
    </div>
  );
}

/** Lista hierárquica (rótulos e marcadores): nós recolhíveis; um pai sem itens próprios é só agrupador (sem filtro, sem contagem). */
function Arvore({
  itens,
  chave,
  caixa,
  onCaixa,
  cinza,
}: {
  itens: Item[];
  chave: "rotulo" | "marcador";
  caixa: Caixa;
  onCaixa: (c: Caixa) => void;
  cinza?: boolean;
}) {
  const [fechados, setFechados] = useState<Set<string>>(new Set());
  const alternar = (nome: string) =>
    setFechados((f) => {
      const n = new Set(f);
      if (n.has(nome)) n.delete(nome);
      else n.add(nome);
      return n;
    });
  return (
    <>
      {arvore(itens)
        .filter((no) => ![...fechados].some((f) => no.nome.startsWith(f + "/")))
        .map((no) => (
          <Linha
            key={no.nome}
            ativo={!!no.item && caixa === `${chave}:${no.nome}`}
            onClick={() => (no.item ? onCaixa(`${chave}:${no.nome}`) : alternar(no.nome))}
            nome={no.rotulo}
            n={no.item?.n}
            cor={no.item?.cor}
            cinza={cinza}
            nivel={no.nivel}
            alternar={no.filhos ? () => alternar(no.nome) : undefined}
            aberto={!fechados.has(no.nome)}
          />
        ))}
    </>
  );
}

function Grupo({ titulo, children }: { titulo: string; children: React.ReactNode }) {
  return (
    <div className="mt-3">
      <div className="px-2.5 pb-1 text-[0.6875rem] font-semibold uppercase tracking-wide text-faint">{titulo}</div>
      {children}
    </div>
  );
}

/** Caixas da origem (pastas, categorias do Gmail, rótulos) e marcadores do analista, com contagem. */
export default function Caixas({
  dados,
  caixa,
  onCaixa,
  conta,
  onConta,
  onMontar,
  onAnexos,
}: {
  dados: CaixasEmail | undefined;
  caixa: Caixa;
  onCaixa: (c: Caixa) => void;
  conta: string;
  onConta: (c: string) => void;
  onMontar?: () => void;
  onAnexos?: () => void;
}) {
  if (!dados) return null;
  return (
    <nav className="flex flex-col py-2 pr-2" aria-label="Caixas de e-mail">
      {onMontar && (
        <button
          className={clsx("btn mb-3 ml-2 justify-start rounded-2xl px-4 py-3 text-sm", dados.sem_cabecalhos > 0 && "btn-primary")}
          onClick={onMontar}
          title="Lê o original de cada e-mail para completar o Cco e o fio pelos cabeçalhos"
        >
          <Mail className="size-4" /> Montar fios dos e-mails
        </button>
      )}
      {onAnexos && (
        <button
          className="btn mb-3 ml-2 justify-start rounded-2xl px-4 py-2 text-xs"
          onClick={onAnexos}
          title="Confere o original de cada e-mail do Google e da Apple e acrescenta os anexos que não tinham sido listados"
        >
          <Paperclip className="size-4" /> Buscar anexos que faltam
        </button>
      )}
      {dados.contas.length > 1 && (
        <select className="input mb-2 ml-2 w-[calc(100%-0.5rem)] text-xs" value={conta} onChange={(e) => onConta(e.target.value)} aria-label="Conta de e-mail">
          <option value="">Todas as contas ({num(dados.contas.reduce((s, c) => s + c.n, 0))})</option>
          {dados.contas.map((c) => (
            <option key={c.id} value={c.id}>
              {c.email ?? c.rotulo ?? c.numero} ({num(c.n)})
            </option>
          ))}
        </select>
      )}
      <Linha ativo={caixa === ""} onClick={() => onCaixa("")} icone={Mail} nome="Todos os e-mails" n={dados.total} />
      {dados.pastas.map((p) => (
        <Linha
          key={p.chave}
          ativo={caixa === `pasta:${p.chave}`}
          onClick={() => onCaixa(`pasta:${p.chave}`)}
          icone={ICONES[p.chave] ?? Archive}
          nome={p.nome}
          n={p.n}
        />
      ))}
      {dados.categorias.length > 0 && (
        <Grupo titulo="Categorias">
          {dados.categorias.map((c) => (
            <Linha key={c.nome} ativo={caixa === `categoria:${c.nome}`} onClick={() => onCaixa(`categoria:${c.nome}`)} nome={c.nome} n={c.n} />
          ))}
        </Grupo>
      )}
      {dados.rotulos.length > 0 && (
        <Grupo titulo="Rótulos da origem">
          <Arvore itens={dados.rotulos} chave="rotulo" caixa={caixa} onCaixa={onCaixa} cinza />
        </Grupo>
      )}
      {dados.marcadores.length > 0 && (
        <Grupo titulo="Marcadores">
          <Arvore itens={dados.marcadores} chave="marcador" caixa={caixa} onCaixa={onCaixa} />
        </Grupo>
      )}
      {dados.sem_cabecalhos > 0 && (
        <p className="mt-4 rounded-lg border border-border bg-surface-2 p-2 text-xs text-muted" data-testid="aviso-sem-cabecalhos">
          {num(dados.sem_cabecalhos)} e-mails ainda sem o Cco e o fio pelos cabeçalhos. Use “Montar fios dos e-mails”, no alto desta coluna, para completar.
        </p>
      )}
    </nav>
  );
}
