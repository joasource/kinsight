"""Um leitor por categoria do retorno da Apple: cada um recebe o zip aberto e grava itens pelo ``GravadorApple``."""

from __future__ import annotations

import hashlib
import io
import mimetypes
import re
import sqlite3
import warnings
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import PurePosixPath
from zoneinfo import ZoneInfo

from kinsight.emails import indexar
from kinsight.hashes import limpar_anexos_trocados, md5_dos_anexos, sha256_fluxo
from kinsight.ingest.apple.zips import ZipIlegivel, decodificar_nome, ler_zip
from kinsight.ingest.ufdr import telefone_do_id
from kinsight.ingest.ufdr_ingestao.comum import tipo_anexo

from .formatos import ler_email, ler_eventos, ler_vcards
from .gravador import GravadorApple, _j

LA = ZoneInfo("America/Los_Angeles")  # a Apple grava os registros do FaceTime em PST/PDT (cabeçalho da planilha)
CONVITES = {"II": "iniciado", "IC": "cancelado", "IA": "aceito", "IR": "rejeitado"}
AVISO_CONVITE = (
    "Registro de convite do FaceTime informado pela Apple: indica que o remetente iniciou o pedido de chamada, "
    "não que a comunicação tenha acontecido."
)
Progresso = Callable[[str], None]


@dataclass
class ResultadoItens:
    emails: int = 0
    emails_lixeira: int = 0
    emails_anexos: int = 0  # anexos de e-mail que abrem (etapa 3b)
    notas: int = 0
    notas_anexos: int = 0
    eventos: int = 0
    contatos: int = 0
    ligacoes: int = 0
    consultas_ids: int = 0  # linhas do IDS Query Log: não são comunicação, ficam fora dos itens
    fotos: int = 0
    videos: int = 0
    fotos_apagadas: int = 0  # em Deleted/ (Apagados recentemente)
    fotos_expurgadas: int = 0  # em Expunged/ (apagadas de vez pelo usuário)
    heic: int = 0
    albuns: int = 0
    registros_sem_arquivo: int = 0  # fichas do Metadata.txt cuja foto não veio nos zips
    arquivos_sem_registro: int = 0  # fotos que o Metadata.txt não descreve
    sem_horario: int = 0
    drive_arquivos: int = 0  # arquivos do iCloud Drive (6a)
    drive_ignorados: int = 0  # .DS_Store e afins: lixo do sistema de arquivos
    whatsapp_conversas: int = 0  # conversas reconstruídas pelo caminho no backup do WhatsApp (6b)
    whatsapp_itens: int = 0  # mídias do backup que viraram item
    whatsapp_audios: int = 0  # dessas, os áudios (entram na transcrição)
    miniaturas_sem_midia: int = 0  # miniaturas cuja mídia não está no backup (item "só miniatura")
    miniaturas_apoio: int = 0  # miniaturas cuja mídia veio: não viram item
    enc_cifrados: int = 0  # arquivos .enc do backup do WhatsApp (banco cifrado, sem chave)
    enc_nomes: list[str] = field(default_factory=list)
    backup_outros: int = 0  # arquivos da pasta backup/ que não são mídia nem .enc
    # backup do aparelho no iCloud (categoria BACKUP, etapa 5)
    backup_fichas: int = 0  # fichas lidas do manifesto (FileInfoList)
    backup_fichas_sem_caminho: int = 0  # registros do manifesto sem relativePath
    backup_fichas_cdata: int = 0  # caminhos embrulhados em CDATA (lidos normalmente)
    backup_nome_repetido: int = 0  # nomes de arquivo que apareceriam em duas fichas/zips (a junção ficaria ambígua)
    backup_membros: int = 0  # arquivos F_… nos zips
    backup_sem_ficha: int = 0  # arquivo sem ficha no manifesto (deve ser 0)
    backup_ficha_sem_membro: int = 0  # ficha sem arquivo nos zips (deve ser 0 com todos os zips)
    backup_itens: int = 0  # mídias do WhatsApp que viraram item novo
    backup_audios: int = 0  # dessas, os áudios
    backup_ja_no_drive: int = 0  # mídia com o mesmo conteúdo de um item do Drive: só acrescentou a origem
    backup_repetidos: int = 0  # conteúdo repetido dentro do próprio backup: só acrescentou a origem
    backup_dup_outra_conversa: int = 0  # dessas duas, as que estavam numa conversa diferente da do item que ficou
    backup_documentos: int = 0  # documentos do usuário (conversas "arquivos" por pasta)
    backup_miniaturas_apoio: int = 0  # miniaturas cuja mídia veio (Drive ou backup): não viram item
    backup_miniaturas_ja_item: int = 0  # miniaturas que o Drive já registrou como "só miniatura"
    backup_miniaturas_sem_midia: int = 0  # miniaturas novas sem mídia em lugar nenhum
    backup_miniaturas_itens: int = 0  # dessas, as que viraram item (interruptor ligado)
    backup_miniaturas_agora_com_midia: int = 0  # "só miniatura" do Drive cuja mídia veio no backup
    backup_perfil: int = 0  # fotos de perfil (só inventário)
    backup_status_miniaturas: int = 0  # miniaturas de status (só inventário)
    backup_apps: int = 0  # aplicativos distintos pelo nome dos plists de preferências (só inventário)
    itens: int = 0
    recusados: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)

    def como_dict(self) -> dict:
        return dict(self.__dict__)


