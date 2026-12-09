// Modo administrador: sessão elevada (senha + motivo) que libera alterar ou apagar qualquer coisa.
// Toda ação do modo passa por `executar`, que trata os avisos da API (409: conflitos ou tarefas em
// andamento → confirmar "Forçar mesmo assim"; 423: o modo expirou → pede para ativar de novo).

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ShieldAlert, ShieldCheck } from "lucide-react";
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { ApiError, api, setOnModoAdmin } from "@/api/client";
import type { EstadoModo } from "@/api/types";
import { useAuth } from "@/lib/auth";
import { Modal, useToast } from "./ui";

/** Opções comuns a toda ação do modo: motivo (vazio = o da sessão), forçar e sem rastro. */
export interface OpcoesAcao {
  motivo?: string;
  forcar?: boolean;
  sem_rastro?: boolean;
}

interface Aviso {
  tipo: "conflitos" | "tarefas";
  mensagem: string;
  total?: number;
  conflitos?: { tabela: string; chave: Record<string, unknown>; motivo: string }[];
  tarefas?: { id: number; titulo: string; estado: string }[];
}

interface Ctx {
  estado: EstadoModo | undefined;
  ativo: boolean;
  pedirAtivacao: () => void;
  sair: () => Promise<void>;
  /** Executa a ação; se a API avisar (409), pergunta e repete com forcar=true. */
  executar: <T>(fn: (forcar: boolean) => Promise<T>) => Promise<T | undefined>;
}

const ModoCtx = createContext<Ctx | null>(null);

export function useModoAdmin() {
  const c = useContext(ModoCtx);
  if (!c) throw new Error("useModoAdmin fora do ModoAdminProvider");
  return c;
}

const hora = (iso?: string | null) => (iso ? new Date(iso).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" }) : "");

export function ModoAdminProvider({ children }: { children: ReactNode }) {
  const { admin } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [pedindo, setPedindo] = useState(false);
  const [aviso, setAviso] = useState<{ aviso: Aviso; ok: () => void; cancelar: () => void } | null>(null);
  const { data: estado } = useQuery({
    queryKey: ["modo-admin"],
    queryFn: () => api.get<EstadoModo>("/admin/modo"),
    enabled: admin,
    refetchInterval: 60_000,
  });
  const ativo = !!estado?.ativo;

  useEffect(() => {
    if (!admin) return;
    setOnModoAdmin(() => {
      qc.invalidateQueries({ queryKey: ["modo-admin"] });
      setPedindo(true);
    });
    return () => setOnModoAdmin(null);
  }, [admin, qc]);

  const sair = useCallback(async () => {
    await api.post("/admin/modo/sair");
    qc.invalidateQueries({ queryKey: ["modo-admin"] });
    toast("Modo administrador encerrado.");
  }, [qc, toast]);

  const executar = useCallback(
    async <T,>(fn: (forcar: boolean) => Promise<T>): Promise<T | undefined> => {
      try {
        const r = await fn(false);
        qc.invalidateQueries({ queryKey: ["modo-admin"] });
        return r;
      } catch (e) {
        const d = e instanceof ApiError && e.status === 409 ? (e.detalhe as Aviso | undefined) : undefined;
        if (d && (d.tipo === "conflitos" || d.tipo === "tarefas")) {
          const confirmou = await new Promise<boolean>((resolve) => setAviso({ aviso: d, ok: () => resolve(true), cancelar: () => resolve(false) }));
          setAviso(null);
          if (!confirmou) return undefined;
          return await fn(true);
        }
        if (e instanceof ApiError && e.status === 423) return undefined; // já pediu a ativação
        throw e;
      }
    },
    [qc],
  );

  return (
    <ModoCtx.Provider value={{ estado, ativo, pedirAtivacao: () => setPedindo(true), sair, executar }}>
      {children}
      {pedindo && <AtivarModo estado={estado} onClose={() => setPedindo(false)} />}
      {aviso && <ConfirmarForcar aviso={aviso.aviso} onOk={aviso.ok} onCancelar={aviso.cancelar} />}
    </ModoCtx.Provider>
  );
}

function AtivarModo({ estado, onClose }: { estado?: EstadoModo; onClose: () => void }) {
  const [senha, setSenha] = useState("");
  const [motivo, setMotivo] = useState(estado?.motivo ?? "");
  const [erro, setErro] = useState("");
  const qc = useQueryClient();
  const toast = useToast();
  return (
    <Modal titulo="Ativar o modo administrador" onClose={onClose} largura="max-w-md">
      <form
        className="space-y-3"
        onSubmit={async (e) => {
          e.preventDefault();
          try {
            await api.post("/admin/modo", { senha, motivo });
            qc.invalidateQueries({ queryKey: ["modo-admin"] });
            toast("Modo administrador ativo.");
            onClose();
          } catch (err) {
            setErro(err instanceof Error ? err.message : "Erro");
          }
        }}
      >
        <div className="text-sm text-muted">
          Libera alterar e apagar qualquer dado do caso. Cada ação fica registrada com o motivo abaixo e pode ser desfeita em Administração → Operações (salvo
          quando feita "sem rastro"). O modo expira após {estado?.inatividade_min ?? 30} min sem uso.
        </div>
        <label className="block space-y-1">
          <span className="label">Motivo da sessão</span>
          <input
            className="input w-full"
            autoFocus
            placeholder="Ex.: limpeza das fontes duplicadas"
            value={motivo}
            onChange={(e) => setMotivo(e.target.value)}
          />
        </label>
        <label className="block space-y-1">
          <span className="label">Sua senha</span>
          <input className="input w-full" type="password" autoComplete="current-password" value={senha} onChange={(e) => setSenha(e.target.value)} />
        </label>
        {erro && <div className="text-sm text-danger">{erro}</div>}
        <button className="btn w-full justify-center bg-danger text-white hover:bg-danger/90" disabled={!senha || motivo.trim().length < 5}>
          <ShieldAlert className="size-4" /> Ativar
        </button>
      </form>
    </Modal>
  );
}

function ConfirmarForcar({ aviso, onOk, onCancelar }: { aviso: Aviso; onOk: () => void; onCancelar: () => void }) {
  return (
    <Modal titulo={aviso.tipo === "tarefas" ? "Há tarefas em andamento" : "Dados mudaram depois"} onClose={onCancelar} largura="max-w-lg">
      <div className="space-y-3 text-sm">
        <div>{aviso.mensagem}</div>
        {aviso.tipo === "tarefas" && (
          <div className="text-muted">
            A tarefa pode estar lendo ou gravando os dados que serão alterados; o resultado dela pode ficar inconsistente. Se possível, espere terminar ou
            cancele-a.
          </div>
        )}
        {aviso.tipo === "conflitos" && (
          <>
            <div className="text-muted">Desfazer vai sobrescrever essas mudanças posteriores.</div>
            <div className="max-h-56 overflow-y-auto rounded-lg bg-surface-2 p-2 font-mono text-[0.6875rem]">
              {aviso.conflitos?.map((c, i) => (
                <div key={i}>
                  {c.tabela} {JSON.stringify(c.chave)} — {c.motivo}
                </div>
              ))}
              {(aviso.total ?? 0) > (aviso.conflitos?.length ?? 0) && <div>… e mais {(aviso.total ?? 0) - (aviso.conflitos?.length ?? 0)}</div>}
            </div>
          </>
        )}
        <div className="flex justify-end gap-2">
          <button className="btn" onClick={onCancelar}>
            Cancelar
          </button>
          <button className="btn bg-danger text-white hover:bg-danger/90" onClick={onOk}>
            Forçar mesmo assim
          </button>
        </div>
      </div>
    </Modal>
  );
}

/** Faixa vermelha no topo enquanto o modo está ativo. */
export function FaixaModoAdmin() {
  const { estado, ativo, sair, pedirAtivacao } = useModoAdmin();
  const [, setTique] = useState(0);
  const ref = useRef<number>();
  useEffect(() => {
    ref.current = window.setInterval(() => setTique((t) => t + 1), 30_000);
    return () => window.clearInterval(ref.current);
  }, []);
  if (!ativo || !estado) return null;
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 bg-danger px-4 py-1.5 text-xs text-white">
      <ShieldAlert className="size-4 shrink-0" />
      <span className="font-semibold">Modo administrador ativo</span>
      <span className="min-w-0 flex-1 truncate opacity-90" title={estado.motivo ?? undefined}>
        Motivo: {estado.motivo}
      </span>
      <span className="opacity-80">expira às {hora(estado.expira_em)} sem uso</span>
      <button className="rounded px-2 py-0.5 hover:bg-white/15" onClick={pedirAtivacao}>
        Trocar motivo
      </button>
      <button className="rounded border border-white/40 px-2 py-0.5 font-medium hover:bg-white/15" onClick={sair}>
        Sair do modo
      </button>
    </div>
  );
}

