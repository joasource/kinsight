import clsx from "clsx";
import { useEffect, useState } from "react";
import {
  Copy as CopyIcon,
  ListChecks,
  Smartphone,
  ArrowLeftRight,
  Banknote,
  BookUser,
  ScanFace,
  FileCheck2,
  Mail,
  Table2,
  Share2,
  Sparkles,
  Home,
  Fingerprint,
  LayoutDashboard,
  Lock,
  MessagesSquare,
  Mic,
  Monitor,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Sun,
  Tags,
  Users,
  type LucideIcon,
  Activity,
  CalendarDays,
  FolderOpen,
  Images,
  StickyNote,
} from "lucide-react";
import { Navigate, NavLink, Route, Routes, useLocation } from "react-router-dom";
import BiometriaPortatil from "./BiometriaPortatil";
import ContatosPortatil from "./ContatosPortatil";
import CruzamentoPortatil from "./CruzamentoPortatil";
import { Conversa, Explorar, NaoIncluido } from "./Destinos";
import Inicio from "./Inicio";
import MeusMarcadores from "./MeusMarcadores";
import Analise from "@/pages/Analise";
import Arquivos from "@/pages/Arquivos";
import Atividade from "@/pages/Atividade";
import Calendario from "@/pages/Calendario";
import Emails from "@/pages/Emails";
import Fotos from "@/pages/Fotos";
import Notas from "@/pages/Notas";
import { ModoAdminProvider } from "@/components/ModoAdmin";
import Espelhos from "@/pages/Espelhos";
import Participantes from "@/pages/Participantes";
import Triagem from "@/pages/Triagem";
import { acervosDoPacote } from "./acervos";
import Rostos from "@/pages/Rostos";
import Vozes from "@/pages/Vozes";
import Explorador from "@/pages/Explorador";
import FinanceiroPortatil from "./FinanceiroPortatil";
import IdentificadoresPortatil from "./IdentificadoresPortatil";
import Integridade from "./Integridade";
import PainelPortatil from "./PainelPortatil";
import SintesePortatil from "./SintesePortatil";
import PessoasPortatil from "./PessoasPortatil";
import RedePortatil from "./RedePortatil";
import { CasoFixo } from "@/lib/caso";
import { FiltroRostoHost } from "@/components/FiltroRosto";
import { usePreferencia } from "@/lib/preferencias";
import type { Caso } from "@/api/types";
import MinhasEscolhas from "./persistencia/MinhasEscolhas";
import MinhasMarcas from "./persistencia/MinhasMarcas";
import { instalarRoteadorDeMidia } from "./servidor/midia";
import { VERSAO_FORMATO_ENTENDIDA, lerManifesto, type ManifestoPacote, temModulo } from "./manifesto";

// As páginas Rostos e Vozes mostram imagens e tocam áudios pelo endereço da API: o roteador troca pelos arquivos do pacote desde o início.
instalarRoteadorDeMidia();

const ICONES: Record<string, LucideIcon> = {
  conversas: MessagesSquare,
  emails: Mail,
  integridade: FileCheck2,
  painel: LayoutDashboard,
  pessoas: Users,
  identificadores: Fingerprint,
  financeiro: Banknote,
  sintese: Sparkles,
  contatos: BookUser,
  explorador: Table2,
  rede: Share2,
  cruzamento: ArrowLeftRight,
  biometria: ScanFace,
  rostos: ScanFace,
  vozes: Mic,
};

/** As páginas de acervo não são módulos do manifesto: aparecem quando o pacote leva item daquele acervo. */
/** A página pergunta pelo modo administrador, que aqui nunca liga. */
const ParticipantesDoPacote = () => (
  <ModoAdminProvider>
    <Participantes />
  </ModoAdminProvider>
);

const ACERVOS = [
  { chave: "arquivos", titulo: "Arquivos", Icone: FolderOpen, Pagina: Arquivos },
  { chave: "fotos", titulo: "Fotos", Icone: Images, Pagina: Fotos },
  { chave: "atividade", titulo: "Atividade", Icone: Activity, Pagina: Atividade },
  { chave: "notas", titulo: "Notas", Icone: StickyNote, Pagina: Notas },
  { chave: "calendario", titulo: "Calendário", Icone: CalendarDays, Pagina: Calendario },
  { chave: "participantes", titulo: "Participantes", Icone: Smartphone, Pagina: ParticipantesDoPacote },
  { chave: "espelhos", titulo: "Conteúdo repetido", Icone: CopyIcon, Pagina: Espelhos },
  { chave: "triagem", titulo: "Triagem por IA", Icone: ListChecks, Pagina: Triagem },
];

