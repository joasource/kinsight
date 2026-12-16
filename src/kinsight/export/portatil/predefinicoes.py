"""Caso portátil (F5): predefinições — conjuntos prontos de valores do recorte para quem vai abrir o pacote.

Uma predefinição só **preenche** o que o analista não escolheu: camadas, modo e tipos de mídia e contexto. Quem aplica é
a página e a linha de comando (que passam os valores explícitos à operação); o servidor só registra o nome no manifesto,
com o aviso de que a predefinição foi alterada quando os valores do pacote não são mais os dela (o nome é uma promessa
sobre o que o pacote leva, então não pode sobrar depois de uma mudança).

O que cada nome promete (e o que os testes conferem com sentinelas):

- **equipe** — a análise inteira (IA, triagem, comentários, marcadores, fatos, dossiês…), com mídia. O que é de IA
  continua rotulado como IA nas telas do pacote.
- **integral** — as conversas como estão na extração, com a transcrição e o texto das mídias (gerados por máquina e
  rotulados assim), a origem e os hashes. Nada da IA e nada do analista.
- **defesa** — só o que a extração traz: mensagens, mídias, membros dos grupos, origem e hashes. **Nenhum conteúdo
  gerado
  por máquina** (transcrição, texto das mídias, IA) e nenhuma nota do analista.
- **prova** — só os itens com os marcadores escolhidos, com 3 mensagens de contexto antes e depois, e a análise do
  analista sobre eles (transcrição, IA, triagem, comentários, marcadores, origem e hashes).
- **leve** — a análise inteira, sem copiar nenhuma mídia (cabe em qualquer pendrive).
- **leve_miniaturas** — a análise inteira com só as miniaturas das mídias (sem originais; áudio não tem miniatura).

As predefinições com mídia levam original + miniatura de todos os tipos (o padrão); o modo e os tipos são campos como
os outros: se o analista mexer, o manifesto registra "alterada".
"""

from __future__ import annotations

from kinsight.export.leitor import midia_pacote as mp
from kinsight.export.leitor.recorte import TODAS

PREDEFINICOES: dict[str, dict] = {
    "equipe": {
        "titulo": "Equipe (com IA)",
        "descricao": "A análise inteira: IA, triagem, comentários, marcadores, fatos e dossiês, com as mídias.",
        "valores": {
            "camadas": [*TODAS, "biometria_grupos"],
            "midia": mp.PADRAO,
            "tipos_midia": list(mp.TIPOS_MIDIA),
            "contexto": 0,
        },
    },
    "integral": {
        "titulo": "Integral (sem IA)",
        "descricao": "As conversas como estão na extração, com a transcrição e o texto das mídias, a origem e os "
        "hashes. Nada da IA e nada do analista.",
        "valores": {
            "camadas": ["transcricao_auto", "transcricao_manual", "membros", "origem", "hashes"],
            "midia": mp.PADRAO,
            "tipos_midia": list(mp.TIPOS_MIDIA),
            "contexto": 0,
        },
    },
    "defesa": {
        "titulo": "Defesa e juízo (sem IA)",
        "descricao": "Só o que a extração traz: mensagens, mídias, membros dos grupos, origem e hashes. Nenhum "
        "conteúdo gerado por máquina (transcrição, texto das mídias, IA) e nenhuma nota do analista.",
        "valores": {
            "camadas": ["membros", "origem", "hashes"],
            "midia": mp.PADRAO,
            "tipos_midia": list(mp.TIPOS_MIDIA),
            "contexto": 0,
        },
    },
    "prova": {
        "titulo": "Só prova (marcados)",
        "descricao": "Só os itens com os marcadores escolhidos, com 3 mensagens de contexto antes e depois, e a "
        "análise do analista sobre eles.",
        "valores": {
            "camadas": [
                "transcricao_auto",
                "transcricao_manual",
                "ia",
                "triagem",
                "comentarios",
                "marcadores",
                "origem",
                "hashes",
            ],
            "midia": mp.PADRAO,
            "tipos_midia": list(mp.TIPOS_MIDIA),
            "contexto": 3,
        },
        "exige_marcadores": True,
    },
    "leve": {
        "titulo": "Leve (sem mídia)",
        "descricao": "A análise inteira, sem copiar nenhuma mídia.",
        "valores": {"camadas": list(TODAS), "midia": mp.NENHUMA, "tipos_midia": list(mp.TIPOS_MIDIA), "contexto": 0},
    },
    "leve_miniaturas": {
        "titulo": "Leve com miniaturas",
        "descricao": "A análise inteira, com só as miniaturas das mídias (sem os originais nem os áudios): cabe em "
        "qualquer pendrive e mostra as fotos e os quadros dos vídeos.",
        "valores": {"camadas": list(TODAS), "midia": mp.MINIATURAS, "tipos_midia": list(mp.TIPOS_MIDIA), "contexto": 0},
    },
}


def validar(chave: str | None, marcadores: list[str]) -> None:
    if not chave:
        return
    if chave not in PREDEFINICOES:
        raise ValueError(f"Predefinição inválida: {chave}.")
    if PREDEFINICOES[chave].get("exige_marcadores") and not marcadores:
        raise ValueError(f"A predefinição “{PREDEFINICOES[chave]['titulo']}” precisa de ao menos um marcador.")


def registro(chave: str | None, camadas: list[str], midia: str, tipos_midia: list[str], contexto: int) -> dict | None:
    """O que o manifesto guarda: a predefinição pedida e se os valores do pacote ainda são os dela."""
    if not chave or chave not in PREDEFINICOES:
        return None
    v = PREDEFINICOES[chave]["valores"]
    igual = (sorted(camadas), midia, sorted(tipos_midia), contexto) == (
        sorted(v["camadas"]),
        v["midia"],
        sorted(v["tipos_midia"]),
        v["contexto"],
    )
    return {"chave": chave, "titulo": PREDEFINICOES[chave]["titulo"], "alterada": not igual}


def lista() -> list[dict]:
    return [
        {
            "chave": k,
            "titulo": v["titulo"],
            "descricao": v["descricao"],
            **v["valores"],
            "copiar_arquivos": v["valores"]["midia"] != mp.NENHUMA,  # o campo de antes da escolha do modo
        }
        for k, v in PREDEFINICOES.items()
    ]
