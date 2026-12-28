// Layout em abas: sem barra lateral. No topo, a barra do caso (caso, ir para item, tarefa, usuário); embaixo, os
// grupos de páginas e as sub-abas do grupo aberto. O menu do usuário guarda o que a lateral mostrava o tempo todo
// (modo administrador, tema, aviso de sigilo, créditos).
import clsx from "clsx";
import { Check, Cog, KeyRound, LayoutList, LayoutTemplate, LogOut, Moon, ShieldAlert, ShieldCheck, SlidersHorizontal, Sun } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import { urlLeitor } from "@/api/client";
import { useAtalhos } from "@/lib/atalhos";
import { useAuth } from "@/lib/auth";
import { useCaso } from "@/lib/caso";
import { useLayout } from "@/lib/layout";
import { GRUPOS, ICONE_FAVORITOS, daPagina, useMenu, type Icone, type Pagina } from "@/lib/paginas";
import { useTema } from "@/lib/theme";
import ConteudoDaRota from "./ConteudoDaRota";
import { Creditos } from "./Creditos";
import { CampoIrParaItem } from "./IrParaItem";
import { Logo, SeletorCaso, TrocarSenha } from "./Layout";
import { FiltroRostoHost } from "./FiltroRosto";
import { FaixaModoAdmin, ModoAdminProvider, useModoAdmin } from "./ModoAdmin";
import { useTarefasAtivas } from "./Tarefas";
import { ToastProvider } from "./ui";

type Grupo = { id: string; rotulo: string; icone: Icone; paginas: Pagina[] };

/** Grupos visíveis na ordem e com as escolhas da pessoa; "Favoritos" vem primeiro quando há favoritas. */
function useGrupos(): Grupo[] {
  const { todas, favoritas } = useMenu("abas");
  const visiveis = todas.filter((p) => !p.oculta);
  const grupos = GRUPOS.map((g) => ({ ...g, paginas: visiveis.filter((p) => p.grupo === g.id) })).filter((g) => g.paginas.length);
  return favoritas.length ? [{ id: "favoritos", rotulo: "Favoritos", icone: ICONE_FAVORITOS, paginas: favoritas }, ...grupos] : grupos;
}

function MenuUsuario({ onSenha }: { onSenha: () => void }) {
  const { user, logout, admin } = useAuth();
  const { tema, alternar } = useTema();
  const { trocar } = useLayout();
  const { ativo, pedirAtivacao, sair } = useModoAdmin();
  const [aberto, setAberto] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const { pathname } = useLocation();
  useEffect(() => setAberto(false), [pathname]);
  useEffect(() => {
    if (!aberto) return;
    const fora = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setAberto(false);
    document.addEventListener("mousedown", fora);
    return () => document.removeEventListener("mousedown", fora);
  }, [aberto]);
  useAtalhos("menu", { "menu.fechar": () => setAberto(false) }, aberto);
  const item = "flex w-full items-center gap-2.5 px-3 py-2 text-left text-sm hover:bg-surface-2";
  return (
    <div ref={ref} className="relative shrink-0">
      <button
        className={clsx(
          "grid size-8 place-items-center rounded-full text-xs font-semibold uppercase transition",
          ativo ? "bg-danger/20 text-danger ring-2 ring-danger/60" : "bg-surface-3 hover:ring-2 hover:ring-border-strong",
        )}
        onClick={() => setAberto((a) => !a)}
        title={user?.nome || user?.login}
        aria-label="Menu do usuário"
      >
        {user?.login.slice(0, 2)}
      </button>
      {aberto && (
        <div className="card absolute right-0 top-full z-50 mt-2 w-72 overflow-hidden py-1 fade-in" style={{ boxShadow: "var(--shadow)" }}>
          <div className="border-b border-border px-3 pb-2 pt-1.5">
            <div className="truncate text-sm font-medium">{user?.nome || user?.login}</div>
            <div className="text-[0.6875rem] text-faint">
              {user?.login} · {user?.papel === "admin" ? "administrador" : "usuário"}
            </div>
          </div>
          <CampoIrParaItem className="border-b border-border px-3 py-2 md:hidden" />
          {admin && (
            <button className={clsx(item, ativo && "text-danger")} onClick={ativo ? sair : pedirAtivacao}>
              {ativo ? <ShieldAlert className="size-4" /> : <ShieldCheck className="size-4 text-muted" />}
              {ativo ? "Sair do modo administrador" : "Modo administrador"}
            </button>
          )}
          <button className={item} onClick={alternar}>
            {tema !== "claro" ? <Sun className="size-4 text-muted" /> : <Moon className="size-4 text-muted" />}
            {tema !== "claro" ? "Tema claro" : "Tema escuro"}
          </button>
          <div className="border-y border-border px-3 py-2">
            <div className="label mb-1.5">Layout</div>
            <div className="grid grid-cols-2 gap-1">
              <button className="btn justify-center text-xs" onClick={() => trocar("classico")}>
                <LayoutList className="size-3.5" /> Clássico
              </button>
              <span className="btn pointer-events-none justify-center border-accent/50 bg-accent-soft text-xs text-accent" aria-current="true">
                <LayoutTemplate className="size-3.5" /> Abas <Check className="size-3.5" />
              </span>
            </div>
          </div>
          <Link to="/personalizar" className={item}>
            <SlidersHorizontal className="size-4 text-muted" /> Personalizar
          </Link>
          <button className={item} onClick={onSenha}>
            <KeyRound className="size-4 text-muted" /> Alterar senha
          </button>
          <button className={item} onClick={logout}>
            <LogOut className="size-4 text-muted" /> Sair
          </button>
          <div className="mt-1 space-y-2 border-t border-border px-3 pb-1.5 pt-2">
            <div className="text-[0.6875rem] leading-relaxed text-faint">
              Material sigiloso. Todo acesso, reprodução e exportação é registrado em auditoria.
            </div>
            <Creditos compacto />
          </div>
        </div>
      )}
    </div>
  );
}

