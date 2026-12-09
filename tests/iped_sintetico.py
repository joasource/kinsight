"""CSV do IPED sintético: monta o caso de teste usado pelo pytest e pelo e2e.

A importação do CSV saiu do programa; o leitor ficou aqui porque quase todos os testes partem deste caso (fonte
``iped_csv``, como as dos casos antigos que o programa ainda abre e migra).
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import sqlite3
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from kinsight.db import now_iso, transaction
from kinsight.ingest import atualizar_ocorrencias, calcular_sessoes, sha256_arquivo, status_transcricao
from kinsight.ingest.paths import classify_jid

Progresso = Callable[[int], None]

csv.field_size_limit(2**31 - 1)


COLUNAS = {
    "iped_id": "ID",
    "nome": "NAME",
    "ext": "EXT",
    "path": "PATH",
    "sha256": "SHA-256",
    "md5": "MD5",
    "tamanho": "SIZE",
    "duracao": "AUDIO:XMPDM:DURATION",
    "transcricao": "AUDIO:TRANSCRIPTION",
    "confianca": "AUDIO:TRANSCRIPTCONFIDENCE",
    "timestamp": "TIMESTAMP",
    "timeevent": "TIMEEVENT",
    "modified": "MODIFIED",
    "deleted": "DELETED",
    "carved": "CARVED",
    "evidence_uuid": "EVIDENCEUUID",
}


OBRIGATORIAS = ("ID", "NAME", "PATH", "AUDIO:TRANSCRIPTION")


ANO_MINIMO = 2000


@dataclass(slots=True)
class LinhaIped:
    iped_id: int
    nome: str
    ext: str
    path: str
    sha256: str | None
    md5: str | None
    tamanho: int | None
    duracao: float | None
    transcricao: str
    confianca: float | None
    ts_utc: datetime | None
    deleted: bool
    carved: bool
    evidence_uuid: str | None
    regex: dict[str, str]


def _to_float(v: str) -> float | None:
    try:
        return float(v.replace(",", ".")) if v.strip() else None
    except ValueError:
        return None


def _to_int(v: str) -> int | None:
    try:
        return int(v) if v.strip() else None
    except ValueError:
        return None


def _parse_iso(v: str) -> datetime | None:
    v = v.strip()
    if not v:
        return None
    try:
        dt = datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC) if dt.year >= ANO_MINIMO else None


def _parse_modified(v: str) -> datetime | None:
    # Formato do IPED: "19/03/2024 20:56:36 GMT"
    v = v.strip().removesuffix(" GMT").removesuffix(" UTC")
    try:
        dt = datetime.strptime(v, "%d/%m/%Y %H:%M:%S").replace(tzinfo=UTC)
    except ValueError:
        return None
    return dt if dt.year >= ANO_MINIMO else None


def escolher_timestamp(timestamp: str, timeevent: str, modified: str) -> datetime | None:
    """Prefere o evento 'modified' (hora de gravação da mídia no backup)."""
    valores = [t.strip() for t in timestamp.split("|")]
    eventos = [e.strip() for e in timeevent.split("|")]
    if len(valores) == len(eventos) and "modified" in eventos:
        dt = _parse_iso(valores[eventos.index("modified")])
        if dt:
            return dt
    for v in valores:
        dt = _parse_iso(v)
        if dt:
            return dt
    return _parse_modified(modified)


def ler_csv(caminho: str | Path) -> Iterator[LinhaIped]:
    with open(caminho, encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f, delimiter=";")
        header = next(reader)
        idx: dict[str, int] = {}
        for i, nome in enumerate(header):
            idx.setdefault(nome.strip(), i)
        faltando = [c for c in OBRIGATORIAS if c not in idx]
        if faltando:
            raise ValueError(f"CSV não parece um export de áudios do IPED; faltam colunas: {faltando}")
        regex_cols = [(n.removeprefix("REGEX:"), i) for n, i in idx.items() if n.startswith("REGEX:")]

        def get(row: list[str], chave: str) -> str:
            i = idx.get(COLUNAS[chave])
            return row[i] if i is not None and i < len(row) else ""

        for row in reader:
            if not row or len(row) < len(OBRIGATORIAS):
                continue
            iped_id = _to_int(get(row, "iped_id"))
            if iped_id is None:
                continue
            regex = {n: row[i].strip() for n, i in regex_cols if i < len(row) and row[i].strip()}
            yield LinhaIped(
                iped_id=iped_id,
                nome=get(row, "nome"),
                ext=get(row, "ext").lower(),
                path=get(row, "path"),
                sha256=get(row, "sha256").upper() or None,
                md5=get(row, "md5").upper() or None,
                tamanho=_to_int(get(row, "tamanho")),
                duracao=_to_float(get(row, "duracao")),
                transcricao=get(row, "transcricao").strip(),
                confianca=_to_float(get(row, "confianca")),
                ts_utc=escolher_timestamp(get(row, "timestamp"), get(row, "timeevent"), get(row, "modified")),
                deleted=get(row, "deleted").strip().lower() == "true",
                carved=get(row, "carved").strip().lower() == "true",
                evidence_uuid=get(row, "evidence_uuid") or None,
                regex=regex,
            )


def regex_json(regex: dict[str, str]) -> str | None:
    return json.dumps(regex, ensure_ascii=False) if regex else None


_RE_CODIGO = re.compile(r"(\d{5,})-ICLOUDDRIVE", re.I)


_RE_EMAIL = re.compile(r"/([^/>]+@[^/>]+?)-\d+/iclouddrive", re.I)


_RE_CONTA = re.compile(r"/Accounts/(\d+)/")


_RE_MEDIA = re.compile(r">>Media/([^/]+)/[0-9a-f]/[0-9a-f]/([^>]+)$", re.I)


_RE_EXPORT = re.compile(r">>Media/([^/]+)/[0-9a-f]/[0-9a-f]/([^/>]+\.zip)>>(.+)$", re.I)


_RE_EXPORT_TS = re.compile(r"\d+-AUDIO-(\d{4})-(\d\d)-(\d\d)-(\d\d)-(\d\d)-(\d\d)", re.I)


@dataclass(slots=True)
class PathInfo:
    container: str
    codigo: str | None
    email: str | None
    conta: str | None
    jid: str | None
    origem: str  # midia | export_zip | avulso
    zip_nome: str | None = None
    jid_compartilhado: str | None = None  # para export_zip: conversa onde o .zip foi enviado


def parse_path(path: str) -> PathInfo:
    container = path.split(">>", 1)[0]
    m = _RE_CODIGO.search(path)
    codigo = m.group(1) if m else None
    m = _RE_EMAIL.search(path)
    email = m.group(1) if m else None
    m = _RE_CONTA.search(path)
    conta = m.group(1) if m else None

    m = _RE_EXPORT.search(path)
    if m:
        return PathInfo(
            container,
            codigo,
            email,
            conta,
            jid=f"export:{m.group(2)}",
            origem="export_zip",
            zip_nome=m.group(2),
            jid_compartilhado=m.group(1),
        )
    m = _RE_MEDIA.search(path)
    if m:
        return PathInfo(container, codigo, email, conta, jid=m.group(1), origem="midia")
    return PathInfo(container, codigo, email, conta, jid=None, origem="avulso")


def timestamp_from_export_name(nome: str) -> datetime | None:
    """00000733-AUDIO-2024-06-23-16-02-07.opus → datetime ingênuo (hora local do aparelho)."""
    m = _RE_EXPORT_TS.search(nome)
    if not m:
        return None
    try:
        return datetime(*map(int, m.groups()))
    except ValueError:
        return None


@dataclass
class ResultadoIngestao:
    linhas: int = 0
    contas: int = 0
    conversas: int = 0
    sem_timestamp: int = 0
    duplicados_sha: int = 0
    por_origem: dict[str, int] = field(default_factory=dict)
    por_status: dict[str, int] = field(default_factory=dict)


class _Cache:
    """Resolve IDs de evidências, contas e conversas com cache em memória."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.evid: dict[str, int] = {}
        self.contas: dict[str, int] = {}
        self.conversas: dict[tuple[int | None, str], int] = {}

    def evidencia(self, container: str, codigo: str | None, email: str | None, uuid: str | None) -> int:
        if container not in self.evid:
            self.conn.execute(
                "INSERT INTO evidencias(container, codigo, email, evidence_uuid) VALUES (?,?,?,?) "
                "ON CONFLICT(container) DO UPDATE SET codigo=coalesce(excluded.codigo, codigo), "
                "email=coalesce(excluded.email, email), evidence_uuid=coalesce(excluded.evidence_uuid, "
                "evidence_uuid)",
                (container, codigo, email, uuid),
            )
            self.evid[container] = self.conn.execute(
                "SELECT id FROM evidencias WHERE container=?", (container,)
            ).fetchone()[0]
        return self.evid[container]

    def conta(self, numero: str | None, email: str | None, codigo: str | None) -> int | None:
        if not numero:
            return None
        if numero not in self.contas:
            self.conn.execute(
                "INSERT INTO contas(numero, email, codigo) VALUES (?,?,?) ON CONFLICT(numero) DO UPDATE SET "
                "email=coalesce(email, excluded.email), codigo=coalesce(codigo, excluded.codigo)",
                (numero, email, codigo),
            )
            self.contas[numero] = self.conn.execute("SELECT id FROM contas WHERE numero=?", (numero,)).fetchone()[0]
        return self.contas[numero]

    def conversa(self, conta_id: int | None, conta_num: str | None, jid: str, notas_extra: str | None) -> int:
        chave = (conta_id, jid)
        if chave not in self.conversas:
            row = self.conn.execute(
                "SELECT id FROM conversas WHERE conta_id IS ? AND jid=?", (conta_id, jid)
            ).fetchone()
            if row:
                self.conversas[chave] = row[0]
            else:
                info = classify_jid(None if jid == "avulso" else jid, conta_num)
                notas = "; ".join(n for n in (info.notas, notas_extra) if n) or None
                cur = self.conn.execute(
                    "INSERT INTO conversas(conta_id, jid, tipo, numero, uf, notas) VALUES (?,?,?,?,?,?)",
                    (conta_id, jid, info.tipo, info.numero, info.uf, notas),
                )
                self.conversas[chave] = cur.lastrowid
        return self.conversas[chave]


