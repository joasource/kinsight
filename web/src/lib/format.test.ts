import { describe, expect, it } from "vitest";
import {
  data,
  dataCurta,
  dataHora,
  diaExtenso,
  dicaUtc,
  fusoCaso,
  noFuso,
  setFusoCaso,
  setFusoInstalacao,
  dur,
  hora,
  horas,
  nomeConta,
  nomeConversa,
  num,
  origemDoNome,
  pct,
  rotuloTipoConversa,
  semAcento,
  tamanho,
  marcasTermos,
  termosBusca,
} from "./format";

describe("números", () => {
  it("num usa o separador brasileiro e traço para vazio", () => {
    expect(num(1234567)).toBe("1.234.567");
    expect(num(0)).toBe("0");
    expect(num(null)).toBe("—");
    expect(num(undefined)).toBe("—");
  });

  it("pct com vírgula e sem divisão por zero", () => {
    expect(pct(1, 3)).toBe("33,3%");
    expect(pct(5, 5)).toBe("100,0%");
    expect(pct(1, 0)).toBe("—");
  });

  it("tamanho em B, KB, MB, GB", () => {
    expect(tamanho(null)).toBe("—");
    expect(tamanho(512)).toBe("512 B");
    expect(tamanho(1536)).toBe("1,5 KB");
    expect(tamanho(2 * 1024 ** 3)).toBe("2,0 GB");
  });
});

describe("durações", () => {
  it("dur em m:ss e em XhMM", () => {
    expect(dur(null)).toBe("—");
    expect(dur(0)).toBe("0:00");
    expect(dur(59.6)).toBe("1:00");
    expect(dur(3725)).toBe("1h02");
  });

  it("horas com uma casa abaixo de 10 h", () => {
    expect(horas(0)).toBe("0 h");
    expect(horas(null)).toBe("0 h");
    expect(horas(5400)).toBe("1,5 h");
    expect(horas(3600 * 1234)).toBe("1.234 h");
  });
});

describe("datas", () => {
  it("dataHora do aparelho fica como está (sem fuso)", () => {
    expect(dataHora("2024-03-19 17:56:36")).toBe("19/03/2024 17:56");
    expect(dataHora("2024-03-19 17:56:36", true)).toBe("19/03/2024 17:56:36");
    expect(dataHora("2024-03-19")).toBe("19/03/2024");
    expect(dataHora(null)).toBe("sem data");
  });

  it("dataHora em UTC vai para o horário local (America/Sao_Paulo nos testes)", () => {
    expect(dataHora("2026-10-03T12:33:01Z")).toBe("03/10/2026 09:33");
    expect(dataHora("2026-10-03T12:33:01Z", true)).toBe("03/10/2026 09:33:01");
    expect(dataHora("2026-10-03T12:33:01+00:00")).toBe("03/10/2026 09:33");
  });

  it("data em UTC pode cair no dia anterior no horário local", () => {
    expect(data("2026-10-03T01:00:00Z")).toBe("02/10/2026");
    expect(data("2024-03-19 17:56:36")).toBe("19/03/2024");
    expect(data(undefined)).toBe("—");
  });

  it("o fuso de exibição é o do caso, senão o da instalação (padrão America/Sao_Paulo)", () => {
    expect(fusoCaso()).toBe("America/Sao_Paulo");
    setFusoInstalacao("America/Manaus");
    expect(dataHora("2026-10-03T12:33:01Z")).toBe("03/10/2026 08:33");
    setFusoCaso("UTC");
    expect(dataHora("2026-10-03T12:33:01Z")).toBe("03/10/2026 12:33");
    expect(dataHora("2026-10-03T12:33:01Z", false, "America/Noronha")).toBe("03/10/2026 10:33");
    setFusoCaso(null);
    setFusoInstalacao(null);
    expect(fusoCaso()).toBe("America/Sao_Paulo");
  });

  it("America/Sao_Paulo segue o horário de verão de antes de 2019", () => {
    expect(noFuso("2018-01-15T12:00:00Z", "America/Sao_Paulo")).toBe("2018-01-15 10:00:00");
    expect(noFuso("2026-01-15T12:00:00Z", "America/Sao_Paulo")).toBe("2026-01-15 09:00:00");
    expect(dicaUtc("2026-10-03T12:33:01Z")).toBe("2026-10-03T12:33:01Z (UTC)");
  });

  it("hora e dia por extenso", () => {
    expect(hora("2024-03-19 17:56:36")).toBe("17:56");
    expect(hora(null)).toBe("--:--");
    expect(diaExtenso("2024-03-19 08:00:00")).toBe("terça-feira, 19/03/2024");
  });
});

