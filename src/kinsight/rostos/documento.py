"""Documento de identidade nas imagens com rosto: reconhecer, achar o nome do titular e dizer de onde veio.

A leitura é por regra sobre o texto já extraído (OCR; a descrição da IA só como último recurso) e serve de pista:
a tela abre o documento para o analista conferir. Na dúvida não há nome: antes sem nome que o nome do pai ou da
mãe.
"""

from __future__ import annotations

import re
import sqlite3
import unicodedata

# aplicado ao texto sem acento (ver _sem_acento)
DOCUMENTO = re.compile(
    r"registro\s+geral|registro\s+nacional\s+migratorio|"
    r"carteira\s+(nacional\s+)?de\s+(habilita|identidade|trabalho)|"
    r"documento\s+(nacional\s+)?de\s+identi(dade|fica)|identidade\s+(funcional|militar|profissional|de\s+advogado)|"
    r"carteira\s+funcional|departamento\s+de\s+identifica|instituto\s+de\s+identifica|passaporte|"
    r"^\s*(P<|I<|ID)BRA",
    re.I | re.M,
)

# rótulo do nome do titular, sobre a linha sem acento e em maiúsculas
_ROTULO = re.compile(
    r"\b(?:NOMES?(?:\s+(?:E\s+SOBRENOME|CIVIL|COMPLETO|SOCIAL|DO\s+TITULAR|DO\s+PORTADOR))?|PORTADORA?)\b"
    r"(?!\s+(?:DO|DA|DOS|DAS|DE)\b)"
)
_SOBRENOME = re.compile(r"(?<!\bE )\bSOBRENOME\b")
_TRADUCAO = re.compile(
    r"(?:\s*/\s*(?:NAME AND SURNAME|GIVEN NAMES?|FULL NAME|SURNAME|NAMES?|NOMBRES?|PRENOMS?|NOM)\b)+"
)
# onde o valor acaba: o rótulo seguinte na mesma linha, número ou coluna ao lado
_FIM = re.compile(
    r"\b(?:DATA|DT|NASC\w*|RG|CPF|DOC\w*|FILIA\w*|NATURAL\w*|NACIONALIDADE|VALID\w*|EXPED\w*|ASSINAT\w*|CATEG\w*|"
    r"ORGAO|REGISTRO|MATRICULA|CARGO|SEXO|PAI|MAE|IDENTIDADE|SOBRENOME|SURNAME|HABILITACAO)\b|\d|\s{3,}|[|\[\]{}]"
)
_FILIACAO = re.compile(r"\b(?:FILIA\w*|PAI|MAE)\b")
_CABECALHOS = (  # palavras de cabeçalho e de rótulo, que nunca fazem parte de um nome
    "REPUBLICA FEDERATIVA ESTADO SECRETARIA CARTEIRA IDENTIDADE HABILITACAO PASSAPORTE PASSPORT SURNAME NAME NAMES "
    "NOMBRE NOME SOBRENOME ASSINATURA TITULAR PORTADOR VALIDA TERRITORIO NACIONAL MINISTERIO"
)
_NAO_E_NOME = frozenset(_CABECALHOS.split())
_LIGACOES = frozenset(("de", "da", "do", "dos", "das", "e"))
_NA_DESCRICAO = re.compile(r"\bnome\b[^\n\"“:]{0,20}(?::\s*[\"“]?|[\"“])([^\"”\n,.;()]{5,80})", re.I)


def _sem_acento(texto: str) -> str:
    """Sem acento e do mesmo tamanho, para os índices valerem no texto original."""
    return "".join(unicodedata.normalize("NFD", c)[0] for c in texto)


def parece_documento(texto: str) -> bool:
    return DOCUMENTO.search(_sem_acento(texto)) is not None


def _como_nome(valor: str, minimo: int = 2) -> str | None:
    valor = valor.strip(" \t:;.,-–—_*/\"'“”")
    palavras = valor.split()
    if not (minimo <= len(palavras) <= 8 and 5 <= len(valor) <= 80):
        return None
    for p in palavras:
        if not all(c.isalpha() or c in "'’-" for c in p) or _sem_acento(p).upper() in _NAO_E_NOME:
            return None
        if p.lower() not in _LIGACOES and not p[0].isupper():
            return None  # frase corrida ("o nome da rua é…"), não um nome
    return " ".join(palavras).title() if any(len(p) > 2 for p in palavras) else None


def _valor(linhas: list[str], i: int, inicio: int, minimo: int = 2) -> str | None:
    """O nome depois do rótulo: no resto da linha ``i`` ou numa das duas linhas seguintes."""
    resto = linhas[i][inicio:]
    if traducao := _TRADUCAO.match(_sem_acento(resto).upper()):
        resto = resto[traducao.end() :]
    candidatas = [resto, *[x for x in linhas[i + 1 :] if x.strip()][:2]]
    for n, linha in enumerate(candidatas):
        base = _sem_acento(linha).upper().lstrip(" :-–—.")
        linha = linha.lstrip(" :-–—.")
        fim = _FIM.search(base)
        if nome := _como_nome(linha[: fim.start()] if fim else linha, minimo):
            return nome
        if n and _FILIACAO.search(base):
            return None  # daqui para baixo são os pais
    return None


