"""O que a IA de visão diz ver nas mídias: itens negados ("arma: não visível") ficam fora da busca, da exibição e
do filtro "Na imagem"; o dado original continua gravado."""

from __future__ import annotations

import json
import re
from pathlib import Path

from kinsight import midia
from kinsight.db import now_iso
from kinsight.query import BASE_FROM, SQL_TIPO_IMAGEM, Filtros

# Como a descrição chegava antes do roteiro v2: o modelo preenchia categorias ausentes.
DADOS = {
    "descricao": "Pistola sobre a mesa.",
    "tipo_imagem": "foto",
    "texto_visivel": "",
    "itens": [
        {"categoria": "arma", "detalhe": "pistola preta"},
        {"categoria": "droga", "detalhe": "não visível"},
        {"categoria": "dinheiro", "detalhe": ""},
        {"categoria": "veiculo", "detalhe": "Não identificado."},
        {"categoria": "pessoa", "detalhe": "homem sem camisa"},
    ],
}
TEXTO_ANTIGO = (
    "Pistola sobre a mesa.\nItens: arma: pistola preta; droga: não visível; dinheiro; veiculo: Não identificado.; "
    "pessoa: homem sem camisa"
)


def _ids(conn, f: Filtros) -> set[int]:
    where, p = f.sql("America/Sao_Paulo")
    return {r[0] for r in conn.execute(f"SELECT a.id {BASE_FROM} WHERE {where}", p)}


def _descricao(conn, audio_id: int, dados: dict, texto: str, seq: int = 1) -> int:
    anexo = conn.execute(
        "INSERT INTO anexos(audio_id, seq, tipo, nome) VALUES (?,?,?,?)", (audio_id, seq, "imagem", "x.jpg")
    ).lastrowid
    midia.gravar(conn, anexo, midia.Registro("descricao", "ollama:visao:teste", "ok", texto=texto, dados=dados))
    midia.atualizar_busca(conn, [audio_id])
    conn.commit()
    return anexo


def test_itens_negados():
    validos = midia.itens_validos(DADOS["itens"])
    assert [i["categoria"] for i in validos] == ["arma", "pessoa"]
    assert midia.itens_validos([{"categoria": "droga", "detalhe": "objeto não identificado em papel alumínio"}])
    assert not midia.itens_validos([{"categoria": "foguete", "detalhe": "lançamento"}])  # fora da lista
    limpo = midia.texto_limpo(TEXTO_ANTIGO, DADOS)
    assert limpo == "Pistola sobre a mesa.\nItens: arma: pistola preta; pessoa: homem sem camisa"
    so_negados = {"itens": [{"categoria": "arma", "detalhe": "não há arma"}]}
    assert midia.texto_limpo("Uma mesa.\nItens: arma: não há arma", so_negados) == "Uma mesa."
    assert midia.texto_limpo("corrigido pelo analista", None) == "corrigido pelo analista"


def test_busca_exibicao_e_filtro(banco):
    c = banco
    anexo = _descricao(c, 1, DADOS, TEXTO_ANTIGO)
    video = {"itens": [{"categoria": "droga", "detalhe": "bloco prensado", "instantes": [3.0, 8.5]}]}
    _descricao(c, 2, video, "Vídeo de uma mesa.\nItens: droga: bloco prensado (00:03, 00:08)")

    busca = c.execute("SELECT midia FROM audios WHERE id = 1").fetchone()[0]
    assert "pistola preta" in busca and "não visível" not in busca and "veiculo" not in busca
    assert c.execute("SELECT texto FROM extracoes WHERE anexo_id = ?", (anexo,)).fetchone()[0] == TEXTO_ANTIGO
    e = midia.extracoes_de(c, [anexo])[anexo][0]
    assert "não visível" not in e["texto"] and [i["categoria"] for i in e["dados"]["itens"]] == ["arma", "pessoa"]

    assert _ids(c, Filtros(na_imagem=["arma"])) == {1}
    assert _ids(c, Filtros(na_imagem=["droga"])) == {2}  # o "não visível" do item 1 não conta
    assert _ids(c, Filtros(na_imagem=["arma", "droga"])) == {1, 2}
    assert not _ids(c, Filtros(na_imagem=["veiculo"]))
    r = c.execute("SELECT instantes FROM midia_itens WHERE audio_id = 2").fetchone()[0]
    assert json.loads(r) == [3.0, 8.5]

    # Item 1 já sugerido pela IA de texto (relevância 2): sai do "fora da Triagem"; o 2 (sem análise) fica.
    c.execute("INSERT INTO llm_itens(audio_id, relevancia, atualizado_em) VALUES (1, 2, ?)", (now_iso(),))
    assert _ids(c, Filtros(na_imagem=["arma", "droga"], fora_da_triagem=True)) == {2}

    # Correção do analista (sem itens) prevalece: a mídia deixa de contar no filtro.
    midia.corrigir(c, anexo, "descricao", "Objeto sobre a mesa.", "ana")
    assert not _ids(c, Filtros(na_imagem=["arma"]))