def _timestamp(linha: LinhaIped, origem: str, tz: ZoneInfo) -> tuple[datetime | None, str]:
    if origem == "export_zip":
        local = timestamp_from_export_name(linha.nome)
        if local:
            return local.replace(tzinfo=tz).astimezone(UTC), "nome_arquivo"
    if linha.ts_utc:
        return linha.ts_utc, "mtime_backup" if origem != "avulso" else "metadado"
    return None, "desconhecida"


def ingerir_csv(
    conn: sqlite3.Connection,
    csv_path: str | Path,
    *,
    fonte_id: int,
    timezone: str,
    limiar_confianca: float,
    gap_sessao_min: int,
    fuso_aparelho: str | None = None,
    progresso: Progresso | None = None,
) -> ResultadoIngestao:
    """Grava (ou atualiza) os itens do CSV na fonte indicada, numa única transação.

    ``progresso`` recebe o número de linhas processadas e pode levantar exceção para
    cancelar: nesse caso nada é gravado.
    """
    tz = ZoneInfo(timezone)
    tz_aparelho = ZoneInfo(fuso_aparelho) if fuso_aparelho else tz  # horários locais sem fuso (nome do arquivo)
    res = ResultadoIngestao()
    cache = _Cache(conn)

    sql = """
    INSERT INTO audios(fonte_id, iped_id, nome, ext, sha256, md5, tamanho, duracao, path, evidencia_id, conta_id,
        conversa_id, origem, container, ts_utc, ts_epoch, ts_local, ts_fonte, transcricao, confianca,
        status_transcricao, deleted, carved, regex_json)
    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
    ON CONFLICT(fonte_id, iped_id) DO UPDATE SET
        nome=excluded.nome, ext=excluded.ext, sha256=excluded.sha256, md5=excluded.md5,
        tamanho=excluded.tamanho, duracao=excluded.duracao, path=excluded.path,
        evidencia_id=excluded.evidencia_id, conta_id=excluded.conta_id, conversa_id=excluded.conversa_id,
        origem=excluded.origem, container=excluded.container, ts_utc=excluded.ts_utc,
        ts_epoch=excluded.ts_epoch, ts_local=excluded.ts_local, ts_fonte=excluded.ts_fonte,
        -- outra versão adotada (ex.: Whisper) continua em uso; o texto do IPED vai para "transcricoes"
        transcricao=CASE WHEN audios.transcricao_versao IS NULL THEN excluded.transcricao ELSE audios.transcricao END,
        confianca=CASE WHEN audios.transcricao_versao IS NULL THEN excluded.confianca ELSE audios.confianca END,
        status_transcricao=CASE WHEN audios.transcricao_versao IS NULL THEN excluded.status_transcricao
                                ELSE audios.status_transcricao END,
        deleted=excluded.deleted,
        carved=excluded.carved, regex_json=excluded.regex_json
    """
    tem_versoes = conn.execute("SELECT 1 FROM transcricoes WHERE versao = 'iped' LIMIT 1").fetchone() is not None
    with transaction(conn):
        for linha in ler_csv(csv_path):
            info = parse_path(linha.path)
            evid_id = cache.evidencia(info.container, info.codigo, info.email, linha.evidence_uuid)
            conta_id = cache.conta(info.conta, info.email, info.codigo)
            notas_extra = None
            if info.origem == "export_zip":
                notas_extra = f"Exportação de conversa (.zip) compartilhada na conversa {info.jid_compartilhado}"
            conversa_id = cache.conversa(conta_id, info.conta, info.jid or "avulso", notas_extra)

            ts, ts_fonte = _timestamp(linha, info.origem, tz_aparelho)
            if ts is None:
                res.sem_timestamp += 1
            status = status_transcricao(linha.transcricao, linha.confianca, limiar_confianca)
            conn.execute(
                sql,
                (
                    fonte_id,
                    linha.iped_id,
                    linha.nome,
                    linha.ext,
                    linha.sha256,
                    linha.md5,
                    linha.tamanho,
                    linha.duracao,
                    linha.path,
                    evid_id,
                    conta_id,
                    conversa_id,
                    info.origem,
                    info.zip_nome,
                    ts.strftime("%Y-%m-%dT%H:%M:%SZ") if ts else None,
                    int(ts.timestamp()) if ts else None,
                    ts.astimezone(tz).strftime("%Y-%m-%d %H:%M:%S") if ts else None,
                    ts_fonte,
                    linha.transcricao,
                    linha.confianca,
                    status,
                    int(linha.deleted),
                    int(linha.carved),
                    regex_json(linha.regex),
                ),
            )
            if tem_versoes:
                conn.execute(
                    "UPDATE transcricoes SET texto = ?, confianca = ? WHERE versao = 'iped' AND audio_id = "
                    "(SELECT id FROM audios WHERE fonte_id = ? AND iped_id = ?)",
                    (linha.transcricao, linha.confianca, fonte_id, linha.iped_id),
                )
            res.linhas += 1
            res.por_origem[info.origem] = res.por_origem.get(info.origem, 0) + 1
            res.por_status[status] = res.por_status.get(status, 0) + 1
            if progresso and res.linhas % 250 == 0:
                progresso(res.linhas)

        atualizar_ocorrencias(conn)
        calcular_sessoes(conn, gap_sessao_min)
        res.contas = conn.execute(
            "SELECT count(DISTINCT conta_id) FROM audios WHERE fonte_id = ?", (fonte_id,)
        ).fetchone()[0]
        res.conversas = conn.execute(
            "SELECT count(DISTINCT conversa_id) FROM audios WHERE fonte_id = ?", (fonte_id,)
        ).fetchone()[0]
        res.duplicados_sha = conn.execute(
            "SELECT count(*) FROM audios WHERE fonte_id = ? AND n_ocorrencias > 1", (fonte_id,)
        ).fetchone()[0]
        conn.execute(
            "UPDATE fontes SET itens = (SELECT count(*) FROM audios WHERE fonte_id = ?), "
            "atualizado_em = ? WHERE id = ?",
            (fonte_id, now_iso(), fonte_id),
        )
    if progresso:
        progresso(res.linhas)
    return res


