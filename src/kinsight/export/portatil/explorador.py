"""Caso portátil (F3): o módulo Explorador — a tabela de todos os itens do pacote, filtrada no navegador.

Uma linha por item que ficou no pacote, em colunas (um vetor por campo, em vez de um objeto por linha: com centenas
de milhares de itens, é a diferença entre dezenas e centenas de MB na memória do navegador). Os valores que se
repetem (tipo, aplicativo, nome da conversa, remetente) vão num dicionário e a coluna guarda o índice. A tabela sai
em blocos de ``LINHAS_POR_BLOCO`` linhas (``dados/explorador/t<n>.js``), todos lidos quando a página abre; as
contagens de cada filtro e a ordenação rodam no navegador (``web/src/portatil/listas.ts`` é o espelho).

Nada vem de fora do pacote: as linhas saem dos mesmos itens que o leitor leva (já com o recorte aplicado), de modo que o
que o recorte tirou — texto, IA, marcadores — também não está aqui. A prévia é curta de propósito: o texto inteiro, as
mídias e o contexto ficam no leitor, que a linha abre naquele item."""

from __future__ import annotations

LINHAS_POR_BLOCO = 20_000
PREVIA = 120
# Rótulo do tipo no lugar do texto vazio (um áudio sem transcrição ainda é uma linha que o analista quer ver).
ROTULO = {"audio": "[áudio] ", "imagem": "[imagem] ", "video": "[vídeo] ", "figurinha": "[figurinha] "}


def previa(it: dict) -> str:
    texto = " ".join((it.get("texto") or it.get("transcricao") or "").split())
    return (ROTULO.get(it.get("tipo") or "", "") + texto)[:PREVIA]


# Estado da mídia do item no pacote (coluna `mid`): 1 o original está no pacote, 2 só a miniatura, 3 não foi levada.
ORIGINAL, SO_MINIATURA, FORA = 1, 2, 3


def midia_ausente(it: dict) -> bool:
    """Espelho de ``query.SQL_MIDIA_AUSENTE`` sobre o item gravado pelo leitor do Caso portátil."""
    tipo = it.get("tipo") or ""
    tem = bool(it.get("tem_arquivo"))
    anexos = it.get("anexos") or []
    if tipo == "audio" and not tem:
        return True
    if (
        tipo in ("imagem", "video", "documento", "figurinha")
        and not tem
        and not any(x.get("tipo") != "link" and x.get("tem_arquivo") for x in anexos)
    ):
        return True
    return any(x.get("tipo") not in ("link", "outro") and not x.get("tem_arquivo") for x in anexos)


def estado_midia(it: dict) -> int | None:
    """O melhor estado entre os arquivos do item (anexos e o áudio do próprio item); ``None`` se o item não tem arquivo
    no caso. Tem original > só miniatura > fora: o item "tem mídia no pacote" se algum arquivo dele chegou."""
    arquivos = [x for x in it.get("anexos") or [] if x.get("tem_arquivo")]
    if it.get("tem_arquivo"):
        arquivos.append(it)  # o áudio do próprio item: `arquivo` ou `fora`, nunca miniatura
    if not arquivos:
        return None
    if any(x.get("arquivo") for x in arquivos):
        return ORIGINAL
    if any(x.get("so_miniatura") or x.get("miniatura") for x in arquivos):
        return SO_MINIATURA
    return FORA


def visual(it: dict) -> tuple[str | None, str | None]:
    """A mídia que a galeria mostra do item e, quando ela mostra a miniatura, o original que o item aberto usa: a
    primeira imagem, figurinha ou vídeo levada para o pacote. A galeria prefere a miniatura (leve); sem ela, vai a
    cópia para o navegador (JPEG de HEIC, H.264 de HEVC) ou o próprio arquivo; HEIC sem cópia fica sem imagem.
    Num pacote só com miniaturas não há original: (miniatura, None)."""
    for x in it.get("anexos") or []:
        if x.get("tipo") not in ("imagem", "figurinha", "video"):
            continue
        original = x.get("exibicao") or (None if x.get("fmt") == "heic" else x.get("arquivo"))
        if miniatura := x.get("miniatura"):
            return miniatura, original
        if original:
            return original, None
    return None, None


