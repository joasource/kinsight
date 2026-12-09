"""Caso portátil (F2): o total do Painel contra os itens do pacote quando há várias fontes e duplicatas.

Regra (``Filtros.principal_so_nos_ids``): a cópia de outra fonte só se esconde quando a principal também foi para o
pacote. Cópia cuja principal ficou de fora (outra conversa, recorte, fonte fora do caso) é a única presença da mensagem
no pacote e conta; com as duas dentro, o Painel fica abaixo do número de itens por exatamente essas cópias."""

from __future__ import annotations

import json
import re
from pathlib import Path

from kinsight.db import now_iso
from kinsight.export import portatil as pt
from tests.test_mensagens_ia import caso_msgs  # noqa: F401 — fixture
from tests.test_portatil import visualizador  # noqa: F401 — fixture
from tests.test_portatil_painel import _painel, com_ia  # noqa: F401 — fixture
from tests.test_relatorio_ufdr import ufdr_sintetizado  # noqa: F401 — fixture
from tests.test_sintese import analisado  # noqa: F401 — fixture
from tests.test_ufdr import importado  # noqa: F401 — fixture


def _total(pasta: Path) -> int:
    return sum(t["n"] for t in _painel(pasta)["/stats/painel/visao"]["por_tipo"])


def _manifesto(pasta: Path) -> dict:
    t = (pasta / "dados/manifesto-modulos.js").read_text(encoding="utf-8")
    return json.loads(re.search(r'\["/portatil/manifesto"\]=(.*);\n', t).group(1))


def _duas_conversas(conn):
    """Um item de cada uma de duas conversas: o da segunda vira cópia do da primeira (outra fonte registrou a mensagem).
    Devolve a conversa da cópia e o id da principal."""
    convs = [r[0] for r in conn.execute("SELECT DISTINCT conversa_id FROM audios WHERE conversa_id IS NOT NULL")]
    a, b = convs[:2]
    principal = conn.execute(
        "SELECT id FROM audios WHERE conversa_id = ? AND tipo != 'sistema' ORDER BY id LIMIT 1", (a,)
    ).fetchone()[0]
    copia = conn.execute(
        "SELECT id FROM audios WHERE conversa_id = ? AND tipo != 'sistema' ORDER BY id LIMIT 1", (b,)
    ).fetchone()[0]
    conn.execute("UPDATE audios SET duplicata_de = ?, duplicata_criterio = 'msg_uid' WHERE id = ?", (principal, copia))
    conn.commit()
    return b, principal


def test_copia_com_principal_fora_do_pacote_conta(com_ia, visualizador, tmp_path):  # noqa: F811
    conn, cc = com_ia
    b, _ = _duas_conversas(conn)
    # só a conversa da cópia: a principal não foi para o pacote, então a cópia é a única presença da mensagem
    r = pt.gerar(conn, cc, tmp_path / "b", usuario="u", copiar=False, conversas=[b])
    assert _total(Path(r["pasta"])) == r["itens"]


def test_copia_com_principal_dentro_do_pacote_nao_conta_duas_vezes(com_ia, visualizador, tmp_path):  # noqa: F811
    conn, cc = com_ia
    _duas_conversas(conn)
    r = pt.gerar(conn, cc, tmp_path / "ab", usuario="u", copiar=False)
    pasta = Path(r["pasta"])
    assert _total(pasta) == r["itens"] - 1  # a cópia aparece no leitor, mas o Painel conta a mensagem uma vez
    assert _manifesto(pasta)["conteudo"]["copias_de_outra_fonte"] == 1


def test_copia_cuja_principal_e_de_fonte_fora_do_caso_conta(com_ia, visualizador, tmp_path):  # noqa: F811
    conn, cc = com_ia
    _, principal = _duas_conversas(conn)
    fid = conn.execute(
        "INSERT INTO fontes(tipo, rotulo, caminho, importado_em, fora_em) VALUES ('ufdr', 'fora', 'x', ?, ?)",
        (now_iso(), now_iso()),
    ).lastrowid
    conn.execute("UPDATE audios SET fonte_id = ?, iped_id = NULL WHERE id = ?", (fid, principal))
    conn.commit()
    r = pt.gerar(conn, cc, tmp_path / "f", usuario="u", copiar=False)
    assert _total(Path(r["pasta"])) == r["itens"]  # a principal saiu do caso: a cópia passa a contar
