// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { Envoltorio, fetchFalso } from "@/test/util";
import { useAplicarMarcadores } from "./Marcadores";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function Botoes() {
  const { aplicar } = useAplicarMarcadores();
  return (
    <>
      <button onClick={() => aplicar([7], ["pix", "contrato"])}>pôr dois</button>
      <button onClick={() => aplicar([7], ["pix", "contrato"], true)}>tirar dois</button>
      <button onClick={() => aplicar([7], ["pix"])}>pôr um</button>
    </>
  );
}

describe("aviso dos marcadores", () => {
  it.each([
    ["pôr dois", "2 marcadores postos em item #7."],
    ["tirar dois", "2 marcadores tirados de item #7."],
    ["pôr um", "“pix” posto em item #7."],
  ])("concorda com a quantidade (%s)", async (botao, aviso) => {
    fetchFalso({ "/api/marcadores/aplicar": { ids: [7] } });
    render(
      <Envoltorio>
        <ToastProvider>
          <Botoes />
        </ToastProvider>
      </Envoltorio>,
    );
    fireEvent.click(screen.getByText(botao));
    expect(await screen.findByText(aviso)).toBeTruthy();
  });
});
