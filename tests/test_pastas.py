"""Árvore de pastas da página Análise: a pasta de cada item dentro da fonte, o filtro ``pastas`` e as contagens."""

import json
from urllib.parse import quote

import pytest

from kinsight.db import now_iso
from kinsight.query import SEM_CAMINHO, SQL_PASTA, CombinadoInvalido, filtros_de_parametros, ler_combinado, ler_pastas

BANCO = "data/data/app.exemplo/databases/mensagens.db"
SEM = SEM_CAMINHO

# chave → (fonte, path, container, arquivo de onde o registro saiu, pasta esperada)
ITENS = {
    "arquivo": ("a", "/sdcard/DCIM/foto.jpg", None, None, "sdcard/DCIM/"),
    "banco": ("a", None, None, f"/{BANCO}", f"{BANCO}/"),
    "registro_composto": ("a", None, None, "ext.zip › int.zip › dir/x.json", "ext.zip/int.zip/dir/x.json/"),
    "zip": ("b", "Inbox/aviso.eml", "1.MAIL.zip", None, "1.MAIL.zip/Inbox/"),
    "mbox": ("b", "Mail/Tudo.mbox", "Takeout.zip", None, "Takeout.zip/Mail/Tudo.mbox/"),
    "raiz_zip": ("b", "solto.txt", "1.MAIL.zip", None, "1.MAIL.zip/"),
    "sem": ("a", None, None, None, SEM),
    "raiz": ("a", "/solto.txt", None, None, ""),
    "virgula": ("a", "p/a, b/1.jpg", None, None, "p/a, b/"),
    "porcento": ("a", "p/100%_ção/1.jpg", None, None, "p/100%_ção/"),
    "parecido": ("a", "p/100x_ção/1.jpg", None, None, "p/100x_ção/"),
    "abc": ("a", "q/abc/1.jpg", None, None, "q/abc/"),
    "abcd": ("a", "q/abcd/1.jpg", None, None, "q/abcd/"),
    "maiuscula": ("a", "q/ABC/1.jpg", None, None, "q/ABC/"),
    "sub": ("a", "q/abc/sub/1.jpg", None, None, "q/abc/sub/"),
    "barra_invertida": ("a", "w\\x\\1.jpg", None, None, "w/x/"),
}


@pytest.fixture
def acervo(api, conn):
    """Duas fontes só com os itens de ``ITENS``; a fonte do acervo sintético sai do caso."""
    conn.execute("UPDATE fontes SET fora_em = ?", (now_iso(),))
    fontes = {
        k: conn.execute(
            "INSERT INTO fontes(tipo, caminho, importado_em) VALUES ('ufdr', ?, ?)", (f"/x/{k}", now_iso())
        ).lastrowid
        for k in ("a", "b")
    }
    ids = {}
    conversa = conn.execute("SELECT min(id) FROM conversas").fetchone()[0]
    for chave, (fonte, path, container, registro, _) in ITENS.items():
        detalhes = json.dumps({"origem": [{"arquivo": registro}]}) if registro else None
        ids[chave] = conn.execute(
            "INSERT INTO audios(fonte_id, nome, tipo, path, container, detalhes, conversa_id, sessao, origem, "
            "ts_fonte) "
            "VALUES (?, ?, 'texto', ?, ?, ?, ?, 1, 'ufdr', 'desconhecida')",
            (fontes[fonte], chave, path, container, detalhes, conversa),
        ).lastrowid
    conn.commit()
    return fontes, ids, {v: k for k, v in ids.items()}


def _param(*entradas: str) -> str:
    return ",".join(quote(e, safe="-_.!~*'()") for e in entradas)  # como o encodeURIComponent


def _quais(api, acervo, **params) -> set[str]:
    r = api.get("/api/audios/ids", params=params)
    assert r.status_code == 200, r.text
    return {acervo[2][i] for i in r.json()["ids"]}


def test_pasta_de_cada_item(acervo, conn):
    pastas = dict(conn.execute(f"SELECT a.id, {SQL_PASTA} FROM audios a"))
    assert {chave: pastas[acervo[1][chave]] for chave in ITENS} == {c: v[4] for c, v in ITENS.items()}


def test_caminho_antigo_do_iped_nao_repete_o_conteiner(conn, banco):
    conn.execute("UPDATE audios SET path = 'A.zip>>9/x.tar>>Media/1.opus', container = 'x.zip' WHERE id = 1")
    assert conn.execute(f"SELECT {SQL_PASTA} FROM audios a WHERE id = 1").fetchone()[0] == "A.zip/9/x.tar/Media/"


