"""Filtros compartilhados entre API, estatísticas e exportações."""

from __future__ import annotations

import contextlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from urllib.parse import unquote
from zoneinfo import ZoneInfo

from kinsight.anexos_io import tem_arquivo_sql
from kinsight.busca import fts_query

ORDENACOES = {
    "ts": "a.ts_epoch",
    "duracao": "a.duracao",
    "confianca": "a.confianca",
    "conversa": "a.conversa_id",
    "ocorrencias": "a.n_ocorrencias",
    "id": "a.id",
    "llm": "l.relevancia",
    # cabeçalho da tabela da página Análise
    "tipo": "a.tipo",
    "relevancia": "r.relevancia",
    "fonte": "a.fonte_id",
}


# Fontes deixadas fora do caso pelo analista (v21, kinsight.fontes_ativas): os itens delas continuam no banco, mas
# as telas, contagens e relatórios só consideram as fontes ativas. Subconsulta fixa (a tabela é minúscula).
FONTES_FORA = "(SELECT id FROM fontes WHERE fora_em IS NOT NULL)"


def ativa(coluna: str = "a.fonte_id") -> str:
    """Condição SQL: o item (pela coluna da fonte) é de uma fonte ativa no caso."""
    return f"{coluna} NOT IN {FONTES_FORA}"


# arquivo do Drive do Google com link público, pessoas ou grupos além do dono
SQL_COMPARTILHADO = "coalesce(json_extract(a.detalhes, '$.drive.compartilhado'), 0)"
# Natureza do conteúdo do item (filtro ``conteudo``): calculada de ``a.app``, ``a.tipo`` e ``c.tipo``; a primeira
# regra que casar vale. Um app novo cai em "conversa" até ganhar regra aqui (``CONTEUDOS`` dá a ordem na interface).
CONTEUDOS = ("conversa", "email", "ligacao", "arquivos", "fotos", "atividade", "notas", "calendario")
SQL_CONTEUDO = (
    "(CASE WHEN a.app = 'email' THEN 'email' WHEN a.tipo = 'ligacao' THEN 'ligacao' "
    "WHEN a.app IN ('fotos_icloud', 'google_fotos') THEN 'fotos' "
    "WHEN a.app IN ('google_atividade', 'knowledgec', 'biome') THEN 'atividade' "
    "WHEN a.app = 'notas' THEN 'notas' WHEN a.app = 'calendario' THEN 'calendario' "
    "WHEN c.tipo = 'arquivos' OR a.app IN ('aparelho', 'icloud_drive', 'google_drive', 'google_one', 'icloud_backup') "
    "THEN 'arquivos' ELSE 'conversa' END)"
)

# Acervos: o que o caso guarda mas não é diálogo. Cada um tem a sua página; ficam fora de Conversas, do Leitor
# ao vivo e do leitor exportado, mas os itens continuam onde estavam (Análise, Explorador, Painel, Rede, relatório).
# O critério é o ``conversas.app`` (não o ``conversas.tipo``): o backup do WhatsApp no Google Drive e as mídias do
# WhatsApp no backup do iCloud têm ``tipo = 'arquivos'`` mas ``app = 'whatsapp'`` e são conversa de verdade.
# O ingestor grava o mesmo app na conversa e nos itens:
#   arquivos   icloud_drive (apple/itens/drive), google_drive (google/drive), google_one (google/backup, backup do
#              aparelho no Google One), icloud_backup (apple/itens/backup_icloud, Documents do backup),
#              aparelho (ingest/arquivos_aparelho, pastas do usuário no UFDR)
#   fotos      fotos_icloud (apple/itens/fotos), google_fotos (google/fotos)
#   atividade  google_atividade (google/minha_atividade), knowledgec e biome (iPhone; reservados)
#   notas      notas (apple/itens/categorias)   calendario   calendario (apple e google/dados)
APPS_ACERVO: dict[str, str] = {
    "icloud_drive": "arquivos",
    "google_drive": "arquivos",
    "google_one": "arquivos",
    "icloud_backup": "arquivos",
    "aparelho": "arquivos",
    "fotos_icloud": "fotos",
    "google_fotos": "fotos",
    "google_atividade": "atividade",
    "knowledgec": "atividade",
    "biome": "atividade",
    "notas": "notas",
    "calendario": "calendario",
}
# e-mail também não é diálogo (tem a página /emails); cada acervo tem a sua (/arquivos, /fotos, /atividade, /notas…)
APPS_FORA_DE_CONVERSAS = ("email", *APPS_ACERVO)


def sql_dialogo(alias: str = "c") -> str:
    """Condição SQL: a conversa (``alias`` = tabela ``conversas``) é diálogo, isto é, não é e-mail nem acervo."""
    apps = ", ".join(f"'{a}'" for a in APPS_FORA_DE_CONVERSAS)
    return f"coalesce({alias}.app, '') NOT IN ({apps})"


def conteudo_do_acervo(app: str | None) -> str | None:
    """O valor de ``conteudo`` (``CONTEUDOS``) do acervo de ``app``; ``None`` se a conversa é diálogo."""
    return APPS_ACERVO.get(app or "")


SQL_CATEGORIA_GMAIL = "json_extract(a.detalhes, '$.gmail.categoria')"
# Minha Atividade do Google: o grupo da ação; navegação, uso de app e vídeos ficam fora da triagem por padrão (são o
# grosso do volume e dizem pouco, um a um).
SQL_GRUPO_ATIVIDADE = "json_extract(a.detalhes, '$.atividade.grupo')"
SQL_ATIVIDADE_FORA = (
    f"(a.app = 'google_atividade' AND coalesce({SQL_GRUPO_ATIVIDADE}, '') IN ('navegacao', 'app', 'video'))"
)
SQL_LUGAR_CONSULTADO = "(json_extract(a.detalhes, '$.atividade.local.lat') IS NOT NULL)"
# Lugar reconhecido na imagem pelo Google Fotos: palpite pelo conteúdo, nunca localização. O JSON só é lido nos itens do
# Fotos (a guarda corta pela metade o tempo da contagem num caso grande).
JSON_LUGAR_RECONHECIDO = "CASE WHEN a.app = 'google_fotos' THEN a.detalhes END, '$.google_fotos.ponto_sugerido'"
SQL_LUGAR_RECONHECIDO = f"(coalesce(json_array_length({JSON_LUGAR_RECONHECIDO}), 0) > 0)"


def sql_nome_lugar(alias: str) -> str:
    """O nome do lugar como valor de filtro. Há nomes com vírgula, que separa os valores na URL: vai como ``%2C``."""
    return f"replace({alias}.value ->> 'nome', ',', '%2C')"


