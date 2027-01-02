import clsx from "clsx";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, ChevronDown, ChevronUp, FileText, Film, KeyRound, ScanText, Sparkles, UserPen } from "lucide-react";
import { useState } from "react";
import { api, urlQuadro } from "@/api/client";
import type { Anexo, Extracao, QuadroVideo, Tarefa, TipoExtracao } from "@/api/types";
import { TextoCortado } from "@/components/TextoCortado";
import { Carregando, Destaque, useToast } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { CATEGORIA_IMAGEM, dataHora, TIPO_IMAGEM, tiposDaImagem } from "@/lib/format";

export const ROTULO_EXTRACAO: Record<TipoExtracao, string> = {
  ocr: "Texto na imagem",
  documento: "Texto do documento",
  fala: "Fala do vídeo",
  descricao: "Descrição (IA)",
};

const ICONE: Record<TipoExtracao, typeof ScanText> = {
  ocr: ScanText,
  documento: FileText,
  fala: Film,
  descricao: Sparkles,
};

const STATUS_EXTRACAO: Record<string, string> = {
  ok: "com texto",
  vazia: "sem texto",
  miniatura: "só a miniatura",
  nao_suportado: "formato não suportado",
  ilegivel: "arquivo ilegível (corrompido)",
  protegido: "protegido por senha",
  erro: "falhou",
};

const ehAnalista = (e: Extracao) => e.versao === "analista";
const pct = (x: number | null) => (x == null ? null : `${Math.round(x * 100)}%`);

/** Motor e versão em linguagem de gente: "tesseract 5.3.4", "Whisper large-v3", "gemma4:12b (local)", "gpt-x (Azure)". */
export function motor(versao: string): string {
  if (versao === "analista") return "corrigido pelo analista";
  const [nome, ...resto] = versao.split(":");
  const v = resto.join(":");
  if (nome === "whisper") return `Whisper ${v}`;
  if (nome === "ollama") return `${v} (local)`;
  if (nome === "azure") return `${v} (Azure)`;
  if (nome === "openai_compat") return `${v} (API)`;
  return `${nome} ${v}`;
}

const mmss = (t: number) => {
  const s = Math.round(t);
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
};

/** Leva o vídeo do anexo (no balão da conversa) ao instante do quadro. */
function irPara(anexoId: number, t: number) {
  const v = document.getElementById(`video-anexo-${anexoId}`);
  if (v instanceof HTMLVideoElement) {
    v.currentTime = t;
    v.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }
}

/** Faixa com os quadros que a IA analisou; clicar leva o vídeo ao instante. */
export function QuadrosVideo({ anexoId, quadros, detalhe = false }: { anexoId: number; quadros: QuadroVideo[]; detalhe?: boolean }) {
  if (!quadros.length) return null;
  return (
    <div className={clsx("mt-1.5", detalhe ? "space-y-1.5" : "flex flex-wrap gap-1")}>
      {quadros.map((q, k) => {
        const img = (
          <button
            className="group relative shrink-0 overflow-hidden rounded border border-border bg-black"
            title={`${mmss(q.tempo)} — ${q.descricao}${q.ocr ? `\nTexto lido: ${q.ocr}` : ""}\nSHA-256 do quadro: ${q.sha256}\nClique para ir a este ponto do vídeo`}
            onClick={(ev) => {
              ev.stopPropagation();
              irPara(anexoId, q.tempo);
            }}
          >
            <img src={urlQuadro(anexoId, k, q.sha256)} alt={`quadro em ${mmss(q.tempo)}`} loading="lazy" className="h-16 w-auto max-w-28 object-contain" />
            <span className="absolute bottom-0 right-0 rounded-tl bg-black/70 px-1 font-mono text-[0.5625rem] text-white">{mmss(q.tempo)}</span>
          </button>
        );
        return detalhe ? (
          <div key={k} className="flex items-start gap-2">
            {img}
            <div className="min-w-0 text-[0.6875rem] leading-snug text-muted">
              <span className="font-mono text-faint">{mmss(q.tempo)}</span> {q.descricao || "—"}
              {q.ocr && (
                <div className="truncate text-faint" title={q.ocr}>
                  texto lido: {q.ocr}
                </div>
              )}
              <div className="truncate font-mono text-[0.625rem] text-faint" title={q.sha256}>
                SHA-256 {q.sha256}
              </div>
            </div>
          </div>
        ) : (
          <span key={k}>{img}</span>
        );
      })}
    </div>
  );
}

