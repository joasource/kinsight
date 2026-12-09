// O que as páginas do pacote deixam em `window` (os scripts de dados e o cofre rodam antes da interface).
interface Window {
  K?: { dados: Record<string, unknown>; faltas?: string[]; carga?: Record<string, string> };
  /** Só em pacote com senha (app/cofre.js): pede a senha e decifra os dados. */
  Cofre?: {
    pronto: Promise<void>;
    abrir: (caminho: string) => Promise<void>;
    cifrarTexto?: (rotulo: string, texto: string) => Promise<string>;
    decifrarTexto?: (rotulo: string, emb: string) => Promise<string>;
  };
  COFRE_CFG?: unknown;
}
