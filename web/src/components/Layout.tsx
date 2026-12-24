import clsx from "clsx";
import {
  BookOpen,
  Briefcase,
  Check,
  ChevronDown,
  ChevronRight,
  ChevronsUpDown,
  Cog,
  KeyRound,
  LayoutTemplate,
  LogOut,
  Menu,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Pencil,
  Search,
  SlidersHorizontal,
  Sun,
} from "lucide-react";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api, getCasoAtual, urlLeitor } from "@/api/client";
import type { Meta } from "@/api/types";
import { useAtalhos } from "@/lib/atalhos";
import { useAuth } from "@/lib/auth";
import { useCaso } from "@/lib/caso";
import { num } from "@/lib/format";
import { useLayout } from "@/lib/layout";
import { daPagina, SECOES, useMenu, type Pagina } from "@/lib/paginas";
import { travada, usePreferencia } from "@/lib/preferencias";
import { useTema } from "@/lib/theme";
import ConteudoDaRota from "./ConteudoDaRota";
import { Creditos } from "./Creditos";
import { BotaoOrdemPadrao, EditorMenu } from "./EditorMenu";
import { CampoIrParaItem } from "./IrParaItem";
import { FiltroRostoHost } from "./FiltroRosto";
import { BotaoModoAdmin, FaixaModoAdmin, ModoAdminProvider } from "./ModoAdmin";
import { Barra, textoProgresso, useTarefasAtivas } from "./Tarefas";
import { Modal, ToastProvider, useToast } from "./ui";

const MEDIA_PC = "(min-width: 901px)";
/** Largura de computador (a mesma de index.css, onde a barra vira gaveta no celular). */
function useTelaPc(): boolean {
  return useSyncExternalStore(
    (f) => {
      const m = window.matchMedia(MEDIA_PC);
      m.addEventListener("change", f);
      return () => m.removeEventListener("change", f);
    },
    () => window.matchMedia(MEDIA_PC).matches,
  );
}

const classeNav = ({ isActive }: { isActive: boolean }) =>
  clsx(
    "group flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm transition",
    isActive ? "bg-accent-soft text-accent font-medium" : "text-muted hover:bg-surface-2 hover:text-text",
  );