/** O que a IA de visão disse que a imagem é (foto, comprovante, captura de tela…), um chip por tipo: sempre sugestão. */
export function ChipsTipoImagem({ tipos, className }: { tipos: string[]; className?: string }) {
  return tipos.map((t) => (
    <span key={t} className={clsx("chip", className)} title="Tipo de imagem: sugestão da IA, confira com a imagem">
      {TIPO_IMAGEM[t] ?? t}
    </span>
  ));
}

/** Texto extraído de um anexo, recolhível, no balão da conversa. */
function Bloco({ e, termos }: { e: Extracao; termos: string[] }) {
  const [aberto, setAberto] = useState(false);
  const Icone = ICONE[e.tipo];
  const [completo, setCompleto] = useState<string | null>(null);
  const texto = completo ?? e.texto ?? "";
  const longo = texto.length > 280 || texto.split("\n").length > 4;
  const ia = e.tipo === "descricao" && !ehAnalista(e);
  const baixa = e.confianca != null && e.confianca < 0.6 && !ehAnalista(e);
  const tipos = tiposDaImagem(e.dados);
  return (
    <div
      className={clsx("max-w-md rounded-lg border px-2.5 py-1.5 text-xs", ia ? "border-accent-2/40 bg-accent-soft/40" : "border-border bg-surface-2/60")}
      onClick={(ev) => ev.stopPropagation()}
    >
      <div className="mb-0.5 flex items-center gap-1.5 text-[0.6875rem] text-faint">
        <Icone className="size-3.5 shrink-0" />
        <span className="font-medium text-muted">{e.dados?.video ? "Análise do vídeo (IA)" : ROTULO_EXTRACAO[e.tipo]}</span>
        {ia && (
          <span
            className="rounded bg-accent-soft px-1 text-[0.625rem] text-accent-2"
            title={
              e.dados?.video
                ? "Sugestão do modelo de visão a partir de alguns quadros e da fala transcrita, não calibrada: confira com o vídeo"
                : "Sugestão do modelo de visão, não calibrada: confira com a imagem"
            }
          >
            sugestão da IA
          </span>
        )}
        {ehAnalista(e) && (
          <span className="inline-flex items-center gap-0.5 text-ok" title="Texto corrigido pelo analista">
            <UserPen className="size-3" /> corrigido
          </span>
        )}
        {baixa && (
          <span className="text-warn" title="Confiança média baixa: leitura pode ter erros">
            confiança {pct(e.confianca)}
          </span>
        )}
        {longo && (
          <button className="ml-auto inline-flex items-center gap-0.5 hover:text-text" onClick={() => setAberto(!aberto)}>
            {aberto ? <ChevronUp className="size-3" /> : <ChevronDown className="size-3" />}
            {aberto ? "menos" : "tudo"}
          </button>
        )}
      </div>
      <div className={clsx("whitespace-pre-wrap leading-relaxed text-text/90", !aberto && longo && "line-clamp-4")}>
        <Destaque texto={texto} termos={termos} />
      </div>
      {!!e.texto_total && completo == null && (
        <TextoCortado
          anexoId={e.anexo_id}
          tipo={e.tipo}
          total={e.texto_total}
          aoCarregar={(t) => {
            setCompleto(t);
            setAberto(true);
          }}
        />
      )}
      {e.tipo === "descricao" && !!(e.dados?.itens?.length || tipos.length) && (
        <div className="mt-1 flex flex-wrap gap-1">
          <ChipsTipoImagem tipos={tipos} className="text-[0.625rem]" />
          {e.dados?.itens?.map((i, k) => (
            <span
              key={k}
              className={clsx("chip text-[0.625rem]", i.instantes?.length && "cursor-pointer")}
              title={i.detalhe + (i.instantes?.length ? ` (${i.instantes.map(mmss).join(", ")})` : "")}
              onClick={() => i.instantes?.length && irPara(e.anexo_id, i.instantes[0])}
            >
              {CATEGORIA_IMAGEM[i.categoria] ?? i.categoria}
              {!!i.instantes?.length && ` ${mmss(i.instantes[0])}`}
            </span>
          ))}
        </div>
      )}
      {e.tipo === "descricao" && e.dados?.video && <QuadrosVideo anexoId={e.anexo_id} quadros={e.dados.quadros ?? []} />}
    </div>
  );
}

/** Textos em uso de um anexo (balão). Miniatura ganha só uma nota discreta. */
export function TextoExtraido({ n, termos = [] }: { n: Anexo; termos?: string[] }) {
  const ext = n.extracoes ?? [];
  const comTexto = ext.filter((e) => e.status === "ok" && e.texto);
  if (!comTexto.length) {
    if (ext.some((e) => e.status === "miniatura"))
      return (
        <div className="text-[0.6875rem] text-faint" title="O arquivo extraído é só a prévia do WhatsApp: não há o que ler">
          só a miniatura: sem texto legível
        </div>
      );
    if (ext.some((e) => e.status === "ilegivel"))
      return (
        <div className="text-[0.6875rem] text-faint" title="O arquivo extraído está corrompido ou truncado: nenhum motor consegue ler">
          arquivo ilegível (corrompido ou truncado)
        </div>
      );
    return null;
  }
  return (
    <div className="space-y-1">
      {comTexto.map((e) => (
        <Bloco key={e.id} e={e} termos={termos} />
      ))}
    </div>
  );
}

