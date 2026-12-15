import clsx from "clsx";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Ban, Baby, ExternalLink, EyeOff, ScanFace, Search, Undo2, X } from "lucide-react";
import { useCallback, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, urlAnexo, urlFoto, urlRosto } from "@/api/client";
import type { Faixa, Marca, OrigemAnexo, OrigemPerfil, OrigemRosto, Rosto, RostosDoAnexo } from "@/api/types";
import { Modal, useToast } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { dataHora } from "@/lib/format";
import { emPacote, semBuscaDeRosto } from "@/lib/pacote";
import { abrirFiltroRosto } from "@/components/FiltroRosto";

// ─── Tipos (respostas de /api/rostos, gerados do contrato) ──────────────────

export type { Faixa, Marca, OrigemRosto, Rosto } from "@/api/types";

export const FAIXA: Record<Faixa, { rotulo: string; cor: string; titulo: string }> = {
  alta: { rotulo: "alta", cor: "text-ok", titulo: "Semelhança ≥ 0,55: quase sempre a mesma pessoa neste caso" },
  provavel: { rotulo: "provável", cor: "text-accent", titulo: "Semelhança 0,45–0,55: em geral a mesma pessoa, com erros" },
  fraca: { rotulo: "fraca", cor: "text-faint", titulo: "Semelhança 0,35–0,45: misturado; confira com cuidado" },
};

export const QUALIDADE: Record<Rosto["qualidade"], string> = { boa: "boa", media: "média", ruim: "ruim" };

export const MARCA: Record<Marca, { rotulo: string; titulo: string }> = {
  nao_e_rosto: { rotulo: "não é rosto", titulo: "Detecção errada: sai dos grupos e do próximo agrupamento" },
  irrelevante: { rotulo: "irrelevante", titulo: "Artista, vídeo da internet, figurante…: sai dos grupos e do próximo agrupamento" },
  menor: { rotulo: "menor", titulo: "Criança ou adolescente: fica no grupo, com aviso para o relatório" },
};

export const msgErro = (e: unknown) => (e instanceof Error ? e.message : "Erro");
export const sim2 = (x: number | null | undefined) => (x == null ? "—" : x.toFixed(2).replace(".", ","));

/** Recarrega tudo o que mostra rostos (página, painel, rostos dos itens, pessoas). */
export function useInvalidarRostos() {
  const qc = useQueryClient();
  return useCallback(() => {
    for (const k of ["rostos", "rosto-grupo", "rostos-anexo", "rosto-busca", "rosto-buscas", "painel", "entidades"]) qc.invalidateQueries({ queryKey: [k] });
  }, [qc]);
}

// ─── Miniatura ───────────────────────────────────────────────────────────────

export function Miniatura({
  r,
  tamanho = "size-20",
  onClick,
  rodape,
  selecionado,
}: {
  r: Pick<Rosto, "id" | "qualidade" | "marca">;
  tamanho?: string;
  onClick?: () => void;
  rodape?: React.ReactNode;
  selecionado?: boolean;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={clsx(
        "group relative shrink-0 overflow-hidden rounded-lg border bg-surface-2 text-left transition hover:border-accent",
        selecionado ? "border-accent ring-2 ring-accent/40" : "border-border",
      )}
      title={`Rosto ${r.id} · qualidade ${QUALIDADE[r.qualidade]}${r.marca ? ` · ${MARCA[r.marca].rotulo}` : ""}`}
    >
      <img src={urlRosto(r.id)} alt="" loading="lazy" className={clsx(tamanho, "object-cover", r.marca && r.marca !== "menor" && "opacity-40 grayscale")} />
      {r.qualidade === "ruim" && <span className="absolute left-1 top-1 rounded bg-black/60 px-1 text-[0.5625rem] text-white">ruim</span>}
      {r.marca === "menor" && <Baby className="absolute right-1 top-1 size-3.5 rounded bg-black/60 p-0.5 text-warn" />}
      {rodape != null && <div className="truncate px-1 py-0.5 text-center text-[0.625rem] leading-tight">{rodape}</div>}
    </button>
  );
}