@dataclass
class ResultadoLocalizacao:
    localizados: int = 0
    nao_localizados: int = 0
    hash_ok: int = 0
    hash_divergente: int = 0


def indexar_pasta(pasta: str | Path) -> dict[str, Path]:
    """Nome do arquivo → caminho, para todos os arquivos da pasta (recursivo)."""
    pasta = Path(pasta)
    if not pasta.is_dir():
        raise FileNotFoundError(f"Pasta de áudios não encontrada: {pasta}")
    return {p.name: p for p in pasta.rglob("*") if p.is_file()}


def localizar_audios(
    conn: sqlite3.Connection,
    pasta: str | Path,
    *,
    fonte_id: int | None = None,
    verificar_hash: bool = True,
    progresso: Progresso | None = None,
) -> ResultadoLocalizacao:
    """Associa cada item ao arquivo na pasta de áudios (pelo nome) e confere o SHA-256.

    Com ``fonte_id``, trata apenas os itens daquela fonte. Nenhum arquivo é alterado.
    """
    pasta = Path(pasta).resolve()
    res = ResultadoLocalizacao()
    indice = indexar_pasta(pasta)
    sql, p = "SELECT id, nome, sha256 FROM audios", []
    if fonte_id is not None:
        sql, p = sql + " WHERE fonte_id = ?", [fonte_id]
    rows = conn.execute(sql, p).fetchall()
    updates = []
    for n, r in enumerate(rows, 1):
        arq = indice.get(r["nome"])
        if arq is None:
            res.nao_localizados += 1
            updates.append((None, None, r["id"]))
        else:
            res.localizados += 1
            ok = None
            if verificar_hash and r["sha256"]:
                ok = int(sha256_arquivo(arq) == r["sha256"])
                res.hash_ok += ok
                res.hash_divergente += 1 - ok
            updates.append((str(arq.resolve()), ok, r["id"]))
        if progresso and n % 100 == 0:
            progresso(n)
    with transaction(conn):
        # Arquivo achado pelo nome em outra pasta pode ser outro (hash divergente): o formato é lido de novo. O gatilho
        # do esquema não pega troca de caminho por caminho, que no caso movido é o mesmo arquivo.
        conn.executemany(
            "UPDATE audios SET fmt = CASE WHEN arquivo_local IS ?1 THEN fmt END, arquivo_local = ?1, hash_ok = ?2 "
            "WHERE id = ?3",
            updates,
        )
        if fonte_id is not None:
            conn.execute(
                "UPDATE fontes SET pasta_audios = ?, atualizado_em = ? WHERE id = ?", (str(pasta), now_iso(), fonte_id)
            )
    if progresso:
        progresso(len(rows))
    return res


