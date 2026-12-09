import clsx from "clsx";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Briefcase, Pencil, Plus, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "@/api/client";
import type { FusoInstalacao, Papel, UsuarioAdm } from "@/api/types";
import { useAuth } from "@/lib/auth";
import { Carregando, Modal, useToast } from "@/components/ui";
import { AcessosUsuario } from "@/components/Acessos";
import { dataHora, dicaUtc, fusoInstalacao } from "@/lib/format";
import { fusos } from "../Casos";

function NovoUsuario({ onClose }: { onClose: () => void }) {
  const [f, setF] = useState({ login: "", nome: "", senha: "", papel: "usuario" as Papel });
  const [erro, setErro] = useState("");
  const qc = useQueryClient();
  const toast = useToast();
  const apagado = useLoginApagado(f.login);
  return (
    <Modal titulo="Novo usuário" onClose={onClose} largura="max-w-sm">
      <form
        className="space-y-3"
        onSubmit={async (e) => {
          e.preventDefault();
          try {
            await api.post("/usuarios", { ...f, nome: f.nome || null });
            qc.invalidateQueries({ queryKey: ["usuarios"] });
            toast("Usuário criado.");
            onClose();
          } catch (err) {
            setErro(err instanceof Error ? err.message : "Erro");
          }
        }}
      >
        <input className="input w-full" placeholder="Login (letras, números, . _ -)" value={f.login} onChange={(e) => setF({ ...f, login: e.target.value })} />
        {apagado && <AvisoLoginApagado />}
        <input className="input w-full" placeholder="Nome completo" value={f.nome} onChange={(e) => setF({ ...f, nome: e.target.value })} />
        <input className="input w-full" type="password" placeholder="Senha (mín. 10)" value={f.senha} onChange={(e) => setF({ ...f, senha: e.target.value })} />
        <select className="input w-full" value={f.papel} onChange={(e) => setF({ ...f, papel: e.target.value as Papel })}>
          <option value="usuario">Usuário — só os casos liberados</option>
          <option value="admin">Administrador — todos os casos</option>
        </select>
        {f.papel === "usuario" && (
          <div className="text-xs text-muted">O usuário começa sem nenhum caso. Depois de criar, libere leitura ou escrita em “Casos”.</div>
        )}
        {erro && <div className="text-sm text-danger">{erro}</div>}
        <button className="btn btn-primary w-full justify-center" disabled={f.login.length < 3 || f.senha.length < 10}>
          Criar
        </button>
      </form>
    </Modal>
  );
}

const LOGIN_OK = /^[a-zA-Z0-9._-]{3,40}$/;

/** O login já pertenceu a um usuário apagado? (consulta com atraso enquanto se digita) */
function useLoginApagado(login: string, ignorar?: string) {
  const [alvo, setAlvo] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setAlvo(login.trim().toLowerCase()), 400);
    return () => clearTimeout(t);
  }, [login]);
  const { data } = useQuery({
    queryKey: ["login-apagado", alvo],
    queryFn: () => api.get<{ apagado: boolean }>("/usuarios/login-apagado", { login: alvo }),
    enabled: LOGIN_OK.test(alvo) && alvo !== ignorar,
  });
  return LOGIN_OK.test(alvo) && alvo !== ignorar && !!data?.apagado;
}

function AvisoLoginApagado() {
  return (
    <div className="rounded-lg border border-warn/40 bg-warn/10 p-2 text-xs text-warn">
      Este login já pertenceu a um usuário apagado. A auditoria antiga registra ações pelo login, então os registros dos dois vão aparecer com o mesmo nome.
    </div>
  );
}