def _da_leitura_mecanica(linhas: list[str]) -> str | None:
    """Linhas do rodapé lidas por máquina (passaporte e identidade nova): ``SOBRENOME<<NOMES``, sem acento."""
    compactas = [x.replace(" ", "").upper() for x in linhas]
    identidade = any(re.match(r"(I<|ID)BRA", x) for x in compactas)
    for linha in compactas:
        m = re.fullmatch(r"P<[A-Z<]{3}([A-Z<]+)", linha) or (identidade and re.fullmatch(r"([A-Z<]+<<[A-Z<]+)", linha))
        if m:
            sobrenome, _, nomes = m[1].strip("<").partition("<<")
            if nome := _como_nome(f"{nomes} {sobrenome}".replace("<", " ")):
                return nome
    return None


def nome_do_documento(texto: str) -> str | None:
    """O nome do titular no texto lido, ou None quando não dá para ter certeza de qual é."""
    linhas = [x.replace("*", " ") for x in unicodedata.normalize("NFC", texto).splitlines()]
    bases = [_sem_acento(x).upper() for x in linhas]
    passaporte = any("PASSAPORTE" in b or "PASSPORT" in b for b in bases)
    rotulos = [(i, m) for i, b in enumerate(bases) for m in _ROTULO.finditer(b)]
    rotulos.sort(key=lambda r: "SOCIAL" in r[1][0])  # o nome social só se não houver o outro
    for i, m in rotulos:
        sobrenome = None
        if passaporte:  # nome e sobrenome em campos separados
            sobrenome = next(
                (
                    v
                    for j, b in enumerate(bases)
                    if (s := _SOBRENOME.search(b)) and (v := _valor(linhas, j, s.end(), 1))
                ),
                None,
            )
        if nome := _valor(linhas, i, m.end(), 1 if sobrenome else 2):
            return nome if not sobrenome or nome.endswith(sobrenome) else f"{nome} {sobrenome}"
    return _da_leitura_mecanica(linhas)


def nome_na_descricao(texto: str) -> str | None:
    """Só quando a descrição da IA declara o nome (``nome: X`` ou ``nome "X"``)."""
    return next((n for m in _NA_DESCRICAO.finditer(texto) if (n := _como_nome(m[1]))), None)


def documentos_dos_rostos(conn: sqlite3.Connection, rosto_ids: list[int]) -> dict[int, dict]:
    """Para cada rosto, o documento em que ele está: o anexo (o de menor id, se o arquivo veio mais de uma vez),
    o item, a conversa e o nome lido **agora**, para valer também nas sugestões gravadas antes de a regra mudar."""
    linhas: dict[int, list[sqlite3.Row]] = {}
    for i in range(0, len(rosto_ids), 900):
        parte = rosto_ids[i : i + 900]
        for r in conn.execute(
            f"""SELECT r.id AS rosto_id, x.id AS anexo_id, x.audio_id, a.conversa_id, a.ts_local, e.tipo, e.texto
                FROM rostos r JOIN rosto_origens o ON o.arquivo_id = r.arquivo_id JOIN anexos x ON x.id = o.anexo_id
                JOIN audios a ON a.id = x.audio_id JOIN extracoes e ON e.anexo_id = x.id
                WHERE r.id IN ({",".join("?" * len(parte))}) AND e.em_uso = 1 AND e.status = 'ok'
                  AND e.texto IS NOT NULL AND e.tipo IN ('ocr', 'descricao')
                ORDER BY x.id, e.tipo = 'ocr' DESC, e.id""",
            parte,
        ):
            linhas.setdefault(r["rosto_id"], []).append(r)
    out = {}
    for rosto_id, textos in linhas.items():
        docs = [t for t in textos if parece_documento(t["texto"])]
        if not docs:
            continue
        nome, de = next(
            ((n, "ocr") for t in textos if t["tipo"] == "ocr" and (n := nome_do_documento(t["texto"]))),
            (None, None),
        )
        if not nome:
            nome, de = next(
                ((n, "descricao") for t in docs if t["tipo"] == "descricao" and (n := nome_na_descricao(t["texto"]))),
                (None, None),
            )
        out[rosto_id] = {k: docs[0][k] for k in ("anexo_id", "audio_id", "conversa_id", "ts_local")} | {
            "lido_por": "ocr" if any(t["tipo"] == "ocr" for t in docs) else "descricao",
            "nome_lido": nome,
            "nome_lido_de": de,
        }
    return out