BASE = (
    "Apple Case Number #1/{cod}-ICLOUDDRIVE-1.zip>>9/{cod}/{email}-{cod}/iclouddrive/"
    "57T9237FN3.net.whatsapp.WhatsApp/Accounts/{conta}//Media.tar>>Media/{jid}/a/b/{nome}"
)
EXPORT = (
    "Apple Case Number #1/{cod}-ICLOUDDRIVE-1.zip>>9/{cod}/{email}-{cod}/iclouddrive/"
    "57T9237FN3.net.whatsapp.WhatsApp/Accounts/{conta}//Document.tar>>Media/{conta}@s.whatsapp.net/4/f/"
    "zzz.zip>>{nome}"
)

CONTA_A, CONTA_B = "5527900000001", "5527900000002"
CONTATO, COMUM = "5527911111111", "5532922222222"

HEADER = [
    "ID",
    "NAME",
    "EXT",
    "PATH",
    "SHA-256",
    "MD5",
    "SIZE",
    "AUDIO:XMPDM:DURATION",
    "AUDIO:TRANSCRIPTION",
    "AUDIO:TRANSCRIPTCONFIDENCE",
    "TIMESTAMP",
    "TIMEEVENT",
    "MODIFIED",
    "DELETED",
    "CARVED",
    "EVIDENCEUUID",
    "AUDIO:VERSION",
    "REGEX:PHONE",
    "AUDIO:VERSION",
]