describe("nomes", () => {
  it("nomeConversa: rótulo do analista, depois nome da fonte, depois telefone", () => {
    expect(nomeConversa({ rotulo: "Contador", nome_fonte: "João", telefone: "+55 61 9999" })).toBe("Contador");
    expect(nomeConversa({ conversa_nome: "João", conversa_telefone: "+55 61 9999" })).toBe("João");
    expect(nomeConversa({ telefone: "+55 61 9999" })).toBe("+55 61 9999");
  });

  it("nomeConversa sem nome usa o fim do identificador conforme o tipo", () => {
    expect(nomeConversa({ tipo: "grupo", jid: "120363012345678901@g.us" })).toBe("Grupo 2345678901");
    expect(nomeConversa({ tipo: "lid", jid: "123456789012345@lid" })).toBe("LID 89012345");
    expect(nomeConversa({ tipo: "export", jid: "export:abcdef123456" })).toBe("Export abcdef12");
    expect(nomeConversa({ tipo: "individual", jid: "5561999@s.whatsapp.net" })).toBe("5561999@s.whatsapp.net");
    expect(nomeConversa({})).toBe("—");
  });

  it("origemDoNome só quando o nome veio da fonte", () => {
    expect(origemDoNome({ rotulo: "Contador", nome_fonte: "João" })).toBeNull();
    expect(origemDoNome({ telefone: "+55" })).toBeNull();
    expect(origemDoNome({ nome_fonte: "João", nome_origem: "agenda" })).toBe("Nome segundo a fonte (agenda do aparelho), não um rótulo do analista.");
    expect(origemDoNome({ nome_fonte: "João", nome_origem: "desconhecida" })).toContain("(relatório)");
  });

  it("nomeConta ignora campos vazios", () => {
    expect(nomeConta({ conta_rotulo: "", conta_nome: "Paulo", conta_telefone: "+55" })).toBe("Paulo");
    expect(nomeConta({})).toBe("—");
  });
});

describe("busca", () => {
  it("termosBusca devolve só os termos positivos, já tokenizados pela gramática da busca", () => {
    expect(termosBusca('pix "conta laranja" OU ted')).toEqual(["pix", "conta laranja", "ted"]);
    expect(termosBusca("joão.silva NÃO pix -ted E x")).toEqual(["joao", "silva"]);
    expect(termosBusca("ou")).toEqual([]);
    expect(termosBusca(null)).toEqual([]);
  });

  it("marcasTermos: palavra por começo, frase inteira e em ordem, pontuação entre as palavras", () => {
    expect(marcasTermos("Pagou o PIX; o pixel não", ["pix"])).toEqual([
      [8, 11],
      [15, 18],
    ]);
    expect(marcasTermos("a conta, laranja! conta azul laranja", ["conta laranja"])).toEqual([[2, 16]]);
    expect(marcasTermos("contas laranja", ["conta laranja"])).toEqual([]);
    expect(marcasTermos("João.Silva", ["joao", "silva"])).toEqual([
      [0, 4],
      [5, 10],
    ]);
    expect(marcasTermos("Joa\u0303o", ["joao"])).toEqual([[0, 5]]);
  });

  it("semAcento tira acentos e põe em minúsculas", () => {
    expect(semAcento("Ação É ÇÃO")).toBe("acao e cao");
  });
});

describe("dataCurta", () => {
  it("hora no dia, dia e mês no ano e data completa antes", () => {
    setFusoCaso("America/Sao_Paulo");
    const agora = new Date("2026-12-06T15:00:00Z");
    expect(dataCurta("2026-12-06T11:42:00Z", agora)).toBe("08:42");
    expect(dataCurta("2026-12-05T15:00:00Z", agora)).toBe("5 de dez.");
    expect(dataCurta("2025-12-05T15:00:00Z", agora)).toBe("05/12/2025");
    expect(dataCurta(null, agora)).toBe("—");
    setFusoCaso(null);
  });
});

describe("rotuloTipoConversa", () => {
  it("as mídias do backup do WhatsApp não são 'Arquivos do aparelho'; o resto do UFDR segue igual", () => {
    expect(rotuloTipoConversa("arquivos", "whatsapp")).toBe("Mídias do backup do WhatsApp");
    expect(rotuloTipoConversa("arquivos", "aparelho")).toBe("Arquivos do aparelho");
    expect(rotuloTipoConversa("arquivos")).toBe("Arquivos do aparelho");
    expect(rotuloTipoConversa("grupo", "whatsapp")).toBe("Grupo");
    expect(rotuloTipoConversa("inedito", null)).toBe("inedito");
  });
});
