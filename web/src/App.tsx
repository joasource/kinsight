import { useQuery } from "@tanstack/react-query";
import { lazy, useEffect, useState, type ReactNode } from "react";
import { Navigate, Route, Routes, useNavigate } from "react-router-dom";
import { Briefcase, FileArchive, FolderInput, Plus, RotateCcw } from "lucide-react";
import { api } from "@/api/client";
import type { OperacaoAdmin } from "@/api/types";
import { ModoAdminProvider, useModoAdmin } from "@/components/ModoAdmin";
import { useAuth } from "@/lib/auth";
import { CasoProvider, useCaso } from "@/lib/caso";
import { AtalhosGlobais } from "@/components/Atalhos";
import Layout from "@/components/Layout";
import LayoutAbas from "@/components/LayoutAbas";
import { useLayout } from "@/lib/layout";
import { useMenu } from "@/lib/paginas";
import Login from "@/pages/Login";
import { ImportarPacote } from "@/components/PacoteCaso";
import Casos, { Anexar, NovoCaso } from "@/pages/Casos";
import { Carregando, ToastProvider } from "@/components/ui";

// Páginas sob demanda: o login e a primeira tela não esperam o código das outras, e o echarts (Painel, linha do
// tempo da Análise) e o cytoscape (Rede) só chegam nas páginas que os usam. Enquanto a página carrega, o
// conteúdo mostra "Carregando…" (ConteudoDaRota, nas duas molduras). Casos fica junto: NovoCaso, Anexar e ImportarPacote abrem sem caso.
const CasoPortatil = lazy(() => import("@/pages/CasoPortatil"));
const PacoteIa = lazy(() => import("@/pages/PacoteIa"));
const Painel = lazy(() => import("@/pages/Painel"));
const Explorador = lazy(() => import("@/pages/Explorador"));
const Analise = lazy(() => import("@/pages/Analise"));
const Triagem = lazy(() => import("@/pages/Triagem"));
const Calibracao = lazy(() => import("@/pages/Calibracao"));
const Conversas = lazy(() => import("@/pages/Conversas"));
const Emails = lazy(() => import("@/pages/Emails"));
const Arquivos = lazy(() => import("@/pages/Arquivos"));
const Notas = lazy(() => import("@/pages/Notas"));
const Fotos = lazy(() => import("@/pages/Fotos"));
const Atividade = lazy(() => import("@/pages/Atividade"));
const AtividadeAparelho = lazy(() => import("@/pages/AtividadeAparelho"));
const Calendario = lazy(() => import("@/pages/Calendario"));
const Pessoas = lazy(() => import("@/pages/Pessoas"));
const Sintese = lazy(() => import("@/pages/Sintese"));
const Vozes = lazy(() => import("@/pages/Vozes"));
const Rostos = lazy(() => import("@/pages/Rostos"));
const Participantes = lazy(() => import("@/pages/Participantes"));
const Rede = lazy(() => import("@/pages/Rede"));
const Espelhos = lazy(() => import("@/pages/Espelhos"));
const Admin = lazy(() => import("@/pages/Admin"));
const ConsumoIa = lazy(() => import("@/pages/ConsumoIa"));
const Fontes = lazy(() => import("@/pages/Fontes"));
const Cruzamento = lazy(() => import("@/pages/Cruzamento"));
const EntreCasos = lazy(() => import("@/pages/EntreCasos"));
const Identificadores = lazy(() => import("@/pages/Identificadores"));
const Importar = lazy(() => import("@/pages/Importar"));
const RetornosGoogle = lazy(() => import("@/pages/RetornosGoogle"));
const Processamento = lazy(() => import("@/pages/Processamento"));
const Tarefas = lazy(() => import("@/pages/Tarefas"));
const ConfigCaso = lazy(() => import("@/pages/ConfigCaso"));
const Personalizar = lazy(() => import("@/pages/Personalizar"));

