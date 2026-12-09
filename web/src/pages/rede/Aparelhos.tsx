import { Combine, EyeOff, Smartphone, Split } from "lucide-react";
import { createContext, useContext, useState } from "react";
import type { AparelhoRede } from "@/api/types";
import { Segmentado } from "@/components/ui";
import { num } from "@/lib/format";

export type EstadoConta = AparelhoRede["contas"][number]["estado"];
/** Contas com o estado escolhido pelo analista; as outras seguem o aparelho (juntas, ou separadas se ele está em ``separar``). */
export type EscolhaContas = Record<number, EstadoConta>;

/** ``{12: "separada", 15: "oculta"}`` → ``12:separada,15:oculta`` (o parâmetro ``contas`` da API). */
export function paramContas(contas: EscolhaContas): string | undefined {
  const l = Object.entries(contas)
    .sort(([a], [b]) => Number(a) - Number(b))
    .map(([id, e]) => `${id}:${e}`);
  return l.length ? l.join(",") : undefined;
}

/** A query da rede com os aparelhos de contas separadas (``separar=1,3``) e o estado escolhido de cada conta. */
export function comEscolha(query: string, separar: number[], contas: EscolhaContas = {}): string {
  const partes = [separar.length ? `separar=${separar.join(",")}` : "", paramContas(contas) ? `contas=${paramContas(contas)}` : ""].filter(Boolean);
  if (!partes.length) return query;
  return `${query ? `${query}&` : "?"}${partes.join("&")}`;
}

/** O que a página escolheu para as contas: as gavetas (pessoa, relacionamento, papel) e a IA montam a mesma rede. */
export const EscolhaRede = createContext<{ juntar: number[]; contas: EscolhaContas }>({ juntar: [], contas: {} });
export const useEscolhaRede = () => useContext(EscolhaRede);

/** Aparelho com mais de um nó (ou já juntado): o que o analista pode juntar ou separar. */
const separavel = (a: AparelhoRede) => a.junto || a.nos > 1;

/** O estado de uma conta sem escolha: o do aparelho. */
export const padraoDa = (a: AparelhoRede, separar: number[]): EstadoConta => (separavel(a) && !separar.includes(a.fonte_id) ? "junta" : "separada");

/** A escolha nova quando uma conta muda de estado. Juntar e separar valem para as contas do mesmo número (são um nó só);
 *  ocultar vale só para a conta. O que fica igual ao padrão do aparelho sai da escolha. */
export function escolherConta(contas: EscolhaContas, separar: number[], a: AparelhoRede, contaId: number, estado: EstadoConta): EscolhaContas {
  const conta = a.contas.find((c) => c.conta_id === contaId);
  if (!conta) return contas;
  const alvo = estado === "oculta" ? [conta] : a.contas.filter((c) => c.conta_id === contaId || (c.no === conta.no && c.estado !== "oculta"));
  const padrao = padraoDa(a, separar);
  const r = { ...contas };
  for (const c of alvo) {
    if (estado === padrao) delete r[c.conta_id];
    else r[c.conta_id] = estado;
  }
  return r;
}

/** Junta ou separa todas as contas do aparelho (as ocultas continuam ocultas). */
export function todasDoAparelho(contas: EscolhaContas, separar: number[], a: AparelhoRede, junto: boolean): { contas: EscolhaContas; separar: number[] } {
  const r = { ...contas };
  for (const c of a.contas) if (r[c.conta_id] !== "oculta") delete r[c.conta_id];
  const s = junto ? separar.filter((x) => x !== a.fonte_id) : [...new Set([...separar, a.fonte_id])].sort((x, y) => x - y);
  return { contas: r, separar: s };
}

export function resumoContas(a: AparelhoRede): string {
  const n = (e: EstadoConta) => a.contas.filter((c) => c.estado === e).length;
  if (!separavel(a)) {
    // Um nó só: não há junta nem separada, só visível ou oculta.
    const v = a.contas.length - n("oculta");
    return [v && `${v} ${v === 1 ? "visível" : "visíveis"}`, n("oculta") && `${n("oculta")} ${n("oculta") === 1 ? "oculta" : "ocultas"}`]
      .filter(Boolean)
      .join(" · ");
  }
  const partes = [
    n("junta") && `${n("junta")} ${n("junta") === 1 ? "junta" : "juntas"}`,
    n("separada") && `${n("separada")} ${n("separada") === 1 ? "separada" : "separadas"}`,
    n("oculta") && `${n("oculta")} ${n("oculta") === 1 ? "oculta" : "ocultas"}`,
  ].filter(Boolean);
  return partes.join(" · ");
}