// ─── O rosto na imagem ───────────────────────────────────────────────────────

/** A imagem inteira (ou o quadro do vídeo) com a caixa do rosto desenhada por cima. */
function NaImagem({ r, anexo: doAnexo }: { r: Rosto; anexo?: number }) {
  const anexo = doAnexo ?? r.origens?.find((o): o is OrigemAnexo => o.tipo === "anexo")?.anexo_id;
  const perfil = r.origens?.find((o): o is OrigemPerfil => o.tipo === "perfil")?.foto_id;
  const src = r.tem_quadro ? urlRosto(r.id, "quadro") : anexo != null ? urlAnexo(anexo) : perfil != null ? urlFoto(perfil) : urlRosto(r.id);
  const caixa = r.tem_quadro || anexo != null || perfil != null ? r.caixa : null;
  const [ok, setOk] = useState(true);
  if (!ok) return <img src={urlRosto(r.id)} alt="" className="mx-auto max-h-80 rounded-lg" />;
  return (
    <div className="relative mx-auto w-fit">
      <img src={src} alt="" className="max-h-[55vh] max-w-full rounded-lg" onError={() => setOk(false)} />
      {caixa && (
        <div
          className="pointer-events-none absolute rounded border-2 border-accent shadow-[0_0_0_9999px_rgba(0,0,0,0.25)]"
          style={{
            left: `${caixa[0] * 100}%`,
            top: `${caixa[1] * 100}%`,
            width: `${(caixa[2] - caixa[0]) * 100}%`,
            height: `${(caixa[3] - caixa[1]) * 100}%`,
          }}
        />
      )}
    </div>
  );
}

export function Origens({ origens, limite = 8 }: { origens: OrigemRosto[]; limite?: number }) {
  if (!origens.length) return <div className="text-xs text-faint">Sem origem no caso.</div>;
  return (
    <div className="space-y-1 text-xs">
      {origens.slice(0, limite).map((o, i) =>
        o.tipo === "perfil" ? (
          <div key={i} className="text-muted">
            Foto de perfil {o.titular ? "do titular " : ""}
            {o.telefone}
          </div>
        ) : (
          <div key={i} className="flex flex-wrap items-center gap-x-2">
            <Link to={`/conversas/${o.conversa_id}?audio=${o.audio_id}`} className="inline-flex items-center gap-1 text-accent hover:underline">
              <ExternalLink className="size-3" /> #{o.audio_id} {o.conversa ?? (o.conversa_id ? `conversa ${o.conversa_id}` : "")}
            </Link>
            <span className="text-faint">{dataHora(o.ts_local ?? null)}</span>
            {o.remetente && <span className="text-muted">enviada por {o.remetente}</span>}
            {o.encaminhada === 1 && <span className="chip py-0 text-[0.625rem]">encaminhada</span>}
          </div>
        ),
      )}
      {origens.length > limite && <div className="text-faint">+{origens.length - limite} ocorrências</div>}
    </div>
  );
}

export interface GrupoOpcao {
  id: number;
  rotulo: string;
  entidade?: string | null;
  estado?: string;
}

/** Janela de um rosto: onde aparece, a imagem com a caixa e as decisões (tirar, pôr noutro grupo, marcar). ``anexo``: o
 * arquivo já aberto (gaveta do item), quando a resposta não traz as origens. */