/** ``compacto``: botão de uma linha, sem contagens (barra do topo do layout em abas). */
/** ``trilho``: só o ícone (barra recolhida); a lista abre ao lado da barra. */
export function SeletorCaso({ compacto, trilho }: { compacto?: boolean; trilho?: boolean }) {
  const { casos, caso, selecionar } = useCaso();
  const { data: meta } = useMeta();
  const nav = useNavigate();
  const { inicio } = useMenu(useLayout().modo);
  const [aberto, setAberto] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!aberto) return;
    const fora = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setAberto(false);
    document.addEventListener("mousedown", fora);
    return () => document.removeEventListener("mousedown", fora);
  }, [aberto]);
  const ativos = casos.filter((c) => !c.arquivado);
  return (
    <div ref={ref} className={compacto ? "relative min-w-0" : trilho ? "relative mt-3 flex justify-center" : "relative mt-5"}>
      {trilho ? (
        <button
          className="btn btn-ghost p-2.5"
          onClick={() => setAberto((a) => !a)}
          title={`Trocar de caso: ${caso?.nome ?? "…"}`}
          aria-label={`Trocar de caso: ${caso?.nome ?? "…"}`}
          aria-expanded={aberto}
        >
          <Briefcase className="size-[1.125rem]" />
        </button>
      ) : compacto ? (
        <button
          className="flex max-w-72 items-center gap-2 rounded-lg border border-border bg-surface-2/60 px-2.5 py-1.5 text-sm transition hover:border-border-strong"
          onClick={() => setAberto((a) => !a)}
          title="Trocar de caso"
        >
          <Briefcase className="size-3.5 shrink-0 text-faint" />
          <span className="truncate font-medium">{caso?.nome ?? "…"}</span>
          {caso?.acesso === "leitura" && (
            <span
              className="shrink-0 rounded-md bg-warn/15 px-1.5 py-0.5 text-[0.6875rem] font-medium text-warn"
              title="Você pode consultar este caso, mas não alterar nada nele"
            >
              leitura
            </span>
          )}
          <ChevronsUpDown className="size-3.5 shrink-0 text-faint" />
        </button>
      ) : (
        <button
          className="w-full rounded-xl border border-border bg-surface-2/60 px-3 py-2.5 text-left transition hover:border-border-strong"
          onClick={() => setAberto((a) => !a)}
          title="Trocar de caso"
        >
          <div className="flex items-center justify-between">
            <div className="label">Caso</div>
            <ChevronsUpDown className="size-3.5 text-faint" />
          </div>
          <div className="mt-0.5 truncate text-sm font-medium">{caso?.nome ?? "…"}</div>
          {caso?.acesso === "leitura" && (
            <div
              className="mt-1 w-fit rounded-md bg-warn/15 px-1.5 py-0.5 text-[0.6875rem] font-medium text-warn"
              title="Você pode consultar este caso, mas não alterar nada nele"
            >
              somente leitura
            </div>
          )}
          {meta && (
            <div className="mt-0.5 text-xs text-muted">
              {num(meta.total)} {meta.total === 1 ? "item" : "itens"} · {meta.contas.filter((c) => c.app !== "aparelho").length} contas · {meta.fontes.length}{" "}
              {meta.fontes.length === 1 ? "fonte" : "fontes"}
            </div>
          )}
        </button>
      )}
      {aberto && (
        <div
          className={clsx(
            "card absolute z-40 overflow-hidden fade-in",
            trilho ? "left-full top-0 ml-2 w-72" : compacto ? "left-0 top-full mt-1 w-72" : "inset-x-0 top-full mt-1",
          )}
          style={{ boxShadow: "var(--shadow)" }}
        >
          <div className="max-h-72 overflow-y-auto py-1">
            {ativos.map((c) => (
              <button
                key={c.slug}
                className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm hover:bg-surface-2"
                onClick={() => {
                  setAberto(false);
                  if (c.slug !== caso?.slug) {
                    selecionar(c.slug);
                    nav(inicio.to);
                  }
                }}
              >
                <Briefcase className="size-3.5 shrink-0 text-faint" />
                <span className="min-w-0 flex-1 truncate">{c.nome}</span>
                {c.acesso === "leitura" && (
                  <span className="text-[0.625rem] text-faint" title="Somente leitura">
                    leitura
                  </span>
                )}
                {c.slug === caso?.slug && <Check className="size-3.5 text-accent" />}
              </button>
            ))}
          </div>
          <Link to="/casos" onClick={() => setAberto(false)} className="block border-t border-border px-3 py-2 text-xs text-accent hover:bg-surface-2">
            Gerenciar casos…
          </Link>
        </div>
      )}
    </div>
  );
}

function TarefaEmAndamento({ trilho }: { trilho?: boolean }) {
  const { data } = useTarefasAtivas();
  const t = data?.[0];
  if (!t) return null;
  if (trilho) {
    // Anel de progresso (indeterminado quando a tarefa não tem total ou está na fila).
    const pct = t.estado === "fila" || !t.total ? null : Math.min(100, Math.round(((t.feito ?? 0) / t.total) * 100));
    const rotulo = `${t.titulo}${pct === null ? "" : `: ${pct}%`}`;
    return (
      <Link
        to={`/tarefas/${t.id}`}
        className="mx-auto grid size-10 place-items-center rounded-xl hover:bg-surface-2"
        title={rotulo}
        aria-label={`Tarefa em andamento: ${rotulo}`}
      >
        <span
          className={clsx("grid size-[1.875rem] place-items-center rounded-full", pct === null && "animate-spin [animation-duration:3s]")}
          style={{ background: `conic-gradient(var(--accent) ${pct ?? 30}%, var(--surface-3) 0)` }}
        >
          <span className="grid size-[1.375rem] place-items-center rounded-full bg-surface text-accent">
            <Cog className="size-3" />
          </span>
        </span>
      </Link>
    );
  }
  return (
    <Link to={`/tarefas/${t.id}`} className="block rounded-xl border border-accent/40 bg-accent-soft/40 px-3 py-2.5 fade-in hover:border-accent">
      <div className="flex items-center justify-between gap-2">
        <div className="truncate text-xs font-medium">{t.titulo}</div>
        {data.length > 1 && <span className="chip">+{data.length - 1}</span>}
      </div>
      <div className="mt-1 truncate text-[0.6875rem] text-muted">{t.estado === "fila" ? "Na fila…" : textoProgresso(t)}</div>
      <div className="mt-1.5">
        <Barra feito={t.feito} total={t.total} indeterminada={t.estado === "fila" || !t.total} />
      </div>
    </Link>
  );
}

