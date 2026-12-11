import { ChevronDown, ChevronRight, ExternalLink, FolderTree, X } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import type { AudioItem } from "@/api/types";
import { nomeTipo } from "@/components/ItemConversa";
import { TextoExtraido } from "@/components/TextoMidia";
import { Carregando, Destaque, RelBadge } from "@/components/ui";
import { dataHora, nomeConversa, tamanho } from "@/lib/format";
import { useDetalhe } from "./Item";
import { gruposMetadados, HASH, TabelaMetadados, VINCULO, type Linha } from "./Metadados";
import type { Midia } from "./Midia";
import { remetenteDe } from "./Tabela";
import { ehItemDeAcervo, ehItemDeArquivos, urlEmArquivos } from "@/lib/acervos";

// Painel de informações da mídia aberta em tela cheia na Análise (botão Informações ou tecla i): o arquivo que está na
// tela (resolução, duração, hashes, caminho no aparelho), o texto extraído dele, a mensagem e a IA do item, e todos os
// metadados do item recolhidos no fim, como a gaveta de Conversas e o visualizador do leitor.

const preenchidas = (ls: Linha[]) => ls.filter(([, v]) => v != null && v !== "");

function duracaoTexto(s: number): string {
  const t = Math.round(s);
  const h = Math.floor(t / 3600);
  const mm = String(Math.floor((t % 3600) / 60)).padStart(h ? 2 : 1, "0");
  const ss = String(t % 60).padStart(2, "0");
  return `${h ? `${h}:` : ""}${mm}:${ss}`;
}

function Secao({ titulo, children }: { titulo: string; children: React.ReactNode }) {
  return (
    <section className="mt-3">
      <div className="label mb-1">{titulo}</div>
      {children}
    </section>
  );
}