# Promoções e Social ficam fora da triagem pela IA por padrão (costumam ser boa parte dos e-mails); Atualizações entram.
SQL_GMAIL_PROMOCOES = f"(a.app = 'email' AND coalesce({SQL_CATEGORIA_GMAIL}, '') IN ('Promoções', 'Social'))"


# Google Fotos (dezenas de milhares de mídias da própria conta): OCR, descrição, rostos, triagem e cópias H.264 em lote
# não o pegam sozinhos; escolher os itens ou a conversa, ou pedir, inclui. O vídeo da Live Photo (segundo anexo do
# item) só é processado se for o anexo escolhido.
SQL_GOOGLE_FOTOS = "coalesce(a.app, '') = 'google_fotos'"
SQL_ANEXO_LIVE = "coalesce(x.vinculo, '') = 'live'"


# ─── Pastas dentro da fonte (árvore da página Análise) ──────────────────────
# Item que não traz caminho nem o arquivo de onde saiu: vai para uma pasta própria, para não se confundir com o que
# está direto na raiz da fonte (pasta vazia).
SEM_CAMINHO = "(sem caminho no relatório)/"


def sql_pasta(alias: str = "a") -> str:
    """Expressão SQL com a pasta do item dentro da fonte, sem "/" inicial e terminada em "/" ("" = direto na raiz).

    Com caminho, é a pasta do arquivo, precedida do zip onde ele está (``container``, retornos da Apple e do Google);
    o ``.mbox`` guarda muitos e-mails e entra como pasta. Sem caminho (a mensagem de texto do UFDR), é o arquivo de
    onde o registro saiu (o banco do aplicativo), que também aparece como pasta, com as mensagens dentro. Nas fontes
    antigas do IPED o caminho já vem inteiro, com ">>" entre os contêineres."""
    # o "\\" de relatórios gerados no Windows e o ">>" do IPED separam pastas como o "/"
    caminho = f"replace(replace(coalesce({alias}.path, ''), '\\', '/'), '>>', '/')"
    # CASE antes do json_extract: só quem não tem caminho lê o JSON dos detalhes
    registro = f"coalesce(json_extract({alias}.detalhes, '$.origem[0].arquivo'), '')"
    zip_ = (
        f"CASE WHEN instr({alias}.path, '>>') = 0 THEN coalesce(nullif({alias}.container, '') || '/', '') ELSE '' END"
    )
    # rtrim com "todos os caracteres menos a barra" corta o nome do arquivo e deixa o caminho até a última "/"
    pasta_do_arquivo = (
        f"CASE WHEN lower(substr({alias}.path, -5)) = '.mbox' THEN {caminho} || '/' "
        f"ELSE rtrim({caminho}, replace({caminho}, '/', '')) END"
    )

    def arrumar(x: str) -> str:
        return f"ltrim(replace(replace(replace({x}, ' › ', '/'), '//', '/'), '//', '/'), '/')"

    com_caminho = arrumar(f"{zip_} || {pasta_do_arquivo}")
    barra_invertida = "'\\'"
    pelo_registro = arrumar(f"replace({registro}, {barra_invertida}, '/') || '/'")
    return (
        f"(CASE WHEN coalesce({alias}.path, '') != '' THEN {com_caminho} "
        f"WHEN {registro} != '' THEN {pelo_registro} "
        f"ELSE '{SEM_CAMINHO}' END)"
    )


SQL_PASTA = sql_pasta("a")

_PASTA_RE = re.compile(r"(\d{1,18})([:=])(.*)", re.DOTALL)


def ler_pastas(texto: str) -> list[str]:
    """O parâmetro ``pastas`` da URL: entradas separadas por vírgula, cada uma codificada por conta própria (o caminho
    pode ter vírgula). ``<fonte>:<pasta>`` é a pasta com tudo abaixo e ``<fonte>=<pasta>``, só o que está direto nela.
    Levanta ``ValueError`` se uma entrada não tiver essa forma."""
    saida = []
    for parte in texto.split(","):
        if not parte.strip():
            continue
        entrada = unquote(parte)
        m = _PASTA_RE.fullmatch(entrada)
        if not m:
            raise ValueError(f"Pasta inválida: {entrada[:60]}")
        fonte, modo, pasta = m.groups()
        # a barra no fim é o que impede "abc" de pegar "abcd"
        if pasta and not pasta.endswith("/"):
            pasta += "/"
        saida.append(f"{int(fonte)}{modo}{pasta}")
    return saida


def cond_fontes(alias: str, fontes: list[int], pastas: list[str]) -> tuple[str, list]:
    """Fontes e pastas são um filtro só (OU): o item é de uma das fontes ou está numa das pastas. "" sem nenhum."""
    partes: list[str] = []
    params: list = []
    if fontes:
        partes.append(f"{alias}.fonte_id IN ({','.join('?' * len(fontes))})")
        params.extend(fontes)
    por_fonte: dict[int, tuple[set[str], set[str]]] = {}  # fonte → (com subpastas, só a pasta)
    for entrada in pastas:
        m = _PASTA_RE.fullmatch(entrada)
        if m:
            fonte, modo, pasta = m.groups()
            por_fonte.setdefault(int(fonte), (set(), set()))[modo == "="].add(pasta)
    for fonte, (abaixo, diretas) in sorted(por_fonte.items()):
        if "" in abaixo:  # a fonte inteira
            partes.append(f"{alias}.fonte_id = ?")
            params.append(fonte)
            continue
        conds = []
        params.append(fonte)
        if abaixo:
            # substr, e não LIKE: maiúsculas contam, e "%" e "_" são caracteres comuns de nome de pasta
            pasta_do_item = sql_pasta(alias)
            conds.append(
                f"EXISTS (SELECT 1 FROM json_each(?) jp WHERE substr({pasta_do_item}, 1, length(jp.value)) = jp.value)"
            )
            params.append(json.dumps(sorted(abaixo)))
        if diretas:
            conds.append(f"{sql_pasta(alias)} IN (SELECT value FROM json_each(?))")
            params.append(json.dumps(sorted(diretas)))
        partes.append(f"({alias}.fonte_id = ? AND ({' OR '.join(conds)}))")
    if not partes:
        return "", []
    return (partes[0] if len(partes) == 1 else f"({' OR '.join(partes)})"), params


def principal(alias: str = "a") -> str:
    """Condição SQL: o item conta como a mensagem (não é cópia de outra fonte). A cópia cuja principal é de uma
    fonte fora do caso (decisão do analista, que a remarcação não refaz) passa a contar no lugar dela."""
    return (
        f"({alias}.duplicata_de IS NULL OR {alias}.duplicata_de IN "
        f"(SELECT dx.id FROM audios dx WHERE dx.fonte_id IN {FONTES_FORA}))"
    )


