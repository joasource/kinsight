"""Base do relatório: estilos, cabeçalho e rodapé, parágrafos, tabelas e gráficos de barras, e os
formatadores (datas no fuso do caso, valores, durações, hashes)."""

from __future__ import annotations

from contextvars import ContextVar
from datetime import datetime
from zoneinfo import ZoneInfo

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from kinsight import DESENVOLVEDOR, EMAIL_DESENVOLVEDOR
from kinsight.export.relatorio.coleta import Dados
from kinsight.versao import VERSAO_COMPLETA

CINZA = RGBColor(0x6B, 0x72, 0x80)
ALERTA = RGBColor(0xB4, 0x53, 0x09)
ESCURO = "1F2937"
AVISO_IA = (
    "Este relatório reúne o resultado de triagem e síntese feitas com auxílio de modelo de linguagem "
    "(IA) sobre transcrições automáticas de áudios. Não é conclusão pericial: cada afirmação deve ser "
    "conferida nos áudios citados. Os itens marcados “(não revisado)” ainda não foram validados por "
    "analista."
)
AVISO_IA_MSG = (
    "Este relatório reúne o resultado de triagem e síntese feitas com auxílio de modelo de linguagem "
    "(IA) sobre as mensagens, as transcrições automáticas dos áudios e o texto extraído das mídias. Não é "
    "conclusão pericial: cada afirmação deve ser conferida nos itens citados, cuja referência de origem "
    "está no Anexo I. Os itens marcados “(não revisado)” ainda não foram validados por analista."
)
AVISO_MARCADORES = (
    "Este relatório reúne itens selecionados pelo analista com marcadores, sem a síntese da IA. A relevância e "
    "as descrições automáticas que aparecem nos itens vêm de modelo de linguagem (IA), estão identificadas como tal "
    "e não são conclusão pericial: o arquivo original e a referência de origem no Anexo I prevalecem."
)
DESTAQUE = "FDE68A"  # fundo das linhas de item apagado/recuperado


# Fuso do caso do relatório em geração (por thread: o servir gera relatórios de casos diferentes ao mesmo tempo).
_FUSO: ContextVar[ZoneInfo | None] = ContextVar("fuso_relatorio", default=None)


def qtd(n: int, um: str, varios: str) -> str:
    """Contagem com o nome no singular ou no plural (“1 e-mail”, “0 e-mails”)."""
    return f"{n} {um if n == 1 else varios}"


def _dt(ts: str | None, hora: bool = True) -> str:
    """Data (e hora) para o relatório. Instantes gravados em UTC (…Z: operações, decisões, importações) vão para o
    fuso do caso; os horários já locais das mensagens (sem fuso) ficam como estão."""
    if not ts:
        return "—"
    try:
        d = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return ts
    if d.tzinfo is not None and (fuso := _FUSO.get()) is not None:
        d = d.astimezone(fuso)
    return d.strftime("%d/%m/%Y %H:%M" if hora else "%d/%m/%Y")


def _brl(v: float) -> str:
    return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _dur(seg: float | None) -> str:
    if seg is None:
        return "—"
    s = round(seg)
    return f"{s // 60}:{s % 60:02d}"


def _horas(seg: float | None) -> str:
    """Durações longas: "68 h 10 min"; abaixo de uma hora, "12 min"."""
    m = round((seg or 0) / 60)
    return f"{m // 60} h {m % 60:02d} min" if m >= 60 else f"{m} min"


def _campo(paragrafo, instrucao: str, texto: str = "") -> None:
    """Campo do Word (PAGE, NUMPAGES, TOC…), atualizado pelo Word ao abrir."""
    r = paragrafo.add_run()
    for tipo, extra in (("begin", None), ("instr", instrucao), ("separate", None), ("text", texto), ("end", None)):
        if tipo == "instr":
            el = OxmlElement("w:instrText")
            el.set(qn("xml:space"), "preserve")
            el.text = extra
        elif tipo == "text":
            el = OxmlElement("w:t")
            el.text = extra
        else:
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), tipo)
        r._r.append(el)


def _sombrear(celula, cor: str) -> None:
    tc = celula._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), cor)
    tc.append(shd)


def _repetir_cabecalho(linha) -> None:
    tr = linha._tr.get_or_add_trPr()
    el = OxmlElement("w:tblHeader")
    el.set(qn("w:val"), "true")
    tr.append(el)


def _larguras(t, larguras: list[float]) -> None:
    t.autofit = False
    for i, w in enumerate(larguras):
        t.columns[i].width = Cm(w)
        for cel in t.columns[i].cells:
            cel.width = Cm(w)


def _sem_bordas(t) -> None:
    borda = OxmlElement("w:tblBorders")
    for lado in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{lado}")
        el.set(qn("w:val"), "nil")
        borda.append(el)
    t._tbl.tblPr.append(borda)


def _mmss(segundos: float) -> str:
    from kinsight.midia import mmss

    return mmss(segundos)


def _membro(membro: str | None) -> str:
    if not membro:
        return "arquivo não incluído na extração"
    if ".tar/" in membro:
        tar, dentro = membro.split(".tar/", 1)
        return f"{tar}.tar (backup do WhatsApp), arquivo {dentro}"
    return membro


