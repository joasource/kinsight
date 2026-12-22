"""Caso portátil (F4): o módulo Cruzamento e "No mesmo momento" (recortes, regras e paridade com o navegador)."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from kinsight import momento
from kinsight.cruzamento import cruzamento
from kinsight.db import now_iso
from kinsight.export import portatil as pt
from kinsight.export.portatil.itens_pacote import tabela
from tests.test_multifonte import caso_um, dois_aparelhos  # noqa: F401 — fixtures
from tests.test_portatil import _verificar, visualizador  # noqa: F401 — fixture
from tests.ufdr_sintetico import CONTATO, TITULAR

FIXTURE = Path(__file__).parents[1] / "web/src/portatil/momento.fixture.json"
T0 = 1_710_262_920  # 2024-03-12 17:02:00 UTC
BITS = {"horario": 1, "ligacao": 2, "apagado": 4, "copia": 8}


def _cena() -> dict:
    """Os itens do pacote (colunas de `/portatil/momento`) e as perguntas; a resposta de cada uma é a do servidor."""
    # (id, desloc, conversa, fonte, bits)
    linhas = [
        (1, -600, 1, 1, 1),  # antes, longe da janela de 5 min
        (2, 0, 1, 1, 1),  # o aviso
        (3, 0, 2, 2, 1),  # mesmo segundo do aviso (desempate pelo id)
        (4, 60, 2, 2, 0),  # horário de arquivo (backup): só com "aproximados"
        (5, 120, 2, 2, 1 | 2),  # ligação
        (6, 180, 2, 2, 1 | 4),  # apagado
        (7, 181, 3, 3, 1),
        (8, 0, 2, 2, 1 | 8),  # cópia do item 2 visto do outro aparelho: conta uma vez só
        (9, 3600, 1, 1, 1),  # longe de qualquer janela
    ]
    return {
        "ep": [T0 + x[1] for x in sorted(linhas, key=lambda y: (y[1], y[0]))],
        "id": [x[0] for x in sorted(linhas, key=lambda y: (y[1], y[0]))],
        "conv": [x[2] for x in sorted(linhas, key=lambda y: (y[1], y[0]))],
        "fonte": [x[3] for x in sorted(linhas, key=lambda y: (y[1], y[0]))],
        "f": [x[4] for x in sorted(linhas, key=lambda y: (y[1], y[0]))],
    }


PERGUNTAS = [
    {"nome": "padrão", "centro": 2, "antes": 15, "depois": 15, "aproximados": False, "limite": 500},
    {"nome": "com horário aproximado", "centro": 2, "antes": 15, "depois": 15, "aproximados": True, "limite": 500},
    {"nome": "janela curta e assimétrica", "centro": 2, "antes": 0, "depois": 2, "aproximados": False, "limite": 500},
    {"nome": "teto: ficam os mais próximos", "centro": 6, "antes": 15, "depois": 15, "aproximados": False, "limite": 3},
    {"nome": "partindo da cópia", "centro": 8, "antes": 5, "depois": 5, "aproximados": False, "limite": 500},
    {
        "nome": "partindo do horário de arquivo",
        "centro": 4,
        "antes": 5,
        "depois": 5,
        "aproximados": False,
        "limite": 500,
    },
    {"nome": "item sem janela (só ele)", "centro": 9, "antes": 1, "depois": 1, "aproximados": False, "limite": 500},
]


def _banco_da_cena(conn, cena: dict) -> None:
    for f in (1, 2, 3):
        conn.execute(
            "INSERT INTO fontes(id, tipo, rotulo, caminho, importado_em) VALUES (?, 'ufdr', ?, ?, ?)",
            (f, f"Celular {f}", f"/x/{f}.ufdr", now_iso()),
        )
    for c in (1, 2, 3):
        conta = conn.execute("INSERT INTO contas(numero) VALUES (?)", (f"55279900000{c}",)).lastrowid
        conn.execute(
            "INSERT INTO conversas(id, conta_id, jid, tipo) VALUES (?, ?, ?, 'individual')", (c, conta, f"{c}@s.wa")
        )
    for ep, i, cv, fo, f in zip(cena["ep"], cena["id"], cena["conv"], cena["fonte"], cena["f"], strict=True):
        conn.execute(
            "INSERT INTO audios(id, fonte_id, iped_id, nome, conversa_id, ts_epoch, ts_fonte, tipo, texto, deleted, "
            "duplicata_de, origem) VALUES (?,?,?,?,?,?,?,?,?,?,?, 'midia')",
            (
                i,
                fo,
                i,
                f"item{i}",
                cv,
                ep,
                "mensagem" if f & BITS["horario"] else "mtime_backup",
                "ligacao" if f & BITS["ligacao"] else "texto",
                f"texto {i}",
                1 if f & BITS["apagado"] else 0,
                2 if f & BITS["copia"] else None,  # a cópia aponta para o item 2
            ),
        )
    conn.commit()


def _resposta(conn, p: dict) -> dict:
    m = momento.em_volta(
        conn,
        audio_id=p["centro"],
        antes_min=p["antes"],
        depois_min=p["depois"],
        aproximados=p["aproximados"],
        limite=p["limite"],
    )
    return {
        "ids": m.ids,
        "deltas": [m.deltas[i] for i in m.ids],
        "aproximados": sorted(m.aproximados),
        "total": m.total,
        "cortado": m.cortado,
        "resumo": m.resumo,
    }


def test_o_navegador_refaz_a_conta_do_servidor(conn):
    """O mesmo caso de teste roda no navegador (web/src/portatil/momento.test.ts): a janela do pacote é a da interface.
    O servidor decide cada resposta; o arquivo só guarda o que ele respondeu."""
    cena = _cena()
    _banco_da_cena(conn, cena)
    esperado = {"dados": cena, "casos": [p | {"esperado": _resposta(conn, p)} for p in PERGUNTAS]}
    if os.environ.get("REGERAR_FIXTURE"):
        FIXTURE.write_text(json.dumps(esperado, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    assert json.loads(FIXTURE.read_text(encoding="utf-8")) == esperado, (
        "web/src/portatil/momento.fixture.json diferente do servidor: regenere com REGERAR_FIXTURE=1 e confira o diff"
    )


def test_fixture_cobre_as_regras():
    casos = {c["nome"]: c["esperado"] for c in json.loads(FIXTURE.read_text(encoding="utf-8"))["casos"]}
    assert casos["padrão"]["ids"] == [1, 2, 3, 5, 6, 7]  # sem o 4 (horário de arquivo) nem o 8 (cópia)
    assert 4 in casos["com horário aproximado"]["ids"] and casos["teto: ficam os mais próximos"]["cortado"]
    assert 8 in casos["partindo da cópia"]["ids"] and casos["partindo do horário de arquivo"]["aproximados"] == [4]


# ─── O módulo no pacote ──────────────────────────────────────────────────────


def _dados(pasta: Path, arquivo: str, chave: str):
    t = (pasta / arquivo).read_text(encoding="utf-8")
    return json.loads(re.search(rf"window\.K\.dados\[{re.escape(json.dumps(chave))}\]=(.*);$", t, re.M).group(1))


def _ativos(conn) -> list[int]:
    return [
        r[0]
        for r in conn.execute("SELECT id FROM audios WHERE fonte_id IN (SELECT id FROM fontes WHERE fora_em IS NULL)")
    ]


def test_pacote_inteiro_tem_o_cruzamento_do_caso(dois_aparelhos):  # noqa: F811
    conn, _ = dois_aparelhos
    inteiro = cruzamento(conn)
    with tabela(conn, _ativos(conn)):
        assert cruzamento(conn, pacote=True) == inteiro


def test_so_neste_lado_nao_nasce_do_recorte(dois_aparelhos):  # noqa: F811
    """Tirar do pacote a cópia do outro lado não faz a mensagem virar "só neste lado" (a cópia existe no caso)."""
    conn, _ = dois_aparelhos
    inteiro = cruzamento(conn)
    (d_inteiro,) = inteiro["entre_aparelhos"]
    copia = conn.execute("SELECT id FROM audios WHERE msg_uid = 'KEYTXT1' AND fonte_id = 2").fetchone()[0]
    ids = [i for i in _ativos(conn) if i != copia]
    with tabela(conn, ids):
        (d,) = cruzamento(conn, pacote=True)["entre_aparelhos"]
    a = {lado["conta"]: lado for lado in d["lados"]}
    b = {lado["conta"]: lado for lado in d_inteiro["lados"]}
    assert a[TITULAR]["so_neste"] == b[TITULAR]["so_neste"] and a[CONTATO]["so_neste"] == b[CONTATO]["so_neste"]
    assert d["comuns"] == d_inteiro["comuns"]  # a mensagem continua nos dois lados
    assert [a[x]["so_no_periodo"] for x in (TITULAR, CONTATO)] == [b[x]["so_no_periodo"] for x in (TITULAR, CONTATO)]
    assert a[CONTATO]["itens"] == b[CONTATO]["itens"] - 1  # mas o pacote só leva uma cópia dela


def test_pacote_parcial_sem_o_outro_aparelho_nao_cruza(dois_aparelhos):  # noqa: F811
    conn, _ = dois_aparelhos
    so_a = [r[0] for r in conn.execute("SELECT id FROM audios WHERE fonte_id = 1")]
    with tabela(conn, so_a):
        c = cruzamento(conn, pacote=True)
    assert c["varias"] is False and [f["id"] for f in c["fontes"]] == [1]


def test_modulo_no_pacote(dois_aparelhos, visualizador, tmp_path):  # noqa: F811
    from kinsight.casos import ConfigCaso

    conn, _ = dois_aparelhos
    cc = ConfigCaso(nome="Teste")
    pasta = Path(pt.gerar(conn, cc, tmp_path / "a", usuario="u", copiar=False)["pasta"])
    cruz = _dados(pasta, "dados/cruzamento.js", "/cruzamento")
    assert cruz["varias"] and len(cruz["entre_aparelhos"]) == 1
    assert "/momento/fora-do-padrao" in (pasta / "dados/cruzamento.js").read_text(encoding="utf-8")
    assert "/portatil/momento" in (pasta / "dados/cruzamento.js").read_text(encoding="utf-8")  # na carga sob demanda
    cols = _dados(pasta, "dados/momento.js", "/portatil/momento")
    assert len(cols["id"]) == len(cols["ep"]) == len(cols["f"]) and cols["ep"] == sorted(cols["ep"])
    assert any(f & BITS["copia"] for f in cols["f"])  # as quatro cópias do outro aparelho
    resumo = _dados(pasta, "dados/manifesto-modulos.js", "/portatil/manifesto")["cruzamento"]
    assert resumo == {"varias": True, "fora_do_padrao": True, "em_volta": len(cols["id"]), "acessos": 0}
    assert _verificar(pasta).returncode == 0
    # pacote de uma conversa só: o cruzamento sai sem o outro aparelho e sem os momentos fora do padrão
    conversa = conn.execute("SELECT id FROM conversas WHERE tipo = 'individual' ORDER BY id LIMIT 1").fetchone()[0]
    p2 = Path(pt.gerar(conn, cc, tmp_path / "b", usuario="u", copiar=False, conversas=[conversa])["pasta"])
    texto = (p2 / "dados/cruzamento.js").read_text(encoding="utf-8")
    assert "/momento/fora-do-padrao" not in texto
    assert _dados(p2, "dados/cruzamento.js", "/cruzamento")["varias"] is False
    assert _verificar(p2).returncode == 0


def test_momentos_fora_do_padrao_so_sobre_o_pacote(dois_aparelhos):  # noqa: F811
    from kinsight.momento import momentos

    conn, _ = dois_aparelhos
    with tabela(conn, _ativos(conn)):
        assert momentos(conn, "America/Sao_Paulo", pacote=True) == momentos(conn, "America/Sao_Paulo")
    with tabela(conn, []):  # pacote sem item nenhum: nada a apontar
        vazio = momentos(conn, "America/Sao_Paulo", pacote=True)
    assert vazio["unidades"] == 0 and not (vazio["pico"] or vazio["silencio"] or vazio["apagadas"])
