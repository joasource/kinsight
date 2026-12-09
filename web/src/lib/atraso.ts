import { useEffect, useState } from "react";

/** O valor só muda depois de `ms` sem novas mudanças (busca no servidor a cada tecla seria um pedido por letra). */
export function useAtraso<T>(valor: T, ms: number): T {
  const [atrasado, setAtrasado] = useState(valor);
  useEffect(() => {
    const t = setTimeout(() => setAtrasado(valor), ms);
    return () => clearTimeout(t);
  }, [valor, ms]);
  return atrasado;
}
