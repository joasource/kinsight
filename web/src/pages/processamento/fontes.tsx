import { Check, Play } from "lucide-react";
import type { SituacaoEtapas } from "@/api/types";
import { corDaFonte, type FonteChip } from "@/components/FontesChips";
import { Barra } from "@/components/Tarefas";
import { num } from "@/lib/format";
import type { Etapa } from "./etapas";
import { Contador, type Etapas, NaFila } from "./comum";

export type EtapaLinha = Etapa | "miniaturas" | "hashes";

/** Feito, total, pendentes e desatualizados de uma etapa (os mesmos números do cartão dela). */
export function numeros(s: Etapas, e: EtapaLinha): { feito: number; total: number; pend: number; desat: number; senha?: number; erros?: number } {
  switch (e) {
    case "transcricao":
      return { feito: s.transcricao.com_texto, total: s.transcricao.com_texto + s.transcricao.pendentes, pend: s.transcricao.pendentes, desat: 0 };
    // Feito e total contam anexos (a barra); pend conta itens (o botão): a mesma divisão da situação do servidor.
    case "texto_imagens":
    case "texto_documentos":
    case "fala_videos": {
      const m = s[e];
      return { feito: m.feitos, total: m.com_arquivo, pend: m.pendentes, desat: 0 };
    }
    case "descricao":
      return { feito: s.descricao.feitos, total: s.descricao.feitos + s.descricao.pendentes, pend: s.descricao.pendentes, desat: 0 };
    case "classificacao": {
      const c = s.classificacao;
      return { feito: c.classificados - c.desatualizados, total: c.classificaveis, pend: c.pendentes, desat: c.desatualizados };
    }
    case "busca":
      return { feito: s.busca?.indexados ?? 0, total: s.busca?.com_transcricao ?? 0, pend: s.busca?.pendentes ?? 0, desat: 0 };
    case "vozes":
      return { feito: s.vozes?.feitos ?? 0, total: s.vozes?.com_arquivo ?? 0, pend: s.vozes?.pendentes ?? 0, desat: 0 };
    case "rostos":
      return { feito: s.rostos?.feitos ?? 0, total: s.rostos?.com_arquivo ?? 0, pend: s.rostos?.pendentes ?? 0, desat: 0, erros: s.rostos?.erros ?? 0 };
    case "identificadores": {
      const i = s.identificadores;
      return { feito: i?.lidos ?? 0, total: i?.com_texto ?? 0, pend: i?.pendentes ?? 0, desat: 0 };
    }
    case "miniaturas": {
      const m = s.miniaturas;
      const senha = m?.com_senha ?? 0; // fora do total: não há como fazer
      return { feito: m?.prontas ?? 0, total: (m?.midias ?? 0) - senha, pend: m?.pendentes ?? 0, desat: 0, senha };
    }
    case "hashes": {
      const h = s.hashes;
      const total = h?.com_arquivo ?? 0;
      const pend = h?.pendentes ?? 0;
      return { feito: total - pend, total, pend, desat: 0 };
    }
    case "sintese":
      return { feito: s.sintese.feitos - s.sintese.desatualizados, total: s.sintese.conversas, pend: s.sintese.pendentes, desat: s.sintese.desatualizados };
  }
}

export const LINHA: Record<EtapaLinha, { pend: string; verbo?: string }> = {
  transcricao: { pend: "sem texto", verbo: "Transcrever" },
  texto_imagens: { pend: "sem texto", verbo: "Ler" },
  texto_documentos: { pend: "sem texto", verbo: "Ler" },
  fala_videos: { pend: "sem transcrição", verbo: "Transcrever" },
  descricao: { pend: "sem descrição", verbo: "Descrever" },
  classificacao: { pend: "a classificar", verbo: "Classificar" },
  rostos: { pend: "a examinar", verbo: "Examinar" },
  vozes: { pend: "sem impressão de voz", verbo: "Calcular" },
  identificadores: { pend: "a ler", verbo: "Ler" },
  busca: { pend: "a indexar", verbo: "Indexar" },
  sintese: { pend: "sem dossiê", verbo: "Redigir" },
  miniaturas: { pend: "a fazer", verbo: "Preparar" },
  hashes: { pend: "sem hash", verbo: "Calcular" },
};

export type PorFonte = NonNullable<SituacaoEtapas["por_fonte"]>;

