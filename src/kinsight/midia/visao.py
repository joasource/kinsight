"""Descrição de imagens por modelo de visão (Ollama local ou provedor de API autorizado no caso)."""

from __future__ import annotations

import base64
import sqlite3
import time
from collections.abc import Callable

from kinsight.llm.provedores import ErroConfiguracao
from kinsight.log import logger
from kinsight.midia import motores, paralelo
from kinsight.midia.itens import (
    CATEGORIAS,
    _linha_itens,
    itens_validos,
    marca_prioridade,
    sem_idade_com_nudez,
    sem_marca_de_arma,
)
from kinsight.midia.registro import (
    Estatisticas,
    Heranca,
    Registro,
    _falha,
    _sha,
    atualizar_busca,
    feitos,
    gravar,
)

log = logger(__name__)


# ─── Descrição por modelo de visão ───────────────────────────────────────────


TIPOS_IMAGEM = ("foto", "captura_de_tela", "documento", "comprovante", "arte_ou_meme", "outro")
# v3: o "sem supor crime" fazia o modelo calar o aspecto de droga (pedra de crack na palma da mão virava
# "fragmentos amarelados; não é possível determinar", e uma balança de precisão com pó ficava em "outro").
# v4: marca e modelo de arma só lidos na própria arma (pistolas descritas com a marca de outra pelo formato, e o
# modelo "lido" onde só havia o número de série). v5: nunca marca de arma, e a que vier sai no código.
# v6: simulacro só com sinal claro (pistola real virava simulacro por uma peça colorida do carregador).
# v7: haxixe e outras formas além de crack/cocaína/erva (bloco de haxixe partido em filme plástico, ao lado de uma
# etiqueta com o nome da variedade, virava "objeto arredondado com interior granular" e a etiqueta nem era lida).
# v8: categoria nudez. v9: marca de prioridade de revisão (só com modelo local). v10: captura de tela vira resposta à
# parte (o print de um comprovante cabia em "captura_de_tela" e em "comprovante", e só um dos dois ficava).
ROTEIRO_VERSAO = "descricao-v10"
# Vale também para os vídeos (midia.video). O aspecto é indício para o analista conferir, nunca afirmação.
REGRA_DROGA = (
    "Material com aspecto de entorpecente vai na categoria droga, dizendo o aspecto e com o que é compatível, sem "
    'afirmar (ex.: "pedras/fragmentos amarelados com aspecto compatível com crack", "pó branco compatível com '
    'cocaína", "erva esverdeada ou tablete prensado compatível com maconha", "bloco ou placa marrom, dourado ou '
    'esverdeado, resinoso ou de interior granular/arenoso, compatível com haxixe", "flores secas cobertas de '
    'cristais compatíveis com maconha (skunk)", "comprimidos coloridos com logotipo compatíveis com ecstasy", '
    '"cristais compatíveis com MDMA ou metanfetamina", "selos/cartelas de papel compatíveis com LSD", "porções '
    'embaladas para venda"). Material desconhecido embrulhado em filme plástico ou fita, prensado ou fracionado, '
    'não é "objeto": descreva cor, textura e embalagem e diga com o que é compatível. Etiqueta, adesivo ou '
    "embalagem com nome de variedade de maconha (Kush, Haze, OG, Skunk, Gelato…), folha de maconha desenhada ou "
    "marca de tabacaria/headshop junto do material é indício: transcreva em texto_visivel e cite no detalhe. "
    "Também vão em droga os apetrechos de preparo e venda: balança de precisão (diga o peso do visor), embalagens "
    "pequenas para fracionar (saquinhos, papelotes, pinos, eppendorfs), material prensado, cachimbo ou lata "
    'adaptados. Não use "outro" nem "não é possível determinar" quando o aspecto for compatível com droga: '
    "descreva o que se vê e diga a compatibilidade; cigarro comum, remédio de farmácia e comida não contam."
)
# A marca que mesmo assim vier é tirada no código (itens.sem_marca_de_arma).
REGRA_ARMA = (
    "Arma vai na categoria arma pelo tipo (pistola, revólver, espingarda, fuzil ou arma longa, submetralhadora, "
    "simulacro), com o que se vê: cor, carregador, mira, munição, onde está. Nunca diga marca nem modelo da arma "
    '(Glock, Taurus, Imbel, AK, AR-15…), nem em texto_visivel, nem como "possivelmente": pelo formato muitas armas '
    "são parecidas, e inscrição gravada em arma não é lida com segurança. Se houver inscrição na arma, diga só "
    '"há inscrição na arma (conferir na imagem)"; número de série também não se transcreve. Só chame de simulacro '
    "com sinal claro (ponta laranja ou vermelha, aparência de brinquedo); peça colorida do carregador não é sinal, "
    "e na dúvida descreva como arma."
)
# Vale também para os vídeos (midia.video). A trava em itens.sem_idade_com_nudez tira o que mesmo assim vier de idade.
REGRA_NUDEZ = (
    "Nudez (seios, nádegas ou genitais à mostra) ou ato sexual visível vai na categoria nudez, numa frase curta e "
    'factual, sem detalhar o corpo nem o ato (ex.: "pessoa nua deitada na cama", "duas pessoas em ato sexual", '
    '"pessoa com seios à mostra diante do espelho"); na descrição, diga o mesmo de forma breve, sem descrição '
    "gráfica. Roupa de banho, roupa íntima sem nudez, decote, homem sem camisa, obra de arte e anúncio comum não "
    "contam. Em imagem com nudez ou ato sexual, nunca estime idade nem diga que alguém é criança, adolescente, "
    "menor ou jovem, em nenhum campo: idade não se avalia pela imagem e essa análise é do analista."
)
REGRA_PRIORIDADE = (
    "Só se houver nudez ou ato sexual: em possivel_menor, responda true se alguma pessoa envolvida puder ser menor "
    "de idade, inclusive na dúvida, para o analista examinar primeiro; senão, false. Sem nudez, false. É só uma "
    "marca de prioridade de revisão: não escreva idade nem faixa etária, não descreva o corpo e não mencione esta "
    "marca em nenhum outro campo."
)
# Só para imagem: o vídeo não recebe tipo_imagem nem captura_de_tela.
REGRA_CAPTURA = (
    "tipo_imagem diz o que a imagem é pelo conteúdo; captura_de_tela diz, à parte, se ela é a imagem gerada pelo "
    "próprio aparelho com o que estava na tela (barra de status, botões ou janela de aplicativo, bordas retas). O "
    "print de um comprovante é tipo_imagem comprovante e captura_de_tela true; o mesmo vale para o print de "
    "documento, foto ou meme. Use tipo_imagem captura_de_tela só para a tela que não é nenhum desses (conversa, "
    "aplicativo). Foto de uma tela tirada com outro aparelho (moldura, reflexo, ângulo, ambiente em volta) é "
    "captura_de_tela false."
)
SISTEMA_DESCRICAO = (
    "Você descreve imagens apreendidas em uma investigação, para triagem por um analista. Seja objetivo e factual: "
    "descreva o que é visível, em português do Brasil, sem supor identidade nem intenção. "
    "Não invente texto: em texto_visivel transcreva só o que conseguir ler (vazio se nada for legível). "
    "Em itens, liste apenas elementos de interesse que aparecem de fato (documento pessoal, comprovante "
    "financeiro com valor, dinheiro, arma, droga, veículo, placa, nudez ou ato sexual, "
    "pessoa, local reconhecível, conversa em tela), "
    "cada um com o que se vê no detalhe; não liste categorias ausentes; lista vazia se não houver nenhum. "
    + REGRA_DROGA
    + " "
    + REGRA_ARMA
    + " "
    + REGRA_NUDEZ
    + " "
    + REGRA_CAPTURA
)
# Os tetos (maxLength/maxItems) viram gramática no Ollama: mesmo se o modelo entrar em repetição, o JSON fecha
# antes do limite de tokens de saída. Estão bem acima do que uma resposta normal usa; o texto completo da imagem
# vem do OCR.
SCHEMA_DESCRICAO = {
    "type": "object",
    "additionalProperties": False,
    "required": ["descricao", "tipo_imagem", "captura_de_tela", "texto_visivel", "itens"],
    "properties": {
        "descricao": {"type": "string", "description": "2 a 4 frases", "maxLength": 1000},
        "tipo_imagem": {"type": "string", "enum": list(TIPOS_IMAGEM)},
        "captura_de_tela": {"type": "boolean"},
        "texto_visivel": {"type": "string", "maxLength": 1500},
        "itens": {
            "type": "array",
            "maxItems": 15,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["categoria", "detalhe"],
                "properties": {
                    "categoria": {"type": "string", "enum": list(CATEGORIAS)},
                    "detalhe": {"type": "string", "maxLength": 200},
                },
            },
        },
    },
}