export function useMeta() {
  // A chave inclui o caso: componentes que não são recriados ao trocar de caso (barra lateral)
  // não podem reaproveitar dados do caso anterior.
  return useQuery({ queryKey: ["meta", getCasoAtual()], queryFn: () => api.get<Meta>("/meta"), staleTime: 60_000 });
}

export function Logo() {
  return (
    <div className="flex items-center gap-2.5 px-2">
      <svg viewBox="0 0 32 32" className="size-8">
        <rect width="32" height="32" rx="8" fill="var(--surface-3)" />
        <g fill="var(--accent)">
          <rect x="6" y="13" width="3" height="6" rx="1.5" />
          <rect x="11" y="9" width="3" height="14" rx="1.5" />
          <rect x="16" y="5" width="3" height="22" rx="1.5" />
          <rect x="21" y="11" width="3" height="10" rx="1.5" />
        </g>
        <circle cx="25" cy="24" r="4" fill="none" stroke="var(--warn)" strokeWidth="2" />
      </svg>
      <div>
        <div className="text-[0.9375rem] font-semibold tracking-tight">kinsight</div>
        <div className="text-[0.625rem] uppercase tracking-[0.14em] text-faint">análise forense</div>
      </div>
    </div>
  );
}

export function TrocarSenha({ onClose }: { onClose: () => void }) {
  const [atual, setAtual] = useState("");
  const [nova, setNova] = useState("");
  const [erro, setErro] = useState("");
  const toast = useToast();
  return (
    <Modal titulo="Alterar minha senha" onClose={onClose} largura="max-w-sm">
      <form
        className="space-y-3"
        onSubmit={async (e) => {
          e.preventDefault();
          try {
            await api.post("/usuarios/minha-senha", { atual, nova });
            toast("Senha alterada. Entre novamente.");
            onClose();
            location.reload();
          } catch (err) {
            setErro(err instanceof Error ? err.message : "Erro");
          }
        }}
      >
        <input className="input w-full" type="password" placeholder="Senha atual" value={atual} onChange={(e) => setAtual(e.target.value)} />
        <input className="input w-full" type="password" placeholder="Nova senha (mín. 10 caracteres)" value={nova} onChange={(e) => setNova(e.target.value)} />
        {erro && <div className="text-sm text-danger">{erro}</div>}
        <button className="btn btn-primary w-full justify-center" disabled={nova.length < 10}>
          Salvar
        </button>
      </form>
    </Modal>
  );
}

// Celular (até 900 px, regras em index.css): barra no topo com ☰ e a lateral vira gaveta. No computador, os
// elementos k-topo/k-veu ficam escondidos e as classes k-* não têm efeito.
function BarraCelular({ onMenu }: { onMenu: () => void }) {
  const { caso } = useCaso();
  const { data: ativas } = useTarefasAtivas();
  return (
    <header className="k-topo hidden">
      <button className="btn btn-ghost p-2" onClick={onMenu} aria-label="Abrir o menu">
        <Menu className="size-5" />
      </button>
      <div className="min-w-0 flex-1">
        <div className="text-[0.9375rem] font-semibold leading-tight tracking-tight">kinsight</div>
        <div className="truncate text-xs text-muted">{caso?.nome ?? "…"}</div>
      </div>
      {!!ativas?.length && (
        <Link to={`/tarefas/${ativas[0].id}`} className="chip border-accent/40 text-accent" title={ativas[0].titulo}>
          <Cog className="size-3.5 animate-spin [animation-duration:3s]" />
          {ativas.length === 1 ? "1 tarefa" : `${ativas.length} tarefas`}
        </Link>
      )}
      <a href={urlLeitor()} target="_blank" rel="noopener" className="btn btn-ghost p-2" aria-label="Abrir o leitor de conversas">
        <BookOpen className="size-5" />
      </a>
    </header>
  );
}

