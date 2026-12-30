// @vitest-environment jsdom
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useFiltros } from "@/lib/filtros";
import { definir, voltarPadrao } from "@/lib/preferencias";
import { Envoltorio, resposta } from "@/test/util";
import FilterBar from "./FilterBar";

vi.mock("@/lib/caso", () => ({ useCaso: () => ({ caso: { slug: "teste", nome: "Teste" }, casos: [] }) }));
vi.mock("@/lib/auth", () => ({ useAuth: () => ({ podeEditar: true, admin: false }) }));

function Barra({ modoInicial, itens }: { modoInicial: boolean; itens: boolean }) {
  const { filtros, set, limpar } = useFiltros();
  return (
    <>
      <FilterBar filtros={filtros} set={set} limpar={limpar} modoInicial={modoInicial} irParaItem={itens ? async () => true : undefined} />
      <output data-testid="endereco">{useLocation().search}</output>
    </>
  );
}

let meta: ReturnType<typeof vi.fn>;

async function montar({ url = "/explorar", indice = true, modoInicial = true, itens = false } = {}) {
  meta = vi.fn(() => resposta({ busca_significado: indice, contas: [], tags: [], fontes: [], tipos_item: {}, tipos_conversa: {}, status: {} }));
  vi.stubGlobal(
    "fetch",
    vi.fn(async (alvo: RequestInfo | URL) => {
      const caminho = String(alvo).split("?")[0];
      if (caminho === "/api/meta") return meta();
      return resposta(caminho === "/api/fontes" ? [] : caminho === "/api/caso" ? { config: { categorias: [] } } : {});
    }),
  );
  render(
    <Envoltorio url={url}>
      <Barra modoInicial={modoInicial} itens={itens} />
    </Envoltorio>,
  );
  await waitFor(() => expect(meta).toHaveBeenCalled());
  await act(async () => new Promise((r) => setTimeout(r, 20))); // a resposta do /meta chega à tela
}

const endereco = () => new URLSearchParams(screen.getByTestId("endereco").textContent ?? "");
const caixa = () => document.querySelector<HTMLInputElement>('[data-atalho="busca"]')!;
const digitar = (v: string) => fireEvent.change(caixa(), { target: { value: v } });
const botao = (nome: string) => screen.getByRole("radio", { name: nome });
const marcado = (nome: string) => botao(nome).getAttribute("aria-checked") === "true";
const gravou = (q: string) => waitFor(() => expect(endereco().get("q")).toBe(q));
const dica = () => screen.queryByText(/^Dica: separe as palavras-chave por OU/);

beforeEach(() => localStorage.clear());
afterEach(() => {
  voltarPadrao();
  vi.unstubAllGlobals();
});

describe("modo inicial da busca", () => {
  it("busca nova em caso com índice começa na Híbrida", async () => {
    await montar();
    expect(marcado("Híbrida")).toBe(true);
    digitar("arma");
    expect(marcado("Híbrida")).toBe(true); // durante a espera não pisca
    await gravou("arma");
    expect(endereco().get("modo")).toBe("hibrida");
  });

  it("sem índice, ou com Palavras na preferência, não grava modo", async () => {
    await montar({ indice: false });
    expect(marcado("Palavras")).toBe(true);
    digitar("arma");
    await gravou("arma");
    expect(endereco().has("modo")).toBe(false);
  });

  it("preferência por palavras", async () => {
    definir("listas.busca.modo", "exata");
    await montar();
    digitar("arma");
    await gravou("arma");
    expect(endereco().has("modo")).toBe(false);
  });

  it("link com busca sem modo continua por palavras ao editar", async () => {
    await montar({ url: "/explorar?q=arma" });
    expect(marcado("Palavras")).toBe(true);
    digitar("arma longa");
    await gravou("arma longa");
    expect(endereco().has("modo")).toBe(false);
  });

  it("Palavras clicado com a caixa vazia vale na busca que vem depois", async () => {
    await montar();
    fireEvent.click(botao("Palavras"));
    digitar("arma");
    await gravou("arma");
    expect(endereco().get("modo")).toBe("exata");
  });

  it("modo clicado durante a espera não é desfeito por ela", async () => {
    await montar();
    digitar("arma");
    fireEvent.click(botao("Significado"));
    await gravou("arma");
    expect(endereco().get("modo")).toBe("semantica");
  });

  it("a dica aparece sem OU e some com ele ou fora da Híbrida", async () => {
    await montar();
    expect(dica()).toBeNull();
    digitar("arma");
    expect(dica()).not.toBeNull();
    digitar("arma OU pistola");
    expect(dica()).toBeNull();
    digitar("arma");
    fireEvent.click(botao("Palavras"));
    expect(dica()).toBeNull();
  });

  it("sem modoInicial (Painel e Rede) nada muda", async () => {
    await montar({ modoInicial: false });
    expect(marcado("Palavras")).toBe(true);
    fireEvent.click(botao("Palavras"));
    expect(endereco().has("modo")).toBe(false);
    digitar("arma");
    await gravou("arma");
    expect(endereco().has("modo")).toBe(false);
    expect(dica()).toBeNull();
  });
});