@dataclass
class Contexto:
    g: GravadorApple
    zf: zipfile.ZipFile
    zip_nome: str
    zip_caminho: str
    zip_id: int
    res: ResultadoItens
    tz: ZoneInfo
    tick: Callable[[], None]
    calcular_hashes: bool = False

    def membros(self) -> list[tuple[zipfile.ZipInfo, str]]:
        return [(i, decodificar_nome(i.orig_filename, i.flag_bits)[0]) for i in self.zf.infolist() if not i.is_dir()]

    def sha(self, info: zipfile.ZipInfo) -> str:
        with self.zf.open(info) as f:
            return sha256_fluxo(f).upper()

    def hashes(self, info: zipfile.ZipInfo) -> tuple[str, str | None]:
        from kinsight.hashes import hashes_fluxo

        with self.zf.open(info) as f:
            sha, md5 = hashes_fluxo(f, sha256=True, md5=self.calcular_hashes)
        return (sha or "").upper(), (md5.upper() if md5 else None)

    def origem(self, nome: str, sufixo: str = "") -> str:
        return f"{self.zip_nome}:{nome}{sufixo}"

    def local(self, membro: str, *, tabela: str | None = None, offset: str | None = None) -> list[dict]:
        """``detalhes.origem`` no formato do UFDR (``arquivo``/``tabela``/``offset``), que o relatório e o leitor
        reproduzem como "Lido de": aqui o arquivo é o zip e o membro, e a tabela e o offset são a aba e a linha."""
        return [{"arquivo": f"{self.zip_nome} › {membro}", "tabela": tabela, "offset": offset}]


def _texto(b: bytes) -> str:
    return b.decode("utf-8-sig", errors="replace")


# ─── e-mail ──────────────────────────────────────────────────────────────────

_PASTA = re.compile(r"/mail(?:header)?/(?:MAIL|MAILHEADERONLY)/(.+)/[^/]+\.eml$", re.IGNORECASE)
_ROTULO_PASTA = (("inbox", "Caixa de entrada"), ("sent", "Enviadas"), ("deleted", "Lixeira (Deleted Messages)"))


def _pasta_do_email(nome: str) -> tuple[str, str]:
    m = _PASTA.search(nome.replace("\\", "/"))
    bruta = m.group(1) if m else PurePosixPath(nome).parent.name
    baixa = bruta.lower()
    return bruta, next((r for k, r in _ROTULO_PASTA if baixa.startswith(k)), bruta)