export function Chave({ ligada, onChange, rotulo }: { ligada: boolean; onChange: (v: boolean) => void; rotulo: string }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={ligada}
      aria-label={rotulo}
      title={rotulo}
      onClick={() => onChange(!ligada)}
      className={`relative h-5 w-9 shrink-0 rounded-full transition-colors ${ligada ? "bg-accent" : "bg-border-strong"}`}
    >
      <span className={`absolute top-0.5 size-4 rounded-full bg-white shadow transition-[left] ${ligada ? "left-[18px]" : "left-0.5"}`} />
    </button>
  );
}

type OnConta = (fonte: number, contaId: number, estado: EstadoConta) => void;

/** Uma conta do aparelho e a escolha dela: junta, separada ou oculta (só visível ou oculta se o aparelho tem um nó só). */
function LinhaConta({ a, c, onConta }: { a: AparelhoRede; c: AparelhoRede["contas"][number]; onConta: OnConta }) {
  const irmas = a.contas.filter((o) => o.no === c.no && o.conta_id !== c.conta_id);
  const opcoes = separavel(a)
    ? [
        { valor: "junta" as const, rotulo: "Junta" },
        { valor: "separada" as const, rotulo: "Separada" },
        { valor: "oculta" as const, rotulo: "Oculta" },
      ]
    : [
        { valor: "separada" as const, rotulo: "Visível" },
        { valor: "oculta" as const, rotulo: "Oculta" },
      ];
  const valor = !separavel(a) && c.estado === "junta" ? "separada" : c.estado;
  return (
    <div className={`py-1.5 ${c.estado === "oculta" ? "opacity-60" : ""}`}>
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <div className={`truncate ${c.estado === "oculta" ? "line-through" : ""}`} title={c.conta}>
            {c.conta}
          </div>
          <div className="text-[0.6875rem] text-faint">
            {num(c.itens)} itens
            {separavel(a) && c.estado === "separada" && <> · nó “{c.rotulo}”</>}
            {separavel(a) && c.estado === "junta" && <> · antes: nó “{c.rotulo}”</>}
          </div>
        </div>
        <Segmentado<EstadoConta> valor={valor} opcoes={opcoes} onChange={(v) => onConta(a.fonte_id, c.conta_id, v)} />
      </div>
      {separavel(a) && irmas.length > 0 && (
        <div className="text-[0.6875rem] text-faint">Mesmo número que {irmas.map((o) => o.conta).join(", ")}: junta e separa com ela.</div>
      )}
    </div>
  );
}

/** As contas de um aparelho, com o resumo e os atalhos de juntar ou separar todas. */
function ContasDoAparelho({ a, onJuntar, onConta }: { a: AparelhoRede; onJuntar: (fonte: number, junto: boolean) => void; onConta: OnConta }) {
  const visiveis = a.contas.filter((c) => c.estado !== "oculta").length;
  return (
    <>
      <div className="divide-y divide-border text-xs">
        {a.contas.map((c) => (
          <LinhaConta key={c.conta_id} a={a} c={c} onConta={onConta} />
        ))}
      </div>
      {separavel(a) && (
        <div className="mt-1 flex flex-wrap gap-1">
          <button type="button" className="chip hover:border-accent" onClick={() => onJuntar(a.fonte_id, true)} disabled={visiveis < 2}>
            <Combine className="size-3" /> Juntar todas
          </button>
          <button type="button" className="chip hover:border-accent" onClick={() => onJuntar(a.fonte_id, false)}>
            <Split className="size-3" /> Separar todas
          </button>
        </div>
      )}
    </>
  );
}

const AVISO =
  "Junta: entra no titular do aparelho (com duas contas de números diferentes ou mais). Separada: nó próprio. Oculta: fica fora da rede, como se o aparelho não a tivesse; quem só aparecia por ela também sai. Só muda esta tela (e a visão salva com ela); mensagens e Pessoas não mudam.";

