import { useEstadoQueReinicia } from "@/lib/reinicia";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Tag, X } from "lucide-react";
import { useCallback, useEffect, useRef } from "react";
import { api } from "@/api/client";
import type { AudioItem, MarcasDoCaso } from "@/api/types";
import { MenuMarcadores } from "@/components/AcoesLote";
import { useAplicarMarcadores } from "@/components/Marcadores";
import { useToast } from "@/components/ui";
import { emCampo, teclaOcupada } from "@/lib/atalhos";
import { num } from "@/lib/format";
import { alvoDasAcoes, useMarcadores } from "@/lib/marcadores";
import { lerPreferencias } from "@/lib/preferencias";

/** Filtro por marcador: "[Sem marcador]" ou o nome de um marcador. */
export const SEM_MARCADOR = "\u0000sem";

/** Marcadores em Conversas: os do analista (os mesmos da página Análise e do Leitor), postos e tirados das mensagens.
 *  Ctrl+clique seleciona uma mensagem, Shift+clique um intervalo; o clique simples continua abrindo a mensagem.
 *  As teclas dos marcadores (0 a 9) valem nas selecionadas ou, sem seleção, na mensagem aberta; Alt ou Shift tira.
 *  As marcas vêm de ``/marcadores/marcas`` (uma consulta barata) e são lidas de novo ao voltar para a aba, para
 *  acompanhar o que foi marcado em outra tela sem recarregar a conversa inteira. */
export function useMarcacao({ id, destacado, podeEditar }: { id: string | undefined; destacado: number | null; podeEditar: boolean }) {
  const { aplicar } = useAplicarMarcadores();
  const qc = useQueryClient();
  const [sel, setSel] = useEstadoQueReinicia(id, () => new Set<number>());
  const ancora = useRef<number | null>(null);
  /** As mensagens como aparecem na tela (com os filtros), para o Shift+clique; quem usa o gancho a atualiza. */
  const ordem = useRef<AudioItem[]>([]);
  useEffect(() => {
    ancora.current = null;
  }, [id]);

  const marcas = useQuery({
    queryKey: ["marcadores", "marcas"],
    queryFn: () => api.get<MarcasDoCaso>("/marcadores/marcas"),
    enabled: !!id && !id.startsWith("todos-"),
    staleTime: 0,
  });
  useEffect(() => {
    const voltou = () => document.visibilityState === "visible" && qc.invalidateQueries({ queryKey: ["marcadores"] });
    document.addEventListener("visibilitychange", voltou);
    return () => document.removeEventListener("visibilitychange", voltou);
  }, [qc]);
  /** Marcadores do item: os de agora (da consulta), ou os que vieram com a conversa enquanto ela não responde. */
  const tagsDe = useCallback((a: AudioItem): string[] => (marcas.data ? (marcas.data.marcas[String(a.id)] ?? []) : a.tags), [marcas.data]);

  /** Trata Ctrl/Shift+clique; devolve true se tratou (o clique simples segue para abrir a mensagem). */
  const clique = (e: React.MouseEvent, aid: number): boolean => {
    if (!podeEditar || !(e.shiftKey || e.ctrlKey || e.metaKey)) {
      ancora.current = aid;
      return false;
    }
    window.getSelection()?.removeAllRanges();
    const audios = ordem.current;
    const a = ancora.current != null ? audios.findIndex((x) => x.id === ancora.current) : -1;
    const b = audios.findIndex((x) => x.id === aid);
    if (e.shiftKey && a >= 0 && b >= 0) {
      const faixa = audios.slice(Math.min(a, b), Math.max(a, b) + 1).map((x) => x.id);
      setSel((s) => new Set([...s, ...faixa]));
    } else {
      setSel((s) => {
        const n = new Set(s);
        if (n.has(aid)) n.delete(aid);
        else n.add(aid);
        return n;
      });
      ancora.current = aid;
    }
    return true;
  };
  const alvo = alvoDasAcoes(sel, destacado);

  useTeclasMarcadores(alvo, podeEditar, "Abra ou selecione mensagens");

  return { sel, limpar: () => setSel(new Set()), clique, alvo, tagsDe, aplicar, ordem };
}

/** Teclas dos marcadores (1 a 0 põem; Alt ou Shift tira) sobre ``alvo``: as mesmas da Análise (uma tecla que um atalho
 *  já usa fica com o atalho). Usado por Conversas e pela página E-mails; ``vazio`` completa o aviso de "sem alvo". */