# MD5 (32) ou SHA-256 (64): o comprimento diz qual é.
HASH_RE = r"^([0-9A-Fa-f]{32}|[0-9A-Fa-f]{64})$"


def cond_hash(alias: str, h: str) -> tuple[str, list]:
    """Condição SQL: o item ``alias``, ou um anexo dele, tem o hash. Compara nas duas caixas sem função sobre a coluna,
    para o índice do SHA-256 valer. O MD5 das mídias do backup do Google só existe nos ``detalhes`` do item."""
    coluna = "md5" if len(h) == 32 else "sha256"
    partes = [
        f"SELECT id FROM audios WHERE {coluna} IN (?, ?)",
        f"SELECT audio_id FROM anexos WHERE {coluna} IN (?, ?)",
    ]
    params = [h.upper(), h.lower()] * 2
    if coluna == "md5":
        # Só as conversas do backup, para não ler o JSON de todos os itens do caso.
        partes.append(
            "SELECT bg.id FROM audios bg JOIN conversas cb ON cb.id = bg.conversa_id "
            "WHERE (cb.jid LIKE 'backup_google:%' OR cb.jid LIKE 'google_one:%') "
            "AND json_extract(bg.detalhes, '$.backup_google.md5') = ?"
        )
        params.append(h.lower())
    return f"{alias}.id IN ({' UNION ALL '.join(partes)})", params


# Categoria virtual em ``itens`` / ``nao_itens`` (sem alterar ``audios.tipo``).
# Em Apple/Google, imagem/vídeo/documento/figurinha guardam o arquivo só em ``anexos.contentor_id``, então checamos
# ``audios`` e ``anexos``. Anexos ``link`` e ``outro`` sem arquivo não contam (mesmo critério do selo da interface).
MIDIA_AUSENTE = "midia_ausente"
SQL_MIDIA_AUSENTE = (
    f"((a.tipo = 'audio' AND NOT {tem_arquivo_sql('a', 'audios')}) OR "
    f"(a.tipo IN ('imagem', 'video', 'documento', 'figurinha') AND NOT {tem_arquivo_sql('a', 'audios')} "
    f"AND NOT EXISTS (SELECT 1 FROM anexos x WHERE x.audio_id = a.id "
    f"AND x.tipo != 'link' AND {tem_arquivo_sql('x')})) OR "
    f"EXISTS (SELECT 1 FROM anexos x WHERE x.audio_id = a.id AND x.tipo NOT IN ('link', 'outro') "
    f"AND NOT {tem_arquivo_sql('x')}))"
)


def _cond_itens(valores: list[str]) -> tuple[str, list]:
    """Condição SQL de ``itens`` / ``nao_itens`` combinando ``a.tipo`` com a categoria virtual ``midia_ausente``."""
    tipos = [v for v in valores if v != MIDIA_AUSENTE]
    partes: list[str] = []
    params: list = []
    if tipos:
        partes.append(f"a.tipo IN ({','.join('?' * len(tipos))})")
        params.extend(tipos)
    if MIDIA_AUSENTE in valores:
        partes.append(SQL_MIDIA_AUSENTE)
    return f"({' OR '.join(partes)})", params


# Item cuja transcrição é a do analista: áudio com a versão 'manual' (ou 'manual:<login>', edição do administrador) em
# uso; vídeo com a fala 'analista' em uso num de seus anexos.
SQL_TRANSCRICAO_MANUAL = (
    "(coalesce(a.transcricao_versao, '') = 'manual' OR coalesce(a.transcricao_versao, '') LIKE 'manual:%' OR EXISTS ("
    "SELECT 1 FROM anexos xm JOIN extracoes em ON em.anexo_id = xm.id "
    "WHERE xm.audio_id = a.id AND em.tipo = 'fala' AND em.versao = 'analista' AND em.em_uso = 1))"
)


# Itens em que aparece um rosto achado por uma busca registrada (``rosto_buscas``, filtro por rosto da Análise; ver
# ``rostos.filtro``). Rosto marcado depois como "não é rosto" ou "irrelevante" deixa de contar na hora. Foto de perfil
# não é item: a origem dela não tem anexo e cai na junção.
SQL_ITENS_DO_ROSTO = (
    "FROM rosto_buscas b JOIN json_each(b.resultados) j "
    "JOIN rostos ro ON ro.id = json_extract(j.value, '$.rosto_id') "
    "JOIN rosto_origens o ON o.arquivo_id = ro.arquivo_id JOIN anexos x ON x.id = o.anexo_id "
    "WHERE (ro.marca IS NULL OR ro.marca = 'menor')"
)

_MARCA_MENOR = (
    "EXISTS (SELECT 1 FROM anexos x JOIN extracoes e ON e.anexo_id = x.id WHERE x.audio_id = a.id "
    "AND e.tipo = 'descricao' AND json_extract(e.dados, '$.possivel_menor') = {})"
)
# Tipos de imagem (foto, comprovante…) que a IA de visão deu a cada anexo descrito: uma linha por anexo, ou duas quando
# ela também o marcou como captura de tela e o tipo é outro (o print de um comprovante conta nos dois filtros). O
# ``json_each`` abre as linhas numa passada só. Vale a descrição do modelo que está em uso; com a do analista em uso
# (ela não tem ``dados``), a mais recente do modelo: sem isso, corrigir o texto tiraria a imagem do filtro, e a versão
# antiga de outro modelo contaria junto.
SQL_TIPO_IMAGEM = (
    "SELECT x.audio_id AS audio_id, j.value AS tipo "
    "FROM extracoes e JOIN anexos x ON x.id = e.anexo_id "
    "JOIN json_each(CASE WHEN json_extract(e.dados, '$.captura_de_tela') = 1 "
    "AND json_extract(e.dados, '$.tipo_imagem') IS NOT 'captura_de_tela' "
    "THEN json_array(json_extract(e.dados, '$.tipo_imagem'), 'captura_de_tela') "
    "ELSE json_array(json_extract(e.dados, '$.tipo_imagem')) END) j "
    "WHERE e.tipo = 'descricao' AND e.status = 'ok' AND e.versao != 'analista' "
    "AND NOT EXISTS (SELECT 1 FROM extracoes n WHERE n.anexo_id = e.anexo_id AND n.tipo = 'descricao' "
    "AND n.status = 'ok' AND n.versao != 'analista' "
    "AND (n.em_uso, n.criado_em, n.id) > (e.em_uso, e.criado_em, e.id))"
)
# Prioridade de revisão dada pela IA local a itens com nudez (midia.itens.marca_prioridade). NULL: não se aplica.
# "sem_marca" não quer dizer descartado, e "nao_avaliado" é a nudez descrita sem a pergunta.
SQL_PRIORIDADE = (
    f"CASE WHEN {_MARCA_MENOR.format(1)} THEN 'marcado' WHEN {_MARCA_MENOR.format(0)} THEN 'sem_marca' "
    "WHEN a.id IN (SELECT audio_id FROM midia_itens WHERE categoria = 'nudez') THEN 'nao_avaliado' END"
)