def test_api_na_imagem(api, rico):
    c = rico
    _descricao(c, 1, DADOS, TEXTO_ANTIGO)
    c.execute("INSERT INTO llm_itens(audio_id, relevancia, atualizado_em) VALUES (1, 1, ?)", (now_iso(),))
    c.commit()
    cats = {x["categoria"]: x for x in api.get("/api/audios/na-imagem").json()["categorias"]}
    assert set(cats) == {"arma", "pessoa"}
    assert cats["arma"] == {"categoria": "arma", "n": 1, "fora_da_triagem": 1}
    r = api.get("/api/audios", params={"na_imagem": "arma", "fora_da_triagem": "true"}).json()
    assert [i["id"] for i in r["itens"]] == [1]
    assert api.get("/api/audios", params={"na_imagem": "droga"}).json()["total"] == 0
    assert api.get("/api/audios", params={"q": "visível"}).json()["total"] == 0


def test_analise_de_texto_recebe_descricao_limpa(banco):
    from kinsight.pipeline.conteudo import conteudos

    c = banco
    c.execute("UPDATE audios SET tipo = 'imagem', texto = NULL WHERE id = 1")
    _descricao(c, 1, DADOS, TEXTO_ANTIGO)
    row = c.execute("SELECT id, tipo, transcricao, texto FROM audios WHERE id = 1").fetchone()
    d = conteudos(c, [row])[1].descricao
    assert "pistola preta" in d and "não visível" not in d and "veiculo" not in d


def test_roteiro_aponta_aspecto_de_droga():
    """O "sem supor crime" calava o aspecto de droga (pedra de crack virava "fragmentos amarelados; não é possível
    determinar"); imagem e vídeo pedem a compatibilidade e os apetrechos na categoria droga."""
    from kinsight.midia import video, visao

    for sistema in (visao.SISTEMA_DESCRICAO, video.SISTEMA_VIDEO):
        assert "crime" not in sistema
        assert "compatível com crack" in sistema and "balança de precisão" in sistema
        # Marca de arma só lida na própria arma (Taurus descrita como Glock pelo formato).
        assert "Nunca diga marca nem modelo" in sistema
        # Haxixe em filme plástico virava "objeto arredondado" e a etiqueta com o nome da variedade nem era lida.
        assert "compatível com haxixe" in sistema and "filme plástico" in sistema and "Kush" in sistema
    assert visao.ROTEIRO_VERSAO == "descricao-v10" and video.ROTEIRO_VIDEO == "video-v9"


def test_nudez_no_roteiro_e_na_interface():
    from kinsight.midia import CATEGORIAS, video, visao

    assert "nudez" in CATEGORIAS
    for sistema in (visao.SISTEMA_DESCRICAO, video.SISTEMA_VIDEO):
        assert "categoria nudez" in sistema and "nunca estime idade" in sistema
    # A interface e o Caso portátil repetem a lista, na mesma ordem.
    raiz = Path(__file__).parents[1] / "web" / "src"
    rotulos = (raiz / "lib" / "format.ts").read_text(encoding="utf-8").split("CATEGORIA_IMAGEM")[1].split("};")[0]
    assert tuple(re.findall(r"^  (\w+):", rotulos, re.MULTILINE)) == CATEGORIAS
    ordem = (raiz / "portatil" / "servidor" / "facetas.ts").read_text(encoding="utf-8")
    assert tuple(re.findall(r'"(\w+)"', ordem.split("ORDEM_VISAO = ")[1].split("];")[0])) == CATEGORIAS