// ``retraido`` (só do tamanho md para cima): trilho de ícones, com o nome na dica e no aria-label.
const classeItem =
  (retraido: boolean) =>
  ({ isActive }: { isActive: boolean }) =>
    clsx(
      "flex items-start gap-2.5 rounded-lg px-3 py-2 text-sm max-md:whitespace-nowrap",
      retraido && "md:items-center md:justify-center md:px-0",
      isActive ? "bg-accent-soft text-accent" : "text-muted hover:bg-surface-2",
    );

// Só o que o analista levou aparece: módulo não escolhido na exportação não entra nem esmaecido. O título longo quebra de
// linha na barra lateral (o ícone não encolhe); na faixa do celular segue numa linha só.
const classeLink = (retraido: boolean) =>
  clsx("flex items-start gap-2.5 rounded-lg px-3 py-2 text-sm max-md:whitespace-nowrap", retraido && "md:items-center md:justify-center md:px-0");
const classeIcone = (retraido: boolean) => clsx("mt-0.5 size-4 shrink-0", retraido && "md:mt-0 md:size-[1.125rem]");

function Menu({ m, retraido }: { m: ManifestoPacote; retraido: boolean }) {
  const rotulo = (t: string) => <span className={clsx(retraido && "md:hidden")}>{t}</span>;
  return (
    <nav aria-label="Módulos do pacote" className="flex gap-1 overflow-x-auto md:flex-col md:overflow-visible">
      <NavLink to="/" end className={classeItem(retraido)} title="Início" aria-label="Início">
        <Home className={classeIcone(retraido)} /> {rotulo("Início")}
      </NavLink>
      {m.modulos
        .filter((x) => x.pronto && x.presente)
        .map((x) => {
          const Icone = ICONES[x.chave] ?? FileCheck2;
          // O leitor de conversas é uma página à parte (conversas.html), no mesmo pacote.
          if (x.pagina)
            return (
              <a key={x.chave} href={x.pagina} className={clsx(classeLink(retraido), "text-muted hover:bg-surface-2")} title={x.titulo} aria-label={x.titulo}>
                <Icone className={classeIcone(retraido)} /> {rotulo(x.titulo)}
              </a>
            );
          return (
            <NavLink key={x.chave} to={`/${x.chave}`} className={classeItem(retraido)} title={x.titulo} aria-label={x.titulo}>
              <Icone className={classeIcone(retraido)} /> {rotulo(x.titulo)}
            </NavLink>
          );
        })}
      {ACERVOS.filter((x) => x.chave in acervosDoPacote()).map(({ chave, titulo, Icone }) => (
        <NavLink key={chave} to={`/${chave}`} className={classeItem(retraido)} title={titulo} aria-label={titulo}>
          <Icone className={classeIcone(retraido)} /> {rotulo(titulo)}
        </NavLink>
      ))}
      {m.modulos.some((x) => x.chave === "explorador" && x.presente) && (
        <NavLink to="/marcadores" className={classeItem(retraido)} title="Meus marcadores" aria-label="Meus marcadores">
          <Tags className={classeIcone(retraido)} /> {rotulo("Meus marcadores")}
        </NavLink>
      )}
    </nav>
  );
}

/** Claro, Escuro ou Sistema (a escolha fica guardada neste pacote, como as demais preferências). Recolhido, os três empilham. */
function SeletorTema({ retraido }: { retraido: boolean }) {
  const [tema, setTema] = usePreferencia("aparencia.tema");
  const opcoes = [
    { v: "claro", rotulo: "Tema claro", Icone: Sun },
    { v: "escuro", rotulo: "Tema escuro", Icone: Moon },
    { v: "sistema", rotulo: "Seguir o sistema", Icone: Monitor },
  ] as const;
  return (
    <div role="group" aria-label="Tema" className={clsx("mt-3 flex gap-0.5 rounded-lg bg-surface-2 p-0.5", retraido && "md:flex-col")}>
      {opcoes.map(({ v, rotulo, Icone }) => (
        <button
          key={v}
          type="button"
          title={rotulo}
          aria-label={rotulo}
          aria-pressed={tema === v}
          onClick={() => setTema(v)}
          className={clsx("grid h-8 flex-1 place-items-center rounded-md", tema === v ? "bg-surface text-accent shadow-sm" : "text-muted hover:text-text")}
        >
          <Icone className="size-4" />
        </button>
      ))}
    </div>
  );
}

