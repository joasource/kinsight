import { describe, expect, it } from "vitest";
import { passosLigar, todosOsComandos } from "./ligarMcp";

describe("comandos para ligar o MCP", () => {
  it("Claude Code e agy tiram a ligação antiga, ligam no endereço aberto e conferem", () => {
    expect(todosOsComandos(passosLigar("code", "https://kinsight.exemplo", "kst_x"))).toBe(
      "claude mcp remove -s user kinsight\n" +
        'claude mcp add -s user --transport http kinsight https://kinsight.exemplo/mcp --header "Authorization: Bearer kst_x"\n' +
        "claude mcp list",
    );
    expect(todosOsComandos(passosLigar("agy", "http://127.0.0.1:8765", "kst_x"))).toBe(
      'agy mcp remove kinsight\nagy mcp add --header "Authorization: Bearer kst_x" kinsight http://127.0.0.1:8765/mcp\nagy mcp list',
    );
  });

  it("sem chave, vai SUA_CHAVE e o aviso para trocar", () => {
    const [, ligar] = passosLigar("code", "http://127.0.0.1:8765");
    expect(ligar.cmd).toContain("Bearer SUA_CHAVE");
    expect(ligar.nota).toContain("Troque SUA_CHAVE");
    expect(passosLigar("code", "http://127.0.0.1:8765", "kst_x")[1].nota).toBe("");
  });

  it("Claude Desktop só leva o endereço quando não é o padrão da ponte", () => {
    const args = (origem: string) => JSON.parse(passosLigar("desktop", origem, "kst_x")[0].cmd).mcpServers.kinsight;
    expect(args("http://127.0.0.1:8765")).toEqual({ command: "kinsight", args: ["mcp"], env: { KINSIGHT_MCP_TOKEN: "kst_x" } });
    expect(args("https://kinsight.exemplo").args).toEqual(["mcp", "--url", "https://kinsight.exemplo/mcp/"]);
  });
});
