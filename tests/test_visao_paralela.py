"""Visão em paralelo (``max_concorrencia`` do perfil): os pedidos vão ao mesmo tempo de fato, e o banco fica igual
ao da execução de um em um (ordem das extrações, herança por SHA-256, estatísticas). Dados sintéticos, modelo falso."""

from __future__ import annotations

import hashlib
import random
import shutil
import threading
import time
from pathlib import Path

import pytest

from kinsight import midia
from kinsight.llm.provedores import ErroConfiguracao, Resposta
from kinsight.midia import paralelo
from tests.test_midia import TranscritorFalso, _anexo, _ffmpeg, _requer_portugues
from tests.test_video_ia import VisaoVideoFalsa, videos  # noqa: F401 — fixture


class _Perfil:
    tipo, modelo, temperature, base_url = "azure", "visao:teste", 0.2, "https://exemplo.invalid"

    def __init__(self, conc: int):
        self.max_concorrencia = conc


class VisaoContada(VisaoVideoFalsa):
    """Responde pelo conteúdo da imagem (o mesmo pedido dá a mesma resposta), demora um tempo diferente em cada
    pedido (as respostas voltam fora de ordem) e conta quantos pedidos estiveram no ar ao mesmo tempo. Com
    ``cruzar``, o primeiro pedido espera (até 5 s) o segundo chegar: no vídeo o ffmpeg de cada um leva tempos
    diferentes, e sem isso as chamadas curtas do modelo falso nem chegam a se cruzar."""

    nome, remoto = "falso", True

    def __init__(self, conc: int, falhar_em: int | None = None, cruzar: bool = False):
        super().__init__()
        self.perfil = _Perfil(conc)
        self.trava = threading.Condition()
        self.no_ar = self.pico = self.chamadas = 0
        self.falhar_em, self.cruzar = falhar_em, cruzar

    def gerar(self, mensagens, schema, nome_schema="saida", **kw) -> Resposta:
        h = hashlib.sha256("".join(mensagens[1]["images"]).encode()).hexdigest()
        with self.trava:
            self.chamadas += 1
            n = self.chamadas
            self.no_ar += 1
            self.pico = max(self.pico, self.no_ar)
            self.trava.notify_all()
            if self.cruzar and n == 1:
                self.trava.wait_for(lambda: self.pico > 1, timeout=5)
        try:
            time.sleep(random.Random(h).uniform(0.01, 0.08))
            if self.falhar_em is not None and n >= self.falhar_em:
                raise ErroConfiguracao("falso: HTTP 401: chave recusada")
            if nome_schema == "analise_video":
                return super().gerar(mensagens, schema, nome_schema, **kw)
            with self.trava:
                self.mensagens.append(mensagens)
            d = {
                "descricao": f"Imagem {h[:8]}.",
                "tipo_imagem": "foto",
                "texto_visivel": "",
                "itens": [],
            }
            return Resposta(texto="", dados=d, tokens_entrada=10, tokens_saida=5)
        finally:
            with self.trava:
                self.no_ar -= 1


@pytest.fixture(scope="module")
def imagens(tmp_path_factory) -> list[Path]:
    d = tmp_path_factory.mktemp("imagens")
    out = []
    for i in range(10):
        p = d / f"img{i}.png"
        _ffmpeg("-f", "lavfi", "-i", f"color=c=0x{i * 24:02x}40{255 - i * 20:02x}:s=512x384", "-frames:v", "1", str(p))
        out.append(p)
    copia = d / "copia.png"  # mesmo conteúdo da img0: herda em vez de ir à IA
    shutil.copy(out[0], copia)
    return [*out[:5], copia, *out[5:]]


def _montar(c, imagens: list[Path], sem_arquivo: bool = True) -> None:
    for n, p in enumerate(imagens):
        _anexo(c, 1 + n % 3, 10 + n, "imagem", p)
    if sem_arquivo:
        _anexo(c, 1, 99, "imagem", None)
    c.commit()


def _extracoes(c) -> list[tuple]:
    return [
        tuple(r)
        for r in c.execute(
            "SELECT anexo_id, versao, status, texto, herdado_de, arquivo_sha256, em_uso FROM extracoes "
            "WHERE tipo = 'descricao' ORDER BY id"
        )
    ]


def _descrever(c, prov) -> tuple[midia.Estatisticas, list[tuple]]:
    passos: list[tuple[int, int]] = []
    st = midia.descrever(c, prov, midia.selecionar(c, ["imagem"]), progresso=lambda f, t: passos.append((f, t)))
    return st, passos


def test_imagens_em_paralelo_dao_o_mesmo_banco(banco, imagens, conn):
    c = banco
    _montar(c, imagens)
    seq = VisaoContada(1)
    st1, passos1 = _descrever(c, seq)
    antes = _extracoes(c)
    assert seq.pico == 1 and seq.chamadas == 10 and st1.herdados == 1 and st1.com_texto == 10

    # Mesmo acervo, de novo do zero, com 8 ao mesmo tempo
    c.execute("DELETE FROM extracoes WHERE tipo = 'descricao'")
    c.commit()
    par = VisaoContada(8, cruzar=True)
    st2, passos2 = _descrever(c, par)
    assert par.pico > 1 and par.chamadas == 10  # o repetido não foi à IA
    assert _extracoes(c) == antes
    assert {k: v for k, v in vars(st2).items() if k != "segundos_proc"} == {
        k: v for k, v in vars(st1).items() if k != "segundos_proc"
    }
    assert passos2[-1] == passos1[-1] and passos1[-1][0] == passos1[-1][1]
    assert [f for f, _ in passos2] == sorted(f for f, _ in passos2)  # progresso nunca volta


