// @vitest-environment jsdom
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { AudioDetalhe } from "@/api/types";
import { BlocoFotos } from "./BlocoFotos";

const item = (google_fotos?: object) => ({ detalhes: { google_fotos } }) as unknown as AudioDetalhe;

describe("BlocoFotos", () => {
  it("separa o local gravado do palpite do Google e avisa o fuso deduzido do IP", () => {
    render(
      <BlocoFotos
        a={item({
          data_fonte: "CLIENT",
          fuso_do_ip: true,
          local: { lat: -20.1, lon: -40.2 },
          ponto_sugerido: [{ nome: "Convento", pontuacao: 0.4 }],
          excluida: { pelo_google: true },
        })}
      />,
    );
    expect(screen.getByText(/não gravada na mídia/)).toBeTruthy();
    expect(screen.getByText(/deduzido pelo Google a partir do IP/)).toBeTruthy();
    expect(screen.getByText(/não é a localização da mídia/)).toBeTruthy();
    expect(screen.getByText("Lugar reconhecido na imagem")).toBeTruthy();
    expect(screen.getByText(/pelo próprio Google/)).toBeTruthy();
  });

  it("não aparece em item de outra origem", () => {
    const { container } = render(<BlocoFotos a={item()} />);
    expect(container.innerHTML).toBe("");
  });
});
