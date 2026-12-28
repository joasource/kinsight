// @vitest-environment jsdom
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Anexo, AudioDetalhe, Extracao } from "@/api/types";
import { ToastProvider } from "@/components/ui";
import { PainelIa } from "@/pages/analise/PainelIa";
import { Envoltorio, fetchFalso } from "@/test/util";
import { ExtracoesAnexo, TextoExtraido } from "./TextoMidia";

// O tipo de imagem dado pela IA de visão: chip no balão e na aba IA, linha na gaveta.
vi.mock("@/lib/auth", () => ({ useAuth: () => ({ podeEditar: true, admin: false }) }));
afterEach(() => vi.unstubAllGlobals());

const TITULO = "Tipo de imagem: sugestão da IA, confira com a imagem";
const extracao = (p: Partial<Extracao>) =>
  ({
    id: 1,
    anexo_id: 9,
    tipo: "descricao",
    versao: "ollama:visao",
    status: "ok",
    texto: "Tela de um aplicativo.",
    em_uso: true,
    criado_em: "2024-05-06T10:00:00Z",
    dados: { tipo_imagem: "captura_de_tela", itens: [] },
    ...p,
  }) as unknown as Extracao;
const anexo = (e: Extracao) => ({ id: 9, tipo: "imagem", nome: "a.jpg", extracoes: [e] }) as unknown as Anexo;
/** Corrigido pelo analista: o servidor manda só o tipo, vindo da versão do modelo. */
const corrigida = extracao({ id: 2, versao: "analista", texto: "Tela de um banco.", dados: { tipo_imagem: "captura_de_tela", do_modelo: true } as never });

const montar = (no: React.ReactNode) =>
  render(
    <Envoltorio>
      <ToastProvider>{no}</ToastProvider>
    </Envoltorio>,
  );

describe("tipo de imagem", () => {
  it("vira chip no balão, com ou sem itens e com o texto corrigido", () => {
    const comItens = extracao({ dados: { tipo_imagem: "foto", itens: [{ categoria: "arma", detalhe: "pistola" }] } as never });
    for (const [e, rotulo] of [
      [extracao({}), "captura de tela"],
      [comItens, "foto"],
      [corrigida, "captura de tela"],
    ] as const) {
      const { unmount } = montar(<TextoExtraido n={anexo(e)} />);
      expect(screen.getByTitle(TITULO).textContent).toBe(rotulo);
      unmount();
    }
  });

  it("comprovante que é captura de tela leva as duas etiquetas, no balão, na aba IA e na gaveta", async () => {
    const dois = extracao({ dados: { tipo_imagem: "comprovante", captura_de_tela: true, itens: [] } as never });
    const rotulos = () => screen.getAllByTitle(TITULO).map((c) => c.textContent);
    for (const no of [<TextoExtraido n={anexo(dois)} />, <PainelIa detalhe={{ id: 1, anexos: [anexo(dois)] } as unknown as AudioDetalhe} />]) {
      const { unmount } = montar(no);
      expect(rotulos()).toEqual(["comprovante", "captura de tela"]);
      unmount();
    }
    fetchFalso({ "/api/anexos/9/extracoes": { extracoes: [dois] } });
    montar(<ExtracoesAnexo n={anexo(dois)} audioId={1} />);
    expect(await screen.findByText("Tipo de imagem (sugestão da IA): comprovante · captura de tela")).toBeTruthy();
  });

  it("não repete quando o tipo já é captura de tela", () => {
    montar(<TextoExtraido n={anexo(extracao({ dados: { tipo_imagem: "captura_de_tela", captura_de_tela: true, itens: [] } as never }))} />);
    expect(screen.getAllByTitle(TITULO)).toHaveLength(1);
  });

  it("sem o tipo, não há chip", () => {
    montar(<TextoExtraido n={anexo(extracao({ dados: { itens: [] } as never }))} />);
    expect(screen.queryByTitle(TITULO)).toBeNull();
  });

  it("aparece na aba IA", () => {
    for (const e of [extracao({}), corrigida]) {
      const { unmount } = montar(<PainelIa detalhe={{ id: 1, anexos: [anexo(e)] } as unknown as AudioDetalhe} />);
      expect(screen.getByTitle(TITULO).textContent).toBe("captura de tela");
      unmount();
    }
  });

  it("na gaveta, vem da versão do modelo mesmo com o texto corrigido", async () => {
    fetchFalso({ "/api/anexos/9/extracoes": { extracoes: [corrigida, extracao({ em_uso: false })] } });
    montar(<ExtracoesAnexo n={anexo(corrigida)} audioId={1} />);
    expect(await screen.findByText("Tipo de imagem (sugestão da IA): captura de tela")).toBeTruthy();
  });
});