// ─── Painel do item: versões, proveniência e correção ───────────────────────

function Proveniencia({ e }: { e: Extracao }) {
  const d = e.dados ?? {};
  const partes = [
    motor(e.versao),
    e.confianca != null && !ehAnalista(e) ? `confiança ${pct(e.confianca)}` : null,
    e.status === "protegido" && d.aberto ? "senha já conhecida (sem leitor de texto para este formato)" : (STATUS_EXTRACAO[e.status] ?? e.status),
    d.paginas ? `${d.paginas} página(s)` : null,
    d.paginas_ocr?.length ? `OCR nas páginas ${d.paginas_ocr.join(", ")}` : null,
    d.paginas_sem_ocr?.length ? `páginas sem OCR (limite): ${d.paginas_sem_ocr.join(", ")}` : null,
    d.largura ? `${d.largura}×${d.altura} px` : null,
    d.sem_trilha_de_audio ? "vídeo sem som" : null,
    d.video && d.quadros ? `${d.quadros.length} quadro(s) + OCR + fala` : null,
    e.herdado_de ? `mesmo arquivo do anexo #${e.herdado_de}` : null,
    `${dataHora(e.criado_em)}${e.criado_por ? ` por ${e.criado_por}` : ""}`,
  ].filter(Boolean);
  return (
    <div className="text-[0.6875rem] text-faint">
      {partes.join(" · ")}
      {d.suspeita && <div className="text-warn">{d.suspeita}</div>}
      {d.erro && <div className="text-danger">{d.erro}</div>}
      {e.arquivo_sha256 && (
        <div className="truncate font-mono" title={`SHA-256 do arquivo lido: ${e.arquivo_sha256}`}>
          SHA-256 {e.arquivo_sha256}
        </div>
      )}
    </div>
  );
}

