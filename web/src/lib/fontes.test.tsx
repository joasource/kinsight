// @vitest-environment jsdom
import { renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Envoltorio, fetchFalso } from "@/test/util";
import { nomeFonte, useFontes } from "./fontes";

describe("fontes", () => {
  it("nomeFonte usa o rótulo ou o número", () => {
    expect(nomeFonte({ id: 2, rotulo: "Celular 2 — iPhone", tipo: "ufdr", caminho: "" }, 2)).toBe("Celular 2 — iPhone");
    expect(nomeFonte(undefined, 3)).toBe("fonte #3");
  });

  it("useFontes separa as ativas das deixadas fora, mas dá nome a todas", async () => {
    fetchFalso({
      "/api/fontes": [
        { id: 1, rotulo: "Moto G53", tipo: "ufdr", caminho: "a" },
        { id: 2, rotulo: "iPhone", tipo: "ufdr", caminho: "b", fora_em: "2026-10-03T10:00:00Z" },
      ],
    });
    const { result } = renderHook(() => useFontes(), { wrapper: Envoltorio });
    await waitFor(() => expect(result.current.porId.size).toBe(2));
    expect(result.current.lista.map((f) => f.id)).toEqual([1]);
    expect(result.current.fora.map((f) => f.id)).toEqual([2]);
    expect(result.current.varias).toBe(false);
    expect(result.current.porId.get(2)?.rotulo).toBe("iPhone");
  });
});
