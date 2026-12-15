"""Caso portátil: o catálogo de módulos (o que o analista pode levar no pacote).

Um módulo ``pronto`` entra no pacote; os demais aparecem desligados no seletor, com a fase em que chegam. Cada
módulo novo é um ``Modulo`` aqui e um gerador próprio (``dados_modulos.py``); um não mexe nos outros."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Modulo:
    chave: str
    titulo: str
    descricao: str
    fase: str  # fase do projeto em que o módulo chega (``docs/caso-portatil.md``, seção 10)
    depende: tuple[str, ...] = ()
    pronto: bool = False
    fixo: bool = False  # sempre no pacote (não aparece como escolha)
    exige_camadas: tuple[str, ...] = ()  # camadas do recorte sem as quais o módulo não faz sentido
    # Funciona num pacote sem o módulo Conversas ("só mídias"): não depende do texto das mensagens nem do leitor.
    sem_conversas: bool = False


MODULOS: tuple[Modulo, ...] = (
    Modulo(
        "conversas",
        "Conversas e mídias",
        "As mensagens, ligações e mídias do recorte, lidas como num aplicativo de mensagens, com busca no que está "
        "no pacote. Todas as conversas do caso, ou só as que você escolher (as mídias vão só das escolhidas).",
        "F1",
        pronto=True,
        # Desmarcar leva o pacote "só mídias" (ver ``escolhidos`` e ``Recorte.so_midias``): sem a página de conversas,
        # sem o texto das mensagens, só as mídias no Explorador e na Análise.
    ),
    Modulo(
        "integridade",
        "Integridade e custódia",
        "O que o pacote contém, o recorte aplicado, os SHA-256 e como conferir (verificar.py).",
        "F1",
        pronto=True,
        sem_conversas=True,
        fixo=True,
    ),
    Modulo(
        "painel",
        "Painel",
        "Visão geral, Tempo e Comunicação (e Conteúdo e Dinheiro, conforme as camadas), recalculados sobre o recorte.",
        "F2",
        sem_conversas=True,
        pronto=True,
    ),
    Modulo(
        "pessoas",
        "Pessoas",
        "O cadastro de pessoas: telefones e documentos confirmados, conversas, contas e citações dentro do recorte.",
        "F2",
        depende=("conversas",),
        pronto=True,
    ),
    Modulo(
        "identificadores",
        "Identificadores citados",
        "Telefones, CPF/CNPJ, PIX, placas… citados no texto, contados só no que está no pacote.",
        "F2",
        depende=("conversas",),
        pronto=True,
    ),
    Modulo(
        "financeiro",
        "Financeiro e PIX",
        "As chaves PIX consultadas: titular, CPF/CNPJ, instituição e datas. É cadastro do caso: vai inteiro.",
        "F2",
        pronto=True,
        sem_conversas=True,
    ),
    Modulo(
        "sintese",
        "Síntese da IA",
        "Fatos extraídos pela IA e linha do tempo, sobre o recorte (rotulados como IA; precisa da camada Fatos).",
        "F2",
        depende=("conversas",),
        pronto=True,
        exige_camadas=("fatos",),
    ),
    Modulo(
        "contatos",
        "Contatos, ligações e apagados",
        "A agenda do aparelho, o registro de ligações e os itens apagados ou recuperados, em listas simples.",
        "F2",
        depende=("conversas",),
        pronto=True,
    ),
    Modulo(
        "explorador",
        "Explorador e Análise",
        "Todos os itens numa tabela, com filtros que mostram quantos itens há em cada opção. Galeria, linha do tempo e "
        "marcadores chegam em seguida.",
        "F3",
        sem_conversas=True,
        pronto=True,
    ),
    Modulo(
        "emails",
        "E-mails",
        "Os e-mails do recorte, lidos como na página E-mails (caixas, fios, busca com de:/para:/tem:anexo, "
        "marcadores): saem de Conversas. O texto vai sempre; o HTML original, o arquivo dos anexos e o .eml "
        "vão por padrão (dá para desligar).",
        "F5",
        pronto=True,
        sem_conversas=True,  # funciona sozinho: o pacote "só e-mails" (escolha de módulos, não predefinição)
    ),
    Modulo(
        "rede",
        "Rede de vínculos",
        "A rede do recorte e as visões salvas, com camadas, comunidades, rede de uma pessoa e o caminho entre duas "
        "pessoas. Sem filtros nem escolha de aparelhos: só o que as visões salvas já trazem.",
        "F4",
        depende=("pessoas",),
        pronto=True,
    ),
    Modulo(
        "cruzamento",
        "Cruzamento e no mesmo momento",
        "O que as fontes do pacote têm em comum (conversas entre os aparelhos, grupos, números e arquivos), os "
        "momentos fora do padrão (só no pacote do caso inteiro) e, na Análise, o que aconteceu em volta de cada item.",
        "F4",
        depende=("conversas",),
        pronto=True,
    ),
    Modulo(
        "biometria",
        "Vozes e rostos",
        "As pessoas que o analista confirmou pela voz e pelo rosto: os itens do pacote em que aparecem e, com os "
        "arquivos copiados, até três recortes de rosto de cada uma. Grupos sem identidade e sugestões não vão aqui "
        "(são dos módulos Grupos de rostos e Grupos de vozes, com a camada da IA).",
        "F4",
        sem_conversas=True,
        pronto=True,
        exige_camadas=("ia",),  # voz e pessoas pelo rosto são, no pacote, parte da análise da IA
    ),
    Modulo(
        "rostos",
        "Grupos de rostos",
        "A página Rostos como no sistema, só leitura: os grupos de rostos (também os que ninguém identificou) com "
        "as sugestões de quem é, os rostos de cada arquivo e os recortes dos arquivos copiados. É saída da IA, não "
        "confirmada: não leva vetor, quem decidiu nem as buscas por foto.",
        "B1",
        sem_conversas=True,
        pronto=True,
        exige_camadas=("ia", "biometria_grupos"),
    ),
    Modulo(
        "vozes",
        "Grupos de vozes",
        "A página Vozes como no sistema, só leitura: os grupos de voz (também os sem identidade) com as sugestões, "
        "os áudios do pacote de cada voz e as vozes parecidas. É saída da IA, não confirmada: não leva vetor nem "
        "quem decidiu.",
        "B1",
        sem_conversas=True,
        pronto=True,
        exige_camadas=("ia", "biometria_grupos"),
    ),
)

POR_CHAVE = {m.chave: m for m in MODULOS}


def escolhidos(chaves: list[str] | None, camadas: list[str] | None = None) -> list[Modulo]:
    """Os módulos do pacote: os fixos mais os pedidos (vazio: todos os prontos cujas camadas estão no recorte). Erro
    claro para chave desconhecida, módulo ainda não disponível, dependência ou camada faltando. ``camadas``: as do
    recorte (``None``: não confere)."""
    padrao = [m.chave for m in MODULOS if m.pronto and (camadas is None or set(m.exige_camadas) <= set(camadas))]
    pedidos = list(dict.fromkeys(chaves or padrao))
    if desconhecidos := [c for c in pedidos if c not in POR_CHAVE]:
        raise ValueError(f"Módulo desconhecido: {', '.join(desconhecidos)}.")
    if futuros := [POR_CHAVE[c].titulo for c in pedidos if not POR_CHAVE[c].pronto]:
        raise ValueError(f"Ainda não disponível no Caso portátil: {', '.join(futuros)}.")
    for c in pedidos:
        if camadas is not None and (sem := [x for x in POR_CHAVE[c].exige_camadas if x not in camadas]):
            raise ValueError(f"{POR_CHAVE[c].titulo} precisa da camada: {', '.join(sem)}.")
        if faltam := [d for d in POR_CHAVE[c].depende if d not in pedidos]:
            raise ValueError(f"{POR_CHAVE[c].titulo} precisa de: {', '.join(POR_CHAVE[d].titulo for d in faltam)}.")
    if "conversas" not in pedidos and not all(POR_CHAVE[c].sem_conversas for c in pedidos):
        raise ValueError(
            "Sem o módulo Conversas o pacote leva só as mídias: "
            + ", ".join(POR_CHAVE[c].titulo for c in pedidos if not POR_CHAVE[c].sem_conversas)
            + " precisa(m) do texto das conversas."
        )
    if "conversas" not in pedidos and not {"explorador", "emails"} & set(pedidos):
        raise ValueError("Sem o módulo Conversas, as mídias só aparecem no Explorador e Análise: marque-o.")
    fixos = [m.chave for m in MODULOS if m.fixo and m.chave not in pedidos]
    return [m for m in MODULOS if m.chave in pedidos or m.chave in fixos]