export function RostoModal({
  r,
  anexo,
  grupos,
  onClose,
  onBuscar,
}: {
  r: Rosto;
  anexo?: number;
  grupos?: GrupoOpcao[];
  onClose: () => void;
  onBuscar?: (rosto: number) => void;
}) {
  const { podeEditar } = useAuth();
  const toast = useToast();
  const invalidar = useInvalidarRostos();
  const [destino, setDestino] = useState<string>("");
  const fazer = useMutation({
    mutationFn: async (acao: { tipo: "mover"; grupo: number | null } | { tipo: "marcar"; marca: Marca | null }) =>
      acao.tipo === "mover" ? api.post(`/rostos/${r.id}/grupo`, { grupo_id: acao.grupo }) : api.post("/rostos/marcar", { rostos: [r.id], marca: acao.marca }),
    onSuccess: (_, acao) => {
      invalidar();
      toast(acao.tipo === "mover" ? (acao.grupo == null ? "Rosto tirado do grupo (não volta a ele)" : "Rosto posto no grupo") : "Marca gravada");
      onClose();
    },
    onError: (e) => toast(msgErro(e), "erro"),
  });
  return (
    <Modal titulo={`Rosto ${r.id}`} onClose={onClose} largura="max-w-3xl">
      <NaImagem r={r} anexo={anexo} />
      <div className="mt-3 flex flex-wrap items-center gap-1.5 text-xs">
        <span className="chip py-0">qualidade {QUALIDADE[r.qualidade]}</span>
        {r.motivos.map((m) => (
          <span key={m} className="chip py-0 text-faint">
            {m}
          </span>
        ))}
        {r.lado_px != null && <span className="chip py-0 text-faint">{Math.round(r.lado_px)} px</span>}
        {r.arquivo_tipo === "video" && r.tempo != null && (
          <span className="chip py-0" title="Instante do melhor quadro; o rosto aparece de … até …">
            vídeo · {r.tempo.toFixed(0)} s{r.inicio != null && r.fim != null ? ` (${r.inicio.toFixed(0)}–${r.fim.toFixed(0)} s)` : ""}
          </span>
        )}
        {r.faixa && (
          <span className={clsx("chip py-0", FAIXA[r.faixa].cor)} title={FAIXA[r.faixa].titulo}>
            semelhança {sim2(r.similaridade)} · {FAIXA[r.faixa].rotulo}
          </span>
        )}
        {r.fixo ? <span className="chip py-0">posto pelo analista</span> : null}
        {r.marca && <span className="chip py-0 text-warn">{MARCA[r.marca].rotulo}</span>}
        {(r.pessoa || r.grupo) && (
          <Link to={`/rostos?grupo=${r.grupo_id}`} className="chip py-0 text-accent hover:underline" onClick={onClose}>
            {r.pessoa ?? r.grupo}
          </Link>
        )}
      </div>
      {r.origens && (
        <div className="mt-3">
          <div className="label mb-1">Onde aparece</div>
          <Origens origens={r.origens} />
        </div>
      )}
      <div className="mt-4 flex flex-wrap items-center gap-1.5 border-t border-border pt-3">
        {(podeEditar || emPacote()) && !semBuscaDeRosto() && (
          <button
            className="btn px-2 py-1 text-xs"
            title="Mostrar as mídias em que este rosto aparece, junto com os demais filtros"
            onClick={() => {
              onClose();
              abrirFiltroRosto({ rostos: [r] });
            }}
          >
            <ScanFace className="size-3.5" /> Filtrar por este rosto
          </button>
        )}
        {onBuscar && (
          <button className="btn px-2 py-1 text-xs" onClick={() => onBuscar(r.id)}>
            <Search className="size-3.5" /> Buscar este rosto no caso
          </button>
        )}
        {podeEditar && (
          <>
            {r.grupo_id != null && (
              <button
                className="btn px-2 py-1 text-xs"
                disabled={fazer.isPending}
                onClick={() => fazer.mutate({ tipo: "mover", grupo: null })}
                title="Não volta a este grupo nos próximos agrupamentos"
              >
                <X className="size-3.5 text-danger" /> Não é esta pessoa
              </button>
            )}
            {grupos && grupos.length > 0 && (
              <span className="flex items-center gap-1">
                <select className="input max-w-52 py-1 text-xs" value={destino} onChange={(e) => setDestino(e.target.value)}>
                  <option value="">Pôr no grupo…</option>
                  {grupos
                    .filter((g) => g.id !== r.grupo_id)
                    .map((g) => (
                      <option key={g.id} value={g.id}>
                        {g.estado === "confirmada" && g.entidade ? `${g.entidade} (${g.rotulo})` : g.rotulo}
                      </option>
                    ))}
                </select>
                <button
                  className="btn px-2 py-1 text-xs"
                  disabled={!destino || fazer.isPending}
                  onClick={() => fazer.mutate({ tipo: "mover", grupo: Number(destino) })}
                >
                  Pôr
                </button>
              </span>
            )}
            <span className="ml-auto flex flex-wrap gap-1">
              {r.marca ? (
                <button className="btn px-2 py-1 text-xs" disabled={fazer.isPending} onClick={() => fazer.mutate({ tipo: "marcar", marca: null })}>
                  <Undo2 className="size-3.5" /> Tirar a marca
                </button>
              ) : (
                <>
                  <button
                    className="btn px-2 py-1 text-xs"
                    title={MARCA.nao_e_rosto.titulo}
                    onClick={() => fazer.mutate({ tipo: "marcar", marca: "nao_e_rosto" })}
                  >
                    <Ban className="size-3.5" /> Não é rosto
                  </button>
                  <button
                    className="btn px-2 py-1 text-xs"
                    title={MARCA.irrelevante.titulo}
                    onClick={() => fazer.mutate({ tipo: "marcar", marca: "irrelevante" })}
                  >
                    <EyeOff className="size-3.5" /> Irrelevante
                  </button>
                  <button className="btn px-2 py-1 text-xs" title={MARCA.menor.titulo} onClick={() => fazer.mutate({ tipo: "marcar", marca: "menor" })}>
                    <Baby className="size-3.5" /> Menor
                  </button>
                </>
              )}
            </span>
          </>
        )}
      </div>
    </Modal>
  );
}

