import clsx from "clsx";
import { useMutation } from "@tanstack/react-query";
import { Check } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import { api } from "@/api/client";
import type { Sugestoes } from "@/api/types";
import { Modal, useToast } from "@/components/ui";
import { num } from "@/lib/format";
import { CONFIANCA, ORIGEM, TIPOS_ID, useInvalidar } from "./comum";

type ObjetoSugestao = "entidade" | "id" | "resolucao";

/** Uma linha da janela "Aplicar sugestões": qualquer sugestão pendente, com o critério de confiável. */
interface LinhaLote {
  chave: string;
  objeto: ObjetoSugestao;
  id: number;
  grupo: string;
  oque: ReactNode;
  para: string;
  onde: string;
  n: number | null;
  confianca: string | null;
  origem: string;
  /** Pré-marcada: só regra verificável (mesmo telefone); a confiança declarada pela IA não é calibrada. */
  confiavel: boolean;
  aviso?: string;
}

const GRUPO: Record<ObjetoSugestao, string> = { resolucao: "Quem é quem", id: "Identificador", entidade: "Cadastro" };
// Ordem de envio: cadastros antes de identificadores e resoluções.
const ORDEM: Record<ObjetoSugestao, number> = { entidade: 0, id: 1, resolucao: 2 };

export function linhasLote(d: Sugestoes): LinhaLote[] {
  return [
    ...d.resolucoes.map((r): LinhaLote => ({
      chave: `resolucao:${r.id}`,
      objeto: "resolucao",
      id: r.id,
      grupo: GRUPO.resolucao,
      oque: <b>“{r.valor}”</b>,
      para: r.entidade_nome,
      onde: r.conversa ?? "todas as conversas",
      n: r.n,
      confianca: r.confianca,
      origem: r.origem,
      confiavel: r.origem === "regra" && r.confianca === "alta",
      aviso: r.entidade_estado === "sugerida" ? "Cadastro novo: a identificação vale, mas o cadastro segue pendente" : undefined,
    })),
    ...d.ids.map((i): LinhaLote => ({
      chave: `id:${i.id}`,
      objeto: "id",
      id: i.id,
      grupo: GRUPO.id,
      oque: (
        <>
          <span className="text-faint">{TIPOS_ID[i.tipo]}:</span> <b>{i.valor}</b>
        </>
      ),
      para: i.entidade_nome,
      onde: "",
      n: null,
      confianca: null,
      origem: i.origem,
      confiavel: false,
    })),
    ...d.entidades.map((e): LinhaLote => ({
      chave: `entidade:${e.id}`,
      objeto: "entidade",
      id: e.id,
      grupo: GRUPO.entidade,
      oque: <b>{e.nome}</b>,
      para: e.ids.map((i) => i.valor).join(" · "),
      onde: "",
      n: null,
      confianca: null,
      origem: e.origem,
      confiavel: false,
    })),
  ];
}