_HORA_ROTINA = r"(?:[01]?\d|2[0-3])"
_RECORTE_ROTINA = rf"(?:[0-6](?:,[0-6])*)?:(?:{_HORA_ROTINA}-{_HORA_ROTINA})?"
# Recortes do mapa da Rotina: "6,0:22-5;1:8-10" = (sáb ou dom, 22h às 5h59) ou (seg, 8h às 10h59); dias vazios = todos
# os dias e faixa vazia = todas as horas. A união dos recortes é o filtro (arrastar com Ctrl soma um retângulo).
ROTINA_RE = re.compile(rf"{_RECORTE_ROTINA}(?:;{_RECORTE_ROTINA}){{0,29}}")


def rotina_recortes(s: str | None) -> list[tuple[list[int], int | None, int | None]]:
    """``rotina`` em (dias, hora_de, hora_até) por recorte; texto fora do formato não filtra nada."""
    if not s or not ROTINA_RE.fullmatch(s):
        return []
    saida = []
    for parte in s.split(";"):
        dias_txt, faixa = parte.split(":")
        dias = sorted({int(d) for d in dias_txt.split(",") if d})
        de, ate = (int(x) for x in faixa.split("-")) if faixa else (None, None)
        if dias or de is not None:
            saida.append((dias, de, ate))
    return saida


