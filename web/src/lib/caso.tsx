import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, setCasoAtual } from "@/api/client";
import type { Caso, FusoInstalacao } from "@/api/types";
import { setFusoCaso, setFusoInstalacao } from "@/lib/format";

const CHAVE = "kinsight.caso";
/** Caso só desta aba, aberta por um link com ``?caso=``: não muda o das outras. */
const CHAVE_ABA = "kinsight.caso.aba";

interface CasoCtx {
  casos: Caso[];
  caso: Caso | null;
  carregando: boolean;
  selecionar: (slug: string) => void;
  recarregar: () => Promise<unknown>;
}

const Ctx = createContext<CasoCtx | null>(null);

function lembrado(): string | null {
  try {
    return sessionStorage.getItem(CHAVE_ABA) ?? localStorage.getItem(CHAVE);
  } catch {
    return null;
  }
}

const doLink = () => new URLSearchParams(window.location.search).get("caso") || null;

/** Tira o ``?caso=`` do endereço, para um recarregar não voltar ao caso do link. */
function esquecerLink() {
  const u = new URL(window.location.href);
  if (!u.searchParams.has("caso")) return;
  u.searchParams.delete("caso");
  window.history.replaceState(window.history.state, "", u);
}

/** Caso selecionado nesta aba. Todo o restante da interface trabalha sobre ele. */
export function CasoProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const { data, isLoading, refetch } = useQuery({
    queryKey: ["casos"],
    queryFn: () => api.get<Caso[]>("/casos"),
    staleTime: 15_000,
  });
  const casos = useMemo(() => data ?? [], [data]);
  const [anterior] = useState(lembrado);
  const [link, setLink] = useState(doLink);
  const [recusado, setRecusado] = useState(false);
  const [slug, setSlug] = useState<string | null>(() => doLink() ?? anterior);

  // Caso do link ou lembrado inexistente → o anterior da aba; sem ele, o primeiro caso ativo.
  const caso = useMemo(() => {
    const atual = casos.find((c) => c.slug === slug) ?? casos.find((c) => c.slug === anterior);
    if (atual) return atual;
    return casos.find((c) => !c.arquivado) ?? null;
  }, [casos, slug, anterior]);

  // O link vale uma vez, quando a lista de casos chega.
  useEffect(() => {
    if (!link || !data) return;
    setLink(null);
    if (!data.some((c) => c.slug === link)) {
      setRecusado(true);
      esquecerLink();
      return;
    }
    try {
      sessionStorage.setItem(CHAVE_ABA, link);
    } catch {
      /* armazenamento indisponível */
    }
  }, [link, data]);

  setCasoAtual(caso?.slug ?? null);
  // Fuso de exibição dos instantes em UTC: o do caso e, fora de um caso, o da instalação.
  const { data: fusoInst } = useQuery({
    queryKey: ["fuso-instalacao"],
    queryFn: () => api.get<FusoInstalacao>("/instancia/fuso"),
    staleTime: 60_000,
  });
  setFusoInstalacao(fusoInst?.fuso);
  setFusoCaso(caso?.config?.timezone);

  useEffect(() => {
    if (caso && caso.slug !== slug) setSlug(caso.slug);
  }, [caso, slug]);

  const selecionar = useCallback(
    (novo: string) => {
      if (novo === slug) return;
      setCasoAtual(novo);
      setRecusado(false);
      esquecerLink();
      try {
        sessionStorage.removeItem(CHAVE_ABA);
        localStorage.setItem(CHAVE, novo);
      } catch {
        /* armazenamento indisponível */
      }
      // Dados em cache pertencem ao caso anterior (consultas ativas são refeitas já no caso novo).
      qc.resetQueries({ predicate: (q) => q.queryKey[0] !== "casos" });
      setSlug(novo);
    },
    [qc, slug],
  );

  return (
    <Ctx.Provider value={{ casos, caso, carregando: isLoading, selecionar, recarregar: refetch }}>
      {children}
      {recusado && (
        <div role="alert" className="card fixed inset-x-3 top-3 z-[70] mx-auto flex max-w-lg items-center gap-3 border-warn/50 p-3 text-sm">
          <span className="min-w-0 flex-1">O caso do link não existe ou você não tem acesso a ele.{caso ? ` Aberto: ${caso.nome}.` : ""}</span>
          <button type="button" className="btn text-xs" onClick={() => setRecusado(false)}>
            Fechar
          </button>
        </div>
      )}
    </Ctx.Provider>
  );
}

/** O caso do Caso portátil: um só, fixo e somente leitura, sem consultar servidor (o pacote não tem). */
export function CasoFixo({ caso, children }: { caso: Caso; children: ReactNode }) {
  const valor = useMemo(() => ({ casos: [caso], caso, carregando: false, selecionar: () => undefined, recarregar: async () => undefined }), [caso]);
  return <Ctx.Provider value={valor}>{children}</Ctx.Provider>;
}

/** Como useCaso, mas fora do CasoProvider (tela de login) devolve null em vez de falhar. */
export function useCasoOpcional() {
  return useContext(Ctx);
}

export function useCaso() {
  const c = useContext(Ctx);
  if (!c) throw new Error("useCaso fora do CasoProvider");
  return c;
}
