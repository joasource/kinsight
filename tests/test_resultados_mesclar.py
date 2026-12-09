"""Mesclar o pacote no caso: prévia, savepoint, progresso, itens que não casam e exemplos de conflito."""

from __future__ import annotations

import zipfile

import pytest

from kinsight import resultados
from kinsight.db import now_iso
from tests.resultados_apoio import _alvo, _copia, _item_e_conversa, _preparar


def test_previa_nao_grava_e_a_execucao_acrescenta_sem_adotar(banco, tmp_path):
    _a, b, r = _preparar(banco, tmp_path)
    antes = _alvo(b, "SELECT id, transcricao, transcricao_versao FROM audios ORDER BY id")
    prev = resultados.mesclar(b, r["arquivo"], ["transcricoes", "extracoes"], gravar=False)
    assert prev["por_dominio"]["transcricoes"]["novos"] == 2
    assert prev["por_dominio"]["extracoes"]["novos"] == 1
    assert _alvo(b, "SELECT count(*) FROM transcricoes WHERE versao LIKE 'whisper%'")[0][0] == 0  # prévia desfeita

    real = resultados.mesclar(b, r["arquivo"], ["transcricoes", "extracoes"], gravar=True)
    b.commit()
    assert real["por_dominio"] == prev["por_dominio"]  # mesmos números da prévia
    assert _alvo(b, "SELECT count(*) FROM transcricoes WHERE versao = 'whisper:large-v3'")[0][0] == 2
    assert _alvo(b, "SELECT id, transcricao, transcricao_versao FROM audios ORDER BY id") == antes  # nada adotado
    # texto das mídias entra na busca do item
    assert "texto na imagem" in _alvo(b, "SELECT midia FROM audios WHERE id = 3")[0][0]
    assert _alvo(b, "SELECT em_uso FROM extracoes WHERE tipo = 'ocr'")[0][0] == 1

    de_novo = resultados.mesclar(b, r["arquivo"], ["transcricoes", "extracoes"], gravar=True)
    assert (
        de_novo["por_dominio"]["transcricoes"]["novos"] == 0 and de_novo["por_dominio"]["transcricoes"]["iguais"] == 2
    )
    assert de_novo["por_dominio"]["extracoes"]["iguais"] == 1


def test_item_ou_arquivo_que_nao_casa_e_pulado(banco, tmp_path):
    _a, b, r = _preparar(banco, tmp_path)
    b.execute("DELETE FROM audios WHERE id = 2")  # o item 2 não existe no destino
    b.execute("UPDATE anexos SET sha256 = 'OUTRO' WHERE audio_id = 3")
    b.commit()
    res = resultados.mesclar(b, r["arquivo"], ["transcricoes", "extracoes"], gravar=True)
    assert res["por_dominio"]["transcricoes"]["sem_correspondencia"] == 1
    assert res["por_dominio"]["transcricoes"]["novos"] == 1
    assert res["por_dominio"]["extracoes"]["arquivo_diferente"] == 1
    assert res["por_dominio"]["extracoes"]["novos"] == 0


