"""Mescla de vozes (vetor por áudio) e rostos (arquivos examinados, vetores e recortes), sempre sem os grupos."""

from __future__ import annotations

import base64
import hashlib
import zipfile

from kinsight.db import now_iso
from kinsight.resultados.base import _NOME_RECORTE, MAX_EXEMPLOS, _colunas, _contando
from kinsight.resultados.mapas import _Mapas


def _mesclar_vozes(conn, linhas, mapas: _Mapas, st: dict, exemplos: list, progresso, _ctx=None) -> set[int]:
    """Só o vetor por áudio; ``vozes``/``voz_audios`` ficam para o agrupamento do destino."""
    for d in _contando(linhas, progresso):
        st["lidos"] += 1
        aid = mapas.item(d["fonte"], d["item"])
        if aid is None:
            st["sem_correspondencia"] += 1
            continue
        atual = conn.execute("SELECT modelo, situacao FROM voz_vetores WHERE audio_id = ?", (aid,)).fetchone()
        if atual is not None:
            if (atual[0], atual[1]) == (d["modelo"], d["situacao"]):
                st["iguais"] += 1
            else:
                st["conflitos"] += 1
                if len(exemplos) < MAX_EXEMPLOS:
                    exemplos.append({"dominio": "vozes", "item": aid})
            continue
        conn.execute(
            "INSERT INTO voz_vetores(audio_id, modelo, vetor, fala_s, situacao, criado_em) VALUES (?,?,?,?,?,?)",
            (
                aid,
                d["modelo"],
                base64.b64decode(d["vetor"]) if d.get("vetor") else None,
                d.get("fala_s"),
                d["situacao"],
                d.get("criado_em") or now_iso(),
            ),
        )
        st["novos"] += 1
    return set()


def _mesclar_rostos(conn, linhas, mapas: _Mapas, st: dict, exemplos: list, progresso, ctx) -> set[int]:
    """Um arquivo examinado (SHA-256 + motor) com seus rostos. O arquivo é do conteúdo, não do item: só entra se ao
    menos uma origem (anexo ou foto de perfil) existe aqui e confere; as origens que existem são ligadas. Quem já tem o
    mesmo (sha256, motor) mantém o seu (conflito se o número de rostos difere)."""
    from kinsight.midia import pasta_do_caso
    from kinsight.rostos.deteccao import PASTA_ROSTOS

    pasta = pasta_do_caso(conn)
    base = (pasta / PASTA_ROSTOS).resolve()
    fotos = {
        (r[0], r[1], r[2]): r[3]
        for r in conn.execute(
            "SELECT f.sha256, p.app, p.chave, p.id FROM fotos_perfil p JOIN fontes f ON f.id = p.fonte_id "
            "WHERE f.sha256 IS NOT NULL"
        )
    }
    cols_a = set(_colunas(conn, "rosto_arquivos", ("id",)))
    cols_r = set(_colunas(conn, "rostos", ("id", "arquivo_id", "marca", "marcado_por", "marcado_em")))
    zf = zipfile.ZipFile(ctx["arquivo"])

    def copiar(rel: str | None, sha: str | None) -> tuple[str | None, str | None]:
        """Grava o recorte/quadro na pasta do caso se ainda não existe; sem o arquivo no pacote ou fora de
        midia/rostos, o rosto chega sem ele."""
        if not rel or not sha:
            return None, None
        dest = (pasta / rel).resolve()
        if not dest.is_relative_to(base):
            return None, None
        if dest.is_file():
            # O caminho não leva o motor (midia/rostos/<sha do arquivo>/r_NNN.jpg): o que já está no disco pode ser o
            # recorte de outro motor, ou o mesmo recorte com outros bytes. Só vale se o SHA-256 confere; senão o rosto
            # chega sem ele e o arquivo daqui não é tocado.
            return (rel, sha) if hashlib.sha256(dest.read_bytes()).hexdigest() == sha.lower() else (None, None)
        try:
            dado = zf.read(_NOME_RECORTE + sha)
        except KeyError:
            return None, None
        if hashlib.sha256(dado).hexdigest() != sha.lower():
            return None, None
        if ctx["gravar"]:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(dado)
        return rel, sha

    with zf:
        for d in _contando(linhas, progresso):
            st["lidos"] += 1
            ligacoes: list[tuple[str, int]] = []
            diferente = False
            for o in d.get("origens") or []:
                ax = mapas.anexo(o["fonte"], o["item"], o["seq"])
                if ax is None:
                    continue
                if ax[1] and o.get("anexo_sha256") and ax[1].lower() != o["anexo_sha256"].lower():
                    diferente = True
                    continue
                ligacoes.append(("anexo_id", ax[0]))
            for f in d.get("fotos") or []:
                fid = fotos.get((f["fonte"], f["app"], f["chave"]))
                if fid is not None:
                    ligacoes.append(("foto_id", fid))
            if not ligacoes:
                st["arquivo_diferente" if diferente else "sem_correspondencia"] += 1
                continue
            atual = conn.execute(
                "SELECT id, n_rostos FROM rosto_arquivos WHERE sha256 = ? AND motor = ?", (d["sha256"], d["motor"])
            ).fetchone()
            if atual is not None:
                if atual[1] == d["n_rostos"]:
                    st["iguais"] += 1
                else:
                    st["conflitos"] += 1
                    if len(exemplos) < MAX_EXEMPLOS:
                        exemplos.append({"dominio": "rostos", "sha256": d["sha256"], "motor": d["motor"]})
                arquivo_id = atual[0]
            else:
                reg = {c: d.get(c) for c in cols_a if c in d}
                cur = conn.execute(
                    f"INSERT INTO rosto_arquivos({','.join(reg)}) VALUES ({','.join('?' * len(reg))})",
                    list(reg.values()),
                )
                arquivo_id = cur.lastrowid
                for r in d.get("rostos") or []:
                    reg = {c: r.get(c) for c in cols_r if c in r}
                    reg["vetor"] = base64.b64decode(r["vetor"])
                    reg["recorte"], reg["recorte_sha256"] = copiar(r.get("recorte"), r.get("recorte_sha256"))
                    reg["quadro"], reg["quadro_sha256"] = copiar(r.get("quadro"), r.get("quadro_sha256"))
                    reg["arquivo_id"] = arquivo_id
                    conn.execute(
                        f"INSERT INTO rostos({','.join(reg)}) VALUES ({','.join('?' * len(reg))})", list(reg.values())
                    )
                st["novos"] += 1
            for col, v in ligacoes:
                conn.execute(f"INSERT OR IGNORE INTO rosto_origens(arquivo_id, {col}) VALUES (?, ?)", (arquivo_id, v))
    return set()
