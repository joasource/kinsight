import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, setCasoAtual } from "@/api/client";
import type { Caso, FusoInstalacao } from "@/api/types";
import { setFusoCaso, setFusoInstalacao } from "@/lib/format";

const CHAVE = "kinsight.caso";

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
    return localStorage.getItem(CHAVE);
  } catch {
    return null;
  }
}

/** Caso selecionado nesta aba. Todo o restante da interface trabalha sobre ele. */
export function CasoProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const {
    data: casos = [],
    isLoading,
    refetch,
  } = useQuery({
    queryKey: ["casos"],
    queryFn: () => api.get<Caso[]>("/casos"),
    staleTime: 15_000,
  });
  const [slug, setSlug] = useState<string | null>(lembrado);

  // Caso lembrado inexistente ou arquivado → primeiro caso ativo.
  const caso = useMemo(() => {
    const atual = casos.find((c) => c.slug === slug);
    if (atual) return atual;
    return casos.find((c) => !c.arquivado) ?? null;
  }, [casos, slug]);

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
      try {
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

  return <Ctx.Provider value={{ casos, caso, carregando: isLoading, selecionar, recarregar: refetch }}>{children}</Ctx.Provider>;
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
