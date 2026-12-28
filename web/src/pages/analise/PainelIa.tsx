import clsx from "clsx";
import { Mic, Sparkles } from "lucide-react";
import { Link } from "react-router-dom";
import type { AudioDetalhe } from "@/api/types";
import LlmPainel from "@/components/LlmPainel";
import { ChipsTipoImagem, motor, QuadrosVideo } from "@/components/TextoMidia";
import { Vazio } from "@/components/ui";
import { CATEGORIA_IMAGEM, tiposDaImagem } from "@/lib/format";

// Aba IA do visualizador: tudo o que os modelos disseram do item, separado do que está nele (aba Texto) — análise
// do texto (com a triagem), o que a IA de visão viu em cada anexo e o falante provável pela voz.

export function temIa(a: AudioDetalhe): boolean {
  return !!a.llm || !!a.falante || descricoes(a).length > 0;
}

function descricoes(a: AudioDetalhe) {
  return (a.anexos ?? []).flatMap((n) => (n.extracoes ?? []).filter((e) => e.em_uso && e.tipo === "descricao").map((e) => ({ n, e })));
}

export function PainelIa({ detalhe: a }: { detalhe: AudioDetalhe }) {
  if (!temIa(a)) return <Vazio titulo="Sem análise por IA">Nenhum modelo analisou este item ainda (texto, imagem ou voz).</Vazio>;
  return (
    <div>
      {a.llm && <LlmPainel llm={a.llm} id={a.id} />}
      {descricoes(a).map(({ n, e }) => (
        <section key={e.id} className="border-t border-border px-5 py-4">
          <div className="label mb-2 flex items-center gap-1.5">
            <Sparkles className="size-3.5" />
            {e.dados?.video ? "Análise do vídeo" : "O que a IA de visão viu"}
            <span className="font-normal normal-case tracking-normal text-faint">
              {n.nome ?? `anexo ${n.id}`} · {motor(e.versao)}
            </span>
          </div>
          {e.dados?.itens?.some((it) => it.categoria === "nudez") && (
            <p className="mb-2 text-xs">
              <span className="chip">
                {e.dados.possivel_menor === true
                  ? "Prioridade de revisão: possível menor (sugestão da IA)"
                  : e.dados.possivel_menor === false
                    ? "Sem marca de prioridade: não quer dizer descartado"
                    : "Prioridade de revisão não avaliada"}
              </span>
            </p>
          )}
          {tiposDaImagem(e.dados).length > 0 && (
            <p className="mb-2 flex flex-wrap gap-1 text-xs">
              <ChipsTipoImagem tipos={tiposDaImagem(e.dados)} />
            </p>
          )}
          {e.texto && <p className="whitespace-pre-wrap text-sm leading-relaxed">{e.texto}</p>}
          {!!e.dados?.itens?.length && (
            <ul className="mt-2 space-y-0.5 text-xs">
              {e.dados.itens.map((it, k) => (
                <li key={k}>
                  <span className={clsx("chip mr-1.5", it.categoria === "nenhum" && "text-faint")}>{CATEGORIA_IMAGEM[it.categoria] ?? it.categoria}</span>
                  <span className="text-muted">{it.detalhe}</span>
                </li>
              ))}
            </ul>
          )}
          {e.dados?.conclusao && <p className="mt-2 text-xs text-muted">Conclusão: {e.dados.conclusao}</p>}
          {e.dados?.quadros && <QuadrosVideo anexoId={n.id} quadros={e.dados.quadros} detalhe />}
          <p className="mt-2 text-[0.6875rem] text-faint">Sugestão do modelo de visão, não calibrada: confira com a mídia.</p>
        </section>
      ))}
      {a.falante && (
        <section className="border-t border-border px-5 py-4">
          <div className="label mb-2 flex items-center gap-1.5">
            <Mic className="size-3.5" /> Falante provável (voz)
          </div>
          <Link to={`/vozes?voz=${a.falante.id}`} className="text-sm text-accent hover:underline">
            {a.falante.estado === "confirmada" && a.falante.entidade ? a.falante.entidade : a.falante.rotulo}
          </Link>
          <span className="ml-2 text-xs text-muted">
            {a.falante.estado === "confirmada" ? "identidade confirmada" : "sem identidade confirmada"}
            {a.falante.similaridade != null && ` · semelhança ${Math.round(a.falante.similaridade * 100)}`}
          </span>
          <p className="mt-1 text-[0.6875rem] text-faint">Pela semelhança de voz: pista, não perícia de locutor.</p>
        </section>
      )}
    </div>
  );
}
