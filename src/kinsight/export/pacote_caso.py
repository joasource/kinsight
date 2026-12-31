"""Pacote do caso: o caso inteiro num .zip, para levar a outra instalação do kinsight.

Leva o banco (cópia consistente, mesmo com o caso aberto), o registro do administrador, as mídias
copiadas do UFDR e os áudios do IPED que ficam fora da pasta do caso; exportações e backups são
opcionais. Cada arquivo tem o SHA-256 no ``SHA256SUMS`` (formato do ``sha256sum -c``) e o
``pacote.json`` diz de onde veio cada um, para que a importação regrave os caminhos absolutos
gravados no banco (``arquivo_local``, ``pasta_audios``…) com o novo local.

Layout do zip::

    pacote.json            formato, versões, caso, origem e SHA-256 de cada arquivo
    SHA256SUMS
    caso/caso.db           caso/admin.db
    caso/midia/…           caso/exports/…   caso/backups/…
    caso/indices_google/…  índices de acesso aos zips do Google (sem eles, são refeitos na primeira abertura)
    caso/hashes_google.tsv lista legível dos zips do Google e seus hashes, gerada do banco
    externos/f<fonte>/…    áudios de fora da pasta do caso (na importação: midia/externos/f<fonte>/…)
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
import zipfile
from collections.abc import Callable
from datetime import datetime
from pathlib import Path, PurePosixPath

from kinsight.db import SCHEMA_VERSION, connect, copia_seguranca, get_meta, init_db, now_iso, set_meta
from kinsight.hashes import sha256_hex
from kinsight.ingest.google.citacao import comparacao_pdf
from kinsight.midia.exibicao import PASTA_EXIBICAO
from kinsight.versao import VERSAO_COMPLETA

FORMATO = "kinsight-pacote-caso"
VERSAO_FORMATO = 1
PASTA = "pacotes-caso"  # dentro de exports/ (nunca entra no próprio pacote)
SUFIXO = ".kinsight.zip"
ADMIN_DB = "admin.db"  # = kinsight.controle.ARQUIVO (sem importar o controle aqui)
EXTERNOS = "externos"
STAGING = ".importacao"
INDICES = "indices_google"  # = a pasta de kinsight.ingest.google.acesso.caminho_indice
HASHES_GOOGLE = "hashes_google.tsv"
BLOCO = 1 << 20

# Colunas com caminho absoluto de arquivo (mapeadas uma a uma) e de pasta (mapeadas pelo prefixo).
ARQUIVOS = (("audios", "arquivo_local"), ("anexos", "arquivo_local"), ("fotos_perfil", "arquivo_local"))
# Retorno da Apple ou do Google: os zips continuam onde estão (fora do pacote), mas se ficaram dentro da pasta do caso
# o caminho gravado acompanha o caso quando ele é movido ou importado.
PASTAS = (
    *ARQUIVOS,
    ("fontes", "pasta_audios"),
    ("fontes", "caminho"),
    ("fonte_arquivos", "zip_caminho"),
    ("retorno_arquivos", "caminho"),
)
_TEXTO = {
    ".db",
    ".json",
    ".jsonl",
    ".txt",
    ".csv",
    ".tsv",
    ".html",
    ".css",
    ".js",
    ".md",
    ".xml",
    ".graphml",
    ".log",
    ".bak",
    "",
}

Etapa = Callable[..., None]
Progresso = Callable[[int, int], None]


def _nada(*_a, **_k) -> None:
    pass


def _dentro(p: Path, base: Path) -> bool:
    try:
        p.relative_to(base)
    except ValueError:
        return False
    return True


def _tabelas(conn: sqlite3.Connection, esquema: str = "main") -> set[str]:
    return {r[0] for r in conn.execute(f"SELECT name FROM {esquema}.sqlite_master WHERE type='table'")}


# ─── Regravar caminhos ───────────────────────────────────────────────────────


def rebasear(conn: sqlite3.Connection, prefixos: list[tuple[str, str]], exatos: dict[str, str] | None = None) -> int:
    """Troca caminhos absolutos gravados no banco (e no ``adm`` anexado, se houver).

    ``exatos``: arquivo antigo → novo. ``prefixos``: pasta antiga → nova (vale para ela e o que está
    dentro). Devolve o número de valores alterados. Não faz commit.
    """
    n = 0
    tabs = _tabelas(conn)
    if exatos:
        conn.execute("CREATE TEMP TABLE IF NOT EXISTS _mapa_caminhos(antigo TEXT PRIMARY KEY, novo TEXT NOT NULL)")
        conn.execute("DELETE FROM _mapa_caminhos")
        conn.executemany("INSERT OR REPLACE INTO _mapa_caminhos VALUES (?, ?)", exatos.items())
        for t, c in ARQUIVOS:
            if t in tabs:
                n += conn.execute(
                    f"UPDATE {t} SET {c} = (SELECT novo FROM _mapa_caminhos WHERE antigo = {t}.{c}) "
                    f"WHERE {c} IN (SELECT antigo FROM _mapa_caminhos)"
                ).rowcount
        conn.execute("DROP TABLE _mapa_caminhos")
    adm = any(r[1] == "adm" for r in conn.execute("PRAGMA database_list"))
    colunas = [(t, c) for t, c in PASTAS if t in tabs]
    if adm and "arquivos" in _tabelas(conn, "adm"):
        colunas += [("adm.arquivos", "de"), ("adm.arquivos", "para")]
    for antigo, novo in sorted(prefixos, key=lambda x: -len(x[0])):
        antigo, novo = antigo.rstrip("/"), novo.rstrip("/")
        if not antigo or antigo == novo:
            continue
        for t, c in colunas:
            n += conn.execute(
                f"UPDATE {t} SET {c} = ? || substr({c}, length(?) + 1) "
                f"WHERE {c} = ? OR substr({c}, 1, length(?) + 1) = ? || '/'",
                (novo, antigo, antigo, antigo, antigo),
            ).rowcount
        if adm and "linhas" in _tabelas(conn, "adm"):
            # Instantâneos do desfazer: a linha guardada volta com o caminho novo.
            for c in ("antes", "depois"):
                conn.execute(
                    f"UPDATE adm.linhas SET {c} = replace({c}, ?, ?) WHERE instr({c}, ?) > 0",
                    (antigo + "/", novo + "/", antigo + "/"),
                )
    return n


def _pasta_saida(conn: sqlite3.Connection) -> Path | None:
    """Pasta de saída escolhida nas configurações do caso (None: a padrão, exports/)."""
    try:
        p = json.loads(get_meta(conn, "config") or "{}").get("pasta_saida")
    except ValueError:
        return None
    return Path(p) if p else None


def pasta_registrada(conn: sqlite3.Connection) -> str | None:
    """Pasta onde o caso estava quando os caminhos foram gravados (meta ou, nos antigos, pelas mídias)."""
    if p := get_meta(conn, "pasta_caso"):
        return p
    tabs = _tabelas(conn)
    for t, c in ARQUIVOS:
        if t not in tabs:
            continue
        r = conn.execute(f"SELECT {c} FROM {t} WHERE {c} LIKE '%/midia/f%' LIMIT 1").fetchone()
        if r and (m := re.match(r"^(.*)/midia/f\d+/", r[0])):
            return m.group(1)
    return None


def ajustar_pasta(conn: sqlite3.Connection, pasta: Path) -> int:
    """Caso movido ou copiado: regrava os caminhos de dentro da pasta antiga para a nova. Faz commit."""
    pasta = pasta.resolve()
    antiga = pasta_registrada(conn)
    n = 0
    if antiga and antiga != str(pasta):
        admin = pasta / ADMIN_DB
        anexado = admin.is_file() and not any(r[1] == "adm" for r in conn.execute("PRAGMA database_list"))
        if anexado:
            conn.execute("ATTACH DATABASE ? AS adm", (str(admin),))
        try:
            n = rebasear(conn, [(antiga, str(pasta))])
            conn.commit()
        finally:
            if anexado:
                conn.execute("DETACH DATABASE adm")
    set_meta(conn, "pasta_caso", str(pasta))
    conn.commit()
    return n


# ─── Exportar ────────────────────────────────────────────────────────────────


def _compressao(nome: str) -> int:
    return zipfile.ZIP_DEFLATED if PurePosixPath(nome).suffix.lower() in _TEXTO else zipfile.ZIP_STORED


def _gravar(zf: zipfile.ZipFile, nome: str, origem: Path) -> tuple[str, int]:
    st = origem.stat()
    data = datetime.fromtimestamp(st.st_mtime).timetuple()[:6]
    zi = zipfile.ZipInfo(nome, date_time=data if data[0] >= 1980 else (1980, 1, 1, 0, 0, 0))
    zi.compress_type = _compressao(nome)
    zi.external_attr = 0o600 << 16
    h = hashlib.sha256()
    with open(origem, "rb") as f, zf.open(zi, "w", force_zip64=True) as z:
        while bloco := f.read(BLOCO):
            h.update(bloco)
            z.write(bloco)
    return h.hexdigest(), st.st_size


def _arquivos_da_pasta(base: Path, ignorar: Callable[[Path], bool] = lambda _p: False) -> list[Path]:
    if not base.is_dir():
        return []
    return sorted(p for p in base.rglob("*") if p.is_file() and not p.is_symlink() and not ignorar(p))


def previa(
    conn: sqlite3.Connection,
    pasta: Path,
    *,
    externos: bool = True,
    exports: bool = True,
    backups: bool = False,
    indices: bool = True,
) -> dict:
    """O que entraria no pacote (contagens e tamanho), sem gravar nada."""
    pasta = pasta.resolve()
    itens, ext, ausentes = _listar(conn, pasta, externos=externos, exports=exports, backups=backups, indices=indices)
    idx = _indices(pasta)  # informados mesmo desmarcados: a tela mostra a opção e quanto ela pesa
    # um externo do Google aparece em cada conta que tem algo nele: na prévia, cada arquivo conta uma vez
    zips = {(z["zip_nome"], z["tamanho"]) for z in zips_do_caso(conn)}
    bancos = [p for p in (pasta / "caso.db", pasta / ADMIN_DB) if p.is_file()]
    tam = sum(o.stat().st_size for _, o in itens + ext) + sum(p.stat().st_size for p in bancos)
    return {
        "arquivos": len(itens) + len(ext) + len(bancos),
        "externos": len(ext),
        "ausentes": len(ausentes),
        "bytes": tam,
        "zips": len(zips),
        "zips_bytes": sum(t or 0 for _, t in zips),
        "indices": len(idx),
        "indices_bytes": sum(p.stat().st_size for p in idx),
    }


def zips_do_caso(conn: sqlite3.Connection) -> list[dict]:
    """Zips da Apple e do Google que o caso lê no lugar (não entram no pacote: 122 GB não se duplicam). Cada um vai no
    ``pacote.json`` com nome, tamanho e SHA-256, para o destino achar e conferir o mesmo arquivo."""
    if "fonte_arquivos" not in _tabelas(conn):
        return []
    return [
        dict(r)
        for r in conn.execute(
            "SELECT fonte_id, zip_nome, zip_caminho, tamanho, sha256, categoria, alvo FROM fonte_arquivos "
            "WHERE contentor_pai_id IS NULL ORDER BY fonte_id, zip_nome"  # os internos vão junto com o externo
        )
    ]


def procurar_zips(pasta_zips: str | Path, zips: list[dict]) -> dict[tuple[int, str], str]:
    """(fonte, nome do zip) → caminho, procurando em ``pasta_zips`` (e subpastas) por **nome e tamanho**: nome igual
    com tamanho diferente é outro arquivo e não serve. O SHA-256 não é recalculado aqui (dezenas de GB): é a
    reconferência (``importar_apple --reconferir``) que o confere."""
    por_nome: dict[str, list[tuple[int, str]]] = {}
    for dono, _dirs, arquivos in os.walk(pasta_zips):
        for n in sorted(arquivos):
            if n.lower().endswith(".zip"):
                p = os.path.join(dono, n)
                por_nome.setdefault(n, []).append((os.path.getsize(p), p))
    achados: dict[tuple[int, str], str] = {}
    for z in zips:
        for tam, p in sorted(por_nome.get(z["zip_nome"], []), key=lambda t: t[1]):
            if z["tamanho"] is None or tam == z["tamanho"]:
                achados[(z["fonte_id"], z["zip_nome"])] = p
                break
    return achados


def situacao_zips(conn: sqlite3.Connection) -> dict[str, int]:
    """Quantos zips cadastrados estão acessíveis agora com o tamanho gravado (``total``, ``presentes``) e quantos zips
    internos (Google) estão dentro dos presentes (``internos``, ``internos_presentes``)."""
    z = zips_do_caso(conn)
    presentes = {(r["fonte_id"], r["zip_nome"]) for r in z if _zip_presente(r)}
    internos = []
    if "fonte_arquivos" in _tabelas(conn):
        internos = conn.execute(
            "SELECT e.fonte_id, e.zip_nome FROM fonte_arquivos i JOIN fonte_arquivos e ON e.id = i.contentor_pai_id "
            "WHERE coalesce(i.categoria, '') <> 'mbox'"  # o mbox é um membro do zip interno, não um zip
        ).fetchall()
    return {
        "total": len(z),
        "presentes": len(presentes),
        "internos": len(internos),
        "internos_presentes": sum((r[0], r[1]) in presentes for r in internos),
    }


def _indices(pasta: Path) -> list[Path]:
    """Índices de acesso aos zips do Google (o ``.tmp`` de uma gravação interrompida fica de fora)."""
    return _arquivos_da_pasta(pasta / INDICES, lambda p: p.suffix != ".idx")


def hashes_google(conn: sqlite3.Connection) -> str | None:
    """Zips entregues pelo Google e seus hashes, em TSV, para conferir sem abrir o banco. None sem fonte do Google."""
    if "fonte_arquivos" not in _tabelas(conn):
        return None
    fontes = conn.execute(
        "SELECT id, rotulo, parametros FROM fontes WHERE tipo = 'google_telematico' ORDER BY id"
    ).fetchall()
    if not fontes:
        return None
    colunas = ("fonte_id", "conta", "nivel", "arquivo", "dentro_de", "tamanho", "sha256", "sha512", "sha512_google")
    saida: list[tuple] = [(*colunas, "comparacao")]
    for f in fontes:
        linhas = conn.execute(
            "SELECT a.zip_nome, a.tamanho, a.sha256, a.sha512, a.sha512_google, a.categoria, a.contentor_pai_id, "
            "p.zip_nome AS pai FROM fonte_arquivos a LEFT JOIN fonte_arquivos p ON p.id = a.contentor_pai_id "
            "WHERE a.fonte_id = ?",
            (f["id"],),
        ).fetchall()
        nivel = {
            r: "externo" if r["contentor_pai_id"] is None else "mbox" if r["categoria"] == "mbox" else "interno"
            for r in linhas
        }
        ordem = ("externo", "interno", "mbox")
        for r in sorted(linhas, key=lambda r: (ordem.index(nivel[r]), r["zip_nome"], r["pai"] or "")):
            # Só o zip interno é comparado com o PDF: o Google não lista os externos nem o mbox.
            comp = comparacao_pdf(r["sha512"], r["sha512_google"]) if nivel[r] == "interno" else None
            linha = (f["id"], f["rotulo"], nivel[r], r["zip_nome"], r["pai"], r["tamanho"])
            saida.append((*linha, r["sha256"], r["sha512"], r["sha512_google"], comp))
        if pdf := json.loads(f["parametros"] or "{}").get("pdf_hashes"):
            linha = (f["id"], f["rotulo"], "pdf_hashes", pdf.get("nome"), None, None)
            saida.append((*linha, pdf.get("sha256"), None, None, f"{pdf.get('hashes')} hashes listados"))
    return "".join(
        "\t".join("" if v is None else re.sub(r"[\t\r\n]+", " ", str(v)) for v in linha) + "\n" for linha in saida
    )


def _listar(
    conn: sqlite3.Connection,
    pasta: Path,
    *,
    externos: bool,
    exports: bool,
    backups: bool,
    indices: bool,
    ignorar_dir: Path | None = None,
):
    """(nome no zip, arquivo) da pasta do caso, dos externos e os caminhos registrados que faltam."""
    itens: list[tuple[str, Path]] = []
    dir_pacotes = pasta / "exports" / PASTA
    copias_video = pasta / PASTA_EXIBICAO  # cópias H.264 para o navegador: refeitas no destino quando abrirem

    def _no_destino(p: Path) -> bool:
        return ignorar_dir is not None and _dentro(p, ignorar_dir)

    itens += [
        (f"caso/{p.relative_to(pasta).as_posix()}", p)
        for p in _arquivos_da_pasta(pasta / "midia", lambda p: _dentro(p, copias_video) or _no_destino(p))
    ]
    if indices:
        itens += [
            (f"caso/{INDICES}/{p.relative_to(pasta / INDICES).as_posix()}", p)
            for p in _indices(pasta)
            if not _no_destino(p)
        ]
    if exports:
        itens += [
            (f"caso/{p.relative_to(pasta).as_posix()}", p)
            for p in _arquivos_da_pasta(pasta / "exports", lambda p: _dentro(p, dir_pacotes) or _no_destino(p))
        ]
        # Pasta de saída escolhida nas configurações (fora de exports/): entra como se estivesse em exports/.
        if (saida := _pasta_saida(conn)) and saida.is_dir() and not _dentro(saida, pasta / "exports"):
            ja = {n for n, _ in itens}
            itens += [
                (nome, p)
                for p in _arquivos_da_pasta(saida, lambda p: _dentro(p, saida / PASTA) or _no_destino(p))
                if (nome := f"caso/exports/{p.relative_to(saida).as_posix()}") not in ja
            ]
    if backups:
        itens += [
            (f"caso/{p.relative_to(pasta).as_posix()}", p) for p in _arquivos_da_pasta(pasta / "backups", _no_destino)
        ]
        itens += [
            (f"caso/{p.name}", p) for p in sorted(pasta.glob("caso.v*.bak")) if p.is_file() and not _no_destino(p)
        ]

    # Arquivos registrados no banco: os de fora da pasta do caso vão para externos/.
    tabs = _tabelas(conn)
    registrados: set[str] = set()
    for t, c in ARQUIVOS:
        if t in tabs:
            registrados |= {r[0] for r in conn.execute(f"SELECT DISTINCT {c} FROM {t} WHERE {c} IS NOT NULL")}
    fontes = [
        (r[0], Path(r[1]))
        for r in conn.execute(
            "SELECT id, pasta_audios FROM fontes WHERE pasta_audios IS NOT NULL ORDER BY length(pasta_audios) DESC"
        )
    ]
    ext: list[tuple[str, Path]] = []
    ausentes: list[str] = []
    usados: set[str] = set()
    for i, reg in enumerate(sorted(registrados), 1):
        p = Path(reg)
        if _dentro(p, pasta):
            if not p.is_file():
                ausentes.append(reg)
            continue
        if not externos:
            continue
        if not p.is_file():
            ausentes.append(reg)
            continue
        nome = next(
            (f"{EXTERNOS}/f{fid}/{p.relative_to(base).as_posix()}" for fid, base in fontes if _dentro(p, base)),
            f"{EXTERNOS}/outros/{i:06d}-{p.name}",
        )
        if nome not in usados:
            usados.add(nome)
            ext.append((nome, p))
    return itens, ext, ausentes


def empacotar(
    conn: sqlite3.Connection,
    caso,
    destino: Path,
    *,
    externos: bool = True,
    exports: bool = True,
    backups: bool = False,
    indices: bool = True,
    usuario: str | None = None,
    motivo: str | None = None,
    etapa: Etapa = _nada,
    progresso: Progresso = _nada,
) -> dict:
    """Gera ``<destino>/<slug>-<data>.kinsight.zip`` e o ``.sha256`` ao lado. Confere o pacote no fim."""
    from kinsight.casos import ler_config

    pasta = Path(caso.pasta).resolve()
    destino.mkdir(parents=True, exist_ok=True)
    nome = f"{caso.slug}-{datetime.now():%Y%m%d-%H%M%S}"
    final = destino / f"{nome}{SUFIXO}"
    parcial = final.with_name(final.name + ".parcial")
    tmp = Path(tempfile.mkdtemp(prefix=".pacote-", dir=destino))
    try:
        etapa("Copiando o banco do caso")
        bancos = [("caso/caso.db", copia_seguranca(conn, tmp / "caso.db"))]
        if (pasta / ADMIN_DB).is_file():
            adm = sqlite3.connect(pasta / ADMIN_DB)
            try:
                bancos.append(("caso/admin.db", copia_seguranca(adm, tmp / ADMIN_DB)))
            finally:
                adm.close()
        itens, ext, ausentes = _listar(
            conn,
            pasta,
            externos=externos,
            exports=exports,
            backups=backups,
            indices=indices,
            ignorar_dir=destino.resolve(),
        )
        # Gerada agora: vai junto dos bancos, sem "origem" (o caminho temporário não existe no destino).
        if tsv := hashes_google(conn):
            (tmp / HASHES_GOOGLE).write_text(tsv, encoding="utf-8")
            bancos.append((f"caso/{HASHES_GOOGLE}", tmp / HASHES_GOOGLE))
        n_indices = sum(n.startswith(f"caso/{INDICES}/") for n, _ in itens)
        todos = bancos + itens + ext
        origem = {n: str(p) for n, p in itens + ext}

        etapa("Gravando o pacote", len(todos))
        registro: list[dict] = []
        with zipfile.ZipFile(parcial, "w", allowZip64=True) as zf:
            for i, (n, p) in enumerate(todos, 1):
                sha, tam = _gravar(zf, n, p)
                registro.append({"arquivo": n, "origem": origem.get(n), "sha256": sha, "tamanho": tam})
                progresso(i, len(todos))
            cc = ler_config(conn, caso.nome)
            meta = {
                "formato": FORMATO,
                "versao_formato": VERSAO_FORMATO,
                "kinsight": VERSAO_COMPLETA,
                "schema": conn.execute("PRAGMA user_version").fetchone()[0],
                "caso": {"slug": caso.slug, "nome": cc.nome, "descricao": cc.descricao},
                "pasta_origem": str(pasta),
                "gerado_em": now_iso(),
                "gerado_por": usuario,
                "motivo": motivo,
                "opcoes": {"externos": externos, "exports": exports, "backups": backups, "indices": indices},
                "fontes": [dict(r) for r in conn.execute("SELECT id, tipo, rotulo, pasta_audios FROM fontes")],
                "arquivos": registro,
                "zips": zips_do_caso(conn),  # lidos no lugar, fora do pacote (ver zips_do_caso)
                "ausentes": ausentes,
                "totais": {
                    "arquivos": len(registro),
                    "externos": len(ext),
                    "ausentes": len(ausentes),
                    "bytes": sum(r["tamanho"] for r in registro),
                },
            }
            bruto = json.dumps(meta, ensure_ascii=False, indent=1).encode()
            zf.writestr("pacote.json", bruto, compress_type=zipfile.ZIP_DEFLATED)
            somas = [f"{r['sha256']}  {r['arquivo']}" for r in registro]
            somas.append(f"{hashlib.sha256(bruto).hexdigest()}  pacote.json")
            zf.writestr("SHA256SUMS", "\n".join(somas) + "\n", compress_type=zipfile.ZIP_DEFLATED)

        etapa("Conferindo o pacote gravado", len(registro))
        conferir(parcial, progresso=progresso)
        os.replace(parcial, final)
        sha = sha256_hex(final)
        final.with_name(final.name + ".sha256").write_text(f"{sha}  {final.name}\n", encoding="utf-8")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        parcial.unlink(missing_ok=True)
    return {
        "arquivo": str(final),
        "nome": final.name,
        "tamanho": final.stat().st_size,
        "sha256": sha,
        "arquivos": len(registro),
        "externos": len(ext),
        "ausentes": len(ausentes),
        "zips": len(meta["zips"]),
        "indices": n_indices,
        "bytes_conteudo": meta["totais"]["bytes"],
    }


# ─── Ler e conferir ──────────────────────────────────────────────────────────


def _nome_seguro(nome: str) -> PurePosixPath:
    p = PurePosixPath(nome)
    if (
        not nome
        or p.is_absolute()
        or "\\" in nome
        or ".." in p.parts
        or ":" in p.parts[0]
        or p.parts[0] not in ("caso", EXTERNOS, "pacote.json", "SHA256SUMS")
    ):
        raise ValueError(f"Pacote recusado: caminho inválido dentro do zip ({nome!r}).")
    return p


def _somas(zf: zipfile.ZipFile) -> dict[str, str]:
    somas: dict[str, str] = {}
    for linha in zf.read("SHA256SUMS").decode("utf-8").splitlines():
        if not linha.strip():
            continue
        sha, _, nome = linha.partition("  ")
        if not re.fullmatch(r"[0-9a-f]{64}", sha) or not nome:
            raise ValueError("Pacote recusado: SHA256SUMS malformado.")
        _nome_seguro(nome)
        somas[nome] = sha
    membros = {i.filename for i in zf.infolist() if not i.is_dir()} - {"SHA256SUMS"}
    if sobra := membros - somas.keys():
        raise ValueError(f"Pacote recusado: arquivo fora do SHA256SUMS ({sorted(sobra)[0]}).")
    if falta := somas.keys() - membros:
        raise ValueError(f"Pacote incompleto: falta {sorted(falta)[0]}.")
    return somas


def ler_pacote(arquivo: str | Path) -> dict:
    """Lê e valida o ``pacote.json`` (conferido contra o SHA256SUMS). Não extrai nada."""
    try:
        with zipfile.ZipFile(arquivo) as zf:
            nomes = set(zf.namelist())
            if "pacote.json" not in nomes or "SHA256SUMS" not in nomes:
                raise ValueError("Não é um pacote de caso do kinsight (faltam pacote.json e SHA256SUMS).")
            somas = _somas(zf)
            bruto = zf.read("pacote.json")
    except zipfile.BadZipFile as e:
        raise ValueError(f"Arquivo .zip inválido ou corrompido: {e}") from e
    if hashlib.sha256(bruto).hexdigest() != somas.get("pacote.json"):
        raise ValueError("Pacote recusado: o SHA-256 do pacote.json não confere.")
    meta = json.loads(bruto)
    if meta.get("formato") != FORMATO:
        raise ValueError("Não é um pacote de caso do kinsight.")
    if meta.get("versao_formato", 0) > VERSAO_FORMATO or meta.get("schema", 0) > SCHEMA_VERSION:
        raise ValueError(
            f"Pacote gerado por uma versão mais nova do kinsight ({meta.get('kinsight')}, banco "
            f"v{meta.get('schema')}); atualize esta instalação antes de importar."
        )
    if "caso/caso.db" not in somas:
        raise ValueError("Pacote incompleto: falta o banco do caso.")
    return meta


def conferir(arquivo: str | Path, progresso: Progresso = _nada) -> int:
    """Relê cada arquivo do pacote e compara com o SHA256SUMS. Levanta ValueError se algo divergir."""
    with zipfile.ZipFile(arquivo) as zf:
        somas = _somas(zf)
        for i, (nome, sha) in enumerate(somas.items(), 1):
            h = hashlib.sha256()
            with zf.open(nome) as f:
                while bloco := f.read(BLOCO):
                    h.update(bloco)
            if h.hexdigest() != sha:
                raise ValueError(f"SHA-256 não confere: {nome}.")
            progresso(i, len(somas))
    return len(somas)


# ─── Importar ────────────────────────────────────────────────────────────────


def _destino(pasta: Path, nome: str) -> Path:
    """Onde um arquivo do pacote fica na pasta do caso importado."""
    p = PurePosixPath(nome)
    if p.parts[0] == "caso":
        return pasta.joinpath(*p.parts[1:])
    return pasta.joinpath("midia", *p.parts)  # externos/f1/x → midia/externos/f1/x


def _mover(de: Path, para: Path) -> None:
    for arq in sorted(p for p in de.rglob("*") if p.is_file()):
        alvo = para / arq.relative_to(de)
        alvo.parent.mkdir(parents=True, exist_ok=True)
        os.replace(arq, alvo)


def caso_vazio(conn: sqlite3.Connection) -> bool:
    return not conn.execute("SELECT 1 FROM fontes UNION ALL SELECT 1 FROM audios LIMIT 1").fetchone()


def importar(
    conn: sqlite3.Connection,
    pasta: Path,
    arquivo: str | Path,
    *,
    pasta_zips: str | Path | None = None,
    etapa: Etapa = _nada,
    progresso: Progresso = _nada,
) -> dict:
    """Extrai o pacote na pasta de um caso recém-criado e vazio (``conn``), conferindo cada SHA-256.

    O banco do pacote substitui o do caso (API de backup do SQLite) e os caminhos são regravados para
    a nova pasta. Se algo falhar, nada é colocado na pasta do caso.
    """
    if not caso_vazio(conn):
        raise ValueError("A importação de pacote só roda num caso recém-criado e vazio.")
    pasta = pasta.resolve()
    meta = ler_pacote(arquivo)
    staging = pasta / STAGING
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    try:
        with zipfile.ZipFile(arquivo) as zf:
            somas = {n: s for n, s in _somas(zf).items() if n != "pacote.json"}
            etapa("Extraindo e conferindo o SHA-256", len(somas))
            for i, (nome, sha) in enumerate(somas.items(), 1):
                alvo = staging.joinpath(*_nome_seguro(nome).parts)
                if not _dentro(alvo.resolve(), staging.resolve()):
                    raise ValueError(f"Pacote recusado: caminho inválido dentro do zip ({nome!r}).")
                alvo.parent.mkdir(parents=True, exist_ok=True)
                h = hashlib.sha256()
                with zf.open(nome) as f, open(alvo, "wb") as out:
                    while bloco := f.read(BLOCO):
                        h.update(bloco)
                        out.write(bloco)
                if h.hexdigest() != sha:
                    raise ValueError(
                        f"SHA-256 não confere: {nome} — pacote corrompido ou alterado. Nada foi importado."
                    )
                progresso(i, len(somas))

        etapa("Ajustando o banco à nova pasta")
        exatos = {r["origem"]: str(_destino(pasta, r["arquivo"])) for r in meta["arquivos"] if r.get("origem")}
        prefixos = [(meta["pasta_origem"], str(pasta))]
        for f in meta.get("fontes", []):
            if (
                f.get("pasta_audios")
                and not _dentro(Path(f["pasta_audios"]), Path(meta["pasta_origem"]))
                and any(r["arquivo"].startswith(f"{EXTERNOS}/f{f['id']}/") for r in meta["arquivos"])
            ):
                prefixos.append((f["pasta_audios"], str(pasta / "midia" / EXTERNOS / f"f{f['id']}")))
        db = staging / "caso" / "caso.db"
        tmp = connect(db)
        try:
            init_db(tmp)  # pacote de versão anterior: migra
            if (staging / "caso" / ADMIN_DB).is_file():
                tmp.execute("ATTACH DATABASE ? AS adm", (str(staging / "caso" / ADMIN_DB),))
            alterados = rebasear(tmp, prefixos, exatos)
            if pasta_zips and meta.get("zips"):
                etapa("Procurando os zips do retorno (Apple ou Google)")
                alterados += _religar_zips(tmp, procurar_zips(pasta_zips, meta["zips"]))
            if pasta_zips:
                alterados += _religar_retornos(tmp, pasta_zips)
            anulados = _anular_de_fora(tmp, pasta)
            set_meta(tmp, "pasta_caso", str(pasta))
            # A pasta de saída escolhida era da instalação de origem (as saídas vieram para exports/), e a autorização
            # para o cruzamento entre casos valia lá.
            cfg = json.loads(get_meta(tmp, "config") or "{}")
            if locais := {k: None for k in ("pasta_saida", "autorizacao_entre_casos") if cfg.get(k)}:
                set_meta(tmp, "config", json.dumps(cfg | locais, ensure_ascii=False))
            tmp.commit()
            if any(r[1] == "adm" for r in tmp.execute("PRAGMA database_list")):
                tmp.execute("DETACH DATABASE adm")
            conn.commit()
            etapa("Gravando o banco do caso")
            tmp.backup(conn)
        finally:
            tmp.close()
        db.unlink()
        for resto in (db.with_name("caso.db-wal"), db.with_name("caso.db-shm")):
            resto.unlink(missing_ok=True)

        etapa("Colocando os arquivos na pasta do caso")
        if (staging / "caso").is_dir():
            _mover(staging / "caso", pasta)
        if (staging / EXTERNOS).is_dir():
            _mover(staging / EXTERNOS, pasta / "midia" / EXTERNOS)
    finally:
        shutil.rmtree(staging, ignore_errors=True)

    tabs = _tabelas(conn)
    registrados = set()
    for t, c in ARQUIVOS:
        if t in tabs:
            registrados |= {r[0] for r in conn.execute(f"SELECT DISTINCT {c} FROM {t} WHERE {c} IS NOT NULL")}
    localizados = sum(Path(p).is_file() for p in registrados)
    zips = zips_do_caso(conn)
    situacao = situacao_zips(conn)
    z_ok = situacao["presentes"]
    return {
        "caso": meta["caso"],
        "pasta": str(pasta),
        "gerado_em": meta.get("gerado_em"),
        "gerado_por": meta.get("gerado_por"),
        "kinsight_origem": meta.get("kinsight"),
        "schema_origem": meta.get("schema"),
        "arquivos": len(somas),
        "caminhos_ajustados": alterados,
        "caminhos_recusados": anulados,
        "arquivos_registrados": len(registrados),
        "localizados": localizados,
        "nao_localizados": len(registrados) - localizados,
        "ausentes_na_origem": len(meta.get("ausentes", [])),
        "zips": len(zips),
        "zips_localizados": z_ok,
        "zips_nao_localizados": len(zips) - z_ok,
        "zips_faltando": [z["zip_nome"] for z in zips if not _zip_presente(z)][:50],
        "zips_internos": situacao["internos"],
        "zips_internos_localizados": situacao["internos_presentes"],
        "indices": sum(n.startswith(f"caso/{INDICES}/") for n in somas),
    }


def _zip_presente(z: dict) -> bool:
    try:
        return z["tamanho"] is None or os.path.getsize(z["zip_caminho"]) == z["tamanho"]
    except OSError:
        return False


def _religar_zips(conn: sqlite3.Connection, achados: dict[tuple[int, str], str]) -> int:
    """Regrava o caminho dos zips achados na pasta indicada e a pasta da fonte (a que tem a maioria deles)."""
    n = 0
    por_fonte: dict[int, list[str]] = {}
    for (fonte, nome), caminho in achados.items():
        n += conn.execute(
            "UPDATE fonte_arquivos SET zip_caminho = ? WHERE fonte_id = ? AND zip_nome = ? AND zip_caminho <> ?",
            (caminho, fonte, nome, caminho),
        ).rowcount
        # os zips internos (Google) acompanham o externo
        conn.execute(
            "UPDATE fonte_arquivos SET zip_caminho = ? WHERE contentor_pai_id IN "
            "(SELECT id FROM fonte_arquivos WHERE fonte_id = ? AND zip_nome = ?) OR contentor_pai_id IN "
            "(SELECT i.id FROM fonte_arquivos i JOIN fonte_arquivos e ON e.id = i.contentor_pai_id "
            "WHERE e.fonte_id = ? AND e.zip_nome = ?)",
            (caminho, fonte, nome, fonte, nome),
        )
        por_fonte.setdefault(fonte, []).append(os.path.dirname(caminho))
    for fonte, pastas in por_fonte.items():
        mais_comum = max(sorted(set(pastas)), key=pastas.count)
        n += conn.execute("UPDATE fontes SET caminho = ? WHERE id = ?", (mais_comum, fonte)).rowcount
    return n


def _anular_de_fora(conn: sqlite3.Connection, pasta: Path) -> int:
    """O banco do pacote é entrada não confiável: um caminho para fora da pasta do caso faria o servidor entregar
    qualquer arquivo desta máquina. De fora só fica o arquivo cujo SHA-256 é o registrado no item (pacote sem os
    externos, importado onde eles estão) ou o que não existe aqui (para localizar depois)."""
    base = pasta.resolve()
    tabs = _tabelas(conn)
    n = 0
    for t, c in ARQUIVOS:
        if t not in tabs:
            continue
        linhas = conn.execute(f"SELECT rowid, {c}, sha256 FROM {t} WHERE {c} IS NOT NULL").fetchall()
        for rowid, caminho, sha in linhas:
            p = Path(caminho)
            if _dentro(p.resolve(), base) or not p.is_file():
                continue
            if sha:
                with open(p, "rb") as f:
                    if hashlib.file_digest(f, "sha256").hexdigest() == sha.lower():
                        continue
            conn.execute(f"UPDATE {t} SET {c} = NULL WHERE rowid = ?", (rowid,))
            n += 1
    return n


def _religar_retornos(conn: sqlite3.Connection, pasta_zips: str | Path) -> int:
    """Os zips dos ofícios cadastrais (``retorno_arquivos``), inclusive os que não são de nenhuma fonte."""
    if "retorno_arquivos" not in _tabelas(conn):
        return 0
    zips = [
        {"fonte_id": r["id"], "zip_nome": r["nome"], "tamanho": r["tamanho"]}
        for r in conn.execute("SELECT id, nome, tamanho FROM retorno_arquivos WHERE contentor_pai_id IS NULL")
    ]
    n = 0
    for (arquivo_id, _nome), caminho in procurar_zips(pasta_zips, zips).items():
        n += conn.execute(
            "UPDATE retorno_arquivos SET caminho = ? WHERE (id = ? OR contentor_pai_id = ?) AND caminho <> ?",
            (caminho, arquivo_id, arquivo_id, caminho),
        ).rowcount
    return n


# ─── Pacotes gerados ─────────────────────────────────────────────────────────


def listar(dir_exports: Path) -> list[dict]:
    pasta = dir_exports / PASTA
    if not pasta.is_dir():
        return []
    out = []
    for p in sorted(pasta.glob(f"*{SUFIXO}"), reverse=True):
        sha = None
        with contextlib.suppress(OSError):
            sha = p.with_name(p.name + ".sha256").read_text(encoding="utf-8").split()[0]
        st = p.stat()
        out.append(
            {
                "nome": p.name,
                "tamanho": st.st_size,
                "sha256": sha,
                "criado_em": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
            }
        )
    return out


def arquivo_pacote(dir_exports: Path, nome: str) -> Path:
    if not re.fullmatch(r"[a-z0-9-]+-\d{8}-\d{6}" + re.escape(SUFIXO), nome):
        raise KeyError(f"Pacote inválido: {nome}")
    p = dir_exports / PASTA / nome
    if not p.is_file():
        raise KeyError(f"Pacote não encontrado: {nome}")
    return p