function EditarUsuario({ u, proprio, onClose }: { u: UsuarioAdm; proprio: boolean; onClose: () => void }) {
  const [f, setF] = useState({ login: u.login, nome: u.nome ?? "", papel: u.papel, ativo: !!u.ativo, senha: "" });
  const [erro, setErro] = useState("");
  const qc = useQueryClient();
  const toast = useToast();
  const apagado = useLoginApagado(f.login, u.login);
  const login = f.login.trim().toLowerCase();
  const encerra = login !== u.login || !!f.senha || (u.ativo && !f.ativo);
  return (
    <Modal titulo={`Editar usuário ${u.login}`} onClose={onClose} largura="max-w-md">
      <form
        className="space-y-3"
        onSubmit={async (e) => {
          e.preventDefault();
          const body: Record<string, unknown> = {};
          if (login !== u.login) body.login = login;
          if (f.nome.trim() !== (u.nome ?? "")) body.nome = f.nome.trim();
          if (f.papel !== u.papel) body.papel = f.papel;
          if (f.ativo !== !!u.ativo) body.ativo = f.ativo;
          if (f.senha) body.senha = f.senha;
          if (!Object.keys(body).length) return onClose();
          try {
            await api.patch(`/usuarios/${u.id}`, body);
            qc.invalidateQueries({ queryKey: ["usuarios"] });
            toast("Usuário atualizado.");
            onClose();
          } catch (err) {
            setErro(err instanceof Error ? err.message : "Erro");
          }
        }}
      >
        <label className="block space-y-1">
          <span className="label">Login</span>
          <input className="input w-full font-mono" value={f.login} onChange={(e) => setF({ ...f, login: e.target.value })} />
        </label>
        {apagado && <AvisoLoginApagado />}
        <label className="block space-y-1">
          <span className="label">Nome completo</span>
          <input className="input w-full" value={f.nome} onChange={(e) => setF({ ...f, nome: e.target.value })} />
        </label>
        <label className="block space-y-1">
          <span className="label">Papel</span>
          <select className="input w-full" value={f.papel} disabled={proprio} onChange={(e) => setF({ ...f, papel: e.target.value as Papel })}>
            <option value="usuario">Usuário — só os casos liberados</option>
            <option value="admin">Administrador — todos os casos</option>
          </select>
        </label>
        {u.papel === "usuario" && f.papel === "admin" && (
          <div className="text-xs text-muted">Como administrador, passa a acessar todos os casos; os acessos por caso dele são descartados.</div>
        )}
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={f.ativo} disabled={proprio} onChange={(e) => setF({ ...f, ativo: e.target.checked })} />
          Ativo (pode entrar)
        </label>
        <label className="block space-y-1">
          <span className="label">Nova senha (deixe em branco para manter)</span>
          <input
            className="input w-full"
            type="password"
            autoComplete="new-password"
            placeholder="mín. 10 caracteres"
            value={f.senha}
            onChange={(e) => setF({ ...f, senha: e.target.value })}
          />
        </label>
        {proprio && (
          <div className="text-xs text-muted">Este é o seu usuário: papel e situação não podem ser alterados enquanto você está conectado com ele.</div>
        )}
        {encerra && (
          <div className="text-xs text-muted">
            Ao salvar, as sessões abertas de <span className="font-mono">{u.login}</span> serão encerradas
            {proprio ? " — inclusive a sua; entre de novo com o novo login/senha" : ""}.
            {login !== u.login && " Registros antigos (auditoria, tarefas) continuam com o login anterior."}
          </div>
        )}
        {erro && <div className="text-sm text-danger">{erro}</div>}
        <button className="btn btn-primary w-full justify-center" disabled={!LOGIN_OK.test(login) || (!!f.senha && f.senha.length < 10)}>
          Salvar
        </button>
      </form>
    </Modal>
  );
}

function ApagarUsuario({ u, onClose }: { u: UsuarioAdm; onClose: () => void }) {
  const [conf, setConf] = useState("");
  const [erro, setErro] = useState("");
  const qc = useQueryClient();
  const toast = useToast();
  return (
    <Modal titulo={`Apagar usuário ${u.login}`} onClose={onClose} largura="max-w-md">
      <form
        className="space-y-3"
        onSubmit={async (e) => {
          e.preventDefault();
          try {
            await api.post(`/usuarios/${u.id}/apagar`, { confirmacao: conf });
            qc.invalidateQueries({ queryKey: ["usuarios"] });
            toast(`Usuário ${u.login} apagado.`);
            onClose();
          } catch (err) {
            setErro(err instanceof Error ? err.message : "Erro");
          }
        }}
      >
        <div className="text-sm">
          O usuário é removido de vez e as sessões dele são encerradas. A auditoria e as tarefas já registradas continuam com o login{" "}
          <span className="font-mono">{u.login}</span> como texto. Para só bloquear o acesso, prefira desativar.
        </div>
        <label className="block space-y-1">
          <span className="label">Digite o login para confirmar</span>
          <input className="input w-full font-mono" autoFocus value={conf} onChange={(e) => setConf(e.target.value)} placeholder={u.login} />
        </label>
        {erro && <div className="text-sm text-danger">{erro}</div>}
        <button className="btn w-full justify-center bg-danger text-white hover:bg-danger/90" disabled={conf.trim().toLowerCase() !== u.login}>
          <Trash2 className="size-4" /> Apagar definitivamente
        </button>
      </form>
    </Modal>
  );
}

