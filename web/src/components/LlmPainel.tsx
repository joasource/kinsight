import clsx from "clsx";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, CircleSlash, EyeOff, Info, Pencil, Plus, Quote, RotateCcw, Sparkles, TriangleAlert, X } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import type { LlmResultado } from "@/api/types";
import { useAtalhos, useTecla } from "@/lib/atalhos";
import { useAuth } from "@/lib/auth";
import { dataHora, RELEVANCIA } from "@/lib/format";
import { rotuloChave, TIPO_ENTIDADE, TRIAGEM, useCategorias } from "@/lib/llm";
import { VersoesClassificacao } from "./Processar";
import { useToast } from "./ui";

export type AcaoTriagem = { acao: "confirmar" | "ajustar" | "descartar" | "desfazer"; relevancia?: number };

export function useTriagem(ids: number[] | number, aoConcluir?: () => void) {
  const qc = useQueryClient();
  const toast = useToast();
  return useMutation({
    mutationFn: (b: AcaoTriagem) => (Array.isArray(ids) ? api.post("/audios/triagem", { ids, ...b }) : api.post(`/audios/${ids}/triagem`, b)),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["audio"] });
      qc.invalidateQueries({ queryKey: ["audios"] });
      qc.invalidateQueries({ queryKey: ["triagem"] });
      qc.invalidateQueries({ queryKey: ["llm-resumo"] });
      qc.invalidateQueries({ queryKey: ["conversa"] });
      aoConcluir?.();
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
}

export type AjusteIA = {
  campo: "categoria" | "mencao" | "resumo";
  acao: "remover" | "adicionar" | "substituir" | "desfazer";
  tipo?: string;
  valor?: string;
};

