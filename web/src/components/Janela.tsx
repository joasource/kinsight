// Formulários da calibração e da comparação de janelas de contexto (as mesmas opções do terminal:
// kinsight llm calibrar [--sem-qualidade] [--rodadas N] [--teto N] e kinsight llm comparar --janela N [--amostra N | --conversa ID]).
import { useMutation, useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { Gauge, Scale } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "@/api/client";
import type { ConversaSintese, DeteccaoJanela, Tarefa } from "@/api/types";
import { useToast } from "@/components/ui";
import { num } from "@/lib/format";

function useIniciar() {
  const nav = useNavigate();
  const toast = useToast();
  return useMutation({
    mutationFn: (body: { operacao: string; parametros: Record<string, unknown> }) => api.post<Tarefa>("/tarefas", body),
    onSuccess: (t) => nav(`/tarefas/${t.id}`),
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
}

const TETOS = [32768, 65536, 131072, 262144];
const JANELAS = [16384, 32768, 65536, 131072];
export const JANELA_MIN = 4096;
export const JANELA_MAX = 2_097_152;

/** Teto de resposta que acompanha a janela (o mesmo cálculo de saida_para no servidor). */
export const saidaPara = (j: number) => Math.min(Math.max(6000, Math.floor(j / 4)), 16384, Math.floor(j / 2));

/** Campo numérico com atalhos: o valor é livre, os botões só preenchem. */
function CampoNumero({
  valor,
  setValor,
  sugestoes,
  rotulo,
  min,
  max,
  marcar,
}: {
  valor: string;
  setValor: (v: string) => void;
  sugestoes: number[];
  rotulo: string;
  min: number;
  max: number;
  marcar?: (n: number) => string;
}) {
  return (
    <label className="block space-y-1">
      <span className="block text-xs text-muted">{rotulo}</span>
      <input
        type="number"
        inputMode="numeric"
        className="input w-40"
        min={min}
        max={max}
        step={1024}
        value={valor}
        onChange={(e) => setValor(e.target.value)}
      />
      <span className="flex flex-wrap gap-1">
        {sugestoes.map((n) => (
          <button
            key={n}
            type="button"
            className={clsx("btn btn-ghost px-2 py-0.5 text-xs", Number(valor) === n && "bg-surface-2 font-medium")}
            onClick={() => setValor(String(n))}
          >
            {num(n)}
            {marcar?.(n)}
          </button>
        ))}
      </span>
    </label>
  );
}

/** Opções da calibração antes de iniciar. */
export function FormCalibrar({ perfil, onClose }: { perfil: string; onClose: () => void }) {
  const iniciar = useIniciar();
  const [qualidade, setQualidade] = useState(true);
  const [rodadas, setRodadas] = useState(2);
  const [tetoTxt, setTeto] = useState("131072");
  const teto = Number(tetoTxt);
  const tetoOk = Number.isInteger(teto) && teto >= 8192 && teto <= 1_048_576;
  const minutos = qualidade ? `${8 + rodadas * 5} a ${12 + rodadas * 7}` : "2 a 4";
  return (
    <div className="space-y-3 rounded-md border border-border p-3 text-sm">
      <div className="font-medium">Calibrar o perfil {perfil}</div>
      <label className="flex items-start gap-2">
        <input type="checkbox" className="mt-1" checked={qualidade} onChange={(e) => setQualidade(e.target.checked)} />
        <span>
          Provar a qualidade
          <span className="block text-xs text-muted">
            Fatos plantados numa conversa fictícia, nos prompts reais de fatos e dossiê. Sem a prova, a recomendação usa um teto prudente pelo porte do modelo.
          </span>
        </span>
      </label>
      <div className="flex flex-wrap gap-4">
        <label className="space-y-1">
          <span className="block text-xs text-muted">Rodadas por janela</span>
          <select className="input" value={rodadas} disabled={!qualidade} onChange={(e) => setRodadas(Number(e.target.value))}>
            {[1, 2, 3, 4, 5].map((n) => (
              <option key={n} value={n}>
                {n}
                {n === 2 ? " (padrão)" : n >= 3 ? " (mais confiável, mais lento)" : " (rápido)"}
              </option>
            ))}
          </select>
        </label>
        <CampoNumero
          rotulo="Janela máxima a testar (8.192 a 1.048.576)"
          valor={tetoTxt}
          setValor={setTeto}
          sugestoes={TETOS}
          min={8192}
          max={1_048_576}
          marcar={(t) => (t === 131072 ? " (padrão)" : "")}
        />
      </div>
      <div className="text-xs text-muted">
        Leva cerca de {minutos} minutos e usa a GPU o tempo todo: não rode com outra tarefa de IA, transcrição ou mídia em andamento. Nenhum dado do caso é
        enviado; nada é gravado no config.yaml até você clicar em “Aplicar ao perfil”.
      </div>
      <div className="flex gap-2">
        <button
          type="button"
          className="btn btn-primary"
          disabled={iniciar.isPending || !tetoOk}
          onClick={() => iniciar.mutate({ operacao: "calibrar_janela", parametros: { perfil, qualidade, repeticoes: rodadas, teto } })}
        >
          <Gauge className="size-4" /> Iniciar calibração
        </button>
        <button type="button" className="btn" onClick={onClose}>
          Cancelar
        </button>
      </div>
    </div>
  );
}

/** Opções da comparação de janelas em conversas reais do caso (rascunho). A janela candidata é livre; as medidas
 * pela calibração (``sugestoes``) e a recomendada aparecem como atalhos. */
export function FormComparar({ perfil, sugestoes = [], onClose }: { perfil: string; sugestoes?: number[]; onClose: () => void }) {
  const iniciar = useIniciar();
  const { data: det, isError } = useQuery({
    queryKey: ["llm-detectar", perfil],
    queryFn: () => api.get<DeteccaoJanela>(`/llm/perfis/${encodeURIComponent(perfil)}/detectar`),
  });
  const atual = det?.context_window;
  const cal = det?.calibracao;
  const recomendada = cal?.recomendacao?.context_window;
  const cabe = cal && !cal.motivos.some((m) => !m.startsWith("a síntese")) ? cal.maximo?.context_window : undefined;
  const atalhos = [...new Set([...(recomendada ? [recomendada] : []), ...sugestoes, ...JANELAS])].filter((j) => j !== atual).sort((a, b) => a - b);
  const [janelaTxt, setJanela] = useState("");
  const inicial = recomendada && recomendada !== atual ? recomendada : atalhos[0];
  const valor = janelaTxt || (inicial ? String(inicial) : "");
  const janela = Number(valor);
  const [modo, setModo] = useState<"maiores" | "escolher">("maiores");
  const [nTxt, setN] = useState("3");
  const n = Number(nTxt);
  const [escolhidas, setEscolhidas] = useState<number[]>([]);
  const { data: convs } = useQuery({
    queryKey: ["conversas-sintese"],
    queryFn: () => api.get<ConversaSintese[]>("/llm/conversas-sintese", { limite: 60 }),
  });
  const alternar = (id: number) => setEscolhidas((xs) => (xs.includes(id) ? xs.filter((x) => x !== id) : xs.length < 20 ? [...xs, id] : xs));
  const erroJanela = !Number.isInteger(janela)
    ? "Informe um número inteiro."
    : janela < JANELA_MIN || janela > JANELA_MAX
      ? `Entre ${num(JANELA_MIN)} e ${num(JANELA_MAX)}.`
      : janela === atual
        ? "É a janela atual do perfil: escolha outra."
        : null;
  // provedor de API (Azure, compatível com a OpenAI): a janela não ocupa a placa, então não há o que medir na GPU
  const remoto = det != null && det.tipo !== "ollama";
  const naoMedida = !remoto && atual != null && !erroJanela && janela > atual && (cabe == null || janela > cabe);
  const nOk = Number.isInteger(n) && n >= 1 && n <= 10;
  const pronto = atual != null && !erroJanela && (modo === "maiores" ? nOk : escolhidas.length > 0);
  return (
    <div className="space-y-3 rounded-md border border-border p-3 text-sm">
      <div className="font-medium">Comparar janelas em conversas do caso · perfil {perfil}</div>
      {isError && <div className="text-xs text-danger">Não foi possível ler a janela atual do perfil.</div>}
      <CampoNumero
        rotulo={`Janela candidata (comparada com a atual, ${atual != null ? num(atual) : "…"})`}
        valor={valor}
        setValor={setJanela}
        sugestoes={atalhos}
        min={JANELA_MIN}
        max={JANELA_MAX}
        marcar={(j) => (j === recomendada ? " (recomendada)" : "")}
      />
      {erroJanela ? (
        valor && <div className="text-xs text-danger">{erroJanela}</div>
      ) : (
        <div className="text-xs text-muted">Resposta até {num(saidaPara(janela))} tokens (acompanha a janela).</div>
      )}
      {naoMedida && (
        <div className="text-xs text-warn">
          {cabe != null
            ? `A última calibração mostrou que cabe na GPU com folga até ${num(cabe)}: acima disso, parte do modelo vai para a CPU e a comparação fica lenta ou falha.`
            : "Esta janela não foi medida na GPU (nenhuma calibração atual deste perfil): se não couber, a comparação fica lenta ou falha. Calibre antes, se possível."}
        </div>
      )}
      <div className="space-y-2">
        <label className="flex items-center gap-2">
          <input type="radio" checked={modo === "maiores"} onChange={() => setModo("maiores")} />
          As
          <input
            type="number"
            inputMode="numeric"
            className="input w-16 py-0.5"
            min={1}
            max={10}
            value={nTxt}
            onChange={(e) => setN(e.target.value)}
            disabled={modo !== "maiores"}
          />
          conversas com mais itens relevantes (1 a 10)
        </label>
        <label className="flex items-center gap-2">
          <input type="radio" checked={modo === "escolher"} onChange={() => setModo("escolher")} />
          Escolher conversas (até 20{escolhidas.length ? ` · ${escolhidas.length} marcada${escolhidas.length > 1 ? "s" : ""}` : ""})
        </label>
        {modo === "escolher" && (
          <div className="max-h-56 overflow-y-auto rounded border border-border">
            {(convs ?? []).map((c) => (
              <label key={c.id} className="flex cursor-pointer items-center gap-2 border-b border-border px-2 py-1 last:border-0 hover:bg-surface-2">
                <input type="checkbox" checked={escolhidas.includes(c.id)} onChange={() => alternar(c.id)} />
                <span className="flex-1 truncate">
                  #{c.id} · {c.nome ?? "sem nome"}
                </span>
                <span className="text-xs text-muted tabular-nums">{num(c.itens)} itens</span>
              </label>
            ))}
          </div>
        )}
      </div>
      <div className="text-xs text-muted">
        Gera fatos e dossiês dessas conversas com as duas janelas num rascunho em memória: os resultados do caso não mudam. O que o caso já tem com a janela
        atual é reaproveitado; a candidata faz chamadas novas (cerca de 1 a 2 minutos cada).{" "}
        {remoto ? "As chamadas vão ao provedor do perfil e gastam tokens." : "Usa a GPU o tempo todo."} Se a candidata for aprovada, o resultado traz o botão
        “Aplicar esta janela”.
      </div>
      <div className="flex gap-2">
        <button
          type="button"
          className="btn btn-primary"
          disabled={!pronto || iniciar.isPending}
          onClick={() =>
            iniciar.mutate({
              operacao: "comparar_janela",
              parametros: { perfil, janela, ...(modo === "maiores" ? { amostra: n } : { conversas: escolhidas }) },
            })
          }
        >
          <Scale className="size-4" /> Iniciar comparação
        </button>
        <button type="button" className="btn" onClick={onClose}>
          Cancelar
        </button>
      </div>
    </div>
  );
}
