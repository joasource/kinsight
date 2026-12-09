import { useMutation, useQuery } from "@tanstack/react-query";
import { Check, UserPlus } from "lucide-react";
import { useState } from "react";
import { api } from "@/api/client";
import type { NaoIdentificado } from "@/api/types";
import { Carregando, Erro, Segmentado, useToast, Vazio } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { num } from "@/lib/format";
import { NovaEntidade } from "./Cadastro";
import { SeletorEntidade, useInvalidar } from "./comum";

export function AbaNaoIdentificados({ onAudio, onPerfil }: { onAudio: (id: number) => void; onPerfil: (id: number) => void }) {
  const { podeEditar } = useAuth();
  const toast = useToast();
  const invalidar = useInvalidar();
  const [tipo, setTipo] = useState<"pessoa" | "empresa" | "veiculo" | "local">("pessoa");
  const { data, isLoading, error } = useQuery({
    queryKey: ["nao-identificados", tipo],
    queryFn: () => api.get<{ itens: NaoIdentificado[] }>("/entidades/nao-identificados", { tipo }),
  });
  const [escolha, setEscolha] = useState<Record<string, number | null>>({});
  const [todas, setTodas] = useState<Record<string, boolean>>({});
  const [novo, setNovo] = useState<NaoIdentificado | null>(null);
  const ligar = useMutation({
    mutationFn: ({ n, entidade, global }: { n: NaoIdentificado; entidade: number; global: boolean }) =>
      api.post(`/entidades/${entidade}/resolucoes`, { mencao_tipo: n.tipo, mencao_valor: n.valor, conversa_id: global ? 0 : n.conversa_id }),
    onSuccess: () => {
      toast("Identificação registrada.");
      invalidar();
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  const chave = (n: NaoIdentificado) => `${n.tipo}|${n.norm}|${n.conversa_id}`;

  return (
    <div className="mx-auto max-w-4xl p-6">
      <div className="mb-3 flex items-center justify-between gap-3">
        <p className="text-sm text-muted">Nomes citados pela IA, por conversa, que ninguém identificou ainda (nem sugestão pendente).</p>
        <Segmentado
          valor={tipo}
          onChange={setTipo}
          opcoes={[
            { valor: "pessoa", rotulo: "Pessoas" },
            { valor: "empresa", rotulo: "Empresas" },
            { valor: "veiculo", rotulo: "Veículos" },
            { valor: "local", rotulo: "Locais" },
          ]}
        />
      </div>
      {isLoading ? (
        <Carregando />
      ) : error ? (
        <Erro erro={error} />
      ) : !data?.itens.length ? (
        <Vazio titulo="Nada pendente" />
      ) : (
        <div className="space-y-1.5">
          {data.itens.map((n) => {
            const k = chave(n);
            return (
              <div key={k} className="card flex items-center gap-3 px-4 py-2.5">
                <div className="min-w-0 flex-1">
                  <div className="text-sm">
                    <b>“{n.valor}”</b> <span className="text-faint">na conversa {n.conversa ?? "—"}</span>
                  </div>
                  <div className="mt-0.5 flex flex-wrap gap-1 text-[0.6875rem] text-faint">
                    {num(n.n)} citações em
                    {n.audios.slice(0, 6).map((a) => (
                      <button key={a} className="text-accent hover:underline" onClick={() => onAudio(a)}>
                        #{a}
                      </button>
                    ))}
                    {n.audios.length > 6 && "…"}
                  </div>
                </div>
                {podeEditar && (
                  <div className="flex w-[26rem] shrink-0 items-center gap-1.5">
                    <div className="flex-1">
                      <SeletorEntidade valor={escolha[k] ?? null} onChange={(v) => setEscolha((o) => ({ ...o, [k]: v }))} placeholder="É…" />
                    </div>
                    <label className="flex items-center gap-1 text-[0.6875rem] text-faint" title="Vale para esse nome em todas as conversas">
                      <input type="checkbox" checked={!!todas[k]} onChange={(e) => setTodas((o) => ({ ...o, [k]: e.target.checked }))} />
                      todas
                    </label>
                    <button
                      className="btn px-2 py-1 text-xs"
                      disabled={escolha[k] == null}
                      onClick={() => ligar.mutate({ n, entidade: escolha[k]!, global: !!todas[k] })}
                    >
                      <Check className="size-3.5" />
                    </button>
                    <button className="btn px-2 py-1 text-xs" title="Cadastrar como pessoa nova" onClick={() => setNovo(n)}>
                      <UserPlus className="size-3.5" />
                    </button>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
      {novo && (
        <NovaEntidade
          onClose={() => setNovo(null)}
          inicial={{ nome: novo.valor, tipo: tipo === "pessoa" ? "pessoa" : tipo }}
          aoCriar={(id) => {
            ligar.mutate({ n: novo, entidade: id, global: false });
            onPerfil(id);
          }}
        />
      )}
    </div>
  );
}
