import { describe, expect, it } from "vitest";
import { exibirIdentificador, identificadorLegivel } from "./identificadores";

describe("identificadores", () => {
  it("valor na forma de ler", () => {
    expect(exibirIdentificador("telefone", "552799990104")).toBe("+55 (27) 99999-0104");
    expect(exibirIdentificador("telefone", "552733221100")).toBe("+55 (27) 3322-1100");
    expect(exibirIdentificador("cpf", "52998224725")).toBe("529.982.247-25");
    expect(exibirIdentificador("cnpj", "11222333000181")).toBe("11.222.333/0001-81");
    expect(exibirIdentificador("placa", "ABC1234")).toBe("ABC-1234");
    expect(exibirIdentificador("placa", "ABC1D23")).toBe("ABC1D23");
    expect(identificadorLegivel("cpf:52998224725")).toBe("CPF 529.982.247-25");
  });
});
