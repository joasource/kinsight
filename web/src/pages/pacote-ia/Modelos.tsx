import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Save, Trash2 } from "lucide-react";
import { useState } from "react";
import { api } from "@/api/client";
import type { ModeloMarkdown } from "@/api/types";
import { useToast } from "@/components/ui";
import { doModelo, type Selecao } from "./tipos";

/** Modelos de seleção salvos no caso: abrir, salvar com um nome e apagar. O destino não faz parte do modelo. */
export function Modelos({ sel, aplicar, podeEditar }: { sel: Selecao; aplicar: (s: Selecao) => void; podeEditar: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const lista = useQuery({ queryKey: ["markdown-modelos"], queryFn: () => api.get<{ itens: ModeloMarkdown[] }>("/markdown/modelos") });
  const [escolhido, setEscolhido] = useState("");
  const [nome, setNome] = useState("");
  const erro = (e: unknown) => toast(e instanceof Error ? e.message : String(e), "erro");
  const salvar = useMutation({
    mutationFn: () => api.put<ModeloMarkdown>(`/markdown/modelos/${encodeURIComponent(nome.trim())}`, sel),
    onSuccess: (m) => {
      void qc.invalidateQueries({ queryKey: ["markdown-modelos"] });
      setEscolhido(m.nome);
      setNome("");
      toast(`Modelo “${m.nome}” salvo.`, "ok");
    },
    onError: erro,
  });
  const apagar = useMutation({
    mutationFn: () => api.delete<{ itens: ModeloMarkdown[] }>(`/markdown/modelos/${encodeURIComponent(escolhido)}`),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["markdown-modelos"] });
      setEscolhido("");
    },
    onError: erro,
  });
  const itens = lista.data?.itens ?? [];
  const atual = itens.find((m) => m.nome === escolhido);
  return (
    <div className="card space-y-2 p-4">
      <div className="text-sm font-medium">Modelos salvos</div>
      <div className="flex flex-wrap items-center gap-2">
        <select className="input min-w-40 flex-1 text-sm" value={escolhido} onChange={(e) => setEscolhido(e.target.value)} aria-label="Modelo salvo">
          <option value="">{itens.length ? "Escolha um modelo…" : "Nenhum modelo salvo"}</option>
          {itens.map((m) => (
            <option key={m.nome} value={m.nome}>
              {m.nome}
            </option>
          ))}
        </select>
        <button type="button" className="btn text-xs" disabled={!atual} onClick={() => atual && aplicar(doModelo(atual.parametros))}>
          Abrir
        </button>
        {podeEditar && (
          <button type="button" className="btn text-xs" disabled={!atual || apagar.isPending} onClick={() => apagar.mutate()} aria-label="Apagar o modelo">
            <Trash2 className="size-3.5" />
          </button>
        )}
      </div>
      {podeEditar && (
        <form
          className="flex flex-wrap items-center gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (nome.trim()) salvar.mutate();
          }}
        >
          <input
            className="input min-w-40 flex-1 text-sm"
            placeholder="Nome para guardar esta seleção"
            maxLength={80}
            value={nome}
            onChange={(e) => setNome(e.target.value)}
            aria-label="Nome do modelo"
          />
          <button type="submit" className="btn text-xs" disabled={!nome.trim() || salvar.isPending}>
            <Save className="size-3.5" /> Salvar seleção
          </button>
        </form>
      )}
      <div className="text-xs text-faint">O modelo fica no caso e vale para todos os analistas dele. Não guarda o destino: cada geração declara o seu.</div>
    </div>
  );
}
