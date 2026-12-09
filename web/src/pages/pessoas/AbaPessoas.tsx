import clsx from "clsx";
import { Search } from "lucide-react";
import { useEffect, useState } from "react";
import { Carregando, Erro, Vazio } from "@/components/ui";
import { num } from "@/lib/format";
import { useDetalheCelular, VoltarCelular } from "@/lib/celular";
import { Perfil } from "./Perfil";
import { AlvoChip, TIPOS, useEntidades } from "./comum";

export function AbaPessoas({
  sel,
  setSel,
  onAudio,
}: {
  sel: number | null;
  setSel: (id: number) => void;
  onAudio: (id: number, conversa?: number | null) => void;
}) {
  const [busca, setBusca] = useState("");
  const [q, setQ] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setQ(busca), 300);
    return () => clearTimeout(t);
  }, [busca]);
  const { data, isLoading, error } = useEntidades(q);
  const cel = useDetalheCelular();
  useEffect(() => {
    if (sel == null && data?.itens.length) setSel(data.itens[0].id);
  }, [data, sel, setSel]);
  return (
    <div className="k-md flex min-h-0 flex-1" data-detalhe={cel.detalhe}>
      <div className="k-md-lista flex w-80 shrink-0 flex-col border-r border-border">
        <div className="relative p-3">
          <Search className="pointer-events-none absolute left-6 top-1/2 size-4 -translate-y-1/2 text-faint" />
          <input className="input w-full pl-9" placeholder="Nome, apelido ou telefone" value={busca} onChange={(e) => setBusca(e.target.value)} />
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto">
          {isLoading ? (
            <Carregando />
          ) : error ? (
            <div className="p-3">
              <Erro erro={error} />
            </div>
          ) : !data?.itens.length ? (
            <Vazio titulo="Ninguém cadastrado ainda">Use “Buscar sugestões” ou “Cadastrar”.</Vazio>
          ) : (
            data.itens.map((e) => (
              <button
                key={e.id}
                onClick={() => {
                  setSel(e.id);
                  cel.abrir();
                }}
                className={clsx(
                  "block w-full border-b border-border/60 px-4 py-2.5 text-left transition",
                  e.id === sel ? "bg-accent-soft" : "hover:bg-surface-2/60",
                )}
              >
                <div className="flex items-center gap-1.5">
                  <span className="truncate text-sm font-medium">{e.nome}</span>
                  {e.alvo && <AlvoChip />}
                </div>
                <div className="truncate text-xs text-faint">{[TIPOS[e.tipo], e.apelidos, e.telefones[0]].filter(Boolean).join(" · ")}</div>
                <div className="mt-0.5 text-[0.6875rem] text-faint">
                  {num(e.n_citacoes)} citações · {num(e.n_conversas)} conversas
                  {e.n_sugestoes > 0 && <span className="text-warn"> · {e.n_sugestoes} a revisar</span>}
                </div>
              </button>
            ))
          )}
        </div>
      </div>
      <div className="k-md-detalhe min-w-0 flex-1 overflow-y-auto">
        <div className="k-voltar-faixa hidden">
          <VoltarCelular rotulo="Pessoas" onClick={cel.voltar} />
        </div>
        {sel != null ? <Perfil id={sel} onAudio={onAudio} onSel={setSel} /> : <Vazio titulo="Escolha alguém na lista" />}
      </div>
    </div>
  );
}
