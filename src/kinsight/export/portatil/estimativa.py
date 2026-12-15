"""O que o pacote levaria, antes de gerar: itens, arquivos, tamanho estimado e avisos."""

from __future__ import annotations

import json
import sqlite3

from kinsight.anexos_io import tem_arquivo_sql
from kinsight.export.leitor import midia_pacote as mp
from kinsight.export.leitor import previa_com_midia as previa_leitor
from kinsight.export.leitor import recorte as rc
from kinsight.export.leitor.pacote import _nomes_rem
from kinsight.export.leitor.recorte import Recorte

from . import biometria as modulo_biometria
from . import biometria_grupos as modulo_grupos
from . import cruzamento as modulo_cruzamento
from . import predefinicoes
from .modulos import MODULOS, escolhidos
from .selecao import conversas_escolhidas, nomes_fonte, recorte_emails, sem_leitor, separar_acervos, separar_emails

HTML_SOBRE_EML = 0.35
CONVERSA_GRANDE = 20000  # acima disso a conversa abre mais devagar (o leitor monta todos os balões)
AVISO_TAMANHO_GB = 4  # mídia acima disso não cabe em pendrive formatado em FAT32 (limite de 4 GB por arquivo e muitos
#                       pendrives menores): a prévia avisa e sugere miniaturas, limite de vídeo ou recorte


