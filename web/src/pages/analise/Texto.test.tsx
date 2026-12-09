// @vitest-environment jsdom
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { AudioDetalhe } from "@/api/types";
import { marcasTermos } from "@/lib/format";
import { achatar } from "./Metadados";
import { marcasIdentificadores, ocorrenciasDe, PainelTexto, secoesTexto } from "./Texto";

const extracao = (p: object) => ({ id: 1, anexo_id: 9, tipo: "ocr", versao: "tesseract:5", em_uso: true, texto: "", ...p });
const item = (p: Partial<AudioDetalhe>) => ({ id: 7, transcricao: null, texto: null, transcricao_versao: null, anexos: [], ...p }) as unknown as AudioDetalhe;

describe("marcas dos termos", () => {
  it("sem acento nem caixa, em ordem e sem sobreposição", () => {
    expect(marcasTermos("Ação na AÇÃO", ["acao"])).toEqual([
      [0, 4],
      [8, 12],
    ]);
    expect(marcasTermos("entregar", ["entrega", "ent"])).toEqual([[0, 7]]);
  });
});

describe("seções do texto e ocorrências", () => {
  const d = item({
    texto: "o dinheiro chegou",
    anexos: [
      {
        id: 9,
        tipo: "imagem",
        nome: "foto.jpg",
        extracoes: [
          extracao({ id: 1, texto: "recibo de dinheiro" }),
          extracao({ id: 2, texto: "dinheiro antigo", em_uso: false }),
          extracao({ id: 3, tipo: "descricao", versao: "ollama:gemma", texto: "dinheiro na mesa" }),
        ],
      },
    ] as unknown as AudioDetalhe["anexos"],
  });
  it("mensagem e texto lido dos anexos, só a versão em uso e sem a descrição da IA", () => {
    expect(secoesTexto(d).map((s) => [s.titulo, s.texto])).toEqual([
      ["Mensagem", "o dinheiro chegou"],
      ["Texto na imagem", "recibo de dinheiro"],
    ]);
  });
  it("numera as ocorrências em todas as seções, na ordem do texto", () => {
    const o = ocorrenciasDe(secoesTexto(d), ["dinheiro"]);
    expect(o.map((x) => [x.n, x.secao.titulo, x.inicio])).toEqual([
      [0, "Mensagem", 2],
      [1, "Texto na imagem", 10],
    ]);
  });
  it("F3 na aba Texto: a ocorrência N da lista é a marca N do texto; as setas dão a volta", () => {
    Element.prototype.scrollIntoView = vi.fn();
    const onAtual = vi.fn();
    const { container } = render(<PainelTexto detalhe={d} termos={["dinheiro"]} atual={1} onAtual={onAtual} />);
    expect(screen.getByText(/de 2/)).toBeTruthy();
    const marcas = container.querySelectorAll("mark[data-ocorrencia]");
    expect([...marcas].map((m) => m.closest("section")?.textContent?.includes("recibo"))).toEqual([false, true]);
    expect(marcas[1].className).toContain("outline");
    fireEvent.click(screen.getByTitle(/Próxima/));
    expect(onAtual).toHaveBeenLastCalledWith(0);
    fireEvent.click(marcas[0]);
    expect(onAtual).toHaveBeenLastCalledWith(0);
  });
});

describe("identificadores citados na aba Texto", () => {
  const ident = (p: object) => ({
    tipo: "telefone",
    valor: "(27) 98111-2222",
    valor_norm: "552781112222",
    exibir: "+55 (27) 98111-2222",
    campo: "texto",
    inicio: 9,
    fim: 24,
    itens: 3,
    conversas: 2,
    fontes: 2,
    decisao: null,
    ligacoes: [{ tipo: "conta", rotulo: "Conta do Celular B", fonte_id: 2, conversa_id: null, entidade_id: null }],
    ...p,
  });
  const d = item({
    texto: "chama no (27) 98111-2222 hoje",
    anexos: [
      { id: 9, tipo: "imagem", nome: "pix.jpg", extracoes: [extracao({ id: 4, texto: "CPF 529.982.247-25 e de novo 529.982.247-25" })] },
    ] as unknown as AudioDetalhe["anexos"],
  });
  const ids = [
    ident({}),
    ident({ tipo: "cpf", valor: "529.982.247-25", valor_norm: "52998224725", exibir: "529.982.247-25", campo: "midia", inicio: 999, fim: 1013 }),
  ];

  it("mensagem pela posição gravada; mídia procurando o valor escrito em cada extração", () => {
    const m = marcasIdentificadores(secoesTexto(d), ids as never);
    expect(m.get("texto")?.map((x) => [x.inicio, x.fim])).toEqual([[9, 24]]);
    expect(m.get("extracao-4")?.map((x) => x.inicio)).toEqual([4, 29]);
  });
  it("posição que não bate com o texto (mudou e não foi lido de novo): procura o valor", () => {
    const m = marcasIdentificadores(secoesTexto(d), [ident({ inicio: 0, fim: 15 })] as never);
    expect(m.get("texto")?.map((x) => x.inicio)).toEqual([9]);
  });
  it("sublinha, cruza com o termo da busca e o clique filtra a tabela", () => {
    Element.prototype.scrollIntoView = vi.fn();
    const onIdentificador = vi.fn();
    const onAtual = vi.fn();
    const { container } = render(
      <PainelTexto detalhe={d} termos={["98111"]} atual={0} onAtual={onAtual} identificadores={ids as never} onIdentificador={onIdentificador} />,
    );
    expect(screen.getByText(/2 identificadores citados/)).toBeTruthy();
    const tel = container.querySelectorAll('[data-identificador="telefone:552781112222"]');
    expect([...tel].map((e) => e.textContent).join("")).toBe("(27) 98111-2222");
    expect(container.querySelector("mark[data-ocorrencia]")?.textContent).toBe("98111");
    expect(tel[0].getAttribute("title")).toContain("2 aparelhos");
    expect(container.querySelectorAll('[data-identificador="cpf:52998224725"]').length).toBe(2);
    fireEvent.click(tel[1]);
    expect(onIdentificador).toHaveBeenCalledWith("telefone:552781112222");
    expect(onAtual).not.toHaveBeenCalled();
    expect(container.querySelector("section")?.textContent).toContain("chama no (27) 98111-2222 hoje");
  });
});

describe("metadados: detalhes do decodificador", () => {
  it("achata o JSON em caminho = valor", () => {
    expect(achatar({ origem: [{ arquivo: "msgstore.db", offset: 12 }], vazio: null })).toEqual([
      ["origem[0].arquivo", "msgstore.db", true],
      ["origem[0].offset", "12", true],
      ["vazio", null, true],
    ]);
    expect(achatar(null)).toEqual([]);
  });
});