/** Casos apagados que ainda estão na lixeira: sem nenhum caso aberto, o desfazer tem de estar aqui. */
function CasosNaLixeira() {
  const { recarregar } = useCaso();
  const { ativo, pedirAtivacao, executar } = useModoAdmin();
  const { data, refetch } = useQuery({
    queryKey: ["lixeira-instancia"],
    queryFn: () => api.get<OperacaoAdmin[]>("/admin/instancia/operacoes", { lixeira: true }),
  });
  const casos = data?.filter((o) => o.descricao.startsWith("Apagou o caso")) ?? [];
  if (!casos.length) return null;
  return (
    <div className="mt-6 border-t border-border pt-4 text-left">
      <div className="label mb-2">Casos apagados (lixeira, 30 dias)</div>
      {casos.map((o) => (
        <div key={o.id} className="flex items-center gap-2 py-1 text-sm">
          <span className="min-w-0 flex-1 truncate">{o.descricao.replace("Apagou o caso ", "")}</span>
          <button
            className="btn text-xs"
            onClick={async () => {
              if (!ativo) return pedirAtivacao();
              const r = await executar((forcar) => api.post(`/admin/instancia/operacoes/${o.id}/desfazer`, { forcar }));
              if (r) {
                await refetch();
                await recarregar();
              }
            }}
          >
            <RotateCcw className="size-3.5" /> Desfazer
          </button>
        </div>
      ))}
    </div>
  );
}

function SemCaso() {
  const { admin, logout } = useAuth();
  const { recarregar } = useCaso();
  const [modal, setModal] = useState<"novo" | "anexar" | "importar" | null>(null);
  return (
    <ToastProvider>
      <ModoAdminProvider>
        <div className="grid h-full place-items-center px-4">
          <div className="card w-full max-w-md p-8 text-center fade-in" style={{ boxShadow: "var(--shadow)" }}>
            <div className="mx-auto w-fit rounded-2xl bg-accent-soft p-4 text-accent">
              <Briefcase className="size-7" />
            </div>
            <div className="mt-4 text-lg font-semibold">Nenhum caso aberto</div>
            <div className="mt-1 text-sm text-muted">
              {admin
                ? "Crie um caso novo, anexe a pasta de um caso que já existe ou importe o pacote (.zip) de outra instalação."
                : "Nenhum caso ativo foi liberado para você. Peça a um administrador para dar acesso a um caso."}
            </div>
            {admin && (
              <div className="mt-6 flex flex-col gap-2">
                <button className="btn btn-primary justify-center" onClick={() => setModal("novo")}>
                  <Plus className="size-4" /> Criar caso
                </button>
                <button className="btn justify-center" onClick={() => setModal("anexar")} title="Registrar uma pasta de caso que já tem o caso.db">
                  <FolderInput className="size-4" /> Anexar caso existente (pasta)
                </button>
                <button
                  className="btn justify-center"
                  onClick={() => setModal("importar")}
                  title="Criar um caso a partir de um pacote .zip de outra instalação"
                >
                  <FileArchive className="size-4" /> Importar pacote do caso (.zip)
                </button>
              </div>
            )}
            <div className={admin ? "mt-2 flex justify-center" : "mt-6 flex justify-center"}>
              <button className="btn" onClick={logout}>
                Sair
              </button>
            </div>
            {admin && <CasosNaLixeira />}
          </div>
          {modal === "novo" && <NovoCaso onClose={() => setModal(null)} />}
          {modal === "anexar" && <Anexar onClose={() => setModal(null)} />}
          {modal === "importar" && (
            <ImportarPacote
              semCaso
              onClose={() => {
                setModal(null);
                // Fechou no X (durante ou depois da importação): o caso criado passa a valer.
                void recarregar();
              }}
            />
          )}
        </div>
      </ModoAdminProvider>
    </ToastProvider>
  );
}