/** A própria página da interface, sobre o servidor emulado (`servidor/`): tela larga, a Análise (painéis que se arrastam); tela estreita, o
 * Explorador de uma página só (a Análise ao vivo manda o celular para ele). Só aqui o leitor pode revisar (relevância, verificado, marcadores):
 * o que ele faz fica no navegador dele. */
function ExploradorOuAnalise({ caso }: { caso: string }) {
  const [estreito, setEstreito] = useState(() => window.matchMedia("(max-width: 767px)").matches);
  useEffect(() => {
    const m = window.matchMedia("(max-width: 767px)");
    const ouvir = () => setEstreito(m.matches);
    m.addEventListener("change", ouvir);
    return () => m.removeEventListener("change", ouvir);
  }, []);
  return (
    <CasoFixo caso={{ slug: "pacote", nome: caso, acesso: "escrita" } as unknown as Caso}>
      {estreito ? (
        // O Explorador da interface tem ações de administrador (que o leitor do pacote não tem): o provedor existe, e `admin` é falso.
        <ModoAdminProvider>
          <Explorador />
        </ModoAdminProvider>
      ) : (
        <div className="-m-4 h-[calc(100dvh-1px)] md:-m-8">
          <Analise />
        </div>
      )}
    </CasoFixo>
  );
}

/** A página E-mails com a escrita dos marcadores de quem lê (ficam no navegador; o pacote não muda). */
function EmailsDoPacote({ caso }: { caso: string }) {
  return (
    <CasoFixo caso={{ slug: "pacote", nome: caso, acesso: "escrita" } as unknown as Caso}>
      <div className="-m-4 h-[calc(100dvh-1px)] md:-m-8">
        <Emails />
      </div>
    </CasoFixo>
  );
}

/** O endereço antigo da página (`#/analise`) leva ao mesmo lugar, com os filtros que vieram na URL. */
function Antigo() {
  return <Navigate to={{ pathname: "/explorador", search: useLocation().search }} replace />;
}

