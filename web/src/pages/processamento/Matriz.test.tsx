// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cortarNoMeio } from "@/lib/format";
import { ResumoFontes } from "./fontes";
import { type ColunaMatriz, MatrizFontes } from "./Matriz";

afterEach(cleanup);

// Só os campos que a matriz lê: a fonte 1 tem transcrição e identificadores pendentes, vozes sem itens e rostos
// em dia com erros; a fonte 2 está em dia em tudo.
function fonte(id: number, pendente: boolean) {
  const p = pendente ? 1 : 0;
  return {
    fonte_id: id,
    rotulo: `OFICIO 9 — Google — conta-${id}@exemplo.com`,
    rotulo_curto: `Google · conta-${id}@exemplo.com`,
    rotulo_detalhe: "OFICIO 9 PROTOCOLO 1234567890 · entrega",
    transcricao: { pendentes: 2 * p, elegiveis: 5, com_texto: 3 },
    texto_imagens: { pendentes: 0, elegiveis: 3, com_arquivo: 3, feitos: 3 },
    texto_documentos: { pendentes: 0, elegiveis: 1, com_arquivo: 1, feitos: 1 },
    fala_videos: { pendentes: 0, elegiveis: 0, com_arquivo: 0, feitos: 0 },
    descricao: { pendentes: 0, elegiveis: 0, feitos: 0 },
    classificacao: { pendentes: 0, desatualizados: p, classificaveis: 9, classificados: 9 },
    sintese: { pendentes: 0, desatualizados: 0, conversas: 2, feitos: 2 },
    vozes: { pendentes: 0, com_arquivo: 0, feitos: 0 },
    rostos: { pendentes: 0, erros: p, com_arquivo: 3, feitos: 3 },
    identificadores: { pendentes: 6 * p, com_texto: 6, lidos: 6 - 6 * p, ocorrencias: 0 },
  };
}

const colunas: ColunaMatriz[] = [
  { etapa: "transcricao", n: 1, curto: "Transcrição", titulo: "Transcrição dos áudios" },
  { etapa: "texto_imagens", n: "2a", curto: "OCR", titulo: "Texto das imagens (OCR)" },
  { etapa: "texto_documentos", n: "2b", curto: "PDF", titulo: "Texto dos documentos (PDF)" },
  { etapa: "fala_videos", n: "2c", curto: "Fala vídeos", titulo: "Fala dos vídeos" },
  { etapa: "classificacao", n: 4, curto: "Triagem", titulo: "Classificação" },
  { etapa: "vozes", n: 6, curto: "Vozes", titulo: "Vozes" },
  { etapa: "rostos", n: 7, curto: "Rostos", titulo: "Rostos" },
  { etapa: "identificadores", n: 8, curto: "Identificadores", titulo: "Identificadores citados", semBotao: true },
];

function montar(extra: Partial<React.ComponentProps<typeof MatrizFontes>> = {}) {
  const lancar = vi.fn();
  const escolher = vi.fn();
  render(
    <MemoryRouter>
      <MatrizFontes
        fontes={[fonte(1, true), fonte(2, false)] as never}
        colunas={colunas}
        opcoes={[]}
        escolher={escolher}
        lancar={lancar}
        podeLancar
        ocupado={false}
        naFila={() => undefined}
        celular={false}
        {...extra}
      />
    </MemoryRouter>,
  );
  return { lancar, escolher };
}

describe("MatrizFontes", () => {
  it("uma linha por fonte: ▶ onde falta, ✓ em dia, — sem itens", () => {
    const { lancar } = montar();
    const linhas = screen.getAllByRole("row").slice(1);
    expect(linhas).toHaveLength(2);
    const um = within(linhas[0]);
    // transcrição (2) e triagem (1 desatualizado) com ▶; identificadores só o número (não roda por fonte agora)
    const botoes = um.getAllByRole("button", { name: /^(Transcrever|Classificar)/ });
    expect(botoes.map((b) => b.textContent?.trim())).toEqual(["2", "1"]);
    expect(um.getByText("6")).toBeTruthy();
    expect(um.queryByRole("button", { name: /Ler 6/ })).toBeNull();
    expect(um.getAllByText("—")).toHaveLength(2); // fala dos vídeos e vozes
    fireEvent.click(botoes[0]);
    expect(lancar).toHaveBeenCalledWith("transcricao", 1);
    // a fonte 2 está em dia: nenhum botão de rodar, só ✓ (e o — das vozes)
    const dois = within(linhas[1]);
    expect(dois.getAllByLabelText("em dia")).toHaveLength(6);
    expect(dois.getAllByRole("button")).toHaveLength(1); // o nome, que escolhe a fonte
  });

  it("o nome mostra primeiro o que distingue e o detalhe cortado no meio; clicar escolhe a fonte", () => {
    const { escolher } = montar();
    const nome = screen.getByRole("button", { name: /Google · conta-2@exemplo.com/ });
    expect(within(nome).getByText(cortarNoMeio("OFICIO 9 PROTOCOLO 1234567890 · entrega", 40))).toBeTruthy();
    fireEvent.click(nome);
    expect(escolher).toHaveBeenCalledWith(2);
  });

  it("sem permissão de edição, só os números", () => {
    montar({ podeLancar: false });
    expect(screen.queryByRole("button", { name: /^Transcrever/ })).toBeNull();
    expect(screen.getAllByText("2").length).toBeGreaterThan(0);
  });

  it("no celular, uma lista de fontes que abre as etapas ao tocar", () => {
    const { lancar } = montar({ celular: true });
    expect(screen.queryByRole("table")).toBeNull();
    const fonte1 = screen.getByRole("button", { name: /conta-1@exemplo.com/, expanded: false });
    expect(within(fonte1).getByText("3 etapas")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Transcrever/ })).toBeNull();
    fireEvent.click(fonte1);
    fireEvent.click(screen.getByRole("button", { name: /^Transcrever 2/ }));
    expect(lancar).toHaveBeenCalledWith("transcricao", 1);
  });
});

describe("ResumoFontes", () => {
  it("conta as fontes com pendência e leva à tabela", () => {
    const ver = vi.fn();
    render(<ResumoFontes etapa="transcricao" fontes={[fonte(1, true), fonte(2, false)] as never} verPorFonte={ver} />);
    expect(screen.getByText(/fonte com pendência de 2/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "ver por fonte" }));
    expect(ver).toHaveBeenCalled();
  });
});

describe("cortarNoMeio", () => {
  it("guarda o começo e o fim", () => {
    expect(cortarNoMeio("curto", 10)).toBe("curto");
    expect(cortarNoMeio("PROTOCOLO 1234567890 ABCDEFGH", 15)).toBe("PROTOCO…BCDEFGH");
  });
});