/** Página inicial da pessoa (Personalizar › Menu): vale só ao abrir o kinsight; o Painel continua no menu. */
let abriu = false;
function Inicio() {
  const { inicio } = useMenu(useLayout().modo);
  const nav = useNavigate();
  const desviar = !abriu && inicio.to !== "/";
  useEffect(() => {
    if (abriu) return;
    abriu = true;
    if (inicio.to !== "/") nav(inicio.to, { replace: true });
  }, [inicio.to, nav]);
  return desviar ? null : <Painel />;
}

/** Clássico (barra lateral) ou em abas, conforme a escolha guardada no navegador. */
function Moldura() {
  return (
    <>
      <AtalhosGlobais />
      {useLayout().modo === "abas" ? <LayoutAbas /> : <Layout />}
    </>
  );
}

/** Página só do administrador: os dados a API já nega a quem não é (403); aqui a página nem chega a aparecer
 * vazia para quem digita o endereço. */
function SoAdmin({ children }: { children: ReactNode }) {
  return useAuth().admin ? children : <Navigate to="/" replace />;
}

function Rotas() {
  const { caso, carregando } = useCaso();
  if (carregando) return <Carregando tela />;
  if (!caso) return <SemCaso />;
  return (
    <Routes>
      <Route element={<Moldura />}>
        <Route index element={<Inicio />} />
        <Route path="explorar" element={<Explorador />} />
        <Route path="analise" element={<Analise />} />
        <Route path="triagem" element={<Triagem />} />
        <Route path="calibracao" element={<Calibracao />} />
        <Route path="sintese" element={<Sintese />} />
        <Route path="pessoas" element={<Pessoas />} />
        <Route path="vozes" element={<Vozes />} />
        <Route path="rostos" element={<Rostos />} />
        <Route path="conversas" element={<Conversas />} />
        <Route path="conversas/:id" element={<Conversas />} />
        <Route path="emails" element={<Emails />} />
        <Route path="arquivos" element={<Arquivos />} />
        <Route path="notas" element={<Notas />} />
        <Route path="calendario" element={<Calendario />} />
        <Route path="fotos" element={<Fotos />} />
        <Route path="atividade" element={<Atividade />} />
        <Route path="atividade-aparelho" element={<AtividadeAparelho />} />
        <Route path="participantes" element={<Participantes />} />
        <Route path="rede" element={<Rede />} />
        <Route path="cruzamento" element={<Cruzamento />} />
        <Route path="entre-casos" element={<EntreCasos />} />
        <Route path="identificadores" element={<Identificadores />} />
        <Route path="espelhos" element={<Espelhos />} />
        <Route path="portatil" element={<CasoPortatil />} />
        <Route path="pacote-ia" element={<PacoteIa />} />
        {/* A página saiu: favorito antigo ou app instalado cai na Central, onde ficaram as versões. */}
        <Route path="transcricoes" element={<Navigate to="/processamento" replace />} />
        <Route path="fontes" element={<Fontes />} />
        <Route path="fontes/importar" element={<Importar />} />
        <Route path="fontes/retornos-google" element={<RetornosGoogle />} />
        <Route path="processamento" element={<Processamento />} />
        <Route path="tarefas" element={<Tarefas />} />
        <Route path="tarefas/:id" element={<Tarefas />} />
        <Route path="casos" element={<Casos />} />
        <Route path="caso" element={<ConfigCaso />} />
        <Route path="personalizar" element={<Personalizar />} />
        <Route
          path="admin"
          element={
            <SoAdmin>
              <Admin />
            </SoAdmin>
          }
        />
        <Route
          path="consumo-ia"
          element={
            <SoAdmin>
              <ConsumoIa />
            </SoAdmin>
          }
        />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}

export default function App() {
  const { user, carregando } = useAuth();
  if (carregando) return <Carregando tela />;
  if (!user) return <Login />;
  return (
    <CasoProvider>
      <Rotas />
    </CasoProvider>
  );
}