/** Fuso de exibição do que não pertence a um caso (auditoria da instância, usuários, tarefas) e padrão dos casos novos. */
function FusoDaInstalacao() {
  const qc = useQueryClient();
  const toast = useToast();
  const { data } = useQuery({ queryKey: ["fuso-instalacao"], queryFn: () => api.get<FusoInstalacao>("/instancia/fuso") });
  const salvar = useMutation({
    mutationFn: (fuso: string) => api.put<FusoInstalacao>("/instancia/fuso", { fuso }),
    onSuccess: async (r) => {
      await qc.invalidateQueries({ queryKey: ["fuso-instalacao"] });
      qc.invalidateQueries({ predicate: (q) => q.queryKey[0] !== "fuso-instalacao" });
      toast(`Fuso da instalação: ${r.fuso}.`);
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  if (!data) return null;
  return (
    <label
      className="flex items-center gap-2 text-sm"
      title="Horários do que não pertence a um caso (auditoria da instância, usuários, tarefas) e fuso padrão dos casos novos. Os de cada caso seguem o fuso do caso (Configurar caso)."
    >
      <span className="text-muted">Fuso da instalação</span>
      <select className="input" value={data.fuso} disabled={salvar.isPending} onChange={(e) => salvar.mutate(e.target.value)}>
        {(fusos().includes(data.fuso) ? fusos() : [data.fuso, ...fusos()]).map((z) => (
          <option key={z}>{z}</option>
        ))}
      </select>
    </label>
  );
}

export function UsuariosTab() {
  const { data, isLoading } = useQuery({ queryKey: ["usuarios"], queryFn: () => api.get<UsuarioAdm[]>("/usuarios") });
  const qc = useQueryClient();
  const toast = useToast();
  const { user } = useAuth();
  const [novo, setNovo] = useState(false);
  const [edicao, setEdicao] = useState<UsuarioAdm | null>(null);
  const [apagar, setApagar] = useState<UsuarioAdm | null>(null);
  const [acessos, setAcessos] = useState<UsuarioAdm | null>(null);
  const editar = useMutation({
    mutationFn: ({ id, ...body }: { id: number; papel?: Papel; ativo?: boolean }) => api.patch(`/usuarios/${id}`, body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["usuarios"] });
      toast("Usuário atualizado.");
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  if (isLoading) return <Carregando />;
  return (
    <>
      <div className="mb-3 flex flex-wrap items-center justify-end gap-2">
        <FusoDaInstalacao />
        <div className="flex-1" />
        <button className="btn btn-primary" onClick={() => setNovo(true)}>
          <Plus className="size-4" /> Novo usuário
        </button>
      </div>
      <div className="card overflow-hidden">
        <table className="w-full text-sm">
          <thead className="bg-surface-2/60 text-left">
            <tr className="[&>th]:label [&>th]:px-4 [&>th]:py-2.5">
              <th>Login</th>
              <th>Nome</th>
              <th>Papel</th>
              <th>Casos</th>
              <th>Situação</th>
              <th>Criado em</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {data?.map((u) => (
              <tr key={u.id} className="border-t border-border/60 [&>td]:px-4 [&>td]:py-2.5">
                <td className="font-mono">{u.login}</td>
                <td>{u.nome}</td>
                <td>
                  <select
                    className="input py-1 text-xs"
                    value={u.papel}
                    disabled={u.id === user?.id}
                    onChange={(e) => editar.mutate({ id: u.id, papel: e.target.value as Papel })}
                  >
                    <option value="admin">administrador</option>
                    <option value="usuario">usuário</option>
                  </select>
                </td>
                <td>
                  {u.papel === "admin" ? (
                    <span className="text-xs text-muted">todos</span>
                  ) : (
                    <button className="btn btn-ghost px-2 py-1 text-xs" title="Casos liberados para este usuário" onClick={() => setAcessos(u)}>
                      <Briefcase className="size-3.5" />
                      {u.n_escrita + u.n_leitura === 0
                        ? "nenhum"
                        : [u.n_escrita && `${u.n_escrita} escrita`, u.n_leitura && `${u.n_leitura} leitura`].filter(Boolean).join(" · ")}
                    </button>
                  )}
                </td>
                <td>
                  <button
                    className={clsx("chip", u.ativo ? "text-ok" : "text-danger")}
                    disabled={u.id === user?.id}
                    title={u.id === user?.id ? "Seu usuário" : u.ativo ? "Clique para desativar" : "Clique para reativar"}
                    onClick={() => editar.mutate({ id: u.id, ativo: !u.ativo })}
                  >
                    {u.ativo ? "ativo" : "desativado"}
                  </button>
                </td>
                <td className="text-xs text-muted" title={dicaUtc(u.criado_em)}>
                  {dataHora(u.criado_em, false, fusoInstalacao())}
                </td>
                <td className="whitespace-nowrap text-right">
                  <button className="btn btn-ghost text-xs" onClick={() => setEdicao(u)}>
                    <Pencil className="size-3.5" /> Editar
                  </button>
                  <button
                    className="btn btn-ghost text-xs text-danger disabled:opacity-40"
                    disabled={u.id === user?.id}
                    title={u.id === user?.id ? "Você não pode apagar o próprio usuário" : undefined}
                    onClick={() => setApagar(u)}
                  >
                    <Trash2 className="size-3.5" /> Apagar
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {novo && <NovoUsuario onClose={() => setNovo(false)} />}
      {edicao && <EditarUsuario u={edicao} proprio={edicao.id === user?.id} onClose={() => setEdicao(null)} />}
      {apagar && <ApagarUsuario u={apagar} onClose={() => setApagar(null)} />}
      {acessos && <AcessosUsuario uid={acessos.id} login={acessos.login} onClose={() => setAcessos(null)} />}
    </>
  );
}