/** Barra lateral do Clássico: favoritos no topo, depois as seções (lib/paginas.ts), que se recolhem pelo título.
 * "Organizar" troca os links pelo editor (ordem, esconder, favoritar), sem sair da página. */
function MenuLateral({ retraido }: { retraido?: boolean }) {
  const { todas, favoritas, nome } = useMenu("classico");
  const [organizar, setOrganizar] = useState(false);
  const [recolhidas, setRecolhidas] = usePreferencia("navegacao.recolhidas");
  const { pathname } = useLocation();
  const alternarSecao = (id: string) => setRecolhidas(recolhidas.includes(id) ? recolhidas.filter((x) => x !== id) : [...recolhidas, id]);
  const link = (p: Pagina) =>
    p.externo ? (
      <a key={p.id} href={urlLeitor()} target="_blank" rel="noopener" className={classeNav({ isActive: false })} title={p.dica}>
        <p.icone className="size-4" />
        {nome(p)}
      </a>
    ) : (
      <NavLink key={p.id} to={p.to} end={p.to === "/"} className={classeNav} title={p.dica}>
        <p.icone className="size-4" />
        {nome(p)}
      </NavLink>
    );
  const visiveis = todas.filter((p) => !p.oculta && !p.favorita);
  if (retraido) {
    // Trilho: só ícones (o nome vai na dica e no aria-label); as seções viram uma linha de separação.
    const icone = (p: Pagina) => {
      const cls = (ativo: boolean) =>
        clsx(
          "grid size-10 shrink-0 place-items-center rounded-lg transition",
          ativo ? "bg-accent-soft text-accent" : "text-muted hover:bg-surface-2 hover:text-text",
        );
      return p.externo ? (
        <a key={p.id} href={urlLeitor()} target="_blank" rel="noopener" className={cls(false)} title={nome(p)} aria-label={nome(p)}>
          <p.icone className="size-[1.125rem]" />
        </a>
      ) : (
        <NavLink key={p.id} to={p.to} end={p.to === "/"} className={({ isActive }) => cls(isActive)} title={nome(p)} aria-label={nome(p)}>
          <p.icone className="size-[1.125rem]" />
        </NavLink>
      );
    };
    const grupos = [favoritas, ...SECOES.map((s) => visiveis.filter((p) => p.secao === s.id))].filter((g) => g.length);
    return (
      <nav className="mt-4 flex min-h-0 flex-1 flex-col items-center gap-0.5 overflow-y-auto" aria-label="Menu">
        {grupos.map((g, i) => (
          <div key={i} className="contents">
            {i > 0 && <div className="my-1 w-6 shrink-0 border-t border-border" />}
            {g.map(icone)}
          </div>
        ))}
      </nav>
    );
  }
  return (
    <nav className="mt-5 flex flex-col gap-0.5">
      <div className="group/org mb-1 flex items-center justify-between px-2.5">
        <div className="label">{organizar ? "Organizar menu" : favoritas.length ? "Favoritos" : "Menu"}</div>
        <button
          type="button"
          className={clsx(
            "rounded p-0.5 text-faint transition hover:text-text",
            !organizar && "opacity-0 focus-visible:opacity-100 group-hover/org:opacity-100 [@media(hover:none)]:opacity-100",
          )}
          onClick={() => setOrganizar((o) => !o)}
          title={organizar ? "Concluir" : "Organizar o menu: ordem, esconder e favoritos"}
          aria-label={organizar ? "Concluir a organização do menu" : "Organizar o menu"}
        >
          {organizar ? <Check className="size-3.5 text-accent" /> : <Pencil className="size-3.5" />}
        </button>
      </div>
      {organizar ? (
        <>
          <EditorMenu layout="classico" compacto />
          <div className="mt-2">
            <BotaoOrdemPadrao />
          </div>
          <Link to="/personalizar" className="mt-1 px-2.5 text-xs text-accent hover:underline">
            Nomes próprios e página inicial…
          </Link>
        </>
      ) : (
        <>
          {favoritas.map(link)}
          {favoritas.length > 0 && visiveis.length > 0 && <div className="mx-2.5 my-2 border-t border-border" />}
          {SECOES.map((s) => {
            const ps = visiveis.filter((p) => p.secao === s.id);
            if (!ps.length) return null;
            // A seção da página aberta não se fecha: o menu precisa mostrar onde se está. O que foi salvo não muda.
            const atual = ps.some((p) => !p.externo && daPagina(pathname, p.to));
            const aberta = !s.rotulo || atual || !recolhidas.includes(s.id);
            const fixa = atual || travada("navegacao.recolhidas");
            return (
              <div key={s.id} className="contents">
                {s.rotulo && (
                  <button
                    type="button"
                    className="k-secao label mb-1 mt-4 flex shrink-0 items-center justify-between gap-2 rounded px-2.5 text-left transition enabled:hover:text-text"
                    aria-expanded={aberta}
                    disabled={fixa}
                    title={atual ? "A seção da página aberta fica sempre aberta" : undefined}
                    onClick={() => alternarSecao(s.id)}
                  >
                    {s.rotulo}
                    {aberta ? <ChevronDown className="size-3.5 shrink-0" /> : <ChevronRight className="size-3.5 shrink-0" />}
                  </button>
                )}
                {aberta && ps.map(link)}
              </div>
            );
          })}
        </>
      )}
    </nav>
  );
}

