"""Caso portátil (F4): o módulo Vozes e rostos — só o que o analista confirmou, o recorte segue a mídia."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from kinsight import entidades as ent
from kinsight.db import now_iso
from kinsight.export import portatil as pt
from kinsight.export.leitor.recorte import Recorte
from tests.test_mensagens_ia import caso_msgs  # noqa: F401 — fixture
from tests.test_portatil import _verificar, visualizador  # noqa: F401 — fixture
from tests.test_portatil_painel import _texto_do_pacote, com_ia  # noqa: F401 — fixture
from tests.test_relatorio_ufdr import ufdr_sintetizado  # noqa: F401 — fixture
from tests.test_rostos_grupos import Caso, _vetor
from tests.test_rostos_saidas import _grupo, _recorte
from tests.test_sintese import analisado  # noqa: F401 — fixture
from tests.test_ufdr import importado  # noqa: F401 — fixture

SENT_DECIDIU = "SENTINELA-DECIDIU-ANA"
SENT_SUGESTAO = "SENTINELA-SUGESTAO-DOCUMENTO"
SENT_BUSCA = "SENTINELA-BUSCA-FOTO.jpg"
SENT_SEM_IDENTIDADE = "SENTINELA-GRUPO-SEM-IDENTIDADE"


def _dados(pasta: Path) -> dict:
    t = (pasta / "dados/biometria.js").read_text(encoding="utf-8")
    return json.loads(re.search(r'window\.K\.dados\["/portatil/biometria"\]=(.*);$', t, re.M).group(1))


@pytest.fixture
def com_biometria(com_ia):  # noqa: F811
    """Fulano (confirmado pelo rosto e pela voz) num item com arquivo e outro sem; Ciclano só pela voz; um grupo sem
    identidade; um rosto "menor"; sugestão aceita, busca por foto e quem decidiu, que nunca podem ir no pacote."""
    conn, cc = com_ia
    com_arquivo = conn.execute(
        """SELECT a.id AS item, a.conversa_id, x.id AS anexo FROM audios a JOIN anexos x ON x.audio_id = a.id
           WHERE a.tipo = 'imagem' AND x.arquivo_local IS NOT NULL AND a.conversa_id IS NOT NULL
           ORDER BY a.id LIMIT 1"""
    ).fetchone()
    outros = [
        r[0]
        for r in conn.execute(
            "SELECT id FROM audios WHERE conversa_id IS NOT NULL AND tipo = 'texto' AND id != ? ORDER BY id",
            (com_arquivo["item"],),
        )
    ]
    k = Caso(conn)
    # o exame de rosto do anexo COM arquivo: um rosto normal e um marcado "menor", cada um com o seu recorte
    f1 = k.arquivo([(_vetor(0), "boa"), (_vetor(0, 0.05, 3), "boa")], item=com_arquivo["item"])
    # os anexos do Caso não têm arquivo: o do item "sem" fica sem cópia; o dele não pode ter recorte no pacote
    sem = k.arquivo([(_vetor(0, 0.05, 1), "boa")], item=outros[0])
    anexo_do_exame = conn.execute(
        "SELECT o.anexo_id FROM rosto_origens o JOIN rosto_arquivos a ON a.id = o.arquivo_id WHERE a.id = "
        "(SELECT arquivo_id FROM rostos WHERE id = ?)",
        (f1[0],),
    ).fetchone()[0]
    # liga o exame ao anexo que tem arquivo (em vez do anexo novo e vazio que o auxiliar criou)
    conn.execute(
        "UPDATE rosto_origens SET anexo_id = ? WHERE arquivo_id = (SELECT arquivo_id FROM rostos WHERE id = ?)",
        (com_arquivo["anexo"], f1[0]),
    )
    conn.execute("DELETE FROM anexos WHERE id = ?", (anexo_do_exame,))
    conn.execute("UPDATE rostos SET marca = 'menor' WHERE id = ?", (f1[1],))
    shas = {r: _recorte(conn, r, cor) for r, cor in ((f1[0], 90), (f1[1], 120), (sem[0], 150))}
    fulano = ent.criar(conn, "pessoa", "Fulano de Tal", usuario="ana", alvo=True)
    g = _grupo(conn, "Rosto 1", f1 + sem, fulano, por=SENT_DECIDIU)
    conn.execute(
        "INSERT INTO rosto_sugestoes(grupo_id, tipo, nome, rosto_id, justificativa, estado, criado_em) "
        "VALUES (?, 'documento', 'FULANO', ?, ?, 'aceita', ?)",
        (g, f1[0], SENT_SUGESTAO, now_iso()),
    )
    (x,) = k.arquivo([(_vetor(1), "boa")], item=outros[1])
    _recorte(conn, x, 200)
    _grupo(conn, SENT_SEM_IDENTIDADE, [x])
    conn.execute(
        "INSERT INTO rosto_buscas(origem, nome_arquivo, sha256, motor, parametros, resultados, n_resultados, "
        "motivo, usuario, criado_em) VALUES ('foto', ?, ?, 'falso:1', '{}', '[]', 1, 'x', 'ana', ?)",
        (SENT_BUSCA, "cd" * 32, now_iso()),
    )
    # vozes: a de Fulano (confirmada) em dois áudios, a de Ciclano (confirmada) em um, uma sem identidade
    ciclano = ent.criar(conn, "pessoa", "Ciclano da Silva", usuario="ana")
    audios = [r[0] for r in conn.execute("SELECT id FROM audios WHERE tipo = 'audio' ORDER BY id LIMIT 3")]
    assert len(audios) == 3

    def voz(rotulo, eid, estado, ids):
        vid = conn.execute(
            "INSERT INTO vozes(rotulo, n_audios, entidade_id, estado, decidido_por, criado_em, atualizado_em) "
            "VALUES (?,?,?,?,?,?,?)",
            (rotulo, len(ids), eid, estado, SENT_DECIDIU if eid else None, now_iso(), now_iso()),
        ).lastrowid
        conn.executemany(
            "INSERT INTO voz_audios(audio_id, voz_id, similaridade) VALUES (?,?,0.9)", [(i, vid) for i in ids]
        )

    voz("Voz 1", fulano, "confirmada", audios[:2])
    voz("Voz 2", ciclano, "confirmada", audios[2:3])
    voz("Voz 3", None, "sem_identidade", [outros[2]])
    conn.commit()
    return (
        conn,
        cc,
        {
            "fulano": fulano,
            "item": com_arquivo["item"],
            "conversa": com_arquivo["conversa_id"],
            "f1": f1,
            "sem": sem,
            "shas": shas,
            "audios": audios,
        },
    )


def test_so_o_confirmado_com_recorte_conferido(com_biometria, visualizador, tmp_path):  # noqa: F811
    conn, cc, x = com_biometria
    pasta = Path(pt.gerar(conn, cc, tmp_path / "a", usuario="u")["pasta"])
    d = _dados(pasta)
    assert "pista" in d["aviso"]
    por_nome = {p["nome"]: p for p in d["pessoas"]}
    assert (
        set(por_nome) == {"Fulano de Tal", "Ciclano da Silva"} and d["pessoas"][0]["nome"] == "Fulano de Tal"
    )  # alvo primeiro
    f = por_nome["Fulano de Tal"]
    assert f["alvo"] and f["rostos"]["n_rostos"] == 3 and f["rostos"]["n_arquivos"] == 2 and f["rostos"]["n_itens"] == 2
    assert {i["id"] for i in f["rostos"]["itens"]} >= {x["item"]}
    assert f["voz"]["n_audios"] == 2 and por_nome["Ciclano da Silva"]["voz"]["n_audios"] == 1
    assert por_nome["Ciclano da Silva"]["rostos"] is None
    # recorte: só o do rosto normal, do anexo que o pacote copiou (o "menor" e o do anexo sem cópia ficam de fora)
    (a,) = f["rostos"]["amostras"]
    assert a["item_id"] == x["item"] and a["sha256"] == x["shas"][x["f1"][0]]
    copia = pasta / a["arquivo"]
    assert copia.is_file() and copia.parent.name == "rostos"
    assert sorted(p.name for p in (pasta / "rostos").iterdir()) == [copia.name]
    # nada do que não é confirmado, nem quem decidiu, nem busca ou sugestão, vai em arquivo nenhum
    texto = _texto_do_pacote(pasta)
    for sentinela in (SENT_DECIDIU, SENT_SUGESTAO, SENT_BUSCA, SENT_SEM_IDENTIDADE):
        assert sentinela not in texto
    # os rótulos dos grupos ("Voz 3", "Rosto 1") não vão no arquivo do módulo (o leitor já mostra o da voz em cada item)
    propria = (pasta / "dados/biometria.js").read_text(encoding="utf-8")
    assert not re.search(r"Voz \d|Rosto \d|vetor|centro|decidido", propria)
    resumo = json.loads(re.search(r'"biometria":(\{[^}]*\})', texto).group(1))
    assert resumo == {"pessoas": 2, "com_rosto": 1, "com_voz": 2, "recortes": 1}
    assert _verificar(pasta).returncode == 0  # o recorte entra no SHA256SUMS


def test_sem_arquivos_nao_leva_recorte(com_biometria, visualizador, tmp_path):  # noqa: F811
    conn, cc, _ = com_biometria
    pasta = Path(pt.gerar(conn, cc, tmp_path / "b", usuario="u", copiar=False)["pasta"])
    d = _dados(pasta)
    assert not (pasta / "rostos").exists()
    f = next(p for p in d["pessoas"] if p["nome"] == "Fulano de Tal")
    assert f["rostos"]["amostras"] == [] and f["rostos"]["n_rostos"] == 3  # os itens e a contagem seguem
    assert _verificar(pasta).returncode == 0


def test_recorte_que_nao_confere_nao_vai(com_biometria, visualizador, tmp_path):  # noqa: F811
    conn, cc, x = com_biometria
    caminho = conn.execute("SELECT recorte FROM rostos WHERE id = ?", (x["f1"][0],)).fetchone()[0]
    from kinsight.midia import pasta_do_caso

    (pasta_do_caso(conn) / caminho).write_bytes(b"alterado depois do exame")
    pasta = Path(pt.gerar(conn, cc, tmp_path / "c", usuario="u")["pasta"])
    f = next(p for p in _dados(pasta)["pessoas"] if p["nome"] == "Fulano de Tal")
    assert (f["rostos"]["amostras"] == [] and not (pasta / "rostos").exists()) or not list((pasta / "rostos").iterdir())


def test_pacote_parcial_so_com_o_que_tem_dentro(com_biometria, visualizador, tmp_path):  # noqa: F811
    conn, cc, x = com_biometria
    # só a conversa do item com arquivo: quem só tem voz em áudio de outra conversa some
    pasta = Path(pt.gerar(conn, cc, tmp_path / "d", usuario="u", conversas=[x["conversa"]])["pasta"])
    d = _dados(pasta)
    ids_do_pacote = {r[0] for r in conn.execute("SELECT id FROM audios WHERE conversa_id = ?", (x["conversa"],))}
    for p in d["pessoas"]:
        for k in ("rostos", "voz"):
            if p[k]:
                assert {i["id"] for i in p[k]["itens"]} <= ids_do_pacote
    assert "Fulano de Tal" in {p["nome"] for p in d["pessoas"]}
    assert set(d["conversas"]) <= {str(x["conversa"])}


def test_exige_a_camada_da_ia(com_biometria, visualizador, tmp_path):  # noqa: F811
    conn, cc, _ = com_biometria
    sem_ia = [c for c in Recorte().camadas if c not in ("ia", "comentarios")]
    with pytest.raises(ValueError, match=r"Vozes e rostos precisa da camada: ia"):
        pt.gerar(
            conn,
            cc,
            tmp_path / "e",
            usuario="u",
            copiar=False,
            modulos=["conversas", "biometria"],
            recorte=Recorte(camadas=sem_ia),
        )
    pasta = Path(
        pt.gerar(conn, cc, tmp_path / "f", usuario="u", copiar=False, recorte=Recorte(camadas=sem_ia))["pasta"]
    )
    assert not (pasta / "dados/biometria.js").exists()


def test_previa_conta_os_recortes(com_biometria, visualizador):  # noqa: F811
    conn, _, _x = com_biometria
    com = pt.previa(conn, None, None, ["conversas", "biometria"], True)
    sem = pt.previa(conn, None, None, ["conversas", "biometria"], False)
    sem_modulo = pt.previa(conn, None, None, ["conversas"], True)
    # os dois recortes que podem ir (o do "menor" nunca); sem arquivos não há recorte
    assert com["arquivos"] - sem_modulo["arquivos"] == 2 and com["bytes_midia"] > sem_modulo["bytes_midia"]
    assert sem["arquivos"] == 0
