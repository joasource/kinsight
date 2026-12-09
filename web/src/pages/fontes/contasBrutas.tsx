import { useMutation, useQuery } from "@tanstack/react-query";
import { PackageOpen } from "lucide-react";
import { useState } from "react";
import { api, previaDe } from "@/api/client";
import type { Fonte } from "@/api/types";
import { CampoCaminho } from "@/components/Caminho";
import { Erro, Modal } from "@/components/ui";
import { num, tamanho } from "@/lib/format";
import { useIniciar } from "./janelas";

/** Um zip por conta escolhida (Google ou Apple), só com os arquivos dela, copiados byte a byte (a entrega vem com várias contas juntas). */
export function ContasBrutas({ fonte, onClose }: { fonte: Fonte; onClose: () => void }) {
  const { data } = useQuery({ queryKey: ["fontes"], queryFn: () => api.get<Fonte[]>("/fontes") });
  const contas = (data ?? [fonte]).filter((f) => f.tipo === "google_telematico" || f.tipo === "apple_telematico");
  const [marcadas, setMarcadas] = useState<number[]>([fonte.id]);
  const [destino, setDestino] = useState("");
  const parametros = { fontes: [...marcadas].sort((a, b) => a - b), destino: destino || null };
  const previa = useMutation({ mutationFn: () => previaDe("exportar_contas_brutas", parametros) });
  const iniciar = useIniciar();
  const r = previa.data;
  return (
    <Modal titulo="Exportar conteúdo bruto das contas" onClose={onClose}>
      <div className="mb-3 text-sm text-muted">
        Grava um zip por conta marcada, só com os arquivos dela, sem alterar nada, e um manifesto com os hashes. Os zips originais não são tocados.
      </div>
      <div className="max-h-56 space-y-1.5 overflow-y-auto">
        {contas.map((f) => (
          <label key={f.id} className="flex cursor-pointer items-start gap-2 text-sm">
            <input
              type="checkbox"
              className="mt-0.5 size-4 accent-[var(--accent)]"
              checked={marcadas.includes(f.id)}
              onChange={(e) => {
                setMarcadas((m) => (e.target.checked ? [...m, f.id] : m.filter((i) => i !== f.id)));
                previa.reset();
              }}
            />
            <span className="min-w-0 break-all">{f.rotulo || `Fonte #${f.id}`}</span>
          </label>
        ))}
      </div>
      <div className="mt-3">
        <CampoCaminho
          modo="diretorio"
          valor={destino}
          onChange={(v) => {
            setDestino(v);
            previa.reset();
          }}
          titulo="Pasta de destino (em branco: a pasta de saída do caso)"
          placeholder="/caminho/de/destino"
        />
        <div className="mt-1 text-xs text-muted">A pasta precisa estar visível para o servidor (no Docker, montada no contêiner).</div>
      </div>
      {previa.error && <Erro erro={previa.error} />}
      {r && (
        <div className="mt-3 space-y-1 text-sm">
          {r.contas.map((c) => (
            <div key={c.chave} className="break-all">
              {c.email}: {num(c.arquivos)} arquivos · {tamanho(c.bytes)} · de {num(c.zips_externos)} zips
            </div>
          ))}
          <div className="text-xs break-all text-muted">
            Total {tamanho(r.bytes)} em {r.destino} · livre no disco: {tamanho(r.livre)}
          </div>
          {r.bytes > r.livre && <div className="text-xs text-danger">Pode faltar espaço no destino.</div>}
        </div>
      )}
      <div className="mt-5 flex justify-end gap-2">
        <button className="btn" onClick={onClose}>
          Cancelar
        </button>
        <button className="btn" disabled={!marcadas.length || previa.isPending} onClick={() => previa.mutate()}>
          Conferir
        </button>
        <button
          className="btn btn-primary"
          disabled={!r || iniciar.isPending}
          onClick={() => iniciar.mutate({ operacao: "exportar_contas_brutas", parametros })}
        >
          <PackageOpen className="size-4" /> Exportar
        </button>
      </div>
    </Modal>
  );
}