class Tabela:
    """Acumula as linhas conversa a conversa (``conversa``) e devolve os blocos e o dicionário (``saida``)."""

    def __init__(self) -> None:
        # O que a tabela leva e o item do leitor não tem: de onde veio o item (`audios.origem`) e de qual item ele é
        # cópia (`audios.duplicata_de`), por id. O gerador preenche antes das conversas, de uma leitura só.
        self.extras: dict[int, tuple[str | None, int | None]] = {}
        self._dic: dict[str, dict[str, int]] = {
            "tipo": {},
            "app": {},
            "de": {},
            "marcador": {},
            "fonte": {},  # chave = id da fonte (o rótulo entra em `saida`, só das fontes que estão no pacote)
            "conta": {},
            "tconv": {},
            "stm": {},
            "cat": {},  # categorias atribuídas pela IA ao texto (armas, drogas, ocultação…)
            "img": {},  # o que a IA de visão viu na imagem (arma, droga…)
            "tri": {},  # decisão do analista na Triagem (confirmado, descartado, ajustado)
            "ext": {},  # tipo do texto extraído das mídias (OCR, PDF, fala do vídeo, descrição por IA…)
            "stt": {},  # estado da transcrição do áudio
            "org": {},  # de onde veio o item (midia, export_zip, avulso)
            "cgm": {},  # categoria do Gmail
            "ativ": {},  # grupo da ação na Minha Atividade do Google
        }
        self.conversas: dict[int, str] = {}
        self.linhas: list[tuple] = []
        self.com_det = False  # algum item trouxe os blocos de detalhes (retorno do Google com a camada "origem")

    def _i(self, campo: str, valor: str | None) -> int | None:
        if not valor:
            return None
        d = self._dic[campo]
        return d.setdefault(valor, len(d))

    def conversa(self, c: dict) -> None:
        """Acrescenta os itens de uma conversa (``c`` é o que o leitor grava, com o recorte já aplicado)."""
        self.conversas[c["id"]] = c["nome"]
        app = self._i("app", c.get("app"))
        conta = self._i("conta", c.get("conta"))
        tconv = self._i("tconv", c.get("tipo"))
        for it in c["itens"]:
            ia = it.get("ia") or {}
            rel = ia.get("rel")
            voz = (it.get("voz") or {}).get("confere")
            rev = it.get("rev") or {}
            exts = sorted(
                {
                    self._i("ext", e.get("rotulo") or e.get("tipo"))
                    for x in it.get("anexos") or []
                    for e in x.get("extr") or []
                }
                - {None}
            )
            arq, original = visual(it)
            origem, copia_de = self.extras.get(it["id"], (None, None))
            # Só do `det` que o recorte deixou no item (sem a camada "origem" não há de onde filtrar).
            det = it.get("det") or {}
            self.com_det = self.com_det or bool(det)
            atividade = det.get("atividade") or {}
            self.linhas.append(
                (
                    it.get("ts") or "",
                    it["id"],
                    c["id"],
                    self._i("tipo", it.get("tipo")),
                    app,
                    self._i("de", it.get("de")),
                    1 if it.get("de_titular") else 0,
                    rel,
                    1 if it.get("apagado") else 0,
                    1 if it.get("anexos") or it.get("tem_arquivo") else 0,
                    [self._i("marcador", m) for m in it.get("marcadores") or []],
                    previa(it),
                    arq,
                    original,
                    self._i("fonte", str(it["fonte"]) if it.get("fonte") else None),
                    conta,
                    tconv,
                    self._i("stm", it.get("status")),
                    1 if it.get("repetido") else 0,
                    round(it["duracao"]) if it.get("duracao") else None,
                    [self._i("cat", x) for x in ia.get("cats") or []],
                    self._i("tri", ia.get("triagem")),
                    [self._i("img", x) for x in it.get("na_imagem") or []],
                    None if voz is None else (1 if voz else 2),  # 1 = a voz é a do remetente, 2 = diverge
                    exts,
                    rev.get("rel"),  # a relevância que o analista deu (só com a camada da triagem)
                    1 if rev.get("verificado") else 0,
                    self._i("stt", it.get("st_transc")),
                    estado_midia(it),
                    1 if it.get("estado") == "so_miniatura" else 0,  # só a miniatura veio no backup do iCloud
                    1 if it.get("tem_arquivo") else 0,  # arquivo do áudio localizado na extração (filtro "localizado")
                    self._i("org", origem),
                    copia_de,  # id do item de que este é cópia em outra fonte (filtro de duplicatas, outras fontes)
                    # retorno do Google, como as condições de `query.py`
                    self._i("cgm", (det.get("gmail") or {}).get("categoria")),
                    1 if (det.get("drive") or {}).get("compartilhado") else 0,
                    self._i("ativ", atividade.get("grupo")),
                    1 if (atividade.get("local") or {}).get("lat") is not None else 0,
                    1 if midia_ausente(it) else 0,
                )
            )

    def fontes(self) -> list[int]:
        """Os ids das fontes que têm item na tabela (para o gerador buscar só o rótulo dessas)."""
        return sorted(int(k) for k in self._dic["fonte"])

    def saida(
        self, rotulos_fonte: dict[int, str] | None = None, marcadores: dict[str, dict] | None = None
    ) -> tuple[dict, list[dict]]:
        """O dicionário (para o manifesto da tabela) e os blocos de colunas, em ordem de data (sem data, no fim).
        ``rotulos_fonte`` é o rótulo de cada fonte (aparelho) que está na tabela; ``marcadores``, a cor e o comentário
        de cada marcador do caso (só vão os dos marcadores que têm item no pacote: ``meta.marcadores_info``, na mesma
        ordem de ``meta.marcadores``)."""
        self.linhas.sort(key=lambda r: (r[0] == "", r[0], r[1]))  # desempate pelo id: o pacote sai igual a cada geração

        def lista(campo: str) -> list[str]:
            return [k for k, _ in sorted(self._dic[campo].items(), key=lambda kv: kv[1])]

        # Colunas de origem (21.4, 3b): só vão quando dão o que filtrar. Dicionário com um valor só (um aparelho, uma
        # conta…) não é faceta, então a coluna nem sai; sem a coluna o navegador trata como "sem dado" e a faceta some.
        dic_fonte = lista("fonte")
        rotulos = rotulos_fonte or {}
        nomes_fonte = [rotulos.get(int(k)) or f"fonte #{k}" for k in dic_fonte]
        repetidos = {n for n in nomes_fonte if nomes_fonte.count(n) > 1}
        nomes_fonte = [f"{n} (#{k})" if n in repetidos else n for n, k in zip(nomes_fonte, dic_fonte, strict=True)]
        extras = {
            nome: (14 + i) for i, nome in enumerate(("fonte", "conta", "tconv", "stm")) if len(self._dic[nome]) > 1
        }
        # `stt` e `mid` (3d) também só saem quando dão o que filtrar, e valem para o pacote todo (não por bloco):
        # transcrição com um estado só não é faceta, e o estado da mídia só interessa se há mais de um
        mid_util = len({r[28] for r in self.linhas if r[28]}) > 1
        extras_g = ({"stt": None} if len(self._dic["stt"]) > 1 else {}) | ({"mid": None} if mid_util else {})
        blocos = []
        for ini in range(0, len(self.linhas), LINHAS_POR_BLOCO):
            parte = self.linhas[ini : ini + LINHAS_POR_BLOCO]
            blocos.append(
                {
                    nome: [r[i] for r in parte]
                    for i, nome in enumerate(
                        (
                            "ts",
                            "id",
                            "conv",
                            "tipo",
                            "app",
                            "de",
                            "tit",
                            "rel",
                            "apag",
                            "anexo",
                            "marc",
                            "previa",
                            "arq",
                        )
                    )
                }
                # `orig`: o original de quem mostra miniatura na galeria; só existe quando algum item do bloco tem
                # (pacote sem miniatura não ganha a coluna, e o leitor da página trata a falta como "não há")
                | ({"orig": [r[13] for r in parte]} if any(r[13] for r in parte) else {})
                | {nome: [r[i] for r in parte] for nome, i in extras.items()}
                | ({"dup": [r[18] for r in parte]} if any(r[18] for r in parte) else {})
                | ({"dur": [r[19] for r in parte]} if any(r[19] for r in parte) else {})
                # IA (21.4, 3c): só saem quando algum item do bloco tem o dado; sem a camada `ia` (ou `triagem`)
                # nada disso está nos itens e as colunas não existem
                | ({"cats": [r[20] for r in parte]} if any(r[20] for r in parte) else {})
                | ({"tri": [r[21] for r in parte]} if any(r[21] is not None for r in parte) else {})
                | ({"img": [r[22] for r in parte]} if any(r[22] for r in parte) else {})
                | ({"vz": [r[23] for r in parte]} if any(r[23] is not None for r in parte) else {})
                # revisão do analista e mídia (3d): idem
                | ({"ext": [r[24] for r in parte]} if any(r[24] for r in parte) else {})
                | ({"mrel": [r[25] for r in parte]} if any(r[25] is not None for r in parte) else {})
                | ({"ver": [r[26] for r in parte]} if any(r[26] for r in parte) else {})
                | {nome: [r[i] for r in parte] for nome, i in (("stt", 27), ("mid", 28)) if nome in extras_g}
                | ({"smb": [r[29] for r in parte]} if any(r[29] for r in parte) else {})
                # localizado, origem e cópia de (Análise igual, etapa 8): só saem quando algum item do bloco tem o dado
                | ({"loc": [r[30] for r in parte]} if any(r[30] for r in parte) else {})
                | ({"org": [r[31] for r in parte]} if any(r[31] is not None for r in parte) else {})
                | ({"dpd": [r[32] for r in parte]} if any(r[32] is not None for r in parte) else {})
                # Google (etapa 7, D2): categoria do Gmail, Drive compartilhado, grupo da atividade e lugar consultado
                | ({"cgm": [r[33] for r in parte]} if any(r[33] is not None for r in parte) else {})
                | ({"comp": [r[34] for r in parte]} if any(r[34] for r in parte) else {})
                | ({"ativ": [r[35] for r in parte]} if any(r[35] is not None for r in parte) else {})
                | ({"lug": [r[36] for r in parte]} if any(r[36] for r in parte) else {})
                # categoria virtual `midia_ausente` (espelho de `query.SQL_MIDIA_AUSENTE`)
                | ({"ma": [r[37] for r in parte]} if any(r[37] for r in parte) else {})
            )
        meta = {
            "total": len(self.linhas),
            "blocos": len(blocos),
            "tipos": lista("tipo"),
            "apps": lista("app"),
            "remetentes": lista("de"),
            "marcadores": lista("marcador"),
            "marcadores_info": [
                {
                    "cor": (marcadores or {}).get(n, {}).get("cor"),
                    "comentario": (marcadores or {}).get(n, {}).get("comentario"),
                }
                for n in lista("marcador")
            ],
            "fontes": nomes_fonte if "fonte" in extras else [],
            "contas": lista("conta") if "conta" in extras else [],
            "tconvs": lista("tconv") if "tconv" in extras else [],
            "status": lista("stm") if "stm" in extras else [],
            "cats": lista("cat"),
            "imgs": lista("img"),
            "triagens": lista("tri"),
            "exts": lista("ext"),
            "transcricoes": lista("stt") if "stt" in extras_g else [],
            "origens": lista("org"),
            "cats_gmail": lista("cgm"),
            "atividades": lista("ativ"),
            "com_det": self.com_det,
            # os ids das fontes na ordem de `fontes` (o navegador usa o id do caso nos filtros e nas contagens)
            "fontes_ids": [int(k) for k in dic_fonte] if "fonte" in extras else [],
            "com_rev": sum(1 for r in self.linhas if r[25] is not None),
            "verificados": sum(1 for r in self.linhas if r[26]),
            "midia_pacote": "mid" in extras_g,
            "so_miniatura_backup": sum(1 for r in self.linhas if r[29]),
            "analisados": sum(1 for r in self.linhas if r[7] is not None),
            "com_voz": sum(1 for r in self.linhas if r[23] is not None),
            "com_midia": sum(1 for r in self.linhas if r[12]),
            "conversas": {str(k): v for k, v in sorted(self.conversas.items())},
        }
        return meta, blocos
