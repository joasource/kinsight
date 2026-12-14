// @vitest-environment jsdom
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AudioItem } from "@/api/types";
import { voltarPadrao } from "@/lib/preferencias";
import { Envoltorio, fetchFalso } from "@/test/util";
import { MidiaAberta } from "./Midia";

vi.mock("@/lib/auth", () => ({ useAuth: () => ({ podeEditar: true }) }));

const anexo = { id: 7, tipo: "imagem", nome: "IMG-001.jpg", mime: "image/jpeg", tamanho: 2048, url: null, hash_ok: 1, tem_arquivo: true, extracoes: [] };
const item = {
  id: 5,
  item_tipo: "imagem",
  texto: "olha a foto",
  ts_local: "2026-01-01 10:00:00",
  fonte_id: 1,
  conversa_id: 3,
  tags: [],
  tambem_fontes: [],
  anexos: [anexo],
} as unknown as AudioItem;
const detalhe = {
  ...item,
  anexos: [{ ...anexo, sha256: "ab".repeat(32), md5: "cd".repeat(16), caminho: "/sdcard/WhatsApp/Media/IMG-001.jpg", vinculo: "msgstore" }],
  regex: {},
  detalhes: null,
};

afterEach(() => {
  voltarPadrao(["analise.midia.info"]);
  vi.unstubAllGlobals();
});

function montar(itens: AudioItem[] = [item]) {
  fetchFalso({ "/api/audios/5": detalhe });
  render(
    <MidiaAberta
      itens={itens}
      aberta={{ item: 5, k: 0 }}
      total={1}
      termos={[]}
      nomeFonte={() => "Moto G53"}
      temMais={false}
      onMais={vi.fn()}
      onTrocar={vi.fn()}
      onClose={vi.fn()}
    />,
    { wrapper: Envoltorio },
  );
}

describe("informações da mídia aberta", () => {
  it("botão abre o painel com hashes, caminho e vínculo do anexo; i fecha", async () => {
    montar();
    expect(screen.queryByLabelText("Informações da mídia")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /Informações/ }));
    expect(await screen.findByText("ab".repeat(32))).toBeTruthy();
    expect(screen.getByText("/sdcard/WhatsApp/Media/IMG-001.jpg")).toBeTruthy();
    expect(screen.getByText(/msgstore\.db/)).toBeTruthy();
    expect(screen.getByText("confere com o arquivo")).toBeTruthy();
    expect(screen.getByText("olha a foto")).toBeTruthy();
    expect(screen.getByText("Moto G53")).toBeTruthy();
    fireEvent.keyDown(window, { key: "i" });
    expect(screen.queryByLabelText("Informações da mídia")).toBeNull();
  });

  it("o HEIC do iPhone/iCloud abre pela cópia JPEG que o servidor gera; o original segue no botão Original", () => {
    const heic = { ...item, anexos: [{ ...anexo, nome: "IMG_0001.HEIC", mime: "image/heic" }] } as unknown as AudioItem;
    montar([heic]);
    expect(screen.getByRole("img").getAttribute("src")).toContain("/api/anexos/7/imagem");
    expect(screen.getByRole("link", { name: /Original/ }).getAttribute("href")).toContain("/api/anexos/7/arquivo");
  });

  it("a foto comum abre pelo próprio arquivo", () => {
    montar();
    expect(screen.getByRole("img").getAttribute("src")).toContain("/api/anexos/7/arquivo");
  });
});