def pede_prioridade(provedor) -> bool:
    """A marca "possível menor" só é pedida a modelo local: com API externa, nem se pergunta."""
    return provedor.perfil.tipo == "ollama" and not provedor.remoto


def com_prioridade(sistema: str, schema: dict, pedir: bool) -> tuple[str, dict]:
    """Instrução e formato da resposta com a marca de prioridade, quando ``pedir``. O campo vai por último, para o
    modelo decidir depois de listar os itens."""
    if not pedir:
        return sistema, schema
    campo = {"type": "boolean", "description": "prioridade de revisão (só com nudez); não é estimativa de idade"}
    novo = {
        **schema,
        "required": [*schema["required"], "possivel_menor"],
        "properties": {**schema["properties"], "possivel_menor": campo},
    }
    return f"{sistema} {REGRA_PRIORIDADE}", novo


def verificar_visao(provedor, autorizacao_caso: str | None = None) -> dict:
    """Ollama: o modelo precisa ser local e ter capacidade de visão. Provedor de API (Azure, compatível com a
    OpenAI): as imagens só saem com ``allow_remote`` no perfil e a autorização registrada no caso, como o texto."""
    from kinsight.llm.provedores import verificar_envio

    if provedor.perfil.tipo != "ollama":
        verificar_envio(provedor, autorizacao_caso)
        return {"modelo": provedor.perfil.modelo, "provedor": provedor.perfil.tipo, "digest": None, "modificado": None}
    if provedor.remoto:
        raise ValueError(
            "A descrição por imagem não envia imagens para fora pelo Ollama: o perfil aponta para um servidor externo."
        )
    d = provedor._post(provedor.perfil.base_url.rstrip("/") + "/api/show", {"model": provedor.perfil.modelo})
    if "vision" not in (d.get("capabilities") or []):
        raise ValueError(f'O modelo {provedor.perfil.modelo} não aceita imagens (sem capacidade "vision" no Ollama).')
    digest = None
    try:
        r = provedor._http.get(provedor.perfil.base_url.rstrip("/") + "/api/tags")
        digest = next(
            (m.get("digest") for m in r.json().get("models", []) if m.get("name") == provedor.perfil.modelo), None
        )
    except Exception:  # proveniência melhor possível; não impede a execução
        log.warning("Digest do modelo %s não obtido no Ollama", provedor.perfil.modelo, exc_info=True)
    return {"modelo": provedor.perfil.modelo, "digest": digest, "modificado": d.get("modified_at")}


