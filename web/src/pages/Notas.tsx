import { ApiError } from "@/api/client";
import clsx from "clsx";
import { ChevronLeft, Paperclip, Search, X } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import AudioDrawer from "@/components/AudioDrawer";
import { MenuMarcadores } from "@/components/AcoesLote";
import { ChipsMarcadores, useAplicarMarcadores } from "@/components/Marcadores";
import { Carregando, Erro, RelBadge, Vazio } from "@/components/ui";
import { SeloOrigem } from "@/pages/emails/Lista";
import { usePC } from "@/lib/celular";
import { dataCurta, num } from "@/lib/format";
import { useToqueLongo } from "@/lib/toque";
import { emPacote } from "@/lib/pacote";
import Nota from "./notas/Nota";
import { useNotas } from "./notas/useNotas";

type Resumo = NonNullable<ReturnType<typeof useNotas>["itens"]>[number];

function Linha({
  n,
  ativa,
  marcada,
  onClique,
  onSegurar,
}: {
  n: Resumo;
  ativa: boolean;
  marcada: boolean;
  onClique: (e: React.MouseEvent) => void;
  onSegurar?: () => void;
}) {
  const toque = useToqueLongo(() => onSegurar?.());
  return (
    <div
      {...(onSegurar ? toque : {})}
      role="option"
      aria-selected={ativa}
      data-nota={n.id}
      data-marcada={marcada}
      onClick={onClique}
      className={clsx(
        "cursor-pointer border-b border-border/50 px-3 py-2 text-left",
        marcada ? "bg-accent/15" : ativa ? "bg-accent-soft" : "hover:bg-surface-3",
      )}
    >
      <div className="flex items-center gap-1.5">
        <span className="min-w-0 flex-1 truncate text-sm font-medium">{n.titulo}</span>
        {n.n_anexos > 0 && (
          <span className="flex shrink-0 items-center gap-0.5 text-xs text-faint" title={`${n.n_anexos} anexo(s)`}>
            <Paperclip className="size-3" />
            {n.n_anexos}
          </span>
        )}
      </div>
      {n.trecho && <div className="truncate text-xs text-muted">{n.trecho}</div>}
      <div className="flex items-center gap-1 overflow-hidden whitespace-nowrap text-xs text-faint">
        <span>{n.ts_utc ? dataCurta(n.ts_utc) : "sem data"}</span>
        {n.apagada && <SeloOrigem tom="perigo">apagada</SeloOrigem>}
        <RelBadge n={n.relevancia ?? n.relevancia_ia} compacto />
        <ChipsMarcadores nomes={n.marcadores} />
      </div>
    </div>
  );
}

/** Notas do iCloud do caso: lista à esquerda (busca no título e no texto, filtro por conta) e a nota inteira à direita. É só uma
 *  forma de ver: a nota continua sendo um item do caso (marcadores, Análise, relatório). Celular: a lista e, tocando, a nota. */