def ler_emails(c: Contexto, *, so_cabecalho: bool) -> None:
    desl = {} if so_cabecalho else {m.nome: m for m in ler_zip(c.zip_caminho, com_deslocamento=True)}
    for info, nome in c.membros():
        if not nome.lower().endswith(".eml"):
            continue
        c.tick()
        bruta, rotulo = _pasta_do_email(nome)
        dados = c.zf.read(info)
        em = ler_email(dados, so_cabecalho=so_cabecalho, com_md5=c.calcular_hashes)
        enviada = bruta.lower().startswith("sent")
        lixeira = bruta.lower().startswith("deleted")
        proprio = c.g.apple_id
        titular = 1 if enviada or (proprio and em.remetente == proprio) else 0
        if titular:
            outro = next((a for a in em.para + em.cc if a != proprio), None) or (em.para + em.cc or [None])[0]
        else:
            outro = em.remetente
        conversa = c.g.conversa(
            f"mail:{outro or '(sem endereço)'}",
            (em.remetente_nome if not titular and em.remetente_nome else outro),
            app="email",
            tipo="individual",
        )
        assunto = em.assunto or "(sem assunto)"
        corpo = f"Assunto: {assunto}\n\n{em.corpo}".strip() if em.corpo else f"Assunto: {assunto}"
        c.res.sem_horario += em.data is None
        item = c.g.item(
            origem_id=c.origem(nome),
            zip_nome=c.zip_nome,
            membro=nome,
            tipo="texto",
            app="email",
            conversa_id=conversa,
            nome=assunto,
            texto=corpo,
            ts=em.data,
            ts_fonte="mensagem",
            remetente=em.remetente,
            remetente_nome=em.remetente_nome,
            de_titular=titular,
            deleted=int(lixeira),
            estado_origem="Lixeira" if lixeira else None,
            sha256=hashlib.sha256(dados).hexdigest().upper(),
            md5=hashlib.md5(dados, usedforsecurity=False).hexdigest().upper() if c.calcular_hashes else None,
            tamanho=info.file_size,
            msg_uid=em.message_id,
            detalhes={
                "pasta": rotulo,
                "pasta_original": bruta,
                "para": em.para,
                "cc": em.cc,
                "anexos_do_email": em.anexos,
                "somente_cabecalho": so_cabecalho or None,
                "origem": c.local(nome),
            },
        )
        m = desl.get(nome)
        ponteiro = (c.zip_id, m.deslocamento, info.file_size) if m and m.stored and m.deslocamento is not None else None
        indexar(c.g.conn, item, cabecalhos=em, ponteiro=ponteiro)
        c.res.emails += 1
        c.res.emails_lixeira += lixeira
        if not so_cabecalho:
            _gravar_anexos_do_email(c, item, nome, info, em.anexos, desl.get(nome))


def _gravar_anexos_do_email(c: Contexto, item: int, nome: str, info, anexos: list[dict], m) -> None:
    """Etapa 3b: cada anexo vira uma linha de ``anexos`` que aponta para o ``.eml`` no zip e para a parte MIME.

    Entram todos, inclusive logotipo de assinatura (``inline`` em ``detalhes.anexos_do_email``): descartar em silêncio
    contraria o princípio de que todo resultado aponta para a origem. Sem deslocamento (zip com compressão) o .eml não
    pode ser lido no lugar: o anexo continua só listado em ``detalhes`` e o aviso diz isso."""
    if not anexos:
        c.g.limpar_anexos_alem(item, 0)
        return
    if m is None or not m.stored or m.deslocamento is None:
        c.res.avisos.append(f"E-mail em zip com compressão, anexos só listados e não abríveis: {nome}")
        return
    for seq, a in enumerate(anexos, 1):
        nome_an = a["nome"] or f"anexo-{a['indice'] + 1}"
        c.g.anexo_na_parte(
            item,
            seq,
            nome=nome_an,
            tipo=tipo_anexo(a["mime"], nome_an),
            mime=a["mime"],
            tamanho=a["tamanho"],
            sha256=a["sha256"],
            md5=a.get("md5"),
            membro=nome,
            contentor_id=c.zip_id,
            eml_deslocamento=m.deslocamento,
            eml_tamanho=info.file_size,
            parte=a["indice"],
            origem_id=c.origem(nome, f"#anexo{a['indice']}"),
        )
        c.res.emails_anexos += 1
    c.g.limpar_anexos_alem(item, len(anexos))