@dataclass
class Filtros:
    contas: list[int] = field(default_factory=list)
    conversas: list[int] = field(default_factory=list)
    fontes: list[int] = field(default_factory=list)
    # Pastas dentro das fontes (``ler_pastas``): somam-se a ``fontes`` (OU), são o mesmo filtro.
    pastas: list[str] = field(default_factory=list)
    tipos_conversa: list[str] = field(default_factory=list)
    tipos_item: list[str] = field(default_factory=list)  # audio | texto | imagem | … (coluna audios.tipo)
    conteudo: list[str] = field(default_factory=list)  # conversa | email | ligacao | … (``SQL_CONTEUDO``)
    de: str | None = None  # YYYY-MM-DD (hora local)
    ate: str | None = None  # YYYY-MM-DD (inclusive)
    q: str | None = None
    status: list[str] = field(default_factory=list)
    origem: list[str] = field(default_factory=list)
    duracao_min: float | None = None
    duracao_max: float | None = None
    espelhado: bool | None = None
    localizado: bool | None = None
    verificado: bool | None = None
    relevancia_min: int | None = None
    tag: list[str] = field(default_factory=list)  # qualquer uma das etiquetas
    hora_de: int | None = None  # faixa de hora local (0-23); de > até vira a meia-noite (22 a 5)
    hora_ate: int | None = None
    dia_semana: list[int] = field(default_factory=list)  # 0=domingo … 6=sábado (qualquer um deles)
    rotina: str | None = None  # vários recortes dia×hora do mapa da Rotina, "dias:de-até;…" (qualquer um deles)
    sha256: str | None = None
    llm_rel_min: int | None = None  # relevância atribuída pela análise por LLM
    llm_relevancia: list[int] = field(default_factory=list)  # níveis exatos (0 a 3) atribuídos pela análise por LLM
    categoria: list[str] = field(default_factory=list)  # categorias atribuídas pela análise por LLM (qualquer uma)
    triagem: list[str] = field(default_factory=list)  # pendente | confirmado | ajustado | descartado (qualquer um)
    analisado: bool | None = None  # tem resultado da análise por LLM
    entidade: int | None = None  # cita a entidade (resolução confirmada) ou é conversa com ela
    identificador: str | None = None  # "tipo:valor_norm": cita o identificador (kinsight.identificadores)
    # Gmail: categoria do e-mail (Pessoal, Promoções…) ou "Enviados"; qualquer uma
    categoria_gmail: list[str] = field(default_factory=list)
    # Minha Atividade do Google: grupos (pesquisa, navegacao…; qualquer um) e se traz um lugar consultado
    atividade: list[str] = field(default_factory=list)
    lugar_consultado: bool | None = None
    # Google Fotos: nomes dos lugares que o Google reconheceu na imagem (qualquer um) e se há algum
    lugar_reconhecido: list[str] = field(default_factory=list)
    com_lugar_reconhecido: bool | None = None
    com_midia: bool | None = None  # tem texto extraído dos anexos (OCR, PDF, fala do vídeo, descrição)
    na_imagem: list[str] = field(default_factory=list)  # a IA de visão viu (arma, droga…; qualquer uma delas)
    possivel_menor: list[str] = field(default_factory=list)  # SQL_PRIORIDADE: marcado | sem_marca | nao_avaliado
    tipo_imagem: list[str] = field(default_factory=list)  # SQL_TIPO_IMAGEM (midia.TIPOS_IMAGEM; qualquer um)
    # Marcação por valor nas listas: os campos sem prefixo são o OU (basta um); ``e_``: o item tem que ter cada um;
    # ``nao_``: não pode ter nenhum. Tipo de item só tem ``nao_`` (cada item é de um tipo só).
    e_na_imagem: list[str] = field(default_factory=list)
    e_tipo_imagem: list[str] = field(default_factory=list)
    e_categoria: list[str] = field(default_factory=list)
    e_tag: list[str] = field(default_factory=list)
    e_lugar_reconhecido: list[str] = field(default_factory=list)
    nao_na_imagem: list[str] = field(default_factory=list)
    nao_tipo_imagem: list[str] = field(default_factory=list)
    nao_categoria: list[str] = field(default_factory=list)
    nao_tag: list[str] = field(default_factory=list)
    nao_lugar_reconhecido: list[str] = field(default_factory=list)
    nao_itens: list[str] = field(default_factory=list)
    # Filtro por rosto: ids de buscas registradas (uma por rosto escolhido). ``rostos``: ao menos um; ``e_rostos``:
    # todos (cada um tem que aparecer no item).
    rostos: list[int] = field(default_factory=list)
    e_rostos: list[int] = field(default_factory=list)
    fora_da_triagem: bool = False  # sem análise de texto ou relevância < 2 (não aparece na Triagem)
    voz_remetente: str | None = None  # confere | diverge: a voz do áudio é (ou não) a do remetente declarado
    remetentes: list[str] = field(default_factory=list)  # chave do remetente ou "titular" (qualquer um)
    com_remetente: bool | None = None  # tem remetente (ou é do titular)
    com_tag: bool | None = None  # tem alguma etiqueta
    com_relevancia: bool | None = None  # o analista deu relevância
    apagado: bool | None = None  # apagado no aparelho (recuperado pela extração)
    # Transcrição do analista (a do áudio em uso é a versão 'manual'; a fala do vídeo é a extração 'analista')
    transcricao_manual: bool | None = None
    compartilhado: bool | None = None
    so_miniatura: bool | None = None  # só a miniatura veio no backup (a mídia não); False = sem essas miniaturas
    ids: list[int] | None = None  # só estes itens (ex.: os que faltam numa etapa da central de processamento)
    # Mesma mensagem registrada por mais de uma fonte (v20): "ocultar" mostra cada uma uma vez — esconde a
    # duplicata quando a principal também está no recorte (conversas/fontes filtradas); "so": só as duplicatas.
    duplicatas: str | None = "ocultar"  # ocultar (padrão: contagens e listas contam uma vez) | so | None (todas)
    # Com ``ids``: a cópia só se esconde quando a principal também está entre os ``ids`` (o Caso portátil conta o que
    # foi para o pacote: cópia cuja principal ficou de fora do recorte é a única presença da mensagem ali).
    principal_so_nos_ids: bool = False
    # Caso portátil sem a camada de transcrição: só o que foi achado no texto da mensagem conta como identificador
    # citado (o achado na transcrição ou no texto das mídias não existe no pacote). Só a rede lê este campo.
    identificadores_so_texto: bool = False
    # Inclui os itens das fontes deixadas fora do caso (padrão: só as fontes ativas). Escolher a fonte pelo filtro
    # ``fontes`` também a mostra, mesmo fora do caso (ex.: "ver os itens" na tela de Fontes).
    fora_do_caso: bool = False
    # Filtro combinado (E/OU/NÃO entre blocos de filtros; ver ``ler_combinado``): vale junto com os demais (E).
    combinado: dict | None = None

    def fontes_do_recorte(self) -> list[int]:
        """As fontes que o filtro de fontes/pastas alcança, para o que só se separa por fonte (camadas da rede sem
        item, avisos do painel). Vazia = sem esse filtro."""
        ids = {int(m.group(1)) for x in self.pastas if (m := _PASTA_RE.fullmatch(x))}
        return sorted(ids | set(self.fontes))

    def sql(self, tz: str) -> tuple[str, list]:
        """Devolve (where, params). Tabelas esperadas: audios a, conversas c, revisoes r."""
        w: list[str] = []
        p: list = []
        zi = ZoneInfo(tz)

        def em(coluna: str, valores: list) -> None:
            if valores:
                w.append(f"{coluna} IN ({','.join('?' * len(valores))})")
                p.extend(valores)

        def marcados(molde: str, ou: list, e: list, nao: list) -> None:
            """``molde`` é a condição, com ``<?>`` no lugar das interrogações. OU: basta um; E: cada valor é uma
            condição; NÃO: nenhum deles (o que dá NULL não tem o valor, então passa, como no NÃO do combinado)."""

            def cond(valores: list) -> str:
                return molde.replace("<?>", ",".join("?" * len(valores)))

            if ou:
                w.append(cond(ou))
                p.extend(ou)
            for v in sorted(set(e)):
                w.append(cond([v]))
                p.append(v)
            if nao:
                fora = sorted(set(nao))
                w.append(f"NOT coalesce(({cond(fora)}), 0)")
                p.extend(fora)

        if not self.fora_do_caso and not self.fontes:
            w.append(ativa())
        em("a.conta_id", self.contas)
        em("a.conversa_id", self.conversas)
        cond, ps = cond_fontes("a", self.fontes, self.pastas)
        if cond:
            w.append(cond)
            p.extend(ps)
        em("c.tipo", self.tipos_conversa)
        if self.tipos_item:
            cond, ps = _cond_itens(self.tipos_item)
            w.append(cond)
            p.extend(ps)
        if self.nao_itens:
            cond, ps = _cond_itens(sorted(set(self.nao_itens)))
            w.append(f"NOT coalesce(({cond}), 0)")
            p.extend(ps)
        em(SQL_CONTEUDO, self.conteudo)
        em("a.status_transcricao", self.status)
        em("a.origem", self.origem)
        if self.de:
            w.append("a.ts_epoch >= ?")
            p.append(int(datetime.fromisoformat(self.de).replace(tzinfo=zi).timestamp()))
        if self.ate:
            fim = datetime.fromisoformat(self.ate).replace(hour=23, minute=59, second=59, tzinfo=zi)
            w.append("a.ts_epoch <= ?")
            p.append(int(fim.timestamp()))
        if self.q and (fq := fts_query(self.q)):
            w.append("a.id IN (SELECT rowid FROM audios_fts WHERE audios_fts MATCH ?)")
            p.append(fq)
        if self.duracao_min is not None:
            w.append("a.duracao >= ?")
            p.append(self.duracao_min)
        if self.duracao_max is not None:
            w.append("a.duracao <= ?")
            p.append(self.duracao_max)
        if self.espelhado is not None:
            w.append("a.n_ocorrencias > 1" if self.espelhado else "a.n_ocorrencias <= 1")
        if self.localizado is not None:
            tem = tem_arquivo_sql("a", "audios")
            w.append(tem if self.localizado else f"NOT {tem}")
        if self.verificado is not None:
            w.append("coalesce(r.verificado, 0) = ?")
            p.append(int(self.verificado))
        if self.relevancia_min is not None:
            w.append("coalesce(r.relevancia, -1) >= ?")
            p.append(self.relevancia_min)
        marcados("a.id IN (SELECT audio_id FROM audio_tags WHERE tag IN (<?>))", self.tag, self.e_tag, self.nao_tag)
        hora = "CAST(strftime('%H', a.ts_local) AS INTEGER)"
        if self.hora_de is not None and self.hora_ate is not None and self.hora_de > self.hora_ate:
            # De 22 a 5: vira a meia-noite (22h às 5h59).
            w.append(f"({hora} >= ? OR {hora} <= ?)")
            p.extend([self.hora_de, self.hora_ate])
        else:
            if self.hora_de is not None:
                w.append(f"{hora} >= ?")
                p.append(self.hora_de)
            if self.hora_ate is not None:
                w.append(f"{hora} <= ?")
                p.append(self.hora_ate)
        if self.rotina:
            cond = []
            for dias, de, ate in rotina_recortes(self.rotina):
                partes = []
                if dias:
                    partes.append(f"CAST(strftime('%w', a.ts_local) AS INTEGER) IN ({','.join('?' * len(dias))})")
                    p.extend(dias)
                if de is not None and ate is not None:
                    if de > ate:  # 22 a 5: vira a meia-noite
                        partes.append(f"({hora} >= ? OR {hora} <= ?)")
                    else:
                        partes.append(f"({hora} >= ? AND {hora} <= ?)")
                    p.extend([de, ate])
                if partes:
                    cond.append(f"({' AND '.join(partes)})")
            if cond:
                w.append(f"({' OR '.join(cond)})")
        if self.sha256:
            cond_h, params_h = cond_hash("a", self.sha256)
            w.append(cond_h)
            p.extend(params_h)
        if self.llm_rel_min is not None:
            w.append("l.relevancia >= ?")
            p.append(self.llm_rel_min)
        marcados(
            "a.id IN (SELECT audio_id FROM llm_item_categorias WHERE categoria IN (<?>))",
            self.categoria,
            self.e_categoria,
            self.nao_categoria,
        )
        if self.llm_relevancia:
            w.append(f"l.relevancia IN ({','.join('?' * len(self.llm_relevancia))})")
            p.extend(self.llm_relevancia)
        if self.triagem:
            cond = []
            if "pendente" in self.triagem:
                cond.append("(l.audio_id IS NOT NULL AND l.triagem IS NULL)")
            if outras := [t for t in self.triagem if t != "pendente"]:
                cond.append(f"l.triagem IN ({','.join('?' * len(outras))})")
                p.extend(outras)
            w.append(f"({' OR '.join(cond)})")
        if self.analisado is not None:
            w.append("l.audio_id IS NOT NULL" if self.analisado else "l.audio_id IS NULL")
        if self.entidade is not None:
            from kinsight.entidades import filtro_audios

            cond, ps = filtro_audios(self.entidade)
            w.append(cond)
            p.extend(ps)
        if self.identificador and ":" in self.identificador:
            tipo, valor = self.identificador.split(":", 1)
            w.append("a.id IN (SELECT audio_id FROM identificadores WHERE tipo = ? AND valor_norm = ?)")
            p.extend([tipo, valor])
        if self.categoria_gmail:
            cats = [c for c in self.categoria_gmail if c != "Enviados"]
            cond = []
            if cats:
                cond.append(f"{SQL_CATEGORIA_GMAIL} IN ({','.join('?' * len(cats))})")
                p.extend(cats)
            if "Enviados" in self.categoria_gmail:
                cond.append("(a.app = 'email' AND a.origem = 'google' AND a.de_titular = 1)")
            w.append(f"({' OR '.join(cond)})")
        if self.atividade:
            w.append(f"{SQL_GRUPO_ATIVIDADE} IN ({','.join('?' * len(self.atividade))})")
            p.extend(self.atividade)
        if self.lugar_consultado is not None:
            w.append(("" if self.lugar_consultado else "NOT ") + SQL_LUGAR_CONSULTADO)
        if self.com_lugar_reconhecido is not None:
            w.append(("" if self.com_lugar_reconhecido else "NOT ") + SQL_LUGAR_RECONHECIDO)
        marcados(
            f"EXISTS (SELECT 1 FROM json_each({JSON_LUGAR_RECONHECIDO}) lr0 WHERE {sql_nome_lugar('lr0')} IN (<?>))",
            self.lugar_reconhecido,
            self.e_lugar_reconhecido,
            self.nao_lugar_reconhecido,
        )
        if self.com_midia is not None:
            w.append("a.midia IS NOT NULL" if self.com_midia else "a.midia IS NULL")
        marcados(
            "a.id IN (SELECT audio_id FROM midia_itens WHERE categoria IN (<?>))",
            self.na_imagem,
            self.e_na_imagem,
            self.nao_na_imagem,
        )
        marcados(f"a.id IN (SELECT x.audio_id {SQL_ITENS_DO_ROSTO} AND b.id IN (<?>))", self.rostos, self.e_rostos, [])
        if self.possivel_menor:
            w.append(f"({SQL_PRIORIDADE}) IN ({','.join('?' * len(self.possivel_menor))})")
            p.extend(self.possivel_menor)
        marcados(
            f"a.id IN (SELECT audio_id FROM ({SQL_TIPO_IMAGEM}) WHERE tipo IN (<?>))",
            self.tipo_imagem,
            self.e_tipo_imagem,
            self.nao_tipo_imagem,
        )
        if self.fora_da_triagem:
            w.append("(l.audio_id IS NULL OR l.relevancia < 2)")
        if self.voz_remetente in ("confere", "diverge"):
            w.append("a.id IN (SELECT audio_id FROM voz_audios WHERE confere_remetente = ?)")
            p.append(int(self.voz_remetente == "confere"))
        if self.remetentes:
            cond = ["coalesce(a.de_titular, 0) = 1"] if "titular" in self.remetentes else []
            if outros := [r for r in self.remetentes if r != "titular"]:
                cond.append(f"(coalesce(a.de_titular, 0) = 0 AND a.remetente IN ({','.join('?' * len(outros))}))")
                p.extend(outros)
            w.append(f"({' OR '.join(cond)})")
        if self.com_remetente is not None:
            tem = "(coalesce(a.de_titular, 0) = 1 OR a.remetente IS NOT NULL)"
            w.append(tem if self.com_remetente else f"NOT {tem}")
        if self.com_tag is not None:
            w.append(("" if self.com_tag else "NOT ") + "EXISTS (SELECT 1 FROM audio_tags t0 WHERE t0.audio_id = a.id)")
        if self.com_relevancia is not None:
            w.append("r.relevancia IS NOT NULL" if self.com_relevancia else "r.relevancia IS NULL")
        if self.dia_semana:
            w.append(f"CAST(strftime('%w', a.ts_local) AS INTEGER) IN ({','.join('?' * len(self.dia_semana))})")
            p.extend(self.dia_semana)
        if self.apagado is not None:
            w.append(
                "(a.deleted = 1 OR a.carved = 1)"
                if self.apagado
                else "coalesce(a.deleted, 0) = 0 AND coalesce(a.carved, 0) = 0"
            )
        if self.compartilhado is not None:
            w.append(f"{'' if self.compartilhado else 'NOT '}{SQL_COMPARTILHADO}")
        if self.transcricao_manual is not None:
            w.append(("" if self.transcricao_manual else "NOT ") + SQL_TRANSCRICAO_MANUAL)
        if self.so_miniatura is not None:
            w.append(
                "a.estado_origem = 'so_miniatura'"
                if self.so_miniatura
                else "coalesce(a.estado_origem, '') != 'so_miniatura'"
            )
        if self.ids is not None:
            w.append("a.id IN (SELECT value FROM json_each(?))")
            p.append(json.dumps(self.ids))
        if self.combinado:
            cond, ps = _sql_combinado(self.combinado, tz)
            w.append(cond)
            p.extend(ps)
        if self.duplicatas == "so":
            w.append("a.duplicata_de IS NOT NULL")
        elif self.duplicatas == "ocultar":
            cond, ps = ["dp.id = a.duplicata_de"], []
            if not self.fora_do_caso:
                cond.append(ativa("dp.fonte_id"))
            if self.principal_so_nos_ids and self.ids is not None:
                cond.append("dp.id IN (SELECT value FROM json_each(?))")
                ps.append(json.dumps(self.ids))
            if self.conversas:
                cond.append(f"dp.conversa_id IN ({','.join('?' * len(self.conversas))})")
                ps.extend(self.conversas)
            recorte, params_recorte = cond_fontes("dp", self.fontes, self.pastas)
            if recorte:
                cond.append(recorte)
                ps.extend(params_recorte)
            cond_h, params_h = cond_principal_hash(self, tz)
            cond.extend(cond_h)
            ps.extend(params_h)
            w.append(f"(a.duplicata_de IS NULL OR NOT EXISTS (SELECT 1 FROM audios dp WHERE {' AND '.join(cond)}))")
            p.extend(ps)
        return (" AND ".join(w) if w else "1=1"), p


