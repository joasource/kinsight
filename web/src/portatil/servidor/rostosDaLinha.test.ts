import { describe, expect, it } from "vitest";
import { juntarRostos } from "./index";

describe("rostos de uma linha da tabela ou da galeria", () => {
  const gravados: Record<number, { exame: unknown; rostos: unknown[]; aviso: string }> = {
    11: { exame: { id: 1 }, rostos: [{ id: 5 }], aviso: "pista" },
    12: { exame: { id: 2 }, rostos: [{ id: 6 }], aviso: "pista" },
  };
  const ler = async (id: number) => gravados[id] ?? null;

  it("vêm dos anexos de verdade do item, só das imagens e vídeos", async () => {
    const r = await juntarRostos(
      [
        { id: 11, tipo: "imagem" },
        { id: 12, tipo: "video" },
        { id: 13, tipo: "documento" },
      ],
      ler,
    );
    expect(r.rostos).toEqual([{ id: 5 }, { id: 6 }]);
    expect(r.exame).toEqual({ id: 1 });
  });

  it("sem rosto no pacote responde vazio", async () => {
    expect(await juntarRostos([{ id: 99, tipo: "imagem" }], ler)).toEqual({ exame: null, rostos: [], aviso: "" });
    expect(await juntarRostos([], ler)).toEqual({ exame: null, rostos: [], aviso: "" });
  });
});
