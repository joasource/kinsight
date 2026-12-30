// "Ir para item": abre um item pelo número (o id que aparece nas tarefas, nos logs e nas respostas da IA) ou pelo
// número de um anexo (o arquivo dentro da mensagem, outra numeração), na gaveta do Explorador. Também aceita o MD5 ou
// o SHA-256 do arquivo.
import { Hash } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "@/api/client";
import type { AudioDetalhe, PaginaItens } from "@/api/types";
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

/** MD5 (32 caracteres) ou SHA-256 (64), com "md5:"/"sha256:" opcional; entre aspas continua sendo texto. */
export function lerHash(texto: string): string | null {
  const m = /^\s*(?:(?:md5|sha-?256)\s*:\s*)?([0-9a-f]{32}|[0-9a-f]{64})\s*$/i.exec(texto);
  return m ? m[1] : null;
}

/** Lista vazia com filtro de hash: MD5 sem resultado não prova que o arquivo não está no caso. */
export const AVISO_HASH_VAZIO =
  "Nenhum item das fontes ativas tem esse hash gravado. Nem toda fonte traz MD5 (Apple e boa parte do Google não trazem): se procurou pelo MD5, tente o SHA-256.";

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

/** Um item com o hash: abre; vários: a lista filtrada por ele. */
function useIrParaHash() {
  const nav = useNavigate();
  const toast = useToast();
  const ir = useIrParaItem();
  return async (hash: string): Promise<boolean> => {
    try {
      const r = await api.get<PaginaItens>(`/audios?sha256=${hash}&limit=2`);
      if (r.total > 1) nav(`/explorar?sha256=${hash}`);
      else if (r.itens.length) return ir({ tipo: "item", id: r.itens[0].id });
      else toast(AVISO_HASH_VAZIO, "erro");
      return r.total > 0;
    } catch {
      toast("Não foi possível procurar o hash neste caso.", "erro");
      return false;
    }
  };
}

/** Campo da barra lateral (ou da barra do topo, no layout em abas, com outra ``className``). */
export function CampoIrParaItem({ className = "mt-3" }: { className?: string }) {
  const [texto, setTexto] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const ir = useIrParaItem();
  const irHash = useIrParaHash();
  const toast = useToast();
  const comTecla = useTecla();
  return (
    <form
      className={className}
      onSubmit={async (e) => {
        e.preventDefault();
        const hash = lerHash(texto);
        const alvo = hash ? null : lerAlvo(texto);
        if (!hash && !alvo) {
          toast('Digite o número do item (ex.: 12345), "anexo" e o número (ex.: anexo 678) ou o MD5/SHA-256 do arquivo.', "erro");
          return;
        }
        setOcupado(true);
        if (await (hash ? irHash(hash) : ir(alvo!))) setTexto("");
        setOcupado(false);
      }}
    >
      <label className="relative block">
        <Hash className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-faint" />
        <input
          className="input w-full py-1.5 pl-8 text-sm"
          placeholder="Ir para item ou anexo…"
          data-atalho="ir-item"
          title={comTecla('Número do item (12345 ou #12345), do anexo ("anexo 678") ou MD5/SHA-256; Enter abre no Explorador', "global.ir-item")}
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
