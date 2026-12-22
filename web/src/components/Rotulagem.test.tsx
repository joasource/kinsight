// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import type { ParaRotular } from "@/api/types";
import { Envoltorio, fetchFalso } from "@/test/util";
import Rotulagem from "./Rotulagem";

// jsdom não implementa scrollIntoView
Element.prototype.scrollIntoView = vi.fn();

const ITEM: ParaRotular = {
  amostra_id: 1,
  ordem: 1,
  total: 10,
  rotulados: 0,
  rotulo: { relevancia: null, incerto: false, nota: null },
  conversa: {
    id: 42,
    app: "whatsapp",
    conversa_rotulo: "Grupo Teste",
    conversa_nome: null,
    conversa_telefone: null,
    conversa_tipo: "grupo",
    jid: "123@g.us",
  },
  antes: [
    {
      id: 10,
      tipo: "imagem",
      ts: "2024-05-01 09:50:00",
      duracao: null,
      de: "Fulano",
      de_titular: false,
      encaminhada: false,
      apagada: false,
      status_msg: null,
      ligacao: null,
      resposta_id: null,
      citado: null,
      texto: "foto antiga",
      partes: [
        { rotulo: "legenda", texto: "olha essa foto" },
        { rotulo: "texto na imagem (OCR)", texto: "COMPROVANTE R$ 500" },
      ],
      descricao: "Uma foto de recibo.",
      duvidosa: false,
      tem_arquivo: true,
      anexos: [{ id: 77, tipo: "imagem", mime: "image/jpeg", nome: "recibo.jpg", tamanho: 2048, url: null, tem_arquivo: true }],
    },
  ],
  item: {
    id: 11,
    tipo: "texto",
    ts: "2024-05-02 10:00:00",
    duracao: null,
    de: "Titular",
    de_titular: true,
    encaminhada: false,
    apagada: false,
    status_msg: null,
    ligacao: null,
    resposta_id: 10,
    citado: { id: 10, tipo: "imagem", de: "Fulano", texto: "olha essa foto" },
    texto: "confirma o pagamento?",
    partes: [{ rotulo: null, texto: "confirma o pagamento?" }],
    descricao: "",
    duvidosa: false,
    tem_arquivo: false,
    anexos: [],
  },
  depois: [
    {
      id: 12,
      tipo: "ligacao",
      ts: "2024-05-02 10:05:00",
      duracao: null,
      de: "Fulano",
      de_titular: false,
      encaminhada: false,
      apagada: false,
      status_msg: null,
      ligacao: { direcao: "Incoming", situacao: "Missed", duracao: "00:00:00" },
      resposta_id: null,
      citado: null,
      texto: "",
      partes: [],
      descricao: "",
      duvidosa: false,
      tem_arquivo: false,
      anexos: [],
    },
  ],
  tem_mais_antes: true,
  tem_mais_depois: true,
};

function montar(onSair = vi.fn()) {
  return render(
    <Envoltorio>
      <ToastProvider>
        <Rotulagem amostraId={1} podeEditar onSair={onSair} />
      </ToastProvider>
    </Envoltorio>,
  );
}

describe("Rotulagem", () => {
  it("renderiza balões, separadores de dia, citação, ligação e links para Conversa e Leitor em nova aba", async () => {
    fetchFalso({
      "/api/calibracao/amostras/1/item": ITEM,
    });
    montar();
    await screen.findByText("confirma o pagamento?");

    expect(screen.getByText(/quarta-feira, 01\/05\/2024/)).toBeTruthy();
    expect(screen.getByText(/quinta-feira, 02\/05\/2024/)).toBeTruthy();
    expect(screen.getByText(/Ligação recebida \(perdida\)/)).toBeTruthy();
    expect(screen.getByText("Item a rotular")).toBeTruthy();

    const linkConversa = screen.getByRole("link", { name: /Conversa/i });
    expect(linkConversa.getAttribute("href")).toBe("/conversas/42?audio=11");
    expect(linkConversa.getAttribute("target")).toBe("_blank");

    const linkLeitor = screen.getByRole("link", { name: /Leitor/i });
    expect(linkLeitor.getAttribute("href")).toContain("/leitor/42?");
    expect(linkLeitor.getAttribute("href")).toContain("item=11");
    expect(linkLeitor.getAttribute("href")).toContain("cega=1");
    expect(linkLeitor.getAttribute("target")).toBe("_blank");
  });

  it("mantém texto extraído dos vizinhos recolhido até clicar e abre lightbox sem fechar a rotulagem com Esc", async () => {
    const onSair = vi.fn();
    fetchFalso({
      "/api/calibracao/amostras/1/item": ITEM,
    });
    montar(onSair);
    await screen.findByText("confirma o pagamento?");

    expect(screen.queryByText("COMPROVANTE R$ 500")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Ver texto extraído" }));
    expect(screen.getByText("COMPROVANTE R$ 500")).toBeTruthy();

    fireEvent.click(screen.getByTitle(/recibo\.jpg/i));
    await screen.findByText("1 de 1");
    fireEvent.keyDown(window, { key: "Escape" });
    await waitFor(() => expect(screen.queryByText("1 de 1")).toBeNull());
    expect(onSair).not.toHaveBeenCalled();
  });

  it("carrega mais mensagens anteriores e seguintes quando há mais contexto", async () => {
    fetchFalso({
      "/api/calibracao/amostras/1/item": ITEM,
      "/api/calibracao/itens/11/vizinhos": {
        antes: [
          {
            ...ITEM.item,
            id: 9,
            texto: "mensagem bem antiga",
            partes: [{ rotulo: null, texto: "mensagem bem antiga" }],
            citado: null,
            resposta_id: null,
          },
          ...ITEM.antes,
        ],
        depois: ITEM.depois,
        tem_mais_antes: false,
        tem_mais_depois: true,
      },
    });
    montar();
    await screen.findByText("confirma o pagamento?");
    fireEvent.click(screen.getByRole("button", { name: /Carregar mensagens anteriores/i }));
    await screen.findByText("mensagem bem antiga");
    expect(screen.queryByRole("button", { name: /Carregar mensagens anteriores/i })).toBeNull();
  });
});
