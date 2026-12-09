// @vitest-environment jsdom
import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useToqueLongo } from "./toque";

function Alvo({ aoSegurar, aoClicar }: { aoSegurar: () => void; aoClicar: () => void }) {
  const t = useToqueLongo(aoSegurar);
  return (
    <div data-testid="alvo" {...t} onClick={aoClicar}>
      linha
    </div>
  );
}
const toque = { pointerType: "touch", clientX: 10, clientY: 10 };

describe("useToqueLongo", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("dispara depois de ~0,5 s parado e engole o clique seguinte", () => {
    const seg = vi.fn();
    const clic = vi.fn();
    render(<Alvo aoSegurar={seg} aoClicar={clic} />);
    const a = screen.getByTestId("alvo");
    fireEvent.pointerDown(a, toque);
    act(() => void vi.advanceTimersByTime(600));
    expect(seg).toHaveBeenCalledTimes(1);
    fireEvent.pointerUp(a, toque);
    fireEvent.click(a);
    expect(clic).not.toHaveBeenCalled();
    fireEvent.click(a); // o toque seguinte volta ao normal
    expect(clic).toHaveBeenCalledTimes(1);
  });

  it("cancela se o dedo anda (rolagem) ou solta antes", () => {
    const seg = vi.fn();
    render(<Alvo aoSegurar={seg} aoClicar={() => {}} />);
    const a = screen.getByTestId("alvo");
    fireEvent.pointerDown(a, toque);
    fireEvent.pointerMove(a, { ...toque, clientY: 60 });
    act(() => void vi.advanceTimersByTime(600));
    fireEvent.pointerDown(a, toque);
    act(() => void vi.advanceTimersByTime(200));
    fireEvent.pointerUp(a, toque);
    act(() => void vi.advanceTimersByTime(600));
    expect(seg).not.toHaveBeenCalled();
  });

  it("o mouse não conta", () => {
    const seg = vi.fn();
    render(<Alvo aoSegurar={seg} aoClicar={() => {}} />);
    fireEvent.pointerDown(screen.getByTestId("alvo"), { pointerType: "mouse" });
    act(() => void vi.advanceTimersByTime(600));
    expect(seg).not.toHaveBeenCalled();
  });
});