function ChipTarefas() {
  const { data } = useTarefasAtivas();
  if (!data?.length) return null;
  return (
    <Link to={`/tarefas/${data[0].id}`} className="chip shrink-0 border-accent/40 text-accent hover:border-accent" title={data.map((t) => t.titulo).join("\n")}>
      <Cog className="size-3.5 animate-spin [animation-duration:3s]" />
      <span className="hidden sm:inline">{data.length === 1 ? "1 tarefa" : `${data.length} tarefas`}</span>
      <span className="sm:hidden">{data.length}</span>
    </Link>
  );
}

const classeSub = ({ isActive }: { isActive: boolean }) =>
  clsx(
    "flex shrink-0 scroll-mx-12 items-center gap-1.5 rounded-md px-2.5 py-1 text-sm transition",
    isActive ? "bg-accent-soft font-medium text-accent" : "text-muted hover:bg-surface-2 hover:text-text",
  );

export default function LayoutAbas() {
  const { caso } = useCaso();
  const { pathname } = useLocation();
  const { nome } = useMenu("abas");
  const grupos = useGrupos();
  const [senha, setSenha] = useState(false);
  // A favorita está em Favoritos e no grupo dela: fica marcado o grupo por onde a pessoa entrou. Página fora dos
  // grupos (Personalizar) ou escondida não marca nenhum.
  const [escolhido, setEscolhido] = useState<string | null>(null);
  const contem = (g: Grupo) => g.paginas.some((p) => !p.externo && daPagina(pathname, p.to));
  const atual = grupos.find((g) => g.id === escolhido && contem(g)) ?? grupos.find((g) => g.id !== "favoritos" && contem(g)) ?? grupos.find(contem);
  const paginas = atual?.paginas ?? [];
  // A fila de sub-abas rola sem mostrar barra: quem chega por link ou atalho a uma página do fim (ou, no celular, a
  // quase qualquer uma) não via onde estava. A chave inclui as páginas porque as preferências chegam depois.
  const fila = useRef<HTMLElement>(null);
  const chaveFila = `${pathname} ${paginas.map((p) => p.id).join()}`;
  useEffect(() => {
    fila.current?.querySelector('[aria-current="page"]')?.scrollIntoView?.({ block: "nearest", inline: "nearest" });
  }, [chaveFila]);

  return (
    <ToastProvider>
      <ModoAdminProvider>
        <div className="flex h-full flex-col">
          <header className="shrink-0 border-b border-border bg-surface/60">
            <div className="flex items-center gap-3 px-4 pt-2.5 sm:px-6">
              <div className="hidden sm:block">
                <Logo />
              </div>
              <SeletorCaso compacto />
              <div className="flex-1" />
              <CampoIrParaItem className="hidden w-56 md:block" />
              <ChipTarefas />
              <MenuUsuario onSenha={() => setSenha(true)} />
            </div>
            {/* Celular: os grupos em colunas iguais (ícone em cima, nome embaixo), todos visíveis. */}
            <nav
              className="mt-2 grid px-1 sm:flex sm:gap-1 sm:px-5"
              style={{ gridTemplateColumns: `repeat(${grupos.length}, minmax(0, 1fr))` }}
              aria-label="Seções"
            >
              {grupos.map((g) => {
                const I = g.icone;
                const ativo = g === atual;
                return (
                  <Link
                    key={g.id}
                    to={g.paginas.find((p) => !p.externo)?.to ?? "/"}
                    onClick={() => setEscolhido(g.id)}
                    className={clsx(
                      "-mb-px flex min-w-0 shrink-0 flex-col items-center gap-0.5 border-b-2 px-1 py-1.5 text-[0.6875rem] transition sm:flex-row sm:gap-2 sm:px-3 sm:py-2 sm:text-sm",
                      ativo ? "border-accent font-medium text-text" : "border-transparent text-muted hover:text-text",
                      g.id === "caso" && "sm:ml-auto",
                    )}
                  >
                    <I className={clsx("size-4", ativo && "text-accent")} />
                    <span className="max-w-full truncate">{g.rotulo}</span>
                  </Link>
                );
              })}
            </nav>
          </header>
          {paginas.length > 1 && (
            <nav ref={fila} className="k-sem-barra flex shrink-0 gap-1 overflow-x-auto border-b border-border px-3 py-1.5 sm:px-5" aria-label={atual?.rotulo}>
              {paginas.map((p) => {
                const { to, icone: I, externo } = p;
                return externo ? (
                  <a
                    key={to}
                    href={urlLeitor()}
                    target="_blank"
                    rel="noopener"
                    className={classeSub({ isActive: false })}
                    title="Abre o leitor de conversas em outra aba"
                  >
                    <I className="size-3.5" />
                    {nome(p)} ↗
                  </a>
                ) : (
                  <NavLink key={to} to={to} end={to === "/"} className={classeSub}>
                    <I className="size-3.5" />
                    {nome(p)}
                  </NavLink>
                );
              })}
            </nav>
          )}
          <FaixaModoAdmin />
          <main className="min-h-0 flex-1 overflow-hidden">
            <ConteudoDaRota>
              <Outlet key={caso?.slug} />
            </ConteudoDaRota>
          </main>
        </div>
        {senha && <TrocarSenha onClose={() => setSenha(false)} />}
        <FiltroRostoHost />
      </ModoAdminProvider>
    </ToastProvider>
  );
}