# Parâmetros da barra de filtros (os da URL, como a API recebe) → campo de ``Filtros`` e tipo.
_PARAMETROS: dict[str, tuple[str, str]] = {
    "contas": ("contas", "ints"),
    "conversas": ("conversas", "ints"),
    "fontes": ("fontes", "ints"),
    "pastas": ("pastas", "pastas"),
    "tipos": ("tipos_conversa", "strs"),
    "itens": ("tipos_item", "strs"),
    "conteudo": ("conteudo", "strs"),
    "na_imagem": ("na_imagem", "strs"),
    "possivel_menor": ("possivel_menor", "strs"),
    "tipo_imagem": ("tipo_imagem", "strs"),
    "categoria_gmail": ("categoria_gmail", "strs"),
    "atividade": ("atividade", "strs"),
    "lugar_consultado": ("lugar_consultado", "bool"),
    "lugar_reconhecido": ("lugar_reconhecido", "strs"),
    "com_lugar_reconhecido": ("com_lugar_reconhecido", "bool"),
    "status": ("status", "strs"),
    "origem": ("origem", "strs"),
    "de": ("de", "str"),
    "ate": ("ate", "str"),
    "q": ("q", "str"),
    "tag": ("tag", "strs"),
    "sha256": ("sha256", "str"),
    "categoria": ("categoria", "strs"),
    "triagem": ("triagem", "strs"),
    "voz_remetente": ("voz_remetente", "str"),
    "remetentes": ("remetentes", "strs"),
    "com_remetente": ("com_remetente", "bool"),
    "com_tag": ("com_tag", "bool"),
    "com_relevancia": ("com_relevancia", "bool"),
    "dur_min": ("duracao_min", "float"),
    "dur_max": ("duracao_max", "float"),
    "relevancia_min": ("relevancia_min", "int"),
    "hora_de": ("hora_de", "int"),
    "hora_ate": ("hora_ate", "int"),
    "dia_semana": ("dia_semana", "ints"),
    "rotina": ("rotina", "str"),
    "llm_rel_min": ("llm_rel_min", "int"),
    "entidade": ("entidade", "int"),
    "identificador": ("identificador", "str"),
    "espelhado": ("espelhado", "bool"),
    "localizado": ("localizado", "bool"),
    "verificado": ("verificado", "bool"),
    "analisado": ("analisado", "bool"),
    "com_midia": ("com_midia", "bool"),
    "apagado": ("apagado", "bool"),
    "transcricao_manual": ("transcricao_manual", "bool"),
    "compartilhado": ("compartilhado", "bool"),
    "so_miniatura": ("so_miniatura", "bool"),
    "fora_da_triagem": ("fora_da_triagem", "bool"),
    "rostos": ("rostos", "ints"),
    "e_rostos": ("e_rostos", "ints"),
    **{
        k: (k, "strs")
        for k in (
            "e_na_imagem",
            "e_tipo_imagem",
            "e_categoria",
            "e_tag",
            "e_lugar_reconhecido",
            "nao_na_imagem",
            "nao_tipo_imagem",
            "nao_categoria",
            "nao_tag",
            "nao_lugar_reconhecido",
            "nao_itens",
        )
    },
}


