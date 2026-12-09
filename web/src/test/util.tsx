import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";

/** Resposta JSON falsa para o fetch. */
export const resposta = (corpo: unknown, status = 200) =>
  new Response(status === 204 ? null : JSON.stringify(corpo), { status, headers: { "Content-Type": "application/json" } });

/** Troca o fetch global por um que responde conforme a rota (sem a query string). */
export function fetchFalso(rotas: Record<string, unknown>) {
  const f = vi.fn(async (url: string | URL | Request) => {
    const caminho = String(url).split("?")[0];
    if (!(caminho in rotas)) return resposta({ detail: `rota não prevista no teste: ${caminho}` }, 404);
    return resposta(rotas[caminho]);
  });
  vi.stubGlobal("fetch", f);
  return f;
}

/** Envolve com React Query (sem novas tentativas) e roteador em memória. */
export function Envoltorio({ children, url = "/" }: { children: ReactNode; url?: string }) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return (
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[url]}>{children}</MemoryRouter>
    </QueryClientProvider>
  );
}
