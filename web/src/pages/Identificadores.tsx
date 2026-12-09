// Identificadores citados no texto (telefones, CPF/CNPJ, chaves PIX, e-mails, placas, rastreio, links, IMEI), lidos
// por regra das mensagens, transcrições e mídias, com onde mais aparecem no caso e a que se ligam (src/kinsight/identificadores).
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Check, Fingerprint, Link2, ListFilter, Smartphone, X } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import type { IdentificadorCitado, LigacaoIdentificador, ListaIdentificadores, Tarefa } from "@/api/types";
import { Cabecalho } from "@/components/Layout";
import { useTarefasAtivas } from "@/components/Tarefas";
import { Carregando, Segmentado, useToast, Vazio } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { data, num } from "@/lib/format";
import { nomeFonte, useFontes } from "@/lib/fontes";
import { filtroIdentificador, ROTULO_TIPO } from "@/lib/identificadores";
import { APARELHO } from "@/lib/preferencias";

const TIPOS = Object.keys(ROTULO_TIPO);
type Onde = "todos" | "conversas" | "fontes";
type Decisao = "todos" | "pendente" | "confirmado" | "descartado";

/** Onde os itens que citam o identificador abrem: a Análise no PC, o Explorador no celular. */
export const urlItens = (i: { tipo: string; valor_norm: string }) =>
  `${APARELHO === "celular" ? "/explorar" : "/analise"}?identificador=${encodeURIComponent(filtroIdentificador(i.tipo, i.valor_norm))}`;

function Ligacoes({ lista, total }: { lista: LigacaoIdentificador[]; total: number }) {
  if (!lista.length) return <span className="text-xs text-faint">—</span>;
  return (
    <ul className="space-y-0.5 text-xs">
      {lista.map((l, k) => (
        <li key={k} className="truncate">
          {l.conversa_id != null ? (
            <Link className="text-accent hover:underline" to={`/conversas/${l.conversa_id}`}>
              {l.rotulo}
            </Link>
          ) : l.entidade_id != null ? (
            <Link className="text-accent hover:underline" to={`/pessoas?id=${l.entidade_id}`}>
              Pessoa: {l.rotulo}
            </Link>
          ) : (
            l.rotulo
          )}
        </li>
      ))}
      {total > lista.length && <li className="text-muted">e mais {num(total - lista.length)}</li>}
    </ul>
  );
}

