// @vitest-environment jsdom
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { VozesConversa } from "@/api/types";
import { Envoltorio } from "@/test/util";
import { Falantes, VOZES_VISIVEIS } from "./Vozes";

// Coluna "Quem fala" em Conversas: limite de vozes, filtro ao clicar, avisos juntados e fechar.
vi.mock("@/lib/auth", () => ({ useAuth: () => ({ podeEditar: true }) }));

const voz = (n: number) => ({
  voz_id: n,
  rotulo: `Voz ${n}`,
  estado: "sugerida",
  entidade: null,
  papel: "outra",
  conta_titular: null,
  parecida_com: null,
  n_audios: 3,
  n_audios_total: 3,
  n_conversas_total: 1,
  fracao: 0.1,
  divergentes: 0,
  encaminhados: 0,
  amostra: null,
});
const atipica = (n: number) => ({ voz_id: n, rotulo: `Voz ${n}`, entidade: null, n_audios: 2, originais: 2, leitura: "terceiro" });

function montar({ n = 3, atipicas = 0, filtro = null as number | null } = {}) {
  const v = {
    resumo: Array.from({ length: n }, (_, i) => voz(i + 1)),
    atipicas: Array.from({ length: atipicas }, (_, i) => atipica(i + 1)),
    divergentes: 0,
    total: n * 3,
    com_voz: n * 3,
    sem_voz: { pouca_fala: 0, ilegivel: 0, fora_de_grupo: 0, nao_processado: 0 },
    processadas: true,
    aviso: "Pista, não perícia.",
  } as unknown as VozesConversa;
  const onFiltro = vi.fn();
  const onFechar = vi.fn();
  render(
    <Envoltorio>
      <Falantes v={v} cores={new Map()} filtro={filtro} onFiltro={onFiltro} onIdentificar={vi.fn()} onFechar={onFechar} />
    </Envoltorio>,
  );
  return { onFiltro, onFechar };
}
const vozes = () => screen.queryAllByTitle(/mostrar só os áudios desta voz/);

describe("Falantes", () => {
  it("mostra até o limite, mantém a voz filtrada e abre o resto a pedido", () => {
    montar({ n: VOZES_VISIVEIS + 5, filtro: VOZES_VISIVEIS + 3 });
    expect(vozes()).toHaveLength(VOZES_VISIVEIS + 1);
    fireEvent.click(screen.getByRole("button", { name: `mostrar todas as ${VOZES_VISIVEIS + 5} vozes` }));
    expect(vozes()).toHaveLength(VOZES_VISIVEIS + 5);
  });

  it("filtra ao clicar na voz e fecha pelo ✕", () => {
    const { onFiltro, onFechar } = montar();
    fireEvent.click(screen.getByTitle(/^Voz 2 —/));
    expect(onFiltro).toHaveBeenCalledWith(2);
    fireEvent.click(screen.getByTitle("Fechar o painel de vozes"));
    expect(onFechar).toHaveBeenCalled();
  });

  it("deixa dois avisos abertos e junta quando são mais", () => {
    montar({ atipicas: 2 });
    expect(screen.getAllByText(/terceira voz/)).toHaveLength(2);
    expect(screen.queryByText(/avisos de voz/)).toBeNull();
  });

  it("três avisos ficam numa linha até o clique", () => {
    montar({ atipicas: 3 });
    expect(screen.queryByText(/terceira voz/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /3 avisos de voz/ }));
    expect(screen.getAllByText(/terceira voz/)).toHaveLength(3);
  });
});