export default function Layout() {
  const { user, logout } = useAuth();
  const { tema, alternar } = useTema();
  const { trocar: trocarLayout } = useLayout();
  const { caso } = useCaso();
  const [estadoMenu, setEstadoMenu] = usePreferencia("navegacao.menu");
  // O trilho é do computador; no celular a barra é a gaveta e fica sempre inteira.
  const telaPc = useTelaPc();
  const retraido = estadoMenu === "retraido" && telaPc;
  const alternarMenu = () => setEstadoMenu(estadoMenu === "retraido" ? "aberto" : "retraido");
  // A lupa do trilho abre o menu e leva o cursor ao campo "ir para item".
  const abrirParaIrAoItem = () => {
    setEstadoMenu("aberto");
    setTimeout(() => document.querySelector<HTMLInputElement>('input[data-atalho="ir-item"]')?.focus(), 60);
  };
  const [senha, setSenha] = useState(false);
  const [menu, setMenu] = useState(false);
  const { pathname } = useLocation();
  useEffect(() => setMenu(false), [pathname, caso?.slug]);
  useAtalhos("menu", { "menu.fechar": () => setMenu(false) }, menu);

  return (
    <ToastProvider>
      <ModoAdminProvider>
        <div className="k-raiz flex h-full">
          <div className="k-veu hidden" data-aberto={menu} onClick={() => setMenu(false)} />
          <aside
            className={clsx(
              "k-menu flex shrink-0 flex-col border-r border-border bg-surface/60 py-4 transition-[width] duration-200 motion-reduce:transition-none",
              retraido ? "w-16 px-2" : "w-60 overflow-y-auto px-3",
            )}
            data-aberto={menu}
            data-retraido={retraido}
          >
            <div className={clsx("flex items-center", retraido ? "flex-col gap-2" : "justify-between gap-1")}>
              {!retraido && <Logo />}
              {retraido && (
                <svg viewBox="0 0 32 32" className="size-8" aria-label="kinsight" role="img">
                  <rect width="32" height="32" rx="8" fill="var(--surface-3)" />
                  <g fill="var(--accent)">
                    <rect x="6" y="13" width="3" height="6" rx="1.5" />
                    <rect x="11" y="9" width="3" height="14" rx="1.5" />
                    <rect x="16" y="5" width="3" height="22" rx="1.5" />
                    <rect x="21" y="11" width="3" height="10" rx="1.5" />
                  </g>
                </svg>
              )}
              <button
                className="k-recolher btn btn-ghost p-2"
                onClick={alternarMenu}
                title={retraido ? "Expandir o menu" : "Recolher o menu"}
                aria-label={retraido ? "Expandir o menu" : "Recolher o menu"}
                aria-expanded={!retraido}
              >
                {retraido ? <PanelLeftOpen className="size-[1.125rem]" /> : <PanelLeftClose className="size-[1.125rem]" />}
              </button>
            </div>
            <SeletorCaso trilho={retraido} />
            {retraido ? (
              <button
                className="btn btn-ghost mx-auto mt-3 p-2.5"
                onClick={abrirParaIrAoItem}
                data-atalho="ir-item"
                title="Ir para item ou anexo (reabre o menu)"
                aria-label="Ir para item ou anexo"
              >
                <Search className="size-[1.125rem]" />
              </button>
            ) : (
              <CampoIrParaItem />
            )}
            <MenuLateral retraido={retraido} />
            <div className={clsx("mt-auto pt-4", retraido ? "flex flex-col items-center gap-2" : "space-y-2")}>
              <TarefaEmAndamento trilho={retraido} />
              <BotaoModoAdmin trilho={retraido} />
              {!retraido && (
                <div className="rounded-xl border border-border px-3 py-2 text-[0.6875rem] leading-relaxed text-faint">
                  Material sigiloso. Todo acesso, reprodução e exportação é registrado em auditoria.
                </div>
              )}
              <div className={clsx("rounded-xl py-1.5", retraido ? "px-0" : "px-2")}>
                <div className="flex items-center justify-center gap-2" title={retraido ? `${user?.nome || user?.login} (${user?.login})` : undefined}>
                  <div className="grid size-8 shrink-0 place-items-center rounded-full bg-surface-3 text-xs font-semibold uppercase">
                    {user?.login.slice(0, 2)}
                  </div>
                  {!retraido && (
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-sm font-medium" title={user?.nome ?? undefined}>
                        {user?.nome || user?.login}
                      </div>
                      <div className="text-[0.6875rem] text-faint">
                        {user?.login} · {user?.papel === "admin" ? "administrador" : "usuário"}
                      </div>
                    </div>
                  )}
                </div>
                <div className={clsx("mt-1.5 flex items-center gap-1", retraido ? "flex-col" : "justify-end")}>
                  <button className="btn btn-ghost p-1.5" title="Alterar senha" onClick={() => setSenha(true)}>
                    <KeyRound className="size-4" />
                  </button>
                  <button className="btn btn-ghost p-1.5" title={tema !== "claro" ? "Tema claro" : "Tema escuro"} onClick={alternar}>
                    {tema !== "claro" ? <Sun className="size-4" /> : <Moon className="size-4" />}
                  </button>
                  <Link to="/personalizar" className="btn btn-ghost p-1.5" title="Personalizar a interface">
                    <SlidersHorizontal className="size-4" />
                  </Link>
                  <button className="btn btn-ghost p-1.5" title="Layout em abas: menos informação na tela" onClick={() => trocarLayout("abas")}>
                    <LayoutTemplate className="size-4" />
                  </button>
                  <button className="btn btn-ghost p-1.5" title="Sair" onClick={logout}>
                    <LogOut className="size-4" />
                  </button>
                </div>
              </div>
              {!retraido && <Creditos compacto className="border-t border-border px-2 pt-2" />}
            </div>
          </aside>
          <main className="flex min-w-0 flex-1 flex-col overflow-hidden">
            <BarraCelular onMenu={() => setMenu(true)} />
            <FaixaModoAdmin />
            <div className="min-h-0 flex-1 overflow-hidden">
              <ConteudoDaRota>
                <Outlet key={caso?.slug} />
              </ConteudoDaRota>
            </div>
          </main>
        </div>
        {senha && <TrocarSenha onClose={() => setSenha(false)} />}
        <FiltroRostoHost />
      </ModoAdminProvider>
    </ToastProvider>
  );
}

export function Cabecalho({ titulo, sub, children }: { titulo: string; sub?: string; children?: React.ReactNode }) {
  // No layout em abas a descrição sai da tela e fica no título (passar o mouse).
  if (useLayout().modo === "abas")
    return (
      <div className="k-cabecalho flex flex-wrap items-center justify-between gap-3 border-b border-border px-6 py-3">
        <h1 className="text-lg font-semibold tracking-tight" title={sub}>
          {titulo}
        </h1>
        <div className="flex flex-wrap items-center gap-2">{children}</div>
      </div>
    );
  return (
    <div className="k-cabecalho flex flex-wrap items-end justify-between gap-3 border-b border-border px-6 pb-4 pt-5">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">{titulo}</h1>
        {sub && <p className="mt-0.5 text-sm text-muted">{sub}</p>}
      </div>
      <div className="flex flex-wrap items-center gap-2">{children}</div>
    </div>
  );
}