def test_idade_sai_quando_ha_nudez():
    from kinsight.midia.itens import SEM_IDADE, sem_idade_com_nudez

    d = {
        "descricao": "Adolescente nua no quarto, aparenta 15 anos.",
        "texto_visivel": "promoção para criança",
        "itens": [{"categoria": "nudez", "detalhe": "pessoa jovem nua"}],
    }
    assert sem_idade_com_nudez(d, ("descricao",)) == 3
    assert d["descricao"] == f"{SEM_IDADE} nua no quarto, aparenta {SEM_IDADE}."
    assert d["itens"][0]["detalhe"] == f"pessoa {SEM_IDADE} nua"
    assert d["texto_visivel"] == "promoção para criança"
    # Sem nudez (ou com a nudez negada), nada muda.
    for itens in ([], [{"categoria": "nudez", "detalhe": "não há"}]):
        d = {"descricao": "Criança brincando no parque.", "itens": itens}
        assert sem_idade_com_nudez(d, ("descricao",)) == 0
        assert d["descricao"] == "Criança brincando no parque."


def test_filtro_nudez(banco):
    c = banco
    dados = {"itens": [{"categoria": "nudez", "detalhe": "pessoa nua deitada na cama"}]}
    _descricao(c, 1, dados, "Itens: nudez: pessoa nua deitada na cama")
    assert _ids(c, Filtros(na_imagem=["nudez"])) == {1}
    assert 1 not in _ids(c, Filtros(nao_na_imagem=["nudez"]))


def test_marca_possivel_menor_so_local_e_com_nudez():
    from kinsight.midia import visao
    from kinsight.midia.itens import marca_prioridade

    nudez = [{"categoria": "nudez", "detalhe": "pessoa nua"}]
    assert marca_prioridade({"itens": nudez, "possivel_menor": True}, True) == {"possivel_menor": True}
    assert marca_prioridade({"itens": nudez, "possivel_menor": False}, True) == {"possivel_menor": False}
    assert marca_prioridade({"itens": nudez, "possivel_menor": True}, False) == {}
    assert marca_prioridade({"itens": [], "possivel_menor": True}, True) == {}

    class P:
        def __init__(self, tipo, remoto):
            self.perfil, self.remoto = type("Perfil", (), {"tipo": tipo})(), remoto

    assert visao.pede_prioridade(P("ollama", False))
    assert not visao.pede_prioridade(P("ollama", True)) and not visao.pede_prioridade(P("azure", False))
    sistema, schema = visao.com_prioridade(visao.SISTEMA_DESCRICAO, visao.SCHEMA_DESCRICAO, True)
    assert "possivel_menor" in sistema and list(schema["properties"])[-1] == "possivel_menor"
    assert "possivel_menor" in schema["required"] and "possivel_menor" not in visao.SCHEMA_DESCRICAO["properties"]
    assert visao.com_prioridade("x", visao.SCHEMA_DESCRICAO, False) == ("x", visao.SCHEMA_DESCRICAO)


def test_filtro_prioridade(banco):
    c = banco
    dados = {"itens": [{"categoria": "nudez", "detalhe": "pessoa nua"}]}
    ext = _descricao(c, 1, {**dados, "possivel_menor": True}, "Itens: nudez: pessoa nua")
    _descricao(c, 2, dados, "Itens: nudez: pessoa nua", seq=2)
    assert ext
    assert _ids(c, Filtros(possivel_menor=["marcado"])) == {1}
    assert _ids(c, Filtros(possivel_menor=["nao_avaliado"])) == {2}
    assert not _ids(c, Filtros(possivel_menor=["sem_marca"]))


def test_api_prioridade(api, rico):
    assert api.get("/api/audios", params={"possivel_menor": "marcado"}).json()["total"] == 0
    r = api.get("/api/audios/facetas", params={"campos": "possivel_menor"}).json()
    assert r["campos"]["possivel_menor"] == []


def test_marca_de_arma_sai_da_descricao():
    """A IA de visão chamava de Glock uma Taurus e "lia" inscrição inexistente: com arma na resposta, marca e modelo
    saem do texto e ficam registrados; sem arma, nada muda (anúncio de academia "Taurus" continua)."""
    from kinsight.midia.itens import SEM_MARCA, sem_marca_de_arma

    d = {
        "descricao": "Pistola preta tipo Beretta 92 sobre a cama.",
        "texto_visivel": "Walther P99",
        "itens": [{"categoria": "arma", "detalhe": "pistola, possivelmente Taurus G2C, com carregador"}],
    }
    tirados = sem_marca_de_arma(d, ("descricao", "texto_visivel"))
    assert [t.lower() for t in tirados] == ["beretta 92", "walther p99", "taurus g2c"]
    assert "Beretta" not in d["descricao"] and SEM_MARCA in d["descricao"]
    assert "Taurus" not in d["itens"][0]["detalhe"] and "carregador" in d["itens"][0]["detalhe"]
    assert "Walther" not in d["texto_visivel"]
    sem_arma = {"descricao": "Academia Taurus", "texto_visivel": "", "itens": [{"categoria": "local", "detalhe": "x"}]}
    assert sem_marca_de_arma(sem_arma, ("descricao",)) == [] and sem_arma["descricao"] == "Academia Taurus"
    # Palavras comuns não são marca.
    d2 = {"descricao": "Arma longa com mira e carregador; fuzil.", "itens": [{"categoria": "arma", "detalhe": "fuzil"}]}
    assert sem_marca_de_arma(d2, ("descricao",)) == []


