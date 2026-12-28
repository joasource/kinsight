#!/usr/bin/env python3
"""Servidor para os testes de navegador (web/e2e): python scripts/servidor_e2e.py [--porta 8799]

Monta, numa pasta temporária, uma instalação só com dados SINTÉTICOS (os mesmos geradores da suíte do pytest):
usuário `admin` e usuário `analista`, e o caso "Caso E2E" com duas fontes, um UFDR de Android e um CSV do IPED.
Depois sobe o servidor de verdade (a mesma aplicação do `kinsight servir`), que entrega a interface construída
em src/kinsight/api/static (rode `npm run build` antes). Nada da instalação real da máquina é lido ou gravado.
Como na suíte do pytest, o contrato da API fica em modo estrito: campo fora do modelo de resposta vira erro 500,
que os testes de navegador acusam.

O Playwright (web/playwright.config.ts) chama este script sozinho; à mão, serve para abrir a interface com o caso
sintético: http://127.0.0.1:8799, admin / senha-forte-123.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))  # os geradores sintéticos ficam em tests/

SENHA = "senha-forte-123"


def preparar_pacote_resultados(caso, destino: Path) -> None:
    """Pacote de resultados "vindo de outro computador" para o teste de Levar resultados: uma versão de transcrição
    que o caso já tem com texto diferente (conflito) e um vetor de voz que ele não tem (novo, chega sem agrupar).
    Sai de uma cópia do banco, para o caso do teste (e os outros testes) não mudarem por causa do pacote."""
    from kinsight import resultados
    from kinsight.casos import abrir_caso
    from kinsight.db import connect, copia_seguranca, now_iso

    trabalho = Path(tempfile.mkdtemp(prefix="kinsight-e2e-pacote-"))
    conn = abrir_caso(caso)
    try:
        item = conn.execute(
            "SELECT id FROM audios WHERE fonte_id = (SELECT min(id) FROM fontes) ORDER BY id"
        ).fetchone()[0]
        outro = conn.execute("SELECT id FROM audios WHERE id != ? ORDER BY id", (item,)).fetchone()[0]
        conn.execute(
            "INSERT INTO transcricoes(audio_id, versao, texto, criado_em) "
            "VALUES (?, 'whisper:large-v3', 'texto daqui', ?)",
            (item, now_iso()),
        )
        conn.commit()
        copia = trabalho / "copia-do-outro-computador" / "caso.db"
        copia_seguranca(conn, copia)
    finally:
        conn.close()
    outra = connect(copia)
    try:
        outra.execute("UPDATE transcricoes SET texto = 'texto de lá' WHERE versao = 'whisper:large-v3'")
        outra.execute(
            "INSERT INTO voz_vetores(audio_id, modelo, vetor, fala_s, situacao, criado_em) "
            "VALUES (?, 'm', ?, 1, 'ok', ?)",
            (outro, bytes(range(16)), now_iso()),
        )
        outra.commit()
        r = resultados.exportar(
            outra, trabalho / "saida-do-outro-computador", ["transcricoes", "vozes"], caso="Caso E2E"
        )
    finally:
        outra.close()
    destino.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(r["arquivo"], destino)
    shutil.rmtree(trabalho, ignore_errors=True)


def _biometria(conn) -> None:
    """Pessoa E2E confirmada pela voz (dois áudios) e pelo rosto (um anexo com arquivo, com recorte de verdade)."""
    import numpy as np

    from kinsight.db import now_iso
    from kinsight.midia import pasta_do_caso
    from kinsight.rostos.motor import jpeg

    pessoa = conn.execute("SELECT id FROM entidades WHERE nome = 'Pessoa E2E'").fetchone()
    if pessoa is None:
        return
    agora = now_iso()
    audios = [r[0] for r in conn.execute("SELECT id FROM audios WHERE tipo = 'audio' ORDER BY id LIMIT 2")]
    if audios:
        voz = conn.execute(
            "INSERT INTO vozes(rotulo, n_audios, entidade_id, estado, criado_em, atualizado_em) "
            "VALUES ('Voz 1', ?, ?, 'confirmada', ?, ?)",
            (len(audios), pessoa[0], agora, agora),
        ).lastrowid
        conn.executemany(
            "INSERT INTO voz_audios(audio_id, voz_id, similaridade) VALUES (?, ?, 0.9)", [(a, voz) for a in audios]
        )
        # uma voz que ninguém identificou, para a página Vozes do pacote com os grupos da IA
        outro = conn.execute(
            "SELECT id FROM audios WHERE tipo = 'audio' AND id NOT IN (SELECT audio_id FROM voz_audios) ORDER BY id"
        ).fetchone()
        if outro:
            solta = conn.execute(
                "INSERT INTO vozes(rotulo, n_audios, estado, criado_em, atualizado_em) "
                "VALUES ('Voz 2', 1, 'sem_identidade', ?, ?)",
                (agora, agora),
            ).lastrowid
            conn.execute("INSERT INTO voz_audios(audio_id, voz_id, similaridade) VALUES (?, ?, 0.8)", (outro[0], solta))
    anexo = conn.execute(
        "SELECT x.id FROM anexos x JOIN audios a ON a.id = x.audio_id WHERE x.arquivo_local IS NOT NULL "
        "AND a.conversa_id IS NOT NULL ORDER BY x.id LIMIT 1"
    ).fetchone()
    if anexo:
        arq = conn.execute(
            "INSERT INTO rosto_arquivos(sha256, motor, tipo, status, n_rostos, criado_em) "
            "VALUES (?, 'e2e:1', 'imagem', 'ok', 1, ?)",
            ("e2" * 32, agora),
        ).lastrowid
        conn.execute("INSERT INTO rosto_origens(arquivo_id, anexo_id) VALUES (?, ?)", (arq, anexo[0]))
        rosto = conn.execute(
            "INSERT INTO rostos(arquivo_id, seq, caixa, deteccao, lado_px, qualidade, vetor) "
            "VALUES (?, 1, '[0,0,1,1]', 0.99, 120, 'boa', ?)",
            (arq, np.full(4, 0.5, np.float32).tobytes()),
        ).lastrowid
        relativo = f"midia/rostos/e2/r{rosto}.jpg"
        destino = pasta_do_caso(conn) / relativo
        destino.parent.mkdir(parents=True, exist_ok=True)
        sha = jpeg(np.full((32, 32, 3), 120, np.uint8), destino)
        conn.execute("UPDATE rostos SET recorte = ?, recorte_sha256 = ? WHERE id = ?", (relativo, sha, rosto))
        grupo = conn.execute(
            "INSERT INTO rosto_grupos(rotulo, n_rostos, n_arquivos, entidade_id, estado, criado_em, atualizado_em) "
            "VALUES ('Rosto 1', 1, 1, ?, 'confirmada', ?, ?)",
            (pessoa[0], agora, agora),
        ).lastrowid
        conn.execute("INSERT INTO rosto_membros(rosto_id, grupo_id, similaridade) VALUES (?, ?, 0.9)", (rosto, grupo))
    _rostos_semelhantes(conn)
    _documento_rosto(conn)
    conn.commit()


def _documento_rosto(conn) -> None:
    """Para as sugestões de documento: um grupo sem identidade cujo rosto está numa imagem de identidade, com a
    sugestão gravada sem nome (o nome é lido na hora). A imagem é própria e vai no último item de texto sem anexo:
    os anexos que já existem são dos outros testes."""
    import numpy as np

    from kinsight.anexos_io import referencia_da_linha
    from kinsight.db import now_iso
    from kinsight.midia import pasta_do_caso
    from kinsight.rostos.motor import jpeg

    base = conn.execute(
        "SELECT * FROM anexos WHERE tipo = 'imagem' AND arquivo_local IS NOT NULL ORDER BY id LIMIT 1"
    ).fetchone()
    item = conn.execute(
        "SELECT max(id) FROM audios WHERE tipo = 'texto' AND conversa_id IS NOT NULL AND duplicata_de IS NULL "
        "AND id NOT IN (SELECT audio_id FROM anexos)"
    ).fetchone()[0]
    if base is None or item is None:
        return
    origem = Path(referencia_da_linha(conn, base).arquivo)
    shutil.copyfile(origem, origem.with_name("identidade.jpg"))
    anexo = conn.execute(
        "INSERT INTO anexos(audio_id, seq, tipo, nome, mime, arquivo_local) "
        "VALUES (?, 1, 'imagem', 'identidade.jpg', 'image/jpeg', ?)",
        (item, str(Path(base["arquivo_local"]).with_name("identidade.jpg"))),
    ).lastrowid
    agora = now_iso()
    conn.execute(
        "INSERT INTO extracoes(anexo_id, tipo, versao, status, texto, em_uso, criado_em) "
        "VALUES (?, 'ocr', 'e2e:1', 'ok', ?, 1, ?)",
        (anexo, "CARTEIRA DE IDENTIDADE\nNOME\nFULANA EXEMPLO SINTÉTICA\nFILIAÇÃO", agora),
    )
    arq = conn.execute(
        "INSERT INTO rosto_arquivos(sha256, motor, tipo, status, n_rostos, criado_em) "
        "VALUES (?, 'e2e:1', 'imagem', 'ok', 1, ?)",
        ("e9" * 32, agora),
    ).lastrowid
    conn.execute("INSERT INTO rosto_origens(arquivo_id, anexo_id) VALUES (?, ?)", (arq, anexo))
    rosto = conn.execute(
        "INSERT INTO rostos(arquivo_id, seq, caixa, deteccao, lado_px, qualidade, vetor) "
        "VALUES (?, 1, '[0,0,1,1]', 0.99, 120, 'boa', ?)",
        (arq, np.array([0.5, 0.5, -0.5, -0.5], np.float32).tobytes()),
    ).lastrowid
    relativo = f"midia/rostos/e9/r{rosto}.jpg"
    destino = pasta_do_caso(conn) / relativo
    destino.parent.mkdir(parents=True, exist_ok=True)
    sha = jpeg(np.full((32, 32, 3), 90, np.uint8), destino)
    conn.execute("UPDATE rostos SET recorte = ?, recorte_sha256 = ? WHERE id = ?", (relativo, sha, rosto))
    grupo = conn.execute(
        "INSERT INTO rosto_grupos(rotulo, n_rostos, n_arquivos, capa_id, estado, criado_em, atualizado_em) "
        "VALUES ('Rosto 2', 1, 1, ?, 'sem_identidade', ?, ?)",
        (rosto, agora, agora),
    ).lastrowid
    conn.execute("INSERT INTO rosto_membros(rosto_id, grupo_id, similaridade) VALUES (?, ?, 0.9)", (rosto, grupo))
    conn.execute(
        "INSERT INTO rosto_sugestoes(grupo_id, tipo, rosto_id, justificativa, estado, criado_em) "
        "VALUES (?, 'documento', ?, 'Rosto numa imagem que parece documento de identidade.', 'sugerida', ?)",
        (grupo, rosto, agora),
    )


def _rostos_semelhantes(conn) -> None:
    """Para o filtro por rosto: o rosto da Pessoa E2E numa imagem e um diferente em outro anexo (sem grupo)."""
    import numpy as np

    from kinsight.db import now_iso
    from kinsight.midia import pasta_do_caso
    from kinsight.rostos.motor import jpeg

    livres = conn.execute(
        "SELECT x.id FROM anexos x JOIN audios a ON a.id = x.audio_id "
        "WHERE x.arquivo_local IS NOT NULL AND a.conversa_id IS NOT NULL AND a.duplicata_de IS NULL "
        "AND x.id NOT IN (SELECT anexo_id FROM rosto_origens WHERE anexo_id IS NOT NULL) "
        "GROUP BY a.id ORDER BY min(x.tipo != 'imagem'), min(x.id) LIMIT 2"
    ).fetchall()
    igual, outro = [0.5, 0.5, 0.5, 0.5], [0.5, -0.5, 0.5, -0.5]
    for n, (anexo, vetor) in enumerate(zip(livres, (igual, outro), strict=False)):
        arq = conn.execute(
            "INSERT INTO rosto_arquivos(sha256, motor, tipo, status, n_rostos, criado_em) "
            "VALUES (?, 'e2e:1', 'imagem', 'ok', 1, ?)",
            (f"e{n + 3}" * 32, now_iso()),
        ).lastrowid
        conn.execute("INSERT INTO rosto_origens(arquivo_id, anexo_id) VALUES (?, ?)", (arq, anexo[0]))
        rosto = conn.execute(
            "INSERT INTO rostos(arquivo_id, seq, caixa, deteccao, lado_px, qualidade, vetor) "
            "VALUES (?, 1, '[0.1,0.1,0.9,0.9]', 0.99, 120, 'boa', ?)",
            (arq, np.asarray(vetor, np.float32).tobytes()),
        ).lastrowid
        relativo = f"midia/rostos/e2/r{rosto}.jpg"
        destino = pasta_do_caso(conn) / relativo
        destino.parent.mkdir(parents=True, exist_ok=True)
        sha = jpeg(np.full((32, 32, 3), 90, np.uint8), destino)
        conn.execute("UPDATE rostos SET recorte = ?, recorte_sha256 = ? WHERE id = ?", (relativo, sha, rosto))


def _imagens_reais(conn) -> None:
    """As imagens do caso sintético viram JPEG de verdade (o ffmpeg precisa decodificá-las para fazer a miniatura); o
    SHA-256 e o tamanho acompanham, para a cópia do pacote seguir conferindo com a extração."""
    import numpy as np

    from kinsight.anexos_io import referencia_da_linha
    from kinsight.rostos.motor import jpeg

    for x in conn.execute("SELECT * FROM anexos WHERE tipo = 'imagem' AND arquivo_local IS NOT NULL").fetchall():
        origem = referencia_da_linha(conn, x)
        if not origem.arquivo:
            continue
        quadro = np.zeros((480, 640, 3), np.uint8)
        quadro[:, :, 1] = 90 + 10 * (x["id"] % 10)
        destino = Path(origem.arquivo)
        sha = jpeg(quadro, destino)
        tamanho = destino.stat().st_size
        conn.execute("UPDATE anexos SET sha256 = ?, hash_ok = 1, tamanho = ? WHERE id = ?", (sha, tamanho, x["id"]))
    conn.commit()


def _ia_do_pacote(conn) -> None:
    """Dados para os filtros de IA do Explorador portátil (21.4, 3c): uma categoria e uma decisão da Triagem no item
    analisado, uma imagem em que a IA de visão viu uma arma e a voz de dois áudios (uma confere com o remetente, a outra
    não)."""
    item = conn.execute("SELECT audio_id FROM llm_itens ORDER BY relevancia DESC, audio_id LIMIT 1").fetchone()
    if item:
        conn.execute(
            "UPDATE llm_itens SET categorias = '[\"armas\"]', triagem = 'confirmado' WHERE audio_id = ?", (item[0],)
        )
    anexo = conn.execute(
        "SELECT x.id, x.audio_id FROM anexos x JOIN audios a ON a.id = x.audio_id WHERE a.conversa_id IS NOT NULL "
        "ORDER BY x.id LIMIT 1"
    ).fetchone()
    if anexo:
        conn.execute(
            "INSERT INTO midia_itens (audio_id, anexo_id, categoria, detalhe) VALUES (?, ?, 'arma', 'arma na mesa')",
            (anexo["audio_id"], anexo["id"]),
        )
    if item:  # a revisão do analista (relevância própria e verificado) e o texto extraído (OCR) da imagem
        conn.execute(
            "INSERT OR REPLACE INTO revisoes (audio_id, relevancia, verificado, usuario, atualizado_em) "
            "VALUES (?, 2, 1, 'e2e', '2024-01-01T00:00:00Z')",
            (item[0],),
        )
    if anexo:
        conn.execute(
            "INSERT INTO extracoes (anexo_id, tipo, versao, status, texto, criado_em) "
            "VALUES (?, 'ocr', 'tesseract:5', 'ok', 'Texto do OCR E2E', '2024-01-01T00:00:00Z')",
            (anexo["id"],),
        )
    conn.execute(  # um hash conhecido, para o teste do filtro por arquivo
        "UPDATE audios SET sha256 = ? WHERE id = (SELECT min(id) FROM audios WHERE conversa_id IS NOT NULL)",
        ("00112233445566778899aabbccddeeff00112233445566778899aabbccddeeff",),
    )
    itens = [r[0] for r in conn.execute("SELECT id FROM audios WHERE conversa_id IS NOT NULL ORDER BY id LIMIT 3")]
    conn.execute(  # um marcador com cor e comentário, em dois itens (e o terceiro sem marcador)
        "INSERT OR REPLACE INTO marcadores (nome, cor, comentario, tecla, criado_por, criado_em) "
        "VALUES ('Marcador E2E', '#C80000', 'Comentário do marcador E2E', '1', 'e2e', '2024-01-01T00:00:00Z')"
    )
    conn.executemany(
        "INSERT OR IGNORE INTO audio_tags (audio_id, tag) VALUES (?, 'Marcador E2E')", [(i,) for i in itens[:2]]
    )
    for n, (audio,) in enumerate(conn.execute("SELECT audio_id FROM voz_audios ORDER BY audio_id LIMIT 2").fetchall()):
        conn.execute("UPDATE voz_audios SET confere_remetente = ? WHERE audio_id = ?", (1 - n, audio))
    conn.commit()


def _videos_reais(conn) -> None:
    """As imagens do caso sintético viram vídeos de 1 s em MP4 (o contêiner dos vídeos de celular, o que o leitor toca)
    com VP9: o Chromium do Playwright não tem H.264, e o VP9 o exportador leva como está, sem cópia de exibição."""
    from kinsight.anexos_io import referencia_da_linha

    for x in conn.execute("SELECT * FROM anexos WHERE tipo = 'imagem' AND arquivo_local IS NOT NULL").fetchall():
        origem = referencia_da_linha(conn, x)
        if not origem.arquivo:
            continue
        destino = Path(origem.arquivo).with_suffix(".mp4")
        subprocess.run(
            [
                *["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=160x120:rate=10:duration=1"],
                *["-c:v", "libvpx-vp9", "-pix_fmt", "yuv420p", str(destino)],
            ],
            check=True,
        )
        dados = destino.read_bytes()
        conn.execute(
            "UPDATE anexos SET tipo = 'video', mime = 'video/mp4', nome = ?, arquivo_local = ?, sha256 = ?, "
            "hash_ok = 1, tamanho = ? WHERE id = ?",
            (destino.name, str(destino), hashlib.sha256(dados).hexdigest(), len(dados), x["id"]),
        )
        conn.execute("UPDATE audios SET tipo = 'video' WHERE id = ? AND tipo = 'imagem'", (x["audio_id"],))
    conn.commit()


def preparar_portatil(caso, destino: Path) -> None:
    """O Caso portátil do caso sintético, gerado em ``destino/pacote/``: o teste de navegador o abre por file://."""
    from kinsight import entidades, identificadores
    from kinsight.casos import abrir_caso, ler_config
    from kinsight.db import now_iso
    from kinsight.export import portatil

    shutil.rmtree(destino, ignore_errors=True)
    conn = abrir_caso(caso)
    try:
        # uma pessoa ligada à primeira conversa com telefone (módulo Pessoas)
        numero = conn.execute("SELECT numero FROM conversas WHERE numero IS NOT NULL ORDER BY id").fetchone()
        if numero:
            entidades.criar(
                conn, "pessoa", "Pessoa E2E", usuario="e2e", alvo=True, ids=[("telefone", numero[0])], descricao="Alvo"
            )
            conn.commit()
        imp = conn.execute(
            "INSERT INTO pix_importacoes (arquivo, sha256, registros, importado_em) VALUES ('pix.csv', 'e2e', 1, ?)",
            (now_iso(),),
        ).lastrowid
        conn.execute(  # módulo Financeiro
            "INSERT INTO pix_chaves (importacao_id, chave, tipo_chave, nome, cpf_cnpj, instituicao, eventos, bruto) "
            "VALUES (?, 'chave-pix-e2e@exemplo.com', 'EMAIL', 'Titular PIX E2E', '12345678909', '00000000', "
            "'[]', '{}')",
            (imp,),
        )
        conn.commit()
        item = conn.execute("SELECT id, conversa_id FROM audios WHERE conversa_id IS NOT NULL ORDER BY id").fetchone()
        conn.execute(  # módulo Síntese da IA
            "INSERT INTO fatos (chave, tipo, descricao, valor, valor_num, conversa_id, audio_id, estado, criado_em) "
            "VALUES ('e2e-fato', 'transacao', 'Fato E2E de pagamento', 'R$ 1.000', 1000, ?, ?, 'sugerido', ?)",
            (item["conversa_id"], item["id"], now_iso()),
        )
        # Temas, fios e dossiês (só no pacote do caso inteiro): um de cada, ligados ao mesmo item do fato
        # (todas as conversas ficam "analisadas": o leitor só mostra por padrão as analisadas quando alguma é)
        for (primeiro,) in conn.execute(
            "SELECT min(id) FROM audios WHERE conversa_id IS NOT NULL GROUP BY conversa_id"
        ).fetchall():
            conn.execute(
                "INSERT OR REPLACE INTO llm_itens (audio_id, relevancia, categorias, resumo, atualizado_em) "
                "VALUES (?, ?, '[]', ?, ?)",
                (primeiro, 3 if primeiro == item["id"] else 1, "Resumo E2E do item", now_iso()),
            )
        tema = conn.execute(
            "INSERT INTO temas (nome, descricao, nome_origem, n_audios, criado_em) "
            "VALUES ('Tema E2E', 'Descrição do tema', 'llm', 1, ?)",
            (now_iso(),),
        ).lastrowid
        conn.execute("INSERT INTO tema_audios (tema_id, audio_id, similaridade) VALUES (?, ?, 0.9)", (tema, item["id"]))
        conn.execute(
            "INSERT INTO fios (conversa_id, texto, texto_norm, situacao, estado, audio_inicio, atualizado_em) "
            "VALUES (?, 'Fio E2E pendente', 'fio e2e pendente', 'aberto', 'pendente', ?, ?)",
            (item["conversa_id"], item["id"], now_iso()),
        )
        conn.execute(
            "INSERT OR REPLACE INTO dossies (conversa_id, conteudo, entrada_hash, modelo, itens, gerado_em) "
            "VALUES (?, ?, 'e2e', 'modelo-e2e', 1, ?)",
            (
                item["conversa_id"],
                json.dumps(
                    {
                        "sintese": [{"texto": "Dossiê E2E da conversa", "audios": [item["id"]]}],
                        "pessoas": [],
                        "cronologia": [],
                        "pontos_atencao": [],
                        "periodo": "2024",
                    }
                ),
                now_iso(),
            ),
        )
        conn.commit()
        # módulo Rede: uma visão com filtro (a rede dela vai à parte) e outra igual à rede inteira
        from kinsight.rede import saidas as rede_saidas
        from kinsight.rede import visoes as rede_visoes

        rede_visoes.criar(
            conn, "Visão E2E do período", rede_saidas.estado_padrao() | {"filtros": {"de": "2000-01-01"}}, None
        )
        rede_visoes.criar(conn, "Visão E2E inteira", rede_saidas.estado_padrao(), None)
        # IA da rede: um relacionamento (Amigo–Aparelho 2) e o papel do Amigo, que o pacote leva (caso inteiro)
        from kinsight import rede as rede_mod
        from kinsight.query import Filtros

        grafo = rede_mod.rede(conn, ler_config(conn).timezone, Filtros(), 3, rede_mod.aparelhos_separaveis(conn))
        por_nome = {n["label"]: n["id"] for n in grafo["nos"]}
        a, b = sorted((por_nome["Amigo"], por_nome["Aparelho 2"]))
        citado = conn.execute("SELECT id FROM audios WHERE conversa_id IS NOT NULL ORDER BY id LIMIT 1").fetchone()[0]
        relacao = {
            "sintese": [{"texto": "Relação E2E descrita pela IA", "itens": [citado]}],
            "natureza": [{"texto": "Social", "tipo": "social", "itens": [citado]}],
            "marcos": [],
            "assuntos": [],
            "pontos_atencao": [],
            "periodo": "2024",
            "rotulos": {"a": "Amigo", "b": "Aparelho 2"},
            "contexto": [],
            "amostra": None,
            "ligacoes": 0,
            "sem_fonte": 0,
        }
        conn.execute(
            "INSERT INTO rede_relacoes(a, b, conteudo, entrada_hash, modelo, estado, gerado_em) "
            "VALUES (?, ?, ?, 'e2e', 'modelo-e2e', 'sugestao', ?)",
            (a, b, json.dumps(relacao), now_iso()),
        )
        metricas = {"grau": 1, "itens": 2, "ligacoes": 0, "intermediacao": 0, "posicao_intermediacao": None}
        metricas |= {"pessoas": 3, "comunidade": None, "membros_comunidade": None, "ponte_para": []}
        papel = {"candidatos": [], "evidencias": {}, "rotulo": "Amigo", "metricas": metricas}
        papel |= {"evidencias_lidas": 0, "evidencias_total": 0}
        conn.execute(
            "INSERT INTO rede_papeis(no, conteudo, entrada_hash, modelo, estado, gerado_em) "
            "VALUES (?, ?, 'e2e', 'modelo-e2e', 'sugestao', ?)",
            (por_nome["Amigo"], json.dumps(papel), now_iso()),
        )
        conn.commit()
        identificadores.atualizar(conn)  # módulo Identificadores
        for (item,) in conn.execute(
            "SELECT id FROM audios WHERE conversa_id IS NOT NULL ORDER BY id LIMIT 2"
        ).fetchall():
            conn.execute(
                "INSERT INTO identificadores (audio_id, tipo, valor, valor_norm, campo, inicio, fim) "
                "VALUES (?, 'cpf', '123.456.789-09', '12345678909', 'texto', 0, 14)",
                (item,),
            )
        conn.commit()
        _biometria(conn)  # módulo Vozes e rostos: uma pessoa confirmada pela voz e pelo rosto
        _ia_do_pacote(conn)  # filtros de IA do Explorador: categoria, Triagem, na imagem e voz × remetente
        _imagens_reais(conn)
        # Busca por item: uma palavra no FIM de uma mensagem longa (a prévia de 120 caracteres não a alcança)
        conn.execute(
            "UPDATE audios SET texto = texto || ' ' || ? || ' ' || ? WHERE id = (SELECT min(id) FROM audios "
            "WHERE tipo = 'texto' AND texto = 'Oi, tudo bem?')",  # uma mensagem que nenhum outro teste usa
            ("trecho longo " * 25, "sentinelafimlongo"),
        )
        conn.commit()
        portatil.gerar(conn, ler_config(conn), destino, usuario="e2e", nome="pacote")
        # os outros modos de mídia: só miniaturas (a galeria mostra a miniatura e não há original) e sem as imagens
        portatil.gerar(conn, ler_config(conn), destino, usuario="e2e", nome="pacote-miniaturas", midia="miniaturas")
        portatil.gerar(
            conn,
            ler_config(conn),
            destino,
            usuario="e2e",
            nome="pacote-sem-imagem",
            tipos_midia=["figurinha", "video", "audio", "documento", "outros"],
        )
        # só alguns módulos: o menu não mostra (nem esmaecido) o que não foi escolhido
        portatil.gerar(
            conn,
            ler_config(conn),
            destino,
            usuario="e2e",
            nome="pacote-enxuto",
            modulos=["conversas", "integridade", "painel"],
        )
        # com a camada dos grupos de rosto e de voz (só a predefinição Equipe a leva): as páginas Rostos e Vozes
        from kinsight.export.leitor.recorte import TODAS, Recorte

        portatil.gerar(
            conn,
            ler_config(conn),
            destino,
            usuario="e2e",
            nome="pacote-grupos",
            recorte=Recorte(camadas=[*TODAS, "biometria_grupos"]),
        )
        # o mesmo caso com senha (sem mídia): o teste de navegador digita a senha e abre as duas páginas
        portatil.gerar(
            conn, ler_config(conn), destino, usuario="e2e", nome="pacote-senha", copiar=False, senha="senha-e2e"
        )
        # as imagens viram vídeo de verdade só enquanto este pacote é gerado: o servidor ao vivo usa o mesmo caso
        antes = conn.execute("SELECT * FROM anexos WHERE tipo = 'imagem'").fetchall()
        tipos = conn.execute("SELECT tipo, id FROM audios WHERE tipo = 'imagem'").fetchall()
        _videos_reais(conn)
        portatil.gerar(conn, ler_config(conn), destino, usuario="e2e", nome="pacote-video")
        conn.executemany(
            "UPDATE anexos SET tipo = :tipo, mime = :mime, nome = :nome, arquivo_local = :arquivo_local, "
            "sha256 = :sha256, hash_ok = :hash_ok, tamanho = :tamanho WHERE id = :id",
            [dict(x) for x in antes],
        )
        conn.executemany("UPDATE audios SET tipo = ? WHERE id = ?", [tuple(x) for x in tipos])
        conn.commit()
    finally:
        conn.close()


