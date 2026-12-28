// Administração › Tokens: os tokens de acesso do MCP (o que o Claude usa), quem lê o quê e o que já foi lido.

import clsx from "clsx";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState, type ReactNode } from "react";
import { api } from "@/api/client";
import type { CasoDoPainel, ChaveToken, PainelTokens, TokenAcesso, UsoToken } from "@/api/types";
import { BotaoAdmin } from "@/components/AdminAcoes";
import { useModoAdmin } from "@/components/ModoAdmin";
import { Carregando, Erro, Modal, useToast } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { data, dataHora, dicaUtc, fusoInstalacao } from "@/lib/format";
import { inativo, useApagar } from "./tokensApagar";
import { ChaveNova, GuiaLigar } from "./tokensLigar";

const CURTO: Record<string, string> = {
  ler: "mensagens",
  imagens: "imagens",
  rede: "rede",
  biometria: "vozes e rostos",
  sugestoes: "sugestões da IA",
  cruzar: "cruzar casos",
};

const ACOES: Record<string, string> = {
  listar_casos: "Listou os casos",
  painel_caso: "Viu o painel do caso",
  listar_conversas: "Listou as conversas",
  buscar_itens: "Buscou itens",
  ler_conversa: "Leu uma conversa",
  ler_item: "Leu um item",
  listar_pessoas: "Listou as pessoas",
  listar_fotos_perfil: "Listou as fotos de perfil",
  ler_foto_perfil: "Viu uma foto de perfil",
  listar_quadros_video: "Listou os quadros de um vídeo",
  ler_imagem: "Viu uma imagem",
  rede_vinculos: "Consultou os vínculos de uma pessoa",
  rede_caminho: "Buscou o caminho entre duas pessoas",
  listar_identificadores: "Listou os identificadores",
  resumo_analise: "Viu o resumo da análise",
  listar_fatos: "Listou os fatos",
  ler_dossie: "Leu um dossiê",
  listar_vozes: "Listou as vozes",
  listar_rostos: "Listou os rostos",
  cruzar_casos: "Cruzou com outros casos",
  onde_aparece: "Procurou uma chave entre os casos",
  buscar_entre_casos: "Buscou em vários casos",
  mensagens_em_comum: "Comparou mensagens de dois casos",
};
export const nomeFerramenta = (f: string) => ACOES[f] ?? f;

const ESTADOS: Record<TokenAcesso["estado"], [string, string]> = {
  ativo: ["Ativo", "text-ok"],
  pausado: ["Pausado", "text-warn"],
  suspenso: ["Suspenso", "text-warn"],
  expirado: ["Vencido", "text-muted"],
  dono_inativo: ["Dono desativado", "text-muted"],
  revogado: ["Revogado", "text-muted"],
};

const quando = (ts: string) => dataHora(ts, false, fusoInstalacao());

function validade(t: TokenAcesso) {
  if (!t.expira_em) return "sem validade";
  return `${t.estado === "expirado" ? "venceu em" : "vale até"} ${data(t.expira_em, fusoInstalacao())}`;
}

function casosTexto(t: TokenAcesso, casos: CasoDoPainel[]) {
  if (t.admin) return "Todos, inclusive os novos";
  if (t.casos === null) return "Todos os que o dono enxerga";
  return t.casos.map((s) => casos.find((c) => c.slug === s)?.nome ?? s).join(", ") || "Nenhum";
}

function podeTexto(t: TokenAcesso) {
  if (t.admin) return "Tudo, inclusive cruzar casos";
  const s = t.permissoes.map((p) => CURTO[p] ?? p).join(", ");
  return s ? s[0].toUpperCase() + s.slice(1) : "Só listar os casos";
}

const mensagem = (e: unknown) => (e instanceof Error ? e.message : "Erro");

