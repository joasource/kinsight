"""Caminhos gravados no banco do caso: diagnóstico e conserto.

O banco guarda caminhos absolutos (mídias, áudios, fotos de perfil, o UFDR de cada fonte, os zips da Apple). Um
``caso.db`` levado de outro computador (ou de um HD que mudou de ponto de montagem) aponta para pastas que não existem
aqui; as tarefas de mídia então "concluíam" em 1 s sem tocar em nada. Este módulo mostra o que está gravado, o que abre
neste computador e monta/aplica as trocas de prefixo (``pacote_caso.rebasear``), sempre com prévia antes de gravar.
"""

from __future__ import annotations

import os
import re
import sqlite3
from pathlib import Path

from kinsight.export.pacote_caso import PASTAS, _tabelas, ajustar_pasta, pasta_registrada, rebasear

# Quantos caminhos de cada raiz são abertos para dizer se "abre aqui" (espaçados, determinísticos): conferir dezenas
# de milhares de arquivos num disco de rede levaria minutos.
AMOSTRA = 200
# Fração de anexos sem arquivo a partir da qual as tarefas de mídia avisam (ver ``aviso_sem_arquivo``).
LIMIAR_AVISO = 0.2

_RAIZ_MIDIA = re.compile(r"^(.*?)/(?:midia|audios|fotos_perfil)/")


def raiz_do_caminho(caminho: str) -> str:
    """Raiz de um caminho gravado: o que vem antes de ``/midia/`` (pasta do caso) ou, sem isso, os 4 primeiros
    segmentos (ex.: ``/media/analista/DiscoA/kinsight``). É só um agrupamento para mostrar e propor a troca."""
    m = _RAIZ_MIDIA.match(caminho)
    if m:
        return m.group(1)
    partes = caminho.split("/")
    return "/".join(partes[:5]) if len(partes) > 5 else os.path.dirname(caminho)


def _espacado(itens: list[str], n: int) -> list[str]:
    if len(itens) <= n:
        return itens
    passo = len(itens) / n
    return [itens[int(i * passo)] for i in range(n)]


def _raizes(conn: sqlite3.Connection) -> dict[tuple[str, str], dict[str, list[str]]]:
    """(tabela, coluna) → raiz → caminhos (todos, para contar; a amostra sai depois)."""
    tabs = _tabelas(conn)
    out: dict[tuple[str, str], dict[str, list[str]]] = {}
    for t, c in PASTAS:
        if t not in tabs or c in ("caminho", "zip_caminho", "pasta_audios"):
            continue
        grupo: dict[str, list[str]] = {}
        for (p,) in conn.execute(f"SELECT {c} FROM {t} WHERE {c} IS NOT NULL AND {c} != ''"):
            grupo.setdefault(raiz_do_caminho(p), []).append(p)
        if grupo:
            out[(t, c)] = grupo
    return out


def diagnostico(conn: sqlite3.Connection, pasta_caso: Path, *, amostra: int = AMOSTRA) -> dict:
    """O que o banco guarda e o que abre aqui: pasta do caso, raízes das mídias (com amostra), fontes e zips."""
    pasta_caso = Path(pasta_caso).resolve()
    registrada = pasta_registrada(conn)
    raizes = []
    for (t, c), grupo in sorted(_raizes(conn).items()):
        for raiz, caminhos in sorted(grupo.items()):
            am = _espacado(sorted(caminhos), amostra)
            raizes.append(
                {
                    "tabela": t,
                    "coluna": c,
                    "raiz": raiz,
                    "arquivos": len(caminhos),
                    "raiz_existe": os.path.isdir(raiz),
                    "amostra": len(am),
                    "amostra_abre": sum(os.path.isfile(p) for p in am),
                }
            )
    fontes = []
    if "fontes" in _tabelas(conn):
        for r in conn.execute("SELECT id, rotulo, caminho, tamanho, pasta_audios FROM fontes ORDER BY id"):
            fontes.append(
                {
                    "id": r["id"],
                    "rotulo": r["rotulo"],
                    "caminho": r["caminho"],
                    "existe": bool(r["caminho"]) and os.path.exists(r["caminho"]),
                    "pasta_audios": r["pasta_audios"],
                    "pasta_audios_existe": bool(r["pasta_audios"]) and os.path.isdir(r["pasta_audios"]),
                }
            )
    zips = []
    if "fonte_arquivos" in _tabelas(conn):
        for r in conn.execute(
            # zip de dentro de zip (Google) tem o caminho do externo: só o externo se procura
            "SELECT fonte_id, zip_nome, zip_caminho, tamanho FROM fonte_arquivos "
            "WHERE contentor_pai_id IS NULL ORDER BY id"
        ):
            zips.append(
                {
                    "fonte_id": r["fonte_id"],
                    "nome": r["zip_nome"],
                    "caminho": r["zip_caminho"],
                    "existe": bool(r["zip_caminho"]) and os.path.isfile(r["zip_caminho"]),
                }
            )
    return {
        "pasta_caso": {
            "registrada": registrada,
            "atual": str(pasta_caso),
            "mudou": bool(registrada) and registrada != str(pasta_caso),
        },
        "raizes": raizes,
        "fontes": fontes,
        "zips": zips,
    }


