import clsx from "clsx";
import { useMutation, useQueries, useQuery } from "@tanstack/react-query";
import { ClipboardPaste, ScanFace, Upload } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { api, urlBuscaRosto, urlImagemAnexo, urlRosto, urlRostoEnviado } from "@/api/client";
import type { FiltroRostos, FotoEnviada, Rosto, RostosDoAnexo } from "@/api/types";
import { Miniatura, msgErro, useInvalidarRostos } from "@/components/Rostos";
import { Modal, useToast } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { usePC } from "@/lib/celular";
import type { Filtros } from "@/lib/filtros";
import { dataHora, num } from "@/lib/format";
import { emPacote } from "@/lib/pacote";

// Filtro por rosto, como o "rostos semelhantes" do IPED: escolhem-se um ou mais rostos (de um item ou de uma foto
// externa) e a lista passa a mostrar só as mídias em que aparecem, das mais às menos parecidas, junto com os demais
// filtros. A janela abre por evento (``abrirFiltroRosto``), de qualquer página; quem a desenha é ``FiltroRostoHost``.

/** De onde vêm os rostos a escolher; sem nada, uma foto externa. */
export interface AlvoRosto {
  anexos?: { id: number; tipo: string; nome?: string | null; mime?: string | null }[];
  rostos?: Pick<Rosto, "id" | "qualidade" | "marca">[];
}

const EVENTO = "kinsight:filtro-rosto";
export const abrirFiltroRosto = (alvo: AlvoRosto = {}) => window.dispatchEvent(new CustomEvent<AlvoRosto>(EVENTO, { detail: alvo }));

/** Páginas que já têm filtros na URL: o filtro entra nelas; de outra página, abre a Análise (no celular, o Explorador). */
const COM_FILTROS = ["/analise", "/explorar", "/painel", "/rede"];
const COM_ORDEM = ["/analise", "/explorar"];
const ORDEM_ANTES = "kinsight.rostos.ordem";
export const MINIMO_PADRAO = 45;

/** Semelhança (0 a 1) na escala de 0 a 100, como o IPED. */
export const pontos = (x: number) => Math.round(x * 100);
const faixaDe = (m: number) => (m >= 55 ? "alta" : m >= 45 ? "provável para cima" : "fraca para cima: confira com cuidado");

export function temFiltroRosto(f: Filtros) {
  return !!(f.rostos || f.e_rostos);
}

/** Uma vez por aplicação (no Layout): a janela do filtro e a volta à ordem anterior quando o filtro é tirado. */
export function FiltroRostoHost() {
  const [alvo, setAlvo] = useState<AlvoRosto | null>(null);
  const [sp, setSp] = useSearchParams();

  useEffect(() => {
    const abrir = (e: Event) => setAlvo((e as CustomEvent<AlvoRosto>).detail);
    window.addEventListener(EVENTO, abrir);
    return () => window.removeEventListener(EVENTO, abrir);
  }, []);

  // Sem filtro de rosto não há o que ordenar por semelhança: volta a ordem de antes (✕, Limpar, outro filtro salvo…).
  const orfa = sp.get("ordem") === "similaridade" && !sp.get("rostos") && !sp.get("e_rostos");
  useEffect(() => {
    if (!orfa) return;
    let antes: { ordem: string | null; dir: string | null } = { ordem: null, dir: null };
    try {
      antes = JSON.parse(sessionStorage.getItem(ORDEM_ANTES) ?? "null") ?? antes;
    } catch {
      /* sem armazenamento: volta à ordem padrão */
    }
    setSp(
      (p) => {
        const n = new URLSearchParams(p);
        for (const [k, v] of [
          ["ordem", antes.ordem],
          ["dir", antes.dir],
        ] as const) {
          if (v) n.set(k, v);
          else n.delete(k);
        }
        return n;
      },
      { replace: true },
    );
  }, [orfa, setSp]);

  if (!alvo || emPacote()) return null;
  return <Janela alvo={alvo} onClose={() => setAlvo(null)} />;
}

// ─── Janela ──────────────────────────────────────────────────────────────────

