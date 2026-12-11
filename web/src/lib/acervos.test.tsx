// @vitest-environment jsdom
import { render, screen } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { describe, expect, it } from "vitest";
import type { AudioItem } from "@/api/types";
import { NaConversa } from "@/pages/analise/NaConversa";
import { acervosDoCaso, ehItemDeAcervo, paginaDoItem, urlDoAcervo, useRedirecionarAcervo } from "./acervos";

describe("acervos", () => {
  it("leva a conversa de acervo para a página própria dele, no item quando há", () => {
    expect(urlDoAcervo("atividade", 12)).toBe("/atividade?conversa=12");
    expect(urlDoAcervo("fotos", "7", 345)).toBe("/fotos?conversa=7&item=345");
    expect(urlDoAcervo("arquivos", "7", 345)).toBe("/arquivos?conversa=7&item=345");
    expect(urlDoAcervo("arquivos", "7")).toBe("/arquivos?conversa=7");
    expect(urlDoAcervo("notas", "7", 345)).toBe("/notas?conversa=7&item=345");
    expect(urlDoAcervo("calendario", "7")).toBe("/calendario?conversa=7");
  });

  it("diz quais apps são acervo (o backup do WhatsApp e o e-mail não) e a página de cada um", () => {
    expect(ehItemDeAcervo("google_drive")).toBe(true);
    expect(ehItemDeAcervo("icloud_backup")).toBe(true);
    expect(ehItemDeAcervo("whatsapp")).toBe(false);
    expect(ehItemDeAcervo("email")).toBe(false);
    expect(ehItemDeAcervo(null)).toBe(false);
    expect(paginaDoItem("notas")?.rota).toBe("/notas");
    expect(paginaDoItem("calendario")?.rotulo).toBe("Calendário");
    expect(paginaDoItem("google_drive")?.rota).toBe("/arquivos");
    expect(paginaDoItem("google_fotos")?.rota).toBe("/fotos");
    expect(paginaDoItem("fotos_icloud")?.rotulo).toBe("Fotos");
    expect(paginaDoItem("google_atividade")?.rota).toBe("/atividade");
    expect(paginaDoItem("biome")?.rota).toBe("/atividade"); // reservado, sem ingestor: já tem para onde ir
    expect(paginaDoItem("whatsapp")).toBeNull();
  });

  it("lista só os acervos que existem, na ordem da interface", () => {
    const a = acervosDoCaso({ conversa: 90, notas: 3, arquivos: 40, email: 5, fotos: 0, atividade: 2, calendario: 4 });
    expect(a.map((x) => [x.chave, x.n, x.url])).toEqual([
      ["arquivos", 40, "/arquivos"],
      ["atividade", 2, "/atividade"],
      ["notas", 3, "/notas"],
      ["calendario", 4, "/calendario"],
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
  it("conversa de atividade e de fotos abrem a página própria, com o item quando o link o trazia", () => {
    render(
      <MemoryRouter initialEntries={["/conversas/12?audio=345"]}>
        <Pagina acervo="atividade" item={345} />
      </MemoryRouter>,
    );
    expect(screen.getByTestId("rota").textContent).toBe("/atividade?conversa=12&item=345");
  });

  it("conversa de notas e de calendário abrem a página própria", () => {
    render(
      <MemoryRouter initialEntries={["/conversas/12"]}>
        <Pagina acervo="calendario" />
      </MemoryRouter>,
    );
    expect(screen.getByTestId("rota").textContent).toBe("/calendario?conversa=12");
  });

  it("conversa de arquivos abre a página Arquivos, na pasta e no item", () => {
    render(
      <MemoryRouter initialEntries={["/conversas/12?audio=345"]}>
        <Pagina acervo="arquivos" item={345} />
      </MemoryRouter>,
    );
    expect(screen.getByTestId("rota").textContent).toBe("/arquivos?conversa=12&item=345");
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

describe("atalho 'Abrir em…' (LinkAcervo)", () => {
  it("leva o item de acervo para a página dele, e não no Caso portátil (que não tem as páginas)", async () => {
    const { LinkAcervo } = await import("@/components/LinkAcervo");
    const { render: montar } = await import("@testing-library/react");
    const desenhar = () =>
      montar(
        <MemoryRouter initialEntries={["/analise"]}>
          <LinkAcervo app="google_fotos" id={7} className="x" />
        </MemoryRouter>,
      );
    const { container, unmount } = desenhar();
    expect(container.querySelector("a")?.getAttribute("href")).toBe("/fotos?item=7");
    expect(container.textContent).toContain("Abrir em Fotos");
    unmount();
    (window as unknown as { K: object }).K = {};
    try {
      expect(desenhar().container.querySelector("a")).toBeNull();
    } finally {
      delete (window as unknown as { K?: object }).K;
    }
  });
});