def _linha(i, nome, path, texto, conf, ts, conteudo: bytes, dur=5.0, timeevent="modified"):
    sha = hashlib.sha256(conteudo).hexdigest().upper()
    return [
        str(i),
        nome,
        nome.rsplit(".", 1)[-1],
        path,
        sha,
        "MD5",
        str(len(conteudo)),
        str(dur),
        texto,
        "" if conf is None else str(conf),
        ts,
        timeevent,
        "",
        "false",
        "false",
        "uuid",
        "1",
        "",
        "2",
    ]


def gerar_csv(pasta: Path) -> tuple[Path, Path]:
    audios = pasta / "audios"
    audios.mkdir()
    linhas = []

    def add(i, conta, cod, email, jid, texto, conf, ts, conteudo=None, nome=None, path_tpl=BASE, **kw):
        nome = nome or f"{i:08x}-0000-0000-0000-000000000000.opus"
        conteudo = conteudo if conteudo is not None else f"audio-{i}".encode()
        (audios / nome).write_bytes(conteudo)
        path = path_tpl.format(cod=cod, email=email, conta=conta, jid=jid, nome=nome)
        linhas.append(_linha(i, nome, path, texto, conf, ts, conteudo, **kw))

    a = dict(conta=CONTA_A, cod="1000001", email="alvo.a@example.com")
    b = dict(conta=CONTA_B, cod="1000002", email="alvo.b@example.com")
    # Conta A falando com o contato: duas sessões (intervalo > 60 min).
    add(
        1,
        **a,
        jid=f"{CONTATO}@s.whatsapp.net",
        texto="Vou entregar a encomenda amanhã",
        conf=0.85,
        ts="2024-03-19T20:00:00Z",
    )
    add(2, **a, jid=f"{CONTATO}@s.whatsapp.net", texto="Beleza, chegou?", conf=0.3, ts="2024-03-19T20:10:00Z")
    add(3, **a, jid=f"{CONTATO}@s.whatsapp.net", texto="", conf=None, ts="2024-03-20T09:00:00Z")
    # Conta A falando com a conta B e com o contato comum.
    add(
        4,
        **a,
        jid=f"{CONTA_B}@s.whatsapp.net",
        texto="Fala, parceiro",
        conf=0.8,
        ts="2024-03-21T12:00:00Z",
        conteudo=b"espelho",
    )
    add(5, **a, jid=f"{COMUM}@s.whatsapp.net", texto="Pix feito", conf=0.8, ts="2024-03-22T12:00:00Z")
    # Conta B: espelho do item 4, grupo, LID e contato comum.
    add(
        6,
        **b,
        jid=f"{CONTA_A}@s.whatsapp.net",
        texto="Fala, parceiro",
        conf=0.8,
        ts="2024-03-21T12:00:01Z",
        conteudo=b"espelho",
    )
    add(
        7,
        **b,
        jid="5527933333333-1478267308@g.us",
        texto="Reunião no galpão",
        conf=0.9,
        ts="1904-01-01T00:00:00Z | 2024-04-01T10:00:00Z",
        timeevent="common:dcterms:created | modified",
    )
    add(8, **b, jid="192741271150624@lid", texto="Quem é você?", conf=0.7, ts="2024-04-02T10:00:00Z")
    add(9, **b, jid=f"{COMUM}@s.whatsapp.net", texto="Recebi o pix", conf=0.8, ts="2024-04-03T10:00:00Z")
    # Export de conversa (.zip): data vem do nome do arquivo (hora local).
    add(
        10,
        **a,
        jid="",
        texto="Áudio exportado",
        conf=0.8,
        ts="2025-01-01T00:00:00Z",
        nome="00000733-AUDIO-2024-06-23-16-02-07.opus",
        path_tpl=EXPORT,
    )

    csv_path = pasta / "audios.csv"
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        f.write(";".join(f'"{h}"' for h in HEADER) + "\r\n")
        for ln in linhas:
            f.write(";".join('"' + c.replace('"', '""') + '"' for c in ln) + "\r\n")
    return csv_path, audios


def nova_fonte(conn, csv_path: Path) -> int:
    cur = conn.execute(
        "INSERT INTO fontes(tipo, caminho, sha256, importado_em) VALUES ('iped_csv',?,?,?)",
        (str(csv_path), sha256_arquivo(csv_path), now_iso()),
    )
    return cur.lastrowid