export function Linha({
  i,
  nomeF,
  podeEditar,
  onDecidir,
}: {
  i: IdentificadorCitado;
  nomeF: (id: number) => string;
  podeEditar: boolean;
  onDecidir: (i: IdentificadorCitado, d: "confirmado" | "descartado" | null) => void;
}) {
  const alterna = (d: "confirmado" | "descartado") => onDecidir(i, i.decisao === d ? null : d);
  return (
    <div
      className={clsx(
        "card grid gap-x-4 gap-y-2 p-3 md:grid-cols-[minmax(0,15rem)_minmax(0,1fr)_minmax(0,16rem)_auto]",
        i.decisao === "descartado" && "opacity-55",
      )}
    >
      <div className="min-w-0">
        <div className="text-xs text-muted">{ROTULO_TIPO[i.tipo] ?? i.tipo}</div>
        <div className="break-all font-mono text-sm font-medium" title={`Como aparece num dos itens: ${i.exemplo}`}>
          {i.exibir}
        </div>
        {i.so_servico && (
          <span className="chip mt-1 mr-1 text-muted" title="Só aparece em canal do WhatsApp ou SMS de operadora/banco">
            serviço
          </span>
        )}
        {i.decisao && (
          <span className={clsx("chip mt-1", i.decisao === "confirmado" ? "border-ok/50 text-ok" : "text-muted")}>
            {i.decisao === "confirmado" ? "confirmado" : "descartado"}
          </span>
        )}
      </div>
      <div className="min-w-0 space-y-1 text-xs">
        <div className="flex flex-wrap gap-x-3 gap-y-0.5 tabular-nums">
          <span>
            <b>{num(i.itens)}</b> {i.itens === 1 ? "item" : "itens"}
          </span>
          <span>
            <b>{num(i.conversas)}</b> {i.conversas === 1 ? "conversa" : "conversas"}
          </span>
          <span className={clsx(i.fontes > 1 && "font-semibold text-warn")}>
            <b>{num(i.fontes)}</b> {i.fontes === 1 ? "aparelho" : "aparelhos"}
          </span>
          {i.primeira && (
            <span className="text-muted">
              {data(i.primeira)}
              {i.ultima && data(i.ultima) !== data(i.primeira) && ` – ${data(i.ultima)}`}
            </span>
          )}
        </div>
        <div className="flex flex-wrap gap-1">
          {i.fontes_ids.map((f) => (
            <span key={f} className="chip">
              <Smartphone className="size-3" /> {nomeF(f)}
            </span>
          ))}
        </div>
      </div>
      <div className="min-w-0">
        <div className="mb-0.5 text-xs text-muted">Ligado a</div>
        <Ligacoes lista={i.ligacoes} total={i.ligacoes_total} />
      </div>
      <div className="flex flex-wrap items-start gap-1 md:flex-col md:items-end">
        <Link className="btn btn-ghost px-2 text-xs text-accent" to={urlItens(i)} title="Abre os itens que citam este identificador">
          <ListFilter className="size-3.5" /> ver itens
        </Link>
        {podeEditar && (
          <div className="flex gap-1">
            <button
              type="button"
              className={clsx("btn btn-ghost p-1", i.decisao === "confirmado" && "text-ok")}
              aria-pressed={i.decisao === "confirmado"}
              title={i.decisao === "confirmado" ? "Voltar a pendente" : "Confirmar: vai ao relatório"}
              onClick={() => alterna("confirmado")}
            >
              <Check className="size-4" />
            </button>
            <button
              type="button"
              className={clsx("btn btn-ghost p-1", i.decisao === "descartado" && "text-danger")}
              aria-pressed={i.decisao === "descartado"}
              title={i.decisao === "descartado" ? "Voltar a pendente" : "Descartar: não é o que parece (ex.: número que não é CPF)"}
              onClick={() => alterna("descartado")}
            >
              <X className="size-4" />
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

export default function Identificadores() {
  const { podeEditar } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const { porId, varias } = useFontes();
  const [tipos, setTipos] = useState<string[]>([]);
  const [onde, setOnde] = useState<Onde>(varias ? "fontes" : "todos");
  const [decisao, setDecisao] = useState<Decisao>("todos");
  const [ligados, setLigados] = useState(false);
  const [servico, setServico] = useState(false);
  const [q, setQ] = useState("");
  const params = {
    tipos: tipos.join(",") || undefined,
    min_fontes: onde === "fontes" ? 2 : undefined,
    min_conversas: onde === "conversas" ? 2 : undefined,
    decisao: decisao === "todos" ? undefined : decisao,
    ligados: ligados || undefined,
    servico: servico || undefined,
    q: q.trim() || undefined,
  };
  const lista = useQuery({
    queryKey: ["identificadores", params],
    queryFn: () => api.get<ListaIdentificadores>("/identificadores", params),
    placeholderData: (antes) => antes,
  });
  const ativas = useTarefasAtivas().data ?? [];
  const lendo = ativas.some((t) => t.operacao === "extrair_identificadores");
  const ler = useMutation({
    mutationFn: () => api.post<Tarefa>("/tarefas", { operacao: "extrair_identificadores", parametros: {} }),
    onSuccess: (t) => toast(`Na fila: ${t.titulo}`),
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  const decidir = useMutation({
    mutationFn: (b: { tipo: string; valor_norm: string; decisao: "confirmado" | "descartado" | null }) => api.post("/identificadores/decisao", b),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["identificadores"] }),
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  const d = lista.data;
  const s = d?.situacao;
  const nomeF = (id: number) => nomeFonte(porId.get(id), id);
  const alternarTipo = (t: string) => setTipos((x) => (x.includes(t) ? x.filter((y) => y !== t) : [...x, t]));

  return (
    <div className="flex h-full flex-col">
      <Cabecalho
        titulo="Identificadores citados"
        sub="Telefones, CPF/CNPJ, chaves PIX, e-mails, placas, códigos de rastreio, links e IMEIs citados nas mensagens, nos áudios e nas mídias, e onde mais aparecem no caso."
      />
      <div className="min-h-0 flex-1 overflow-y-auto p-4 md:p-6">
        <div className="mx-auto max-w-6xl space-y-3">
          {s && (s.pendentes > 0 || lendo) && (
            <div className="card flex flex-wrap items-center gap-3 border-warn/40 p-3 text-sm">
              <Fingerprint className="size-4 text-warn" />
              <span className="flex-1">
                {lendo ? "Lendo os itens…" : `${num(s.pendentes)} de ${num(s.com_texto)} itens com texto ainda não foram lidos (novos ou com o texto mudado).`}
              </span>
              {podeEditar && !lendo && (
                <button type="button" className="btn btn-primary text-xs" disabled={ler.isPending} onClick={() => ler.mutate()}>
                  Ler os que faltam
                </button>
              )}
            </div>
          )}
          <div className="card space-y-2 p-3">
            <div className="flex flex-wrap items-center gap-2">
              <Segmentado<Onde>
                valor={onde}
                onChange={setOnde}
                opcoes={[
                  { valor: "todos", rotulo: "Todos" },
                  { valor: "conversas", rotulo: "Em 2+ conversas" },
                  { valor: "fontes", rotulo: "Em 2+ aparelhos" },
                ]}
              />
              <Segmentado<Decisao>
                valor={decisao}
                onChange={setDecisao}
                opcoes={[
                  { valor: "todos", rotulo: "Todos" },
                  { valor: "pendente", rotulo: "A decidir" },
                  { valor: "confirmado", rotulo: "Confirmados" },
                  { valor: "descartado", rotulo: "Descartados" },
                ]}
              />
              <label
                className="flex items-center gap-1.5 text-xs text-muted"
                title="Só os que são conta, interlocutor, membro, contato da agenda, chave PIX ou pessoa do caso"
              >
                <input type="checkbox" checked={ligados} onChange={(e) => setLigados(e.target.checked)} />
                <Link2 className="size-3.5" /> Ligados a alguém do caso
              </label>
              <input className="input ml-auto h-8 w-full py-1 text-sm sm:w-56" placeholder="Procurar valor…" value={q} onChange={(e) => setQ(e.target.value)} />
            </div>
            <div className="flex flex-wrap gap-1">
              {TIPOS.map((t) => (
                <button
                  type="button"
                  key={t}
                  aria-pressed={tipos.includes(t)}
                  onClick={() => alternarTipo(t)}
                  className={clsx("chip", tipos.includes(t) ? "border-accent text-accent" : "hover:text-text")}
                >
                  {ROTULO_TIPO[t]}
                  {d?.por_tipo[t] != null && <span className="text-muted tabular-nums">{num(d.por_tipo[t])}</span>}
                </button>
              ))}
            </div>
          </div>
          {lista.isLoading ? (
            <Carregando texto="Cruzando os identificadores…" />
          ) : lista.error ? (
            <div className="card border-danger/40 p-5 text-sm text-danger">{(lista.error as Error).message}</div>
          ) : !d || d.total === 0 ? (
            <Vazio titulo="Nenhum identificador">
              {s && s.lidos === 0
                ? "Os itens ainda não foram lidos. Use Ler os que faltam."
                : onde === "fontes" && !varias
                  ? "O caso tem uma fonte só: escolha Todos ou Em 2+ conversas."
                  : "Nada com esses filtros."}
            </Vazio>
          ) : (
            <>
              <div className="text-xs text-muted">
                {num(d.total)} {d.total === 1 ? "identificador" : "identificadores"}
                {d.cortado && ` · mostrando os ${num(d.identificadores.length)} que aparecem em mais lugares`} · ordem: mais aparelhos, mais conversas, mais
                itens
                {d.ocultos_servico > 0 && (
                  <>
                    {" · "}
                    <button type="button" className="text-accent hover:underline" onClick={() => setServico(true)}>
                      mostrar {num(d.ocultos_servico)} só de mensagens de serviço
                    </button>{" "}
                    (canais do WhatsApp, SMS de operadora e banco)
                  </>
                )}
                {servico && (
                  <>
                    {" · "}
                    <button type="button" className="text-accent hover:underline" onClick={() => setServico(false)}>
                      ocultar os de mensagens de serviço
                    </button>
                  </>
                )}
              </div>
              <div className="space-y-2">
                {d.identificadores.map((i) => (
                  <Linha
                    key={`${i.tipo}:${i.valor_norm}`}
                    i={i}
                    nomeF={nomeF}
                    podeEditar={podeEditar}
                    onDecidir={(x, dec) => decidir.mutate({ tipo: x.tipo, valor_norm: x.valor_norm, decisao: dec })}
                  />
                ))}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