/** Aplica o filtro (os ids das buscas registradas) e ordena por semelhança. */
function useAplicar() {
  const { pathname, search } = useLocation();
  const nav = useNavigate();
  const pc = usePC();
  return (ids: number[], todos: boolean) => {
    const aqui = COM_FILTROS.some((c) => pathname.startsWith(c));
    const destino = aqui ? pathname : pc ? "/analise" : "/explorar";
    const p = new URLSearchParams(aqui ? search : "");
    p.delete("rostos");
    p.delete("e_rostos");
    p.set(todos ? "e_rostos" : "rostos", ids.join(","));
    if (COM_ORDEM.some((c) => destino.startsWith(c))) {
      if (p.get("ordem") !== "similaridade") {
        try {
          sessionStorage.setItem(ORDEM_ANTES, JSON.stringify({ ordem: p.get("ordem"), dir: p.get("dir") }));
        } catch {
          /* sem armazenamento: depois volta à ordem padrão */
        }
      }
      p.set("ordem", "similaridade");
      p.set("dir", "desc");
    }
    nav({ pathname: destino, search: `?${p}` }, { replace: aqui });
  };
}

/**
 * A imagem colada vira arquivo. O que vem de um print ou de "copiar imagem" não tem nome de verdade ("image.png" ou
 * nenhum), e o nome fica no registro da busca: diz-se que foi colada.
 */
export function arquivoColado(dados: Blob, nome = "") {
  if (nome && !/^image\.\w+$/i.test(nome)) return new File([dados], nome, { type: dados.type });
  return new File([dados], `imagem colada.${dados.type.split("/")[1] || "png"}`, { type: dados.type });
}

/** Um rosto a escolher: o número dele (no caso ou na foto enviada) e como desenhá-lo. */
type Opcao = { chave: number; caixa?: number[]; miniatura: string; rosto?: Pick<Rosto, "id" | "qualidade" | "marca"> };

/** A imagem com um retângulo em cada rosto: clicar liga e desliga. ``reserva`` se o navegador não abre a imagem. */
function ImagemComRostos({
  src,
  opcoes,
  ligado,
  alternar,
  reserva,
}: {
  src: string;
  opcoes: Opcao[];
  ligado: (chave: number) => boolean;
  alternar: (chave: number) => void;
  reserva: React.ReactNode;
}) {
  const [falhou, setFalhou] = useState(false);
  if (falhou) return <>{reserva}</>;
  return (
    <div className="relative mx-auto w-fit">
      <img src={src} alt="" className="max-h-[45vh] max-w-full rounded-lg" onError={() => setFalhou(true)} />
      {opcoes.map((o, i) => (
        <button
          key={o.chave}
          type="button"
          aria-pressed={ligado(o.chave)}
          aria-label={`Rosto ${i + 1} da imagem`}
          onClick={() => alternar(o.chave)}
          className={clsx("absolute rounded border-2", ligado(o.chave) ? "border-danger" : "border-dashed border-white/80 bg-black/45")}
          style={{
            left: `${o.caixa![0] * 100}%`,
            top: `${o.caixa![1] * 100}%`,
            width: `${(o.caixa![2] - o.caixa![0]) * 100}%`,
            height: `${(o.caixa![3] - o.caixa![1]) * 100}%`,
          }}
        />
      ))}
    </div>
  );
}

function Recortes({ opcoes, ligado, alternar }: { opcoes: Opcao[]; ligado: (chave: number) => boolean; alternar: (chave: number) => void }) {
  return (
    <div className="flex flex-wrap justify-center gap-2">
      {opcoes.map((o, i) =>
        o.rosto ? (
          <Miniatura key={o.chave} r={o.rosto} selecionado={ligado(o.chave)} onClick={() => alternar(o.chave)} />
        ) : (
          <button
            key={o.chave}
            type="button"
            aria-pressed={ligado(o.chave)}
            aria-label={`Rosto ${i + 1} da imagem`}
            onClick={() => alternar(o.chave)}
            className={clsx("overflow-hidden rounded-lg border", ligado(o.chave) ? "border-accent ring-2 ring-accent/40" : "border-border opacity-50")}
          >
            <img src={o.miniatura} alt="" className="size-20 object-cover" />
          </button>
        ),
      )}
    </div>
  );
}

