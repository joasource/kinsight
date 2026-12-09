// O que as três gravações do pacote (escolhas, marcações e transcrições) precisam do navegador: a cifra da sessão, em
// pacote com senha, e o `localStorage` verdadeiro.

export const comSenha = (): boolean => !!window.COFRE_CFG;

const cifra = <K extends "cifrarTexto" | "decifrarTexto">(nome: K) => {
  const f = window.Cofre?.[nome];
  if (!f) throw new Error("a cifra do pacote não está disponível");
  return f;
};

export const podeCifrar = (): boolean => !!window.Cofre?.cifrarTexto;
export const cifrar = (rotulo: string, texto: string): Promise<string> => cifra("cifrarTexto")(rotulo, texto);
export const decifrar = (rotulo: string, emb: string): Promise<string> => cifra("decifrarTexto")(rotulo, emb);

export function armazenamentoDoNavegador(): Storage | null {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}
