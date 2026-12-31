/** Usar como rótulo, em lote, os nomes que o aparelho dá aos números (agenda, contatos, perfis — UFDR). */

import { invalidarTudo } from "@/lib/invalidar";
import clsx from "clsx";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { BookUser } from "lucide-react";
import { useMemo, useState } from "react";
import { api } from "@/api/client";
import type { Participante } from "@/api/types";
import { Modal, useToast } from "@/components/ui";
import { num, ORIGEM_NOME } from "@/lib/format";

export function UsarNomes({ ps, onFechar }: { ps: Participante[]; onFechar: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const linhas = useMemo(() => ps.filter((p) => p.nome_fonte && p.nome_fonte !== p.rotulo), [ps]);
  const semRotulo = (p: Participante) => !p.rotulo;
  const [marcados, setMarcados] = useState<Set<string>>(() => new Set(linhas.filter(semRotulo).map((p) => p.numero)));
  const [pessoas, setPessoas] = useState(true);
  const [origem, setOrigem] = useState<string>("todas");
  const origens = useMemo(() => [...new Set(linhas.map((p) => p.nome_origem ?? ""))], [linhas]);
  const visiveis = linhas.filter((p) => origem === "todas" || p.nome_origem === origem);
  const alternar = (n: string) =>
    setMarcados((s) => {
      const t = new Set(s);
      if (t.has(n)) t.delete(n);
      else t.add(n);
      return t;
    });
  const m = useMutation({
    mutationFn: () =>
      api.post<{ rotulados: number; pessoas_sugeridas: number; ignorados: string[] }>("/participantes/usar-nomes", { numeros: [...marcados], pessoas }),
    onSuccess: (r) => {
      invalidarTudo(qc);
      toast(
        `${num(r.rotulados)} número(s) rotulado(s)` +
          (pessoas ? `, ${num(r.pessoas_sugeridas)} pessoa(s) sugerida(s) em Pessoas` : "") +
          (r.ignorados.length ? ` · ${r.ignorados.length} ignorado(s)` : "") +
          ".",
      );
      onFechar();
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  return (
    <Modal titulo="Usar os nomes do aparelho como rótulo" onClose={onFechar} largura="max-w-3xl">
      <div className="space-y-3 text-sm">
        <p className="text-muted">
          Nomes que o relatório do aparelho dá a cada número: agenda do telefone, contatos do aplicativo ou o nome que aparece nas mensagens. Nos marcados, o
          nome vira o rótulo (em todas as contas). Linhas que já têm um rótulo seu diferente vêm desmarcadas. Se a análise por IA já rodou, mudar rótulos faz as
          conversas afetadas serem reanalisadas na próxima execução.
        </p>
        {linhas.length === 0 ? (
          <p className="text-faint">Nenhum número pendente.</p>
        ) : (
          <>
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <label className="flex cursor-pointer items-center gap-1.5 font-medium">
                <input
                  type="checkbox"
                  checked={visiveis.length > 0 && visiveis.every((p) => marcados.has(p.numero))}
                  onChange={(e) =>
                    setMarcados((s) => {
                      const t = new Set(s);
                      for (const p of visiveis) {
                        if (e.target.checked) t.add(p.numero);
                        else t.delete(p.numero);
                      }
                      return t;
                    })
                  }
                />
                Todos os visíveis ({visiveis.length})
              </label>
              <select className="input py-1 text-xs" value={origem} onChange={(e) => setOrigem(e.target.value)}>
                <option value="todas">todas as origens</option>
                {origens.map((o) => (
                  <option key={o} value={o}>
                    {ORIGEM_NOME[o] ?? o}
                  </option>
                ))}
              </select>
              <span className="flex-1" />
              <button className="btn px-2 py-1 text-xs" onClick={() => setMarcados(new Set())}>
                Nenhum
              </button>
              <button className="btn px-2 py-1 text-xs" onClick={() => setMarcados(new Set(linhas.filter(semRotulo).map((p) => p.numero)))}>
                Só sem rótulo
              </button>
            </div>
            <div className="max-h-[50vh] overflow-y-auto rounded-lg border border-border">
              <table className="w-full text-xs">
                <thead className="sticky top-0 bg-surface-2 text-left text-faint">
                  <tr className="[&>th]:px-3 [&>th]:py-1.5 [&>th]:font-normal">
                    <th />
                    <th>Número</th>
                    <th>Rótulo atual</th>
                    <th>Nome no aparelho</th>
                    <th>Origem</th>
                  </tr>
                </thead>
                <tbody>
                  {visiveis.map((p) => {
                    const sobrescreve = !!p.rotulo;
                    return (
                      <tr
                        key={p.numero}
                        className="cursor-pointer border-t border-border/60 hover:bg-surface-2/40 [&>td]:px-3 [&>td]:py-1.5"
                        onClick={() => alternar(p.numero)}
                      >
                        <td>
                          <input type="checkbox" checked={marcados.has(p.numero)} onChange={() => alternar(p.numero)} onClick={(e) => e.stopPropagation()} />
                        </td>
                        <td className="whitespace-nowrap font-mono">{p.telefone}</td>
                        <td
                          className={clsx(!p.rotulo && "italic text-faint", sobrescreve && "text-warn")}
                          title={sobrescreve ? "Será substituído pelo nome do aparelho" : undefined}
                        >
                          {p.rotulo || "sem rótulo"}
                        </td>
                        <td
                          className="font-medium"
                          title={p.nome_alternativas.map((a) => `${a.nome} (${ORIGEM_NOME[a.origem] ?? a.origem})`).join("\n") || undefined}
                        >
                          {p.nome_fonte}
                          {!!p.nome_alternativas.length && <span className="ml-1 text-faint">+{p.nome_alternativas.length}</span>}
                        </td>
                        <td className="text-muted">{ORIGEM_NOME[p.nome_origem ?? ""] ?? p.nome_origem}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <label className="flex cursor-pointer items-start gap-2 text-xs">
              <input type="checkbox" className="mt-0.5" checked={pessoas} onChange={(e) => setPessoas(e.target.checked)} />
              <span>
                Sugerir também uma pessoa em Pessoas para cada telefone ainda sem cadastro (fica como <b>sugestão</b>, para você confirmar ou rejeitar).
              </span>
            </label>
          </>
        )}
        <div className="flex justify-end gap-2">
          <button className="btn" onClick={onFechar}>
            Cancelar
          </button>
          <button className="btn btn-primary" disabled={!marcados.size || m.isPending} onClick={() => m.mutate()}>
            <BookUser className="size-4" /> {m.isPending ? "Aplicando…" : `Aplicar em ${num(marcados.size)} número(s)`}
          </button>
        </div>
      </div>
    </Modal>
  );
}
