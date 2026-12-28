// @vitest-environment jsdom
import { fireEvent, render, screen, within } from "@testing-library/react";
import { useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Cruzamento as TCruzamento, FonteCruzada, NumeroCruzado, ParFontes } from "@/api/types";
import { Envoltorio, resposta } from "@/test/util";
import Cruzamento from "../Cruzamento";

// O dockview não mede nada no jsdom: a mesa é trocada por uma que mostra o painel ativo de cada grupo, com as abas
// como botões. A montagem real fica com os testes de navegador.
vi.mock("@/pages/analise/Doca", async () => {
  const { useMemo, useState } = await import("react");
  type Grupos = Record<string, readonly string[]>;
  const mesa: { grupos: Grupos; mostrar: (id: string) => void; visiveis: Set<string> } = { grupos: {}, mostrar: () => undefined, visiveis: new Set() };
  return {
    useEstadoMesa: (_titulo: unknown, grupos: Grupos) => {
      const [ativos, setAtivos] = useState(() => Object.values(grupos).map((g) => g[0]));
      const visiveis = useMemo(() => new Set(ativos), [ativos]);
      const api = useMemo(() => ({ hasMaximizedGroup: () => false, getPanel: () => ({ group: { api: { isVisible: true } } }) }), []);
      const mostrar = (id: string) => setAtivos((a) => Object.values(grupos).map((g, i) => (g.includes(id) ? id : a[i])));
      Object.assign(mesa, { grupos, mostrar, visiveis });
      return { api, visiveis, minimizados: [], mostrar, restaurar: () => null, desfazer: () => undefined, aoPronto: () => undefined };
    },
    Mesa: ({
      conteudo,
    }: {
      conteudo: { info: (id: string) => { rotulo: React.ReactNode; filtrando?: boolean }; conteudo: (id: string) => React.ReactNode };
    }) => (
      <>
        {Object.entries(mesa.grupos).map(([grupo, ids]) => (
          <div key={grupo}>
            {ids.map((id) => (
              <button key={id} type="button" data-aba={id} data-filtrando={conteudo.info(id).filtrando || undefined} onClick={() => mesa.mostrar(id)}>
                {conteudo.info(id).rotulo}
              </button>
            ))}
            {ids
              .filter((id) => mesa.visiveis.has(id))
              .map((id) => (
                <div key={id} data-painel={id}>
                  {conteudo.conteudo(id)}
                </div>
              ))}
          </div>
        ))}
      </>
    ),
    Minimizados: () => null,
  };
});

const aba = (id: string) => document.querySelector<HTMLButtonElement>(`[data-aba="${id}"]`)!;
const painel = (id: string) => document.querySelector<HTMLElement>(`[data-painel="${id}"]`)!;
const linhas = (id: string) => [...painel(id).querySelectorAll<HTMLElement>("tbody tr")];

const fonte = (id: number): FonteCruzada => ({
  id,
  tipo: "ufdr",
  rotulo: `Celular ${id}`,
  itens: 10,
  modelo: null,
  aparelho: null,
  imei: `11${id}`,
  titulares: [],
});
const numero = (i: number, fontes: number[]): NumeroCruzado => ({
  numero: `${i}`.padStart(8, "0"),
  telefone: `+55 0000-${i}`,
  rotulo: null,
  por_fonte: Object.fromEntries(fontes.map((f) => [f, { nomes: [`Contato ${i}`], conversas: [i * 10 + f], grupos: 0, itens: i, contato: true }])),
  conversas: fontes.map((f) => i * 10 + f),
  fontes_com_conversa: fontes.length,
  itens: i,
});
const lado = (id: number, f: number, falta: number) => ({
  id,
  jid: "1@g.us",
  tipo: "grupo" as const,
  nome: null,
  conta: "1",
  conta_nome: `Conta ${f}`,
  conta_telefone: null,
  itens: 5,
  de: "2024-03-01 10:00:00",
  ate: "2024-03-09 10:00:00",
  apagadas: 0,
  so_neste: falta,
  so_no_periodo: falta,
  fontes: [f],
});
const par = (a: number, b: number, extra: Partial<ParFontes> = {}): ParFontes => ({
  a,
  b,
  numeros: 0,
  numeros_com_conversa: 0,
  grupos: 0,
  entre: 0,
  arquivos: 0,
  ...extra,
});
const DADOS: TCruzamento = {
  varias: true,
  fontes: [fonte(1), fonte(2), fonte(3)],
  grupos: [
    { dialogo_id: 1, comuns: 4, nome: "Grupo da obra", jid: "1@g.us", fontes: [1, 2], lados: [lado(1, 1, 3), lado(2, 2, 0)] },
    { dialogo_id: 2, comuns: 9, nome: "Grupo do frete", jid: "2@g.us", fontes: [2, 3], lados: [lado(3, 2, 0), lado(4, 3, 0)] },
  ],
  entre_aparelhos: [],
  numeros: [numero(1, [1, 2]), numero(2, [1, 2, 3]), numero(3, [2, 3])],
  numeros_total: 3,
  arquivos: [],
  arquivos_total: 0,
  pares: [par(1, 2, { numeros: 2, numeros_com_conversa: 2 }), par(1, 3), par(2, 3)],
  duplicatas: { msg_uid: 7 },
};

