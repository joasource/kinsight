"""Qual item a resposta aponta quando o mesmo identificador de mensagem está em mais de uma conversa."""

from kinsight.ingest.ufdr_ingestao.comum import SQL_ALVO_RESPOSTA


def _alvo(c, resposta: int) -> int:
    return c.execute(f"SELECT {SQL_ALVO_RESPOSTA} FROM audios WHERE id = ?", (resposta,)).fetchone()[0]


def test_resposta_prefere_a_mensagem_da_propria_conversa(rico):
    """Lista de transmissão: a mesma mensagem, com o mesmo identificador, está em várias conversas."""
    a, b, fonte = rico.execute(
        "SELECT min(conversa_id), max(conversa_id), min(fonte_id) FROM audios WHERE id IN (1, 2, 3, 4, 5, 6)"
    ).fetchone()
    assert a != b
    rico.execute("UPDATE audios SET fonte_id = ?, app = 'whatsapp' WHERE id IN (1, 2, 3)", (fonte,))
    rico.execute("UPDATE audios SET conversa_id = ?, msg_uid = 'MSG1' WHERE id = 1", (a,))
    rico.execute("UPDATE audios SET conversa_id = ?, msg_uid = 'MSG1' WHERE id = 2", (b,))
    rico.execute("UPDATE audios SET conversa_id = ?, resposta_uid = 'MSG1' WHERE id = 3", (b,))
    assert _alvo(rico, 3) == 2
    # Sem a mensagem na própria conversa (resposta a um status), vale a de outra.
    rico.execute("UPDATE audios SET msg_uid = 'OUTRA' WHERE id = 2")
    assert _alvo(rico, 3) == 1
