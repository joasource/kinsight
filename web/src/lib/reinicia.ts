import { type Dispatch, type SetStateAction, useState } from "react";

/** Estado que volta ao inicial quando a `chave` muda, já na mesma renderização (sem um quadro com o valor antigo, como no efeito). */
export function useEstadoQueReinicia<T>(chave: unknown, inicial: () => T): [T, Dispatch<SetStateAction<T>>] {
  const [valor, setValor] = useState(inicial);
  const [de, setDe] = useState(chave);
  if (!Object.is(de, chave)) {
    setDe(chave);
    setValor(inicial);
  }
  return [valor, setValor];
}
