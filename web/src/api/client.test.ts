// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { resposta } from "@/test/util";
import { api, ApiError, qs, setCasoAtual, setOnUnauthorized, urlAnexo } from "./client";

afterEach(() => {
  setCasoAtual(null);
  setOnUnauthorized(() => undefined);
});

describe("qs", () => {
  it("pula vazios, junta listas com vírgula e mantém false", () => {
    expect(qs()).toBe("");
    expect(qs({ a: 1, b: null, c: undefined, d: "", e: false, f: [1, 2], g: [] })).toBe("?a=1&e=false&f=1%2C2");
  });

  it("links diretos levam o caso na query (player, downloads, SSE)", () => {
    expect(urlAnexo(7)).toBe("/api/anexos/7/arquivo");
    setCasoAtual("op-exemplo");
    expect(urlAnexo(7)).toBe("/api/anexos/7/arquivo?caso=op-exemplo");
  });
});

describe("api", () => {
  it("envia o cabeçalho anti-CSRF e o do caso", async () => {
    const f = vi.fn(async () => resposta({ ok: 1 }));
    vi.stubGlobal("fetch", f);
    setCasoAtual("op-exemplo");
    expect(await api.get("/audios", { pagina: 2 })).toEqual({ ok: 1 });
    const [url, init] = f.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/api/audios?pagina=2");
    expect(init.headers).toMatchObject({ "X-Kinsight": "1", "X-Kinsight-Caso": "op-exemplo" });
  });

  it("caminho que já tem query junta os parâmetros com &", async () => {
    const f = vi.fn(async () => resposta({ ok: 1 }));
    vi.stubGlobal("fetch", f);
    await api.get("/rede/vinculo?juntar=3", { a: "e:1", b: "e:2" });
    await api.get("/rede/vinculo?juntar=3");
    const urls = f.mock.calls.map((c) => (c as unknown as [string])[0]);
    expect(urls).toEqual(["/api/rede/vinculo?juntar=3&a=e%3A1&b=e%3A2", "/api/rede/vinculo?juntar=3"]);
  });

  it("corpo JSON no POST e nada no 204", async () => {
    const f = vi.fn(async () => resposta(null, 204));
    vi.stubGlobal("fetch", f);
    expect(await api.post("/x", { a: 1 })).toBeUndefined();
    const init = (f.mock.calls[0] as unknown as [string, RequestInit])[1];
    expect(init.method).toBe("POST");
    expect(init.body).toBe('{"a":1}');
    expect(init.headers).toMatchObject({ "Content-Type": "application/json" });
  });

  it("erro vira ApiError com a mensagem do detail (texto ou objeto)", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => resposta({ detail: { mensagem: "Tarefa em andamento", tarefa: 12 } }, 409)),
    );
    const e = (await api.post("/x").catch((x) => x)) as ApiError;
    expect(e).toBeInstanceOf(ApiError);
    expect(e.status).toBe(409);
    expect(e.message).toBe("Tarefa em andamento");
    expect(e.detalhe).toEqual({ mensagem: "Tarefa em andamento", tarefa: 12 });

    vi.stubGlobal(
      "fetch",
      vi.fn(async () => resposta({ detail: "Não encontrado" }, 404)),
    );
    await expect(api.get("/y")).rejects.toThrow("Não encontrado");
  });

  it("401 avisa a sessão expirada, menos nas rotas de login", async () => {
    const sair = vi.fn();
    setOnUnauthorized(sair);
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => resposta({ detail: "Sessão expirada" }, 401)),
    );
    await api.get("/auth/eu").catch(() => undefined);
    expect(sair).not.toHaveBeenCalled();
    await api.get("/audios").catch(() => undefined);
    expect(sair).toHaveBeenCalledOnce();
  });
});
