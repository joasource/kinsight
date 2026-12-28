// O que colar em cada programa para ligá-lo ao MCP do kinsight.

export type Programa = "code" | "agy" | "desktop";

export interface Passo {
  titulo: string;
  nota: string;
  cmd: string;
}

export const PROGRAMAS: { valor: Programa; rotulo: string }[] = [
  { valor: "code", rotulo: "Claude Code" },
  { valor: "agy", rotulo: "agy" },
  { valor: "desktop", rotulo: "Claude Desktop" },
];

export const FIM: Record<Programa, string> = {
  code: "Rode no terminal do computador em que usa o Claude Code e abra uma sessão nova.",
  agy: "Rode no terminal do computador em que usa o agy e abra uma sessão nova.",
  desktop: "Feche e abra o Claude Desktop. Este computador precisa ter o kinsight instalado.",
};

const SEM_CHAVE = "SUA_CHAVE";
/** Endereço que a ponte `kinsight mcp` usa quando não se diz outro. */
const PADRAO_DA_PONTE = "http://127.0.0.1:8765";

/** `origem` é o endereço por onde o kinsight foi aberto; sem `chave`, os comandos levam SUA_CHAVE. */
export function passosLigar(programa: Programa, origem: string, chave = SEM_CHAVE): Passo[] {
  const url = `${origem}/mcp`;
  const cabecalho = `--header "Authorization: Bearer ${chave}"`;
  const troque = chave === SEM_CHAVE ? "Troque SUA_CHAVE pela chave do token." : "";
  if (programa === "desktop") {
    const args = origem === PADRAO_DA_PONTE ? ["mcp"] : ["mcp", "--url", `${url}/`];
    const config = { mcpServers: { kinsight: { command: "kinsight", args, env: { KINSIGHT_MCP_TOKEN: chave } } } };
    return [
      {
        titulo: "1. Abra a configuração",
        nota: `em Configurações › Desenvolvedor › Editar configuração, e ponha este trecho. ${troque}`.trim(),
        cmd: JSON.stringify(config, null, 2),
      },
    ];
  }
  const code = programa === "code";
  return [
    {
      titulo: "1. Tire a ligação antiga.",
      nota: "Na primeira vez, pule este passo.",
      cmd: code ? "claude mcp remove -s user kinsight" : "agy mcp remove kinsight",
    },
    {
      titulo: "2. Ligue com a chave nova.",
      nota: troque,
      cmd: code ? `claude mcp add -s user --transport http kinsight ${url} ${cabecalho}` : `agy mcp add ${cabecalho} kinsight ${url}`,
    },
    {
      titulo: "3. Confira.",
      nota: `O kinsight deve aparecer como ${code ? "conectado" : "enabled"}.`,
      cmd: code ? "claude mcp list" : "agy mcp list",
    },
  ];
}

export const todosOsComandos = (passos: Passo[]) => passos.map((p) => p.cmd).join("\n");