function Janela({ alvo, onClose }: { alvo: AlvoRosto; onClose: () => void }) {
  const { podeEditar } = useAuth();
  const toast = useToast();
  const invalidar = useInvalidarRostos();
  const aplicar = useAplicar();
  const arquivo = useRef<HTMLInputElement>(null);
  const [externa, setExterna] = useState(!alvo.anexos && !alvo.rostos);
  const [foto, setFoto] = useState<(FotoEnviada & { url: string }) | null>(null);
  // Todos começam ligados (como no IPED): guarda-se o que foi desligado.
  const [fora, setFora] = useState<Set<number>>(new Set());
  const [minimo, setMinimo] = useState(MINIMO_PADRAO);
  const [todos, setTodos] = useState(false);
  const [motivo, setMotivo] = useState("");

  const url = foto?.url;
  useEffect(() => () => void (url && URL.revokeObjectURL?.(url)), [url]);

  const anexos = (alvo.anexos ?? []).filter((n) => n.tipo === "imagem" || n.tipo === "video");
  const exames = useQueries({
    queries: anexos.map((n) => ({ queryKey: ["rostos-anexo", n.id], queryFn: () => api.get<RostosDoAnexo>(`/rostos/anexo/${n.id}`) })),
  });

  const grupos: { anexo?: (typeof anexos)[number]; opcoes: Opcao[] }[] = externa
    ? foto
      ? [{ opcoes: foto.rostos.map((r) => ({ chave: r.seq, caixa: r.caixa, miniatura: urlRostoEnviado(foto.sha256, r.seq) })) }]
      : []
    : alvo.rostos
      ? [{ opcoes: alvo.rostos.map((r) => ({ chave: r.id, miniatura: urlRosto(r.id), rosto: r })) }]
      : anexos.map((anexo, i) => ({
          anexo,
          opcoes: (exames[i]?.data?.rostos ?? []).map((r) => ({ chave: r.id, caixa: r.caixa, miniatura: urlRosto(r.id), rosto: r })),
        }));
  const chaves = [...new Set(grupos.flatMap((g) => g.opcoes.map((o) => o.chave)))];
  const escolhidos = chaves.filter((c) => !fora.has(c));
  const ligado = (c: number) => !fora.has(c);
  const alternar = (c: number) =>
    setFora((s) => {
      const n = new Set(s);
      if (n.has(c)) n.delete(c);
      else n.add(c);
      return n;
    });
  const carregando = !externa && exames.some((q) => q.isLoading);
  const naoExaminada = !externa && !alvo.rostos && !carregando && !chaves.length && exames.every((q) => !q.data?.exame);

  const enviar = useMutation({
    mutationFn: async (f: File) => ({ ...(await api.enviar<FotoEnviada>("/rostos/busca/foto", f, { nome: f.name })), url: URL.createObjectURL?.(f) ?? "" }),
    onSuccess: (r) => {
      setFoto(r);
      setFora(new Set());
      if (!r.rostos.length) toast("Nenhum rosto encontrado nesta foto", "erro");
    },
    onError: (e) => toast(msgErro(e), "erro"),
  });
  const filtrar = useMutation({
    mutationFn: () =>
      api.post<FiltroRostos>("/rostos/filtro", {
        ...(externa ? { foto: { sha256: foto!.sha256, nome: foto!.nome, seqs: escolhidos } } : { rostos: escolhidos }),
        minimo: minimo / 100,
        motivo: motivo.trim() || null,
      }),
    onSuccess: (r) => {
      invalidar();
      onClose();
      aplicar(
        r.itens.map((i) => i.id),
        todos && r.itens.length > 1,
      );
    },
    onError: (e) => toast(msgErro(e), "erro"),
  });
  const escolher = (f: File | undefined) => f && enviar.mutate(f);

  // Colar vale na janela inteira, também quando ela abriu de um item: passa a valer a foto colada. Texto colado no
  // motivo segue normal, porque só a imagem é tomada aqui.
  const usarColada = (f: File) => {
    if (enviar.isPending) return;
    if (!externa) {
      setExterna(true);
      setFora(new Set());
    }
    enviar.mutate(f);
  };
  const colada = useRef(usarColada);
  colada.current = usarColada;
  useEffect(() => {
    if (!podeEditar) return;
    const colar = (e: ClipboardEvent) => {
      const img = [...(e.clipboardData?.files ?? [])].find((f) => f.type.startsWith("image/"));
      if (!img) return;
      e.preventDefault();
      colada.current(arquivoColado(img, img.name));
    };
    document.addEventListener("paste", colar);
    return () => document.removeEventListener("paste", colar);
  }, [podeEditar]);

  // O botão é para quem não tem Ctrl+V (celular). Só existe em página segura (https ou localhost).
  const podeLerAreaDeTransferencia = !!navigator.clipboard?.read;
  const colarPeloBotao = async () => {
    try {
      for (const item of await navigator.clipboard.read()) {
        const tipo = item.types.find((t) => t.startsWith("image/"));
        if (tipo) return usarColada(arquivoColado(await item.getType(tipo)));
      }
      toast("Não há imagem na área de transferência", "erro");
    } catch {
      toast("O navegador não deixou ler a área de transferência: use Ctrl+V", "erro");
    }
  };

  return (
    <Modal titulo="Filtrar por rosto" onClose={onClose} largura="max-w-3xl">
      {!podeEditar ? (
        <p className="text-sm text-muted">Seu acesso a este caso é só de leitura: filtrar por um rosto grava o registro da busca no caso.</p>
      ) : (
        <div className="space-y-4">
          {externa && (
            <div
              className="flex cursor-pointer flex-col items-center gap-1 rounded-xl border-2 border-dashed border-border px-4 py-4 text-sm text-muted hover:border-accent"
              onClick={() => arquivo.current?.click()}
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => {
                e.preventDefault();
                escolher(e.dataTransfer.files[0]);
              }}
            >
              <Upload className="size-5" />
              {enviar.isPending ? "Procurando rostos na foto…" : foto ? "Trocar a foto" : "Arraste uma foto aqui, cole com Ctrl+V ou clique para escolher"}
              <span className="text-xs text-faint">A foto fica guardada no caso com o SHA-256.</span>
              <input ref={arquivo} type="file" accept="image/*" className="hidden" aria-label="Foto externa" onChange={(e) => escolher(e.target.files?.[0])} />
              {podeLerAreaDeTransferencia && (
                <button
                  type="button"
                  className="btn mt-1 px-2 py-1 text-xs"
                  disabled={enviar.isPending}
                  onClick={(e) => {
                    e.stopPropagation(); // o clique na área abre a escolha de arquivo
                    void colarPeloBotao();
                  }}
                >
                  <ClipboardPaste className="size-3.5" /> Colar imagem
                </button>
              )}
            </div>
          )}
          {carregando && <p className="text-sm text-muted">Procurando os rostos do item…</p>}
          {naoExaminada && <p className="text-sm text-muted">Esta mídia ainda não foi examinada: rode "Processar…" › Rostos.</p>}
          {!externa && !carregando && !naoExaminada && !chaves.length && <p className="text-sm text-muted">Nenhum rosto detectado.</p>}
          {grupos.map((g, i) => {
            if (!g.opcoes.length) return null;
            const recortes = <Recortes opcoes={g.opcoes} ligado={ligado} alternar={alternar} />;
            const src = externa ? foto!.url : g.anexo?.tipo === "imagem" ? urlImagemAnexo(g.anexo) : null;
            return src ? (
              <ImagemComRostos key={src} src={src} opcoes={g.opcoes} ligado={ligado} alternar={alternar} reserva={recortes} />
            ) : (
              <div key={g.anexo?.id ?? i}>{recortes}</div>
            );
          })}
          {chaves.length > 0 && (
            <>
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <button type="button" className="btn px-2 py-0.5 text-xs" onClick={() => setFora(new Set())}>
                  Todos
                </button>
                <button type="button" className="btn px-2 py-0.5 text-xs" onClick={() => setFora(new Set(chaves))}>
                  Nenhum
                </button>
                <span className="text-muted">
                  Rostos selecionados: {num(escolhidos.length)}/{num(chaves.length)}
                </span>
              </div>
              <label className="block text-sm">
                <div className="label mb-1">
                  Semelhança mínima: {minimo} ({faixaDe(minimo)})
                </div>
                <input
                  type="range"
                  min={30}
                  max={95}
                  step={5}
                  value={minimo}
                  onChange={(e) => setMinimo(Number(e.target.value))}
                  className="w-full accent-[var(--accent)]"
                  aria-label="Semelhança mínima"
                />
              </label>
              <div className="flex flex-wrap gap-4 text-sm" role="radiogroup" aria-label="Como combinar os rostos">
                <label className="flex items-center gap-1.5">
                  <input type="radio" checked={!todos || escolhidos.length < 2} onChange={() => setTodos(false)} />
                  Ao menos um rosto selecionado
                </label>
                <label className={clsx("flex items-center gap-1.5", escolhidos.length < 2 && "opacity-50")}>
                  <input type="radio" disabled={escolhidos.length < 2} checked={todos && escolhidos.length >= 2} onChange={() => setTodos(true)} />
                  Todos os rostos selecionados
                </label>
              </div>
              <input
                className="input w-full py-1 text-sm"
                maxLength={2000}
                placeholder="Motivo da busca (fica registrado; opcional)"
                value={motivo}
                onChange={(e) => setMotivo(e.target.value)}
              />
              {escolhidos.length > 30 && <p className="text-xs text-danger">No máximo 30 rostos por filtro.</p>}
            </>
          )}
          <div className="flex flex-wrap items-center gap-2 border-t border-border pt-3">
            {!externa && (
              <button
                type="button"
                className="btn px-2 py-1 text-xs"
                onClick={() => {
                  setExterna(true);
                  setFora(new Set());
                }}
              >
                <Upload className="size-3.5" /> Usar um rosto externo…
              </button>
            )}
            <span className="text-xs text-faint">Pista para orientar a análise, não perícia de comparação facial.</span>
            <button
              type="button"
              className="btn btn-primary ml-auto"
              disabled={!escolhidos.length || escolhidos.length > 30 || filtrar.isPending}
              onClick={() => filtrar.mutate()}
            >
              <ScanFace className="size-4" /> {filtrar.isPending ? "Filtrando…" : "Filtrar"}
            </button>
          </div>
        </div>
      )}
    </Modal>
  );
}