export function InfoMidia({
  a,
  m,
  res,
  dur,
  termos,
  nomeFonte,
  onClose,
}: {
  a: AudioItem;
  m: Midia;
  /** Resolução lida da imagem/vídeo na tela. */
  res: [number, number] | null;
  /** Duração lida do vídeo/áudio na tela (s). */
  dur: number | null;
  termos: string[];
  nomeFonte: (id: number) => string;
  onClose: () => void;
}) {
  const { data: d, isLoading } = useDetalhe(a.id);
  const [tudo, setTudo] = useState(false);
  // O anexo do detalhe traz hashes e caminho; o da lista, não. Áudio sem anexo = o arquivo do próprio item.
  const n = m.anexo ? (d?.anexos?.find((x) => x.id === m.anexo!.id) ?? m.anexo) : null;
  const hashOk = n ? n.hash_ok : (d?.hash_ok ?? null);
  const arquivo: Linha[] = n
    ? [
        ["Nome", n.nome, true],
        ["Tipo", nomeTipo(m.tipo, 1)],
        ["MIME", n.mime, true],
        ["Tamanho", n.tamanho != null ? `${tamanho(n.tamanho)} (${n.tamanho.toLocaleString("pt-BR")} bytes)` : null],
        ["Resolução", res ? `${res[0]}×${res[1]} px` : null],
        ["Duração", dur ? duracaoTexto(dur) : null],
        ["SHA-256", n.sha256, true],
        ["MD5", n.md5, true],
        ["Hash", hashOk != null ? HASH[hashOk] : n.sha256 ? "não verificado" : null],
        ["Caminho no aparelho", n.caminho, true],
        ["Ligado à mensagem por", n.vinculo ? (VINCULO[n.vinculo] ?? n.vinculo) : null],
        ["Anexo", `#${n.id}`, true],
      ]
    : [
        ["Nome", d?.nome, true],
        ["Tipo", nomeTipo(m.tipo, 1)],
        ["Tamanho", d?.tamanho != null ? `${tamanho(d.tamanho)} (${d.tamanho.toLocaleString("pt-BR")} bytes)` : null],
        ["Duração", dur ? duracaoTexto(dur) : a.duracao ? duracaoTexto(a.duracao) : null],
        ["SHA-256", d?.sha256, true],
        ["MD5", d?.md5, true],
        ["Hash", hashOk != null ? HASH[hashOk] : d?.sha256 ? "não verificado" : null],
        ["Caminho", d?.path, true],
      ];
  const mensagem: Linha[] = [
    ["Item", `#${a.id}`, true],
    ["Data e hora", dataHora(a.ts_local, true)],
    ["Conversa", nomeConversa(a)],
    ["Remetente", remetenteDe(a)],
    ["Fonte", nomeFonte(a.fonte_id)],
  ];
  const texto = m.anexo ? a.texto : null; // a transcrição do áudio do item já aparece embaixo do player
  const extras = d ? gruposMetadados(d, nomeFonte).map((g) => ({ ...g, linhas: preenchidas(g.linhas) })) : [];

  return (
    <aside className="flex w-[26rem] max-w-[45vw] shrink-0 flex-col border-l border-border bg-surface text-text" aria-label="Informações da mídia">
      <div className="flex shrink-0 items-center gap-2 border-b border-border px-3 py-2">
        <span className="text-sm font-semibold">Informações</span>
        {a.conversa_id != null && !ehItemDeAcervo(a.app) && (
          <Link
            className="btn btn-ghost ml-auto px-2 py-0.5 text-xs"
            to={`/conversas/${a.conversa_id}?audio=${a.id}`}
            target="_blank"
            title="Abrir a mensagem na conversa (aba nova)"
          >
            <ExternalLink className="size-3.5" /> Na conversa
          </Link>
        )}
        {ehItemDeArquivos(a.app) && (
          <Link
            className="btn btn-ghost ml-auto px-2 py-0.5 text-xs"
            to={urlEmArquivos(a.id)}
            target="_blank"
            title="Abrir o arquivo na página Arquivos (aba nova)"
          >
            <FolderTree className="size-3.5" /> Em Arquivos
          </Link>
        )}
        <button
          className={a.conversa_id != null || ehItemDeArquivos(a.app) ? "btn btn-ghost p-1" : "btn btn-ghost ml-auto p-1"}
          onClick={onClose}
          aria-label="Fechar informações"
        >
          <X className="size-4" />
        </button>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-3 pb-4">
        <Secao titulo="Arquivo">
          <TabelaMetadados linhas={preenchidas(arquivo)} larguraRotulo="w-32" />
          {isLoading && <Carregando />}
        </Secao>
        {n && (n.extracoes ?? []).length > 0 && (
          <Secao titulo="Texto extraído">
            <TextoExtraido n={n} termos={termos} />
          </Secao>
        )}
        <Secao titulo="Mensagem">
          <TabelaMetadados linhas={preenchidas(mensagem)} larguraRotulo="w-32" />
          {texto && (
            <div className="mt-2 whitespace-pre-wrap rounded-lg bg-surface-2 p-2 text-sm leading-relaxed">
              <Destaque texto={texto} termos={termos} />
            </div>
          )}
        </Secao>
        {(a.llm_resumo || a.llm_relevancia != null) && (
          <Secao titulo="IA (sugestão)">
            <div className="flex items-start gap-2 text-sm">
              <RelBadge n={a.llm_relevancia} compacto />
              <span className="leading-relaxed">{a.llm_resumo}</span>
            </div>
          </Secao>
        )}
        {d && (
          <section className="mt-3">
            <button className="label flex items-center gap-1 hover:text-text" onClick={() => setTudo(!tudo)} aria-expanded={tudo}>
              {tudo ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />} Todos os metadados do item
            </button>
            {tudo &&
              extras
                .filter((g) => g.linhas.length)
                .map((g) => (
                  <div key={g.titulo} className="mt-2">
                    <div className="mb-0.5 text-[0.6875rem] font-medium text-muted">{g.titulo}</div>
                    <TabelaMetadados linhas={g.linhas} larguraRotulo="w-32" />
                  </div>
                ))}
          </section>
        )}
      </div>
    </aside>
  );
}
