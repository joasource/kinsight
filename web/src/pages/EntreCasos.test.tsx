// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "@/api/client";
import type { CasoDoCruzamento, ChaveCruzada, OndeAparece } from "@/api/types";
import { AuthProvider } from "@/lib/auth";
import { Envoltorio } from "@/test/util";
import EntreCasos, { SemOQueCruzar } from "./EntreCasos";
import { comEscolhas, emPalavras, lerEscolhas, resumoDoPapel } from "./entreCasos/comum";
import { Detalhe, linkDaProva } from "./entreCasos/Detalhe";
import { Chave } from "./entreCasos/Lista";

const caso = (slug: string, mais: Partial<CasoDoCruzamento> = {}): CasoDoCruzamento => ({
  slug,
  nome: slug.toUpperCase(),
  nivel: "escrita",
  autorizado: true,
  situacao: "atualizado",
  atualizado_em: "2024-01-01T00:00:00Z",
  chaves: 3,
  participa: true,
  ...mais,
});

afterEach(() => vi.restoreAllMocks());

describe("cruzamento entre casos", () => {
  it("diz os papéis em palavras de gente", () => {
    expect(
      ["titular", "conversa", "membro", "agenda", "citado", "pix", "conta_google", "arquivo", "pessoa", "pessoa_sugerida", "aparelho", "grupo"].map(emPalavras),
    ).toEqual([
      "dono do aparelho",
      "conversou com",
      "membro de grupo",
      "na agenda",
      "citado em mensagem",
      "consulta PIX",
      "conta Google",
      "arquivo",
      "pessoa confirmada",
      "pessoa sugerida, não confirmada",
      "aparelho",
      "grupo",
    ]);
  });

  it("conta itens e dá o período no fuso do caso", () => {
    const p = { itens: 2, conversas: 1, primeira: 1_700_000_000, ultima: 1_700_100_000 };
    expect(resumoDoPapel(p, "America/Sao_Paulo")).toBe("2 itens em 1 conversa · 14/11/2023 a 15/11/2023");
    expect(resumoDoPapel({ itens: 0, conversas: 0, primeira: null, ultima: null })).toBe("");
  });

  it("guarda filtros e chave na URL, sem os padrões, e volta à página 1 ao filtrar", () => {
    const vazio = lerEscolhas(new URLSearchParams());
    expect(vazio).toMatchObject({ forca: "media", tipos: [], fora: [], circulacao: false, sugestoes: false, pagina: 1, chave: null });
    const p = comEscolhas(new URLSearchParams("pagina=3&x=1"), { tipos: ["cpf"], forca: "fraca", circulacao: true });
    expect(p.toString()).toBe("x=1&tipos=cpf&forca=fraca&circulacao=1");
    // abrir uma chave não muda de página
    expect(comEscolhas(new URLSearchParams("pagina=3"), { chave: "cpf:1" }).get("pagina")).toBe("3");
    expect(comEscolhas(p, { tipos: [], forca: "media", circulacao: false }).toString()).toBe("x=1");
  });

  it("abre a prova no caso dela", () => {
    const prova = { item: 7, conversa_id: 2 } as OndeAparece["chaves"][number]["casos"][number]["papeis"][number]["provas"][number];
    expect(linkDaProva(prova, "alfa")).toBe("/explorar?audio=7&caso=alfa");
    expect(linkDaProva({ ...prova, item: null }, "alfa")).toBe("/conversas/2?caso=alfa");
    expect(linkDaProva({ ...prova, item: null, conversa_id: null }, "alfa")).toBeNull();
  });

  it("estado vazio diz o que fazer", () => {
    const { rerender } = render(<SemOQueCruzar casos={[caso("a")]} />);
    expect(screen.getByText("Você tem acesso a um caso só.")).toBeTruthy();
    rerender(<SemOQueCruzar casos={[caso("a"), caso("b", { participa: false, autorizado: false })]} />);
    expect(screen.getByText(/registre a autorização/)).toBeTruthy();
    rerender(<SemOQueCruzar casos={[caso("a"), caso("b")]} />);
    expect(screen.getByText(/marque-os na lista/)).toBeTruthy();
  });

  it("com um caso só participando, não consulta o cruzamento (cada consulta grava auditoria)", async () => {
    const get = vi.spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path === "/entre-casos/casos") return [caso("a"), caso("b", { participa: false, situacao: "sem_indice" })] as never;
      return { usuario: null } as never;
    });
    render(
      <AuthProvider>
        <EntreCasos />
      </AuthProvider>,
      { wrapper: Envoltorio },
    );
    expect(await screen.findByText("Ainda não há o que cruzar")).toBeTruthy();
    expect(get.mock.calls.map((c) => c[0])).not.toContain("/entre-casos");
  });

  it("mostra um cartão por caso", () => {
    const c: ChaveCruzada = {
      tipo: "cpf",
      chave: "52998224725",
      exibir: "529.982.247-25",
      uso: "cpf:52998224725",
      forca: "media",
      casos: ["a", "b"].map((slug) => ({
        slug,
        gravado: [],
        papeis: [{ papel: "citado", peso: 2, itens: 1, conversas: 1, primeira: null, ultima: null, sinal: null }],
      })),
      pares: [{ casos: ["a", "b"], forca: "media", decisao: "confirmado", nota: null }],
    };
    const abrir = vi.fn();
    render(<Chave c={c} casos={[]} onAbrir={abrir} />);
    expect(screen.getAllByText("citado em mensagem")).toHaveLength(2);
    expect(screen.getByText("confirmado pelo analista: a e b")).toBeTruthy();
    fireEvent.click(screen.getByText("Ver provas"));
    expect(abrir).toHaveBeenCalledWith("cpf:52998224725");
  });

  const detalhe = (decisao: "confirmado" | null): OndeAparece => ({
    aviso: "",
    consultadas: ["cpf:52998224725"],
    casos: ["a", "b"].map((slug) => ({ slug, nome: slug.toUpperCase(), fuso: null, desatualizado: false, atualizado_em: null, chaves: 1 })),
    fora: { sem_autorizacao: [], sem_indice: [], indisponivel: [] },
    pares_mesma_extracao: [],
    chaves: [
      {
        tipo: "cpf",
        chave: "52998224725",
        exibir: "529.982.247-25",
        uso: "cpf:52998224725",
        forca: "media",
        ignorado: false,
        casos: [],
        pares: [{ casos: ["a", "b"], forca: "media", decisao, nota: null }],
      },
    ],
  });
  const abrirDetalhe = (escrita: string[]) =>
    render(
      <Detalhe chave="cpf:52998224725" casos={undefined} sugestoes={false} versao="v" escrita={new Set(escrita)} admin={false} onClose={() => undefined} />,
      { wrapper: Envoltorio },
    );

  it("decide entre dois casos, com nota", async () => {
    vi.spyOn(api, "get").mockResolvedValue(detalhe(null) as never);
    const post = vi.spyOn(api, "post").mockResolvedValue({ ok: true } as never);
    abrirDetalhe(["a", "b"]);
    fireEvent.change(await screen.findByLabelText("Nota sobre A e B"), { target: { value: " mesmo alvo " } });
    fireEvent.click(screen.getByText("Confirmar"));
    await waitFor(() =>
      expect(post).toHaveBeenCalledWith("/entre-casos/decisao", {
        casos: ["a", "b"],
        decisao: "confirmado",
        nota: "mesmo alvo",
        chave: "cpf:52998224725",
      }),
    );
  });

  it("sem escrita nos dois casos não oferece decidir", async () => {
    vi.spyOn(api, "get").mockResolvedValue(detalhe(null) as never);
    abrirDetalhe(["a"]);
    expect(await screen.findByText(/é preciso poder alterar os dois casos/)).toBeTruthy();
    expect(screen.queryByText("Confirmar")).toBeNull();
    expect(screen.queryByText("Ignorar em todos os casos")).toBeNull();
  });
});