/** Botão da barra lateral (só admin). */
/** ``trilho``: só o ícone (barra lateral recolhida). */
export function BotaoModoAdmin({ trilho }: { trilho?: boolean } = {}) {
  const { admin } = useAuth();
  const { ativo, pedirAtivacao, sair } = useModoAdmin();
  if (!admin) return null;
  if (trilho)
    return (
      <button
        className={ativo ? "btn p-2.5 text-danger hover:bg-danger/10" : "btn btn-ghost p-2.5"}
        onClick={ativo ? sair : pedirAtivacao}
        title={ativo ? "Modo administrador ligado: clique para sair" : "Modo administrador: libera alterar e apagar qualquer dado (pede a senha)"}
        aria-label={ativo ? "Sair do modo administrador" : "Modo administrador"}
      >
        {ativo ? <ShieldAlert className="size-[1.125rem]" /> : <ShieldCheck className="size-[1.125rem]" />}
      </button>
    );
  return (
    <button
      className={
        ativo
          ? "flex w-full items-center gap-2 rounded-xl border border-danger/60 bg-danger/10 px-3 py-2 text-xs font-medium text-danger hover:bg-danger/20"
          : "flex w-full items-center gap-2 rounded-xl border border-border px-3 py-2 text-xs text-muted hover:border-border-strong hover:text-text"
      }
      onClick={ativo ? sair : pedirAtivacao}
      title={ativo ? "Clique para sair do modo administrador" : "Libera alterar e apagar qualquer dado (pede a senha)"}
    >
      {ativo ? <ShieldAlert className="size-4" /> : <ShieldCheck className="size-4" />}
      {ativo ? "Sair do modo administrador" : "Modo administrador"}
    </button>
  );
}
