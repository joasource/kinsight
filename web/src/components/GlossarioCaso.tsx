import clsx from "clsx";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, ChevronDown, ChevronRight, Plus, Search, Trash2, Undo2, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, urlLeitor } from "@/api/client";
import type { EntidadeResumo, ExemploTermo, Glossario, Tarefa, TermoGlossario, TipoTermo } from "@/api/types";
import { Carregando, Modal, Segmentado, Vazio, useToast } from "@/components/ui";
import { dataHora, num } from "@/lib/format";

export const TIPOS_TERMO: { valor: TipoTermo; rotulo: string }[] = [
  { valor: "pessoa", rotulo: "Pessoa / apelido" },
  { valor: "empresa", rotulo: "Empresa" },
  { valor: "lugar", rotulo: "Lugar" },
  { valor: "codigo", rotulo: "Termo em código" },
  { valor: "giria", rotulo: "Gíria" },
  { valor: "outro", rotulo: "Outro" },
];
const ORIGEM: Record<string, string> = { mencoes: "menções da análise", ia: "leitura pela IA", analista: "analista" };
type Estado = "sugerido" | "confirmado" | "ignorado";

function useEntidades() {
  return useQuery({
    queryKey: ["entidades-glossario"],
    queryFn: () => api.get<{ itens: EntidadeResumo[] }>("/entidades"),
    staleTime: 60_000,
  });
}

function Exemplos({ id }: { id: number }) {
  const { data, isLoading } = useQuery({
    queryKey: ["glossario-exemplos", id],
    queryFn: () => api.get<ExemploTermo[]>(`/calibracao/glossario/${id}/exemplos`),
  });
  if (isLoading) return <Carregando texto="Buscando trechos…" />;
  if (!data?.length) return <div className="text-xs text-faint">Sem trechos guardados.</div>;
  return (
    <div className="space-y-1.5">
      {data.map((e) => (
        <div key={e.audio_id} className="rounded-md bg-surface-2 px-2.5 py-1.5 text-xs leading-relaxed text-muted">
          <span className="font-mono text-faint">{dataHora(e.ts)} </span>
          {e.trecho}
          {e.conversa_id != null && (
            <>
              <Link to={`/conversas/${e.conversa_id}?audio=${e.audio_id}`} className="ml-1 text-accent hover:underline">
                abrir
              </Link>
              <a href={urlLeitor(e.conversa_id, e.audio_id)} target="_blank" rel="noopener noreferrer" className="ml-1.5 text-accent hover:underline">
                leitor
              </a>
            </>
          )}
        </div>
      ))}
    </div>
  );
}