/** Tirar, pôr ou trocar categoria, menção e resumo da análise por IA (vale sobre as reanálises). */
export function useAjusteIA(id: number) {
  const qc = useQueryClient();
  const toast = useToast();
  return useMutation({
    mutationFn: (b: AjusteIA) => api.put(`/audios/${id}/llm/ajustes`, b),
    onSuccess: () => {
      for (const k of ["audio", "audios", "triagem", "llm-resumo", "conversa"]) qc.invalidateQueries({ queryKey: [k] });
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
}

/** Chip com ✕ para tirar o que a IA sugeriu. */
function ChipTirar({ children, onTirar, titulo, desativado }: { children: React.ReactNode; onTirar?: () => void; titulo: string; desativado?: boolean }) {
  return (
    <span className="inline-flex items-center">
      {children}
      {onTirar && (
        <button
          type="button"
          className="-ml-1 rounded-full p-0.5 text-faint hover:text-danger"
          title={titulo}
          aria-label={titulo}
          onClick={onTirar}
          disabled={desativado}
        >
          <X className="size-3" />
        </button>
      )}
    </span>
  );
}

function AdicionarCategoria({ llm, id }: { llm: LlmResultado; id: number }) {
  const { lista } = useCategorias();
  const aj = useAjusteIA(id);
  const livres = lista.filter((c) => !llm.categorias.includes(c.chave));
  if (!livres.length) return null;
  return (
    <select
      className="input w-auto py-0.5 text-[0.6875rem]"
      aria-label="Acrescentar categoria"
      value=""
      disabled={aj.isPending}
      onChange={(e) => e.target.value && aj.mutate({ campo: "categoria", acao: "adicionar", valor: e.target.value })}
    >
      <option value="">+ categoria</option>
      {livres.map((c) => (
        <option key={c.chave} value={c.chave}>
          {rotuloChave(c.chave)}
        </option>
      ))}
    </select>
  );
}

function AdicionarMencao({ id }: { id: number }) {
  const aj = useAjusteIA(id);
  const [aberto, setAberto] = useState(false);
  const [tipo, setTipo] = useState("pessoa");
  const [valor, setValor] = useState("");
  if (!aberto)
    return (
      <button type="button" className="chip text-[0.6875rem] text-muted hover:text-text" onClick={() => setAberto(true)}>
        <Plus className="size-3" /> menção
      </button>
    );
  const salvar = () => {
    if (!valor.trim()) return;
    aj.mutate({ campo: "mencao", acao: "adicionar", tipo, valor }, { onSuccess: () => (setValor(""), setAberto(false)) });
  };
  return (
    <span className="inline-flex items-center gap-1">
      <select className="input w-auto py-0.5 text-[0.6875rem]" aria-label="Tipo da menção" value={tipo} onChange={(e) => setTipo(e.target.value)}>
        {Object.entries(TIPO_ENTIDADE).map(([k, v]) => (
          <option key={k} value={k}>
            {v}
          </option>
        ))}
      </select>
      <input
        className="input w-36 py-0.5 text-[0.6875rem]"
        aria-label="Valor da menção"
        value={valor}
        autoFocus
        onChange={(e) => setValor(e.target.value)}
        onKeyDown={(e) => (e.key === "Enter" ? salvar() : e.key === "Escape" && setAberto(false))}
      />
      <button type="button" className="btn px-1.5 py-0.5 text-[0.6875rem]" onClick={salvar} disabled={aj.isPending || !valor.trim()}>
        Pôr
      </button>
      <button type="button" className="btn btn-ghost px-1.5 py-0.5 text-[0.6875rem]" onClick={() => setAberto(false)}>
        Cancelar
      </button>
    </span>
  );
}

function ResumoEditavel({ llm, id }: { llm: LlmResultado; id: number }) {
  const { podeEditar } = useAuth();
  const aj = useAjusteIA(id);
  const [editando, setEditando] = useState(false);
  const [texto, setTexto] = useState("");
  if (editando)
    return (
      <div className="mt-2.5">
        <textarea className="input min-h-20 w-full text-sm" aria-label="Resumo da IA" value={texto} onChange={(e) => setTexto(e.target.value)} autoFocus />
        <div className="mt-1 flex gap-1.5">
          <button
            type="button"
            className="btn px-2 py-0.5 text-xs"
            disabled={aj.isPending}
            onClick={() => aj.mutate({ campo: "resumo", acao: "substituir", valor: texto }, { onSuccess: () => setEditando(false) })}
          >
            Salvar
          </button>
          <button type="button" className="btn btn-ghost px-2 py-0.5 text-xs" onClick={() => setEditando(false)}>
            Cancelar
          </button>
        </div>
      </div>
    );
  const trocado = llm.ajustes.some((a) => a.campo === "resumo");
  return (
    <div className="mt-2.5">
      {llm.resumo && <p className="text-sm leading-relaxed">{llm.resumo}</p>}
      {trocado && !llm.resumo && <p className="text-xs italic text-faint">Resumo da IA oculto pelo analista.</p>}
      {podeEditar && (
        <div className="mt-1 flex gap-1">
          <button
            type="button"
            className="btn btn-ghost px-1.5 py-0.5 text-[0.6875rem] text-muted"
            onClick={() => (setTexto(llm.resumo ?? ""), setEditando(true))}
          >
            <Pencil className="size-3" /> Editar resumo
          </button>
          {llm.resumo && (
            <button
              type="button"
              className="btn btn-ghost px-1.5 py-0.5 text-[0.6875rem] text-muted"
              disabled={aj.isPending}
              onClick={() => aj.mutate({ campo: "resumo", acao: "substituir", valor: "" })}
            >
              <EyeOff className="size-3" /> Ocultar
            </button>
          )}
        </div>
      )}
    </div>
  );
}

/** Botões de triagem: confirmar a sugestão, ajustar a relevância ou descartar. */
export function BotoesTriagem({
  llm,
  id,
  compacto,
  atalhos,
  aoConcluir,
}: {
  llm: Pick<LlmResultado, "relevancia" | "triagem">;
  id: number;
  compacto?: boolean;
  atalhos?: boolean;
  aoConcluir?: () => void;
}) {
  const { podeEditar } = useAuth();
  const t = useTriagem(id, aoConcluir);
  useAtalhos(
    "triagem",
    { "triagem.confirmar": () => t.mutate({ acao: "confirmar" }), "triagem.descartar": () => t.mutate({ acao: "descartar" }) },
    !!atalhos && podeEditar && !llm.triagem,
  );
  const comTecla = useTecla();
  if (!podeEditar) return null;
  if (llm.triagem)
    return (
      <div className="flex items-center gap-2 text-xs">
        <span className={clsx("chip", llm.triagem === "descartado" ? "text-muted" : "border-ok/40 text-ok")}>
          <Check className="size-3" /> {TRIAGEM[llm.triagem]}
        </span>
        <button className="btn btn-ghost px-2 py-0.5 text-xs" onClick={() => t.mutate({ acao: "desfazer" })} disabled={t.isPending}>
          <RotateCcw className="size-3" /> Desfazer
        </button>
      </div>
    );
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <button
        className="btn border-ok/50 px-2.5 py-1 text-xs text-ok"
        onClick={() => t.mutate({ acao: "confirmar" })}
        disabled={t.isPending}
        title={
          atalhos
            ? comTecla(`Aceitar a relevância sugerida (${RELEVANCIA[llm.relevancia]})`, "triagem.confirmar")
            : `Aceitar a relevância sugerida (${RELEVANCIA[llm.relevancia]})`
        }
      >
        <Check className="size-3.5" /> Confirmar
      </button>
      {!compacto && <span className="text-[0.6875rem] text-faint">ou ajustar:</span>}
      <div className="inline-flex rounded-lg border border-border bg-surface-2 p-0.5">
        {RELEVANCIA.map((r, i) => (
          <button
            key={r}
            className={clsx(
              "rounded-md px-1.5 py-0.5 text-[0.6875rem] font-medium transition hover:text-text",
              i === llm.relevancia ? "text-text" : "text-muted",
            )}
            onClick={() => t.mutate({ acao: "ajustar", relevancia: i })}
            disabled={t.isPending}
            title={`Definir relevância: ${r}`}
          >
            <span className="mr-1 inline-block size-1.5 rounded-full align-middle" style={{ background: `var(--rel-${i})` }} />
            {compacto ? i : r}
          </button>
        ))}
      </div>
      <button
        className="btn btn-ghost px-2 py-1 text-xs text-muted"
        onClick={() => t.mutate({ acao: "descartar" })}
        disabled={t.isPending}
        title={atalhos ? comTecla("Sem relevância (falso positivo)", "triagem.descartar") : "Sem relevância (falso positivo)"}
      >
        <CircleSlash className="size-3.5" /> Descartar
      </button>
    </div>
  );
}

export default function LlmPainel({ llm, id }: { llm: LlmResultado; id: number }) {
  const { descricao } = useCategorias();
  const { podeEditar } = useAuth();
  const ajuste = useAjusteIA(id);
  const meus = llm.ajustes.filter((a) => a.origem === "analista");
  return (
    <section className="border-t border-border px-5 py-4">
      <div className="label mb-2.5 flex items-center gap-1.5">
        <Sparkles className="size-3.5" /> Análise da IA
        <span className="ml-auto font-normal normal-case tracking-normal text-faint" title={`Análise #${llm.analise_id} · prompt ${llm.prompt_versao}`}>
          {llm.modelo} · {llm.analise_em?.slice(0, 10).split("-").reverse().join("/")}
          {llm.remoto && " · externo"}
        </span>
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        <span
          className="chip font-medium"
          style={{ color: `var(--rel-${llm.relevancia})`, borderColor: `color-mix(in srgb, var(--rel-${llm.relevancia}) 50%, transparent)` }}
        >
          Relevância sugerida: {RELEVANCIA[llm.relevancia]}
        </span>
        {llm.categorias.map((c) => (
          <ChipTirar
            key={c}
            titulo={`Tirar a categoria ${rotuloChave(c)}`}
            desativado={ajuste.isPending}
            onTirar={podeEditar ? () => ajuste.mutate({ campo: "categoria", acao: "remover", valor: c }) : undefined}
          >
            <span className="chip" title={descricao(c)}>
              {rotuloChave(c)}
            </span>
          </ChipTirar>
        ))}
        {podeEditar && <AdicionarCategoria llm={llm} id={id} />}
      </div>
      <ResumoEditavel llm={llm} id={id} />
      {llm.trechos.length > 0 && (
        <div className="mt-2.5 space-y-1.5">
          {llm.trechos.map((t, i) => (
            <div key={i} className="flex gap-2 text-sm">
              <Quote className="mt-0.5 size-3.5 shrink-0 text-faint" />
              <span className={clsx("italic", t.confere ? "text-muted" : "text-warn")}>“{t.texto}”</span>
              {!t.confere && (
                <span
                  title={
                    t.outro_audio
                      ? `Esta frase é de outro item do mesmo trecho da conversa (item #${t.outro_audio}), não deste.`
                      : t.descricao_ia
                        ? "Frase tirada da descrição automática da imagem (IA), não do texto do item: não vale como citação."
                        : "Esta citação não aparece literalmente no texto do item: confira antes de usar."
                  }
                >
                  <TriangleAlert className="mt-0.5 size-3.5 shrink-0 text-warn" />
                </span>
              )}
              {t.texto_llm && (
                <span title={`Redação exata da transcrição. O modelo havia escrito: “${t.texto_llm}”`}>
                  <Info className="mt-0.5 size-3.5 shrink-0 text-faint" />
                </span>
              )}
            </div>
          ))}
        </div>
      )}
      {(llm.mencoes.length > 0 || podeEditar) && (
        <div className="mt-2.5 flex flex-wrap items-center gap-1">
          {llm.mencoes.map((m, i) => (
            <ChipTirar
              key={i}
              titulo={`Tirar a menção ${m.valor}`}
              desativado={ajuste.isPending}
              onTirar={podeEditar ? () => ajuste.mutate({ campo: "mencao", acao: "remover", tipo: m.tipo, valor: m.valor }) : undefined}
            >
              <span
                className={clsx("chip text-[0.6875rem]", !m.confere && "border-dashed")}
                title={m.confere ? "Aparece na transcrição" : "Não aparece literalmente na transcrição"}
              >
                <span className="text-faint">{TIPO_ENTIDADE[m.tipo] ?? m.tipo}:</span> {m.valor}
                {m.entidade_id != null && (
                  <Link
                    to={`/pessoas?id=${m.entidade_id}`}
                    className={clsx("ml-0.5 hover:underline", m.entidade_alvo ? "text-danger" : "text-accent")}
                    title="Identificação confirmada por analista"
                  >
                    → {m.entidade_nome}
                  </Link>
                )}
              </span>
            </ChipTirar>
          ))}
          {podeEditar && <AdicionarMencao id={id} />}
        </div>
      )}
      {llm.ajustes.length > 0 && (
        <div className="mt-2 flex items-center gap-2 text-[0.6875rem] text-faint">
          <span>
            {meus.length > 0
              ? `${meus.length} ajuste${meus.length > 1 ? "s" : ""} seu${meus.length > 1 ? "s" : ""} sobre a sugestão da IA (valem também nas reanálises)`
              : "Categorias e menções escondidas porque o item foi descartado"}
          </span>
          {podeEditar && meus.length > 0 && (
            <button
              type="button"
              className="btn btn-ghost px-1.5 py-0.5 text-[0.6875rem]"
              disabled={ajuste.isPending}
              onClick={() => ajuste.mutate({ campo: "categoria", acao: "desfazer" })}
              title="Devolve o que a IA tinha sugerido"
            >
              <RotateCcw className="size-3" /> Desfazer ajustes
            </button>
          )}
        </div>
      )}
      {llm.herdado_de && <div className="mt-2 text-[0.6875rem] text-faint">Resultado herdado do item #{llm.herdado_de} (mesmo conteúdo).</div>}
      <VersoesClassificacao id={id} />
      <div className="mt-3">
        <BotoesTriagem llm={llm} id={id} atalhos />
      </div>
      {llm.triagem_por && (
        <div className="mt-1.5 text-[0.6875rem] text-faint">
          Triagem por {llm.triagem_por} em {dataHora(llm.triagem_em)}
        </div>
      )}
      <p className="mt-2 text-[0.6875rem] text-faint">Sugestão automática: não substitui a audição e a revisão do analista.</p>
    </section>
  );
}