def filtros_de_parametros(params: dict[str, str]) -> Filtros:
    """Os filtros guardados como na URL (visão salva da rede): ``{"de": "2024-01-01", "fontes": "1,2"}``.

    Chave desconhecida ou valor inválido é ignorado; ``pendente`` (central de processamento) e ``modo`` da busca não
    valem aqui."""
    f = Filtros()
    for k, v in params.items():
        if k == "combinado":
            with contextlib.suppress(CombinadoInvalido):
                f.combinado = ler_combinado(str(v)) if v else None
            continue
        if k == "duplicatas":
            f.duplicatas = None if v == "todas" else v if v in ("ocultar", "so") else f.duplicatas
            continue
        if k not in _PARAMETROS or v is None or str(v).strip() == "":
            continue
        campo, tipo = _PARAMETROS[k]
        s = str(v).strip()
        try:
            if tipo == "pastas":
                valor = ler_pastas(s)
            elif tipo == "ints":
                valor = [int(x) for x in s.split(",") if x.strip().isdigit()]
            elif tipo == "strs":
                valor = [x.strip() for x in s.split(",") if x.strip()]
            elif tipo == "int":
                valor = int(s)
            elif tipo == "float":
                valor = float(s)
            elif tipo == "bool":
                valor = s.lower() in ("1", "true", "sim")
            else:
                valor = s
        except ValueError:
            continue
        setattr(f, campo, valor)
    return f


# ─── Filtro combinado ────────────────────────────────────────────────────────
# Uma expressão em árvore sobre os filtros da barra: grupo {"o": "e"|"ou", "i": [nós]} ("todos de"/"qualquer de")
# e bloco {"f": {parâmetros da URL}, "r": "rótulo"}; qualquer nó pode ter "n": 1 (NÃO). Os blocos são cópias dos
# filtros (pronto, salvo ou condição avulsa) no momento em que entraram: a URL basta para refazer o resultado.

