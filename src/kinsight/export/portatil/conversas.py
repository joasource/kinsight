"""A passada pelas conversas do pacote."""

from __future__ import annotations

import dataclasses
import sqlite3
from collections.abc import Callable
from pathlib import Path

from kinsight.export.leitor import conversa
from kinsight.export.leitor import midia_pacote as mp
from kinsight.export.leitor import recorte as rc
from kinsight.export.leitor.compartilhado import instantaneo
from kinsight.export.leitor.pacote import _copiar_midias, _marcas_da_conversa
from kinsight.export.leitor.recorte import Recorte

from . import explorador as modulo_explorador
from . import mascaras
from .busca import Indice, IndiceItens
from .escrita import Escritor

BLOCO_ITENS = 5000  # itens por arquivo de dados dentro de uma conversa
_SEM_LISTA = (
    "itens",
    "fatos",
    "dossie",
    "memoria",
    "notas",
    "perguntas",
    "membros",
    "privadas",
    "fotos",
    "fotos_data",
    "zips_google",
)
_ROTULO = {"audio": "🎤 ", "imagem": "📷 ", "video": "🎥 ", "documento": "📄 ", "ligacao": "📞 "}


def _previa_item(it: dict) -> str:
    texto = " ".join((it.get("texto") or it.get("transcricao") or "").split())
    return (_ROTULO.get(it.get("tipo") or "", "") + (texto or ""))[:160]


def _linha_lista(c: dict, com_marcadores: bool = False) -> dict:
    """Linha da lista de conversas; ``marcas`` (chip "Com marcador…") só com a camada Marcadores, do que o recorte
    levou."""
    linha = {k: v for k, v in c.items() if k not in _SEM_LISTA}
    linha |= {"fatos": len(c["fatos"]), "dossie": bool(c["dossie"])}
    return linha | ({"marcas": _marcas_da_conversa(c)} if com_marcadores else {})


def _escrever_conversa(esc: Escritor, c: dict) -> int:
    """``dados/conversas/<id>.js`` (tudo menos os itens) e ``<id>-<n>.js`` (os itens, em blocos); devolve os blocos."""
    k = str(c["id"])
    itens = c["itens"]
    blocos = [itens[i : i + BLOCO_ITENS] for i in range(0, len(itens), BLOCO_ITENS)] or [[]]
    esc.dado(
        f"dados/conversas/{k}.js",
        f'(window.LEITOR_FRAG=window.LEITOR_FRAG||{{c:{{}},b:{{}},i:{{}}}}).c["{k}"]',
        {**{x: v for x, v in c.items() if x != "itens"}, "blocos": len(blocos)},
    )
    for n, bloco in enumerate(blocos):
        esc.dado(
            f"dados/conversas/{k}-{n}.js",
            f'(window.LEITOR_FRAG=window.LEITOR_FRAG||{{c:{{}},b:{{}},i:{{}}}}).b["{k}-{n}"]',
            bloco,
        )
    return len(blocos)