describe("filtro Tipo de imagem", () => {
  async function abrir(tipos: { valor: string; n: number }[]) {
    const facetas = vi.fn(() => resposta({ campos: { tipo_imagem: tipos }, sem_busca: false }));
    vi.stubGlobal(
      "fetch",
      vi.fn(async (alvo: RequestInfo | URL) => {
        const caminho = String(alvo).split("?")[0];
        if (caminho === "/api/audios/facetas") return facetas();
        if (caminho === "/api/meta") return resposta({ contas: [], tags: [], fontes: [], tipos_item: {}, tipos_conversa: {}, status: {}, voz_remetente: {} });
        if (caminho === "/api/audios/na-imagem") return resposta({ categorias: [] });
        return resposta(caminho === "/api/fontes" ? [] : caminho === "/api/caso" ? { config: { categorias: [] } } : {});
      }),
    );
    render(
      <Envoltorio url="/explorar">
        <Barra modoInicial={false} itens={false} />
      </Envoltorio>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Filtros" }));
    await waitFor(() => expect(facetas).toHaveBeenCalled());
    await screen.findByRole("button", { name: /Análise da IA/ }); // no jsdom a seção já vem aberta
    await act(async () => new Promise((r) => setTimeout(r, 20)));
  }

  it("aparece com imagem descrita no caso, só com os tipos que existem, e vai para o endereço", async () => {
    await abrir([{ valor: "captura_de_tela", n: 2 }]);
    expect(screen.queryByText("arte ou meme")).toBeNull();
    fireEvent.click(screen.getByText("captura de tela"));
    await waitFor(() => expect(endereco().get("tipo_imagem")).toBe("captura_de_tela"));
  });

  it("E e ⊘ de um tipo vão para o endereço", async () => {
    await abrir([
      { valor: "captura_de_tela", n: 2 },
      { valor: "comprovante", n: 1 },
    ]);
    fireEvent.click(screen.getByRole("button", { name: "Exigir comprovante" }));
    await waitFor(() => expect(endereco().get("e_tipo_imagem")).toBe("comprovante"));
    fireEvent.click(screen.getByRole("button", { name: "Excluir captura de tela" }));
    await waitFor(() => expect(endereco().get("nao_tipo_imagem")).toBe("captura_de_tela"));
    expect(endereco().get("e_tipo_imagem")).toBe("comprovante");
    expect(endereco().has("tipo_imagem")).toBe(false);
  });

  it("some sem imagem descrita", async () => {
    await abrir([]);
    expect(screen.queryByText("Tipo de imagem")).toBeNull();
  });
});

describe("hash colado na busca", () => {
  const MD5 = "cd".repeat(16);

  it("nas listas de itens vira filtro e sai da caixa", async () => {
    await montar({ itens: true });
    digitar(MD5);
    await waitFor(() => expect(endereco().get("sha256")).toBe(MD5));
    expect(endereco().get("q")).toBeNull();
    expect(caixa().value).toBe("");
  });

  it("entre aspas, ou no Painel e na Rede, continua sendo texto", async () => {
    await montar({ itens: true });
    digitar(`"${MD5}"`);
    await gravou(`"${MD5}"`);
    expect(endereco().get("sha256")).toBeNull();
  });

  it("sem abrir item, o hash é texto buscado", async () => {
    await montar();
    digitar(MD5);
    await gravou(MD5);
    expect(endereco().get("sha256")).toBeNull();
  });
});
