// @vitest-environment jsdom
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { Envoltorio, resposta } from "@/test/util";
import { arquivoColado } from "./ColarImagem";
import { abrirFiltroRosto, FiltroRostoHost } from "./FiltroRosto";

vi.mock("@/lib/auth", () => ({ useAuth: () => ({ podeEditar: true, admin: false, user: { nome: "teste" } }) }));

const rosto = (id: number) => ({ id, qualidade: "boa" as const, marca: null });

function Endereco() {
  return <output data-testid="endereco">{useLocation().search}</output>;
}

function montar(url: string) {
  const envios: unknown[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (alvo: RequestInfo | URL, init?: RequestInit) => {
      if (String(alvo).includes("/rostos/filtro") && init?.method === "POST") {
        const corpo = JSON.parse(String(init.body)) as { rostos: number[] };
        envios.push(corpo);
        return resposta({ itens: corpo.rostos.map((r) => ({ id: r * 10 })), faltam: [] });
      }
      if (String(alvo).includes("/rostos/busca/foto")) return resposta({ sha256: "a".repeat(64), nome: "f.png", rostos: [] });
      return resposta({});
    }),
  );
  render(
    <Envoltorio url={url}>
      <ToastProvider>
        <FiltroRostoHost />
        <Endereco />
      </ToastProvider>
    </Envoltorio>,
  );
  return envios;
}

const endereco = () => new URLSearchParams(screen.getByTestId("endereco").textContent ?? "");

afterEach(() => {
  vi.unstubAllGlobals();
  sessionStorage.clear();
});

describe("filtro por rosto", () => {
  it("escolhe os rostos, exige todos e ordena pela semelhança", async () => {
    const envios = montar("/analise?itens=imagem&ordem=tipo&dir=asc");
    act(() => void abrirFiltroRosto({ rostos: [rosto(1), rosto(2), rosto(3)] }));
    expect(await screen.findByText("Rostos selecionados: 3/3")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Nenhum" }));
    expect(screen.getByText("Rostos selecionados: 0/3")).toBeTruthy();
    expect((screen.getByRole("button", { name: /Filtrar/ }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Todos" }));
    fireEvent.click(screen.getByTitle(/^Rosto 3 /));
    fireEvent.click(screen.getByLabelText("Todos os rostos selecionados"));
    fireEvent.click(screen.getByRole("button", { name: /Filtrar/ }));
    await waitFor(() => expect(endereco().get("e_rostos")).toBe("10,20"));
    expect(envios).toEqual([{ rostos: [1, 2], minimo: 0.45, motivo: null }]);
    expect(endereco().get("ordem")).toBe("similaridade");
    expect(endereco().get("dir")).toBe("desc");
    expect(endereco().get("itens")).toBe("imagem");
    expect(endereco().get("rostos")).toBeNull();
  });

  it("um rosto só: 'todos' fica desligado", async () => {
    montar("/analise");
    act(() => void abrirFiltroRosto({ rostos: [rosto(5)] }));
    await screen.findByText("Rostos selecionados: 1/1");
    expect((screen.getByLabelText("Todos os rostos selecionados") as HTMLInputElement).disabled).toBe(true);
  });

  it("imagem colada vira a foto procurada, também na janela aberta de um item", async () => {
    montar("/analise");
    act(() => void abrirFiltroRosto({ rostos: [rosto(1)] }));
    await screen.findByText("Rostos selecionados: 1/1");
    const texto = { clipboardData: { files: [] } };
    expect(fireEvent.paste(document.body, texto)).toBe(true); // texto: o navegador cola como sempre
    expect(screen.queryByLabelText("Foto externa")).toBeNull();
    const imagem = new File(["x"], "image.png", { type: "image/png" });
    expect(fireEvent.paste(document.body, { clipboardData: { files: [imagem] } })).toBe(false);
    expect(await screen.findByLabelText("Foto externa")).toBeTruthy();
    await waitFor(() => expect(vi.mocked(fetch).mock.calls.some(([u]) => String(u).includes("/rostos/busca/foto"))).toBe(true));
    const url = String(vi.mocked(fetch).mock.calls.find(([u]) => String(u).includes("/rostos/busca/foto"))![0]);
    expect(new URL(url, "http://x").searchParams.get("nome")).toBe("imagem colada.png");
  });

  it("o nome de um arquivo copiado é mantido; o genérico do print, não", () => {
    const png = new Blob(["x"], { type: "image/png" });
    expect(arquivoColado(png, "suspeito.png").name).toBe("suspeito.png");
    expect(arquivoColado(png, "image.png").name).toBe("imagem colada.png");
    expect(arquivoColado(png).name).toBe("imagem colada.png");
  });

  it("sem o filtro, a ordem por semelhança volta à anterior", async () => {
    sessionStorage.setItem("kinsight.rostos.ordem", JSON.stringify({ ordem: "tipo", dir: "asc" }));
    montar("/analise?ordem=similaridade&dir=desc");
    await waitFor(() => expect(endereco().get("ordem")).toBe("tipo"));
    expect(endereco().get("dir")).toBe("asc");
  });
});