let url = "";
function Url() {
  url = useLocation().search;
  return null;
}
function montar(c: TCruzamento = DADOS, inicial = "/cruzamento") {
  const pedidos: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (u: string | URL | Request) => {
      pedidos.push(String(u));
      return resposta(String(u).includes("fora-do-padrao") ? { unidade: "fonte", unidades: 3, pico: [], silencio: [], apagadas: [] } : c);
    }),
  );
  render(
    <Envoltorio url={inicial}>
      <Cruzamento />
      <Url />
    </Envoltorio>,
  );
  return pedidos;
}

afterEach(() => vi.unstubAllGlobals());

describe("mesa do cruzamento de fontes", () => {
  it("abre nos números, com a contagem nas abas, e consulta os momentos só com a aba à vista", async () => {
    const pedidos = montar();
    await screen.findByLabelText("Buscar nome ou telefone");
    expect(aba("numeros")).toHaveTextContent("Números em comum3");
    expect(aba("grupos")).toHaveTextContent("Grupos em comum2");
    expect(linhas("numeros")).toHaveLength(3);
    expect(screen.getByRole("status")).toHaveTextContent("3 fontes");
    expect(screen.getByText("7 mensagens repetidas não contam duas vezes")).toBeInTheDocument();
    expect(pedidos).toHaveLength(1);
    fireEvent.click(aba("momentos"));
    expect(await screen.findByText("Nada fora do padrão deste tipo")).toBeInTheDocument();
    expect(url).toBe("?ver=momentos");
    expect(pedidos).toHaveLength(2);
  });

  it("marca fontes: filtra as listas e as colunas, pinta a aba e Limpar desfaz", async () => {
    montar();
    await screen.findByLabelText("Buscar nome ou telefone");
    fireEvent.click(within(painel("fontes")).getByRole("button", { name: /Celular 1/ }));
    fireEvent.click(within(painel("fontes")).getByRole("button", { name: /Celular 2/ }));
    expect(url).toBe("?fontes=1%2C2");
    expect(screen.getByRole("status")).toHaveTextContent("Mostrando só o que há em comum entre Celular 1 e Celular 2");
    expect(aba("fontes")).toHaveAttribute("data-filtrando");
    expect(linhas("numeros")).toHaveLength(2);
    expect(within(painel("numeros")).getAllByRole("columnheader")).toHaveLength(5); // contagem, número, duas fontes, itens
    fireEvent.click(screen.getByRole("button", { name: "Limpar filtro" }));
    expect(linhas("numeros")).toHaveLength(3);
    expect(url).toBe("");
  });

  it("com uma fonte só marcada, ela vem primeiro e as outras continuam nas colunas", async () => {
    montar(DADOS, "/cruzamento?fontes=3");
    await screen.findByLabelText("Buscar nome ou telefone");
    expect(linhas("numeros")).toHaveLength(2);
    const colunas = within(painel("numeros")).getAllByRole("columnheader");
    expect(colunas.map((c) => c.textContent)).toEqual(["2", "Número", "Celular 3", "Celular 1", "Celular 2", "Itens"]);
  });

  it("a busca traz os números à vista e o filtro leva à visão dele", async () => {
    montar(DADOS, "/cruzamento?ver=grupos");
    await screen.findByLabelText("Buscar nome ou telefone");
    fireEvent.change(screen.getByLabelText("Buscar nome ou telefone"), { target: { value: "Contato 2" } });
    expect(linhas("numeros")).toHaveLength(1);
    expect(aba("numeros")).toHaveTextContent("Números em comum1");
    fireEvent.click(within(painel("filtros")).getByRole("button", { name: /Falta no período comum/ }));
    expect(linhas("grupos")).toHaveLength(1);
    expect(aba("filtros")).toHaveAttribute("data-filtrando");
    expect(screen.getByRole("button", { name: "Limpar filtros (2)" })).toBeInTheDocument();
  });

  it("ordena pela coluna e a linha escolhida abre o detalhe, que fica ao sair do filtro", async () => {
    montar();
    await screen.findByLabelText("Buscar nome ou telefone");
    expect(painel("detalhe")).toHaveTextContent("Escolha uma linha para ver o detalhe");
    const itens = () => within(painel("numeros")).getByRole("columnheader", { name: "Itens" });
    fireEvent.click(within(itens()).getByRole("button"));
    expect(itens()).toHaveAttribute("aria-sort", "descending");
    expect(linhas("numeros")[0]).toHaveTextContent("Contato 3");
    fireEvent.click(linhas("numeros")[0]);
    expect(url).toContain("sel=n%3A00000003");
    const d = painel("detalhe");
    expect(within(d).getByRole("group", { name: "Celular 2" })).toHaveTextContent("na agenda");
    expect(within(d).getAllByRole("link", { name: "abrir conversa" })).toHaveLength(2);
    fireEvent.change(screen.getByLabelText("Buscar nome ou telefone"), { target: { value: "Contato 1" } });
    expect(painel("detalhe")).toHaveTextContent("+55 0000-3");
    fireEvent.click(aba("grupos"));
    expect(painel("detalhe")).toHaveTextContent("+55 0000-3");
    fireEvent.click(linhas("grupos")[0]);
    expect(painel("detalhe")).toHaveTextContent("Falta no outro, no período comum");
    fireEvent.click(within(painel("detalhe")).getByRole("button", { name: "Fechar o detalhe" }));
    expect(url).not.toContain("sel=");
  });

  it("par cujos itens ficaram fora do corte não vira nada em comum, e três marcas não têm total", async () => {
    montar({ ...DADOS, numeros_total: 9, pares: [par(1, 2), par(1, 3, { numeros: 4 }), par(2, 3)], numeros: [numero(1, [1, 2])] }, "/cruzamento?fontes=1,3");
    expect(await screen.findByText(/Este par tem 4, mas nenhum está entre os mais relevantes do caso/)).toBeInTheDocument();
    fireEvent.click(within(painel("fontes")).getByRole("button", { name: /Celular 2/ }));
    expect(screen.getByText(/Nada em comum entre os mais relevantes do caso, que a página recebe/)).toBeInTheDocument();
  });

  it("com duas fontes elas só informam, o mapa não aparece e a marca do link não vale", async () => {
    montar({ ...DADOS, fontes: [fonte(1), fonte(2)], pares: undefined }, "/cruzamento?ver=mapa&fontes=1");
    expect(await screen.findByText("O mapa aparece com três aparelhos ou mais")).toBeInTheDocument();
    expect(within(painel("fontes")).queryByRole("button")).toBeNull();
    expect(screen.getByRole("status")).toHaveTextContent("2 fontes");
  });

  it("com uma fonte só, fica o desenho de sempre", async () => {
    montar({ fontes: [fonte(1)], varias: false });
    expect(await screen.findByText("Uma fonte só")).toBeInTheDocument();
    expect(aba("numeros")).toBeNull();
  });
});
