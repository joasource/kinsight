// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { alvoDasMarcas } from "../emails";
import { serializar, vazias } from "../marcasLocais";
import MinhasMarcas from "./MinhasMarcas";

vi.mock("../emails", () => ({ alvoDasMarcas: vi.fn() }));
vi.mock("../adaptador", () => ({ carregar: vi.fn() }));
vi.mock("../servidor/revisaoLocal", () => ({
  estadoLocal: () => ({ marcas: { versao: 2, pacote: "p", marcadores: [], itens: {} } }),
  importarMarcacoes: vi.fn(),
  nomesAnalistaVisiveis: (meta: { marcadores: string[] }) => meta.marcadores,
  restaurarDoAnalista: vi.fn(() => ({ ok: { ok: true } })),
}));

afterEach(cleanup);

const arquivo = () => {
  const marcas = { ...vazias("p"), marcadores: [{ nome: "pix", cor: "#ff0000" }], itens: { "1": ["pix"], "99": ["pix"] } };
  return new File([serializar(marcas)], "marcas.json", { type: "application/json" });
};
const alvo = { meta: { marcadores: [] }, t: { id: [1] } } as unknown as Awaited<ReturnType<typeof alvoDasMarcas>>;
const trazer = () => {
  const { container } = render(<MinhasMarcas pacote="p" caso={null} />);
  fireEvent.change(container.querySelector('input[type="file"]')!, { target: { files: [arquivo()] } });
};

describe("Trazer marcas", () => {
  it("mostra o erro quando o pacote não pode ser lido", async () => {
    vi.mocked(alvoDasMarcas).mockRejectedValueOnce(new Error("parte ausente"));
    trazer();
    expect(await screen.findByText("Não foi possível trazer as marcas: parte ausente")).toBeTruthy();
  });

  it("mostra o erro também na confirmação e escreve a prévia no singular", async () => {
    vi.mocked(alvoDasMarcas).mockResolvedValueOnce(alvo).mockRejectedValueOnce(new Error("parte ausente"));
    trazer();
    expect(await screen.findByText(/1 marcador novo:/)).toBeTruthy();
    expect(screen.getByText(/1 marca de mensagens que este pacote não leva/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Trazer" }));
    expect(await screen.findByText("Não foi possível trazer as marcas: parte ausente")).toBeTruthy();
  });
});
