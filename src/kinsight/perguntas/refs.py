"""Pergunte à IA: refs da resposta → itens, parciais da varredura e conferência das datas."""

from __future__ import annotations

import re

from .base import MAX_PARAGRAFOS, MAX_TEXTO_PARAGRAFO, Material, _limpo
from .prompts import _ROTULO_DIVERGENCIA


def _parcial(n: int, periodo: str, d: dict, validas: set[int]) -> tuple[str | None, int]:
    """Resposta de um lote (ou de uma etapa da junção) como texto para a junção, e quantas refs saíram.

    Ficam só as refs de ``validas`` (as do lote) e só os parágrafos apoiados nelas: o que um lote diz sem item
    (em geral "não há menção a X") não pode desmentir na junção o que outro lote achou. ``None`` se nada sobra."""
    linhas, fora = [f"## Parte {n} ({periodo})"], 0
    for p in d.get("paragrafos") or []:
        if not isinstance(p, dict) or not (
            texto := _limpo(_RE_REF.sub("", str(p.get("texto") or "")), MAX_TEXTO_PARAGRAFO)
        ):
            continue
        refs = [x for x in p.get("refs") or [] if isinstance(x, int) and not isinstance(x, bool)]
        ok = list(dict.fromkeys(x for x in refs if x in validas))
        fora += len(refs) - len([x for x in refs if x in validas])
        if not ok:
            continue
        if p.get("divergencia") is True:
            texto = f"[{_ROTULO_DIVERGENCIA}] {texto}"
        linhas.append(f"- {texto} ({', '.join(f'ref {x}' for x in ok)})")
    return ("\n".join(linhas) if len(linhas) > 1 else None), fora


def _refs_do_texto(texto: str) -> set[int]:
    return {int(x) for x in re.findall(r"\bref (\d+)", texto)}


_RE_REF = re.compile(r"\s*[\[(]?\brefs?\s+(\d+(?:\s*(?:,|e)\s*(?:ref\s+)?\d+)*)[\])]?", re.IGNORECASE)


# o modelo às vezes escreve o campo no texto ("divergencia: true; ...") ou o rótulo do parcial
_RE_MARCA_DIVERGENCIA = re.compile(
    r'^\s*(?:\[diverg[êe]ncia entre partes da conversa\]|"?diverg[êe]ncia"?\s*:\s*(?:true|sim)\b\s*[;:,.-]?'
    r"|diverg[êe]ncia entre partes da conversa\s*:)\s*",
    re.IGNORECASE,
)


def validar(dados: dict, m: Material, permitidas: set[int] | None = None) -> tuple[dict, int]:
    """Refs da resposta → números dos itens (as inexistentes saem e são contadas); "[ref N]" escrito no texto vira
    "(#item)"; parágrafo sem item de apoio fica marcado ``sem_fonte``. Na junção, ``permitidas`` são as refs que
    vieram nos parciais (as outras saem) e o parágrafo de divergência entre partes fica marcado ``divergencia``; o
    parágrafo comum cujos itens já estão todos numa divergência sai (repetiria só uma das versões como fato)."""
    por_ref = {n: i for i, n in m.refs().items() if permitidas is None or n in permitidas}
    invalidas = 0
    out = []
    for p in (dados.get("paragrafos") or [])[:MAX_PARAGRAFOS]:
        if not isinstance(p, dict):
            continue

        def troca(mt: re.Match) -> str:
            nums = [f"#{por_ref[int(n)]}" for n in re.findall(r"\d+", mt.group(1)) if int(n) in por_ref]
            return f" ({', '.join(nums)})" if nums else ""

        texto = _limpo(_RE_REF.sub(troca, str(p.get("texto") or "")), MAX_TEXTO_PARAGRAFO)
        texto = texto.replace(" ,", ",").replace(" .", ".")
        if (sem_marca := _RE_MARCA_DIVERGENCIA.sub("", texto)) != texto:
            texto = sem_marca[:1].upper() + sem_marca[1:]
        if not texto:
            continue
        refs = [x for x in p.get("refs") or [] if isinstance(x, int) and not isinstance(x, bool)]
        ok = list(dict.fromkeys(por_ref[x] for x in refs if x in por_ref))
        invalidas += sum(x not in por_ref for x in refs)
        item: dict = {"texto": texto, "itens": ok}
        if not ok:
            item["sem_fonte"] = True
        if permitidas is not None and p.get("divergencia") is True:
            item["divergencia"] = True
        out.append(item)
    if em_divergencia := {i for x in out if x.get("divergencia") for i in x["itens"]}:
        out = [x for x in out if x.get("divergencia") or not x["itens"] or not set(x["itens"]) <= em_divergencia]
    encontrou = bool(dados.get("encontrou")) and bool(out)
    return {"encontrou": encontrou, "paragrafos": out}, invalidas


