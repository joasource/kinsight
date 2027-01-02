"""Migrações do banco do caso. Antes de migrar, é feita uma cópia de segurança ao lado do banco."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path

from kinsight.db import _SCHEMA, caminho_do_banco, copia_seguranca, now_iso

_COLUNAS_AUDIOS_V1 = (
    "id, iped_id, nome, ext, sha256, md5, tamanho, duracao, path, evidencia_id, conta_id, conversa_id, origem, "
    "container, ts_utc, ts_epoch, ts_local, ts_fonte, transcricao, confianca, status_transcricao, deleted, carved, "
    "regex_json, sessao, n_ocorrencias, arquivo_local, hash_ok"
)


def migrar_caso(conn: sqlite3.Connection, versao: int) -> None:
    caminho = caminho_do_banco(conn)
    if caminho is not None:
        copia_seguranca(conn, caminho.with_name(f"{caminho.stem}.v{versao}-{datetime.now():%Y%m%d-%H%M%S}.bak"))
    if versao == 1:
        _v1_para_v2(conn)
        conn.execute("VACUUM")  # devolve o espaço das tabelas recriadas
    if versao < 7:
        _coluna(conn, "audios", "transcricao_versao", "TEXT")
    if 8 <= versao < 11:  # "vozes" existe desde a v8; antes disso nasce do schema.sql já com a coluna
        _coluna(conn, "vozes", "fundida_em", "INTEGER")
    if versao < 12:
        _v11_para_v12(conn)
    if versao < 14:  # texto extraído das mídias entra na busca (a tabela extracoes vem do schema.sql)
        _refazer_fts(conn)
    if 8 <= versao < 15:  # voz × remetente (preenchida no próximo agrupamento ou decisão sobre vozes)
        _coluna(conn, "voz_audios", "confere_remetente", "INTEGER")
    if 2 <= versao < 17 and conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'llm_itens'").fetchone():
        _coluna(conn, "llm_itens", "texto_hash", "TEXT")  # preenchida em init_db (preencher_impressoes)
    if versao < 20:  # várias fontes: preenchidas em init_db (marcar_duplicatas)
        _coluna(conn, "audios", "duplicata_de", "INTEGER REFERENCES audios(id) ON DELETE SET NULL")
        _coluna(conn, "audios", "duplicata_criterio", "TEXT")
        _coluna(conn, "conversas", "dialogo_id", "INTEGER")
    if versao < 21:  # fonte fora do caso (kinsight.fontes_ativas)
        for col in ("fora_em", "fora_por", "fora_motivo"):
            _coluna(conn, "fontes", col, "TEXT")
    if versao < 28 and conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'conversa_membros'").fetchone():
        # membros dos grupos pelo banco do WhatsApp (kinsight.ingest.membros_whatsapp)
        for col, tipo in (("origem", "TEXT"), ("entrou_em", "TEXT"), ("saiu_em", "TEXT"), ("como_saiu", "TEXT")):
            _coluna(conn, "conversa_membros", col, tipo)
        _coluna(conn, "conversa_membros", "dono", "INTEGER")
    if 25 <= versao < 30:  # custo do Pergunte à IA; as respostas antigas pelo registro das chamadas
        _custo_perguntas(conn)
    # leitura in-place de zips (retorno da Apple); a tabela fonte_arquivos vem do schema.sql. Roda também na v33: um
    # caso pode ter sido carimbado v33 por uma versão em desenvolvimento sem estas colunas e o schema.sql então caía em
    # "no such column: contentor_id" a cada abertura (_coluna é idempotente).
    if versao < 34:
        _coluna(conn, "anexos", "contentor_id", "INTEGER REFERENCES fonte_arquivos(id) ON DELETE SET NULL")
        _coluna(conn, "anexos", "contentor_offset", "INTEGER")
        _coluna(conn, "anexos", "contentor_tamanho", "INTEGER")
    # v34→v35: anexos.contentor_parte (anexo de e-mail da Apple: parte MIME dentro do .eml lido do zip).
    if versao < 35:
        _coluna(conn, "anexos", "contentor_parte", "TEXT")
    # v35→v36: audios.contentor_id/contentor_offset/contentor_tamanho (áudio dentro de um .tar dentro de um zip).
    if versao < 36:
        _coluna(conn, "audios", "contentor_id", "INTEGER REFERENCES fonte_arquivos(id) ON DELETE SET NULL")
        _coluna(conn, "audios", "contentor_offset", "INTEGER")
        _coluna(conn, "audios", "contentor_tamanho", "INTEGER")
    # v37→v38: anexos.fmt e audios.fmt (preenchidas pela operação ler_formatos).
    if versao < 38:
        _coluna(conn, "anexos", "fmt", "TEXT")
        _coluna(conn, "audios", "fmt", "TEXT")
    # v38→v39: fonte_arquivos.contentor_pai_id/sha512/sha512_google (zip dentro de zip do retorno do Google).
    if versao < 39:
        _coluna(conn, "fonte_arquivos", "contentor_pai_id", "INTEGER REFERENCES fonte_arquivos(id) ON DELETE CASCADE")
        _coluna(conn, "fonte_arquivos", "sha512", "TEXT")
        _coluna(conn, "fonte_arquivos", "sha512_google", "TEXT")
    # v40→v41: acessos_conta.item_id (ação no Gmail ligada ao e-mail).
    if versao < 41:
        _coluna(conn, "acessos_conta", "item_id", "INTEGER REFERENCES audios(id) ON DELETE SET NULL")
    # v41→v42: anexos.contentor_membro e audios.contentor_membro (arquivo que é um membro do zip interno do Google).
    if versao < 42:
        _coluna(conn, "anexos", "contentor_membro", "TEXT")
        _coluna(conn, "audios", "contentor_membro", "TEXT")
    # v42→v43: audios.sha256 e anexos.sha256 em maiúsculas (Apple e Google gravavam em minúsculas, UFDR e IPED em
    # maiúsculas: o mesmo arquivo não casava entre as fontes).
    if versao < 43:
        _sha256_maiusculo(conn)
    # v43→v44: tabela emails (schema.sql), índice do leitor de e-mails; preenchida em init_db.
    # v44→v45: tabela emails_corpo (schema.sql), HTML do e-mail do UFDR; preenchida ao ler os e-mails do UFDR.
    # v47→v48: tabela cruz_chaves (schema.sql), índice de chaves para o cruzamento entre casos; nasce vazia.
    # v46→v47: tabela atividade_aparelho (schema.sql), logs de uso do aparelho no UFDR (ligar/desligar, app, rede);
    # preenchida pela importação do UFDR e por importar_atividade_aparelho.
    # v45→v46: tabelas retornos_google, retorno_arquivos e consultas_google (schema.sql), retorno de dados cadastrais
    # do Google por ofício; preenchidas por importar_google.
    # v39→v40: tabela acessos_conta (schema.sql), acessos às contas Google; preenchida por ler_dados_google.
    # v36→v37: tabela llm_ajustes (schema.sql): ajustes do analista sobre a análise por IA (categoria, menção e resumo).
    # v12→v13: tabela nomes_fonte (schema.sql), preenchida em init_db.
    # v15→v16: tabela fotos_perfil (schema.sql), preenchida na importação do UFDR ou em `kinsight fontes fotos`.
    # v16→v17: coluna llm_itens.texto_hash.
    # v17→v18: tabelas da calibração da IA (ref_*) e glossário (schema.sql).
    # v18→v19: tabelas dos rostos (rosto_*, rostos; schema.sql).
    # v19→v20: audios.duplicata_de/duplicata_criterio e conversas.dialogo_id (várias fontes).
    # v20→v21: fontes.fora_em/fora_por/fora_motivo (fonte fora do caso).
    # v21→v22: tabela rede_visoes (schema.sql), visões salvas da rede de vínculos.
    # v22→v23: tabelas rede_relacoes e rede_papeis (schema.sql), IA na rede de vínculos.
    # v23→v24: tabela midia_itens (schema.sql), preenchida por init_db com a busca das mídias refeita.
    # v24→v25: tabela perguntas_ia (schema.sql), Pergunte à IA no leitor.
    # v25→v26: tabela marcadores (schema.sql), preenchida em init_db com as etiquetas já usadas.
    # v26→v27: tabela videos_exibicao (schema.sql).
    # v27→v28: conversa_membros.origem/entrou_em/saiu_em/como_saiu/dono.
    # v28→v29: índices nas chaves estrangeiras para as tabelas grandes (schema.sql).
    # v29→v30: perguntas_ia.tokens_entrada/tokens_saida/segundos/busca.
    # v30→v31: tabela uso_ia (schema.sql), consumo de IA por chamada; init_db a preenche com o histórico.
    # v31→v32: tabelas identificadores, identificadores_lidos e identificadores_decisoes (schema.sql).
    # v32→v33: tabela fonte_arquivos (schema.sql) e anexos.contentor_id/contentor_offset/contentor_tamanho.
    # v35→v36: audios.contentor_id/contentor_offset/contentor_tamanho.
    # v33→v34: tabela rede_intermediarios (schema.sql), decisão do analista sobre os intermediários da rede.
    # v48→v49: índices parciais ix_audios_md5 e ix_anexos_md5 (schema.sql), para busca rápida por MD5.
    # v49→v50: índices ix_audios_contagens, ix_audios_com_midia, ix_audios_compartilhado e ix_anexos_presenca
    # (schema.sql), os contadores do /api/meta lidos só pelos índices.
    # v50→v51: tabela rede_revisao e gatilhos selo_* (schema.sql), o selo que diz se a rede guardada ainda vale.
    # v51→v52: tabelas senhas e protecoes (schema.sql), arquivo protegido por senha (PDF, Office, zip) e catálogo
    # de senhas do caso (kinsight.midia.protecao); nascem vazias, preenchidas ao processar.
    # v2→v3 … v33→v34 só acrescentam tabelas e índices (schema.sql com IF NOT EXISTS) e colunas (v7, v11, v12,
    # v15, v17, v20, v21, v28, v30, v33): podem rodar com outra tarefa gravando no caso, sem o VACUUM, que exigiria
    # acesso exclusivo ao banco.


def _sha256_maiusculo(conn: sqlite3.Connection) -> None:
    """O conteúdo não muda, só a grafia do hash: sem tirar antes os gatilhos ``*_fmt_au``, o formato já lido
    (``fmt``) seria zerado. O schema.sql os recria em seguida."""
    for tabela in ("audios", "anexos"):
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (tabela,)).fetchone():
            continue
        conn.execute(f"DROP TRIGGER IF EXISTS {tabela}_fmt_au")
        conn.execute(f"UPDATE {tabela} SET sha256 = upper(sha256) WHERE sha256 <> upper(sha256)")


def _custo_perguntas(conn: sqlite3.Connection) -> None:
    """Colunas de custo em perguntas_ia; nas já respondidas, os tokens vêm das chamadas gravadas em sintese_ia
    (chave "pergunta|id" e "pergunta|id|…") e o tempo, de criada_em a respondida_em. A busca fica desconhecida."""
    for col, tipo in (("tokens_entrada", "INTEGER"), ("tokens_saida", "INTEGER"), ("segundos", "REAL")):
        _coluna(conn, "perguntas_ia", col, tipo)
    _coluna(conn, "perguntas_ia", "busca", "TEXT")
    da_pergunta = "FROM sintese_ia s WHERE s.chave = 'pergunta|' || p.id OR s.chave LIKE 'pergunta|' || p.id || '|%'"
    conn.execute(
        f"UPDATE perguntas_ia AS p SET tokens_entrada = (SELECT sum(s.tokens_entrada) {da_pergunta}), "
        f"tokens_saida = (SELECT sum(s.tokens_saida) {da_pergunta}), "
        "segundos = round((julianday(respondida_em) - julianday(criada_em)) * 86400, 1) "
        "WHERE tokens_entrada IS NULL"
    )


_COLUNAS_V12 = {
    "audios": (
        ("tipo", "TEXT NOT NULL DEFAULT 'audio'"),
        ("app", "TEXT"),
        ("origem_id", "TEXT"),
        ("msg_uid", "TEXT"),
        ("remetente", "TEXT"),
        ("remetente_nome", "TEXT"),
        ("de_titular", "INTEGER"),
        ("texto", "TEXT"),
        ("status_msg", "TEXT"),
        ("resposta_uid", "TEXT"),
        ("resposta_id", "INTEGER"),
        ("encaminhada", "INTEGER"),
        ("decodificador", "TEXT"),
        ("estado_origem", "TEXT"),
        ("detalhes", "TEXT"),
    ),
    "contas": (("app", "TEXT"), ("nome", "TEXT")),
    "conversas": (("app", "TEXT"), ("nome", "TEXT")),
}


def _v11_para_v12(conn: sqlite3.Connection) -> None:
    """Mensagens de UFDR: colunas novas (o índice de busca com o texto é refeito na etapa da v14)."""
    for tabela, colunas in _COLUNAS_V12.items():
        for coluna, tipo in colunas:
            _coluna(conn, tabela, coluna, tipo)


def _refazer_fts(conn: sqlite3.Connection) -> None:
    """Recria o índice de busca com as colunas do schema.sql atual (texto v12, midia v14)."""
    _coluna(conn, "audios", "midia", "TEXT")
    fts = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'audios_fts'").fetchone()
    if fts and "midia" not in fts[0]:
        for t in ("audios_ai", "audios_ad", "audios_au"):
            conn.execute(f"DROP TRIGGER IF EXISTS {t}")
        conn.execute("DROP TABLE audios_fts")
        for stmt in _statements(_SCHEMA.read_text(encoding="utf-8")):
            if "audios_fts" in stmt:
                conn.execute(stmt)
        conn.execute("INSERT INTO audios_fts(audios_fts) VALUES ('rebuild')")


def _v1_para_v2(conn: sqlite3.Connection) -> None:
    """Introduz "fontes": audios.fonte_id e chave única (fonte_id, iped_id).

    SQLite não altera restrições UNIQUE: a tabela audios é recriada preservando os IDs,
    de modo que revisões, etiquetas e auditoria continuam apontando para os mesmos itens.
    """
    conn.commit()
    conn.execute("PRAGMA foreign_keys=OFF")
    conn.execute("PRAGMA legacy_alter_table=ON")  # não reescrever as FKs de revisoes/audio_tags
    try:
        conn.execute("BEGIN")
        for t in ("audios_ai", "audios_ad", "audios_au"):
            conn.execute(f"DROP TRIGGER IF EXISTS {t}")
        for i in ("ix_audios_conv_ts", "ix_audios_ts", "ix_audios_sha", "ix_audios_conta"):
            conn.execute(f"DROP INDEX IF EXISTS {i}")
        conn.execute("DROP TABLE IF EXISTS audios_fts")
        conn.execute("ALTER TABLE audios RENAME TO audios_v1")
        for col, tipo in (
            ("estado", "TEXT"),
            ("usuario", "TEXT"),
            ("origem", "TEXT"),
            ("versao", "TEXT"),
            ("tarefa_uid", "TEXT"),
        ):
            conn.execute(f"ALTER TABLE execucoes ADD COLUMN {col} {tipo}")
        conn.execute("UPDATE execucoes SET estado='concluida', origem='cli' WHERE estado IS NULL")
        conn.execute("DROP TABLE IF EXISTS sessoes")
        conn.execute("DROP TABLE IF EXISTS usuarios")
        # Cria as tabelas novas (fontes, audios v2, FTS, gatilhos) dentro da mesma transação.
        for stmt in _statements(_SCHEMA.read_text(encoding="utf-8")):
            conn.execute(stmt)

        n = conn.execute("SELECT count(*) FROM audios_v1").fetchone()[0]
        if n:
            meta = dict(conn.execute("SELECT chave, valor FROM meta").fetchall())
            csv = meta.get("ingestao_csv") or "desconhecido"
            tamanho = Path(csv).stat().st_size if Path(csv).is_file() else None
            cur = conn.execute(
                "INSERT INTO fontes(tipo, caminho, sha256, tamanho, pasta_audios, parametros, itens, importado_em, "
                "importado_por, atualizado_em) VALUES ('iped_csv',?,?,?,?,?,?,?,?,?)",
                (
                    csv,
                    meta.get("ingestao_csv_sha256"),
                    tamanho,
                    meta.get("pasta_audios"),
                    json.dumps({"timezone": meta.get("timezone"), "migrado_de": "v1"}),
                    n,
                    meta.get("ingestao_em") or now_iso(),
                    "migracao",
                    now_iso(),
                ),
            )
            fonte_id = cur.lastrowid
            conn.execute(
                f"INSERT INTO audios(fonte_id, {_COLUNAS_AUDIOS_V1}) SELECT ?, {_COLUNAS_AUDIOS_V1} FROM audios_v1",
                (fonte_id,),
            )
        conn.execute("DROP TABLE audios_v1")
        problemas = conn.execute("PRAGMA foreign_key_check").fetchall()
        if problemas:
            raise RuntimeError(f"Migração v1→v2: {len(problemas)} referências inválidas; nada foi alterado.")
        conn.execute("PRAGMA user_version = 2")
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.execute("PRAGMA legacy_alter_table=OFF")
        conn.execute("PRAGMA foreign_keys=ON")


def _coluna(conn: sqlite3.Connection, tabela: str, coluna: str, tipo: str) -> None:
    """ALTER TABLE … ADD COLUMN idempotente (a v1→v2 já recria "audios" com o esquema atual).

    Tabela que ainda não existe fica como está: o schema.sql a cria em seguida já com a coluna. Sem isso, um banco
    v2–v11 (anterior à tabela "anexos", da v12) não abria: "no such table: anexos" nas colunas da v34.
    """
    existentes = {r[1] for r in conn.execute(f"PRAGMA table_info({tabela})")}
    if existentes and coluna not in existentes:
        conn.execute(f"ALTER TABLE {tabela} ADD COLUMN {coluna} {tipo}")


def _statements(script: str) -> list[str]:
    """Divide um script SQL em comandos (respeitando corpos de gatilho BEGIN … END;)."""
    out, atual = [], ""
    for linha in script.splitlines(keepends=True):
        if linha.lstrip().startswith("--"):
            continue
        atual += linha
        if sqlite3.complete_statement(atual):
            if atual.strip():
                out.append(atual.strip())
            atual = ""
    return out
