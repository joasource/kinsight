// @vitest-environment jsdom
import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Cruzamento as TCruzamento, Dialogo, FonteCruzada, MomentoForaDoPadrao } from "@/api/types";
import { Envoltorio, resposta } from "@/test/util";
import Cruzamento from "./Cruzamento";

const fonte = (id: number): FonteCruzada => ({
  id,
  tipo: "ufdr",
  rotulo: `Celular ${id}`,
  itens: 10,
  modelo: null,
  aparelho: null,
  imei: `11${id}`,
  titulares: [],
});

const lado = (id: number, f: number) => ({
  id,
  jid: `${id}@g.us`,
  tipo: "grupo" as const,
  nome: null,
  conta: `55279000001${id}`,
  conta_nome: `Conta ${id}`,
  conta_telefone: null,
  itens: 5,
  de: "2024-03-01 10:00:00",
  ate: "2024-03-09 10:00:00",
  apagadas: 0,
  so_neste: 2,
  fontes: [f],
});

const dialogo = (id: number, fontes: number[], nome: string): Dialogo => ({
  dialogo_id: id,
  comuns: 3,
  lados: fontes.map((f, i) => lado(id * 10 + i, f)),
  fontes,
  jid: `${id}@g.us`,
  nome,
});

const momento = (i: number): MomentoForaDoPadrao => ({
  tipo: "pico",
  inicio_ts: i * 600,
  inicio_local: `2024-03-${String(i + 1).padStart(2, "0")}T21:40:00`,
  fim_local: `2024-03-${String(i + 1).padStart(2, "0")}T21:50:00`,
  item_id: i,
  forca: 100 - i,
  unidades: [{ id: 1, rotulo: "Celular 1", itens: 20, normal: 2, horas: null, item_id: i, conversa_id: 1 }],
});

export const BASE: TCruzamento = {
  fontes: [fonte(1), fonte(2)],
  varias: true,
  entre_aparelhos: [],
  grupos: [],
  numeros_total: 0,
  numeros: [],
  arquivos_total: 0,
  arquivos: [],
  duplicatas: { msg_uid: 2 },
};

function montar(c: TCruzamento, momentos = 0) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (u: string | URL | Request) =>
      resposta(
        String(u).includes("fora-do-padrao")
          ? { unidade: "fonte", unidades: 2, pico: Array.from({ length: momentos }, (_, i) => momento(i)), silencio: [], apagadas: [] }
          : c,
      ),
    ),
  );
  return render(
    <Envoltorio url="/cruzamento">
      <Cruzamento />
    </Envoltorio>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("Cruzamento", () => {
  it("põe os momentos no fim, mostra 5 e traz mais 10 por clique", async () => {
    montar({ ...BASE, mesmo_aparelho: [dialogo(9, [1], "Grupo de um celular só")] }, 18);
    const titulo = await screen.findByText("Momentos fora do padrão");
    const bloco = titulo.closest("section")!;
    await within(bloco).findByText(/Picos juntos/);
    expect(bloco.nextElementSibling).toBeNull();
    expect(screen.getByText("Contas diferentes no mesmo aparelho").compareDocumentPosition(bloco) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    const abrir = () => within(bloco).getAllByText("abrir conversa");
    expect(abrir()).toHaveLength(5);
    fireEvent.click(within(bloco).getByText("Ver mais (13 faltam)"));
    expect(abrir()).toHaveLength(15);
    fireEvent.click(within(bloco).getByText(/Silêncios juntos/));
    fireEvent.click(within(bloco).getByText(/Picos juntos/));
    expect(abrir()).toHaveLength(5);
    expect(within(bloco).queryByText(/mais fortes/)).toBeNull();
  });

  it("diz quando a lista é a dos 50 mais fortes", async () => {
    montar(BASE, 50);
    expect(await screen.findByText(/A lista para nos 50 mais fortes/)).toBeVisible();
  });

  it("contas no mesmo aparelho ficam recolhidas e sem a coluna só neste lado", async () => {
    montar({ ...BASE, mesmo_aparelho: [dialogo(9, [1], "Grupo de um celular só")] });
    const bloco = (await screen.findByText("Contas diferentes no mesmo aparelho")).closest("details")!;
    expect(bloco.open).toBe(false);
    expect(within(bloco).getByText("(1 conversa, fora da contagem)")).toBeInTheDocument();
    expect(within(bloco).queryByText("Só neste lado")).toBeNull();
  });
});
