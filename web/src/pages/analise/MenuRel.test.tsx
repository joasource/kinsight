// @vitest-environment jsdom
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { Anexo, AudioItem } from "@/api/types";
import { Envoltorio } from "@/test/util";
import { fraseDe, MenuAnexo, MenuOcorrencia, trechoDe } from "./MenuRel";
import type { Ocorrencia } from "./Texto";

const oc = (texto: string, termo: string): Ocorrencia => {
  const inicio = texto.indexOf(termo);
  return { n: 0, secao: { id: "texto", titulo: "Mensagem", texto }, inicio, fim: inicio + termo.length };
};

const anexo = (p: Partial<Anexo>) =>
  ({ id: 5, tipo: "imagem", nome: "foto.jpg", mime: "image/jpeg", tem_arquivo: true, url: null, tamanho: 10, hash_ok: 1, ...p }) as Anexo;
const item = (anexos: Anexo[]) => ({ id: 3, item_tipo: "imagem", anexos, tem_arquivo: false }) as unknown as AudioItem;

const opcao = (nome: RegExp | string) => screen.getByRole("menuitem", { name: nome });

describe("ocorrências: frase e trecho", () => {
  it("a frase vai do sinal anterior ao seguinte, sem quebras", () => {
    const t = "Bom dia. Manda o pix\nhoje cedo! Depois a gente vê.";
    expect(fraseDe(oc(t, "pix"))).toBe("Manda o pix");
    expect(fraseDe(oc(t, "Bom"))).toBe("Bom dia.");
    expect(fraseDe(oc(t, "gente"))).toBe("Depois a gente vê.");
    expect(fraseDe(oc("sem ponto nenhum aqui", "ponto"))).toBe("sem ponto nenhum aqui");
  });
  it("o trecho corta em 60 caracteres de cada lado, com reticências", () => {
    const t = `${"a".repeat(100)} pix ${"b".repeat(100)}`;
    const r = trechoDe(oc(t, "pix"));
    expect(r.startsWith("…")).toBe(true);
    expect(r.endsWith("…")).toBe(true);
    expect(r).toContain(" pix ");
    expect(trechoDe(oc("curto pix", "pix"))).toBe("curto pix");
  });
  it("Mostrar no Texto leva à ocorrência", () => {
    const onMostrar = vi.fn();
    const onFechar = vi.fn();
    render(<MenuOcorrencia alvo={{ x: 1, y: 1, o: { ...oc("o pix", "pix"), n: 2 } }} onMostrar={onMostrar} onFechar={onFechar} />, { wrapper: Envoltorio });
    fireEvent.click(opcao("Mostrar no Texto"));
    expect(onMostrar).toHaveBeenCalledWith(2);
    expect(onFechar).toHaveBeenCalled();
  });
});

describe("menu do anexo", () => {
  const props = (n: Anexo, podeEditar = true) => ({
    alvo: { x: 1, y: 1, anexo: n, k: 0 },
    item: item([n]),
    podeEditar,
    onPrevia: vi.fn(),
    onTelaCheia: vi.fn(),
    onProcessar: vi.fn(),
    onFechar: vi.fn(),
  });
  it("foto: tela cheia na mídia certa do item; processar com escrita", () => {
    const p = props(anexo({}));
    render(<MenuAnexo {...p} />, { wrapper: Envoltorio });
    expect(screen.getByText("Anexo 1 · imagem do item #3")).toBeInTheDocument();
    fireEvent.click(opcao("Abrir em tela cheia"));
    expect(p.onTelaCheia).toHaveBeenCalledWith(0);
    expect(opcao(/Processar o item/)).toBeInTheDocument();
  });
  it("sem arquivo: tela cheia, aba nova e baixar apagados; sem escrita não processa", () => {
    render(<MenuAnexo {...props(anexo({ tem_arquivo: false }), false)} />, { wrapper: Envoltorio });
    for (const n of ["Abrir em tela cheia", "Abrir numa aba nova", "Baixar o original"]) expect(opcao(n)).toBeDisabled();
    expect(screen.queryByRole("menuitem", { name: /Processar/ })).toBeNull();
  });
  it("link: abrir e copiar o endereço", () => {
    render(<MenuAnexo {...props(anexo({ tipo: "link", nome: null, url: "https://x.y", tem_arquivo: false }))} />, { wrapper: Envoltorio });
    expect(opcao("Abrir o link numa aba nova")).toBeEnabled();
    expect(opcao("Copiar o endereço")).toBeEnabled();
    expect(screen.queryByRole("menuitem", { name: /Baixar/ })).toBeNull();
  });
});