/** Confirmação em lote, no molde do "Usar PIX": confiáveis pré-marcadas, filtros e seleção em massa. */
export function AplicarSugestoes({ data, onFechar }: { data: Sugestoes; onFechar: () => void }) {
  const toast = useToast();
  const invalidar = useInvalidar();
  const linhas = useMemo(() => linhasLote(data), [data]);
  const [marcados, setMarcados] = useState<Set<string>>(() => new Set(linhas.filter((l) => l.confiavel).map((l) => l.chave)));
  const [origem, setOrigem] = useState("");
  const [confianca, setConfianca] = useState("");
  const [grupo, setGrupo] = useState("");
  const origens = useMemo(() => [...new Set(linhas.map((l) => l.origem))], [linhas]);
  const grupos = useMemo(() => [...new Set(linhas.map((l) => l.grupo))], [linhas]);
  const visiveis = linhas.filter((l) => (!origem || l.origem === origem) && (!confianca || (l.confianca ?? "") === confianca) && (!grupo || l.grupo === grupo));
  const nVisMarcadas = visiveis.filter((l) => marcados.has(l.chave)).length;
  const alternar = (k: string) =>
    setMarcados((s) => {
      const t = new Set(s);
      if (t.has(k)) t.delete(k);
      else t.add(k);
      return t;
    });
  const marcarVisiveis = (sim: boolean) =>
    setMarcados((s) => {
      const t = new Set(s);
      for (const l of visiveis) {
        if (sim) t.add(l.chave);
        else t.delete(l.chave);
      }
      return t;
    });
  const m = useMutation({
    mutationFn: async () => {
      const itens = linhas
        .filter((l) => marcados.has(l.chave))
        .sort((a, b) => ORDEM[a.objeto] - ORDEM[b.objeto])
        .map((l) => ({ objeto: l.objeto, id: l.id, decisao: "confirmar" }));
      let n = 0;
      for (let i = 0; i < itens.length; i += 500) n += (await api.post<{ n: number }>("/entidades/decidir", { itens: itens.slice(i, i + 500) })).n;
      return n;
    },
    onSuccess: (n) => {
      toast(`${num(n)} sugestão(ões) confirmada(s).`);
      invalidar();
      onFechar();
    },
    onError: (e) => {
      invalidar();
      toast(e instanceof Error ? e.message : "Erro", "erro");
    },
  });
  const sel = "input h-7 w-auto py-0 text-xs";
  return (
    <Modal titulo="Aplicar sugestões em lote" onClose={onFechar} largura="max-w-5xl">
      <div className="space-y-3 text-sm">
        <p className="text-muted">
          Vêm marcadas só as <b>confiáveis</b>: regra de confiança alta (o número citado é telefone já confirmado da pessoa). Nome igual a um já confirmado
          (pode ser homônimo), propostas da IA (confiança declarada, não calibrada), identificadores e cadastros sugeridos vêm desmarcados: marque o que quiser.
          Cada decisão fica na auditoria e pode ser desfeita no perfil.
        </p>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <label className="flex cursor-pointer items-center gap-1.5 font-medium">
            <input
              type="checkbox"
              checked={visiveis.length > 0 && nVisMarcadas === visiveis.length}
              ref={(el) => {
                if (el) el.indeterminate = nVisMarcadas > 0 && nVisMarcadas < visiveis.length;
              }}
              onChange={(e) => marcarVisiveis(e.target.checked)}
            />
            {origem || confianca || grupo ? `Todas as filtradas (${visiveis.length})` : `Todas (${linhas.length})`}
          </label>
          <select className={sel} value={grupo} onChange={(e) => setGrupo(e.target.value)}>
            <option value="">Qualquer tipo</option>
            {grupos.map((g) => (
              <option key={g} value={g}>
                {g}
              </option>
            ))}
          </select>
          <select className={sel} value={origem} onChange={(e) => setOrigem(e.target.value)}>
            <option value="">Qualquer origem</option>
            {origens.map((o) => (
              <option key={o} value={o}>
                {ORIGEM[o] ?? o}
              </option>
            ))}
          </select>
          <select className={sel} value={confianca} onChange={(e) => setConfianca(e.target.value)}>
            <option value="">Qualquer confiança</option>
            <option value="alta">Alta</option>
            <option value="media">Média</option>
            <option value="baixa">Baixa</option>
          </select>
          <span className="flex-1" />
          <button type="button" className="btn px-2 py-1 text-xs" onClick={() => setMarcados(new Set())}>
            Nenhuma
          </button>
          <button type="button" className="btn px-2 py-1 text-xs" onClick={() => setMarcados(new Set(linhas.filter((l) => l.confiavel).map((l) => l.chave)))}>
            Só confiáveis
          </button>
          <button type="button" className="btn px-2 py-1 text-xs" onClick={() => setMarcados(new Set(linhas.map((l) => l.chave)))}>
            Todas
          </button>
        </div>
        <div className="max-h-[55vh] overflow-auto rounded-lg border border-border">
          <table className="w-full text-xs">
            <thead className="sticky top-0 bg-surface-2 text-left text-faint">
              <tr className="[&>th]:px-3 [&>th]:py-1.5 [&>th]:font-normal">
                <th />
                <th>Tipo</th>
                <th>Sugestão</th>
                <th>Pessoa / identificadores</th>
                <th>Conversa</th>
                <th className="text-right">Citações</th>
                <th>Confiança</th>
                <th>Origem</th>
              </tr>
            </thead>
            <tbody>
              {visiveis.map((l) => (
                <tr
                  key={l.chave}
                  className="cursor-pointer border-t border-border/60 hover:bg-surface-2/40 [&>td]:px-3 [&>td]:py-1.5"
                  onClick={() => alternar(l.chave)}
                >
                  <td>
                    <input type="checkbox" checked={marcados.has(l.chave)} onChange={() => alternar(l.chave)} onClick={(e) => e.stopPropagation()} />
                  </td>
                  <td className="whitespace-nowrap text-faint">{l.grupo}</td>
                  <td>{l.oque}</td>
                  <td className="font-medium">
                    {l.para}
                    {l.aviso && (
                      <span className="chip ml-1 py-0 text-[0.625rem] text-warn" title={l.aviso}>
                        cadastro novo
                      </span>
                    )}
                  </td>
                  <td className="text-muted">{l.onde}</td>
                  <td className="text-right tabular-nums">{l.n != null ? num(l.n) : ""}</td>
                  <td className={clsx("whitespace-nowrap", l.confiavel ? "text-ok" : l.confianca === "baixa" && "text-warn")}>
                    {l.confianca ? CONFIANCA[l.confianca].replace("confiança ", "") : ""}
                  </td>
                  <td className="whitespace-nowrap text-muted">{ORIGEM[l.origem] ?? l.origem}</td>
                </tr>
              ))}
              {visiveis.length === 0 && (
                <tr>
                  <td colSpan={8} className="px-3 py-4 text-center text-faint">
                    Nenhuma sugestão com esses filtros.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        <div className="flex justify-end gap-2">
          <button type="button" className="btn" onClick={onFechar}>
            Cancelar
          </button>
          <button type="button" className="btn btn-primary" disabled={!marcados.size || m.isPending} onClick={() => m.mutate()}>
            <Check className="size-4" /> {m.isPending ? "Aplicando…" : `Confirmar ${num(marcados.size)} sugestão(ões)`}
          </button>
        </div>
      </div>
    </Modal>
  );
}