/** Editor de um termo: tipo, significado, grafias e pessoa ligada. */
function Editor({ t, podeEditar, onFeito }: { t: TermoGlossario | null; podeEditar: boolean; onFeito?: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const ents = useEntidades();
  const [termo, setTermo] = useState(t?.termo ?? "");
  const [tipo, setTipo] = useState<TipoTermo>(t?.tipo ?? "codigo");
  const [sig, setSig] = useState(t?.significado ?? "");
  const [variantes, setVariantes] = useState<string[]>(t?.variantes ?? []);
  const [nova, setNova] = useState("");
  const [entidade, setEntidade] = useState<number | null>(t?.entidade_id ?? null);
  useEffect(() => {
    setTermo(t?.termo ?? "");
    setTipo(t?.tipo ?? "codigo");
    setSig(t?.significado ?? "");
    setVariantes(t?.variantes ?? []);
    setEntidade(t?.entidade_id ?? null);
  }, [t]);

  const salvar = useMutation({
    mutationFn: (estado: Estado | undefined) => {
      const corpo = {
        termo,
        tipo,
        significado: sig,
        variantes: nova.trim() ? [...variantes, nova.trim()] : variantes,
        entidade_id: entidade,
        limpar_entidade: entidade == null,
        ...(estado ? { estado } : {}),
      };
      return t ? api.put<TermoGlossario>(`/calibracao/glossario/${t.id}`, corpo) : api.post<TermoGlossario>("/calibracao/glossario", corpo);
    },
    onSuccess: (r) => {
      toast(r.estado === "confirmado" ? `“${r.termo}” confirmado.` : r.estado === "ignorado" ? `“${r.termo}” ignorado.` : "Salvo.");
      setNova("");
      qc.invalidateQueries({ queryKey: ["glossario"] });
      onFeito?.();
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  const pessoas = (ents.data?.itens ?? []).filter((e) => e.tipo === "pessoa" || e.tipo === "empresa" || e.tipo === "local");

  return (
    <div className="space-y-3">
      <div className="grid gap-3 md:grid-cols-[1fr_180px]">
        <label className="block">
          <div className="label mb-1">Termo (como aparece no texto)</div>
          <input className="input w-full" value={termo} onChange={(e) => setTermo(e.target.value)} disabled={!podeEditar} maxLength={120} />
        </label>
        <label className="block">
          <div className="label mb-1">Tipo</div>
          <select className="input w-full" value={tipo} onChange={(e) => setTipo(e.target.value as TipoTermo)} disabled={!podeEditar}>
            {TIPOS_TERMO.map((x) => (
              <option key={x.valor} value={x.valor}>
                {x.rotulo}
              </option>
            ))}
          </select>
        </label>
      </div>
      <label className="block">
        <div className="label mb-1">Significado provável</div>
        <input
          className="input w-full"
          value={sig}
          onChange={(e) => setSig(e.target.value)}
          disabled={!podeEditar}
          maxLength={300}
          placeholder={tipo === "pessoa" ? "ex.: motorista do grupo; ou ligue a uma pessoa abaixo" : "ex.: dinheiro em espécie"}
        />
      </label>
      <div className="grid gap-3 md:grid-cols-2">
        <div>
          <div className="label mb-1">Outras grafias (inclusive erros de transcrição)</div>
          <div className="flex flex-wrap items-center gap-1.5">
            {variantes.map((v) => (
              <span key={v} className="chip">
                {v}
                {podeEditar && (
                  <button onClick={() => setVariantes(variantes.filter((x) => x !== v))} title="Tirar esta grafia" aria-label={`Tirar ${v}`}>
                    <X className="size-3" />
                  </button>
                )}
              </span>
            ))}
            {podeEditar && (
              <input
                className="input h-7 w-36 py-0 text-xs"
                placeholder="+ grafia, Enter"
                value={nova}
                onChange={(e) => setNova(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && nova.trim()) {
                    e.preventDefault();
                    setVariantes([...variantes, nova.trim()]);
                    setNova("");
                  }
                }}
              />
            )}
          </div>
        </div>
        <label className="block">
          <div className="label mb-1">Pessoa, empresa ou lugar de Pessoas (opcional)</div>
          <select
            className="input w-full"
            value={entidade ?? ""}
            onChange={(e) => setEntidade(e.target.value ? Number(e.target.value) : null)}
            disabled={!podeEditar}
          >
            <option value="">— nenhuma —</option>
            {pessoas.map((p) => (
              <option key={p.id} value={p.id}>
                {p.nome}
                {p.alvo ? " (investigado)" : ""}
              </option>
            ))}
          </select>
        </label>
      </div>
      {podeEditar && (
        <div className="flex flex-wrap gap-2">
          {t?.estado !== "confirmado" && (
            <button className="btn btn-primary" disabled={salvar.isPending} onClick={() => salvar.mutate("confirmado")}>
              <Check className="size-4" /> Confirmar
            </button>
          )}
          {t?.estado === "confirmado" && (
            <button className="btn btn-primary" disabled={salvar.isPending} onClick={() => salvar.mutate(undefined)}>
              <Check className="size-4" /> Salvar
            </button>
          )}
          {t && t.estado !== "ignorado" && (
            <button className="btn" disabled={salvar.isPending} onClick={() => salvar.mutate("ignorado")}>
              <X className="size-4" /> Ignorar
            </button>
          )}
          {t && t.estado !== "sugerido" && t.origem !== "analista" && (
            <button className="btn btn-ghost" disabled={salvar.isPending} onClick={() => salvar.mutate("sugerido")}>
              <Undo2 className="size-4" /> Voltar para sugerido
            </button>
          )}
        </div>
      )}
    </div>
  );
}

function Linha({ t, podeEditar }: { t: TermoGlossario; podeEditar: boolean }) {
  const [aberto, setAberto] = useState(false);
  const qc = useQueryClient();
  const toast = useToast();
  const apagar = useMutation({
    mutationFn: () => api.delete(`/calibracao/glossario/${t.id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["glossario"] }),
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  const sig = [t.entidade_nome && `${t.entidade_nome}${t.entidade_alvo ? " (investigado)" : ""}`, t.significado].filter(Boolean).join("; ");
  return (
    <div className="card">
      <button className="flex w-full items-start gap-3 px-4 py-3 text-left" onClick={() => setAberto(!aberto)}>
        {aberto ? <ChevronDown className="mt-0.5 size-4 shrink-0 text-faint" /> : <ChevronRight className="mt-0.5 size-4 shrink-0 text-faint" />}
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium">{t.termo}</span>
            {t.variantes.map((v) => (
              <span key={v} className="text-xs text-muted">
                · {v}
              </span>
            ))}
            <span className="chip">{TIPOS_TERMO.find((x) => x.valor === t.tipo)?.rotulo ?? t.tipo}</span>
            {t.ocorrencias != null && <span className="text-xs text-faint">{num(t.ocorrencias)} item(ns)</span>}
          </div>
          <div className={clsx("mt-0.5 text-sm", sig ? "text-muted" : "text-faint italic")}>
            {sig || (t.estado === "sugerido" ? "sem significado: diga o que o termo quer dizer para confirmar" : "—")}
          </div>
          {t.justificativa && (
            <div className="mt-0.5 text-xs text-faint">
              {t.justificativa} · origem: {ORIGEM[t.origem] ?? t.origem}
            </div>
          )}
        </div>
      </button>
      {aberto && (
        <div className="space-y-4 border-t border-border px-4 py-4">
          {t.exemplos.length > 0 && (
            <div>
              <div className="label mb-1.5">Onde aparece</div>
              <Exemplos id={t.id} />
            </div>
          )}
          <Editor t={t} podeEditar={podeEditar} />
          {podeEditar && t.origem === "analista" && (
            <button className="btn btn-ghost text-xs text-danger" disabled={apagar.isPending} onClick={() => apagar.mutate()}>
              <Trash2 className="size-3.5" /> Apagar termo
            </button>
          )}
        </div>
      )}
    </div>
  );
}

function Levantar({ onClose }: { onClose: () => void }) {
  const nav = useNavigate();
  const toast = useToast();
  const [ia, setIa] = useState(true);
  const [itens, setItens] = useState(400);
  const [conversas, setConversas] = useState(15);
  const iniciar = useMutation({
    mutationFn: () => api.post<Tarefa>("/tarefas", { operacao: "levantar_glossario", parametros: { ia, itens, conversas } }),
    onSuccess: (t) => nav(`/tarefas/${t.id}`),
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  return (
    <Modal titulo="Levantar termos do glossário" onClose={onClose}>
      <div className="space-y-4 text-sm">
        <p className="text-muted">
          Sugere termos a partir dos nomes e apelidos que a análise já extraiu e se repetem (as grafias parecidas vêm juntas). Nada entra no prompt sem você
          confirmar.
        </p>
        <label className="flex items-start gap-2">
          <input type="checkbox" className="mt-1" checked={ia} onChange={(e) => setIa(e.target.checked)} />
          <span>
            <span className="font-medium">Leitura pela IA</span>
            <span className="block text-xs text-muted">
              A IA lê os itens relevantes e sugere apelidos, termos em código e gírias. Fica mais completo e leva algum tempo na GPU; só ficam os termos que
              aparecem de fato no texto lido.
            </span>
          </span>
        </label>
        {ia && (
          <div className="grid grid-cols-2 gap-3">
            <label className="block">
              <div className="label mb-1">Itens a ler</div>
              <input type="number" className="input w-full" min={20} max={5000} value={itens} onChange={(e) => setItens(Number(e.target.value))} />
            </label>
            <label className="block">
              <div className="label mb-1">Conversas (as com mais itens relevantes)</div>
              <input type="number" className="input w-full" min={1} max={200} value={conversas} onChange={(e) => setConversas(Number(e.target.value))} />
            </label>
          </div>
        )}
        <div className="flex justify-end gap-2">
          <button className="btn" onClick={onClose}>
            Cancelar
          </button>
          <button className="btn btn-primary" disabled={iniciar.isPending} onClick={() => iniciar.mutate()}>
            <Search className="size-4" /> Levantar
          </button>
        </div>
      </div>
    </Modal>
  );
}

export default function GlossarioCaso({ podeEditar }: { podeEditar: boolean }) {
  const [estado, setEstado] = useState<Estado>("sugerido");
  const [levantar, setLevantar] = useState(false);
  const [novo, setNovo] = useState(false);
  const { data, isLoading } = useQuery({ queryKey: ["glossario"], queryFn: () => api.get<Glossario>("/calibracao/glossario") });
  if (isLoading || !data) return <Carregando />;
  const lista = data.termos.filter((t) => t.estado === estado);
  const c = data.contagem;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <Segmentado
          valor={estado}
          onChange={setEstado}
          opcoes={[
            { valor: "sugerido", rotulo: `Sugeridos (${c.sugerido ?? 0})` },
            { valor: "confirmado", rotulo: `Confirmados (${c.confirmado ?? 0})` },
            { valor: "ignorado", rotulo: `Ignorados (${c.ignorado ?? 0})` },
          ]}
        />
        {podeEditar && (
          <div className="ml-auto flex gap-2">
            <button className="btn" onClick={() => setNovo(true)}>
              <Plus className="size-4" /> Novo termo
            </button>
            <button className="btn btn-primary" onClick={() => setLevantar(true)}>
              <Search className="size-4" /> Levantar termos
            </button>
          </div>
        )}
      </div>

      {lista.length === 0 ? (
        <Vazio titulo={estado === "sugerido" ? "Nenhuma sugestão aguardando" : estado === "confirmado" ? "Nenhum termo confirmado" : "Nenhum termo ignorado"}>
          {estado === "sugerido" && "Use “Levantar termos” para a IA e as menções sugerirem apelidos, termos em código e grafias erradas."}
        </Vazio>
      ) : (
        <div className="space-y-2">
          {lista.map((t) => (
            <Linha key={t.id} t={t} podeEditar={podeEditar} />
          ))}
        </div>
      )}

      {data.pessoas.length > 0 && (
        <div className="card p-4">
          <div className="label mb-1">Vindos de Pessoas (entram sozinhos)</div>
          <p className="mb-2 text-xs text-muted">
            Nomes e apelidos confirmados em{" "}
            <Link to="/pessoas" className="text-accent hover:underline">
              Pessoas
            </Link>
            . Para mudar, altere lá.
          </p>
          <div className="flex flex-wrap gap-1.5">
            {data.pessoas.map((p) => (
              <span key={p.termo} className="chip" title={p.significado}>
                {p.termo} → {p.significado.replace(/^pode ser /, "")}
              </span>
            ))}
          </div>
        </div>
      )}

      {levantar && <Levantar onClose={() => setLevantar(false)} />}
      {novo && (
        <Modal titulo="Novo termo do glossário" onClose={() => setNovo(false)} largura="max-w-2xl">
          <Editor t={null} podeEditar={podeEditar} onFeito={() => setNovo(false)} />
        </Modal>
      )}
    </div>
  );
}
