// O projeto não usa @types/node: só o que o teste do servidor local precisa de `node:child_process`.
declare module "node:child_process" {
  export interface ChildProcess {
    stdout: { on(evento: "data", fn: (d: { toString(): string }) => void): void } | null;
    on(evento: "exit", fn: () => void): void;
    kill(): void;
  }
  export function spawn(comando: string, args: string[], opcoes: { stdio: string[] }): ChildProcess;
}

declare const Buffer: { from(texto: string, codificacao: "base64"): never };

declare module "node:fs" {
  export function readFileSync(caminho: string, codificacao: string): string;
  export function writeFileSync(caminho: string, conteudo: string): void;
  export function rmSync(caminho: string, opcoes: { force: boolean }): void;
}