// ─── Na barra de filtros ─────────────────────────────────────────────────────

/** "Rosto…" da barra de filtros: o filtro a partir de uma foto externa. */
export function BotaoRosto() {
  const { podeEditar } = useAuth();
  if (emPacote()) return null;
  return (
    <button
      type="button"
      className="btn"
      disabled={!podeEditar}
      title={podeEditar ? "Filtrar pelas mídias em que aparece o rosto de uma foto" : "Precisa de acesso de escrita no caso"}
      onClick={() => abrirFiltroRosto()}
    >
      <ScanFace className="size-4" /> Rosto
    </button>
  );
}

/** O valor do filtro por rosto nos chips e no painel Filtros: as miniaturas, o mínimo e como combinam. */
export function ReferenciasRosto({ filtros }: { filtros: Filtros }) {
  const ids = [filtros.rostos, filtros.e_rostos].filter(Boolean).join(",");
  const q = useQuery({ queryKey: ["rosto-filtro", ids], queryFn: () => api.get<FiltroRostos>("/rostos/filtro", { ids }), enabled: !!ids });
  if (!q.data) return <span>…</span>;
  const { itens } = q.data;
  if (!itens.length) return <span>busca não encontrada</span>;
  const varios = itens.length > 1;
  return (
    <span className="inline-flex flex-wrap items-center gap-1 align-middle">
      {itens.map((r) => (
        <span
          key={r.id}
          title={`Busca #${r.id}: ${r.descricao}\n${dataHora(r.criado_em)} · ${r.usuario ?? "—"} · ${num(r.n_resultados)} rostos parecidos${r.cortado ? " (lista cortada no limite)" : ""}`}
        >
          {r.origem === "rosto" && r.rosto_id ? (
            <img src={urlRosto(r.rosto_id)} alt={`rosto ${r.rosto_id}`} className="size-6 rounded border border-danger object-cover" />
          ) : r.tem_recorte ? (
            <img src={urlBuscaRosto(r.id, "recorte")} alt="rosto da foto" className="size-6 rounded border border-danger object-cover" />
          ) : (
            <span>busca #{r.id}</span>
          )}
        </span>
      ))}
      <span>
        {varios ? `${filtros.e_rostos ? "todos" : "ao menos um"} · ` : ""}≥ {pontos(itens[0].minimo)}
      </span>
    </span>
  );
}
