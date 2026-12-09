import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, setOnUnauthorized } from "@/api/client";
import type { Usuario } from "@/api/types";
import { useCasoOpcional } from "@/lib/caso";
import { carregarPreferencias } from "@/lib/preferencias";

interface AuthCtx {
  user: Usuario | null;
  carregando: boolean;
  login: (login: string, senha: string) => Promise<void>;
  logout: () => Promise<void>;
  admin: boolean;
}

const Ctx = createContext<AuthCtx | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<Usuario | null>(null);
  const [carregando, setCarregando] = useState(true);

  useEffect(() => {
    setOnUnauthorized(() => setUser(null));
    api
      .get<Usuario>("/auth/me")
      .then(setUser)
      .catch(() => setUser(null))
      .finally(() => setCarregando(false));
  }, []);

  // Preferências de quem entrou (a cópia local é de quem usou este navegador por último).
  const uid = user?.id;
  useEffect(() => {
    if (uid) void carregarPreferencias();
  }, [uid]);

  const login = useCallback(async (login: string, senha: string) => {
    setUser(await api.post<Usuario>("/auth/login", { login, senha }));
  }, []);

  const logout = useCallback(async () => {
    await api.post("/auth/logout").catch(() => undefined);
    setUser(null);
  }, []);

  return (
    <Ctx.Provider
      value={{
        user,
        carregando,
        login,
        logout,
        admin: user?.papel === "admin",
      }}
    >
      {children}
    </Ctx.Provider>
  );
}

/** Usuário conectado. ``podeEditar`` vale para o caso aberto: admin, ou escrita liberada nele. */
export function useAuth() {
  const c = useContext(Ctx);
  if (!c) throw new Error("useAuth fora do AuthProvider");
  const caso = useCasoOpcional()?.caso;
  return { ...c, podeEditar: c.admin || caso?.acesso === "escrita" };
}
