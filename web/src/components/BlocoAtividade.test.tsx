// @vitest-environment jsdom
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { AudioDetalhe } from "@/api/types";
import { BlocoAtividade } from "./BlocoAtividade";

const item = (atividade?: object) => ({ detalhes: { atividade } }) as unknown as AudioDetalhe;

describe("BlocoAtividade", () => {
  it("mostra a ação, o endereço como texto e avisa que o lugar não é o do aparelho", () => {
    render(
      <BlocoAtividade
        a={item({
          produto: "Maps",
          acao: "Viewed area around Rua A",
          url: "https://exemplo.com/@-20.1,-40.2",
          vezes: 3,
          com_e_sem_porque: true,
          local: { lat: -20.1, lon: -40.2 },
        })}
      />,
    );
    expect(screen.getByText("Viewed area around Rua A")).toBeTruthy();
    expect(screen.getByText("3 vezes no mesmo arquivo")).toBeTruthy();
    expect(screen.getByText(/com e sem a explicação/)).toBeTruthy();
    expect(screen.getByText(/não é a localização do aparelho/)).toBeTruthy();
    expect(screen.queryByRole("link")).toBeNull();
  });

  it("não aparece em item que não é da Minha Atividade", () => {
    const { container } = render(<BlocoAtividade a={item()} />);
    expect(container.innerHTML).toBe("");
  });
});