def versao_visao(provedor) -> str:
    return f"{provedor.perfil.tipo}:{provedor.perfil.modelo}"


def _texto_descricao(d: dict) -> str:
    partes = [(d.get("descricao") or "").strip()]
    partes.append(_linha_itens(itens_validos(d.get("itens"))))
    if (d.get("texto_visivel") or "").strip():
        partes.append("Texto visível: " + d["texto_visivel"].strip())
    return "\n".join(p for p in partes if p)


def _captura(d: dict) -> dict:
    """``captura_de_tela`` a gravar: verdadeiro quando o próprio tipo já é esse; resposta sem o campo fica sem ele
    (um "não" inventado passaria por resposta do modelo)."""
    if d.get("tipo_imagem") == "captura_de_tela":
        return {"captura_de_tela": True}
    valor = d.get("captura_de_tela")
    return {"captura_de_tela": valor} if isinstance(valor, bool) else {}


def _descrever_imagem(provedor, caminho: str, versao: str, parametros: dict, sha: str | None) -> Registro:
    t0 = time.monotonic()
    img = base64.b64encode(motores.jpeg_reduzido(caminho)).decode()
    pedir = bool(parametros.get("prioridade_revisao"))
    sistema, schema = com_prioridade(SISTEMA_DESCRICAO, SCHEMA_DESCRICAO, pedir)
    resp = provedor.gerar(
        [
            {"role": "system", "content": sistema},
            {"role": "user", "content": "Descreva esta imagem.", "images": [img]},
        ],
        schema,
        "descricao_imagem",
        vigiar_repeticao=True,
    )
    d = resp.dados if isinstance(resp.dados, dict) else {}
    marcas = sem_marca_de_arma(d, ("descricao", "texto_visivel"))
    idade = sem_idade_com_nudez(d, ("descricao",))
    marca = marca_prioridade(d, pedir)
    texto = _texto_descricao(d)
    return Registro(
        "descricao",
        versao,
        "ok" if texto else "vazia",
        texto or None,
        None,
        {
            "tipo_imagem": d.get("tipo_imagem"),
            **_captura(d),
            "itens": d.get("itens") or [],
            "texto_visivel": d.get("texto_visivel") or "",
            "descricao": d.get("descricao"),
            **({"marcas_tiradas": marcas} if marcas else {}),
            **({"idade_tirada": idade} if idade else {}),
            **marca,
            "tokens": [resp.tokens_entrada, resp.tokens_saida],
        },
        parametros,
        sha,
        round(time.monotonic() - t0, 2),
    )


