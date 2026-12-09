// "Ir para item": abre um item pelo número (o id que aparece nas tarefas, nos logs e nas respostas da IA) ou pelo
// número de um anexo (o arquivo dentro da mensagem, outra numeração), na gaveta do Explorador.
import { Hash } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "@/api/client";
import type { AudioDetalhe } from "@/api/types";
import { useToast } from "@/components/ui";
import { useTecla } from "@/lib/atalhos";

export type Alvo = { tipo: "item" | "anexo"; id: number };

/** "12345", "#12345", "item 12345", "anexo 678", "anexo #678"; outra coisa: null. */
export function lerAlvo(texto: string): Alvo | null {
  const m = /^\s*(item|anexo)?\s*#?\s*(\d{1,12})\s*$/i.exec(texto);
  if (!m) return null;
  return { tipo: m[1]?.toLowerCase() === "anexo" ? "anexo" : "item", id: Number(m[2]) };
}

/** Só com "#", "item" ou "anexo" na frente: na busca, um número solto continua sendo texto (telefone, valor). */
export function lerAlvoExplicito(texto: string): Alvo | null {
  return /^\s*(#|item\b|anexo\b)/i.test(texto) ? lerAlvo(texto) : null;
}

export const urlDoItem = (id: number) => `/explorar?audio=${id}`;

/** Resolve o alvo (anexo → item, item inexistente → aviso) e abre o item no Explorador; ``abrir``: no próprio
 * Explorador, só troca o item aberto (mantém filtros e ordem). */
export function useIrParaItem(abrir?: (id: number) => void) {
  const nav = useNavigate();
  const toast = useToast();
  return async (alvo: Alvo): Promise<boolean> => {
    try {
      const id = alvo.tipo === "anexo" ? (await api.get<{ item: number }>(`/anexos/${alvo.id}/item`)).item : alvo.id;
      await api.get<AudioDetalhe>(`/audios/${id}`);
      if (abrir) abrir(id);
      else nav(urlDoItem(id));
      return true;
    } catch {
      toast(alvo.tipo === "anexo" ? `Anexo ${alvo.id} não existe neste caso.` : `Item #${alvo.id} não existe neste caso.`, "erro");
      return false;
    }
  };
}

/** Campo da barra lateral (ou da barra do topo, no layout em abas, com outra ``className``). */
export function CampoIrParaItem({ className = "mt-3" }: { className?: string }) {
  const [texto, setTexto] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const ir = useIrParaItem();
  const toast = useToast();
  const comTecla = useTecla();
  return (
    <form
      className={className}
      onSubmit={async (e) => {
        e.preventDefault();
        const alvo = lerAlvo(texto);
        if (!alvo) {
          toast('Digite o número do item (ex.: 12345) ou "anexo" e o número (ex.: anexo 678).', "erro");
          return;
        }
        setOcupado(true);
        if (await ir(alvo)) setTexto("");
        setOcupado(false);
      }}
    >
      <label className="relative block">
        <Hash className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-faint" />
        <input
          className="input w-full py-1.5 pl-8 text-sm"
          placeholder="Ir para item ou anexo…"
          data-atalho="ir-item"
          title={comTecla('Número do item (12345 ou #12345) ou do anexo ("anexo 678"); Enter abre no Explorador', "global.ir-item")}
          aria-label="Ir para item ou anexo"
          value={texto}
          disabled={ocupado}
          onChange={(e) => setTexto(e.target.value)}
        />
      </label>
    </form>
  );
}

/** Número de item ou anexo que abre o item ao clicar. */
export function LinkItem({ alvo, children }: { alvo: Alvo; children?: React.ReactNode }) {
  const ir = useIrParaItem();
  return (
    <button
      type="button"
      className="text-accent hover:underline"
      title={alvo.tipo === "anexo" ? `Abrir o item do anexo ${alvo.id}` : `Abrir o item #${alvo.id}`}
      onClick={(e) => {
        e.stopPropagation();
        void ir(alvo);
      }}
    >
      {children ?? (alvo.tipo === "anexo" ? `anexo ${alvo.id}` : `#${alvo.id}`)}
    </button>
  );
}

/** Texto (título ou log de tarefa) com "item #N" e "anexo N" clicáveis. */
export function ComLinksDeItem({ texto }: { texto: string }) {
  const partes: React.ReactNode[] = [];
  let ult = 0;
  for (const m of texto.matchAll(/\b(item|anexo)\s+#?(\d+)/gi)) {
    partes.push(texto.slice(ult, m.index));
    partes.push(
      <LinkItem key={m.index} alvo={{ tipo: m[1].toLowerCase() === "anexo" ? "anexo" : "item", id: Number(m[2]) }}>
        {m[0]}
      </LinkItem>,
    );
    ult = m.index + m[0].length;
  }
  if (!partes.length) return texto;
  partes.push(texto.slice(ult));
  return <>{partes}</>;
}