def _milhar(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def _anexos_de_email(conn: sqlite3.Connection, ids: list[int]) -> tuple[int, int]:
    """``(arquivos, bytes)`` dos anexos desses e-mails que o caso tem."""
    r = conn.execute(
        f"SELECT count(*), coalesce(sum(x.tamanho), 0) FROM anexos x WHERE {tem_arquivo_sql('x')} "
        "AND x.tipo != 'link' AND x.audio_id IN (SELECT value FROM json_each(?))",
        (json.dumps(ids),),
    ).fetchone()
    return r[0], r[1]


def _eml_de_email(conn: sqlite3.Connection, ids: list[int]) -> tuple[int, int]:
    """``(arquivos, bytes)`` dos ``.eml``: o do UFDR e o "só cabeçalho" não têm original."""
    r = conn.execute(
        "SELECT count(*), coalesce(sum(a.tamanho), 0) FROM audios a JOIN emails e ON e.item_id = a.id "
        "WHERE e.so_cabecalho = 0 AND a.origem != 'ufdr' AND a.id IN (SELECT value FROM json_each(?))",
        (json.dumps(ids),),
    ).fetchone()
    return r[0], r[1]


def previa(
    conn: sqlite3.Connection,
    conversas: list[int] | None = None,
    recorte: Recorte | None = None,
    modulos: list[str] | None = None,
    copiar: bool | None = None,
    midia: str | None = None,
    tipos_midia: list[str] | None = None,
    fuso: str = "America/Sao_Paulo",
    emails_anexos: bool = True,
    emails_eml: bool = True,
    emails_html: bool = True,
) -> dict:
    """O que o pacote levaria: por módulo, itens, arquivos, tamanho estimado e avisos; e as camadas e as predefinições
    (o que a página mostra para o analista escolher). ``midia``/``tipos_midia``: como e quais mídias vão
    (``midia_pacote``); ``copiar`` é o controle antigo (False: nenhuma; True: originais)."""
    modo = mp.resolver_modo(midia, copiar)
    mp.validar(modo, tipos_midia)
    tipos = mp.normalizar_tipos(tipos_midia)
    r = recorte or Recorte()
    escolhidos_ = escolhidos(modulos, r.camadas)
    r = sem_leitor(r, escolhidos_)
    ids_todos = conversas_escolhidas(conn, conversas)
    ids, ids_email = separar_emails(conn, ids_todos, escolhidos_)
    ids, ids_acervo = separar_acervos(conn, ids, escolhidos_)
    # o acervo vai nos módulos Análise/Explorador (mídia e tamanho contam), mas não é conversa da lista do leitor
    ids_leitor = sorted([*ids, *ids_acervo])
    p = previa_leitor(conn, ids_leitor, [], r, modo, tipos) if ids_leitor else {}
    itens = p.get("itens", 0)
    por_conversa = {}
    sel: dict = {}
    if ids_leitor:
        sel = rc.selecionar(conn, ids_leitor, [], r)
        por_conversa = {k: len(v) for k, v in sel.items() if k not in ids_acervo}
    # contados sempre, com ou sem o módulo marcado: a tela desliga o módulo quando não há e-mail no recorte
    de_email = rc.conversas_de_email(conn, ids_todos)
    no_recorte_email = rc.selecionar(conn, de_email, [], recorte_emails(r)) if de_email else {}
    emails_no_recorte = sum(len(v) for v in no_recorte_email.values())
    n_emails = emails_no_recorte if ids_email else 0
    maior = max(por_conversa.values(), default=0)
    bytes_midia = p.get("bytes", 0) + p.get("bytes_miniaturas", 0)
    n_anexos = n_eml = 0
    bytes_html = 0
    if n_emails:
        ids_no_recorte = [i for v in no_recorte_email.values() for i in v]
        if emails_anexos:
            n_anexos, b = _anexos_de_email(conn, ids_no_recorte)
            bytes_midia += b
        n_originais, b = _eml_de_email(conn, ids_no_recorte)
        if emails_eml:
            n_eml = n_originais
            bytes_midia += b
        if emails_html:  # o HTML higienizado pesa cerca de 1/3 do .eml
            bytes_html = int(b * HTML_SOBRE_EML)
    recortes = 0
    if modo != mp.NENHUMA and any(
        m.chave in ("biometria", "rostos") for m in escolhidos_
    ):  # recortes de rosto: poucos e pequenos, mas contam
        recortes, bytes_recortes = modulo_biometria.estimativa(conn)
        bytes_midia += bytes_recortes
    acessos = 0  # os que iriam em "No mesmo momento" (precisa de Cruzamento e Explorador); a caixa os tira
    if ids and {"cruzamento", "explorador"} <= {m.chave for m in escolhidos_}:
        no_recorte = [i for v in sel.values() for i in v]
        acessos = len(modulo_cruzamento.acessos_do_pacote(conn, fuso, no_recorte, r)["linhas"])
    avisos: list[str] = []
    if not itens and not n_emails:
        avisos.append("Nenhuma mensagem dentro do recorte: não há o que levar.")
    if not n_emails and any(m.chave == "emails" for m in escolhidos_):
        avisos.append("Nenhum e-mail dentro do recorte: o módulo E-mails não entra no pacote.")
    if any(m.chave in ("rostos", "vozes") for m in escolhidos_):
        avisos.append(
            "Os grupos de rostos e de vozes são saída da IA, não confirmada: vão com o aviso de pista, sem o vetor "
            "biométrico, sem quem decidiu e sem as buscas por foto. Cada grupo leva no máximo "
            f"{modulo_grupos.RECORTES_POR_GRUPO} recortes de rosto, só dos arquivos copiados."
        )
    if n_emails:
        avisos.append(
            f"{_milhar(n_emails)} e-mail(s) vão no módulo E-mails, fora de Conversas, com "
            + (f"{_milhar(n_anexos)} arquivo(s) de anexo" if emails_anexos else "os anexos só com nome e tamanho")
            + (f" e {_milhar(n_eml)} .eml." if emails_eml else " e sem o .eml.")
        )
    if bytes_midia > AVISO_TAMANHO_GB * 1024**3:
        avisos.append(
            f"A mídia ocupa {bytes_midia / 1024**3:.1f} GB: não cabe num pendrive comum. Considere limitar o "
            "tamanho dos vídeos, levar só miniaturas, desmarcar tipos de mídia, levar só o que está marcado ou "
            "restringir o período; sem mídia, o pacote tem poucas centenas de MB."
        )
    if grandes := sum(1 for n in por_conversa.values() if n > CONVERSA_GRANDE):
        avisos.append(
            f"{grandes} conversa(s) com mais de {_milhar(CONVERSA_GRANDE)} itens: abrem mais devagar no navegador "
            f"(a maior tem {_milhar(maior)} itens)."
        )
    if p.get("sem_arquivo") and modo != mp.NENHUMA:
        avisos.append(
            f"{p['sem_arquivo']} anexo(s) sem arquivo no caso: aparecerão como não incluídos"
            + (" (sem o arquivo não há como gerar a miniatura)." if mp.leva_miniatura(modo) else ".")
        )
    if modo == mp.MINIATURAS:
        avisos.append(
            "Só miniaturas: o pacote NÃO contém os arquivos originais, então não serve de prova das mídias (os "
            "originais e o SHA-256 ficam no caso)."
        )
        if p.get("sem_miniatura"):
            avisos.append(f"{p['sem_miniatura']} áudio(s) ficam fora: áudio não tem miniatura.")
    if p.get("miniaturas"):
        avisos.append(
            f"{_milhar(p['miniaturas'])} miniatura(s) a levar (≈ {p['bytes_miniaturas'] / 1024**2:.0f} MB); as que "
            "ainda não existem no caso são geradas na hora, o que alonga a geração."
        )
    if p.get("videos_fora"):
        avisos.append(f"{p['videos_fora']} vídeo(s) acima do limite de tamanho ficam fora do pacote.")
    return {
        "modulos": [
            {"chave": m.chave, "titulo": m.titulo, "descricao": m.descricao, "fase": m.fase, "pronto": m.pronto}
            | {"selecionado": m in escolhidos_, "fixo": m.fixo}
            | {"exige_camadas": list(m.exige_camadas), "depende": list(m.depende)}
            for m in MODULOS
        ],
        "camadas": [
            {"chave": k, "rotulo": rotulo, "descricao": descricao, "ativa": k in r.camadas}
            for k, (rotulo, descricao) in rc.CAMADAS.items()
        ],
        "predefinicoes": predefinicoes.lista(),
        "conversas": p.get("conversas", 0) - len(set(ids_acervo) & set(sel)),
        "itens": itens,
        "emails": n_emails,
        "emails_no_recorte": emails_no_recorte,
        "emails_anexos": n_anexos,
        "emails_eml": n_eml,
        "itens_total": p.get("itens_total", 0),
        "midia": modo,
        "tipos_midia": list(tipos),
        "miniaturas": p.get("miniaturas", 0),
        "bytes_miniaturas": p.get("bytes_miniaturas", 0),
        "por_tipo": [
            {"tipo": t, **p.get("por_tipo", {}).get(t, {"arquivos": 0, "bytes": 0, "miniaturas": 0})}
            for t in mp.TIPOS_MIDIA
        ],
        "arquivos": p.get("arquivos", 0) + recortes,
        "bytes_midia": bytes_midia,
        # ~1 KB por item de texto (conversa grande, sintética, medida no JSON gerado)
        "bytes_dados": (itens + n_emails) * 1100 + bytes_html,
        "sem_arquivo": p.get("sem_arquivo", 0),
        "videos_fora": p.get("videos_fora", 0),
        "fotos": p.get("fotos", 0) if modo != mp.NENHUMA else 0,
        "maior_conversa": maior,
        "marcados": p.get("marcados", 0),
        "acessos": acessos,
        "avisos": avisos,
        "recorte": r.descrever(_nomes_rem(conn, ids, r), nomes_fonte(conn, r)) if ids else r.descrever(),
    }
