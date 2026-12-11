import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { ChevronDown, ChevronRight, Folder, HardDrive } from "lucide-react";
import { useState } from "react";
import { api } from "@/api/client";
import type { PastaArquivos, RaizArquivos } from "@/api/types";
import { num, tamanho } from "@/lib/format";

/** As subpastas de uma pasta, só quando o nó abre (``limite=0``: sem arquivos). */
function useSubpastas(raiz: string, caminho: string, ligado: boolean) {
  return useQuery({
    queryKey: ["arquivos", "arvore", raiz, caminho],
    queryFn: () => api.get<PastaArquivos>("/arquivos/pasta", { raiz, caminho: caminho || undefined, limite: 0 }),
    enabled: ligado,
    staleTime: 60_000,
  });
}

function No({
  raiz,
  nome,
  caminho,
  n,
  nivel,
  atual,
  onIr,
}: {
  raiz: string;
  nome: string;
  caminho: string;
  n: number;
  nivel: number;
  atual: string | null;
  onIr: (c: string) => void;
}) {
  const noCaminho = atual !== null && (atual === caminho || atual.startsWith(caminho + "/"));
  const [aberto, setAberto] = useState(noCaminho);
  const filhos = useSubpastas(raiz, caminho, aberto);
  const ativo = atual === caminho;
  return (
    <li>
      <div
        className={clsx("flex items-center gap-1 rounded-lg pr-2 text-sm", ativo ? "bg-accent-soft font-medium" : "hover:bg-surface-3")}
        style={{ paddingLeft: nivel * 12 }}
      >
        <button className="p-1 text-faint" aria-label={aberto ? `Recolher ${nome}` : `Expandir ${nome}`} onClick={() => setAberto((a) => !a)}>
          {aberto ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />}
        </button>
        <button
          className="flex min-w-0 flex-1 items-center gap-1.5 py-1 text-left"
          onClick={() => {
            setAberto(true);
            onIr(caminho);
          }}
        >
          <Folder className="size-4 shrink-0 text-accent" />
          <span className="min-w-0 flex-1 truncate">{nome}</span>
          <span className="font-mono text-xs text-faint">{num(n)}</span>
        </button>
      </div>
      {aberto && filhos.data && filhos.data.pastas.length > 0 && (
        <ul>
          {filhos.data.pastas.map((p) => (
            <No key={p.caminho} raiz={raiz} nome={p.nome} caminho={p.caminho} n={p.n} nivel={nivel + 1} atual={atual} onIr={onIr} />
          ))}
        </ul>
      )}
    </li>
  );
}

/** Árvore: uma raiz por origem e conta; as pastas abrem sob demanda. */
export default function Arvore({
  raizes,
  raiz,
  caminho,
  onIr,
}: {
  raizes: RaizArquivos[];
  raiz: string;
  caminho: string;
  onIr: (raiz: string, caminho: string) => void;
}) {
  return (
    <nav aria-label="Pastas" className="p-2" data-testid="arquivos-arvore">
      <ul className="space-y-1">
        {raizes.map((r) => (
          <RaizNo key={r.id} r={r} atual={r.id === raiz ? caminho : null} onIr={(c) => onIr(r.id, c)} />
        ))}
      </ul>
    </nav>
  );
}

function RaizNo({ r, atual, onIr }: { r: RaizArquivos; atual: string | null; onIr: (caminho: string) => void }) {
  const ativa = atual !== null;
  const [aberto, setAberto] = useState(ativa);
  const filhos = useSubpastas(r.id, "", aberto);
  return (
    <li>
      <div className={clsx("flex items-center gap-1 rounded-lg pr-2 text-sm", atual === "" ? "bg-accent-soft font-medium" : "hover:bg-surface-3")}>
        <button className="p-1 text-faint" aria-label={aberto ? `Recolher ${r.rotulo}` : `Expandir ${r.rotulo}`} onClick={() => setAberto((a) => !a)}>
          {aberto ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />}
        </button>
        <button
          className="flex min-w-0 flex-1 flex-col py-1 text-left"
          title={`${r.rotulo}: ${num(r.n)} arquivos, ${tamanho(r.tamanho)}`}
          onClick={() => {
            setAberto(true);
            onIr("");
          }}
        >
          <span className="flex items-center gap-1.5">
            <HardDrive className="size-4 shrink-0 text-muted" />
            <span className="min-w-0 flex-1 truncate">{r.rotulo}</span>
            <span className="font-mono text-xs text-faint">{num(r.n)}</span>
          </span>
        </button>
      </div>
      {aberto && filhos.data && filhos.data.pastas.length > 0 && (
        <ul>
          {filhos.data.pastas.map((p) => (
            <No key={p.caminho} raiz={r.id} nome={p.nome} caminho={p.caminho} n={p.n} nivel={1} atual={atual} onIr={onIr} />
          ))}
        </ul>
      )}
    </li>
  );
}