# ─── notas ───────────────────────────────────────────────────────────────────

_IMAGENS = {".jpg", ".jpeg", ".png", ".gif", ".heic", ".webp", ".tif", ".tiff", ".bmp"}


def _data_no_zip(info: zipfile.ZipInfo) -> datetime | None:
    try:
        return datetime(*info.date_time, tzinfo=UTC)  # relógio DOS, sem fuso: tratado como UTC
    except ValueError:
        return None


def ler_notas(c: Contexto) -> None:
    membros = c.membros()
    por_pasta: dict[str, list[tuple[zipfile.ZipInfo, str]]] = {}
    for info, nome in membros:
        por_pasta.setdefault(str(PurePosixPath(nome).parent), []).append((info, nome))
    desl = {m.nome: m for m in ler_zip(c.zip_caminho, com_deslocamento=True)}
    conversa = c.g.conversa("notas", "Notas do iCloud", app="notas")
    for pasta, arquivos in sorted(por_pasta.items()):
        txt = [(i, n) for i, n in arquivos if n.lower().endswith(".txt")]
        outros = [(i, n) for i, n in arquivos if not n.lower().endswith(".txt")]
        if not txt:
            if outros:
                c.res.avisos.append(f"Nota sem texto, anexos não importados: {pasta}")
            continue
        for info, nome in txt:
            c.tick()
            corpo = _texto(c.zf.read(info)).strip()
            titulo = next((ln.strip() for ln in corpo.splitlines() if ln.strip()), "")[:80] or "(nota sem título)"
            ts = _data_no_zip(info)
            c.res.sem_horario += ts is None
            sha_nota, md5_nota = c.hashes(info)
            item = c.g.item(
                origem_id=c.origem(nome),
                zip_nome=c.zip_nome,
                membro=nome,
                tipo="texto",
                app="notas",
                conversa_id=conversa,
                nome=titulo,
                texto=corpo or None,
                ts=ts,
                ts_fonte="data_no_zip",
                de_titular=1,
                sha256=sha_nota,
                md5=md5_nota,
                tamanho=info.file_size,
                detalhes={
                    "data_aproximada": "A nota não traz data: vale a data do arquivo dentro do zip (sem fuso, lida "
                    "como UTC).",
                    "origem": c.local(nome),
                },
            )
            c.res.notas += 1
            md5_de = md5_dos_anexos(c.g.conn, item)
            guardar = []
            for seq, (ai, an) in enumerate(sorted(outros, key=lambda x: x[1]), 1):
                m = desl.get(an)
                if m is None or not m.stored or m.deslocamento is None:
                    c.res.avisos.append(f"Anexo de nota não guardado sem compressão, não importado: {an}")
                    continue
                guardar.append((seq, ai, an, m, *c.hashes(ai)))
            limpar_anexos_trocados(c.g.conn, item, {g[0]: (g[4], g[1].file_size) for g in guardar})
            for seq, ai, an, m, sha_an, md5_an in guardar:
                mime = mimetypes.guess_type(an)[0]
                nome_an = PurePosixPath(an).name
                c.g.anexo_no_zip(
                    item,
                    seq,
                    nome=nome_an,
                    tipo=tipo_anexo(mime, nome_an) if PurePosixPath(an).suffix.lower() in _IMAGENS else "documento",
                    mime=mime,
                    tamanho=ai.file_size,
                    sha256=sha_an,
                    md5=md5_an or md5_de.get(sha_an),
                    membro=an,
                    contentor_id=c.zip_id,
                    deslocamento=m.deslocamento,
                    vinculo="pasta",
                    origem_id=c.origem(an),
                )
                c.res.notas_anexos += 1


# ─── calendário ──────────────────────────────────────────────────────────────