export function useTeclasMarcadores(alvo: number[], podeEditar: boolean, vazio = "Abra ou selecione mensagens", capturar = false) {
  const marcadores = useMarcadores();
  const { aplicar } = useAplicarMarcadores();
  const toast = useToast();
  const ref = useRef({ marcadores, alvo, aplicar, toast, podeEditar, vazio });
  ref.current = { marcadores, alvo, aplicar, toast, podeEditar, vazio };
  useEffect(() => {
    const aoTeclar = (e: KeyboardEvent) => {
      const d = /^(?:Digit|Numpad)(\d)$/.exec(e.code)?.[1];
      if (!d || e.ctrlKey || e.metaKey || e.defaultPrevented || e.repeat || emCampo(e.target) || document.querySelector(".k-modal, .k-popup")) return;
      if (e.code.startsWith("Numpad") && !/^\d$/.test(e.key)) return;
      const tirar = e.altKey || e.shiftKey;
      const v = lerPreferencias();
      if ((!tirar && !v["atalhos.simples"]) || teclaOcupada(d, v)) return;
      const r = ref.current;
      const m = r.marcadores.porTecla.get(d);
      if (!m || !r.podeEditar) return;
      e.preventDefault();
      if (!r.alvo.length) r.toast(`${r.vazio} para ${tirar ? "tirar" : "pôr"} “${m.nome}”.`, "erro");
      else r.aplicar(r.alvo, [m.nome], tirar);
    };
    window.addEventListener("keydown", aoTeclar, capturar);
    return () => window.removeEventListener("keydown", aoTeclar, capturar);
  }, [capturar]);
}

/** "N selecionadas" + menu Marcador (pôr, tirar, criar) da barra da conversa. Só para quem pode editar. */
export function BarraMarcar({ alvo, selecionadas, onLimpar }: { alvo: number[]; selecionadas: number; onLimpar: () => void }) {
  return (
    <div className="flex items-center gap-1.5">
      {selecionadas > 0 && (
        <span className="chip border-accent text-accent">
          {num(selecionadas)} {selecionadas === 1 ? "selecionada" : "selecionadas"}
          <button className="ml-1 opacity-70 hover:opacity-100" onClick={onLimpar} aria-label="Limpar a seleção" title="Limpar a seleção">
            <X className="size-3" />
          </button>
        </span>
      )}
      <MenuMarcadores
        ids={alvo}
        desligado={!alvo.length}
        dica={
          alvo.length
            ? "Põe ou tira marcadores das mensagens selecionadas (ou da aberta). Teclas 1 a 0 põem; Alt ou Shift tira."
            : "Ctrl+clique seleciona mensagens (Shift+clique, um intervalo); ou abra uma mensagem."
        }
      />
    </div>
  );
}

/** Filtro das mensagens por marcador (só as que têm o marcador, ou as sem nenhum). */
export function FiltroMarcador({
  valor,
  onChange,
  audios,
  tagsDe,
}: {
  valor: string | null;
  onChange: (v: string | null) => void;
  audios: AudioItem[];
  tagsDe: (a: AudioItem) => string[];
}) {
  const m = useMarcadores();
  const contagem = new Map<string, number>();
  let sem = 0;
  for (const a of audios) {
    const t = tagsDe(a);
    if (!t.length) sem++;
    for (const n of t) contagem.set(n, (contagem.get(n) ?? 0) + 1);
  }
  if (!m.lista.length && !valor) return null;
  const nomes = m.lista.filter((x) => contagem.has(x.nome) || x.nome === valor);
  return (
    <label className="flex items-center gap-1 text-xs text-muted" title="Mostrar só as mensagens com este marcador do analista">
      <Tag className="size-3.5" />
      <select
        className="input py-1 text-xs"
        value={valor ?? ""}
        onChange={(e) => onChange(e.target.value || null)}
        aria-label="Filtrar por marcador"
        style={valor && valor !== SEM_MARCADOR ? { borderColor: m.cor(valor) } : undefined}
      >
        <option value="">Marcador: todos</option>
        <option value={SEM_MARCADOR}>[Sem marcador] ({num(sem)})</option>
        {nomes.map((x) => (
          <option key={x.nome} value={x.nome}>
            {x.nome} ({num(contagem.get(x.nome) ?? 0)})
          </option>
        ))}
      </select>
    </label>
  );
}
