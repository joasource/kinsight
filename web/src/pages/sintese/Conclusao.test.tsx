// @vitest-environment jsdom
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Envoltorio, fetchFalso } from "@/test/util";
import { Conclusao } from "./Conclusao";

describe("Conclusão do relatório", () => {
  it("põe o rascunho da IA para editar e só grava ao salvar", async () => {
    const f = fetchFalso({
      "/api/caso": { config: { conclusao: null } },
      "/api/tarefas/5": {
        id: 5,
        operacao: "rascunhar_conclusao",
        estado: "concluida",
        resultado: { texto: "Rascunho (#1).", modelo: "m", omitidos: 0, refs_invalidas: 0 },
      },
      "/api/tarefas": { id: 5 },
      "/api/sintese/relatorios/conclusao": { ok: true },
    });
    const pendente = vi.fn();
    render(<Conclusao marcadores={["prova"]} soMarcadores={false} onPendente={pendente} />, { wrapper: Envoltorio });
    const caixa = screen.getByRole("textbox") as HTMLTextAreaElement;
    await waitFor(() => expect(caixa).toBeEnabled());

    fireEvent.click(screen.getByRole("button", { name: /Rascunhar conclusão com IA/ }));
    await waitFor(() => expect(caixa.value).toBe("Rascunho (#1)."));
    expect(pendente).toHaveBeenLastCalledWith(true);
    const gravou = () => f.mock.calls.some((c) => String((c as unknown[])[0]).includes("relatorios/conclusao"));
    expect(gravou()).toBe(false);

    fireEvent.change(caixa, { target: { value: "Revisada." } });
    fireEvent.click(screen.getByRole("button", { name: /Salvar conclusão/ }));
    await waitFor(() => expect(gravou()).toBe(true));
  });
});