MAX_BLOCOS = 20
MAX_NIVEIS = 3  # grupos dentro de grupos
MAX_TEXTO = 12000

_DATA = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_FAIXAS = {"hora_de": (0, 23), "hora_ate": (0, 23), "relevancia_min": (0, 3), "llm_rel_min": (0, 3)}


class CombinadoInvalido(ValueError):
    pass


def _valor_ok(k: str, s: str) -> bool:
    tipo = _PARAMETROS.get(k, ("", "str"))[1]
    try:
        if k in ("de", "ate"):
            return bool(_DATA.match(s)) and bool(datetime.fromisoformat(s))
        if k == "duplicatas":
            return s in ("ocultar", "so", "todas")
        if k == "sha256":
            return bool(re.fullmatch(HASH_RE, s))
        if k == "dia_semana":
            return bool(re.fullmatch(r"[0-6](,[0-6])*", s))
        if k == "rotina":
            return bool(ROTINA_RE.fullmatch(s))
        if tipo == "int":
            lo, hi = _FAIXAS.get(k, (-(2**62), 2**62))
            return lo <= int(s) <= hi
        if tipo == "float":
            return float(s) == float(s)
        if tipo == "pastas":
            ler_pastas(s)
        if tipo == "ints":
            return all(x.strip().isdigit() for x in s.split(",") if x.strip())
        if tipo == "bool":
            return s in ("true", "false", "1", "0")
    except ValueError:
        return False
    return True


def _validar_bloco(f: object) -> dict[str, str]:
    if not isinstance(f, dict) or not f:
        raise CombinadoInvalido("Bloco sem filtros.")
    saida: dict[str, str] = {}
    for k, v in f.items():
        if k not in _PARAMETROS and k != "duplicatas":
            raise CombinadoInvalido(f"Filtro desconhecido no bloco: {k}.")
        if not isinstance(v, str | int | float | bool) or len(str(v)) > 4000:
            raise CombinadoInvalido(f"Valor inválido em {k}.")
        s = str(v).strip().lower() if isinstance(v, bool) else str(v).strip()
        if not s:
            continue
        if not _valor_ok(k, s):
            raise CombinadoInvalido(f"Valor inválido em {k}: {s[:40]}.")
        saida[k] = s
    if not saida:
        raise CombinadoInvalido("Bloco sem filtros.")
    return saida


def _validar_no(no: object, nivel: int, blocos: list[int]) -> dict:
    if not isinstance(no, dict):
        raise CombinadoInvalido("Expressão mal formada.")
    nao = {"n": 1} if no.get("n") else {}
    if "f" in no:
        blocos[0] += 1
        if blocos[0] > MAX_BLOCOS:
            raise CombinadoInvalido(f"Blocos demais (máximo {MAX_BLOCOS}).")
        rotulo = no.get("r")
        if rotulo is not None and (not isinstance(rotulo, str) or len(rotulo) > 80):
            raise CombinadoInvalido("Rótulo de bloco inválido.")
        return {"f": _validar_bloco(no["f"]), **({"r": rotulo} if rotulo else {}), **nao}
    if no.get("o") not in ("e", "ou") or not isinstance(no.get("i"), list):
        raise CombinadoInvalido("Grupo mal formado (precisa de o = e|ou e da lista i).")
    if nivel > MAX_NIVEIS:
        raise CombinadoInvalido(f"Grupos dentro de grupos demais (máximo {MAX_NIVEIS} níveis).")
    itens = [_validar_no(x, nivel + 1, blocos) for x in no["i"]]
    if not itens:
        raise CombinadoInvalido("Grupo vazio.")
    return {"o": no["o"], "i": itens, **nao}


def ler_combinado(texto: str) -> dict:
    """O filtro combinado da URL (JSON), conferido: limites de blocos e níveis, filtros conhecidos e valores válidos.
    Levanta ``CombinadoInvalido`` com a explicação."""
    if len(texto) > MAX_TEXTO:
        raise CombinadoInvalido("Filtro combinado grande demais.")
    try:
        no = json.loads(texto)
    except ValueError:
        raise CombinadoInvalido("Filtro combinado ilegível (JSON inválido).") from None
    return _validar_no(no, 1, [0])


def blocos_do_combinado(no: dict) -> list[dict]:
    """Os blocos (folhas) da expressão, na ordem em que aparecem."""
    return [no] if "f" in no else [b for x in no["i"] for b in blocos_do_combinado(x)]


def _sql_combinado(no: dict, tz: str) -> tuple[str, list]:
    if "f" in no:
        f = filtros_de_parametros(no["f"])
        # Fontes fora do caso e cópias entre fontes valem uma vez só, no filtro de fora (o da barra).
        f.fora_do_caso = True
        if f.duplicatas == "ocultar":
            f.duplicatas = None
        cond, p = f.sql(tz)
    else:
        partes = [_sql_combinado(x, tz) for x in no["i"]]
        junta = " AND " if no["o"] == "e" else " OR "
        cond = junta.join(f"({c})" for c, _ in partes)
        p = [v for _, ps in partes for v in ps]
    # NÃO: o que dá NULL (ex.: sem análise da IA) não passa no filtro, então passa na negação.
    return (f"NOT coalesce(({cond}), 0)", p) if no.get("n") else (f"({cond})", p)


def cond_principal_hash(f: Filtros, tz: str) -> tuple[list[str], list]:
    """O que a principal ``dp`` precisa ter a mais para esconder a cópia quando o filtro é por hash (o da barra ou um
    bloco do combinado): se só a cópia tem o hash, sumiria do resultado."""
    cond: list[str] = []
    params: list = []
    if f.sha256:
        cond_h, params_h = cond_hash("dp", f.sha256)
        cond.append(cond_h)
        params.extend(params_h)
    if f.combinado and any("sha256" in b["f"] for b in blocos_do_combinado(f.combinado)):
        # A expressão inteira, não só o hash: num OU, a principal também passa por outro bloco.
        cond_c, params_c = _sql_combinado(f.combinado, tz)
        cond.append(f"dp.id IN (SELECT a.id {BASE_FROM} WHERE {cond_c})")
        params.extend(params_c)
    return cond, params


BASE_FROM = """
FROM audios a
LEFT JOIN conversas c ON c.id = a.conversa_id
LEFT JOIN contas ct ON ct.id = a.conta_id
LEFT JOIN revisoes r ON r.audio_id = a.id
LEFT JOIN llm_itens l ON l.audio_id = a.id
LEFT JOIN nomes_fonte nfc ON nfc.chave = c.numero
LEFT JOIN nomes_fonte nfr ON nfr.chave = a.remetente
"""