# ─── Conferência das datas ───────────────────────────────────────────────────

_MESES = {
    m: n
    for n, nomes in enumerate(
        (
            ("janeiro", "jan"),
            ("fevereiro", "fev"),
            ("março", "marco", "mar"),
            ("abril", "abr"),
            ("maio", "mai"),
            ("junho", "jun"),
            ("julho", "jul"),
            ("agosto", "ago"),
            ("setembro", "set"),
            ("outubro", "out"),
            ("novembro", "nov"),
            ("dezembro", "dez"),
        ),
        1,
    )
    for m in nomes
}
_RE_DATA_NUM = re.compile(r"(?<![\d/.,-])(\d{1,2})/(\d{1,2})(?:/(\d{4}|\d{2}))?(?![\d/]|[.,]\d)")
_RE_DATA_ISO = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")
_RE_DATA_EXT = re.compile(
    r"\b(\d{1,2})(?:º|°|o)?\s+de\s+(" + "|".join(sorted(_MESES, key=len, reverse=True)) + r")\.?(?:\s+de\s+(\d{4}))?\b",
    re.IGNORECASE,
)

Data = tuple[int, int, int | None]  # dia, mês, ano (None: não escrito)
_RE_DIA_SO = re.compile(r"\bdia\s+(\d{1,2})(?:º|°)?(?![\d/])", re.IGNORECASE)


def datas_no_texto(texto: str) -> list[tuple[str, Data]]:
    """Datas escritas no texto (``03/05/2026``, ``03/05``, ``2026-05-03``, ``3 de maio de 2026``) como
    ``(como está escrita, (dia, mês, ano))``; o que não é dia/mês válido (frações, placares) fica de fora."""
    achadas: list[tuple[int, str, Data]] = []
    for mt in _RE_DATA_NUM.finditer(texto):
        ano = mt.group(3)
        a = None if ano is None else int(ano) + (2000 if len(ano) == 2 else 0)
        achadas.append((mt.start(), mt.group(0), (int(mt.group(1)), int(mt.group(2)), a)))
    for mt in _RE_DATA_ISO.finditer(texto):
        achadas.append((mt.start(), mt.group(0), (int(mt.group(3)), int(mt.group(2)), int(mt.group(1)))))
    for mt in _RE_DATA_EXT.finditer(texto):
        a = int(mt.group(3)) if mt.group(3) else None
        achadas.append((mt.start(), mt.group(0), (int(mt.group(1)), _MESES[mt.group(2).lower()], a)))
    return [(txt, d) for _, txt, d in sorted(achadas) if 1 <= d[0] <= 31 and 1 <= d[1] <= 12]


def _bate(d: Data, conhecidas: set[Data]) -> bool:
    return any(d[:2] == k[:2] and (d[2] is None or k[2] is None or d[2] == k[2]) for k in conhecidas)


def _br(d: Data) -> str:
    return f"{d[0]:02d}/{d[1]:02d}" + (f"/{d[2]}" if d[2] else "")


def conferir_datas(paragrafos: list[dict], m: Material, pergunta: str) -> list[dict]:
    """Marca ``data_conferir`` no parágrafo que escreve uma data que não é o dia de nenhum item citado nem aparece no
    texto deles (nem na pergunta): ``{"datas": [como escrita], "itens": [dias dos itens citados]}``. Não corrige: a
    data certa pode ser qualquer uma das duas. Parágrafo sem item de apoio fica de fora (já vem marcado)."""
    linhas = {ln.item_id: ln for ln in m.linhas}
    da_pergunta = {d for _, d in datas_no_texto(pergunta)}
    out = []
    for x in paragrafos:
        citados = [linhas[i] for i in x.get("itens") or [] if i in linhas]
        if not citados or not (escritas := datas_no_texto(x["texto"])):
            out.append(x)
            continue
        dias = sorted(
            {(int(ln.ts[8:10]), int(ln.ts[5:7]), int(ln.ts[:4])) for ln in citados if ln.ts and len(ln.ts) >= 10},
            key=lambda d: (d[2], d[1], d[0]),
        )
        conhecidas = set(dias) | da_pergunta | {d for ln in citados for _, d in datas_no_texto(ln.texto)}
        for ln in citados:  # "até dia 10" na mensagem de 05/03: o dia 10 desse mês ou do seguinte
            if ln.ts and len(ln.ts) >= 10:
                mes, ano = int(ln.ts[5:7]), int(ln.ts[:4])
                for dia in (int(n) for n in _RE_DIA_SO.findall(ln.texto)):
                    conhecidas |= {(dia, mes, ano), (dia, mes % 12 + 1, ano + (mes == 12))}
        erradas = list(dict.fromkeys(txt for txt, d in escritas if not _bate(d, conhecidas)))
        out.append({**x, "data_conferir": {"datas": erradas, "itens": [_br(d) for d in dias]}} if erradas else x)
    return out
