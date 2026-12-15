"""Caso portátil (F5): cada camada tirada do recorte some de TODOS os arquivos do pacote, de todos os módulos.

Uma sentinela por camada, plantada em tudo o que a camada leva; o pacote com todos os módulos é gerado sem a camada e a
sentinela não pode estar em arquivo nenhum (dados, índice de busca, manifesto, páginas). O pacote completo prova que a
sentinela chega ao pacote quando a camada vai (senão o teste não prova nada)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kinsight.db import now_iso
from kinsight.export import portatil as pt
from kinsight.export.leitor.recorte import TODAS, Recorte
from kinsight.transcricao.manual import salvar_manual
from tests.test_mensagens_ia import caso_msgs  # noqa: F401 — fixture
from tests.test_portatil import visualizador  # noqa: F401 — fixture
from tests.test_portatil_painel import SENTINELAS, _texto_do_pacote, com_ia  # noqa: F401 — fixture
from tests.test_relatorio_ufdr import ufdr_sintetizado  # noqa: F401 — fixture
from tests.test_sintese import analisado  # noqa: F401 — fixture
from tests.test_ufdr import importado  # noqa: F401 — fixture

# camada → o que a camada leva, em minúsculas (o índice de busca guarda tudo em minúsculas e sem acento)
SENT = {
    "transcricao_auto": [
        "sentcamadatranscricao",
        "sentcamadaocr",
        "sentcamadaautosubst",
        "11122233396",
        "111.222.333-96",
    ],
    "transcricao_manual": ["sentcamadamanual"],
    "ia": [SENTINELAS["resumo"].lower(), "sentcamadamencao"],
    "triagem": ["sentcamadatriagem"],
    "comentarios": ["sentcamadacomentario", "sentcamadanotaconversa"],
    "marcadores": ["sentcamadamarcador"],
    "fatos": [SENTINELAS["fato"].lower()],
    "dossie": ["sentcamadadossie"],
    "memoria": ["sentcamadamemoria"],
    "perguntas": ["sentcamadapergunta"],
    "membros": ["sentcamadamembro"],
    "origem": ["sentcamadaorigem"],
    "hashes": [],  # preenchido no fixture: o SHA-256 e o MD5 de um item
}


@pytest.fixture
def com_camadas(com_ia):  # noqa: F811
    conn, cc = com_ia
    agora = now_iso()
    audio = conn.execute("SELECT id, conversa_id FROM audios WHERE tipo = 'audio' ORDER BY id LIMIT 1").fetchone()
    texto = conn.execute(
        "SELECT id, conversa_id FROM audios WHERE tipo = 'texto' AND conversa_id IS NOT NULL ORDER BY id LIMIT 1"
    ).fetchone()
    conn.execute(
        "UPDATE audios SET transcricao = ?, md5 = 'aaaa1111bbbb2222cccc3333dddd4444' WHERE id = ?",
        ("sentcamadatranscricao dita no áudio", audio["id"]),
    )
    anexo = conn.execute("SELECT id, audio_id FROM anexos WHERE tipo = 'imagem' ORDER BY id LIMIT 1").fetchone()
    conn.execute(
        "INSERT INTO extracoes (anexo_id, tipo, versao, status, texto, em_uso, criado_em) "
        "VALUES (?, 'ocr', 'sentcamada:1', 'ok', 'sentcamadaocr lido na imagem', 1, ?)",
        (anexo["id"], agora),
    )
    conn.execute("UPDATE audios SET midia = 'sentcamadaocr lido na imagem' WHERE id = ?", (anexo["audio_id"],))
    # o apagado e os identificadores só da transcrição (listas que leem o texto direto do banco)
    conn.execute("UPDATE audios SET deleted = 1 WHERE id = ?", (audio["id"],))
    conn.execute(
        "INSERT INTO identificadores (audio_id, tipo, valor, valor_norm, campo, inicio, fim) "
        "VALUES (?, 'cpf', '111.222.333-96', '11122233396', 'transcricao', 0, 14)",
        (audio["id"],),
    )
    # um segundo áudio: a automática (que o analista substituiu) é de uma camada; o que ele escreveu, de outra
    audio2 = conn.execute(
        "SELECT id FROM audios WHERE tipo = 'audio' AND id != ? ORDER BY id LIMIT 1", (audio["id"],)
    ).fetchone()
    conn.execute(
        "UPDATE audios SET transcricao = 'sentcamadaautosubst dita pela máquina' WHERE id = ?", (audio2["id"],)
    )
    conn.commit()
    salvar_manual(conn, audio2["id"], [{"texto": "sentcamadamanual dito pelo analista"}], "ana")
    conn.execute("UPDATE audios SET msg_uid = 'SENTCAMADAORIGEM' WHERE id = ?", (texto["id"],))
    conn.execute(
        "INSERT INTO mencoes (audio_id, tipo, valor, valor_norm, confere) VALUES (?, 'nome', 'SENTCAMADAMENCAO', "
        "'sentcamadamencao', 1)",
        (texto["id"],),
    )
    conn.execute(
        "INSERT OR REPLACE INTO revisoes (audio_id, relevancia, verificado, nota, usuario, atualizado_em) "
        "VALUES (?, 3, 1, 'SENTCAMADACOMENTARIO do analista', 'ana', ?)",
        (texto["id"], agora),
    )
    conn.execute(
        "UPDATE llm_itens SET triagem = 'confirmado', triagem_por = 'SENTCAMADATRIAGEM' WHERE audio_id = ?",
        (texto["id"],),
    )
    conn.execute(
        "UPDATE conversas SET notas = 'SENTCAMADANOTACONVERSA', tipo = 'grupo' WHERE id = ?", (texto["conversa_id"],)
    )
    conn.execute("INSERT INTO audio_tags (audio_id, tag) VALUES (?, 'SENTCAMADAMARCADOR')", (texto["id"],))
    conn.execute(
        "UPDATE dossies SET conteudo = ? WHERE conversa_id = ?",
        (
            json.dumps(
                {
                    "sintese": [{"texto": "SENTCAMADADOSSIE", "audios": [texto["id"]]}],
                    "pessoas": [],
                    "cronologia": [],
                    "pontos_atencao": [],
                    "periodo": "2024",
                }
            ),
            texto["conversa_id"],
        ),
    )
    conn.execute(
        "INSERT OR REPLACE INTO memorias_conversa (conversa_id, memoria, atualizado_em) VALUES (?, ?, ?)",
        (texto["conversa_id"], json.dumps({"resumo": "SENTCAMADAMEMORIA"}), agora),
    )
    conn.execute(
        "INSERT INTO perguntas_ia (alvo, pergunta, modo, estado, resposta, criada_em) VALUES (?, ?, 'inteira', "
        "'pronta', ?, ?)",
        (
            str(texto["conversa_id"]),
            "SENTCAMADAPERGUNTA?",
            json.dumps({"paragrafos": [], "nao_encontrado": True}),
            agora,
        ),
    )
    conn.execute(
        "INSERT INTO conversa_membros (conversa_id, identificador, telefone, nome) "
        "VALUES (?, '5527955554444@s.whatsapp.net', '5527955554444', 'SENTCAMADAMEMBRO')",
        (texto["conversa_id"],),
    )
    conn.commit()
    sha = conn.execute("SELECT sha256 FROM audios WHERE sha256 IS NOT NULL AND tipo = 'audio' LIMIT 1").fetchone()
    SENT["hashes"] = ["aaaa1111bbbb2222cccc3333dddd4444"] + ([sha[0].lower()] if sha else [])
    return conn, cc


def _gerar(conn, cc, base: Path, camadas: list[str]) -> str:
    pasta = Path(pt.gerar(conn, cc, base, usuario="u", copiar=False, recorte=Recorte(camadas=camadas))["pasta"])
    return _texto_do_pacote(pasta).lower()


def test_pacote_completo_leva_as_sentinelas(com_camadas, visualizador, tmp_path):  # noqa: F811
    conn, cc = com_camadas
    texto = _gerar(conn, cc, tmp_path / "todas", list(TODAS))
    faltam = {c: [s for s in ss if s not in texto] for c, ss in SENT.items()}
    assert {c: f for c, f in faltam.items() if f} == {}, "a sentinela deveria chegar ao pacote quando a camada vai"


@pytest.mark.parametrize("camada", list(TODAS))  # a biometria_grupos tem o teste dela (test_portatil_biometria_grupos)
def test_camada_tirada_nao_deixa_rastro(camada, com_camadas, visualizador, tmp_path):  # noqa: F811
    conn, cc = com_camadas
    texto = _gerar(conn, cc, tmp_path / "sem", [c for c in TODAS if c != camada])
    vazou = [s for s in SENT[camada] if s in texto]
    assert vazou == [], f"sem a camada {camada!r} o pacote ainda leva {vazou}"


def test_rede_sem_transcricao_nao_cita_pelo_que_so_a_transcricao_diz(com_camadas):
    """A ligação "citou" nasce de um telefone escrito no texto; achado só na transcrição não pode ligar ninguém
    no pacote sem a camada de transcrição."""
    from kinsight import rede as rd
    from kinsight.query import Filtros

    conn, cc = com_camadas
    # cada telefone de conversa individual vira "citado na transcrição" de um item do titular de outra conversa
    numeros = [
        r[0] for r in conn.execute("SELECT numero FROM conversas WHERE tipo = 'individual' AND numero IS NOT NULL")
    ]
    itens = [
        r[0] for r in conn.execute("SELECT id FROM audios WHERE conversa_id IS NOT NULL AND de_titular = 1 ORDER BY id")
    ]
    assert numeros and itens
    for n, item in enumerate(itens[: len(numeros) * 2]):
        conn.execute(
            "INSERT INTO identificadores (audio_id, tipo, valor, valor_norm, campo, inicio, fim) "
            "VALUES (?, 'telefone', ?, ?, 'transcricao', 0, 10)",
            (item, numeros[n % len(numeros)], numeros[n % len(numeros)]),
        )
    conn.commit()

    def citou(so_texto: bool) -> int:
        f = Filtros()
        f.identificadores_so_texto = so_texto
        g = rd.rede(conn, cc.timezone, f, 3, rd.aparelhos_separaveis(conn))
        return sum(1 for e in g["arestas"] if e["camada"] == "citou")

    assert citou(False) > 0, "o teste precisa de uma ligação feita só pela transcrição"
    assert citou(True) == 0