def ler_calendarios(c: Contexto) -> None:
    for info, nome in c.membros():
        if not nome.lower().endswith(".ics"):
            continue
        c.tick()
        calendario = PurePosixPath(nome).parent.name or "Calendário"
        conversa = c.g.conversa(f"calendario:{calendario}", f"Calendário — {calendario}", app="calendario")
        sha, md5 = c.hashes(info)
        for n, ev in enumerate(ler_eventos(_texto(c.zf.read(info)), c.tz), 1):
            titulo = ev.titulo or "(evento sem título)"
            partes = [titulo]
            if ev.local:
                partes.append(f"Local: {ev.local}")
            if ev.descricao:
                partes.append(ev.descricao)
            c.res.sem_horario += ev.inicio is None
            c.g.item(
                origem_id=c.origem(nome, f"#{n}"),
                zip_nome=c.zip_nome,
                membro=nome,
                tipo="texto",
                app="calendario",
                conversa_id=conversa,
                nome=titulo,
                texto="\n".join(partes),
                ts=ev.inicio,
                ts_fonte="agendado",  # hora marcada do evento, não de algo que aconteceu
                remetente=ev.organizador,
                sha256=sha,
                md5=md5,
                tamanho=info.file_size,
                msg_uid=ev.uid,
                status_msg=ev.status,
                detalhes={
                    "calendario": calendario,
                    "fim": ev.fim.strftime("%Y-%m-%dT%H:%M:%SZ") if ev.fim else None,
                    "dia_inteiro": ev.dia_inteiro or None,
                    "local": ev.local,
                    "organizador": ev.organizador,
                    "participantes": ev.participantes,
                    "repete": ev.repete,
                    "criado": ev.criado,
                    "alterado": ev.alterado,
                    "origem": c.local(nome),
                },
            )
            c.res.eventos += 1


# ─── contatos ────────────────────────────────────────────────────────────────


def ler_contatos(c: Contexto) -> None:
    conn: sqlite3.Connection = c.g.conn
    for info, nome in c.membros():
        if not nome.lower().endswith(".vcf"):
            continue
        c.tick()
        for n, ct in enumerate(ler_vcards(_texto(c.zf.read(info))), 1):
            cid = conn.execute(
                "INSERT INTO contatos(fonte_id, origem_id, app, decodificador, nome, detalhes) VALUES (?,?,?,?,?,?) "
                "ON CONFLICT(fonte_id, origem_id) DO UPDATE SET nome = excluded.nome, app = excluded.app, "
                "detalhes = excluded.detalhes RETURNING id",
                (
                    c.g.fonte_id,
                    c.origem(nome, f"#{n}"),
                    "telefone",  # a agenda do iCloud é a agenda do aparelho: os nomes entram como "agenda"
                    "apple",
                    ct.nome,
                    _j(
                        {
                            "fonte": "iCloud Contacts",
                            "organizacao": ct.organizacao,
                            "notas": ct.nota,
                            "aniversario": ct.aniversario,
                            "atualizado": ct.atualizado,
                            "origem": c.local(nome),
                        }
                    ),
                ),
            ).fetchone()[0]
            conn.execute("DELETE FROM contato_ids WHERE contato_id = ?", (cid,))
            for tipo, valor, categoria in ct.ids:
                norm = (telefone_do_id(valor) if tipo == "telefone" else None) or valor.lower()
                conn.execute(
                    "INSERT OR IGNORE INTO contato_ids(contato_id, tipo, valor, valor_norm, categoria) "
                    "VALUES (?,?,?,?,?)",
                    (cid, tipo, valor, norm, categoria),
                )
            c.res.contatos += 1


# ─── FaceTime ────────────────────────────────────────────────────────────────


def _handle(h: str) -> str:
    h = h.strip().strip("[]\t ")
    h = re.sub(r"^(?:P|E|D):", "", h)
    h = re.sub(r"^(?:tel|mailto):", "", h, flags=re.I)
    tel = telefone_do_id(h)
    if tel:
        return f"tel:{tel}"
    return f"mailto:{h.lower()}" if "@" in h else h


def _hora_la(v) -> datetime | None:
    if isinstance(v, datetime):
        return (v if v.tzinfo else v.replace(tzinfo=LA)).astimezone(UTC)
    s = str(v or "").strip()
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=LA).astimezone(UTC)
        except ValueError:
            continue
    return None


