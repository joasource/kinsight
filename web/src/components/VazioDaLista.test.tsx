// @vitest-environment jsdom
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { VazioDaLista } from "./VazioDaLista";

const montar = () => render(<VazioDaLista titulo="Nenhum item encontrado" filtros={{ sha256: "ab".repeat(32) }} set={() => undefined} />);
const aviso = () => screen.queryByText(/não mostra que o arquivo não está no caso/);

afterEach(() => void delete (window as unknown as { K?: unknown }).K);

describe("VazioDaLista com filtro de hash", () => {
  it("no Caso portátil avisa que o pacote pode não ter os hashes", () => {
    (window as unknown as { K?: unknown }).K = {};
    montar();
    expect(aviso()).toBeTruthy();
  });
  it("no caso completo não fala em pacote", () => {
    montar();
    expect(aviso()).toBeNull();
  });
});
