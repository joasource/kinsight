// Ações do modo administrador sobre o acervo: confirmação com motivo/"sem rastro", edição genérica de
// registros e ações em lote sobre áudios. Só aparecem com o modo administrador ativo.

import { invalidarTudo } from "@/lib/invalidar";
import clsx from "clsx";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ShieldAlert } from "lucide-react";
import { useState, type ReactNode } from "react";
import { api, qs } from "@/api/client";
import type { ResultadoAcao } from "@/api/types";
import { num } from "@/lib/format";
import { useModoAdmin, type OpcoesAcao } from "./ModoAdmin";
import { Carregando, Modal, useToast } from "./ui";

const ACAO_LINHA: Record<string, string> = { apagada: "apagadas", alterada: "alteradas", inserida: "inseridas" };

export function textoResumo(r: Record<string, Record<string, number>>) {
  return Object.entries(r)
    .map(
      ([t, a]) =>
        `${t}: ${Object.entries(a)
          .map(([k, n]) => `${num(n)} ${ACAO_LINHA[k] ?? k}`)
          .join(", ")}`,
    )
    .join(" · ");
}

/** Executa uma ação do acervo com confirmação de "forçar", aviso e atualização geral da tela. */
export function useAcaoAdmin() {
  const { executar } = useModoAdmin();
  const qc = useQueryClient();
  const toast = useToast();
  return async <T extends ResultadoAcao = ResultadoAcao>(fn: (forcar: boolean) => Promise<unknown>, msg: string): Promise<T | undefined> => {
    const r = (await executar(fn)) as T | undefined;
    if (r) {
      toast(`${msg}${r.operacao ? ` Operação #${r.operacao} — pode ser desfeita em Administração → Operações.` : " (sem rastro)"}`);
      invalidarTudo(qc);
    }
    return r;
  };
}

/** Botão que só aparece com o modo administrador ativo. */
export function BotaoAdmin({
  onClick,
  children,
  perigo,
  titulo,
  className,
}: {
  onClick: () => void;
  children: ReactNode;
  perigo?: boolean;
  titulo?: string;
  className?: string;
}) {
  const { ativo } = useModoAdmin();
  if (!ativo) return null;
  return (
    <button
      className={clsx("btn border-danger/40 text-xs", perigo ? "text-danger hover:bg-danger/10" : "text-text hover:border-danger", className)}
      onClick={onClick}
      title={titulo}
    >
      {children}
    </button>
  );
}

export function ConfirmarAcao({
  titulo,
  texto,
  botao,
  perigo,
  semRastro = true,
  digitar,
  children,
  pronto = true,
  onConfirmar,
  onClose,
}: {
  titulo: string;
  texto: ReactNode;
  botao: string;
  perigo?: boolean;
  semRastro?: boolean;
  /** Texto que precisa ser digitado para liberar o botão (ações grandes). */
  digitar?: string;
  children?: ReactNode;
  pronto?: boolean;
  onConfirmar: (o: OpcoesAcao) => Promise<unknown>;
  onClose: () => void;
}) {
  const { estado } = useModoAdmin();
  const [motivo, setMotivo] = useState(estado?.motivo ?? "");
  const [rastro, setRastro] = useState(false);
  const [conf, setConf] = useState("");
  const [erro, setErro] = useState("");
  const [ocupado, setOcupado] = useState(false);
  return (
    <Modal titulo={titulo} onClose={onClose} largura="max-w-lg">
      <form
        className="space-y-3"
        onSubmit={async (e) => {
          e.preventDefault();
          setOcupado(true);
          setErro("");
          try {
            await onConfirmar({ motivo, sem_rastro: rastro });
            onClose();
          } catch (err) {
            setErro(err instanceof Error ? err.message : "Erro");
          } finally {
            setOcupado(false);
          }
        }}
      >
        <div className="text-sm">{texto}</div>
        {children}
        <label className="block space-y-1">
          <span className="label">Motivo</span>
          <input className="input w-full" value={motivo} onChange={(e) => setMotivo(e.target.value)} placeholder={estado?.motivo ?? undefined} />
        </label>
        {semRastro && (
          <label className="flex items-start gap-2 text-xs text-muted">
            <input type="checkbox" className="mt-0.5" checked={rastro} onChange={(e) => setRastro(e.target.checked)} />
            <span>
              <b className="text-text">Sem rastro</b>: não registra a ação nem na auditoria. Se ela alterar dados, não poderá ser desfeita.
            </span>
          </label>
        )}
        {digitar && (
          <label className="block space-y-1">
            <span className="text-xs text-muted">
              Para confirmar, digite <span className="font-mono text-text">{digitar}</span>
            </span>
            <input className="input w-full font-mono" value={conf} onChange={(e) => setConf(e.target.value)} />
          </label>
        )}
        {erro && <div className="text-sm text-danger">{erro}</div>}
        <button
          className={clsx("btn w-full justify-center", perigo ? "bg-danger text-white hover:bg-danger/90" : "btn-primary")}
          disabled={ocupado || !pronto || !motivo.trim() || (!!digitar && conf.trim() !== digitar)}
        >
          {ocupado ? "Aguarde…" : botao}
        </button>
      </form>
    </Modal>
  );
}

// ─── Edição genérica de um registro ──────────────────────────────────────────

type Tabela = "fontes" | "evidencias" | "contas" | "conversas" | "audios";

const SO_LEITURA: Record<Tabela, string[]> = {
  fontes: ["id"],
  evidencias: ["id"],
  contas: ["id"],
  conversas: ["id"],
  // Áudio: a hora se edita pela hora local (o UTC é recalculado), a conta acompanha a conversa e a
  // transcrição tem editor próprio.
  audios: ["id", "ts_utc", "ts_epoch", "conta_id", "transcricao", "transcricao_versao", "n_ocorrencias", "sessao"],
};

const NOMES: Record<Tabela, string> = { fontes: "fonte", evidencias: "evidência", contas: "conta", conversas: "conversa", audios: "áudio" };

type Valor = string | number | null;

function paraTexto(v: Valor) {
  return v == null ? "" : String(v);
}

export function EditarRegistro({ tabela, id, onClose }: { tabela: Tabela; id: number; onClose: () => void }) {
  const { data, isLoading } = useQuery({
    queryKey: ["registro-admin", tabela, id],
    queryFn: () => api.get<Record<string, Valor>>(`/admin/acervo/${tabela}/${id}`),
  });
  const [edit, setEdit] = useState<Record<string, string>>({});
  const acao = useAcaoAdmin();
  if (isLoading || !data)
    return (
      <Modal titulo={`Editar ${NOMES[tabela]} #${id}`} onClose={onClose}>
        <Carregando />
      </Modal>
    );
  const mudancas: Record<string, Valor> = {};
  for (const [k, v] of Object.entries(edit)) {
    if (v === paraTexto(data[k])) continue;
    mudancas[k] = v === "" ? null : typeof data[k] === "number" && v.trim() !== "" && !isNaN(Number(v)) ? Number(v) : v;
  }
  const n = Object.keys(mudancas).length;
  return (
    <ConfirmarAcao
      titulo={`Editar ${NOMES[tabela]} #${id}`}
      texto={
        <span className="text-muted">
          Campos como estão no banco. Campo vazio grava nulo.
          {tabela === "audios" && " A data/hora é a local do caso (AAAA-MM-DD HH:MM:SS); mudar a conversa leva junto a conta dela."}
        </span>
      }
      botao={n ? `Salvar ${n} alteração(ões)` : "Nada alterado"}
      pronto={n > 0}
      onClose={onClose}
      onConfirmar={async (o) => {
        await acao((forcar) => api.patch(`/admin/acervo/${tabela}/${id}`, { ...o, forcar, campos: mudancas }), `${NOMES[tabela]} #${id} atualizado(a).`);
      }}
    >
      <div className="grid max-h-[45vh] grid-cols-[auto_1fr] items-center gap-x-3 gap-y-1.5 overflow-y-auto pr-1">
        {Object.keys(data).map((k) => {
          const ro = SO_LEITURA[tabela].includes(k);
          const v = edit[k] ?? paraTexto(data[k]);
          const longo = v.length > 60;
          return (
            <label key={k} className="contents">
              <span className={clsx("font-mono text-[0.6875rem]", k in mudancas ? "text-danger" : "text-muted")}>{k}</span>
              {longo && !ro ? (
                <textarea className="input min-h-16 w-full font-mono text-xs" value={v} onChange={(e) => setEdit({ ...edit, [k]: e.target.value })} />
              ) : (
                <input
                  className={clsx("input w-full py-1 font-mono text-xs", ro && "opacity-60")}
                  disabled={ro}
                  value={v}
                  placeholder="nulo"
                  onChange={(e) => setEdit({ ...edit, [k]: e.target.value })}
                />
              )}
            </label>
          );
        })}
      </div>
    </ConfirmarAcao>
  );
}

export function EditarTranscricao({ id, texto, copias, onClose }: { id: number; texto: string; copias: number; onClose: () => void }) {
  const [v, setV] = useState(texto);
  const [todas, setTodas] = useState(true);
  const acao = useAcaoAdmin();
  return (
    <ConfirmarAcao
      titulo={`Editar a transcrição do áudio #${id}`}
      texto={
        <span className="text-muted">
          O texto vira a versão <span className="font-mono">manual</span> em uso; a do IPED fica guardada em Transcrições. A busca exata se atualiza na hora; o
          índice por significado e a análise ficam marcados como desatualizados.
        </span>
      }
      botao="Salvar transcrição"
      pronto={v !== texto}
      onClose={onClose}
      onConfirmar={async (o) => {
        await acao(
          (forcar) => api.patch(`/admin/acervo/audios/${id}`, { ...o, forcar, campos: { transcricao: v }, mesmo_conteudo: todas }),
          "Transcrição atualizada.",
        );
      }}
    >
      <textarea className="input min-h-40 w-full text-[0.9375rem] leading-relaxed" value={v} onChange={(e) => setV(e.target.value)} autoFocus />
      {copias > 1 && (
        <label className="flex items-center gap-2 text-xs text-muted">
          <input type="checkbox" checked={todas} onChange={(e) => setTodas(e.target.checked)} />
          Aplicar às {copias} ocorrências do mesmo arquivo (espelhos e encaminhamentos)
        </label>
      )}
    </ConfirmarAcao>
  );
}

// ─── Ações em lote sobre áudios (Explorador) ─────────────────────────────────

type Params = Record<string, string | number | boolean | null | undefined | (string | number)[]>;

export function AdminAudiosLote({
  marcados,
  filtros,
  total,
  semFiltro,
  onFeito,
}: {
  marcados: number[];
  filtros: object;
  total: number;
  /** A busca por significado não pode ser usada como seleção. */
  semFiltro?: boolean;
  onFeito: () => void;
}) {
  const { ativo } = useModoAdmin();
  const [modal, setModal] = useState<"apagar" | "mover" | "marcacoes" | null>(null);
  const [escopo, setEscopo] = useState<"marcados" | "filtro">(marcados.length ? "marcados" : "filtro");
  const [conversa, setConversa] = useState("");
  const [orfaos, setOrfaos] = useState(true);
  const [m, setM] = useState({ revisoes: false, etiquetas: false, etiqueta: "", triagem: false });
  const acao = useAcaoAdmin();
  if (!ativo) return null;
  const nAlvo = escopo === "marcados" ? marcados.length : total;
  const corpo = () => (escopo === "marcados" ? { ids: marcados } : { usar_filtro: true });
  const url = (p: string) => (escopo === "filtro" ? `${p}${qs(filtros as Params)}` : p);
  const abrir = (x: typeof modal) => {
    setEscopo(marcados.length ? "marcados" : "filtro");
    setModal(x);
  };
  const Escopo = (
    <div className="flex flex-wrap gap-3 text-sm">
      <label className={clsx("flex items-center gap-1.5", !marcados.length && "opacity-50")}>
        <input type="radio" disabled={!marcados.length} checked={escopo === "marcados"} onChange={() => setEscopo("marcados")} />
        Selecionados ({num(marcados.length)})
      </label>
      <label className={clsx("flex items-center gap-1.5", semFiltro && "opacity-50")} title={semFiltro ? "Indisponível na busca por significado" : undefined}>
        <input type="radio" disabled={semFiltro} checked={escopo === "filtro"} onChange={() => setEscopo("filtro")} />
        Todos do filtro atual ({num(total)})
      </label>
    </div>
  );
  const fim = () => {
    onFeito();
    setModal(null);
  };
  return (
    <>
      <span className="flex items-center gap-1 rounded-lg border border-danger/40 px-1.5 py-0.5">
        <ShieldAlert className="size-3.5 text-danger" />
        <button className="btn btn-ghost px-1.5 py-0.5 text-xs" onClick={() => abrir("mover")}>
          Mover
        </button>
        <button className="btn btn-ghost px-1.5 py-0.5 text-xs" onClick={() => abrir("marcacoes")}>
          Limpar marcações
        </button>
        <button className="btn btn-ghost px-1.5 py-0.5 text-xs text-danger" onClick={() => abrir("apagar")}>
          Apagar
        </button>
      </span>
      {modal === "apagar" && (
        <ConfirmarAcao
          titulo="Apagar áudios do caso"
          texto={
            <>
              Os áudios saem do caso com tudo o que depende deles (revisões, marcadores, transcrições alternativas, análise, vetores de voz e de busca). Os
              arquivos de evidência não são tocados. Pode ser desfeito em Operações.
            </>
          }
          botao={`Apagar ${num(nAlvo)} áudio(s)`}
          perigo
          digitar={nAlvo > 50 ? String(nAlvo) : undefined}
          pronto={nAlvo > 0}
          onClose={() => setModal(null)}
          onConfirmar={async (o) => {
            const r = await acao(
              (forcar) => api.post(url("/admin/acervo/audios/apagar"), { ...o, forcar, ...corpo(), limpar_orfaos: orfaos }),
              `${num(nAlvo)} áudio(s) apagado(s).`,
            );
            if (r) fim();
          }}
        >
          {Escopo}
          <label className="flex items-center gap-2 text-xs text-muted">
            <input type="checkbox" checked={orfaos} onChange={(e) => setOrfaos(e.target.checked)} />
            Apagar também as conversas e contas que ficarem sem nenhum áudio
          </label>
        </ConfirmarAcao>
      )}
      {modal === "mover" && (
        <ConfirmarAcao
          titulo="Mover áudios para outra conversa"
          texto={<>Os áudios passam para a conversa indicada (e para a conta dela). A análise das conversas envolvidas fica marcada como desatualizada.</>}
          botao={`Mover ${num(nAlvo)} áudio(s)`}
          pronto={nAlvo > 0 && /^\d+$/.test(conversa)}
          onClose={() => setModal(null)}
          onConfirmar={async (o) => {
            const r = await acao(
              (forcar) => api.post(url("/admin/acervo/audios/mover"), { ...o, forcar, ...corpo(), conversa_id: Number(conversa) }),
              "Áudios movidos.",
            );
            if (r) fim();
          }}
        >
          {Escopo}
          <label className="block space-y-1">
            <span className="label">Número (#) da conversa de destino</span>
            <input className="input w-40 font-mono" value={conversa} onChange={(e) => setConversa(e.target.value.trim())} placeholder="ex.: 42" />
          </label>
        </ConfirmarAcao>
      )}
      {modal === "marcacoes" && (
        <ConfirmarAcao
          titulo="Limpar marcações dos analistas"
          texto={<>Apaga o que foi marcado nos áudios. O resultado da IA não é tocado (só a decisão de triagem sobre ele).</>}
          botao="Limpar"
          perigo
          pronto={nAlvo > 0 && (m.revisoes || m.etiquetas || m.triagem)}
          onClose={() => setModal(null)}
          onConfirmar={async (o) => {
            const r = await acao(
              (forcar) => api.post(url("/admin/acervo/audios/marcacoes"), { ...o, forcar, ...corpo(), ...m, etiqueta: m.etiqueta.trim() || null }),
              "Marcações apagadas.",
            );
            if (r) fim();
          }}
        >
          {Escopo}
          <div className="space-y-1.5 text-sm">
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={m.revisoes} onChange={(e) => setM({ ...m, revisoes: e.target.checked })} />
              Revisões (relevância, verificado, nota)
            </label>
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={m.etiquetas} onChange={(e) => setM({ ...m, etiquetas: e.target.checked })} />
              Marcadores
              {m.etiquetas && (
                <input
                  className="input ml-2 w-44 py-0.5 text-xs"
                  placeholder="só esta (vazio = todas)"
                  value={m.etiqueta}
                  onChange={(e) => setM({ ...m, etiqueta: e.target.value })}
                />
              )}
            </label>
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={m.triagem} onChange={(e) => setM({ ...m, triagem: e.target.checked })} />
              Decisões de triagem da análise por IA
            </label>
          </div>
        </ConfirmarAcao>
      )}
    </>
  );
}

// ─── Um áudio (painel lateral) ───────────────────────────────────────────────

export function AdminAudio({ a, onApagado }: { a: { id: number; transcricao: string | null; n_ocorrencias: number }; onApagado: () => void }) {
  const { ativo } = useModoAdmin();
  const [modal, setModal] = useState<"texto" | "registro" | "apagar" | null>(null);
  const acao = useAcaoAdmin();
  if (!ativo) return null;
  return (
    <div className="flex flex-wrap items-center gap-1.5 rounded-xl border border-danger/40 px-2 py-1.5">
      <ShieldAlert className="size-3.5 text-danger" />
      <BotaoAdmin onClick={() => setModal("texto")}>Editar transcrição</BotaoAdmin>
      <BotaoAdmin onClick={() => setModal("registro")} titulo="Data/hora, conversa, nome e demais campos">
        Editar registro
      </BotaoAdmin>
      <BotaoAdmin perigo onClick={() => setModal("apagar")}>
        Apagar áudio
      </BotaoAdmin>
      {modal === "texto" && <EditarTranscricao id={a.id} texto={a.transcricao ?? ""} copias={a.n_ocorrencias} onClose={() => setModal(null)} />}
      {modal === "registro" && <EditarRegistro tabela="audios" id={a.id} onClose={() => setModal(null)} />}
      {modal === "apagar" && (
        <ConfirmarAcao
          titulo={`Apagar o áudio #${a.id}`}
          texto="O áudio sai do caso com tudo o que depende dele. O arquivo de evidência não é tocado. Pode ser desfeito em Operações."
          botao="Apagar áudio"
          perigo
          onClose={() => setModal(null)}
          onConfirmar={async (o) => {
            const r = await acao((forcar) => api.post("/admin/acervo/audios/apagar", { ...o, forcar, ids: [a.id] }), "Áudio apagado.");
            if (r) onApagado();
          }}
        />
      )}
    </div>
  );
}

// ─── Conversa e conta ────────────────────────────────────────────────────────

export function AdminConversa({ c, onApagada }: { c: { id: number; conta_id: number | null; n: number; nome: string; conta: string }; onApagada: () => void }) {
  const { ativo } = useModoAdmin();
  const [modal, setModal] = useState<"conversa" | "conta" | "fundir" | "apagar" | "apagar-conta" | null>(null);
  const [destino, setDestino] = useState("");
  const acao = useAcaoAdmin();
  if (!ativo) return null;
  return (
    <div className="mt-2 flex flex-wrap items-center gap-1.5 rounded-xl border border-danger/40 px-2 py-1.5">
      <ShieldAlert className="size-3.5 text-danger" />
      <BotaoAdmin onClick={() => setModal("conversa")}>Editar conversa</BotaoAdmin>
      {c.conta_id != null && <BotaoAdmin onClick={() => setModal("conta")}>Editar conta</BotaoAdmin>}
      <BotaoAdmin onClick={() => setModal("fundir")} titulo="Passa todos os áudios desta conversa para outra e apaga esta">
        Fundir em outra
      </BotaoAdmin>
      <BotaoAdmin perigo onClick={() => setModal("apagar")}>
        Apagar conversa
      </BotaoAdmin>
      {c.conta_id != null && (
        <BotaoAdmin perigo onClick={() => setModal("apagar-conta")}>
          Apagar conta inteira
        </BotaoAdmin>
      )}
      {modal === "conversa" && <EditarRegistro tabela="conversas" id={c.id} onClose={() => setModal(null)} />}
      {modal === "conta" && c.conta_id != null && <EditarRegistro tabela="contas" id={c.conta_id} onClose={() => setModal(null)} />}
      {modal === "fundir" && (
        <ConfirmarAcao
          titulo={`Fundir a conversa #${c.id} em outra`}
          texto={
            <>
              Os {num(c.n)} áudios de <b>{c.nome}</b> passam para a conversa de destino, e esta conversa é apagada (com a análise e a síntese dela). A análise
              da conversa de destino fica marcada como desatualizada.
            </>
          }
          botao="Fundir"
          pronto={/^\d+$/.test(destino) && Number(destino) !== c.id}
          onClose={() => setModal(null)}
          onConfirmar={async (o) => {
            const r = await acao(
              (forcar) => api.post(`/admin/acervo/conversas/${c.id}/fundir`, { ...o, forcar, destino: Number(destino) }),
              "Conversas fundidas.",
            );
            if (r) onApagada();
          }}
        >
          <label className="block space-y-1">
            <span className="label">Número (#) da conversa de destino</span>
            <input className="input w-40 font-mono" value={destino} onChange={(e) => setDestino(e.target.value.trim())} />
          </label>
        </ConfirmarAcao>
      )}
      {modal === "apagar" && (
        <ConfirmarAcao
          titulo={`Apagar a conversa #${c.id}`}
          texto={
            <>
              <b>{c.nome}</b> sai do caso com os {num(c.n)} áudios e tudo o que depende deles. Pode ser desfeito em Operações.
            </>
          }
          botao="Apagar conversa"
          perigo
          digitar={c.n > 50 ? String(c.id) : undefined}
          onClose={() => setModal(null)}
          onConfirmar={async (o) => {
            const r = await acao((forcar) => api.post(`/admin/acervo/conversas/${c.id}/apagar`, { ...o, forcar }), "Conversa apagada.");
            if (r) onApagada();
          }}
        />
      )}
      {modal === "apagar-conta" && c.conta_id != null && (
        <ConfirmarAcao
          titulo={`Apagar a conta ${c.conta}`}
          texto={
            <>
              A conta apreendida sai do caso com <b>todas</b> as conversas e áudios dela. Antes é feito um backup automático; pode ser desfeito em Operações.
            </>
          }
          botao="Apagar conta"
          perigo
          digitar={String(c.conta_id)}
          onClose={() => setModal(null)}
          onConfirmar={async (o) => {
            const r = await acao((forcar) => api.post(`/admin/acervo/contas/${c.conta_id}/apagar`, { ...o, forcar }), "Conta apagada.");
            if (r) onApagada();
          }}
        />
      )}
    </div>
  );
}

// ─── Participante (número em todas as contas) ────────────────────────────────

export function AdminParticipante({ numero, telefone, n, conversas }: { numero: string; telefone: string; n: number; conversas: number }) {
  const { ativo } = useModoAdmin();
  const [modal, setModal] = useState<"numero" | "apagar" | null>(null);
  const [novo, setNovo] = useState(numero);
  const acao = useAcaoAdmin();
  if (!ativo) return null;
  return (
    <span className="flex gap-1">
      <BotaoAdmin onClick={() => setModal("numero")} titulo="Corrigir o número em todas as conversas e contas" className="px-1.5 py-0.5">
        Número
      </BotaoAdmin>
      <BotaoAdmin perigo onClick={() => setModal("apagar")} titulo="Apagar todas as conversas com este número" className="px-1.5 py-0.5">
        Apagar
      </BotaoAdmin>
      {modal === "numero" && (
        <ConfirmarAcao
          titulo={`Corrigir o número ${telefone}`}
          texto="Troca o número em todas as conversas (e na conta, se for dono de backup). O rótulo e as ligações com o PIX seguem o número novo."
          botao="Trocar número"
          pronto={novo.replace(/\D/g, "").length >= 3 && novo.replace(/\D/g, "") !== numero}
          onClose={() => setModal(null)}
          onConfirmar={async (o) => {
            await acao((forcar) => api.post(`/admin/acervo/participantes/${numero}/numero`, { ...o, forcar, novo }), "Número corrigido.");
          }}
        >
          <label className="block space-y-1">
            <span className="label">Número novo (com DDI)</span>
            <input className="input w-60 font-mono" value={novo} onChange={(e) => setNovo(e.target.value)} />
          </label>
        </ConfirmarAcao>
      )}
      {modal === "apagar" && (
        <ConfirmarAcao
          titulo={`Apagar o participante ${telefone}`}
          texto={
            <>
              Apaga as {num(conversas)} conversa(s) com este número, em todas as contas, com os {num(n)} áudios delas. Pode ser desfeito em Operações.
            </>
          }
          botao="Apagar participante"
          perigo
          digitar={n > 50 ? numero : undefined}
          onClose={() => setModal(null)}
          onConfirmar={async (o) => {
            await acao((forcar) => api.post(`/admin/acervo/participantes/${numero}/apagar`, { ...o, forcar }), "Participante apagado.");
          }}
        />
      )}
    </span>
  );
}

// ─── Transcrições ────────────────────────────────────────────────────────────

export function AdminApagarVersao({ versao, audios, emUso }: { versao: string; audios: number; emUso: number }) {
  const [aberto, setAberto] = useState(false);
  const acao = useAcaoAdmin();
  return (
    <>
      <BotaoAdmin perigo onClick={() => setAberto(true)} titulo="Apagar esta versão de todos os áudios" className="ml-1 px-2 py-0.5">
        Apagar
      </BotaoAdmin>
      {aberto && (
        <ConfirmarAcao
          titulo={`Apagar a versão “${versao}”`}
          texto={
            <>
              Apaga a transcrição {versao} de {num(audios)} áudio(s).
              {emUso > 0 && ` Nos ${num(emUso)} em que ela está em uso, o texto volta a ser o original da fonte.`}
              {versao === "iped" && " Atenção: é a cópia guardada do texto original da fonte."} Pode ser desfeito em Operações.
            </>
          }
          botao="Apagar versão"
          perigo
          onClose={() => setAberto(false)}
          onConfirmar={async (o) => {
            await acao((forcar) => api.post(`/admin/acervo/transcricoes/versoes/${encodeURIComponent(versao)}/apagar`, { ...o, forcar }), "Versão apagada.");
          }}
        />
      )}
    </>
  );
}