def test_filtro(api, acervo):
    a, b = acervo[0]["a"], acervo[0]["b"]

    def pasta(*entradas):
        return _quais(api, acervo, pastas=_param(*entradas))

    assert pasta(f"{a}:q/abc/") == {"abc", "sub"}
    assert pasta(f"{a}=q/abc/") == {"abc"}
    assert pasta(f"{a}:q/abc") == {"abc", "sub"}  # sem a barra no fim, "abc" não pega "abcd"
    assert pasta(f"{a}:q/ABC/") == {"maiuscula"}
    assert pasta(f"{a}:p/100%_ção/") == {"porcento"}
    assert pasta(f"{a}:p/a, b/") == {"virgula"}
    assert pasta(f"{a}={BANCO}/") == {"banco"}
    assert pasta(f"{a}={SEM}") == {"sem"}
    assert pasta(f"{a}=") == {"raiz"}
    assert pasta(f"{a}:") == {c for c, v in ITENS.items() if v[0] == "a"}
    assert pasta(f"{a}:q/abc/", f"{a}=p/a, b/", f"{b}:1.MAIL.zip/") == {"abc", "sub", "virgula", "zip", "raiz_zip"}
    # fontes e pastas são o mesmo filtro: somam
    assert _quais(api, acervo, fontes=str(b), pastas=_param(f"{a}:q/abc/")) == {"abc", "sub", "zip", "mbox", "raiz_zip"}
    # e se somam aos demais
    assert _quais(api, acervo, pastas=_param(f"{a}:q/"), itens="audio") == set()


def test_pastas_com_so_fontes_ativas(api, acervo, conn):
    conn.execute("UPDATE fontes SET fora_em = ? WHERE id = ?", (now_iso(), acervo[0]["b"]))
    conn.commit()
    assert _quais(api, acervo, pastas=_param(f"{acervo[0]['b']}:")) == set()


def test_parametro_malformado(api, acervo):
    for ruim in ("abc", "1", "x:pasta", "1;pasta"):
        assert api.get("/api/audios", params={"pastas": ruim}).status_code == 422, ruim
        with pytest.raises(ValueError):
            ler_pastas(ruim)
        with pytest.raises(CombinadoInvalido):
            ler_combinado(json.dumps({"o": "e", "i": [{"f": {"pastas": ruim}}]}))
    assert api.get("/api/audios", params={"pastas": "1:" + "x" * 8000}).status_code == 422
    assert ler_pastas("") == []
    assert ler_pastas(f"{_param('3:a, b')},,4%3D") == ["3:a, b/", "4="]
    assert filtros_de_parametros({"pastas": "ruim"}).pastas == []


def test_combinado(api, acervo):
    a = acervo[0]["a"]
    bloco = {"f": {"pastas": _param(f"{a}:q/abc/")}}
    assert _quais(api, acervo, combinado=json.dumps({"o": "e", "i": [bloco]})) == {"abc", "sub"}
    fora = _quais(api, acervo, combinado=json.dumps({"o": "e", "i": [{**bloco, "n": 1}]}))
    assert fora == set(ITENS) - {"abc", "sub"}
    assert _quais(api, acervo, pastas=_param(f"{a}=q/abc/"), combinado=json.dumps({"o": "e", "i": [bloco]})) == {"abc"}


def _duplicar(conn, acervo, copia: str, principal: str):
    conn.execute("UPDATE audios SET duplicata_de = ? WHERE id = ?", (acervo[1][principal], acervo[1][copia]))
    conn.commit()


def test_copia_so_se_esconde_com_a_principal_no_recorte(api, acervo, conn):
    a, b = acervo[0]["a"], acervo[0]["b"]
    _duplicar(conn, acervo, "zip", "abc")

    def pasta(*entradas, **params):
        return _quais(api, acervo, pastas=_param(*entradas), **params)

    assert "zip" in pasta(f"{b}:1.MAIL.zip/")  # a principal está em outra pasta, de outra fonte
    assert pasta(f"{b}:1.MAIL.zip/", f"{a}:q/") >= {"abc", "raiz_zip"}
    assert "zip" not in pasta(f"{b}:1.MAIL.zip/", f"{a}:q/")
    assert "zip" not in _quais(api, acervo, fontes=str(a), pastas=_param(f"{b}:1.MAIL.zip/"))
    assert "zip" in pasta(f"{b}:1.MAIL.zip/", f"{a}:q/", duplicatas="todas")