def test_marcar_ou_e_nao(banco):
    """OU (basta um), E (tem que ter cada um) e NÃO (nenhum) somam entre si; quem não tem análise passa no NÃO."""
    c = banco
    _descricao(c, 1, {"itens": [{"categoria": "arma", "detalhe": "x"}, {"categoria": "dinheiro", "detalhe": "y"}]}, "a")
    _descricao(c, 2, {"itens": [{"categoria": "droga", "detalhe": "z"}]}, "b")
    todos = _ids(c, Filtros())

    assert _ids(c, Filtros(e_na_imagem=["arma", "dinheiro"])) == {1}
    assert not _ids(c, Filtros(e_na_imagem=["arma", "droga"]))
    assert _ids(c, Filtros(na_imagem=["arma", "droga"], e_na_imagem=["dinheiro"])) == {1}
    assert _ids(c, Filtros(nao_na_imagem=["arma"])) == todos - {1}
    assert _ids(c, Filtros(na_imagem=["arma", "droga"], nao_na_imagem=["dinheiro"])) == {2}
    tipo = c.execute("SELECT tipo FROM audios WHERE id = 1").fetchone()[0]
    assert 1 not in _ids(c, Filtros(nao_itens=[tipo]))
    a = Filtros(e_na_imagem=["droga", "arma"], nao_tag=["b", "a"]).sql("America/Sao_Paulo")
    assert a == Filtros(e_na_imagem=["arma", "droga"], nao_tag=["a", "b"]).sql("America/Sao_Paulo")


def test_api_ou_e_nao(api, rico):
    c = rico
    _descricao(c, 1, {"itens": [{"categoria": "arma", "detalhe": "x"}, {"categoria": "dinheiro", "detalhe": "y"}]}, "a")
    _descricao(c, 2, {"itens": [{"categoria": "arma", "detalhe": "z"}]}, "b")

    def ids(**params):
        return {i["id"] for i in api.get("/api/audios", params=params).json()["itens"]}

    assert ids(e_na_imagem="arma,dinheiro") == {1}
    assert ids(na_imagem="arma", nao_na_imagem="dinheiro") == {2}
    combinado = json.dumps({"f": {"e_na_imagem": "arma,dinheiro"}})
    assert ids(combinado=combinado) == {1}

    def contagem(**params):
        r = api.get("/api/audios/facetas", params={"campos": "na_imagem", **params}).json()
        return {x["valor"]: x["n"] for x in r["campos"]["na_imagem"]}

    # O NÃO e o OU do próprio campo saem da contagem (o excluído continua mostrando quantos tem); o E fica.
    assert contagem(nao_na_imagem="dinheiro") == {"arma": 2, "dinheiro": 1}
    assert contagem(e_na_imagem="dinheiro", na_imagem="arma") == {"arma": 1, "dinheiro": 1}