def ler_facetime(c: Contexto) -> None:
    import openpyxl

    for info, nome in c.membros():
        if not nome.lower().endswith(".xlsx"):
            continue
        c.tick()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            try:
                wb = openpyxl.load_workbook(io.BytesIO(c.zf.read(info)), read_only=True, data_only=True)
            except Exception as e:
                c.res.avisos.append(f"Planilha do FaceTime ilegível ({type(e).__name__}): {nome}")
                continue
            try:
                for ws in wb.worksheets:
                    _aba_facetime(c, ws, nome)
            finally:
                wb.close()


def _aba_facetime(c: Contexto, ws, membro: str) -> None:
    linhas = [list(r) for r in ws.iter_rows(values_only=True)]
    chaves = lambda r: [str(x).strip().lower() for x in r if x is not None]  # noqa: E731
    cab = next((i for i, r in enumerate(linhas) if {"source handle", "recipient handle"} <= set(chaves(r))), None)
    if cab is None:
        # Aba de consultas de capacidade do IDS: a Apple verifica se o número usa FaceTime; não é comunicação.
        ini = next((i for i, r in enumerate(linhas) if "_time" in chaves(r)), None)
        if ini is not None:
            c.res.consultas_ids += sum(1 for r in linhas[ini + 1 :] if any(x not in (None, "") for x in r))
        return
    col = {str(x).strip().lower(): j for j, x in enumerate(linhas[cab]) if x is not None}

    def cel(r, nome):
        j = col.get(nome)
        v = r[j] if j is not None and j < len(r) else None
        return str(v).strip() if v is not None and str(v).strip() else None

    for n, r in enumerate(linhas[cab + 1 :], cab + 2):
        origem, destino = cel(r, "source handle"), cel(r, "recipient handle")
        if not origem and not destino:
            continue
        c.tick()
        o, d = _handle(origem or ""), _handle(destino or "")
        titular = None
        proprio = c.g.apple_id
        if o.removeprefix("tel:").removeprefix("mailto:") in c.g.telefones or o == f"mailto:{proprio}":
            titular = 1
        elif d.removeprefix("tel:").removeprefix("mailto:") in c.g.telefones or d == f"mailto:{proprio}":
            titular = 0
        interlocutor = d if titular in (1, None) else o
        req = (cel(r, "req") or "").upper()
        ts = _hora_la(r[col["time"]] if "time" in col and col["time"] < len(r) else None)
        c.res.sem_horario += ts is None
        conversa = c.g.conversa(
            interlocutor or "facetime",
            interlocutor,
            app="facetime",
            tipo="individual",
            numero=interlocutor.removeprefix("tel:") if interlocutor.startswith("tel:") else None,
        )
        estado = CONVITES.get(req, req or "sem tipo")
        c.g.item(
            origem_id=c.origem(membro, f":{ws.title}:{n}"),
            zip_nome=c.zip_nome,
            membro=membro,
            tipo="ligacao",
            app="facetime",
            conversa_id=conversa,
            nome=f"FaceTime: convite {estado}",
            texto=f"Convite de FaceTime {estado}: {origem or '?'} → {destino or '?'}. {AVISO_CONVITE}",
            ts=ts,
            ts_fonte="registro_apple",
            remetente=o or None,
            de_titular=titular,
            status_msg=estado,
            detalhes={
                "fonte": "FaceTime",
                "situacao": f"Convite {estado}",  # sem "direcao": o convite não prova que a ligação aconteceu
                "partes": [{"id": interlocutor, "nome": None}] if interlocutor else None,
                "aviso": AVISO_CONVITE,
                "req": req or None,
                "origem_handle": origem,
                "destino_handle": destino,
                "ip": cel(r, "natip"),
                "aparelho": cel(r, "hwv"),
                "sistema": cel(r, "osv"),
                "pais_ip": cel(r, "ip address country code"),
                "usuario_vinculado": cel(r, "linked user"),
                "fuso_da_apple": "PST/PDT (America/Los_Angeles), convertido para UTC",
                "origem": c.local(membro, tabela=ws.title, offset=f"linha {n}"),
            },
        )
        c.res.ligacoes += 1


__all__ = ["Contexto", "ResultadoItens", "ZipIlegivel"]