/** No cartão da etapa, no lugar de uma linha por fonte: quantas têm pendência, com o atalho para a tabela. */
export function ResumoFontes({ etapa, fontes, verPorFonte }: { etapa: EtapaLinha; fontes: PorFonte; verPorFonte: () => void }) {
  const com = fontes.filter((f) => {
    const x = numeros(f, etapa);
    return x.pend + x.desat > 0;
  }).length;
  return (
    <div className="mt-3 flex flex-wrap items-center gap-x-2 gap-y-1 border-t border-dashed border-border pt-2.5 text-xs text-muted">
      {com ? (
        <span>
          <b className="tabular-nums text-text">{com}</b> {com === 1 ? "fonte com pendência" : "fontes com pendência"} de {fontes.length}
        </span>
      ) : (
        <span className="flex items-center gap-1 text-ok">
          <Check className="size-3" /> nada pendente em nenhuma das {fontes.length} fontes
        </span>
      )}
      <span aria-hidden>·</span>
      <button type="button" className="text-accent hover:underline" onClick={verPorFonte}>
        ver por fonte
      </button>
    </div>
  );
}

/** Uma linha por fonte dentro do cartão da etapa (caso todo, com mais de uma fonte). */
export function LinhasFonte({
  etapa,
  fontes,
  opcoes,
  escolher,
  lancar,
  podeLancar,
  ocupado,
  naFila,
  prepararMiniaturas,
  calcularHashes,
  semBotao,
}: {
  etapa: EtapaLinha;
  fontes: PorFonte;
  /** As fontes do seletor, para a bolinha da linha ter a mesma cor de lá. */
  opcoes: FonteChip[];
  escolher: (f: number) => void;
  lancar: (etapa: Etapa, fonte: number) => void;
  /** Miniaturas não são etapa da sequência: o botão da linha abre a prévia. */
  prepararMiniaturas?: (fonte: number) => void;
  /** Hashes também não são etapa da sequência: o botão da linha abre a prévia. */
  calcularHashes?: (fonte: number) => void;
  podeLancar: boolean;
  /** A etapa não roda por fonte agora (busca com o índice a refazer): só as contagens. */
  semBotao?: boolean;
  ocupado: boolean;
  naFila: (etapa: Etapa, fonte: number) => number | undefined;
}) {
  const info = LINHA[etapa];
  return (
    <div className="mt-3 space-y-1.5 border-t border-dashed border-border pt-2.5">
      <div className="text-[0.625rem] font-semibold uppercase tracking-wide text-faint">Por fonte</div>
      {fontes.map((f) => {
        const x = numeros(f, etapa);
        const falta = x.pend + x.desat;
        const nome = f.rotulo_curto;
        const fila = etapa !== "miniaturas" && etapa !== "hashes" ? naFila(etapa, f.fonte_id) : undefined;
        return (
          <div
            key={f.fonte_id}
            className="grid min-h-7 grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1 sm:grid-cols-[minmax(0,12rem)_minmax(0,1fr)_auto]"
          >
            <button
              type="button"
              className="flex min-w-0 items-center gap-1.5 text-left text-xs hover:text-accent"
              title={`Ver só ${nome}`}
              onClick={() => escolher(f.fonte_id)}
            >
              <span className="size-2 shrink-0 rounded-full" style={{ background: corDaFonte(opcoes, f.fonte_id) }} />
              <span className="truncate">{nome}</span>
            </button>
            <div className="col-span-2 row-start-2 flex min-w-0 flex-wrap items-center gap-2 text-xs sm:col-span-1 sm:row-start-auto">
              <div className="w-24 shrink-0">
                <Barra feito={x.feito} total={x.total || 1} />
              </div>
              <span className="whitespace-nowrap tabular-nums text-muted">{x.total ? `${num(x.feito)} de ${num(x.total)}` : "nada a fazer"}</span>
              {x.pend > 0 && <Contador n={x.pend} rotulo={info.pend} cor="accent" />}
              {x.desat > 0 && <Contador n={x.desat} rotulo="desatualizados" cor="warn" />}
              {!!x.senha && <Contador n={x.senha} rotulo="PDF com senha" />}
              {!!x.erros && <Contador n={x.erros} rotulo="com erro" cor="warn" />}
              {x.total > 0 && !falta && (
                <span className="flex items-center gap-1 text-ok">
                  <Check className="size-3" /> em dia
                </span>
              )}
            </div>
            <div className="justify-self-end">
              {fila ? (
                <NaFila id={fila} pequeno />
              ) : (
                podeLancar &&
                !semBotao &&
                info.verbo &&
                falta > 0 && (
                  <button
                    type="button"
                    className="btn px-2 py-0.5 text-xs"
                    disabled={ocupado}
                    onClick={() =>
                      etapa === "miniaturas" ? prepararMiniaturas?.(f.fonte_id) : etapa === "hashes" ? calcularHashes?.(f.fonte_id) : lancar(etapa, f.fonte_id)
                    }
                  >
                    <Play className="size-3" /> {info.verbo} {num(falta)}
                  </button>
                )
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}