/** Ação que muda tokens: recarrega o painel e o registro de uso. */
function useMudar() {
  const qc = useQueryClient();
  const toast = useToast();
  const recarregar = () => {
    qc.invalidateQueries({ queryKey: ["tokens"] });
    qc.invalidateQueries({ queryKey: ["tokens-uso"] });
  };
  const mutacao = useMutation({
    mutationFn: (acao: () => Promise<unknown>) => acao(),
    onSuccess: recarregar,
    onError: (e) => toast(mensagem(e), "erro"),
  });
  return { recarregar, mutacao };
}

// ─── Janelas ─────────────────────────────────────────────────────────────────

function CampoSenha({ valor, onChange }: { valor: string; onChange: (v: string) => void }) {
  return (
    <label className="block space-y-1">
      <span className="label">Sua senha</span>
      <input className="input w-full" type="password" autoComplete="current-password" value={valor} onChange={(e) => onChange(e.target.value)} />
    </label>
  );
}

const Opcao = ({ children, className }: { children: ReactNode; className?: string }) => (
  <label className={clsx("flex cursor-pointer items-start gap-2.5 rounded-lg border border-border px-3 py-2 text-sm", className)}>{children}</label>
);

const alterna = (lista: string[], x: string) => (lista.includes(x) ? lista.filter((y) => y !== x) : [...lista, x]);