def descrever(
    conn: sqlite3.Connection,
    provedor,
    anexos: list[sqlite3.Row],
    *,
    refazer: bool = False,
    info_modelo: dict | None = None,
    usuario: str | None = None,
    progresso: Callable[[int, int], None] | None = None,
    cancelado: Callable[[], None] | None = None,
) -> Estatisticas:
    """Descrição das imagens legíveis (não miniaturas) pelo modelo de visão. Sugestão da IA: revisar."""
    st = Estatisticas()
    versao = versao_visao(provedor)
    ja = set() if refazer else feitos(conn, "descricao")
    fila = [a for a in anexos if a["tipo"] in ("imagem", "documento") and a["id"] not in ja]
    heranca = Heranca(conn, "descricao", refazer=refazer)
    parametros = {
        "roteiro": ROTEIRO_VERSAO,
        "temperatura": provedor.perfil.temperature,
        "lado_max": 1280,
        "prioridade_revisao": pede_prioridade(provedor),
        **(info_modelo or {}),
    }
    conc = paralelo.concorrencia(provedor, len(fila))
    if conc > 1:
        log.info("Descrição das imagens: %s pedidos ao mesmo tempo (%s)", conc, provedor.nome)

    def preparar(a: sqlite3.Row) -> Registro | Callable[[], Registro | None] | None:
        h = heranca.copia(a["sha256"].lower() if a["sha256"] else None, a["id"])
        if h is not None:
            return h
        if not a["origem"] or not a["origem"].disponivel():
            return None  # sem arquivo: o OCR já registra; não polui a descrição
        return lambda: _descrever_anexo(provedor, a, versao, parametros)

    def concluir(n: int, a: sqlite3.Row, reg: Registro | None) -> None:
        if reg is not None:
            gravar(conn, a["id"], reg, usuario)
            st.contar(reg)
            if reg.herdado_de is None and reg.status in ("ok", "vazia", "ilegivel"):
                heranca.registrar(reg.arquivo_sha256, a["id"])
            atualizar_busca(conn, [a["audio_id"]])
            # Commit a cada item: cada item leva segundos de IA, e uma transação aberta por um lote inteiro
            # segurava o trava de escrita do caso.db por minutos (auditoria das leituras estourava em 30 s
            # e as imagens/conversas davam erro). Mesmo padrão de video.py.
            conn.commit()

    paralelo.executar(fila, preparar, concluir, conc=conc, chave=_chave_sha, progresso=progresso, cancelado=cancelado)
    conn.commit()
    return st


def _chave_sha(a: sqlite3.Row) -> str | None:
    return a["sha256"].lower() if a["sha256"] else None


def _descrever_anexo(provedor, a: sqlite3.Row, versao: str, parametros: dict) -> Registro | None:
    """Fora do banco (roda em outra thread): sonda o arquivo e chama a IA."""
    sha = sonda = None
    try:
        sha = _sha(a)
        with a["origem"].caminho_real(legivel=True) as arquivo:
            sonda = motores.sondar(str(arquivo))
            if sonda.tipo != "imagem" or sonda.miniatura:
                return None
            return _descrever_imagem(provedor, str(arquivo), versao, parametros, sha)
    except ErroConfiguracao:
        raise
    except Exception as e:
        return _falha("Anexo %s: falha na descrição da imagem", "descricao", versao, a, sonda, sha, e)
