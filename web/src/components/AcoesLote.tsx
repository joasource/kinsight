import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CircleCheck, Cog, Minus, Plus, Tag } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "@/api/client";
import { useAplicarMarcadores } from "@/components/Marcadores";
import { ProcessarLote } from "@/components/Processar";
import { useToast } from "@/components/ui";
import { num, RELEVANCIA } from "@/lib/format";
import { useMarcadores } from "@/lib/marcadores";

/** Ações sobre os itens selecionados numa lista (Explorador e Análise): relevância, verificar, marcadores, processar. */
export function AcoesLote({ ids, onLimpar }: { ids: number[]; onLimpar: () => void }) {
  const [processar, setProcessar] = useState(false);
  const revisar = useRevisarLote(onLimpar);
  const lote = { mutate: (body: Omit<Revisao, "ids">) => revisar.mutate({ ids, ...body }) };
  return (
    <div className="fade-in flex flex-wrap items-center gap-1.5">
      <span className="chip border-accent text-accent">{num(ids.length)} selecionados</span>
      {RELEVANCIA.map((r, i) => (
        <button key={r} className="btn px-2 py-1 text-xs" onClick={() => lote.mutate({ relevancia: i })}>
          <span className="size-2 rounded-full" style={{ background: `var(--rel-${i})` }} /> {r}
        </button>
      ))}
      <button className="btn px-2 py-1 text-xs" onClick={() => lote.mutate({ verificado: true })}>
        <CircleCheck className="size-3.5" /> Verificar
      </button>
      <MenuMarcadores ids={ids} />
      <button className="btn px-2 py-1 text-xs" onClick={() => setProcessar(true)}>
        <Cog className="size-3.5" /> Processar
      </button>
      <button className="btn btn-ghost px-2 py-1 text-xs" onClick={onLimpar}>
        Limpar seleção
      </button>
      {processar && <ProcessarLote ids={ids} onClose={() => setProcessar(false)} />}
    </div>
  );
}

type Revisao = { ids: number[]; relevancia?: number | null; verificado?: boolean };

/** Relevância e verificação de vários itens (POST /audios/lote); relevancia null tira a relevância. */
export function useRevisarLote(aoTerminar?: () => void) {
  const toast = useToast();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Revisao) => api.post<{ n: number }>("/audios/lote", body),
    onSuccess: (r) => {
      toast(r.n === 1 ? "1 item atualizado." : `${num(r.n)} itens atualizados.`);
      for (const k of ["audios", "audio", "meta"]) qc.invalidateQueries({ queryKey: [k] });
      aoTerminar?.();
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
}

/** Pôr ou tirar um marcador dos selecionados (ou criar um novo já pondo). Com aviso e Desfazer. */
export function MenuMarcadores({
  ids,
  desligado,
  dica,
  compacto,
  cor,
}: {
  ids: number[];
  desligado?: boolean;
  dica?: string;
  /** Só o ícone (linhas de lista); o menu é o mesmo. */
  compacto?: boolean;
  /** Cor do ícone (o do marcador já posto, nas linhas de lista). */
  cor?: string;
}) {
  const [aberto, setAberto] = useState(false);
  const [novo, setNovo] = useState("");
  const m = useMarcadores();
  const { aplicar, pendente } = useAplicarMarcadores();
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!aberto) return;
    const fora = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setAberto(false);
    document.addEventListener("mousedown", fora);
    return () => document.removeEventListener("mousedown", fora);
  }, [aberto]);
  return (
    <div ref={ref} className="relative">
      <button
        className={compacto ? "btn btn-ghost p-1" : "btn px-2 py-1 text-xs"}
        onClick={(e) => {
          e.stopPropagation();
          setAberto((a) => !a);
        }}
        aria-expanded={aberto}
        aria-label={compacto ? "Marcadores" : undefined}
        disabled={desligado}
        title={dica}
      >
        <Tag className="size-3.5" style={cor ? { color: cor, fill: cor } : undefined} /> {!compacto && "Marcador"}
      </button>
      {aberto && !desligado && (
        <div className="fade-in absolute left-0 top-full z-30 mt-1 w-64 rounded-xl border border-border bg-surface p-1.5 shadow-xl">
          <ul className="max-h-64 overflow-y-auto">
            {m.lista.length === 0 && <li className="px-2 py-2 text-xs text-faint">Nenhum marcador ainda. Crie um abaixo.</li>}
            {m.lista.map((x) => (
              <li key={x.nome} className="flex items-center gap-1 rounded-lg px-1.5 py-0.5 text-sm hover:bg-surface-2" title={x.comentario ?? undefined}>
                <span className="size-3 shrink-0 rounded-[4px]" style={{ background: x.cor }} />
                <span className="min-w-0 flex-1 truncate">{x.nome}</span>
                <button
                  className="btn btn-ghost p-1"
                  disabled={pendente}
                  onClick={() => aplicar(ids, [x.nome])}
                  title={`Pôr “${x.nome}” nos ${num(ids.length)} selecionados`}
                  aria-label={`Pôr ${x.nome}`}
                >
                  <Plus className="size-3.5" />
                </button>
                <button
                  className="btn btn-ghost p-1"
                  disabled={pendente}
                  onClick={() => aplicar(ids, [x.nome], true)}
                  title={`Tirar “${x.nome}” dos ${num(ids.length)} selecionados`}
                  aria-label={`Tirar ${x.nome}`}
                >
                  <Minus className="size-3.5" />
                </button>
              </li>
            ))}
          </ul>
          <form
            className="mt-1 flex gap-1 border-t border-border pt-1.5"
            onSubmit={(e) => {
              e.preventDefault();
              if (!novo.trim()) return;
              aplicar(ids, [novo.trim()]);
              setNovo("");
            }}
          >
            <input
              className="input min-w-0 flex-1 py-1 text-xs"
              placeholder="Novo marcador"
              maxLength={60}
              value={novo}
              onChange={(e) => setNovo(e.target.value)}
              aria-label="Novo marcador"
            />
            <button type="submit" className="btn btn-primary px-2 py-1 text-xs" disabled={!novo.trim() || pendente}>
              Pôr
            </button>
          </form>
        </div>
      )}
    </div>
  );
}
