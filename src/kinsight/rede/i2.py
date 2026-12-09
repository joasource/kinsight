"""O i2 Analyst's Notebook 9 na exportação da rede (``saidas.csv_zip``): o ``i2.csv`` (as duas pontas de cada
ligação na mesma linha), a especificação de importação ``kinsight.ximp``, a formatação condicional ``kinsight.cfs`` e
o ``LEIAME.txt`` do zip, com o passo a passo do Gephi e do i2."""

from __future__ import annotations

from kinsight.rede.saidas import ROTULO_CAMADA, ROTULO_TIPO, _data, _tipo_no

COLUNAS_I2 = [
    *(f"E{k}_{c}" for k in (1, 2) for c in ("Id", "Nome", "Tipo", "Telefones", "Documento")),
    "Ligacao_Tipo",
    "Itens",
    "Direcao",
    "Primeiro_Data",
    "Primeiro_Hora",
    "Ultimo_Data",
    "Ultimo_Hora",
    "Origem",
    "Via",
]


def _entidade_i2(k: int, n: dict) -> dict:
    return {
        f"E{k}_Id": n["id"],
        f"E{k}_Nome": n["label"],
        f"E{k}_Tipo": ROTULO_TIPO.get(_tipo_no(n), n["tipo"]),
        f"E{k}_Telefones": "; ".join(n.get("telefones") or []),
        f"E{k}_Documento": n.get("documento") or "",
    }


def _hora(iso: str | None) -> str:
    return iso[11:16] if iso and len(iso) >= 16 else ""


def linhas_i2(g: dict) -> list[dict]:
    """Uma linha por ligação com as duas pontas (o formato do Importer do i2 Analyst's Notebook); a Entidade 1 é
    quem mandou mais itens. Nó sem ligação no recorte vem numa linha só com a Entidade 1."""
    nos = {n["id"]: n for n in g["nos"]}
    linhas, ligados = [], set()
    for e in g["arestas"]:
        ab, ba = e.get("ab", 0), e.get("ba", 0)
        a, b = (e["target"], e["source"]) if ba > ab else (e["source"], e["target"])
        ida, volta = max(ab, ba), min(ab, ba)
        ligados |= {a, b}
        primeiro, ultimo = e.get("primeiro"), e.get("ultimo")
        linhas.append(
            _entidade_i2(1, nos[a])
            | _entidade_i2(2, nos[b])
            | {
                "Ligacao_Tipo": ROTULO_CAMADA.get(e["camada"], e["camada"]),
                "Itens": e["n"],
                "Direcao": "nos dois sentidos" if volta else ("de 1 para 2" if ida else ""),
                "Primeiro_Data": _data(primeiro) if primeiro else "",
                "Primeiro_Hora": _hora(primeiro),
                "Ultimo_Data": _data(ultimo) if ultimo else "",
                "Ultimo_Hora": _hora(ultimo),
                "Origem": "IA (sugestão)" if e.get("origem") == "ia" else "observado",
                "Via": "; ".join(nos[v["no"]]["label"] if v["no"] in nos else v["no"] for v in e.get("via") or []),
            }
        )
    linhas += [_entidade_i2(1, n) for n in g["nos"] if n["id"] not in ligados]
    return linhas


