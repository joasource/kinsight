import { emPacote } from "@/lib/pacote";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { CircleHelp, Download } from "lucide-react";
import { useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, getCasoAtual, qs } from "@/api/client";
import type { PadraoRepetido, Repetidos } from "@/api/types";
import AudioDrawer from "@/components/AudioDrawer";
import { Cabecalho } from "@/components/Layout";
import { Carregando, Erro, Modal, Vazio } from "@/components/ui";
import { useAtraso } from "@/lib/atraso";
import { num, TIPO_ITEM } from "@/lib/format";
import { Detalhe } from "./espelhos/Detalhe";
import { AJUDA, PADROES } from "./espelhos/padroes";
import { Tabela } from "./espelhos/Tabela";

const POR_PAGINA = 50;
const ORDENS = [
  ["n", "Mais ocorrências"],
  ["conversas", "Mais conversas"],
  ["relevancia", "Maior relevância"],
  ["data", "Mais antigo"],
] as const;

export default function Espelhos() {
  const [sp, setSp] = useSearchParams();
  const [busca, setBusca] = useState(sp.get("q") ?? "");
  const q = useAtraso(busca, 300);
  const [ajuda, setAjuda] = useState(false);
  const mudar = (novos: Record<string, string | null>) =>
    setSp(
      (atual) => {
        const u = new URLSearchParams(atual);
        for (const [k, v] of Object.entries(novos)) {
          if (v) u.set(k, v);
          else u.delete(k);
        }
        return u;
      },
      { replace: true },
    );
  // Filtro novo volta para a primeira página.
  const filtrar = (novos: Record<string, string | null>) => mudar({ ...novos, pagina: null, sha: null });

  const filtros = {
    padrao: sp.get("padrao"),
    tipo: sp.get("tipo"),
    q: q.trim(),
    ocultar_miudos: sp.get("miudos") !== "1",
    ordem: sp.get("ordem") ?? "n",
  };
  const pagina = Number(sp.get("pagina")) || 0;
  const { data, error } = useQuery({
    queryKey: ["espelhos", filtros, pagina],
    queryFn: () => api.get<Repetidos>("/stats/espelhos", { ...filtros, inicio: pagina * POR_PAGINA, limite: POR_PAGINA }),
    placeholderData: keepPreviousData,
  });
  const sha = sp.get("sha") ?? data?.grupos[0]?.sha256 ?? null;
  const audio = sp.get("audio") ? Number(sp.get("audio")) : null;
  const painel = useRef<HTMLDivElement>(null);
  const selecionar = (s: string) => {
    mudar({ sha: s });
    // Em tela estreita o painel fica abaixo da lista: rola até ele.
    if (window.innerWidth < 1280) setTimeout(() => painel.current?.scrollIntoView({ behavior: "smooth" }), 50);
  };
  const abrirItem = (id: number) => mudar({ audio: String(id) });

  return (
    <div className="flex h-full flex-col">
      <Cabecalho titulo="Conteúdo repetido" sub="O mesmo arquivo (SHA-256 igual) em mais de um lugar: por onde passou e a quem chegou." />
      <div className="min-h-0 flex-1 overflow-y-auto p-6 max-md:p-3">
        {error ? (
          <Erro erro={error} />
        ) : !data ? (
          <Carregando />
        ) : (
          <div className="space-y-3">
            <div className="flex flex-wrap justify-end gap-2">
              <button className="btn px-2 py-1 text-xs" onClick={() => setAjuda(true)}>
                <CircleHelp className="size-3.5" /> O que significam as etiquetas?
              </button>
              {!emPacote() && (
                <a
                  className="btn px-2 py-1 text-xs"
                  href={`/api/stats/espelhos.csv${qs({ ...filtros, padrao: filtros.padrao ?? "", tipo: filtros.tipo ?? "", caso: getCasoAtual() })}`}
                >
                  <Download className="size-3.5" /> Exportar planilha
                </a>
              )}
            </div>
            <div className="grid grid-cols-6 gap-2 max-lg:grid-cols-3 max-sm:grid-cols-2">
              {([null, "lados", "pres", "diss", "rep", "re"] as (PadraoRepetido | null)[]).map((p) => (
                <button
                  key={p ?? "todos"}
                  aria-pressed={filtros.padrao === p}
                  onClick={() => filtrar({ padrao: p })}
                  className={clsx("card p-3 text-left hover:bg-surface-2", filtros.padrao === p && "border-accent! bg-surface-2")}
                >
                  <span className={clsx("block text-xs font-medium", p && PADROES[p].cor)}>{p ? PADROES[p].rotulo : "Todos"}</span>
                  <b className="block text-2xl tabular-nums">{num(data.contagens[p ?? "todos"])}</b>
                  <span className="block text-xs text-muted">{p ? PADROES[p].curto : "conteúdos distintos"}</span>
                </button>
              ))}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <input
                className="input min-w-52 flex-1 max-sm:basis-full"
                placeholder="Buscar nome, transcrição, texto, pessoa…"
                aria-label="Buscar"
                value={busca}
                onChange={(e) => {
                  setBusca(e.target.value);
                  filtrar({ q: e.target.value });
                }}
              />
              <select className="input w-auto" aria-label="Tipo" value={filtros.tipo ?? ""} onChange={(e) => filtrar({ tipo: e.target.value })}>
                <option value="">Todos os tipos</option>
                {data.contagens.tipos.map((t) => (
                  <option key={t} value={t}>
                    {TIPO_ITEM[t] ?? t}
                  </option>
                ))}
              </select>
              <select className="input w-auto" aria-label="Ordenar" value={filtros.ordem} onChange={(e) => filtrar({ ordem: e.target.value })}>
                {ORDENS.map(([v, r]) => (
                  <option key={v} value={v}>
                    {r}
                  </option>
                ))}
              </select>
              <label className="flex items-center gap-1.5 text-xs text-muted">
                <input type="checkbox" checked={filtros.ocultar_miudos} onChange={(e) => filtrar({ miudos: e.target.checked ? null : "1" })} />
                Ocultar figurinhas e arquivos com menos de 5 KB (exceto áudios)
              </label>
            </div>
            {data.grupos.length === 0 ? (
              <Vazio titulo="Nenhum conteúdo repetido com esses filtros." />
            ) : (
              <div className="grid items-start gap-3 xl:grid-cols-[minmax(0,1fr)_20rem] 2xl:grid-cols-[minmax(0,1fr)_26rem]">
                <div className="min-w-0 space-y-2">
                  <Tabela grupos={data.grupos} selecionado={sha} onSelecionar={selecionar} />
                  {data.total > POR_PAGINA && (
                    <div className="flex items-center justify-end gap-2 text-xs text-muted">
                      {num(pagina * POR_PAGINA + 1)}–{num(pagina * POR_PAGINA + data.grupos.length)} de {num(data.total)}
                      <button className="btn px-2 py-1 text-xs" disabled={pagina === 0} onClick={() => mudar({ pagina: String(pagina - 1), sha: null })}>
                        Anterior
                      </button>
                      <button
                        className="btn px-2 py-1 text-xs"
                        disabled={(pagina + 1) * POR_PAGINA >= data.total}
                        onClick={() => mudar({ pagina: String(pagina + 1), sha: null })}
                      >
                        Próxima
                      </button>
                    </div>
                  )}
                </div>
                {sha && (
                  <div ref={painel} className="min-w-0">
                    <Detalhe key={sha} sha={sha} onItem={abrirItem} />
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </div>
      {ajuda && (
        <Modal titulo="O que significam as etiquetas?" onClose={() => setAjuda(false)} largura="max-w-2xl">
          <div className="space-y-3 text-sm">
            <dl className="space-y-2">
              {AJUDA.map(([p, quando, sugere]) => (
                <div key={p}>
                  <dt className={clsx("font-medium", PADROES[p].cor)}>{PADROES[p].rotulo}</dt>
                  <dd>{quando}</dd>
                  <dd className="text-muted">Pode sugerir: {sugere}</dd>
                </div>
              ))}
            </dl>
            <p className="text-xs text-muted">
              As etiquetas vêm de regras sobre horário, remetente e conversa, sem IA; a interpretação é do analista. Um conteúdo pode ter várias etiquetas, ou
              nenhuma. Arquivo em pasta ou álbum, ou sem horário de mensagem, não conta como envio. Disseminação e Repasse dependem de a fonte informar quem
              enviou. “Primeira no caso” não significa autoria.
            </p>
          </div>
        </Modal>
      )}
      {audio != null && <AudioDrawer id={audio} termos={[]} onClose={() => mudar({ audio: null })} onSelect={abrirItem} />}
    </div>
  );
}