def _procurar_por_nome(pasta: Path, nomes_tamanhos: dict[str, int | None]) -> dict[str, str]:
    """Nome do arquivo → caminho achado em ``pasta`` (e subpastas); nome igual com tamanho diferente é outro
    arquivo. Percorre a árvore uma vez (ordenada: o resultado não depende da ordem do disco)."""
    achados: dict[str, str] = {}
    for dono, dirs, arquivos in os.walk(pasta):
        dirs.sort()
        for n in sorted(arquivos):
            if n in nomes_tamanhos and n not in achados:
                p = os.path.join(dono, n)
                tam = nomes_tamanhos[n]
                if tam is None or os.path.getsize(p) == tam:
                    achados[n] = p
        if len(achados) == len(nomes_tamanhos):
            break
    return achados


def plano(
    conn: sqlite3.Connection,
    pasta_caso: Path,
    *,
    pasta_origens: str | Path | None = None,
    antigo: str | None = None,
    novo: str | None = None,
) -> dict:
    """O que seria trocado, sem gravar. ``prefixos``: pasta antiga → nova (a pasta do caso entra sozinha quando o
    banco foi gravado em outra pasta); ``exatos``: arquivo antigo → novo (UFDR e zips achados em ``pasta_origens`` por
    nome e tamanho). ``abririam``: da amostra de cada raiz, quantos arquivos passariam a abrir."""
    pasta_caso = Path(pasta_caso).resolve()
    registrada = pasta_registrada(conn)
    prefixos: list[tuple[str, str, str]] = []
    if registrada and registrada != str(pasta_caso):
        prefixos.append((registrada, str(pasta_caso), "pasta do caso"))
    if antigo and novo:
        a, n = antigo.rstrip("/"), novo.rstrip("/")
        if a and a != n and all(a != p[0] for p in prefixos):
            prefixos.append((a, n, "troca informada"))
    d = diagnostico(conn, pasta_caso)
    exatos: dict[str, str] = {}
    if pasta_origens:
        base = Path(pasta_origens)
        ufdr = {
            Path(f["caminho"]).name: None
            for f in d["fontes"]
            if f["caminho"] and not f["existe"] and not _coberto(f["caminho"], prefixos)
        }
        tam_fonte = {
            Path(r["caminho"]).name: r["tamanho"]
            for r in conn.execute("SELECT caminho, tamanho FROM fontes")
            if r["caminho"]
        }
        pedidos = {n: tam_fonte.get(n) for n in ufdr}
        achados = _procurar_por_nome(base, pedidos) if pedidos else {}
        for f in d["fontes"]:
            n = Path(f["caminho"] or "").name
            if n in achados:
                exatos[f["caminho"]] = achados[n]
        zs = [z for z in d["zips"] if z["caminho"] and not z["existe"] and not _coberto(z["caminho"], prefixos)]
        if zs:
            tam = {r["zip_nome"]: r["tamanho"] for r in conn.execute("SELECT zip_nome, tamanho FROM fonte_arquivos")}
            ach = _procurar_por_nome(base, {z["nome"]: tam.get(z["nome"]) for z in zs})
            for z in zs:
                if z["nome"] in ach:
                    exatos[z["caminho"]] = ach[z["nome"]]
    abririam = 0
    amostrados = 0
    for r in d["raizes"]:
        troca = next((p for p in prefixos if r["raiz"] == p[0] or r["raiz"].startswith(p[0] + "/")), None)
        if not troca:
            continue
        caminhos = _espacado(
            sorted(
                p
                for (p,) in conn.execute(
                    f"SELECT {r['coluna']} FROM {r['tabela']} WHERE substr({r['coluna']}, 1, ?) = ?",
                    (len(troca[0]), troca[0]),
                )
            ),
            AMOSTRA,
        )
        amostrados += len(caminhos)
        abririam += sum(os.path.isfile(troca[1] + p[len(troca[0]) :]) for p in caminhos)
    return {
        "prefixos": [{"antigo": a, "novo": n, "motivo": m} for a, n, m in prefixos],
        "exatos": [{"antigo": a, "novo": n} for a, n in sorted(exatos.items())],
        "amostrados": amostrados,
        "abririam": abririam,
        "diagnostico": d,
    }


