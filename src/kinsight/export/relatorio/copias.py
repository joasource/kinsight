"""Relatório: cópia dos arquivos citados (áudios ou todos os anexos dos itens), com o hash reconferido."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path

from kinsight.anexos_io import Origem, origem_da_linha
from kinsight.export.comum import copiar_arquivo
from kinsight.export.relatorio.coleta import Dados
from kinsight.ingest import sha256_arquivo
from kinsight.midia import mmss


def _copiar(origem: Path, destino: Path, sha_ref: str | None) -> dict:
    copiar_arquivo(origem, destino)
    h = sha256_arquivo(destino)
    if sha_ref:
        situacao = "hash confere com a extração" if h.lower() == sha_ref.lower() else "HASH DIVERGE da extração"
    else:
        situacao = "sem hash de referência na extração"
    return {"situacao": situacao, "sha256_copia": h, "confere": bool(sha_ref) and h.lower() == sha_ref.lower()}


def _copiar_do_zip(origem: Origem, destino: Path, sha_ref: str | None) -> dict:
    """Cópia de um anexo que continua dentro de um zip (retorno da Apple): lê a fatia do zip, sem extrair antes."""
    with origem.abrir() as src, open(destino, "wb") as dst:
        shutil.copyfileobj(src, dst, 1 << 20)
    h = sha256_arquivo(destino)
    if sha_ref:
        situacao = (
            "hash confere com o registrado na importação do zip"
            if h.lower() == sha_ref.lower()
            else "HASH DIVERGE do registrado na importação do zip"
        )
    else:
        situacao = "sem hash de referência"
    return {"situacao": situacao, "sha256_copia": h, "confere": bool(sha_ref) and h.lower() == sha_ref.lower()}


def copiar_audios(d: Dados, pasta: Path, progresso: Callable[[int, int], None] | None = None) -> dict[int, dict]:
    """Casos do IPED: um arquivo por áudio citado, em ``audios/``."""
    pasta.mkdir(parents=True, exist_ok=True)
    out: dict[int, dict] = {}
    for n, a in enumerate(d.audios.values()):
        if progresso:
            progresso(n, len(d.audios))
        origem = Path(a["arquivo_local"]) if a["arquivo_local"] else None
        if origem is None and a.get("zip_caminho"):  # áudio que continua dentro de um zip (Media.tar da Apple)
            try:
                no_zip = origem_da_linha(a)
                no_zip.abrir().close()
            except OSError as e:
                out[a["id"]] = {"situacao": f"arquivo não localizado ({e})", "arquivo": None, "sha256_copia": None}
                continue
            ext = Path(a["nome"] or "").suffix or (f".{a['ext']}" if a["ext"] else "")
            nome = f"{a['id']}_{(a['sha256'] or 'semhash')[:8]}{ext}"
            out[a["id"]] = {**_copiar_do_zip(no_zip, pasta / nome, a["sha256"]), "arquivo": f"audios/{nome}"}
            continue
        if origem is None or not origem.is_file():
            out[a["id"]] = {"situacao": "arquivo não localizado", "arquivo": None, "sha256_copia": None}
            continue
        ext = origem.suffix or (f".{a['ext']}" if a["ext"] else "")
        nome = f"{a['id']}_{(a['sha256'] or 'semhash')[:8]}{ext}"
        out[a["id"]] = {**_copiar(origem, pasta / nome, a["sha256"]), "arquivo": f"audios/{nome}"}
    if progresso:
        progresso(len(d.audios), len(d.audios))
    return out


def copiar_arquivos(
    d: Dados, pasta: Path, progresso: Callable[[int, int], None] | None = None
) -> dict[int, list[dict]]:
    """Casos com mensagens: os arquivos anexos de cada item citado, em ``arquivos/``. Mensagens de texto e links
    não têm arquivo; anexo que a extração não trouxe fica registrado como não localizado."""
    pasta.mkdir(parents=True, exist_ok=True)
    out: dict[int, list[dict]] = {}
    for n, a in enumerate(d.audios.values()):
        if progresso:
            progresso(n, len(d.audios))
        lista = []
        for x in a.get("anexos") or []:
            if x["tipo"] == "link":
                continue
            base = {"seq": x["seq"], "nome": x["nome"]}
            origem = Path(x["arquivo_local"]) if x["arquivo_local"] else None
            if origem is None and x.get("zip_caminho"):
                try:
                    no_zip = origem_da_linha(x)
                    no_zip.abrir().close()  # zip ausente ou alterado desde a importação: registrado, não copiado
                except OSError as e:
                    lista.append(
                        {**base, "situacao": f"arquivo não localizado ({e})", "arquivo": None, "sha256_copia": None}
                    )
                    continue
                nome = f"{a['id']}_{x['seq']}_{(x['sha256'] or 'semhash')[:8].lower()}{Path(x['nome'] or '').suffix}"
                lista.append(
                    {**base, **_copiar_do_zip(no_zip, pasta / nome, x["sha256"]), "arquivo": f"arquivos/{nome}"}
                )
                continue
            if origem is None or not origem.is_file():
                lista.append(
                    {
                        **base,
                        "situacao": "arquivo não está na extração"
                        if not x["arquivo_local"]
                        else "arquivo não localizado",
                        "arquivo": None,
                        "sha256_copia": None,
                    }
                )
                continue
            ext = origem.suffix or Path(x["nome"] or "").suffix
            nome = f"{a['id']}_{x['seq']}_{(x['sha256'] or 'semhash')[:8].lower()}{ext}"
            lista.append({**base, **_copiar(origem, pasta / nome, x["sha256"]), "arquivo": f"arquivos/{nome}"})
        for x in a.get("anexos") or []:  # quadros que a IA analisou no vídeo (derivados, com o próprio hash)
            for q in x.get("quadros") or []:
                base = {"seq": x["seq"], "quadro": q["tempo"], "nome": f"quadro em {mmss(q['tempo'])}"}
                if not q["caminho"]:
                    lista.append({**base, "situacao": "quadro não localizado", "arquivo": None, "sha256_copia": None})
                    continue
                nome = f"{a['id']}_{x['seq']}_quadro_{int(q['tempo'] * 100):07d}_{q['sha256'][:8]}.jpg"
                lista.append(
                    {**base, **_copiar(Path(q["caminho"]), pasta / nome, q["sha256"]), "arquivo": f"arquivos/{nome}"}
                )
        if lista:
            out[a["id"]] = lista
    if progresso:
        progresso(len(d.audios), len(d.audios))
    return out


def copias_do_item(copias: dict, item_id: int) -> list[dict]:
    """Cópias de um item como lista (no IPED há no máximo uma)."""
    c = copias.get(item_id)
    return [] if c is None else (c if isinstance(c, list) else [c])
