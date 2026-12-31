// @vitest-environment jsdom
import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useBuscaNaUrl } from "./acervoUrl";

afterEach(() => vi.useRealTimers());

describe("useBuscaNaUrl", () => {
  it("busca limpa por fora esvazia a caixa e não volta para a URL", () => {
    vi.useFakeTimers();
    const ir = vi.fn();
    const { result, rerender } = renderHook(({ q }) => useBuscaNaUrl(q, ir), { initialProps: { q: "ponte" } });
    rerender({ q: "" });
    act(() => void vi.advanceTimersByTime(1000));
    expect(result.current[0]).toBe("");
    expect(ir).not.toHaveBeenCalled();
  });

  it("o que a própria caixa enviou não apaga o que se continua digitando", () => {
    vi.useFakeTimers();
    const ir = vi.fn();
    const { result, rerender } = renderHook(({ q }) => useBuscaNaUrl(q, ir), { initialProps: { q: "" } });
    act(() => result.current[1]("pon"));
    act(() => void vi.advanceTimersByTime(300));
    act(() => result.current[1]("ponte"));
    rerender({ q: "pon" });
    expect(result.current[0]).toBe("ponte");
    act(() => void vi.advanceTimersByTime(300));
    expect(ir).toHaveBeenLastCalledWith({ q: "ponte" }, true);
  });
});