# Especificação do Importer do i2 9.4, idêntica à montada no i2 pelo usuário sobre o i2.csv (3ª versão,
# 06/10/2026 15:11; atributo numérico "Itens" da coluna 12 na ligação, 15/10/2026 13:45, para a formatação
# condicional engrossar a linha pelo volume): colunas por número, na ordem de COLUNAS_I2, sem linha de títulos.
# Uma versão ajustada à mão (cabeçalho Enabled="true", ConnectionStyle "Multiple") não foi aceita pelo i2; não
# mexer sem testar no i2.
XIMP_I2 = """<?xml version="1.0" encoding="utf-16"?>
<ImportSpecification Version="7.1.0.178" MinimumApplicationVersion="7.1.0.178" xmlns="urn:import-specification">
  <Data Source="File">
    <File Encoding="utf-8" OpenAs="Text" Path="D:\\Downloads\\i2.csv" />
  </Data>
  <ColumnDefinitions Format="Delimited">
    <DelimitedColumns Delimiters="," IgnoreWhenPrecededBy="\\" IgnoreWhenContainedBy="&quot;" />
    <FixedWidthBreaks />
  </ColumnDefinitions>
  <ColumnReferenceDefinitions>
    <RowContainingColumnIdentifiers RowIndex="1" Enabled="false" />
  </ColumnReferenceDefinitions>
  <RowDefinitions IgnoreRowsStartingWith="" />
  <UserColumnDefinitions />
  <ColumnProcessing />
  <DateTimeFormats FirstAtSameDateTimeControlling="false">
    <DateTimeFormat ColumnId="14" Format="dd/MM/yyyy" />
    <DateTimeFormat ColumnId="15" Format="HH:mm" />
  </DateTimeFormats>
  <ColumnAssignment>
    <Entities>
      <Entity EntityId="Ícone 1" X="92" Y="144">
        <Identity>
          <ColumnExpression BlankHandling="DoNotImportIfBlank">[1]</ColumnExpression>
        </Identity>
        <Label>
          <ColumnExpression BlankHandling="DoNotImportIfBlank">[2]</ColumnExpression>
        </Label>
        <Type>
          <Column ColumnId="3" BlankHandling="DoNotImportIfBlank" />
        </Type>
      </Entity>
      <Entity EntityId="Ícone 2" X="336" Y="144">
        <Identity>
          <ColumnExpression BlankHandling="DoNotImportIfBlank">[6]</ColumnExpression>
        </Identity>
        <Label>
          <ColumnExpression BlankHandling="DoNotImportIfBlank">[7]</ColumnExpression>
        </Label>
        <Type>
          <Column ColumnId="8" BlankHandling="DoNotImportIfBlank" />
        </Type>
      </Entity>
    </Entities>
    <Connections>
      <Connection FromEntityId="Ícone 1" ToEntityId="Ícone 2" ConnectionStyle="Directed" />
    </Connections>
    <Links>
      <Link FromEntityId="Ícone 1" ToEntityId="Ícone 2" LinkId="Vínculo 1" XPosition="0" Label="SameAsType">
        <Date>
          <Column ColumnId="14" BlankHandling="DoNotImportIfBlank" />
        </Date>
        <Time>
          <Column ColumnId="15" BlankHandling="DoNotImportIfBlank" />
        </Time>
        <Type>
          <Column ColumnId="11" BlankHandling="DoNotImportIfBlank" />
        </Type>
        <Attributes>
          <Attribute Type="Number">
            <Class>
              <Text Value="Itens" />
            </Class>
            <Value>
              <Column ColumnId="12" BlankHandling="DoNotImportIfBlank" />
            </Value>
          </Attribute>
        </Attributes>
        <Card Multiplicity="One" />
      </Link>
    </Links>
  </ColumnAssignment>
  <Layouts>
    <Layout Order="1" LayoutId="GRAPHS.PeacockLayoutCtrl.7" LayoutImportedItemsOnly="false">
      <Properties />
    </Layout>
  </Layouts>
  <Pruning />
  <Selection Enabled="false" Action="ReplaceExisting" />
  <Details>
    <Author Value="kinsight" />
    <DateCreated Value="2026-10-06T15:05:34.961235-03:00" />
    <DateModified Value="2026-10-15T13:45:40.2056949-03:00" />
  </Details>
</ImportSpecification>
"""


def ximp_i2() -> bytes:
    """A especificação como o i2 grava: UTF-16 LE com BOM e fim de linha CRLF."""
    return XIMP_I2.rstrip("\n").replace("\n", "\r\n").encode("utf-16")


def cfs_i2() -> bytes:
    """Formatação condicional do i2 (kinsight.cfs, montada e aprovada no i2 9 pelo usuário em 15/10/2026): ícone
    proporcional à intermediação (atributo Betweenness da Análise de Rede Social do i2), sombreamento e moldura
    pela mesma escala e linha mais grossa conforme o atributo Itens. Vai como o i2 grava (UTF-8 com BOM, CRLF)."""
    from pathlib import Path

    return (Path(__file__).parent / "kinsight.cfs").read_bytes()


# Descrição de cada coluna do i2.csv, na ordem de COLUNAS_I2 (E1_/E2_ valem para as duas pontas).
_DESCRICAO_I2 = {
    "Id": "identificador da entidade no kinsight",
    "Nome": "nome exibido (rótulo do ícone)",
    "Tipo": "tipo da entidade (vira o tipo do ícone)",
    "Telefones": "telefones conhecidos, separados por ;",
    "Documento": "CPF/CNPJ, quando houver",
    "Ligacao_Tipo": "tipo da ligação (cada tipo vira um vínculo próprio)",
    "Itens": "quantidade de itens da ligação (atributo numérico Itens)",
    "Direcao": '"de 1 para 2", "nos dois sentidos" ou em branco',
    "Primeiro_Data": "data do primeiro item (dd/mm/aaaa)",
    "Primeiro_Hora": "hora do primeiro item (hh:mm)",
    "Ultimo_Data": "data do último item",
    "Ultimo_Hora": "hora do último item",
    "Origem": '"observado" ou "IA (sugestão)", que não é prova',
    "Via": "no repasse de conteúdo, quem fez a ponte",
}