export default function Notas() {
  const pc = usePC();
  const { podeEditar, ir, conta, q, item, texto, setTexto, contas, local, lista, itens, total, nota, sel, setSel, alvo, alternar } = useNotas();
  const { aplicar } = useAplicarMarcadores();
  const [info, setInfo] = useState(false);
  const cs = contas.data?.contas ?? [];
  const vazio = contas.isSuccess && cs.length === 0;
  const clique = (n: Resumo, e: React.MouseEvent) => {
    if ((e.ctrlKey || e.metaKey || (!pc && sel.size > 0)) && podeEditar) alternar(n.id);
    else ir({ item: String(n.id) });
  };
  const painelLista = (
    <div className={clsx("flex min-h-0 flex-col", pc ? "w-96 shrink-0 border-r border-border" : "min-w-0 flex-1")}>
      <div className="space-y-2 border-b border-border p-3">
        <div className="relative">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-faint" />
          <input
            className="input w-full pl-9"
            placeholder="Buscar no título e no texto…"
            aria-label="Buscar notas"
            value={texto}
            onChange={(e) => setTexto(e.target.value)}
          />
        </div>
        <div className="flex items-center gap-2">
          {cs.length > 1 && (
            <select
              className="input w-auto min-w-0 flex-1"
              aria-label="Conta"
              value={conta}
              onChange={(e) => ir({ conta: e.target.value || null, item: null }, true)}
            >
              <option value="">Todas as contas</option>
              {cs.map((c) => (
                <option key={c.id ?? "sem"} value={c.id ?? ""}>
                  {c.rotulo} ({num(c.n)})
                </option>
              ))}
            </select>
          )}
          {sel.size > 0 && (
            <span className="flex items-center gap-1.5 text-xs">
              <span className="chip border-accent text-accent">
                {num(sel.size)} {sel.size === 1 ? "selecionada" : "selecionadas"}
                <button className="ml-1 opacity-70 hover:opacity-100" onClick={() => setSel(new Set())} aria-label="Limpar a seleção" title="Limpar a seleção">
                  <X className="size-3" />
                </button>
              </span>
              <MenuMarcadores ids={alvo} dica="Põe ou tira marcadores das notas selecionadas" />
            </span>
          )}
          <span className="ml-auto shrink-0 text-xs text-muted" data-testid="notas-contagem">
            {num(total)} {total === 1 ? "nota" : "notas"}
          </span>
        </div>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto" role="listbox" aria-label="Notas">
        {lista.isLoading ? (
          <Carregando />
        ) : (lista.isError || contas.isError) && !itens.length ? (
          <Erro erro={lista.error ?? contas.error} />
        ) : itens.length === 0 ? (
          <Vazio titulo="Nenhuma nota com esse filtro">Tire a busca ou troque a conta.</Vazio>
        ) : (
          <>
            {itens.map((n) => (
              <Linha
                key={n.id}
                n={n}
                ativa={n.id === item}
                marcada={sel.has(n.id)}
                onClique={(e) => clique(n, e)}
                onSegurar={podeEditar ? () => setSel((x) => (x.has(n.id) ? x : new Set(x).add(n.id))) : undefined}
              />
            ))}
            {lista.hasNextPage && (
              <button className="btn m-2 w-[calc(100%-1rem)]" onClick={() => void lista.fetchNextPage()} disabled={lista.isFetchingNextPage}>
                {lista.isFetchingNextPage ? "Carregando…" : "Mostrar mais notas"}
              </button>
            )}
          </>
        )}
      </div>
      <p className="border-t border-border px-3 py-1 text-xs text-faint">
        Teclas {emPacote() ? "4 a 9" : "1 a 0"} marcam a nota aberta ou as selecionadas.{" "}
        <Link className="text-accent hover:underline" to="/personalizar">
          Atalhos
        </Link>
      </p>
    </div>
  );
  const painelNota =
    item == null ? (
      pc ? (
        <div className="flex min-w-0 flex-1 items-center justify-center text-sm text-faint">Escolha uma nota na lista.</div>
      ) : null
    ) : (
      <div className="flex min-w-0 flex-1 flex-col">
        {!pc && (
          <div className="border-b border-border px-3 py-2">
            <button className="flex items-center gap-0.5 text-sm font-medium text-accent" onClick={() => ir({ item: null })}>
              <ChevronLeft className="size-5" /> Notas
            </button>
          </div>
        )}
        {nota.isLoading ? (
          <Carregando />
        ) : nota.isError && !(nota.error instanceof ApiError && nota.error.status === 404) ? (
          <Erro erro={nota.error} />
        ) : !nota.data ? (
          <Vazio titulo="Nota não encontrada">
            Ela pode ter saído do recorte (fonte deixada fora do caso).{" "}
            <Link className="text-accent hover:underline" to="/notas">
              Voltar às notas
            </Link>
          </Vazio>
        ) : (
          <Nota n={nota.data} podeEditar={podeEditar} onTirar={(nome) => aplicar([nota.data.id], [nome], true)} onInfo={() => setInfo(true)} />
        )}
      </div>
    );
  return (
    <div className="flex h-full" data-testid={pc ? "notas-pc" : "notas-celular"}>
      {vazio && !local.isLoading && !q ? (
        <div className="flex-1">
          <Vazio titulo="Este caso não tem notas">Entram pela importação do retorno da Apple (Notas do iCloud).</Vazio>
        </div>
      ) : pc ? (
        <>
          {painelLista}
          {painelNota}
        </>
      ) : item == null ? (
        painelLista
      ) : (
        painelNota
      )}
      {info && item != null && <AudioDrawer id={item} onClose={() => setInfo(false)} onSelect={() => undefined} />}
    </div>
  );
}