def _linha_hash(x: dict) -> str:
    sit = {1: "confere", 0: "DIVERGE"}.get(x["hash_ok"], "não verificado")
    if ".tar/" in (x["membro"] or "") and not x["md5"]:
        # o relatório não traz hash deste arquivo: calculado na importação; vale a conferência do .tar
        return f"SHA-256 (calculado na importação): {x['sha256'] or '—'} · hash do .tar de origem: {sit}"
    return f"SHA-256: {x['sha256'] or '—'} · hash na importação: {sit}"


class _Base:
    def __init__(self, d: Dados):
        self.d = d
        # Casos com mensagens citam itens de qualquer tipo; os do IPED, áudios (textos idênticos aos de antes).
        self.m = d.mensagens
        self.A, self.a = ("Item", "item") if d.mensagens else ("Áudio", "áudio")
        self.As, self.as_ = ("Itens", "itens") if d.mensagens else ("Áudios", "áudios")
        self.doc = Document()
        self._estilos()
        try:
            _FUSO.set(ZoneInfo(d.config.timezone))
        except Exception:  # fuso inválido na configuração: instantes ficam em UTC, como gravados
            _FUSO.set(None)

    # ─── estrutura ───────────────────────────────────────────────────────────
    def _estilos(self) -> None:
        st = self.doc.styles
        st["Normal"].font.name = "Calibri"
        st["Normal"].font.size = Pt(10.5)
        st["Normal"].paragraph_format.space_after = Pt(4)
        for nome, tam in (("Title", 24), ("Heading 1", 16), ("Heading 2", 13), ("Heading 3", 11)):
            st[nome].font.name = "Calibri"
            st[nome].font.size = Pt(tam)
        sec = self.doc.sections[0]
        sec.page_height, sec.page_width = Cm(29.7), Cm(21)
        sec.orientation = WD_ORIENT.PORTRAIT
        for m in ("left_margin", "right_margin"):
            setattr(sec, m, Cm(2.2))
        sec.top_margin, sec.bottom_margin = Cm(2), Cm(2)
        # O Word atualiza sumário e números de página ao abrir.
        upd = OxmlElement("w:updateFields")
        upd.set(qn("w:val"), "true")
        self.doc.settings.element.append(upd)

    def _cabecalho_rodape(self) -> None:
        c = self.d.config
        sec = self.doc.sections[0]
        sec.different_first_page_header_footer = True
        h = sec.header.paragraphs[0]
        h.text = " · ".join(x for x in (c.orgao, c.procedimento, self.d.caso) if x) + " — documento sigiloso"
        h.runs[0].font.size, h.runs[0].font.color.rgb = Pt(8), CINZA
        f = sec.footer.paragraphs[0]
        f.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        r = f.add_run("Página ")
        r.font.size = Pt(8)
        _campo(f, "PAGE", "1")
        f.add_run(" de ").font.size = Pt(8)
        _campo(f, "NUMPAGES", "1")
        # Crédito em todas as páginas, inclusive na capa (que tem rodapé próprio).
        for cred in (sec.footer.add_paragraph(), sec.first_page_footer.paragraphs[0]):
            cred.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            r = cred.add_run(f"kinsight {VERSAO_COMPLETA} · desenvolvido por {DESENVOLVEDOR} · {EMAIL_DESENVOLVEDOR}")
            r.font.size, r.font.color.rgb = Pt(7), CINZA

    def p(
        self,
        texto: str = "",
        *,
        italico: bool = False,
        cor: RGBColor | None = None,
        tam: float | None = None,
        negrito: bool = False,
        estilo: str | None = None,
    ):
        par = self.doc.add_paragraph(style=estilo)
        if texto:
            r = par.add_run(texto)
            r.italic, r.bold = italico, negrito
            if cor:
                r.font.color.rgb = cor
            if tam:
                r.font.size = Pt(tam)
        return par

    def marca(self, par, texto: str = " (não revisado)") -> None:
        r = par.add_run(texto)
        r.italic = True
        r.font.size = Pt(9)
        r.font.color.rgb = ALERTA

    def refs(self, par, ids: list[int]) -> None:
        if ids:
            r = par.add_run(" [" + ", ".join(f"#{i}" for i in ids) + "]")
            r.font.size = Pt(9)
            r.font.color.rgb = CINZA

    def linhas_certidao(self, blocos: list[str], tam: float | None = None) -> None:
        """Texto da certidão do Google (export/google_cadastral.py) no DOCX, com o mesmo estilo por linha que o
        "Copiar para o Word" da interface: negrito no rótulo da alínea e nos títulos, hashes em fonte monoespaçada,
        recuo pelos espaços do começo."""
        from kinsight.export.google_cadastral import estilo_da_linha

        for bloco in blocos:
            for linha in bloco.split("\n"):
                e = estilo_da_linha(linha)
                texto = linha.strip()
                if not texto:
                    continue
                par = self.doc.add_paragraph()
                par.paragraph_format.space_after = Pt(2 if e["recuo"] else 6)
                if e["recuo"]:
                    par.paragraph_format.left_indent = Cm(0.35 * e["recuo"])
                if e["estilo"] in ("normal", "alinea"):
                    par.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                negrito = e["negrito"]
                for pedaco, forte in ((negrito, True), (texto[len(negrito) :], False)):
                    if not pedaco:
                        continue
                    r = par.add_run(pedaco)
                    r.bold = forte
                    if tam:
                        r.font.size = Pt(tam)
                    if e["estilo"] == "hash":
                        r.font.name = "Consolas"
                        r.font.size = Pt(7)

    def tabela(
        self, cabecalho: list[str], linhas: list[list[str]], larguras: list[float] | None = None, tam: float = 9
    ):
        t = self.doc.add_table(rows=1, cols=len(cabecalho))
        t.style = "Table Grid"
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        for i, txt in enumerate(cabecalho):
            cel = t.rows[0].cells[i]
            cel.text = ""
            r = cel.paragraphs[0].add_run(txt)
            r.bold, r.font.size = True, Pt(tam)
            r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
            _sombrear(cel, ESCURO)
        _repetir_cabecalho(t.rows[0])
        for linha in linhas:
            cells = t.add_row().cells
            for i, txt in enumerate(linha):
                cells[i].text = ""
                cells[i].paragraphs[0].add_run(str(txt) if txt is not None else "").font.size = Pt(tam)
        if larguras:
            _larguras(t, larguras)
        self.doc.add_paragraph()
        return t

    @property
    def titulo_anexo_i(self) -> str:
        """ "Itens citados", "Itens citados e marcados" ou só "Itens marcados" (relatório sem a síntese)."""
        if self.d.so_marcadores:
            return f"{self.As} marcados"
        return f"{self.As} citados" + (" e marcados" if self.d.marcadores else "")

    def meta_marcadores(self, a: dict) -> list[tuple[str, str]]:
        if not a.get("marcadores"):
            return []
        por_nome = {m["nome"]: m for m in self.d.marcadores}
        return [
            (
                "Marcadores do analista",
                "; ".join(
                    n + (f" — {por_nome[n]['comentario']}" if por_nome[n]["comentario"] else "")
                    for n in a["marcadores"]
                ),
            )
        ]

    @property
    def titulo(self) -> str:
        return "Relatório de análise de mensagens e áudios" if self.m else "Relatório de análise de áudios"

    def _meta(self, meta: list[tuple[str, str]], destacar: set[str] = frozenset()) -> None:
        """Os dados de um item, compactos: "Campo: valor" em letra miúda (uma tabela por item pesava demais)."""
        par = self.doc.add_paragraph()
        par.paragraph_format.space_after = Pt(3)
        par.paragraph_format.line_spacing = 1.0
        par.paragraph_format.keep_with_next = True
        for n, (k, v) in enumerate(meta):
            if n:
                par.add_run().add_break()
            r = par.add_run(f"{k}: ")
            r.bold, r.font.size, r.font.color.rgb = True, Pt(7.5), ALERTA if k in destacar else CINZA
            r = par.add_run(str(v))
            r.font.size = Pt(7.5)

    def barras(self, linhas: list[tuple[str, float, str]], cor: str = "2563EB", largura: float = 8.5) -> None:
        """Gráfico de barras horizontais feito com tabela do Word (rótulo | barra | valor): imprime bem, não
        depende de imagem e pode ser copiado."""
        if not linhas:
            self.p("Sem dados.", italico=True, cor=CINZA, tam=9)
            return
        maximo = max(v for _, v, _ in linhas) or 1
        t = self.doc.add_table(rows=0, cols=3)
        _sem_bordas(t)
        for rotulo, v, texto in linhas:
            cells = t.add_row().cells
            cells[0].paragraphs[0].add_run(rotulo).font.size = Pt(8.5)
            cells[2].paragraphs[0].add_run(texto).font.size = Pt(8.5)
            cells[2].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
            for c in (cells[0], cells[2]):
                c.paragraphs[0].paragraph_format.space_after = Pt(2)
            cheia = max(0.05, largura * v / maximo)
            interna = cells[1].add_table(rows=1, cols=2)
            _sem_bordas(interna)
            _sombrear(interna.rows[0].cells[0], cor)
            _larguras(interna, [cheia, max(0.05, largura - cheia)])
            for c in interna.rows[0].cells:
                c.paragraphs[0].add_run(" ").font.size = Pt(6)
            # A célula nasce com um parágrafo vazio antes da tabela interna (a barra cairia uma linha abaixo do
            # rótulo): ele vai para depois da tabela, mínimo, porque a célula precisa terminar num parágrafo.
            vazio = cells[1].paragraphs[0]._p
            vazio.getparent().remove(vazio)
            cells[1]._tc.append(vazio)
            fmt = cells[1].paragraphs[0].paragraph_format
            fmt.space_before = fmt.space_after = Pt(0)
            fmt.line_spacing = Pt(1)
        _larguras(t, [5.2, largura + 0.3, 2.6])
        self.doc.add_paragraph()