/** Botão da barra: os aparelhos do caso e a escolha de cada conta (junta, separada ou oculta). */
export function MenuAparelhos({
  aparelhos,
  onJuntar,
  onConta,
}: {
  aparelhos: AparelhoRede[];
  onJuntar: (fonte: number, junto: boolean) => void;
  onConta: OnConta;
}) {
  const [aberto, setAberto] = useState<boolean>(false);
  const [expandido, setExpandido] = useState<number | null>(null);
  if (!aparelhos.length) return null;
  const separados = aparelhos.filter((a) => !a.junto && a.nos > 1).length;
  const ocultas = aparelhos.reduce((n, a) => n + a.contas.filter((c) => c.estado === "oculta").length, 0);
  const marcas = [
    separados && `${separados} separado${separados > 1 ? "s" : ""}`,
    ocultas && `${ocultas} conta${ocultas > 1 ? "s" : ""} oculta${ocultas > 1 ? "s" : ""}`,
  ].filter(Boolean);
  return (
    <div className="relative">
      <button
        type="button"
        className={`btn ${aberto ? "border-accent text-accent" : marcas.length ? "border-warn/60 text-warn" : ""}`}
        onClick={() => setAberto(!aberto)}
        title="As contas de cada aparelho: juntas no titular, separadas ou ocultas"
      >
        {ocultas ? <EyeOff className="size-4" /> : <Smartphone className="size-4" />} Aparelhos{marcas.length ? ` · ${marcas.join(" · ")}` : ""}
      </button>
      {aberto && (
        <div className="k-rede-menu absolute right-0 z-20 mt-1 max-h-[70vh] w-[30rem] max-w-[calc(100vw-2rem)] space-y-1 overflow-y-auto rounded-lg border border-border bg-surface p-2 text-sm shadow-lg">
          {aparelhos.map((a) => (
            <div key={a.fonte_id} className="rounded px-2 py-1.5 hover:bg-surface-2">
              <button
                type="button"
                className="flex w-full items-center gap-2 text-left"
                aria-expanded={expandido === a.fonte_id}
                onClick={() => setExpandido(expandido === a.fonte_id ? null : a.fonte_id)}
              >
                <div className="min-w-0 flex-1">
                  <div className="truncate" title={a.rotulo}>
                    {a.rotulo}
                  </div>
                  <div className="text-[0.6875rem] text-faint">
                    {a.contas.length} {a.contas.length === 1 ? "conta" : "contas"} ·{" "}
                    {a.junto ? "titular juntado" : a.nos > 1 ? `${a.nos} nós` : "um titular só"} · {resumoContas(a)}
                  </div>
                </div>
                <span className="text-xs text-accent">{expandido === a.fonte_id ? "fechar" : "escolher contas"}</span>
              </button>
              {expandido === a.fonte_id && (
                <div className="mt-1.5">
                  <ContasDoAparelho a={a} onJuntar={onJuntar} onConta={onConta} />
                </div>
              )}
            </div>
          ))}
          <div className="border-t border-border px-2 pt-1.5 text-[0.6875rem] text-muted">{AVISO}</div>
        </div>
      )}
    </div>
  );
}

/** Na gaveta do titular: as contas do aparelho e a escolha de cada uma. */
export function SecaoAparelho({
  aparelho: a,
  onJuntar,
  onConta,
}: {
  aparelho: AparelhoRede;
  onJuntar: (fonte: number, junto: boolean) => void;
  onConta: OnConta;
}) {
  return (
    <div className={`mt-3 rounded-lg border p-2.5 ${!a.junto && a.nos > 1 ? "border-dashed border-warn/60 bg-warn/5" : "border-border"}`}>
      <div className="flex items-center justify-between gap-2">
        <div className="label">Contas deste aparelho</div>
        <span className="text-[0.6875rem] text-faint">{resumoContas(a)}</span>
      </div>
      {!a.junto && a.nos > 1 && (
        <div className="mt-1 text-xs text-muted">
          <b className="text-text">Este aparelho aparece em {a.nos} nós.</b> {a.rotulo} tem contas em telefones diferentes, e a Rede não sabe sozinha se são do
          mesmo titular.
        </div>
      )}
      <div className="mt-1.5">
        <ContasDoAparelho a={a} onJuntar={onJuntar} onConta={onConta} />
      </div>
      <div className="mt-1.5 text-[0.6875rem] text-muted">{AVISO}</div>
    </div>
  );
}