function FormToken({
  painel,
  token,
  onClose,
  onChave,
}: {
  painel: PainelTokens;
  token: TokenAcesso | null;
  onClose: () => void;
  onChave: (chave: string) => void;
}) {
  const { user } = useAuth();
  const toast = useToast();
  const { recarregar } = useMudar();
  const [f, setF] = useState(() => ({
    nome: token?.nome ?? "",
    usuario: token?.login ?? user?.login ?? "",
    tipo: token?.tipo ?? (user?.papel === "admin" ? "admin" : "limitado"),
    todos: token ? token.tipo === "limitado" && token.casos === null : false,
    casos: token?.casos ?? [],
    permissoes: token && token.tipo === "limitado" ? token.permissoes : ["ler", "imagens", "rede"],
    dias: token ? "manter" : "0",
    senha: "",
  }));
  const [erro, setErro] = useState("");
  const [enviando, setEnviando] = useState(false);
  const muda = (p: Partial<typeof f>) => {
    setF((a) => ({ ...a, ...p }));
    setErro("");
  };
  const donoAdmin = painel.usuarios.find((u) => u.login === f.usuario)?.papel === "admin";
  const admin = f.tipo === "admin";
  const pedeSenha = admin || token?.tipo === "admin";
  const todos = f.todos && !donoAdmin;

  const salvar = async () => {
    if (!f.nome.trim()) return setErro("Dê um nome ao token.");
    if (!admin && !todos && !f.casos.length) return setErro("Marque pelo menos um caso.");
    if (!admin && !f.permissoes.length) return setErro("Marque pelo menos uma permissão.");
    if (pedeSenha && !f.senha) return setErro("Informe a sua senha.");
    const corpo = {
      nome: f.nome.trim(),
      tipo: f.tipo,
      ...(admin ? {} : { casos: todos ? null : f.casos, permissoes: f.permissoes }),
      ...(f.dias === "manter" ? {} : { dias: Number(f.dias) || null }),
      ...(pedeSenha ? { senha: f.senha } : {}),
    };
    setEnviando(true);
    try {
      if (token) {
        await api.patch(`/tokens/${token.id}`, corpo);
        toast("Token atualizado. A chave continua a mesma.");
        onClose();
      } else {
        const r = await api.post<ChaveToken>("/tokens", { ...corpo, usuario: f.usuario });
        onChave(r.chave);
      }
      recarregar();
    } catch (e) {
      setErro(mensagem(e));
    } finally {
      setEnviando(false);
    }
  };

  return (
    <Modal titulo={token ? "Editar token" : "Novo token"} onClose={onClose} largura="max-w-xl">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          void salvar();
        }}
      >
        <label className="block space-y-1">
          <span className="label">Nome</span>
          <input
            className="input w-full"
            placeholder="Onde vai ser usado, ex.: Claude Code"
            maxLength={100}
            value={f.nome}
            onChange={(e) => muda({ nome: e.target.value })}
          />
        </label>
        <label className="block space-y-1">
          <span className="label">Dono</span>
          <select className="input w-full" value={f.usuario} disabled={!!token} onChange={(e) => muda({ usuario: e.target.value, tipo: "limitado" })}>
            {painel.usuarios.map((u) => (
              <option key={u.login} value={u.login}>
                {u.login} ({u.papel === "admin" ? "administrador" : "usuário"})
              </option>
            ))}
          </select>
        </label>
        <div className="grid gap-2 sm:grid-cols-2">
          <Opcao className={donoAdmin ? undefined : "opacity-50"}>
            <input type="radio" name="tipo" className="mt-1" checked={admin} disabled={!donoAdmin} onChange={() => muda({ tipo: "admin" })} />
            <span>
              <b>Admin</b>
              <span className="block text-muted">Tudo, em todos os casos, inclusive casos e funções que ainda vão existir.</span>
            </span>
          </Opcao>
          <Opcao>
            <input type="radio" name="tipo" className="mt-1" checked={!admin} onChange={() => muda({ tipo: "limitado" })} />
            <span>
              <b>Limitado</b>
              <span className="block text-muted">Só os casos e as permissões que você marcar.</span>
            </span>
          </Opcao>
        </div>
        {!admin && (
          <>
            <fieldset className="space-y-2">
              <legend className="label mb-1">Casos</legend>
              {!donoAdmin && (
                <Opcao>
                  <input type="checkbox" className="mt-1" checked={f.todos} onChange={(e) => muda({ todos: e.target.checked })} />
                  <span>Todos os que o dono enxerga, inclusive os futuros</span>
                </Opcao>
              )}
              {!todos &&
                painel.casos.map((c) => (
                  <Opcao key={c.slug}>
                    <input type="checkbox" className="mt-1" checked={f.casos.includes(c.slug)} onChange={() => muda({ casos: alterna(f.casos, c.slug) })} />
                    <span>{c.nome}</span>
                  </Opcao>
                ))}
            </fieldset>
            <fieldset>
              <legend className="label mb-1">Pode</legend>
              <div className="grid gap-2 sm:grid-cols-2">
                {painel.permissoes.map((p) => (
                  <Opcao key={p.chave}>
                    <input
                      type="checkbox"
                      className="mt-1"
                      checked={f.permissoes.includes(p.chave)}
                      onChange={() => muda({ permissoes: alterna(f.permissoes, p.chave) })}
                    />
                    <span>{p.nome}</span>
                  </Opcao>
                ))}
              </div>
            </fieldset>
          </>
        )}
        <label className="block space-y-1">
          <span className="label">Validade</span>
          <select className="input w-full" value={f.dias} onChange={(e) => muda({ dias: e.target.value })}>
            {token && <option value="manter">Manter ({validade(token)})</option>}
            <option value="0">Sem validade (até você revogar)</option>
            <option value="30">30 dias</option>
            <option value="90">90 dias</option>
            <option value="365">1 ano</option>
          </select>
        </label>
        {admin && (
          <div className="rounded-lg border border-warn/40 bg-warn/10 p-2.5 text-sm text-warn">Quem tiver esta chave lê todos os casos autorizados.</div>
        )}
        {pedeSenha && <CampoSenha valor={f.senha} onChange={(senha) => muda({ senha })} />}
        {erro && (
          <div role="alert" className="text-sm text-danger">
            {erro}
          </div>
        )}
        <div className="flex justify-end gap-2">
          <button type="button" className="btn" onClick={onClose}>
            Cancelar
          </button>
          <button className="btn btn-primary" disabled={enviando}>
            {token ? "Salvar" : "Criar token"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

function Confirmar({
  titulo,
  texto,
  botao,
  pedeSenha,
  onClose,
  onConfirmar,
}: {
  titulo: string;
  texto: ReactNode;
  botao: string;
  pedeSenha?: boolean;
  onClose: () => void;
  onConfirmar: (senha: string) => Promise<void>;
}) {
  const [senha, setSenha] = useState("");
  const [erro, setErro] = useState("");
  const [enviando, setEnviando] = useState(false);
  return (
    <Modal titulo={titulo} onClose={onClose} largura="max-w-md">
      <form
        className="space-y-3"
        onSubmit={async (e) => {
          e.preventDefault();
          setEnviando(true);
          try {
            await onConfirmar(senha);
          } catch (err) {
            setErro(mensagem(err));
            setEnviando(false);
          }
        }}
      >
        <div className="text-sm">{texto}</div>
        {pedeSenha && <CampoSenha valor={senha} onChange={setSenha} />}
        {erro && (
          <div role="alert" className="text-sm text-danger">
            {erro}
          </div>
        )}
        <div className="flex justify-end gap-2">
          <button type="button" className="btn" onClick={onClose}>
            Cancelar
          </button>
          <button className="btn btn-primary" disabled={enviando || (pedeSenha && !senha)}>
            {botao}
          </button>
        </div>
      </form>
    </Modal>
  );
}

function Autorizar({ caso, onClose }: { caso: CasoDoPainel; onClose: () => void }) {
  const [texto, setTexto] = useState("");
  const [erro, setErro] = useState("");
  const toast = useToast();
  const { recarregar } = useMudar();
  return (
    <Modal titulo="Autorização para LLM externo" onClose={onClose} largura="max-w-md">
      <form
        className="space-y-3"
        onSubmit={async (e) => {
          e.preventDefault();
          try {
            await api.post(`/tokens/casos/${caso.slug}/autorizacao`, { texto });
            recarregar();
            toast("Autorização registrada.");
            onClose();
          } catch (err) {
            setErro(mensagem(err));
          }
        }}
      >
        <div className="text-sm">
          O conteúdo de <b>{caso.nome}</b> lido por token vai para o Claude, fora desta máquina. Registre a autorização uma vez por caso; ela vale para todos os
          tokens.
        </div>
        <label className="block space-y-1">
          <span className="label">Fundamento da autorização</span>
          <textarea
            className="input w-full"
            rows={3}
            maxLength={2000}
            placeholder="Quem autorizou, quando e com que base"
            value={texto}
            onChange={(e) => setTexto(e.target.value)}
          />
        </label>
        {erro && <div className="text-sm text-danger">{erro}</div>}
        <div className="flex justify-end gap-2">
          <button type="button" className="btn" onClick={onClose}>
            Cancelar
          </button>
          <button className="btn btn-primary" disabled={!texto.trim()}>
            Registrar
          </button>
        </div>
      </form>
    </Modal>
  );
}

// ─── Seções ──────────────────────────────────────────────────────────────────

const Titulo = ({ titulo, sub, children }: { titulo: string; sub: ReactNode; children?: ReactNode }) => (
  <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
    <div className="min-w-0 flex-[1_1_280px]">
      <h2 className="text-base font-semibold">{titulo}</h2>
      <div className="text-sm text-muted">{sub}</div>
    </div>
    {children}
  </div>
);

type Janela =
  | { tipo: "form"; token: TokenAcesso | null }
  | { tipo: "chave"; chave: string }
  | { tipo: "guia" }
  | { tipo: "revogar" | "trocar"; token: TokenAcesso }
  | { tipo: "autorizar"; caso: CasoDoPainel };

function ListaTokens({ painel, abrir }: { painel: PainelTokens; abrir: (j: Janela) => void }) {
  const { mutacao } = useMudar();
  const suspensos = !!painel.mcp.suspensos_em;
  const { apagar, janela } = useApagar();
  const inativos = painel.tokens.filter(inativo);
  return (
    <section aria-label="Tokens">
      <Titulo
        titulo="Tokens"
        sub={
          <>
            Mudar casos ou permissões vale na hora: o token continua o mesmo no Claude.{" "}
            <button type="button" className="text-accent underline underline-offset-4" onClick={() => abrir({ tipo: "guia" })}>
              Como ligar no Claude e no agy
            </button>
          </>
        }
      >
        <div className="flex flex-wrap gap-2">
          {inativos.length > 0 && (
            <BotaoAdmin perigo onClick={() => apagar({ tipo: "inativos", tokens: inativos })}>
              Apagar todos os revogados e expirados
            </BotaoAdmin>
          )}
          <button className="btn" disabled={mutacao.isPending} onClick={() => mutacao.mutate(() => api.post("/tokens/suspender", { suspender: !suspensos }))}>
            {suspensos ? "Retomar todos" : "Suspender todos"}
          </button>
          <button className="btn btn-primary" onClick={() => abrir({ tipo: "form", token: null })}>
            <Plus className="size-4" /> Novo token
          </button>
        </div>
      </Titulo>
      {suspensos && (
        <div role="status" className="mb-3 rounded-lg border border-warn/40 bg-warn/10 px-4 py-2.5 text-sm text-warn">
          Todos os acessos por token estão suspensos. Nenhum token lê nada até você retomar.
        </div>
      )}
      <div className="card overflow-x-auto">
        {!painel.tokens.length ? (
          <div className="p-4 text-sm text-muted">Nenhum token ainda.</div>
        ) : (
          <table className="w-full min-w-[900px] text-sm">
            <thead className="bg-surface-2/60 text-left">
              <tr className="[&>th]:label [&>th]:px-4 [&>th]:py-2.5">
                <th>Token</th>
                <th>Casos</th>
                <th>Pode</th>
                <th>Último uso</th>
                <th>Ações</th>
              </tr>
            </thead>
            <tbody>
              {painel.tokens.map((t) => (
                <tr key={t.id} data-token={t.nome} className="border-t border-border/60 align-top [&>*]:px-4 [&>*]:py-3">
                  <th scope="row" className="text-left font-normal">
                    <div className="flex flex-wrap items-center gap-2">
                      <b>{t.nome}</b>
                      <span className={clsx("chip", ESTADOS[t.estado][1])}>{ESTADOS[t.estado][0]}</span>
                    </div>
                    <div className="text-xs text-muted">
                      {t.final && <span className="font-mono">kst_…{t.final} · </span>}
                      {t.login} · {validade(t)}
                    </div>
                    {t.tipo === "admin" && !t.admin && <div className="text-xs text-warn">O dono não é mais administrador: vale o acesso dele.</div>}
                  </th>
                  <td className="max-w-xs">{casosTexto(t, painel.casos)}</td>
                  <td className="max-w-xs">{podeTexto(t)}</td>
                  <td className="text-muted" title={t.ultimo_uso_em ? dicaUtc(t.ultimo_uso_em) : undefined}>
                    {t.ultimo_uso_em ? quando(t.ultimo_uso_em) : "nunca"}
                  </td>
                  <td>
                    {t.estado === "revogado" ? (
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-muted">Não volta a funcionar</span>
                        <BotaoAdmin perigo onClick={() => apagar({ tipo: "token", token: t })}>
                          Apagar
                        </BotaoAdmin>
                      </div>
                    ) : (
                      <div className="flex flex-wrap gap-1.5 xl:flex-nowrap">
                        <button className="btn text-xs" onClick={() => abrir({ tipo: "form", token: t })}>
                          Editar
                        </button>
                        <button
                          className="btn text-xs"
                          disabled={mutacao.isPending}
                          onClick={() => mutacao.mutate(() => api.post(`/tokens/${t.id}/pausar`, { pausar: !t.pausado }))}
                        >
                          {t.pausado ? "Retomar" : "Pausar"}
                        </button>
                        <button className="btn text-xs" onClick={() => abrir({ tipo: "trocar", token: t })}>
                          Trocar chave
                        </button>
                        <button className="btn text-xs text-danger" onClick={() => abrir({ tipo: "revogar", token: t })}>
                          Revogar
                        </button>
                        <BotaoAdmin perigo onClick={() => apagar({ tipo: "token", token: t })}>
                          Apagar
                        </BotaoAdmin>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {janela}
    </section>
  );
}

/** A célula caso × token: o que mostrar e, num token limitado, a lista de casos que o clique gravaria. */
export function celula(t: TokenAcesso, c: CasoDoPainel): { texto: string; dica: string; tom: "admin" | "le" | "bloqueado" | "nao"; novos: string[] | null } {
  const dono = t.admin || t.casos_do_dono.includes(c.slug);
  const le = t.admin || t.casos_efetivos.includes(c.slug);
  const base = t.casos ?? t.casos_efetivos;
  const novos = t.tipo === "admin" || !dono ? null : le ? base.filter((s) => s !== c.slug) : [...base, c.slug];
  if (!dono) return { texto: "Sem acesso", dica: `${t.nome}: o dono não tem acesso a ${c.nome}`, tom: "nao", novos };
  if (le && c.autorizacao === "falta")
    return { texto: "Bloqueado", dica: `${t.nome}: bloqueado em ${c.nome} até registrar a autorização`, tom: "bloqueado", novos };
  if (!le) return { texto: "Não lê", dica: `${t.nome}: não lê ${c.nome}`, tom: "nao", novos };
  return t.admin
    ? { texto: "Tudo", dica: `${t.nome}: tudo em ${c.nome}`, tom: "admin", novos }
    : { texto: "Lê", dica: `${t.nome}: lê ${c.nome}`, tom: "le", novos };
}

const TONS = {
  admin: "border-accent bg-accent text-accent-ink",
  le: "border-accent/50 bg-accent/15 text-accent",
  bloqueado: "border-warn/50 bg-warn/10 text-warn",
  nao: "bg-transparent text-muted",
};

function QuemLe({ painel, abrir }: { painel: PainelTokens; abrir: (j: Janela) => void }) {
  const { mutacao } = useMudar();
  const vivos = painel.tokens.filter((t) => t.estado !== "revogado");
  const donoAdmin = (t: TokenAcesso) => painel.usuarios.find((u) => u.login === t.login)?.papel === "admin";
  const casoNovo = (t: TokenAcesso) =>
    t.admin ? "Entra sozinho" : t.casos !== null ? "Fica de fora" : donoAdmin(t) ? "Entra sozinho" : "Entra se o dono tiver acesso";
  return (
    <section aria-label="Quem lê o quê">
      <Titulo
        titulo="Quem lê o quê"
        sub="Clique numa célula para liberar ou tirar o caso de um token limitado. Num token que lê todos os casos do dono, tirar um passa a fixar a lista."
      />
      <div className="card overflow-x-auto">
        {!vivos.length ? (
          <div className="p-4 text-sm text-muted">Nenhum token em uso.</div>
        ) : (
          <table className="w-full text-sm">
            <thead className="bg-surface-2/60 text-left">
              <tr className="[&>th]:label [&>th]:px-4 [&>th]:py-2.5">
                <th>Caso</th>
                {vivos.map((t) => (
                  <th key={t.id}>{t.nome}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {painel.casos.map((c) => (
                <tr key={c.slug} data-caso={c.slug} className="border-t border-border/60 [&>*]:px-4 [&>*]:py-2.5">
                  <th scope="row" className="text-left font-normal">
                    <div className="font-medium">{c.nome}</div>
                    {c.autorizacao === "falta" && (
                      <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-warn">
                        Sem autorização para LLM externo
                        <button className="btn text-xs" onClick={() => abrir({ tipo: "autorizar", caso: c })}>
                          Registrar
                        </button>
                      </div>
                    )}
                    {c.autorizacao === "indisponivel" && <div className="text-xs text-muted">Indisponível (pasta movida ou disco desconectado)</div>}
                  </th>
                  {vivos.map((t) => {
                    const x = celula(t, c);
                    return (
                      <td key={t.id}>
                        <button
                          type="button"
                          className={clsx(
                            "btn min-w-[104px] justify-center text-xs disabled:pointer-events-auto disabled:cursor-default disabled:opacity-100",
                            TONS[x.tom],
                          )}
                          aria-label={x.dica}
                          title={x.dica}
                          disabled={x.novos === null || mutacao.isPending}
                          onClick={() => mutacao.mutate(() => api.patch(`/tokens/${t.id}`, { casos: x.novos }))}
                        >
                          {x.texto}
                        </button>
                      </td>
                    );
                  })}
                </tr>
              ))}
              <tr className="border-t border-border/60 [&>*]:px-4 [&>*]:py-2.5">
                <th scope="row" className="text-left font-normal">
                  <div className="font-medium">Casos novos</div>
                  <div className="text-xs text-muted">O que acontece quando você cria um caso</div>
                </th>
                {vivos.map((t) => (
                  <td key={t.id} className={t.admin ? "text-accent" : "text-muted"}>
                    {casoNovo(t)}
                  </td>
                ))}
              </tr>
            </tbody>
          </table>
        )}
      </div>
    </section>
  );
}

function Uso({ tokens }: { tokens: TokenAcesso[] }) {
  const [escolhido, setFiltro] = useState("todos");
  const { ativo } = useModoAdmin();
  const { apagar, janela } = useApagar();
  const doToken = tokens.find((t) => String(t.id) === escolhido);
  // O token escolhido pode ter sido apagado: volta para todos.
  const filtro = doToken || escolhido === "recusados" ? escolhido : "todos";
  const { data: uso, error } = useQuery({
    queryKey: ["tokens-uso", filtro],
    queryFn: () => api.get<UsoToken[]>("/tokens/uso", filtro === "recusados" ? { recusados: true } : filtro === "todos" ? {} : { token: filtro }),
  });
  return (
    <section aria-label="O que cada token leu">
      <Titulo titulo="O que cada token leu" sub="Os 100 registros mais recentes. Também fica na auditoria de cada caso consultado.">
        <div className="flex flex-wrap items-end gap-2">
          {filtro !== "todos" && !!uso?.length && (
            <BotaoAdmin perigo onClick={() => apagar({ tipo: "registros", token: doToken, recusados: filtro === "recusados" })}>
              Apagar os deste filtro
            </BotaoAdmin>
          )}
          {(filtro !== "todos" || !!uso?.length) && (
            <BotaoAdmin perigo onClick={() => apagar({ tipo: "registros" })}>
              Apagar todos os registros
            </BotaoAdmin>
          )}
          <label className="w-60 space-y-1">
            <span className="label">Mostrar</span>
            <select className="input w-full" value={filtro} onChange={(e) => setFiltro(e.target.value)}>
              <option value="todos">Todos os tokens</option>
              <option value="recusados">Só recusas</option>
              {tokens.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.nome}
                </option>
              ))}
            </select>
          </label>
        </div>
      </Titulo>
      {error ? (
        <Erro erro={error} />
      ) : !uso ? (
        <Carregando />
      ) : (
        <div className="card overflow-x-auto">
          {!uso.length ? (
            <div className="p-4 text-sm text-muted">Nada registrado para este filtro.</div>
          ) : (
            <table className="w-full min-w-[720px] text-sm">
              <thead className="bg-surface-2/60 text-left">
                <tr className="[&>th]:label [&>th]:px-4 [&>th]:py-2.5">
                  <th>Quando</th>
                  <th>Token</th>
                  <th>Caso</th>
                  <th>O que fez</th>
                  <th>Itens lidos</th>
                  {ativo && <th />}
                </tr>
              </thead>
              <tbody>
                {uso.map((u) => (
                  <tr key={u.id} className="border-t border-border/60 [&>td]:px-4 [&>td]:py-2">
                    <td className="whitespace-nowrap text-muted" title={dicaUtc(u.ts)}>
                      {quando(u.ts)}
                    </td>
                    <td>{u.token_nome}</td>
                    <td>{u.caso_nome ?? u.caso ?? (u.recusado ? "Caso não alcançado" : "—")}</td>
                    <td className={u.recusado ? "text-danger" : undefined}>
                      {u.recusado ? (
                        <>
                          Recusado: {u.motivo}
                          <div className="text-xs text-muted">Tentativa: {nomeFerramenta(u.ferramenta).toLowerCase()}</div>
                        </>
                      ) : (
                        nomeFerramenta(u.ferramenta)
                      )}
                    </td>
                    <td>{u.n_itens}</td>
                    {ativo && (
                      <td className="text-right">
                        <BotaoAdmin perigo onClick={() => apagar({ tipo: "registro", id: u.id })}>
                          Apagar
                        </BotaoAdmin>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}
      {janela}
    </section>
  );
}

export function TokensTab() {
  const { data: painel, error } = useQuery({ queryKey: ["tokens"], queryFn: () => api.get<PainelTokens>("/tokens") });
  const [janela, setJanela] = useState<Janela | null>(null);
  const { recarregar } = useMudar();
  const fechar = () => setJanela(null);
  if (error) return <Erro erro={error} />;
  if (!painel) return <Carregando />;
  const desligado = [!painel.mcp.habilitado && "mcp.habilitado", !painel.mcp.allow_remote && "mcp.allow_remote"].filter(Boolean);
  return (
    <div className="space-y-8">
      {desligado.length > 0 && (
        <div role="status" className="rounded-lg border border-warn/40 bg-warn/10 px-4 py-2.5 text-sm text-warn">
          O Claude não lê nada por enquanto: {desligado.join(" e ")} {desligado.length > 1 ? "estão desligados" : "está desligado"} no config.yaml. Os tokens
          podem ser preparados mesmo assim.
        </div>
      )}
      <ListaTokens painel={painel} abrir={setJanela} />
      <QuemLe painel={painel} abrir={setJanela} />
      <Uso tokens={painel.tokens} />
      {janela?.tipo === "form" && <FormToken painel={painel} token={janela.token} onClose={fechar} onChave={(chave) => setJanela({ tipo: "chave", chave })} />}
      {janela?.tipo === "chave" && <ChaveNova chave={janela.chave} onClose={fechar} />}
      {janela?.tipo === "guia" && <GuiaLigar onClose={fechar} />}
      {janela?.tipo === "autorizar" && <Autorizar caso={janela.caso} onClose={fechar} />}
      {janela?.tipo === "revogar" && (
        <Confirmar
          titulo="Revogar token"
          texto={`O token “${janela.token.nome}” para de funcionar na hora e não volta. Para uma parada temporária, use Pausar.`}
          botao="Revogar"
          onClose={fechar}
          onConfirmar={async () => {
            await api.post(`/tokens/${janela.token.id}/revogar`);
            recarregar();
            fechar();
          }}
        />
      )}
      {janela?.tipo === "trocar" && (
        <Confirmar
          titulo="Trocar a chave"
          texto={`A chave atual de “${janela.token.nome}” para de funcionar na hora. Casos e permissões continuam iguais. Use se a chave vazou ou se perdeu.`}
          botao="Trocar a chave"
          pedeSenha={janela.token.tipo === "admin"}
          onClose={fechar}
          onConfirmar={async (senha) => {
            const r = await api.post<ChaveToken>(`/tokens/${janela.token.id}/trocar-chave`, { senha: senha || null });
            recarregar();
            setJanela({ tipo: "chave", chave: r.chave });
          }}
        />
      )}
    </div>
  );
}