def test_filtro_tipo_de_imagem(banco):
    c = banco
    captura = {"tipo_imagem": "captura_de_tela", "itens": []}
    anexo = _descricao(c, 1, captura, "Tela de um aplicativo.")
    _descricao(c, 2, {"tipo_imagem": "foto", "itens": []}, "Uma rua.")
    _descricao(c, 3, {"video": True, "itens": []}, "Vídeo de uma sala.")  # vídeo não tem o campo

    assert _ids(c, Filtros(tipo_imagem=["captura_de_tela"])) == {1}
    assert _ids(c, Filtros(tipo_imagem=["captura_de_tela", "foto"])) == {1, 2}
    assert not _ids(c, Filtros(tipo_imagem=["documento"]))
    # O tipo não entra no texto pesquisado nem no que a análise de texto recebe.
    assert c.execute("SELECT midia FROM audios WHERE id = 1").fetchone()[0] == "Tela de um aplicativo."

    # Corrigido pelo analista: continua no filtro, e a tela recebe o tipo do modelo.
    midia.corrigir(c, anexo, "descricao", "Tela de um banco.", "ana")
    assert _ids(c, Filtros(tipo_imagem=["captura_de_tela"])) == {1}
    e = midia.extracoes_de(c, [anexo])[anexo][0]
    assert e["texto"] == "Tela de um banco."
    assert e["dados"] == {"tipo_imagem": "captura_de_tela", "do_modelo": True}

    # Outro modelo, agora em uso: vale o dele, e a versão antiga não conta junto.
    midia.gravar(
        c, anexo, midia.Registro("descricao", "ollama:outro:teste", "ok", texto="Foto.", dados={"tipo_imagem": "foto"})
    )
    assert _ids(c, Filtros(tipo_imagem=["foto"])) == {1, 2}
    assert not _ids(c, Filtros(tipo_imagem=["captura_de_tela"]))
    # De volta à versão do primeiro, pela escolha do analista.
    midia.usar_versao(c, anexo, "descricao", "ollama:visao:teste")
    assert _ids(c, Filtros(tipo_imagem=["captura_de_tela"])) == {1}


def test_api_tipo_de_imagem(api, rico):
    c = rico
    _descricao(c, 1, {"tipo_imagem": "captura_de_tela", "itens": []}, "Tela de um aplicativo.")
    _descricao(c, 2, {"tipo_imagem": "foto", "itens": []}, "Uma rua.")

    def itens(**params) -> list[int]:
        return sorted(i["id"] for i in api.get("/api/audios", params=params).json()["itens"])

    assert itens(tipo_imagem="captura_de_tela") == [1]
    assert itens(tipo_imagem="captura_de_tela,foto") == [1, 2]
    bloco = {"o": "e", "i": [{"f": {"tipo_imagem": "captura_de_tela"}}]}
    assert itens(combinado=json.dumps(bloco)) == [1]
    # A contagem ignora o próprio filtro.
    r = api.get("/api/audios/facetas", params={"campos": "tipo_imagem", "tipo_imagem": "foto"}).json()
    assert {x["valor"]: x["n"] for x in r["campos"]["tipo_imagem"]} == {"captura_de_tela": 1, "foto": 1}


def test_captura_de_tela_no_roteiro_e_na_interface():
    from kinsight.midia import TIPOS_IMAGEM, video, visao

    assert "captura_de_tela diz, à parte" in visao.SISTEMA_DESCRICAO
    assert "tipo_imagem comprovante e captura_de_tela true" in visao.SISTEMA_DESCRICAO
    assert "captura_de_tela" in visao.SCHEMA_DESCRICAO["required"]
    assert visao.SCHEMA_DESCRICAO["properties"]["captura_de_tela"] == {"type": "boolean"}
    assert "captura_de_tela" not in video.SISTEMA_VIDEO
    rotulos = (Path(__file__).parents[1] / "web" / "src" / "lib" / "format.ts").read_text(encoding="utf-8")
    rotulos = rotulos.split("TIPO_IMAGEM: Record")[1].split("};")[0]
    assert tuple(re.findall(r"^  (\w+):", rotulos, re.MULTILINE)) == TIPOS_IMAGEM


