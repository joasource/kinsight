// @vitest-environment jsdom
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AudioItem } from "@/api/types";
import { voltarPadrao } from "@/lib/preferencias";
import { Envoltorio, fetchFalso } from "@/test/util";
import { MidiaAberta } from "./Midia";

vi.mock("@/lib/auth", () => ({ useAuth: () => ({ podeEditar: true }) }));

const anexo = (id: number, tipo: string, nome: string, mime: string, extra = {}) => ({
  id,
  tipo,
  nome,
  mime,
  tamanho: 4096,
  url: null,
  hash_ok: 1,
  tem_arquivo: true,
  extracoes: [],
  ...extra,
});
const arquivo = (id: number, anexos: unknown[], app = "google_drive") =>
  ({
    id,
    app,
    item_tipo: "documento",
    ts_local: "2025-03-02 10:00:00",
    fonte_id: 1,
    conversa_id: 9,
    conversa_nome: "Drive (raiz)",
    tags: [],
    tambem_fontes: [],
    anexos,
  }) as unknown as AudioItem;

const DOCX = anexo(10, "documento", "Contrato.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document");
const PDF = anexo(11, "documento", "Planta.pdf", "application/pdf");
const FOTO = anexo(12, "imagem", "obra.jpg", "image/jpeg");
const ITENS = [arquivo(1, [DOCX]), arquivo(2, [FOTO]), arquivo(3, [PDF]), arquivo(4, [])];
const TEXTO = {
  id: 5,
  tipo: "documento",
  status: "ok",
  texto: "Cláusula primeira: do objeto",
  versao: "docx:1",
  atualizado_em: "2025-03-02T10:00:00Z",
  dados: {},
};
const detalhe = (id: number) => ({
  ...ITENS[id - 1],
  anexos: id === 1 ? [{ ...DOCX, extracoes: [TEXTO] }] : ITENS[id - 1].anexos,
  regex: {},
  detalhes: null,
});

afterEach(() => {
  voltarPadrao(["analise.midia.info"]);
  vi.unstubAllGlobals();
});

function montar(aberto: number, onTrocar = vi.fn()) {
  fetchFalso({ "/api/audios/1": detalhe(1), "/api/audios/2": detalhe(2), "/api/audios/3": detalhe(3), "/api/audios/4": detalhe(4) });
  render(
    <MidiaAberta
      arquivo
      itens={ITENS}
      aberta={{ item: aberto, k: 0 }}
      total={4}
      termos={[]}
      nomeFonte={() => "Google Drive"}
      temMais={false}
      onMais={vi.fn()}
      onTrocar={onTrocar}
      onClose={vi.fn()}
    />,
    { wrapper: Envoltorio },
  );
  return onTrocar;
}

describe("visualizador no modo arquivo (página Arquivos)", () => {
  it("DOCX abre aqui: nome, texto extraído e o original numa aba nova; nada de painel de áudio nem de conversa", async () => {
    montar(1);
    expect(await screen.findByText(/Cláusula primeira/)).toBeTruthy();
    expect(screen.getAllByText("Contrato.docx").length).toBeGreaterThan(0);
    expect(screen.getByRole("link", { name: /Abrir o arquivo numa aba nova/ }).getAttribute("href")).toContain("/api/anexos/10/arquivo");
    expect(screen.queryByText(/Arquivo de áudio não localizado/)).toBeNull();
    expect(screen.queryByText(/Sem transcrição/)).toBeNull();
    expect(screen.queryByText(/Contexto na conversa/)).toBeNull();
  });

  it("PDF mostra a primeira página (capa) e a imagem abre como imagem", () => {
    montar(3);
    expect(document.querySelector('img[src*="/api/anexos/11/capa"]')).toBeTruthy();
  });

  it("foto do Drive abre como imagem, com o original no botão", () => {
    montar(2);
    expect(screen.getByRole("img").getAttribute("src")).toContain("/api/anexos/12/arquivo");
  });

  it("registro sem arquivo no caso avisa e não oferece o original", () => {
    montar(4);
    expect(screen.getByText(/O arquivo não está no caso/)).toBeTruthy();
    expect(screen.queryByRole("link", { name: /Original/ })).toBeNull();
  });

  it("as setas passam de arquivo em arquivo, inclusive do documento para a imagem", () => {
    const onTrocar = montar(1);
    fireEvent.click(screen.getByRole("button", { name: "Próxima" }));
    expect(onTrocar).toHaveBeenCalledWith({ item: 2, k: 0 });
    expect(screen.getByRole("button", { name: "Anterior" }).hasAttribute("disabled")).toBe(true);
    fireEvent.keyDown(window, { key: "ArrowRight" });
    expect(onTrocar).toHaveBeenCalledTimes(2);
  });
});
