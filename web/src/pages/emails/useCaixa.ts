// O que as duas telas de e-mail (PC e celular) fazem igual: os filtros na URL, a busca com pausa, as caixas, o fio aberto,
// a seleção e as marcas. Cada uma monta a sua lista (páginas no PC, rolagem contínua no celular).
import { useBuscaNaUrl } from "@/lib/acervoUrl";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useCallback, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "@/api/client";
import type { CaixasEmail, FioAbertoEmail, FiosEmail, Tarefa } from "@/api/types";
import { useAplicarMarcadores } from "@/components/Marcadores";
import { useToast } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { useEstadoQueReinicia } from "@/lib/reinicia";
import { useTeclasMarcadores } from "@/pages/conversas/marcar";

export const PAGINA = 100;
export const AJUDA =
  "Operadores: de: para: cc: assunto: tem:anexo antes: depois: rotulo: marcador: conta:. Aspas juntam palavras. Datas: AAAA-MM-DD ou DD/MM/AAAA.";

export function useCaixaDeEmails() {
  const { podeEditar } = useAuth(); // no Caso portátil vale para os marcadores de quem lê (ficam no navegador)
  const toast = useToast();
  const { aplicar } = useAplicarMarcadores();
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const caixa = params.get("caixa") ?? "";
  const conta = params.get("conta") ?? "";
  const aberto = params.get("fio");
  const ancora = useRef<string | null>(null);
  const [foco, setFoco] = useEstadoQueReinicia<number | null>(aberto, () => null);
  const [item, setItem] = useState<number | null>(null);

  const mudar = useCallback(
    (novo: Record<string, string | null>) =>
      setParams(
        (p) => {
          const n = new URLSearchParams(p);
          for (const [k, v] of Object.entries(novo)) {
            if (v) n.set(k, v);
            else n.delete(k);
          }
          return n;
        },
        { replace: true },
      ),
    [setParams],
  );

  const irDaBusca = useCallback((novo: Record<string, string | null>) => mudar({ ...novo, pagina: null }), [mudar]);
  const [texto, setTexto] = useBuscaNaUrl(q, irDaBusca);

  const recorte = { conta: conta || undefined };
  const caixas = useQuery({ queryKey: ["marcadores", "emails", "caixas", conta], queryFn: () => api.get<CaixasEmail>("/emails/caixas", recorte) });
  const fio = useQuery({
    queryKey: ["marcadores", "emails", "fio", aberto, conta],
    queryFn: () => api.get<FioAbertoEmail>(`/emails/fio/${encodeURIComponent(aberto!)}`, recorte),
    enabled: !!aberto,
  });
  const montar = useMutation({
    mutationFn: () => api.post<Tarefa>("/tarefas", { operacao: "montar_fios_email", parametros: {} }),
    onSuccess: (t) => toast(`Montagem dos fios iniciada (tarefa #${t.id}).`),
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  const anexos = useMutation({
    mutationFn: () => api.post<Tarefa>("/tarefas", { operacao: "completar_anexos_email", parametros: {} }),
    onSuccess: (t) => toast(`Busca dos anexos iniciada (tarefa #${t.id}).`),
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  const tirar = (ids: number[], nome: string) => aplicar(ids, [nome], true);

  return {
    podeEditar,
    params,
    mudar,
    q,
    caixa,
    conta,
    aberto,
    texto,
    setTexto,
    ancora,
    foco,
    setFoco,
    item,
    setItem,
    recorte,
    caixas,
    fio,
    montar,
    anexos,
    tirar,
  };
}

/** Marcar: os fios selecionados (a mensagem mais recente de cada um); sem seleção, a mensagem em foco do fio aberto; sem foco,
 *  a mais recente do fio aberto. Devolve os itens que as teclas e o menu de marcadores alcançam. */
export function useAlvoDaMarca(sel: Set<string>, itens: FiosEmail["itens"], fio: FioAbertoEmail | undefined, foco: number | null, podeEditar: boolean) {
  const alvo = useMemo(() => {
    if (sel.size) return itens.filter((f) => sel.has(f.fio)).flatMap((f) => f.ids_recente);
    const m = fio?.mensagens;
    if (!m?.length) return [];
    return (m.find((x) => x.id === foco) ?? m[m.length - 1]).copias.map((c) => c.id);
  }, [sel, itens, fio, foco]);
  useTeclasMarcadores(alvo, podeEditar, "Abra um fio ou selecione fios");
  return alvo;
}
