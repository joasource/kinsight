// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Pastas } from "@/api/types";
import { ARVORE_FECHADA, lerPastas, type Recorte } from "@/lib/pastas";
import { definir } from "@/lib/preferencias";
import { Envoltorio, fetchFalso } from "@/test/util";
import { ArvoreFontes } from "./ArvoreFontes";

const dados: Pastas = {
  sem_busca: false,
  fontes: [
    {
      fonte_id: 1,
      n: 4,
      diretos: 0,
      filhos: [
        {
          nome: "sdcard",
          n: 4,
          diretos: 0,
          filhos: [
            {
              nome: "Media",
              n: 4,
              diretos: 1,
              filhos: [{ nome: "Audio, 2024", n: 3, diretos: 3, filhos: [] }],
            },
          ],
        },
      ],
    },
  ],
};

const gancho = vi.fn<(f: Recorte) => void>();

function Cena({ inicio = {} }: { inicio?: Recorte }) {
  const [filtros, setFiltros] = useState<Recorte>(inicio);
  const [estado, setEstado] = useState(ARVORE_FECHADA);
  return (
    <ArvoreFontes
      dados={dados}
      erro={null}
      filtros={filtros}
      set={(p) => {
        gancho(p);
        setFiltros(p);
      }}
      estado={estado}
      setEstado={setEstado}
    />
  );
}

const linha = (nome: RegExp) => screen.getByRole("treeitem", { name: nome });
const nomes = () => screen.getAllByRole("treeitem").map((e) => e.textContent);
const marcadas = () => lerPastas(gancho.mock.lastCall![0].pastas).map((m) => `${m.fonte}${m.so ? "=" : ":"}${m.pasta}`);
const montar = async (inicio?: Recorte) => {
  render(<Cena inicio={inicio} />, { wrapper: Envoltorio });
  await screen.findByRole("treeitem", { name: /Celular/ });
};

describe("árvore de pastas da aba Fontes", () => {
  beforeEach(() => {
    // o virtualizador mede a caixa para saber quantas linhas desenhar; no jsdom tudo mede zero
    vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockReturnValue(600);
    vi.spyOn(HTMLElement.prototype, "offsetWidth", "get").mockReturnValue(400);
    fetchFalso({ "/api/fontes": [{ id: 1, rotulo: "Celular", tipo: "ufdr", caminho: "/x/a.ufdr" }] });
    gancho.mockClear();
    definir("analise.pastas.subpastas", true);
  });
  afterEach(() => vi.unstubAllGlobals());

  it("começa fechada; a seta abre (pastas em sequência numa linha só) sem filtrar e o nome filtra", async () => {
    await montar();
    expect(nomes()).toEqual(["Celular(4)"]);
    expect(linha(/Celular/)).toHaveAttribute("title", "/x/a.ufdr");
    // a sdcard só tem a Media dentro: as duas ocupam uma linha
    fireEvent.click(linha(/Celular/).querySelector("[data-seta]")!);
    expect(nomes()).toEqual(["Celular(4)", "sdcard/Media(4)"]);
    fireEvent.click(linha(/Media/).querySelector("[data-seta]")!);
    expect(nomes()).toEqual(["Celular(4)", "sdcard/Media(4)", "Audio, 2024(3)"]);
    expect(gancho).not.toHaveBeenCalled();
    fireEvent.click(linha(/Media/));
    expect(marcadas()).toEqual(["1:sdcard/Media/"]);
    await waitFor(() => expect(linha(/Media/)).toHaveAttribute("aria-selected", "true"));
  });

  it("abre sozinha o caminho até a marcada", async () => {
    await montar({ pastas: encodeURIComponent("1:sdcard/Media/Audio, 2024/") });
    expect(await screen.findByRole("treeitem", { name: /Audio, 2024/ })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("treeitem", { name: /Audio/ })).toHaveAttribute("title", "sdcard/Media/Audio, 2024");
  });

  it("a caixa muda a contagem e converte a marcação; Limpar seleção tira tudo", async () => {
    await montar({ pastas: encodeURIComponent("1:sdcard/Media/") });
    await screen.findByRole("treeitem", { name: /Media/ });
    fireEvent.click(screen.getByLabelText("Incluir subpastas"));
    expect(marcadas()).toEqual(["1=sdcard/Media/"]);
    expect(linha(/Media/).textContent).toBe("sdcard/Media(1)");
    fireEvent.click(screen.getByRole("button", { name: /Limpar seleção/ }));
    expect(gancho.mock.lastCall![0]).toEqual({ fontes: undefined, pastas: undefined });
    expect(screen.queryByRole("button", { name: /Limpar seleção/ })).not.toBeInTheDocument();
  });

  it("teclado: setas andam, abrem e fecham; Enter e espaço alternam sem sobrar para a página", async () => {
    await montar();
    const porBaixo = vi.fn((e: globalThis.KeyboardEvent) => e.defaultPrevented);
    window.addEventListener("keydown", porBaixo);
    const tecla = (key: string) => fireEvent.keyDown(document.activeElement!, { key });
    linha(/Celular/).focus();
    tecla("ArrowRight");
    tecla("ArrowRight");
    expect(document.activeElement).toBe(linha(/sdcard/));
    expect(linha(/sdcard/)).toHaveAttribute("aria-level", "2");
    tecla("ArrowRight");
    expect(linha(/sdcard/)).toHaveAttribute("aria-expanded", "true");
    tecla(" ");
    expect(marcadas()).toEqual(["1:sdcard/Media/"]);
    tecla("Enter");
    expect(gancho.mock.lastCall![0].pastas).toBeUndefined();
    tecla("ArrowLeft");
    expect(linha(/sdcard/)).toHaveAttribute("aria-expanded", "false");
    tecla("ArrowLeft");
    expect(document.activeElement).toBe(linha(/Celular/));
    tecla("ArrowDown");
    tecla("ArrowUp");
    expect(document.activeElement).toBe(linha(/Celular/));
    expect(porBaixo).not.toHaveBeenCalled();
    window.removeEventListener("keydown", porBaixo);
  });
});