/** Testa uma senha neste item: fica na fila, como qualquer tarefa (o texto, se abrir, sai lido na mesma rodada). */
function InformarSenhaItem({ anexoId }: { anexoId: number }) {
  const [senha, setSenha] = useState("");
  const toast = useToast();
  const aplicar = useMutation({
    mutationFn: () => api.post<Tarefa>("/tarefas", { operacao: "aplicar_senha", parametros: { anexo_id: anexoId, senhas: [senha] } }),
    onSuccess: (t) => {
      toast(`Na fila: ${t.titulo}`);
      setSenha("");
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  return (
    <form
      className="flex items-center gap-1.5"
      onSubmit={(e) => {
        e.preventDefault();
        if (senha) aplicar.mutate();
      }}
    >
      <input type="password" className="input h-7 flex-1 text-xs" placeholder="senha deste arquivo" value={senha} onChange={(e) => setSenha(e.target.value)} />
      <button className="btn px-2 py-1 text-xs" type="submit" disabled={!senha || aplicar.isPending}>
        <KeyRound className="size-3" /> Testar
      </button>
    </form>
  );
}

function Tipo({ anexoId, audioId, tipo, versoes }: { anexoId: number; audioId: number; tipo: TipoExtracao; versoes: Extracao[] }) {
  const { podeEditar } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const atual = versoes.find((v) => v.em_uso) ?? versoes[0];
  const [editando, setEditando] = useState(false);
  const [texto, setTexto] = useState(atual.texto ?? "");
  const [outras, setOutras] = useState(false);
  const atualizar = () => {
    qc.invalidateQueries({ queryKey: ["extracoes", anexoId] });
    qc.invalidateQueries({ queryKey: ["audio", audioId] });
    qc.invalidateQueries({ queryKey: ["conversa"] });
    qc.invalidateQueries({ queryKey: ["audios"] });
  };
  const salvar = useMutation({
    mutationFn: () => api.put(`/anexos/${anexoId}/extracoes/${tipo}`, { texto }),
    onSuccess: () => {
      setEditando(false);
      atualizar();
      toast("Texto corrigido. A versão do motor continua guardada.");
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  const usar = useMutation({
    mutationFn: (versao: string) => api.post(`/anexos/${anexoId}/extracoes/${tipo}/usar`, { versao }),
    onSuccess: atualizar,
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  const Icone = ICONE[tipo];
  const resto = versoes.filter((v) => v.id !== atual.id);
  // Da versão do modelo (a em uso vem primeiro), como no filtro: o texto corrigido pelo analista não tem o tipo.
  const tiposImagem = tipo === "descricao" ? tiposDaImagem(versoes.find((v) => !ehAnalista(v) && v.status === "ok")?.dados) : [];
  return (
    <div className="space-y-1.5 border-t border-border/60 pt-2">
      <div className="flex items-center gap-1.5 text-[0.6875rem] font-medium text-muted">
        <Icone className="size-3.5" /> {versoes.some((v) => v.dados?.video) ? "Análise do vídeo (IA)" : ROTULO_EXTRACAO[tipo]}
        {tipo === "descricao" && !ehAnalista(atual) && <span className="font-normal text-accent-2">· sugestão da IA, revisar</span>}
        {podeEditar && !editando && atual.status !== "miniatura" && (
          <button
            className="ml-auto font-normal text-faint hover:text-text"
            onClick={() => {
              setTexto(atual.texto ?? "");
              setEditando(true);
            }}
          >
            corrigir
          </button>
        )}
      </div>
      {editando ? (
        <div className="space-y-1.5">
          <textarea className="input min-h-28 w-full font-sans text-xs" value={texto} onChange={(e) => setTexto(e.target.value)} autoFocus />
          <div className="flex justify-end gap-1.5">
            <button className="btn px-2 py-1 text-xs" onClick={() => setEditando(false)}>
              Cancelar
            </button>
            <button className="btn btn-primary px-2 py-1 text-xs" disabled={salvar.isPending} onClick={() => salvar.mutate()}>
              <Check className="size-3.5" /> Salvar correção
            </button>
          </div>
        </div>
      ) : atual.texto ? (
        <div className="max-h-60 overflow-y-auto whitespace-pre-wrap rounded bg-surface-2/60 px-2 py-1.5 text-xs leading-relaxed">{atual.texto}</div>
      ) : null}
      {tiposImagem.length > 0 && (
        <div className="text-[0.6875rem] text-muted">Tipo de imagem (sugestão da IA): {tiposImagem.map((t) => TIPO_IMAGEM[t] ?? t).join(" · ")}</div>
      )}
      <Proveniencia e={atual} />
      {podeEditar && atual.status === "protegido" && !atual.dados?.aberto && <InformarSenhaItem anexoId={anexoId} />}
      {(() => {
        const comQuadros = versoes.find((v) => v.dados?.video && v.dados.quadros?.length);
        return comQuadros ? (
          <div className="rounded border border-border/60 px-2 py-1.5">
            <div className="mb-1 text-[0.6875rem] text-faint">Quadros analisados pela IA (o mais nítido de cada trecho; clique para ir ao ponto do vídeo)</div>
            <QuadrosVideo anexoId={anexoId} quadros={comQuadros.dados!.quadros!} detalhe />
          </div>
        ) : null;
      })()}
      {resto.length > 0 && (
        <button className="text-[0.6875rem] text-faint hover:text-text" onClick={() => setOutras(!outras)}>
          {outras ? "ocultar" : "ver"} outras versões ({resto.length})
        </button>
      )}
      {outras &&
        resto.map((v) => (
          <div key={v.id} className="rounded border border-dashed border-border px-2 py-1.5">
            {v.texto && <div className="mb-1 line-clamp-6 whitespace-pre-wrap text-xs text-muted">{v.texto}</div>}
            <Proveniencia e={v} />
            {podeEditar && (
              <button className="mt-1 text-[0.6875rem] text-accent-2 hover:underline" disabled={usar.isPending} onClick={() => usar.mutate(v.versao)}>
                usar esta versão
              </button>
            )}
          </div>
        ))}
    </div>
  );
}

/** Todas as extrações de um anexo, com proveniência, correção e escolha da versão em uso. */
export function ExtracoesAnexo({ n, audioId }: { n: Anexo; audioId: number }) {
  const { data, isLoading } = useQuery({
    queryKey: ["extracoes", n.id],
    queryFn: () => api.get<{ extracoes: Extracao[] }>(`/anexos/${n.id}/extracoes`),
  });
  if (isLoading) return <Carregando texto="" />;
  const lista = data?.extracoes ?? [];
  if (!lista.length) return <div className="mt-1 text-[0.6875rem] text-faint">Texto ainda não extraído (Fontes → Extrair texto das mídias).</div>;
  const tipos = [...new Set(lista.map((e) => e.tipo))];
  return (
    <div className="mt-2 space-y-2">
      {tipos.map((t) => (
        <Tipo key={t} anexoId={n.id} audioId={audioId} tipo={t} versoes={lista.filter((e) => e.tipo === t)} />
      ))}
    </div>
  );
}