// ─── Rostos de um item (gaveta do item) ──────────────────────────────────────

function RostosDoAnexo({ anexo }: { anexo: number }) {
  const nav = useNavigate();
  const [aberto, setAberto] = useState<Rosto | null>(null);
  const q = useQuery({
    queryKey: ["rostos-anexo", anexo],
    queryFn: () => api.get<RostosDoAnexo>(`/rostos/anexo/${anexo}`),
  });
  const rostos = q.data?.rostos ?? [];
  if (!rostos.length) return null;
  return (
    <>
      {rostos.map((r) => (
        <Miniatura
          key={r.id}
          r={r}
          tamanho="size-14"
          onClick={() => setAberto(r)}
          rodape={<span className={clsx(r.pessoa ? "text-ok" : "text-muted")}>{r.pessoa ?? r.grupo ?? (r.qualidade === "ruim" ? "—" : "sem grupo")}</span>}
        />
      ))}
      {aberto && <RostoModal r={aberto} anexo={anexo} onClose={() => setAberto(null)} onBuscar={(id) => nav(`/rostos?aba=busca&rosto=${id}`)} />}
    </>
  );
}

/** Rostos achados nas imagens e vídeos de um item, com o grupo (ou a pessoa confirmada) de cada um. */
export function RostosDoItem({ anexos }: { anexos: { id: number; tipo: string; tem_arquivo?: boolean }[] }) {
  const com = anexos.filter((n) => (n.tipo === "imagem" || n.tipo === "video") && n.tem_arquivo !== false);
  const q = useQuery({
    queryKey: ["rostos-anexo", "existe", com.map((n) => n.id).join(",")],
    queryFn: async () => {
      const r = await Promise.all(com.map((n) => api.get<RostosDoAnexo>(`/rostos/anexo/${n.id}`)));
      return r.some((x) => x.rostos.length);
    },
    enabled: com.length > 0,
  });
  if (!com.length || !q.data) return null;
  return (
    <div>
      <div className="mb-1 text-[0.6875rem] font-medium uppercase tracking-wider text-faint">Rostos</div>
      <div className="flex flex-wrap gap-1.5">
        {com.map((n) => (
          <RostosDoAnexo key={n.id} anexo={n.id} />
        ))}
      </div>
      <div className="mt-1 text-[0.625rem] text-faint">Pista para orientar a análise, não perícia de comparação facial.</div>
    </div>
  );
}
