// @vitest-environment jsdom
import { render, screen } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { describe, expect, it } from "vitest";
import type { AudioItem } from "@/api/types";
import { NaConversa } from "@/pages/analise/NaConversa";
import { acervosDoCaso, ehItemDeAcervo, urlDoAcervo, useRedirecionarAcervo } from "./acervos";

describe("acervos", () => {
  it("leva a conversa de acervo para a Análise filtrada, no item quando há", () => {
    expect(urlDoAcervo("notas", 12)).toBe("/analise?conteudo=notas&conversas=12");
    expect(urlDoAcervo("arquivos", "7", 345)).toBe("/analise?conteudo=arquivos&conversas=7&audio=345");
  });

  it("diz quais apps são acervo (o backup do WhatsApp e o e-mail não)", () => {
    expect(ehItemDeAcervo("google_drive")).toBe(true);
    expect(ehItemDeAcervo("icloud_backup")).toBe(true);
    expect(ehItemDeAcervo("whatsapp")).toBe(false);
    expect(ehItemDeAcervo("email")).toBe(false);
    expect(ehItemDeAcervo(null)).toBe(false);
  });

  it("lista só os acervos que existem, na ordem da interface", () => {
    const a = acervosDoCaso({ conversa: 90, notas: 3, arquivos: 40, email: 5, fotos: 0 });
    expect(a.map((x) => [x.chave, x.n, x.url])).toEqual([
      ["arquivos", 40, "/analise?conteudo=arquivos"],
      ["notas", 3, "/analise?conteudo=notas"],
    ]);
    expect(acervosDoCaso(undefined)).toEqual([]);
  });

  it("o atalho 'ir para a conversa' some do item de acervo", () => {
    const base = { id: 5, conversa_id: 9 } as AudioItem;
    const { rerender } = render(
      <MemoryRouter>
        <NaConversa a={{ ...base, app: "whatsapp" }} />
      </MemoryRouter>,
    );
    expect(screen.getByRole("link").getAttribute("href")).toBe("/conversas/9?audio=5");
    rerender(
      <MemoryRouter>
        <NaConversa a={{ ...base, app: "google_drive" }} />
      </MemoryRouter>,
    );
    expect(screen.queryByRole("link")).toBeNull();
  });
});

function Pagina({ acervo, item }: { acervo: string | null; item?: number | null }) {
  useRedirecionarAcervo(acervo, "12", item);
  return <span data-testid="rota">{useLocation().pathname + useLocation().search}</span>;
}

describe("redirecionamento da conversa de acervo", () => {
  it("vai para a Análise filtrada, com o item quando o link o trazia", () => {
    render(
      <MemoryRouter initialEntries={["/conversas/12?audio=345"]}>
        <Pagina acervo="arquivos" item={345} />
      </MemoryRouter>,
    );
    expect(screen.getByTestId("rota").textContent).toBe("/analise?conteudo=arquivos&conversas=12&audio=345");
  });

  it("não mexe na rota de uma conversa de verdade", () => {
    render(
      <MemoryRouter initialEntries={["/conversas/12"]}>
        <Pagina acervo={null} />
      </MemoryRouter>,
    );
    expect(screen.getByTestId("rota").textContent).toBe("/conversas/12");
  });
});