def test_comprovante_que_e_captura_de_tela(api, rico):
    c = rico
    print_pix = {"tipo_imagem": "comprovante", "captura_de_tela": True, "itens": []}
    anexo = _descricao(c, 1, print_pix, "Comprovante de Pix.")
    _descricao(c, 2, {"tipo_imagem": "captura_de_tela", "captura_de_tela": True, "itens": []}, "Tela de um app.")
    _descricao(c, 3, {"tipo_imagem": "comprovante", "captura_de_tela": False, "itens": []}, "Papel na mesa.")
    _descricao(c, 4, {"tipo_imagem": "comprovante", "itens": []}, "Descrita antes do campo.")

    assert _ids(c, Filtros(tipo_imagem=["captura_de_tela"])) == {1, 2}
    assert _ids(c, Filtros(tipo_imagem=["comprovante"])) == {1, 3, 4}
    assert _ids(c, Filtros(tipo_imagem=["comprovante", "captura_de_tela"])) == {1, 2, 3, 4}

    def facetas() -> dict[str, int]:
        r = api.get("/api/audios/facetas", params={"campos": "tipo_imagem"}).json()
        return {x["valor"]: x["n"] for x in r["campos"]["tipo_imagem"]}

    assert facetas() == {"comprovante": 3, "captura_de_tela": 2}
    assert api.get("/api/audios", params={"tipo_imagem": "captura_de_tela"}).json()["total"] == 2
    # Tipo que já é captura de tela: uma linha só.
    linhas = c.execute(f"SELECT tipo FROM ({SQL_TIPO_IMAGEM}) WHERE audio_id = 2").fetchall()
    assert [r[0] for r in linhas] == ["captura_de_tela"]

    # Texto corrigido pelo analista: os dois continuam.
    midia.corrigir(c, anexo, "descricao", "Pix de um banco.", "ana")
    c.commit()
    assert 1 in _ids(c, Filtros(tipo_imagem=["captura_de_tela"])) & _ids(c, Filtros(tipo_imagem=["comprovante"]))
    assert midia.extracoes_de(c, [anexo])[anexo][0]["dados"] == {**_so_tipos(print_pix), "do_modelo": True}
    dados = api.get("/api/audios/1").json()["anexos"][-1]["extracoes"][0]["dados"]
    assert dados["captura_de_tela"] is True

    # Outro modelo em uso, sem a marca: a da versão antiga não conta.
    midia.gravar(
        c, anexo, midia.Registro("descricao", "ollama:outro:teste", "ok", texto="Foto.", dados={"tipo_imagem": "foto"})
    )
    c.commit()
    assert _ids(c, Filtros(tipo_imagem=["captura_de_tela"])) == {2}
    assert 1 in _ids(c, Filtros(tipo_imagem=["foto"]))


def test_tipo_de_imagem_e_nao(api, rico):
    c = rico
    _descricao(c, 1, {"tipo_imagem": "comprovante", "captura_de_tela": True, "itens": []}, "Comprovante de Pix.")
    _descricao(c, 2, {"tipo_imagem": "captura_de_tela", "captura_de_tela": True, "itens": []}, "Tela de um app.")
    _descricao(c, 3, {"tipo_imagem": "comprovante", "captura_de_tela": False, "itens": []}, "Papel na mesa.")
    todos = _ids(c, Filtros())

    ambos = ["comprovante", "captura_de_tela"]
    assert _ids(c, Filtros(e_tipo_imagem=ambos)) == {1}
    assert _ids(c, Filtros(tipo_imagem=["comprovante"], nao_tipo_imagem=["captura_de_tela"])) == {3}
    # Sem descrição não há tipo: o NÃO sozinho não tira o item.
    assert _ids(c, Filtros(nao_tipo_imagem=["captura_de_tela"])) == todos - {1, 2}

    def ids(**params):
        return {i["id"] for i in api.get("/api/audios", params=params).json()["itens"]}

    assert ids(e_tipo_imagem=",".join(ambos)) == {1}
    assert ids(tipo_imagem="comprovante", nao_tipo_imagem="captura_de_tela") == {3}
    assert ids(combinado=json.dumps({"f": {"e_tipo_imagem": ",".join(ambos)}})) == {1}
    assert ids(combinado=json.dumps({"f": {"nao_tipo_imagem": "comprovante"}})) == ids() - {1, 3}

    def contagem(**params):
        r = api.get("/api/audios/facetas", params={"campos": "tipo_imagem", **params}).json()
        return {x["valor"]: x["n"] for x in r["campos"]["tipo_imagem"]}

    # O próprio NÃO sai da contagem; o E fica.
    assert contagem(nao_tipo_imagem="captura_de_tela") == {"comprovante": 2, "captura_de_tela": 2}
    assert contagem(e_tipo_imagem="captura_de_tela") == {"comprovante": 1, "captura_de_tela": 2}


def _so_tipos(dados: dict) -> dict:
    return {k: dados[k] for k in ("tipo_imagem", "captura_de_tela")}


def test_captura_de_tela_gravada_da_resposta():
    from kinsight.midia.visao import _captura

    assert _captura({"tipo_imagem": "comprovante", "captura_de_tela": True}) == {"captura_de_tela": True}
    assert _captura({"tipo_imagem": "comprovante", "captura_de_tela": False}) == {"captura_de_tela": False}
    assert _captura({"tipo_imagem": "captura_de_tela", "captura_de_tela": False}) == {"captura_de_tela": True}
    assert _captura({"tipo_imagem": "foto"}) == {}  # resposta sem o campo: nada inventado
