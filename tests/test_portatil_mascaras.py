"""Caso portátil (21.4, 3e): dados dos filtros por pessoa, identificador e hash: só recorte e camadas mantidas."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from kinsight.export import portatil as pt
from kinsight.export.leitor.recorte import Recorte
from kinsight.export.portatil import cofre as cf
from kinsight.export.portatil import mascaras
from tests.test_mensagens_ia import caso_msgs  # noqa: F401 — fixture
from tests.test_portatil import _verificar, visualizador  # noqa: F401 — fixture
from tests.test_portatil_explorador import _tabela
from tests.test_portatil_identificadores import com_identificadores  # noqa: F401 — fixture
from tests.test_portatil_painel import com_ia  # noqa: F401 — fixture
from tests.test_portatil_pessoas import PESSOA, com_pessoa  # noqa: F401 — fixture
from tests.test_relatorio_ufdr import ufdr_sintetizado  # noqa: F401 — fixture
from tests.test_sintese import analisado  # noqa: F401 — fixture
from tests.test_ufdr import importado  # noqa: F401 — fixture

SHA_DENTRO = "ab" + "0123456789abcdef" * 3 + "cd"  # 50 caracteres hexadecimais; o índice guarda o hash inteiro
SHA_FORA = "ef" + "fedcba9876543210" * 3 + "01"


def _fatias(pasta: Path, sub: str) -> dict[str, dict]:
    """Todas as fatias de ``dados/<sub>``: chave do pacote → conteúdo."""
    saida = {}
    for arq in sorted((pasta / "dados" / sub).glob("*.js")) if (pasta / "dados" / sub).exists() else []:
        m = re.search(r'^window\.K\.dados\[("[^"]+")\]=(.*);$', arq.read_text(encoding="utf-8"), re.M)
        saida[json.loads(m.group(1))] = json.loads(m.group(2))
    return saida


def _desfazer(d: list[int]) -> list[int]:
    ids, atual = [], 0
    for n in d:
        atual += n
        ids.append(atual)
    return ids


def _lista_de_conversas(pasta: Path) -> list[dict]:
    meta, _ = _tabela(pasta)
    return [{"id": int(k)} for k in meta["conversas"]]


def test_indice_de_hashes_so_com_hex_longo_e_ordenado():
    ind = mascaras.IndiceHashes()
    ind.conversa(
        [
            {"id": 5, "sha256": SHA_DENTRO.upper(), "anexos": [{"md5": "0" * 32}, {"sha256": "curto"}]},
            {"id": 2, "sha256": SHA_DENTRO, "md5": "zz" * 16},  # md5 que não é hexadecimal não entra
        ]
    )
    s = ind.saida()
    assert s["ab"] == {SHA_DENTRO: [2, 3]}  # os dois itens, em diferença, de qualquer ordem de chegada
    assert s["00"] == {"0" * 32: [5]} and set(s) == {"ab", "00"}  # o MD5 inteiro (32 caracteres)


def test_pessoas_do_perfil_conversa_mais_citacoes_fora_dela():
    perfis = {
        "/entidades": {"itens": []},
        "/entidades/7": {
            "nome": "Ana",
            "conversas": [{"id": 1, "n": 3}],
            "citacoes": [{"id": 10, "conversa_id": 1}, {"id": 11, "conversa_id": 2}, {"id": 12, "conversa_id": None}],
        },
        "/entidades/8": {"nome": "Sem nada", "conversas": [], "citacoes": []},
    }
    indice, fatias = mascaras.pessoas(perfis)
    assert indice == [{"id": 7, "nome": "Ana", "n": 5}]  # 3 da conversa + 2 citações de fora dela
    assert fatias == {7: {"conversas": [1], "itens": [11, 1]}}  # em diferença; quem não tem item não tem fatia


def test_filtro_por_pessoa_so_no_recorte_e_so_com_o_modulo(com_pessoa, visualizador, tmp_path):  # noqa: F811
    conn, cc, eid, dentro, fora, recorte_ids = com_pessoa
    pasta = Path(
        pt.gerar(conn, cc, tmp_path / "a", usuario="u", copiar=False, recorte=Recorte(itens=recorte_ids))["pasta"]
    )
    meta, _ = _tabela(pasta)
    fatia = _fatias(pasta, "pessoa-itens")[f"/portatil/pessoa-itens/{eid}"]
    assert [p["nome"] for p in meta["pessoas"]].count(PESSOA) == 1
    citados = set(_desfazer(fatia["itens"]))
    assert citados <= set(recorte_ids) and fora not in citados  # o item de fora do recorte não existe em fatia nenhuma
    no_pacote = {c["id"] for c in _lista_de_conversas(pasta)}
    assert set(fatia["conversas"]) <= no_pacote and (dentro in citados or fatia["conversas"])
    # sem o módulo Pessoas não há filtro por pessoa
    sem = Path(
        pt.gerar(conn, cc, tmp_path / "b", usuario="u", copiar=False, modulos=["conversas", "explorador"])["pasta"]
    )
    m2, _ = _tabela(sem)
    assert m2["pessoas"] == [] and not (sem / "dados/pessoa-itens").exists()
    assert _verificar(pasta).returncode == 0


def test_filtro_por_identificador_respeita_a_camada_de_transcricao(com_identificadores, visualizador, tmp_path):  # noqa: F811
    conn, cc, recorte_ids = com_identificadores
    dentro = recorte_ids[0]
    fora_do_texto = recorte_ids[1]
    conn.execute(  # o mesmo CPF achado só na transcrição de outro item do recorte
        "INSERT INTO identificadores (audio_id, tipo, valor, valor_norm, campo, inicio, fim) "
        "VALUES (?, 'cpf', '123.456.789-09', '12345678909', 'transcricao', 0, 5)",
        (fora_do_texto,),
    )
    conn.commit()
    com = Path(
        pt.gerar(conn, cc, tmp_path / "a", usuario="u", copiar=False, recorte=Recorte(itens=recorte_ids))["pasta"]
    )
    fatias = _fatias(com, "ident-itens")
    cpf = next(v for k, v in fatias.items() if k.startswith("/portatil/ident-itens/cpf/"))["12345678909"]
    assert sorted(_desfazer(cpf)) == sorted({dentro, fora_do_texto})  # com a transcrição, os dois
    assert _tabela(com)[0]["identificadores_itens"] is True
    camadas = [c for c in Recorte().camadas if c not in ("transcricao_auto", "transcricao_manual")]
    sem = Path(
        pt.gerar(
            conn, cc, tmp_path / "b", usuario="u", copiar=False, recorte=Recorte(itens=recorte_ids, camadas=camadas)
        )["pasta"]
    )
    cpf2 = next(v for k, v in _fatias(sem, "ident-itens").items() if k.startswith("/portatil/ident-itens/cpf/"))
    assert _desfazer(cpf2["12345678909"]) == [dentro]  # só o achado no texto: a transcrição não vaza que tem CPF
    assert "sentinela-so-fora@exemplo.com" not in json.dumps(_fatias(sem, "ident-itens"))  # valor de item de fora
    sem_modulo = Path(
        pt.gerar(conn, cc, tmp_path / "c", usuario="u", copiar=False, modulos=["conversas", "explorador"])["pasta"]
    )
    assert _tabela(sem_modulo)[0]["identificadores_itens"] is False and not (sem_modulo / "dados/ident-itens").exists()


def test_filtro_por_hash_so_com_a_camada_hashes_e_so_no_recorte(com_ia, visualizador, tmp_path):  # noqa: F811
    conn, cc = com_ia
    ids = [r[0] for r in conn.execute("SELECT id FROM audios WHERE conversa_id IS NOT NULL ORDER BY id")]
    dentro, fora = ids[0], ids[-1]
    conn.execute("UPDATE audios SET sha256 = ? WHERE id = ?", (SHA_DENTRO.upper(), dentro))
    conn.execute("UPDATE audios SET sha256 = ? WHERE id = ?", (SHA_FORA, fora))
    conn.commit()
    r = Recorte(itens=[i for i in ids if i != fora])
    a = Path(pt.gerar(conn, cc, tmp_path / "a", usuario="u", copiar=False, recorte=r)["pasta"])
    fatias = _fatias(a, "busca-hash")
    assert _desfazer(fatias["/portatil/busca-hash/ab"][SHA_DENTRO]) == [dentro]
    assert "/portatil/busca-hash/ef" not in fatias  # o hash do item de fora não existe em nenhuma fatia
    assert _tabela(a)[0]["hashes"] is True
    # determinismo: o mesmo pedido gera as mesmas fatias
    b = Path(pt.gerar(conn, cc, tmp_path / "b", usuario="u", copiar=False, recorte=r)["pasta"])
    assert {k: v.read_bytes() for k, v in ((p.name, p) for p in (a / "dados/busca-hash").glob("*.js"))} == {
        k: v.read_bytes() for k, v in ((p.name, p) for p in (b / "dados/busca-hash").glob("*.js"))
    }
    # sem a camada, nenhum hash no pacote
    camadas = [c for c in Recorte().camadas if c != "hashes"]
    sem = Path(
        pt.gerar(conn, cc, tmp_path / "c", usuario="u", copiar=False, recorte=Recorte(itens=r.itens, camadas=camadas))[
            "pasta"
        ]
    )
    assert not (sem / "dados/busca-hash").exists() and _tabela(sem)[0]["hashes"] is False
    assert SHA_DENTRO not in json.dumps([p.read_text(encoding="utf-8").lower() for p in (sem / "dados").rglob("*.js")])


def test_fatias_com_senha_nao_levam_nada_em_claro(com_pessoa, visualizador, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(cf, "ITERACOES", 1000)
    monkeypatch.setattr(cf.Cofre.__init__, "__defaults__", (None, 1000))
    conn, cc, _eid, dentro, _fora, _recorte = com_pessoa
    conn.execute("UPDATE audios SET sha256 = ? WHERE id = ?", (SHA_DENTRO, dentro))
    conn.commit()
    pasta = Path(pt.gerar(conn, cc, tmp_path / "s", usuario="u", copiar=False, senha="senha-sentinela-3e")["pasta"])
    for sub in ("pessoa-itens", "busca-hash"):
        arquivos = list((pasta / "dados" / sub).glob("*.js"))
        assert arquivos, sub
        for p in arquivos:
            t = p.read_text(encoding="utf-8")
            assert (
                t.startswith("window.COFRE=window.COFRE||{};")
                and "conversas" not in t
                and SHA_DENTRO[:16] not in t.lower()
            )
    assert PESSOA.lower() not in json.dumps(
        [p.read_text(encoding="utf-8").lower() for p in (pasta / "dados").rglob("*.js")]
    )
    assert _verificar(pasta).returncode == 0


def test_nome_seguro_do_tipo():
    assert mascaras.nome_seguro("Chave Aleatória/x") == "chave_aleat_ria_x"
    assert mascaras.nome_seguro("cpf") == "cpf"
    with pytest.raises(AttributeError):
        mascaras.nome_seguro(None)  # type: ignore[arg-type]