def _respostas_a_midia(conn) -> None:
    """Uma resposta a uma foto e outra a um vídeo no mesmo caso (a citação mostra a miniatura da mídia respondida)."""
    for tipo in ("imagem", "video"):
        alvo = conn.execute(
            "SELECT a.id, a.conversa_id FROM audios a WHERE a.tipo = ? AND a.conversa_id IS NOT NULL "
            "AND EXISTS (SELECT 1 FROM anexos x WHERE x.audio_id = a.id) ORDER BY a.id LIMIT 1",
            (tipo,),
        ).fetchone()
        if not alvo:
            continue
        resp = conn.execute(
            "SELECT id FROM audios WHERE conversa_id = ? AND tipo = 'texto' AND resposta_id IS NULL "
            "AND ts_epoch > (SELECT ts_epoch FROM audios WHERE id = ?) ORDER BY ts_epoch LIMIT 1",
            (alvo["conversa_id"], alvo["id"]),
        ).fetchone()
        if resp:
            conn.execute("UPDATE audios SET resposta_id = ? WHERE id = ?", (alvo["id"], resp["id"]))


def _texto_enorme(conn) -> None:
    """O contrato do grupo com texto maior que o limite da tela, e uma palavra só no fim (a parte cortada)."""
    from kinsight.db import now_iso
    from kinsight.midia.corte import LIMITE_TEXTO_TELA

    anexo = conn.execute("SELECT id, audio_id FROM anexos WHERE nome = 'contrato.pdf' ORDER BY id").fetchone()
    texto = "cláusula do contrato sintético\n" * (LIMITE_TEXTO_TELA // 20) + "xilofonecortado"
    conn.execute(
        "INSERT INTO extracoes (anexo_id, tipo, versao, status, texto, em_uso, criado_em) "
        "VALUES (?, 'documento', 'pdftotext:e2e', 'ok', ?, 1, ?)",
        (anexo["id"], texto, now_iso()),
    )
    conn.execute("UPDATE audios SET midia = ? WHERE id = ?", (texto, anexo["audio_id"]))


def _tipo_de_imagem(conn) -> None:
    """Uma imagem descrita pela IA de visão como comprovante e captura de tela, para o filtro "Tipo de imagem".
    Só a extração: sem mexer em ``audios.midia``, a busca e as contagens de texto dos outros testes não mudam."""
    from kinsight.db import now_iso

    anexo = conn.execute(
        "SELECT x.id FROM anexos x JOIN audios a ON a.id = x.audio_id WHERE x.tipo = 'imagem' AND a.tipo = 'imagem' "
        "AND a.conversa_id IS NOT NULL AND a.duplicata_de IS NULL "
        "AND NOT EXISTS (SELECT 1 FROM extracoes e WHERE e.anexo_id = x.id AND e.tipo = 'descricao') "
        "ORDER BY x.id LIMIT 1"
    ).fetchone()
    conn.execute(
        "INSERT INTO extracoes (anexo_id, tipo, versao, status, texto, dados, em_uso, criado_em) "
        "VALUES (?, 'descricao', 'ollama:visao:e2e', 'ok', 'Comprovante sintético na tela de um aplicativo.', ?, 1, ?)",
        (anexo["id"], '{"tipo_imagem": "comprovante", "captura_de_tela": true, "itens": []}', now_iso()),
    )
    conn.commit()


def _fonte_google(cfg, inst, caso, pasta: Path) -> None:
    """Retorno do Google só com os dados cadastrais (sem itens: as contagens dos outros testes não mudam). O Gmail
    vai num caso à parte (``_caso_gmail``)."""
    from tests.google_sintetico import gerar_dados

    from kinsight import tarefas
    from kinsight.casos import abrir_caso

    gerar_dados(pasta / "google")
    next((pasta / "google").glob("*.pdf")).unlink()  # o PDF sintético é só texto: o pdftotext não o abre
    conn = abrir_caso(caso)
    try:
        t = tarefas.criar(
            inst,
            caso,
            conn,
            "importar_google",
            {"pasta": str(pasta / "google"), "demais": "depois"},
            usuario="e2e",
            origem="cli",
        )
    finally:
        conn.close()
    fim = tarefas.executar(cfg, t["id"])
    if fim["estado"] != "concluida":
        raise SystemExit(f"importar_google não concluiu: {fim}")


def _caso_gmail(cfg, inst, pasta: Path, leitor: Path | None = None) -> None:
    """Segundo caso, só com o retorno do Google com Gmail, Drive e backups: nada entra nas contagens do "Caso E2E"."""
    from tests.google_sintetico import (
        gerar_dados,
        internos_atividade,
        internos_backup,
        internos_dados,
        internos_drive,
        internos_gmail,
    )

    from kinsight import tarefas
    from kinsight.casos import abrir_caso, criar_caso

    caso = criar_caso(cfg, inst, "Caso Gmail")
    atividade = {n: d for n, d in internos_atividade().items() if ".MyActivity." in n}
    gerar_dados(pasta / "gmail", internos_dados() | internos_gmail() | internos_drive() | internos_backup() | atividade)
    next((pasta / "gmail").glob("*.pdf")).unlink()
    conn = abrir_caso(caso)
    try:
        t = tarefas.criar(
            inst,
            caso,
            conn,
            "importar_google",
            {"pasta": str(pasta / "gmail"), "demais": "agora", "backup": "agora"},
            usuario="e2e",
            origem="cli",
        )
    finally:
        conn.close()
    fim = tarefas.executar(cfg, t["id"])
    if fim["estado"] != "concluida":
        raise SystemExit(f"importar_google (Gmail) não concluiu: {fim}")
    if leitor:
        _leitor_google(caso, leitor)


def _caso_aparelho(cfg, inst, pasta: Path) -> None:
    """Caso só com um aparelho de registros de atividade (ligar/desligar, uso de apps, notificação, Bluetooth, rede)."""
    from tests.ufdr_sintetico import gerar_ufdr_atividade

    from kinsight import tarefas
    from kinsight.casos import abrir_caso, criar_caso

    caso = criar_caso(
        cfg, inst, "Retorno Aparelho"
    )  # depois de "Caso E2E" na ordem por nome: o padrão segue sendo o dele
    ufdr = gerar_ufdr_atividade(pasta / "aparelho")
    conn = abrir_caso(caso)
    try:
        t = tarefas.criar(
            inst, caso, conn, "importar_ufdr", {"ufdr": str(ufdr), "rotulo": "Aparelho 1"}, usuario="e2e", origem="cli"
        )
    finally:
        conn.close()
    fim = tarefas.executar(cfg, t["id"])
    if fim["estado"] != "concluida":
        raise SystemExit(f"importar_ufdr (aparelho) não concluiu: {fim}")


def _caso_cadastral(cfg, inst, pasta: Path) -> None:
    """Terceiro caso, só com o retorno de dados cadastrais do Google (três ofícios, um deles só de IMEI; uma conta
    recuperada pelo telefone e pelo e-mail da outra, para os cruzamentos entre contas)."""
    from pathlib import Path as _P
    from unittest import mock

    from tests.google_sintetico import gerar_oficios

    from kinsight import tarefas
    from kinsight.casos import abrir_caso, criar_caso
    from kinsight.ingest.google import inventario
    from kinsight.ingest.google.hashes_pdf import interpretar_carta

    caso = criar_caso(
        cfg, inst, "Retorno Google cadastral"
    )  # depois de "Caso E2E" na ordem: o padrão segue sendo o dele
    gerar_oficios(pasta / "cadastral", recuperacao_cruzada=True)
    conn = abrir_caso(caso)
    try:
        t = tarefas.criar(
            inst, caso, conn, "importar_google", {"pasta": str(pasta / "cadastral")}, usuario="e2e", origem="cli"
        )
    finally:
        conn.close()
    # a carta sintética é o próprio texto do pdftotext: o pdftotext fica de fora
    with mock.patch.object(inventario, "ler_carta", lambda c: interpretar_carta(_P(c).read_text(encoding="utf-8"))):
        fim = tarefas.executar(cfg, t["id"])
    if fim["estado"] != "concluida":
        raise SystemExit(f"importar_google (cadastral) não concluiu: {fim}")


def _caso_apple(cfg, inst, pasta: Path, leitor: Path | None = None) -> None:
    """Quarto caso, só com o retorno da Apple (notas, calendário, e-mail, contatos e a fototeca do iCloud): as páginas
    Notas, Calendário e Fotos."""
    from tests.apple_sintetico import gerar_fotos, gerar_itens, gerar_retorno

    from kinsight import tarefas
    from kinsight.casos import abrir_caso, criar_caso

    caso = criar_caso(cfg, inst, "Retorno Apple")  # depois de "Caso E2E" na ordem por nome: o padrão segue sendo o dele
    # a fototeca sem HEIC de verdade: o ambiente pode não ter o pillow-heif
    gerar_fotos(gerar_itens(gerar_retorno(pasta / "apple")), com_heic=False)
    conn = abrir_caso(caso)
    try:
        t = tarefas.criar(
            inst, caso, conn, "importar_apple", {"pasta": str(pasta / "apple")}, usuario="e2e", origem="cli"
        )
    finally:
        conn.close()
    fim = tarefas.executar(cfg, t["id"])
    if fim["estado"] != "concluida":
        raise SystemExit(f"importar_apple não concluiu: {fim}")
    if leitor:  # o Caso portátil do mesmo retorno, ao lado dos do Google: Notas, Calendário e Fotos abertas do disco
        from kinsight.casos import ler_config
        from kinsight.export import portatil

        conn = abrir_caso(caso)
        try:
            portatil.gerar(conn, ler_config(conn), leitor, usuario="e2e", nome="portatil-apple")
        finally:
            conn.close()


def _leitor_google(caso, destino: Path) -> None:
    """O pacote do leitor do "Caso Gmail" em ``destino/pacote/``, com todas as conversas: o teste o abre por file://."""
    from kinsight.casos import abrir_caso, ler_config
    from kinsight.export import leitor, portatil

    shutil.rmtree(destino, ignore_errors=True)
    conn = abrir_caso(caso)
    try:
        ids = [r[0] for r in conn.execute("SELECT DISTINCT conversa_id FROM audios WHERE conversa_id IS NOT NULL")]
        r = leitor.gerar(conn, ler_config(conn), destino, usuario="e2e", conversas=sorted(ids))
    finally:
        conn.close()
    Path(r["pasta"]).rename(destino / "pacote")
    # O Caso portátil do mesmo caso: detalhes do item, filtros do Google e acessos (leitor-google.e2e.ts)
    conn = abrir_caso(caso)
    try:
        portatil.gerar(conn, ler_config(conn), destino, usuario="e2e", nome="portatil")
        # e um só de e-mails com o HTML original, para conferir o quadro isolado aberto do disco
        portatil.gerar(
            conn, ler_config(conn), destino, usuario="e2e", nome="portatil-html", modulos=["emails"], emails_html=True
        )
    finally:
        conn.close()


def montar(
    pasta: Path,
    pacote_resultados: Path | None = None,
    portatil: Path | None = None,
    leitor_google: Path | None = None,
) -> None:
    """Instância, usuários e o caso sintético dentro de `pasta`."""
    (pasta / "config.yaml").write_text("caminhos:\n  dados: data\n", encoding="utf-8")
    os.environ["KINSIGHT_CONFIG"] = str(pasta / "config.yaml")
    os.environ.pop("KINSIGHT_CASO", None)

    from tests.iped_sintetico import gerar_csv, ingerir_csv, localizar_audios, nova_fonte
    from tests.ufdr_sintetico import gerar_ufdr

    from kinsight import config, tarefas
    from kinsight.auth import criar_usuario, definir_acesso
    from kinsight.casos import abrir_caso, abrir_instancia, criar_caso
    from kinsight.llm import provedores

    # Como na suíte do pytest: nada aqui pode descarregar um modelo do Ollama real da máquina.
    provedores.liberar_ollama = lambda cfg: 0

    config.get_config.cache_clear()
    cfg = config.load_config(pasta / "config.yaml")
    inst = abrir_instancia(cfg)
    criar_usuario(inst, "admin", SENHA, "admin")
    analista = criar_usuario(inst, "analista", SENHA, "usuario")
    caso = criar_caso(cfg, inst, "Caso E2E")
    definir_acesso(inst, analista, caso.id, "escrita", "e2e")

    conn = abrir_caso(caso)
    try:
        ufdr = gerar_ufdr(pasta / "ufdr")
        tarefa = tarefas.criar(
            inst, caso, conn, "importar_ufdr", {"ufdr": str(ufdr), "rotulo": "Celular 1"}, usuario="e2e", origem="cli"
        )
    finally:
        conn.close()
    fim = tarefas.executar(cfg, tarefa["id"])
    if fim["estado"] != "concluida":
        raise SystemExit(f"importar_ufdr não concluiu: {fim}")

    conn = abrir_caso(caso)
    try:
        (pasta / "iped").mkdir()
        csv, audios = gerar_csv(pasta / "iped")
        fonte = nova_fonte(conn, csv)
        ingerir_csv(conn, csv, fonte_id=fonte, timezone="America/Sao_Paulo", limiar_confianca=0.5, gap_sessao_min=60)
        localizar_audios(conn, audios, fonte_id=fonte)
        _respostas_a_midia(conn)
        _texto_enorme(conn)
        conn.commit()
    finally:
        conn.close()
    if pacote_resultados:
        preparar_pacote_resultados(caso, pacote_resultados)
    if portatil:
        preparar_portatil(caso, portatil)
    conn = abrir_caso(caso)
    try:
        _tipo_de_imagem(conn)  # depois dos pacotes, que não levam o tipo
    finally:
        conn.close()
    _fonte_google(cfg, inst, caso, pasta)  # depois dos pacotes, que não a levam
    _caso_gmail(cfg, inst, pasta, leitor_google)
    _caso_cadastral(cfg, inst, pasta)
    _caso_apple(cfg, inst, pasta, leitor_google)
    _caso_aparelho(cfg, inst, pasta)
    _casos_vizinhos(cfg, inst)
    inst.close()


def _casos_vizinhos(cfg, inst) -> None:
    """Dois casos com chaves em comum, autorizados e indexados, para o cruzamento entre casos. Os demais casos ficam
    sem autorização. Nomes depois de "Caso E2E", que segue sendo o padrão."""
    from tests import entre_casos_sintetico as sintetico

    from kinsight.casos import abrir_caso, atualizar_config, criar_caso

    for nome, chaves in (("Vizinho Alfa", "alfa"), ("Vizinho Beta", "beta")):
        caso = criar_caso(cfg, inst, nome)
        conn = abrir_caso(caso)
        try:
            x = sintetico.povoar(conn, chaves)
            _mensagens_em_comum(conn, sintetico, x, chaves)
            _foto_em_comum(conn, sintetico, x[sintetico.FOTO], caso.pasta)
            atualizar_config(inst, caso, conn, {"autorizacao_entre_casos": sintetico.AUTORIZACAO}, "admin")
        finally:
            conn.close()
        sintetico.indexar(caso)


def _mensagens_em_comum(conn, sintetico, x: dict, lado: str) -> None:
    """No grupo em comum, as mesmas mensagens (mesmo identificador) vistas pelos dois casos: uma igual, uma apagada em
    "beta" e conservada em "alfa", uma com o texto diferente e um áudio transcrito só em "alfa"."""
    alfa = lado == "alfa"
    mensagens = [
        {"texto": "a reunião é na quinta"},
        {"texto": "levo o envelope amanhã" if alfa else None, "deleted": int(not alfa)},
        {"texto": "combinado às 10h" if alfa else "combinado às 11h"},
        {"texto": None, "tipo": "audio", "transcricao": "pode confirmar o endereço" if alfa else None},
    ]
    for n, dados in enumerate(mensagens):
        uid = f"3EB0E2E{n:013}"
        sintetico.item(conn, x["fonte"], x["grupo"], ts=1_700_000_200 + n, msg_uid=uid, app="whatsapp", **dados)
    conn.commit()


def _foto_em_comum(conn, sintetico, item: int, pasta: Path) -> None:
    """Os bytes da foto que os dois casos têm em comum, para a miniatura do cruzamento."""
    from PIL import Image, ImageDraw

    arquivo = pasta / "foto-em-comum.jpg"
    imagem = Image.new("RGB", (480, 320), (30, 90, 160))
    desenho = ImageDraw.Draw(imagem)
    desenho.ellipse((150, 70, 330, 250), fill=(240, 180, 40))
    desenho.rectangle((20, 20, 120, 90), fill=(200, 60, 60))
    imagem.save(arquivo, quality=90)
    sintetico.inserir(
        conn,
        "anexos",
        audio_id=item,
        seq=0,
        tipo="imagem",
        mime="image/jpeg",
        nome="foto.jpg",
        sha256=sintetico.FOTO,
        tamanho=arquivo.stat().st_size,
        arquivo_local=str(arquivo),
    )
    conn.commit()


def na_web(caminho: Path) -> Path:
    """Caminho relativo vale a partir de ``web/``, onde os testes o leem, e não da pasta de onde se chamou:
    rodado da raiz (no contêiner), o pacote de teste caiu em ``e2e/`` fora do ``.gitignore`` e foi para o git."""
    return (RAIZ / "web" / caminho).resolve()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--porta", type=int, default=8799)
    ap.add_argument(
        "--pacote-resultados",
        type=Path,
        help="onde gravar um pacote de resultados sintético (conflito e vetor novo) para o teste de Levar resultados",
    )
    ap.add_argument(
        "--portatil", type=Path, help="pasta onde gerar o Caso portátil (a pasta `pacote/`) para o teste de file://"
    )
    ap.add_argument("--leitor-google", type=Path, help="pasta onde gerar o pacote do leitor do retorno do Google")
    args = ap.parse_args()

    if not (RAIZ / "src" / "kinsight" / "api" / "static" / "index.html").is_file():
        raise SystemExit("Interface não construída: rode `npm run build` em web/ (ou `kinsight build-web`).")

    pasta = Path(tempfile.mkdtemp(prefix="kinsight-e2e-"))
    # O uvicorn, ao receber o SIGTERM, encerra e repassa o sinal a quem estava antes dele: sem isto o processo
    # morria ali e a pasta temporária ficava para trás a cada rodada dos testes.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        montar(
            pasta,
            *(na_web(c) if c else None for c in (args.pacote_resultados, args.portatil, args.leitor_google)),
        )
        import uvicorn

        from kinsight.api.app import create_app

        uvicorn.run(create_app(), host="127.0.0.1", port=args.porta, log_level="warning")
    finally:
        shutil.rmtree(pasta, ignore_errors=True)


if __name__ == "__main__":
    main()