def _faixa(
    progresso: Callable[[int, int], None] | None, total: int, ini: int, fim: int
) -> Callable[[int, int], None] | None:
    """O progresso de uma parte do trabalho, encaixado em ``[ini, fim]`` do total da etapa."""
    if progresso is None:
        return None
    return lambda feito, de: progresso(ini + (fim - ini) * feito // max(de, 1), total)


@dataclasses.dataclass
class Passada:
    """O que a passada pelas conversas deixa para os módulos e o manifesto."""

    copias: object
    fotos_usadas: object
    videos_fora: object
    indice_itens: object
    indice_hashes: object
    tabela_itens: object
    ids_itens: object
    lista: object
    nomes_conversa: object
    itens_email: object
    anexos_email: object
    marcados: object
    so_marcadores: object
    marcadores_email: object
    omitidas: object
    fatos_fora: object
    itens_n: object
    analisados: object
    fatos_n: object
    dossies: object
    blocos_n: object
    n_so_miniatura: object
    n_fora_tipo: object
    fatias: object


def escrever_conversas(
    conn: sqlite3.Connection,
    esc: Escritor,
    pasta: Path,
    *,
    mods: list,
    r: Recorte,
    r_email: Recorte,
    sel: dict,
    alvos: list[int],
    conv_email: set[int],
    conv_acervo: set[int],
    modo: str,
    tipos,
    emails_anexos: bool,
    com_leitor: bool,
    etapa: Callable[[str, int | None], None],
    progresso: Callable[[int, int], None] | None,
) -> Passada:
    """Grava uma conversa de cada vez (mídias, blocos e índices) e o índice de busca do leitor."""
    copias: dict[str, dict] = {}
    fotos_usadas: dict[int, str | None] = {}
    videos_fora: set[int] = set()
    indice = Indice()
    indice_itens = IndiceItens() if any(m.chave == "explorador" for m in mods) else None
    indice_hashes = mascaras.IndiceHashes() if indice_itens else None  # filtro por SHA-256/MD5 (só com a camada hashes)
    ids_itens: list[int] = []  # todos os itens que ficaram no pacote (o Painel é recalculado sobre eles)
    lista: list[dict] = []
    nomes_conversa: dict[int, str] = {}  # inclui as de e-mail (que não vão para a lista do leitor)
    itens_email: set[int] = set()
    anexos_email: dict[int, str] = {}  # anexo de e-mail → cópia no pacote
    marcados: dict[int, dict] = {}
    so_marcadores: dict[str, dict] = {}  # só o necessário para os marcadores do cabeçalho (id, ts, marcadores)
    # marcador → ids dos e-mails que o têm: o cabeçalho (so_marcadores) não conta e-mail, mas quem adota um marcador do
    # analista no navegador precisa de todos os itens dele (os mesmos que a Análise copia)
    marcadores_email: dict[str, list[int]] = {}
    omitidas = fatos_fora = itens_n = analisados = fatos_n = dossies = blocos_n = 0
    n_so_miniatura = n_fora_tipo = 0  # anexos que ficaram só com a miniatura / fora por o tipo estar desmarcado
    tabela_itens = modulo_explorador.Tabela() if any(m.chave == "explorador" for m in mods) else None
    # O progresso conta itens, não conversas: uma só pode ter a maior parte do caso, e a barra ficava horas parada
    # (e o Cancelar sem resposta) até ela terminar.
    pesos = [max(1, len(sel[cid])) for cid in alvos]
    total, fim = sum(pesos), 0
    etapa("Gravando as conversas (itens)", total)
    with instantaneo(conn):  # as tabelas do caso inteiro são lidas uma vez, não a cada conversa
        if tabela_itens:
            tabela_itens.extras = {
                r[0]: (r[1], r[2]) for r in conn.execute("SELECT id, origem, duplicata_de FROM audios")
            }
        for cid, peso in zip(alvos, pesos, strict=True):
            base, fim = fim, fim + peso
            if progresso:
                progresso(base, total)
            eh_email = cid in conv_email
            copia = emails_anexos if eh_email else modo != mp.NENHUMA
            meio = base + peso // 2 if copia else fim
            eh_acervo = cid in conv_acervo  # como o e-mail, fora da lista do leitor; a mídia segue o modo escolhido
            fora_da_lista = eh_email or eh_acervo
            c, ff = rc.aplicar(
                conversa(conn, cid, manter=set(sel[cid]), progresso=_faixa(progresso, total, base, meio)),
                sel[cid],
                r_email if eh_email else r,
            )
            fatos_fora += ff
            omitidas += c["omitidos"]
            nomes_conversa[cid] = c["nome"]
            if eh_email and emails_anexos:  # opção própria: não depende do modo nem dos tipos de mídia
                _copiar_midias(
                    conn,
                    pasta,
                    {str(cid): c},
                    r_email,
                    lambda *_: None,
                    _faixa(progresso, total, meio, fim),
                    copias=copias,
                    fotos_usadas=fotos_usadas,
                    videos_fora=videos_fora,
                    inertes=True,
                )
                anexos_email.update(
                    {x["id"]: x["arquivo"] for it in c["itens"] for x in it.get("anexos", []) if x.get("arquivo")}
                )
            elif modo != mp.NENHUMA and not eh_email:
                _copiar_midias(
                    conn,
                    pasta,
                    {str(cid): c},
                    r,
                    lambda *_: None,
                    _faixa(progresso, total, meio, fim),
                    copias=copias,
                    fotos_usadas=fotos_usadas,
                    videos_fora=videos_fora,
                    modo=modo,
                    tipos=tipos,
                )
            c["fotos"] = {k: v for k, v in c["fotos"].items() if fotos_usadas.get(v)}
            if not fotos_usadas.get(c.get("foto")):
                c["foto"] = None
            if fora_da_lista:
                if eh_email:
                    itens_email.update(it["id"] for it in c["itens"])
                if indice_itens:  # a Análise abre o item (blocos, origem, hashes) pelos arquivos da conversa
                    blocos_n += _escrever_conversa(esc, c)
            else:
                blocos_n += _escrever_conversa(esc, c)
                indice.conversa(cid, c["itens"])
            if indice_itens:
                indice_itens.conversa(c["itens"])
            if indice_hashes:
                indice_hashes.conversa(c["itens"])
            if tabela_itens:
                tabela_itens.conversa(c)
            ids_itens.extend(it["id"] for it in c["itens"])
            if not fora_da_lista:
                lista.append(_linha_lista(c, r.tem("marcadores")))
            itens_n += 0 if fora_da_lista else len(c["itens"])
            for it in c["itens"]:
                n_fora_tipo += it.get("fora") == "tipo"
                for x in it.get("anexos", []):
                    n_so_miniatura += bool(x.get("so_miniatura"))
                    n_fora_tipo += x.get("fora") == "tipo"
            analisados += sum(1 for it in c["itens"] if "ia" in it)
            fatos_n += len(c["fatos"])
            dossies += bool(c["dossie"])
            if r.tem("marcadores"):
                for it in c["itens"]:
                    if fora_da_lista:
                        for nome in it.get("marcadores") or []:
                            marcadores_email.setdefault(nome, []).append(it["id"])
                    if it.get("marcadores") and not fora_da_lista:
                        marcados[it["id"]] = {
                            "conv": cid,
                            "nome": c["nome"],
                            "ts": it.get("ts"),
                            "previa": _previa_item(it),
                        }
                so_marcadores[str(cid)] = {
                    "itens": [
                        {"id": it["id"], "ts": it.get("ts"), "marcadores": it["marcadores"]}
                        for it in c["itens"]
                        if it.get("marcadores")
                    ]
                }
            del c
    lista.sort(key=lambda c: (-c.get("altas", 0), -c.get("medias", 0), -c.get("analisados", 0)))

    etapa("Gravando o índice de busca", None)
    fatias = indice.saida() if com_leitor else {}  # a busca por texto é do leitor de conversas
    for pre, termos in fatias.items():
        esc.dado(
            f"dados/busca/{pre}.js",
            f'(window.LEITOR_FRAG=window.LEITOR_FRAG||{{c:{{}},b:{{}},i:{{}}}}).i["{pre}"]',
            termos,
        )
    return Passada(
        copias=copias,
        fotos_usadas=fotos_usadas,
        videos_fora=videos_fora,
        indice_itens=indice_itens,
        indice_hashes=indice_hashes,
        tabela_itens=tabela_itens,
        ids_itens=ids_itens,
        lista=lista,
        nomes_conversa=nomes_conversa,
        itens_email=itens_email,
        anexos_email=anexos_email,
        marcados=marcados,
        so_marcadores=so_marcadores,
        marcadores_email={n: sorted(set(v)) for n, v in sorted(marcadores_email.items())},
        omitidas=omitidas,
        fatos_fora=fatos_fora,
        itens_n=itens_n,
        analisados=analisados,
        fatos_n=fatos_n,
        dossies=dossies,
        blocos_n=blocos_n,
        n_so_miniatura=n_so_miniatura,
        n_fora_tipo=n_fora_tipo,
        fatias=fatias,
    )