def test_exemplos_de_conflito_cumprem_o_contrato_e_dizem_o_alvo(banco, tmp_path):
    """Só transcrições e extrações tinham exemplo no formato do contrato (``versao`` obrigatória): conflito em
    qualquer outro domínio quebrava a conferência da prévia, e o de marcador saía com ``item: 0``, sem o nome."""
    from kinsight.api.respostas import conferir
    from kinsight.casos import ler_config
    from kinsight.tarefas.base import operacao

    aid, conv, _jid, _conta = _item_e_conversa(banco)
    banco.execute("INSERT INTO marcadores(nome, cor) VALUES ('Urgente', '#ff0000')")
    banco.execute(
        "INSERT INTO fios(conversa_id, texto, texto_norm, situacao, estado, atualizado_em) "
        "VALUES (?, 'cobrar o Zé', 'cobrar o ze', 'aberto', 'resolvido', '2026-11-01T09:00:00Z')",
        (conv,),
    )
    banco.execute(
        "INSERT INTO dossies(conversa_id, conteudo, entrada_hash, gerado_em) VALUES (?, '{}', 'h1', ?)",
        (conv, "2026-11-01T09:00:00Z"),
    )
    banco.execute(
        "INSERT INTO voz_vetores(audio_id, modelo, vetor, fala_s, situacao, criado_em) VALUES (?,'m',NULL,1,'ok',?)",
        (aid, now_iso()),
    )
    banco.execute("INSERT INTO revisoes(audio_id, relevancia, verificado, nota) VALUES (?, 3, 1, 'nota de lá')", (aid,))
    banco.commit()
    b = _copia(banco, tmp_path / "b" / "caso.db")
    b.execute("UPDATE marcadores SET cor = '#00ff00'")
    b.execute("UPDATE fios SET estado = 'descartado', situacao = 'encerrado'")
    b.execute("UPDATE voz_vetores SET situacao = 'pouca_fala'")
    b.execute("UPDATE revisoes SET nota = 'nota daqui'")
    b.execute("UPDATE dossies SET entrada_hash = 'h2'")
    b.commit()
    r = resultados.exportar(banco, tmp_path / "s", ["dossies", "fios", "decisoes", "vozes"], caso="x")
    op = operacao("importar_resultados")
    previa = op.prever(op.Params(arquivo=r["arquivo"], decisoes=True), b, ler_config(b, "x"))
    conferir(op.Previa, previa)
    ex = previa["conflitos_exemplos"]
    assert {"dominio": "decisoes", "tipo": "marcador", "nome": "Urgente"} in ex
    assert {"dominio": "decisoes", "tipo": "fio", "conversa": conv} in ex
    assert {"dominio": "decisoes", "tipo": "revisao", "item": aid} in ex
    assert {"dominio": "dossies", "conversa": conv} in ex and {"dominio": "fios", "conversa": conv} in ex
    assert {"dominio": "vozes", "item": aid} in ex


def test_progresso_anda_mesmo_quando_tudo_ja_existe(banco, tmp_path, monkeypatch):
    """O aviso de progresso (que também confere o cancelamento) só era dado em linha nova: reimportar um pacote
    deixava a barra parada do começo ao fim."""
    _a, b, r = _preparar(banco, tmp_path)
    resultados.mesclar(b, r["arquivo"], ["transcricoes", "extracoes"], gravar=True)
    b.commit()
    monkeypatch.setattr(resultados.base, "CADA", 1)  # onde o _contando lê
    avisos: list[tuple[int, int]] = []
    de_novo = resultados.mesclar(
        b, r["arquivo"], ["transcricoes"], gravar=True, progresso=lambda n, t: avisos.append((n, t))
    )
    assert de_novo["por_dominio"]["transcricoes"]["iguais"] == 2
    assert avisos == [(0, 2), (1, 2), (2, 2)]


def test_erro_no_meio_da_mescla_desfaz_tudo(banco, tmp_path):
    """Linha quebrada no meio do pacote: o que já tinha entrado é desfeito e a conexão segue utilizável."""
    _a, b, r = _preparar(banco, tmp_path)
    ruim = tmp_path / "ruim.zip"
    with zipfile.ZipFile(r["arquivo"]) as zin, zipfile.ZipFile(ruim, "w") as zout:
        for nome in zin.namelist():
            dado = zin.read(nome)
            if nome == "transcricoes.jsonl":
                primeira = dado.splitlines()[0]
                dado = primeira + b'\n{"versao": "whisper:large-v3", "texto": "sem chave"}\n'
            zout.writestr(nome, dado)
    with pytest.raises(KeyError):
        resultados.mesclar(b, ruim, ["transcricoes", "extracoes"], gravar=True)
    b.commit()
    assert _alvo(b, "SELECT count(*) FROM transcricoes WHERE versao LIKE 'whisper%'")[0][0] == 0
    ok = resultados.mesclar(b, r["arquivo"], ["transcricoes"], gravar=True)
    assert ok["por_dominio"]["transcricoes"]["novos"] == 2
