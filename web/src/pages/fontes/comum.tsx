import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, Copy, Pencil } from "lucide-react";
import { useState } from "react";
import { api } from "@/api/client";
import type { Fonte } from "@/api/types";
import { useToast } from "@/components/ui";
import { num } from "@/lib/format";

export function Rotulo({ fonte }: { fonte: Fonte }) {
  const [editando, setEditando] = useState(false);
  const [v, setV] = useState(fonte.rotulo ?? "");
  const qc = useQueryClient();
  const salvar = useMutation({
    mutationFn: () => api.patch(`/fontes/${fonte.id}`, { rotulo: v || null }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["fontes"] });
      setEditando(false);
    },
  });
  if (editando)
    return (
      <form
        className="flex gap-1"
        onSubmit={(e) => {
          e.preventDefault();
          salvar.mutate();
        }}
      >
        <input className="input py-1 text-sm" value={v} onChange={(e) => setV(e.target.value)} autoFocus maxLength={120} />
        <button className="btn px-2 py-1">
          <Check className="size-4" />
        </button>
      </form>
    );
  return (
    <button className="group flex items-center gap-1.5 text-left font-semibold" onClick={() => setEditando(true)} title="Renomear">
      {fonte.rotulo || `Fonte #${fonte.id}`}
      <Pencil className="size-3 text-faint opacity-0 transition group-hover:opacity-100" />
    </button>
  );
}

export function CopiarHash({ sha, rotulo }: { sha: string; rotulo: string }) {
  const toast = useToast();
  return (
    <button
      className="mt-1.5 flex items-center gap-1 font-mono text-[0.6875rem] text-faint hover:text-text"
      title={`Copiar SHA-256 do ${rotulo}`}
      onClick={() => navigator.clipboard?.writeText(sha).then(() => toast("SHA-256 copiado."))}
    >
      {rotulo} {sha.slice(0, 16)}… <Copy className="size-3" />
    </button>
  );
}

export function Integridade({ ok, divergem, total, sha, rotulo }: { ok: number; divergem: number; total: number; sha: string | null; rotulo: string }) {
  return (
    <div>
      <div className="label">Integridade (SHA-256)</div>
      <div className="flex flex-wrap gap-1.5 text-sm">
        <span className="chip text-ok">{num(ok)} conferem</span>
        {!!divergem && <span className="chip border-danger/50 text-danger">{num(divergem)} divergem</span>}
        {total - ok - divergem > 0 && <span className="chip">{num(total - ok - divergem)} não conferidos</span>}
      </div>
      {sha && <CopiarHash sha={sha} rotulo={rotulo} />}
    </div>
  );
}