def _nos(api, **params):
    """Cada nó da árvore como (fonte, pasta, n, diretos), na ordem da resposta."""
    r = api.get("/api/audios/pastas", params=params)
    assert r.status_code == 200, r.text
    saida = []

    def descer(fonte, pasta, no):
        saida.append((fonte, pasta, no["n"], no["diretos"]))
        for filho in no["filhos"]:
            descer(fonte, f"{pasta}{filho['nome']}/", filho)

    for raiz in r.json()["fontes"]:
        descer(raiz["fonte_id"], "", raiz)
    return saida


def _regra_de_ouro(api, **params):
    """O número de cada nó é o total da lista ao filtrar por ele, com subpastas (``n``) ou sem (``diretos``)."""
    nos = _nos(api, **params)
    for fonte, pasta, n, diretos in nos:
        for modo, esperado in ((":", n), ("=", diretos)):
            total = api.get("/api/audios", params={**params, "pastas": _param(f"{fonte}{modo}{pasta}")}).json()["total"]
            assert total == esperado, (fonte, pasta, modo, params)
    return nos


def test_arvore(api, acervo, conn):
    a, b = acervo[0]["a"], acervo[0]["b"]
    nos = _regra_de_ouro(api)
    assert [p for f, p, *_ in nos if f == b] == [
        "",
        "1.MAIL.zip/",
        "1.MAIL.zip/Inbox/",
        "Takeout.zip/",
        "Takeout.zip/Mail/",
        "Takeout.zip/Mail/Tudo.mbox/",
    ]
    raiz = next(x for x in nos if x[:2] == (a, ""))
    assert raiz[2:] == (sum(v[0] == "a" for v in ITENS.values()), 1)
    # ordem alfabética sem diferença de maiúsculas, desempate pelo nome, e o sem caminho por último
    primeiro_nivel = [p for f, p, *_ in nos if f == a and p.count("/") == 1]
    assert primeiro_nivel == ["data/", "ext.zip/", "p/", "q/", "sdcard/", "w/", SEM]
    assert [p for f, p, *_ in nos if f == a and p.startswith("q/") and p.count("/") == 2] == [
        "q/ABC/",
        "q/abc/",
        "q/abcd/",
    ]
    # o filtro de fontes e pastas não entra na contagem; os demais entram
    assert _nos(api, fontes=str(a), pastas=_param(f"{a}:q/")) == nos
    assert [x[2] for x in _nos(api, itens="audio")] == [0, 0]


def test_arvore_com_copias(api, acervo, conn):
    a, b = acervo[0]["a"], acervo[0]["b"]
    _duplicar(conn, acervo, "sub", "abc")  # mesma fonte, pasta abaixo da pasta da principal
    _duplicar(conn, acervo, "virgula", "porcento")  # mesma fonte, pastas irmãs
    _duplicar(conn, acervo, "abcd", "maiuscula")
    _duplicar(conn, acervo, "arquivo", "banco")
    _duplicar(conn, acervo, "zip", "abc")  # principal em outra fonte: cada fonte conta a sua
    nos = {(f, p): (n, d) for f, p, n, d in _regra_de_ouro(api)}
    assert nos[(a, "q/abc/sub/")] == (1, 1)  # sozinha no recorte, a cópia aparece
    assert nos[(a, "q/abc/")] == (1, 1)  # com a principal junto, não
    assert nos[(b, "1.MAIL.zip/Inbox/")] == (1, 1)
    _regra_de_ouro(api, duplicatas="todas")
    _regra_de_ouro(api, duplicatas="so")


def test_arvore_fonte_fora_do_caso(api, acervo, conn):
    a, b = acervo[0]["a"], acervo[0]["b"]
    conn.execute("UPDATE fontes SET fora_em = ? WHERE id = ?", (now_iso(), b))
    conn.commit()
    assert b not in {f for f, *_ in _nos(api)}
    # escolhida pelo filtro de fontes, aparece só a raiz (o clique nela usa ``fontes``)
    nos = [x for x in _nos(api, fontes=str(b)) if x[0] == b]
    assert nos == [(b, "", 3, 3)]
    assert api.get("/api/audios", params={"fontes": str(b)}).json()["total"] == 3
    assert {f for f, *_ in _nos(api)} == {a}


def test_faceta_de_fontes_ignora_as_pastas(api, acervo):
    a = acervo[0]["a"]
    pedido = {"campos": "fontes"}
    sem = api.get("/api/audios/facetas", params=pedido).json()["campos"]["fontes"]
    com = api.get("/api/audios/facetas", params={**pedido, "pastas": _param(f"{a}:q/")}).json()["campos"]["fontes"]
    assert com == sem