def _coberto(caminho: str, prefixos: list[tuple[str, str, str]]) -> bool:
    return any(caminho == a or caminho.startswith(a + "/") for a, _n, _m in prefixos)


def aplicar(conn: sqlite3.Connection, pasta_caso: Path, p: dict) -> int:
    """Grava as trocas de ``plano``. Faz commit; quem chama já gravou a cópia de segurança."""
    n = rebasear(conn, [(x["antigo"], x["novo"]) for x in p["prefixos"]], {x["antigo"]: x["novo"] for x in p["exatos"]})
    conn.commit()
    # grava também em fontes.caminho / fonte_arquivos.zip_caminho os caminhos exatos (rebasear só cobre ARQUIVOS)
    for x in p["exatos"]:
        n += conn.execute("UPDATE fontes SET caminho = ? WHERE caminho = ?", (x["novo"], x["antigo"])).rowcount
        if "fonte_arquivos" in _tabelas(conn):
            n += conn.execute(
                "UPDATE fonte_arquivos SET zip_caminho = ? WHERE zip_caminho = ?", (x["novo"], x["antigo"])
            ).rowcount
    conn.commit()
    ajustar_pasta(conn, Path(pasta_caso))  # grava pasta_caso; os prefixos já foram trocados acima
    return n


def avisar_origens(anexos: list, o_que: str = "anexos", *, amostra: int = AMOSTRA) -> str | None:
    """Confere, numa amostra espaçada dos ``anexos`` (dicionários com ``origem``), quantos abrem aqui e devolve o
    aviso das tarefas de mídia (``None`` se está tudo certo). Estima o total pela fração da amostra."""
    if not anexos:
        return None
    idx = [anexos[int(i * len(anexos) / amostra)] for i in range(amostra)] if len(anexos) > amostra else list(anexos)
    abrem = sum(1 for a in idx if a["origem"] and a["origem"].disponivel())
    return aviso_sem_arquivo(len(anexos), round(len(anexos) * abrem / len(idx)), o_que)


def aviso_sem_arquivo(total: int, abrem: int, o_que: str) -> str | None:
    """Texto de aviso quando boa parte dos anexos a processar não abre neste computador (disco desmontado, banco
    levado de outro PC); ``None`` se está tudo dentro do esperado."""
    if total <= 0:
        return None
    faltam = total - abrem
    if faltam / total < LIMIAR_AVISO:
        return None
    return (
        f"{faltam} de {total} {o_que} não têm arquivo acessível neste computador. O disco está montado? Se o caso veio "
        "de outro computador, use Reapontar caminhos (kinsight caso caminhos)."
    )


__all__ = ["aplicar", "avisar_origens", "aviso_sem_arquivo", "diagnostico", "plano", "raiz_do_caminho"]