export default function AppPortatil() {
  const m = lerManifesto();
  const [estadoMenu, setEstadoMenu] = usePreferencia("navegacao.menu");
  const retraido = estadoMenu === "retraido";
  if (!m)
    return (
      <div className="mx-auto max-w-xl p-8 text-sm">
        <h1 className="text-lg font-semibold">Pacote incompleto</h1>
        <p className="mt-2 text-muted">
          Não foi possível ler <code>dados/manifesto-modulos.js</code>. Abra o <code>index.html</code> de dentro da pasta do pacote, com todos os arquivos ao
          lado (se veio em .zip, extraia antes).
        </p>
      </div>
    );
  const tem = (chave: string) => temModulo(m, chave);
  return (
    <div className="flex min-h-full flex-col md:flex-row">
      <aside
        className={clsx(
          "shrink-0 border-b border-border p-3 md:sticky md:top-0 md:h-dvh md:self-start md:overflow-y-auto md:border-b-0 md:border-r md:p-4 md:transition-[width] md:duration-200 motion-reduce:transition-none",
          retraido ? "md:w-16 md:px-2" : "md:w-64",
        )}
        data-retraido={retraido}
      >
        <div className={clsx("mb-3 flex items-start gap-1 px-2", retraido && "md:flex-col md:items-center md:px-0")}>
          <div className={clsx("min-w-0 flex-1", retraido && "md:hidden")}>
            <div className="text-xs font-medium uppercase tracking-wider text-faint">Caso portátil</div>
            <div className="truncate text-base font-semibold" title={m.caso}>
              {m.caso}
            </div>
            <div className="mt-0.5 flex items-center gap-1 text-xs text-faint">
              <Lock className="size-3" /> somente leitura
            </div>
          </div>
          {retraido && <Lock className="mt-1 hidden size-4 text-faint md:block" aria-label={`${m.caso}, somente leitura`} role="img" />}
          <button
            className="btn btn-ghost p-2 max-md:hidden"
            onClick={() => setEstadoMenu(retraido ? "aberto" : "retraido")}
            title={retraido ? "Expandir o menu" : "Recolher o menu"}
            aria-label={retraido ? "Expandir o menu" : "Recolher o menu"}
            aria-expanded={!retraido}
          >
            {retraido ? <PanelLeftOpen className="size-[1.125rem]" /> : <PanelLeftClose className="size-[1.125rem]" />}
          </button>
        </div>
        <Menu m={m} retraido={retraido} />
        <div className="max-md:hidden">
          <SeletorTema retraido={retraido} />
        </div>
        <div className={clsx("max-md:hidden", retraido && "md:hidden")}>
          <MinhasEscolhas pacote={m.pacote_id ?? "sem-id"} />
          <MinhasMarcas pacote={m.pacote_id ?? "sem-id"} caso={m.caso_uid ?? null} />
        </div>
      </aside>
      <main className="min-w-0 flex-1 p-4 md:p-8">
        {m.versao_formato > VERSAO_FORMATO_ENTENDIDA && (
          <div className="card mb-4 border-warn p-3 text-sm" role="alert">
            Este pacote foi gerado por uma versão mais nova do kinsight (formato {m.versao_formato}); algumas informações podem não aparecer.
          </div>
        )}
        <CasoFixo caso={{ slug: "pacote", nome: m.caso, acesso: "leitura" } as unknown as Caso}>
          <Routes>
            <Route index element={<Inicio m={m} />} />
            <Route path="integridade" element={<Integridade m={m} />} />
            {tem("painel") && <Route path="painel" element={<PainelPortatil m={m} />} />}
            {tem("pessoas") && <Route path="pessoas" element={<PessoasPortatil />} />}
            {tem("identificadores") && <Route path="identificadores" element={<IdentificadoresPortatil m={m} />} />}
            {tem("financeiro") && <Route path="financeiro" element={<FinanceiroPortatil />} />}
            {tem("explorador") && <Route path="explorador" element={<ExploradorOuAnalise caso={m.caso} />} />}
            {tem("explorador") && <Route path="analise" element={<Antigo />} />}
            {tem("explorador") && <Route path="marcadores" element={<MeusMarcadores />} />}
            {tem("emails") && <Route path="emails" element={<EmailsDoPacote caso={m.caso} />} />}
            {ACERVOS.filter((x) => x.chave in acervosDoPacote()).map(({ chave, Pagina }) => (
              <Route
                key={chave}
                path={chave}
                element={
                  <div className="-m-4 h-[calc(100dvh-1px)] md:-m-8">
                    <Pagina />
                  </div>
                }
              />
            ))}
            {tem("contatos") && <Route path="contatos" element={<ContatosPortatil m={m} />} />}
            {tem("rede") && <Route path="rede" element={<RedePortatil />} />}
            {tem("biometria") && <Route path="biometria" element={<BiometriaPortatil />} />}
            {tem("rostos") && <Route path="rostos" element={<Rostos />} />}
            {tem("vozes") && <Route path="vozes" element={<Vozes />} />}
            {tem("cruzamento") && <Route path="cruzamento" element={<CruzamentoPortatil />} />}
            {tem("sintese") && <Route path="sintese" element={<SintesePortatil m={m} />} />}
            <Route path="conversas/:id" element={<Conversa />} />
            <Route path="explorar" element={<Explorar />} />
            <Route path="*" element={<NaoIncluido />} />
          </Routes>
        </CasoFixo>
        {/* A janela do filtro por rosto abre por evento, de qualquer página (menu do item na Análise, rosto aberto em Rostos): quem a
            desenha tem de estar montada aqui, como no Layout da interface, e com acesso de escrita (o que ela grava é só a busca da sessão). */}
        <CasoFixo caso={{ slug: "pacote", nome: m.caso, acesso: "escrita" } as unknown as Caso}>
          <FiltroRostoHost />
        </CasoFixo>
      </main>
    </div>
  );
}