_LARGURA = 78
_REGUA = "═" * _LARGURA


def _secao(titulo: str) -> list[str]:
    return ["", "", titulo, "─" * _LARGURA]


def leiame(sobre: list[tuple[str, str]], intermediarios: bool = False) -> str:
    """O LEIAME.txt do zip: o recorte exportado e o passo a passo do Gephi e do i2 (importação e formatação
    condicional). ``sobre`` são pares (rótulo, valor) do cabeçalho."""
    import textwrap

    larg = max(len(r) for r, _ in sobre) + 2
    cabecalho = []
    for r, v in sobre:
        linhas = textwrap.wrap(v, _LARGURA - larg - 2) or [""]
        cabecalho += [f"  {r + ':':<{larg}}{linhas[0]}", *(f"  {'':<{larg}}{x}" for x in linhas[1:])]
    colunas = []
    for k, c in enumerate(COLUNAS_I2, 1):
        ponta, _, campo = c.partition("_") if c[:2] in ("E1", "E2") else ("", "", c)
        desc = _DESCRICAO_I2.get(campo, "")
        if ponta:
            desc = f"Entidade {ponta[1]}: {desc}"
        colunas.append(f"  {k:>2}  {c:<15} {desc}")
    return "\n".join(
        [
            _REGUA,
            "  REDE DE VÍNCULOS — kinsight",
            _REGUA,
            "",
            *cabecalho,
            *_secao("ARQUIVOS DESTE ZIP"),
            "  nos.csv          nós para o Gephi",
            "  arestas.csv      ligações para o Gephi (uma por camada entre dois nós)",
            "  i2.csv           ligações para o i2 (as duas pontas na mesma linha)",
            "  kinsight.ximp    especificação de importação do i2.csv",
            "  kinsight.cfs     formatação condicional do i2 (destaca a intermediação)",
            *(
                [
                    "  intermediarios.csv  pessoas que o analista confirmou como intermediárias, com os sinais",
                    "                   (no Gephi, a coluna Intermediario de nos.csv marca as mesmas)",
                ]
                if intermediarios
                else []
            ),
            "",
            "  Todos em UTF-8, separados por vírgula.",
            *_secao("GEPHI"),
            "  1. Arquivo > Importar planilha > nos.csv.",
            "  2. Arquivo > Importar planilha > arestas.csv, no mesmo espaço de trabalho.",
            "",
            "  Weight = itens da ligação (mínimo 1); De_Source/De_Target = itens enviados",
            "  por cada ponta; Origem = observado no material ou IA (sugestão, não é prova).",
            *_secao("i2 ANALYST'S NOTEBOOK 9 — IMPORTAR"),
            "  1. Tire do zip o i2.csv e o kinsight.ximp para a mesma pasta.",
            "  2. No i2: Importar dados > abrir especificação > kinsight.ximp.",
            "  3. Quando ele pedir o arquivo de dados, aponte o i2.csv e clique Importar.",
            "",
            "  A Entidade 1 é quem mandou mais itens. Cada tipo de ligação vira um vínculo",
            "  próprio, com o atributo numérico Itens. Linhas só com a Entidade 1 são nós",
            "  sem ligação no recorte.",
            *_secao("i2 ANALYST'S NOTEBOOK 9 — FORMATAÇÃO CONDICIONAL (opcional)"),
            "  Destaca quem faz a ponte entre os outros (intermediação).",
            "",
            "  4. Calcule a intermediação: guia Analisar > Análise de Rede Social. Marque",
            "     Intermediação (Betweenness), rode o cálculo e adicione os resultados como",
            "     atributos. Cada entidade ganha o atributo Betweenness; sem ele, as regras",
            "     das entidades não têm o que ler.",
            "  5. Importe: guia Estilo > Formatação condicional > Importar > kinsight.cfs",
            "     (tire do zip antes).",
            "  6. Aplique: selecione a especificação importada e clique em Aplicar.",
            "",
            "  O que as regras fazem:",
            "    • ícone proporcional à intermediação;",
            "    • sombreamento e moldura na mesma escala (mais quente = mais ponte);",
            "    • rótulo em preto, legível sobre qualquer cor;",
            "    • ligações em cinza, mais grossas conforme o atributo Itens",
            "      (1 a 300 itens = espessura 1 a 8; acima de 300, espessura máxima).",
            "",
            "  Rodou de novo a Análise de Rede Social (por exemplo, depois de filtrar o",
            "  gráfico)? Adicione outra vez os resultados como atributos e aplique de novo.",
            *_secao("COLUNAS DO i2.csv (sem linha de títulos, nesta ordem)"),
            *colunas,
            "",
        ]
    )