def test_repetido_em_andamento_herda_do_primeiro(banco, imagens):
    """A cópia entra na fila enquanto a original ainda está no ar: espera e herda dela (uma chamada só)."""
    c = banco
    _montar(c, [imagens[0], imagens[5]], sem_arquivo=False)  # original e cópia, lado a lado
    prov = VisaoContada(4)
    st, _ = _descrever(c, prov)
    assert prov.chamadas == 1 and st.herdados == 1
    orig, copia = (r[0] for r in c.execute("SELECT id FROM anexos ORDER BY id"))
    assert (
        c.execute("SELECT herdado_de FROM extracoes WHERE anexo_id = ? AND tipo = 'descricao'", (copia,)).fetchone()[0]
        == orig
    )


def test_ollama_segue_um_de_cada_vez():
    class Ollama:
        perfil = type("P", (), {"max_concorrencia": 1})()

    class Antigo:  # perfil sem o campo (modelo falso, provedor antigo): 1
        perfil = object()

    assert paralelo.concorrencia(Ollama(), 50) == 1 and paralelo.concorrencia(Antigo(), 50) == 1
    assert paralelo.concorrencia(VisaoContada(16), 3) == 3


def test_cancelar_para_de_mandar_pedidos(banco, imagens):
    c = banco
    _montar(c, imagens, sem_arquivo=False)
    prov = VisaoContada(2)

    class Cancelado(Exception):
        pass

    gravados = []

    def cancelado():
        if len(gravados) >= 3:
            raise Cancelado

    with pytest.raises(Cancelado):
        midia.descrever(
            c, prov, midia.selecionar(c, ["imagem"]), progresso=lambda f, t: gravados.append(f), cancelado=cancelado
        )
    assert prov.chamadas < 10  # o resto da fila não foi mandado


def test_perfil_com_chave_recusada_para_a_tarefa(banco, imagens):
    """401/403/404 vale para todo pedido: para na hora em vez de gravar uma falha por item."""
    c = banco
    _montar(c, imagens, sem_arquivo=False)
    prov = VisaoContada(4, falhar_em=1)
    with pytest.raises(ErroConfiguracao):
        _descrever(c, prov)
    assert prov.chamadas <= 8  # no máximo os adiantados
    assert not c.execute("SELECT 1 FROM extracoes WHERE tipo = 'descricao' AND status = 'erro'").fetchone()


def test_videos_em_paralelo_dao_o_mesmo_banco(banco, videos, imagens, tmp_path):  # noqa: F811
    _requer_portugues()
    c = banco
    outro = tmp_path / "outro.mp4"
    _ffmpeg("-f", "lavfi", "-i", "testsrc2=s=320x240:d=4", "-c:v", "mpeg4", str(outro))
    _anexo(c, 1, 1, "video", videos["cenas"])
    _anexo(c, 2, 1, "video", videos["cenas"])  # repetido, logo atrás: herda
    _anexo(c, 3, 1, "video", outro)
    _anexo(c, 1, 2, "video", imagens[1])  # quadro único: descrito como imagem
    c.commit()
    midia.extrair_falas(c, TranscritorFalso(), midia.selecionar(c, ["video"]))

    seq = VisaoContada(1)
    st1 = midia.analisar_videos(c, seq, midia.selecionar(c, ["video"]))
    antes = _extracoes(c)
    c.execute("DELETE FROM extracoes WHERE tipo = 'descricao'")
    c.commit()
    par = VisaoContada(4, cruzar=True)
    st2 = midia.analisar_videos(c, par, midia.selecionar(c, ["video"]))
    assert par.pico > 1 and par.chamadas == seq.chamadas == 3
    assert _extracoes(c) == antes
    assert (st2.com_texto, st2.herdados, st2.falhas) == (st1.com_texto, st1.herdados, st1.falhas) == (3, 1, 0)


def test_repetido_vai_a_ia_se_o_primeiro_falhou(banco, imagens):
    """Como no de um em um: a original falhou (não há de quem herdar), então a cópia é descrita ela mesma."""

    class FalhaNaPrimeira(VisaoContada):
        def gerar(self, mensagens, schema, nome_schema="saida", **kw):
            r = super().gerar(mensagens, schema, nome_schema, **kw)
            if self.chamadas == 1:
                raise RuntimeError("O modelo não devolveu JSON válido")
            return r

    c = banco
    _montar(c, [imagens[0], imagens[5]], sem_arquivo=False)
    prov = FalhaNaPrimeira(4)
    st, _ = _descrever(c, prov)
    assert prov.chamadas == 2 and (st.falhas, st.com_texto, st.herdados) == (1, 1, 0)
