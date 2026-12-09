// @vitest-environment jsdom
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import type { AudioItem } from "@/api/types";
import { NaConversa } from "./NaConversa";

const item = (conversa_id: number | null) => ({ id: 5, conversa_id }) as unknown as AudioItem;

describe("atalho para a conversa", () => {
  it("leva à mensagem do item e não deixa o clique chegar à linha", () => {
    const linha = vi.fn();
    render(
      <MemoryRouter>
        <div onClick={linha}>
          <NaConversa a={item(7)} />
        </div>
      </MemoryRouter>,
    );
    const link = screen.getByRole("link", { name: /item 5 na conversa/ });
    expect(link.getAttribute("href")).toBe("/conversas/7?audio=5");
    link.addEventListener("click", (e) => e.preventDefault()); // jsdom não abre aba
    fireEvent.click(link);
    expect(linha).not.toHaveBeenCalled();
  });

  it("não aparece sem conversa", () => {
    const { container } = render(
      <MemoryRouter>
        <NaConversa a={item(null)} />
      </MemoryRouter>,
    );
    expect(container.innerHTML).toBe("");
  });
});
