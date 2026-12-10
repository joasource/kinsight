"""O relatório que se lê (``relatorio.docx``): identificação, material, introdução, linhas e contas, achados por
assunto (texto, conversa em balões e figuras com hash), conclusão e assinatura. O detalhe de cada item fica no
anexo de provas, e a metodologia, a custódia e o resto da síntese no anexo técnico: o relatório antigo juntava
tudo num arquivo só e ninguém (delegado, promotor, juiz, defesa) achava o que importava."""

from __future__ import annotations

import io
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from PIL import Image, ImageOps

from kinsight import DESENVOLVEDOR, EMAIL_DESENVOLVEDOR
from kinsight.anexos_io import origem_da_linha
from kinsight.export.relatorio.documento.base import CINZA, _Base, _campo, _dt, _larguras, _sem_bordas, _sombrear, qtd
from kinsight.ingest.google import acessos as acessos_google
from kinsight.ingest.google.citacao import rotulo_produto
from kinsight.versao import VERSAO_COMPLETA

AZUL = RGBColor(0x1F, 0x5C, 0x99)
BRANCO = RGBColor(0xFF, 0xFF, 0xFF)
LADO_FIGURA = 1600  # sobra para 11 cm impressos; a foto inteira só engordaria o .docx
INTRODUCAO = (
    "Este relatório apresenta o resultado da análise do material identificado abaixo, nos autos do procedimento "
    "indicado."
)


class RelatorioPrincipal(_Base):
    def gerar(
        self,
        destino: Path,
        *,
        gerado_por: str | None,
        copias: dict,
        pasta: Path,
        logo: Path | None = None,
    ) -> Path:
        self.copias, self.pasta = copias, pasta
        self.mostrados: set[int] = set()
        self.figuras = 0
        self._pagina(logo)
        self._identificacao()
        self._material()
        self._introducao()
        self._linhas_e_contas()
        self._achados()
        self._conclusao(gerado_por)
        cp = self.doc.core_properties
        cp.title = f"{self.titulo} — {self.d.caso}"
        cp.author = gerado_por or "kinsight"
        cp.version = VERSAO_COMPLETA
        cp.comments = (
            f"Gerado pelo kinsight {VERSAO_COMPLETA}, desenvolvido por {DESENVOLVEDOR} ({EMAIL_DESENVOLVEDOR})"
        )
        self.doc.save(destino)
        return destino

    # ─── página ──────────────────────────────────────────────────────────────
    def _pagina(self, logo: Path | None) -> None:
        c = self.d.config
        st = self.doc.styles
        st["Normal"].font.name = "Arial"
        st["Normal"].paragraph_format.space_after = Pt(8)
        st["Normal"].paragraph_format.line_spacing = 1.15
        for nome, tam in (("Heading 1", 12), ("Heading 2", 11), ("Heading 3", 10.5)):
            e = st[nome]
            e.font.name, e.font.size, e.font.color.rgb = "Arial", Pt(tam), AZUL
            fontes = e.element.rPr.rFonts
            for k in [k for k in fontes.attrib if "Theme" in k]:  # a fonte do tema venceria a escolhida
                del fontes.attrib[k]
        sec = self.doc.sections[0]
        sec.left_margin = sec.right_margin = Cm(2.5)
        sec.top_margin, sec.header_distance = Cm(3), Cm(1)
        h = sec.header.paragraphs[0]
        h.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if logo and logo.is_file():
            try:
                h.add_run().add_picture(str(logo), height=Cm(1.2))
                h.add_run().add_break()
            except Exception:  # imagem inválida: sai só o texto
                pass
        linhas = [x for x in (c.orgao, c.cabecalho_relatorio) if x]
        r = h.add_run("\n".join(linhas))
        r.font.size, r.font.color.rgb = Pt(8), CINZA
        f = sec.footer.paragraphs[0]
        f.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        f.add_run("SIGILOSO · Página ").font.size = Pt(8)
        _campo(f, "PAGE", "1")
        cred = sec.footer.add_paragraph()
        cred.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        r = cred.add_run(f"kinsight {VERSAO_COMPLETA} · desenvolvido por {DESENVOLVEDOR} · {EMAIL_DESENVOLVEDOR}")
        r.font.size, r.font.color.rgb = Pt(6.5), CINZA

    def _texto(self, texto: str, ids: list[int] | None = None):
        par = self.p(texto)
        par.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        self.refs(par, ids or [])
        return par

    def _grade(self, linhas: list[list[str]], larguras: list[float], *, cabecalho: bool = True) -> None:
        t = self.doc.add_table(rows=len(linhas), cols=len(larguras))
        t.style = "Table Grid"
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        for i, linha in enumerate(linhas):
            for j, v in enumerate(linha):
                cel = t.cell(i, j)
                par = cel.paragraphs[0]
                par.paragraph_format.space_after = Pt(2)
                r = par.add_run(v)
                r.font.size = Pt(9)
                if (cabecalho and i == 0) or (not cabecalho and j == 0):
                    r.bold = True
                    _sombrear(cel, "F3F4F6")
        _larguras(t, larguras)
        self.doc.add_paragraph().paragraph_format.space_after = Pt(0)

    # ─── seções ──────────────────────────────────────────────────────────────
    def _identificacao(self) -> None:
        c, d = self.d.config, self.d
        t = self.doc.add_table(rows=1, cols=1)
        _sombrear(t.cell(0, 0), "1F5C99")
        par = t.cell(0, 0).paragraphs[0]
        par.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = par.add_run("RELATÓRIO DE ANÁLISE DE DADOS")
        r.bold, r.font.size, r.font.color.rgb = True, Pt(15), BRANCO
        self.doc.add_paragraph()
        campos = [
            ("Nº do relatório", c.numero_relatorio),
            ("Unidade", c.orgao),
            ("Caso", d.caso),
            ("Procedimento", c.procedimento),
            ("Operação", c.operacao),
            ("Autos", c.autos),
            ("Destinatário", c.destinatario),
            ("Marcadores", ", ".join(m["nome"] for m in d.marcadores)),
            ("Escopo", f"{len(d.conversas_filtro)} conversa(s) selecionada(s)" if d.conversas_filtro else None),
            ("Anexos", "Anexo de provas; Anexo técnico; planilha"),
        ]
        self._grade([[k, v] for k, v in campos if v], [4.5, 11.5], cabecalho=False)

    def _material(self) -> None:
        d = self.d
        self.doc.add_heading("1. Material examinado", 1)
        if d.aparelhos:
            linhas = [["Aparelho", "IMEI", "Extração", "Ferramenta"]]
            for a in d.aparelhos:
                linhas.append(
                    [
                        " · ".join(x for x in (a["nome"], a["modelo"]) if x) or f"Fonte #{a['fonte_id']}",
                        a["imei"] or "—",
                        a["extracao_inicio"] or "—",
                        " ".join(x for x in (a["ferramenta"], a["ferramenta_versao"]) if x) or "—",
                    ]
                )
            self._grade(linhas, [5.4, 3.8, 3.8, 3])
        else:
            linhas = [["Fonte", "Arquivo", "SHA-256"]]
            for f in d.fontes:
                linhas.append([f["rotulo"] or f["tipo"], Path(f["caminho"]).name, _curto(f["sha256"])])
            self._grade(linhas, [4, 8, 4])
        # As contas só cadastrais já estão na seção do retorno de dados cadastrais: o quadro repetiria o cadastro.
        so_cadastro = set(d.cadastral["fontes_cadastrais"]) if d.cadastral else set()
        contas = [g for g in d.google if g["fonte_id"] not in so_cadastro]
        for g in contas:
            self._conta_google(g)
        if contas:
            self._texto(acessos_google.AVISO + " A relação completa dos acessos está na aba Acessos da planilha.")
        if d.cadastral:
            self.doc.add_heading("Dados cadastrais fornecidos pelo Google", 2)
            self.linhas_certidao(d.cadastral["corpo"])

    def _conta_google(self, g: dict) -> None:
        """Uma fonte do Google: conta, aparelhos, localização, período da quebra e o resumo dos acessos."""
        par = g["parametros"]
        conta, loc, acessos = par.get("conta") or {}, par.get("localizacao") or {}, g["acessos"]
        tz = ZoneInfo(self.d.config.timezone)

        def quando(v: str | None) -> str | None:
            if not v or not v.endswith("Z"):
                return v
            return datetime.fromisoformat(v).astimezone(tz).strftime("%d/%m/%Y %H:%M:%S")

        telefones = [t.get("numero") for t in conta.get("telefones") or []]
        nascimento = conta.get("nascimento")
        campos = [
            ("Conta Google", f"{par.get('email')} (ID {par.get('gaia') or '—'})"),
            ("Nome", conta.get("nome")),
            ("Nascimento", "/".join(reversed(nascimento.split("-"))) if nascimento else None),
            ("Telefones", ", ".join(dict.fromkeys(t for t in telefones if t))),
            ("Recuperação", " · ".join(x for x in (conta.get("email_recuperacao"), conta.get("sms_recuperacao")) if x)),
            ("Conta criada em", quando(conta.get("criacao"))),
            ("Situação", conta.get("status")),
        ]
        for a in par.get("aparelhos") or []:
            campos.append(
                (
                    "Aparelho Android",
                    " · ".join(
                        x
                        for x in (
                            " ".join(x for x in (a.get("marca"), a.get("modelo")) if x),
                            f"IMEI {', '.join(a['imeis'])}" if a.get("imeis") else None,
                            f"Android ID {a['android_id']}",
                            f"última conexão {quando(a['ultima_conexao'])}" if a.get("ultima_conexao") else None,
                        )
                        if x
                    ),
                )
            )
        if loc:
            texto = "ligada" if loc.get("ligada") else "desligada"
            if loc.get("apagada_em"):
                texto += f"; apagada em {quando(loc['apagada_em'])}"
            campos.append(("Linha do tempo de localização", texto))
        periodos: dict[str, list[str]] = {}
        for chave, v in sorted((par.get("periodos") or {}).items()):
            if v.get("inicio") and v.get("fim"):
                periodos.setdefault(rotulo_produto(chave), []).extend((v["inicio"], v["fim"]))
        if periodos:
            faixas = {p: f"{quando(min(v))} a {quando(max(v))}" for p, v in sorted(periodos.items())}
            iguais = len(set(faixas.values())) == 1
            linhas = [f"{p}: {faixa}" for p, faixa in faixas.items()]
            if iguais and len(faixas) > 1:
                linhas = [f"todos os produtos ({', '.join(faixas)}): {next(iter(faixas.values()))}"]
            campos.append(("Período da quebra", "\n".join(linhas)))
        if acessos["total"]:
            tipos = ", ".join(f"{acessos_google.TIPOS[k]}: {n}" for k, n in acessos["por_tipo"].items())
            campos.append(
                (
                    "Acessos à conta",
                    f"{acessos['total']} ({tipos}), de {acessos['inicio']} a {acessos['fim']}, "
                    f"{qtd(acessos['ips'], 'IP distinto', 'IPs distintos')}, "
                    f"{qtd(acessos['falhas'], 'falha de login', 'falhas de login')}",
                )
            )
        if gm := g["gmail"]:
            texto = (
                f"{qtd(gm['emails'], 'e-mail', 'e-mails')} de {quando(gm['inicio'])} a {quando(gm['fim'])}: "
                f"{qtd(gm['enviados'], 'enviado', 'enviados')}, "
                f"{gm['lixeira']} na lixeira, "
                f"{qtd(gm['apagados'], 'apagado definitivamente', 'apagados definitivamente')}, "
                f"{qtd(gm['anexos'], 'anexo', 'anexos')}"
            )
            if gm["sem_informacao"]:
                texto += "; o retorno não trouxe o MessageInformation (sem rótulos, datas de ações nem IP)"
            campos.append(("Gmail", texto))
        if acessos["acoes_email"]:
            campos.append(("Ações no Gmail com IP", f"{acessos['acoes_email']} (não são logins; na aba Acessos)"))
        if dr := g["drive"]:
            campos.append(
                (
                    "Google Drive",
                    f"{qtd(dr['arquivos'], 'arquivo', 'arquivos')} de {quando(dr['inicio'])} a {quando(dr['fim'])}: "
                    f"{qtd(dr['compartilhados'], 'compartilhado', 'compartilhados')} ({dr['link_publico']} com link "
                    "público), "
                    f"{dr['lixeira']} na lixeira, "
                    f"{qtd(dr['versoes_anexo'], 'versão anterior diferente', 'versões anteriores diferentes')}",
                )
            )
        if acessos["acoes_drive"]:
            campos.append(("Ações no Drive com IP", f"{acessos['acoes_drive']} (não são logins; na aba Acessos)"))
        if ft := g["fotos"]:

            def dia(v: str | None) -> str:
                return (quando(v) or "—")[:10]

            texto = (
                f"{qtd(ft['midias'], 'mídia', 'mídias')} ({qtd(ft['fotos'], 'foto', 'fotos')} e "
                f"{qtd(ft['videos'], 'vídeo', 'vídeos')}; {qtd(ft['videos_live'], 'Live Photo', 'Live Photos')} "
                f"com o vídeo no mesmo item), capturas de {dia(ft['captura_inicio'])} a {dia(ft['captura_fim'])}; "
                f"{ft['com_ip_envio']} com o IP do envio e {ft['com_local']} com local gravado na mídia; "
                f"{qtd(ft['excluidas'], 'excluída que ainda veio', 'excluídas que ainda vieram')} com o arquivo"
            )
            if ft["sem_ficha"]:
                texto += f"; {ft['sem_ficha']} sem a ficha do Google"
            if ft["incompleto"]:
                texto += "; lidas sem alguma das partes da entrega (ficha ou vídeo podem faltar)"
            campos.append(("Google Fotos", texto))
            if n := ft["com_lugar_reconhecido"]:
                campos.append(
                    (
                        "Lugar reconhecido na imagem",
                        f"{qtd(n, 'mídia', 'mídias')} com um lugar reconhecido pelo Google pelo que aparece na "
                        "imagem: é palpite do "
                        "Google, não a localização da mídia nem do aparelho",
                    )
                )
            recorte = (
                f"O recorte da entrega é pela data de envio ao Google (de {dia(ft['envio_inicio'])} a "
                f"{dia(ft['envio_fim'])}), não pela data de captura"
            )
            informado = [
                f"{ft['cadastro'][k]} {k.replace('videos', 'vídeos')}"
                for k in ("fotos", "videos")
                if ft["cadastro"].get(k) is not None
            ]
            if informado:
                recorte += f". O cadastro da conta informa {' e '.join(informado)}"
            campos.append(("Alcance das fotos", recorte + "."))
            exc = ft["exclusoes"]
            for m in exc.get("massa") or []:
                campos.append(
                    (
                        "EXCLUSÃO EM MASSA (Fotos)",
                        f"{qtd(m['quantas'], 'mídia', 'mídias')} com expurgo em "
                        f"{'/'.join(reversed(m['dia'].split('-')))}",
                    )
                )
            if exc.get("registros"):
                campos.append(
                    (
                        "Exclusões no Google Fotos",
                        f"{qtd(exc['registros'], 'registro de exclusão', 'registros de exclusão')}, sem o arquivo; o "
                        "Google não informa o que eram",
                    )
                )
        if acessos["envios_fotos"]:
            texto = f"{acessos['envios_fotos']} (um por IP e minuto; não são logins; na aba Acessos)"
            campos.append(("Envios ao Google Fotos com IP", texto))
        if bk := g["backup"]:
            for n in bk["numeros"]:
                campos.append(
                    (
                        "Backup do WhatsApp no Drive",
                        f"número {n['telefone']}: {qtd(n['midias'], 'mídia', 'mídias')} ("
                        + ", ".join(f"{t}: {q}" for t, q in n["por_tipo"].items())
                        + ")",
                    )
                )
            if bk["numeros"]:
                texto = (
                    f"{qtd(bk['md5_conferidos'], 'mídia conferida', 'mídias conferidas')} pelo MD5 informado pelo "
                    "Google"
                )
                if bk["md5_diferente"]:
                    texto += "; " + qtd(
                        bk["md5_diferente"], "não confere e não foi importada", "não conferem e não foram importadas"
                    )
                if bk["cifrados"]:
                    texto += "; o banco de mensagens não veio (só arquivos cifrados, contados)"
                campos.append(("Conferência do backup", texto))
            if bk["apps"]:
                campos.append(
                    (
                        "Backup de aplicativos",
                        f"{qtd(len(bk['apps']), 'aplicativo, cifrado', 'aplicativos, cifrados')} (só a lista)",
                    )
                )
        if at := g["atividade"]:
            produtos = ", ".join(f"{x['produto']}: {x['itens']}" for x in at["produtos"])
            campos.append(
                (
                    "Minha Atividade",
                    f"{qtd(at['itens'], 'atividade registrada', 'atividades registradas')} na conta ({produtos}); "
                    f"{qtd(at['avisos'], 'aviso gerado', 'avisos gerados')} pelo "
                    "Google, só contados",
                )
            )
            if g["lugares"]:
                campos.append(
                    (
                        "Lugares consultados",
                        f"{g['lugares']} com coordenadas: são os lugares pesquisados ou abertos, não a localização "
                        "do aparelho",
                    )
                )
            for m in at["massa"]:
                quando_apagou = "/".join(reversed(m["dia"].split("-")))
                texto = qtd(m["quantas"], "registro distinto", "registros distintos")
                if m.get("linhas"):
                    texto += f" ({qtd(m['linhas'], 'linha', 'linhas')} no arquivo do Google)"
                texto += f" de atividades apagadas em {quando_apagou}"
                if m["de"] and m["ate"]:
                    texto += f", de {quando(m['de'])} a {quando(m['ate'])}"
                campos.append(("EXCLUSÃO EM MASSA", texto))
            exclusoes = []
            if a := at["automatica"]:
                exclusoes.append(
                    f"exclusão automática do que tem mais de {a['meses']} meses ({qtd(a['vezes'], 'vez', 'vezes')}; "
                    "última em "
                    f"{quando(a['ultima'])})"
                )
            if per := at["periodos"]:
                exclusoes.append(
                    f"{qtd(per['vezes'], 'exclusão de um período', 'exclusões de um período')}, de "
                    f"{quando(per['primeira'])} a {quando(per['ultima'])}"
                )
            if at["registros"]:
                exclusoes.append(
                    f"{qtd(at['registros'], 'exclusão de registros avulsos', 'exclusões de registros avulsos')}"
                )
            if at["apagadas"]:
                exclusoes.append(
                    f"{qtd(at['apagadas'], 'atividade apagada ao todo', 'atividades apagadas ao todo')} (sem o "
                    "conteúdo)"
                )
            if exclusoes:
                texto = "; ".join(exclusoes) + ". O tipo é interpretação do registro técnico do Google."
                campos.append(("Exclusões na conta", texto))
            if at["configuracoes"]:
                campos.append(
                    (
                        "Configurações",
                        "; ".join(
                            f"{c['nome']}: {'ligada' if c['estado'] == 'On' else c['estado']}"
                            + (f" em {quando(c['data'])}" if c["data"] else "")
                            for c in at["configuracoes"]
                        ),
                    )
                )
        self.p(f"Fonte #{g['fonte_id']} — {g['rotulo'] or 'Google'}", negrito=True)
        self._grade([[k, v] for k, v in campos if v], [4.5, 11.5], cabecalho=False)

    def _introducao(self) -> None:
        d, c = self.d, self.d.config
        self.doc.add_heading("2. Introdução", 1)
        for t in (c.introducao or INTRODUCAO).split("\n"):
            if t.strip():
                self._texto(t.strip())
        ressalva = (
            "A análise usou o kinsight. A inteligência artificial serve para triagem, transcrição e sugestão: não é "
            f"conclusão pericial. Os horários estão no fuso {c.timezone}. O arquivo original prevalece sobre a "
            f"transcrição. Cada {self.a} citado (#) está descrito no anexo de provas (Anexo I); a "
            "metodologia e a cadeia de custódia, no anexo técnico."
        )
        if not d.so_marcadores and not d.so_revisado:
            ressalva += " Os trechos marcados “(não revisado)” são sugestões da IA ainda não validadas por analista."
        self._texto(ressalva)

    def _linhas_e_contas(self) -> None:
        if not self.d.contas:
            return
        self.doc.add_heading("3. Linhas e contas", 1)
        linhas = [["Aplicativo", "Identificador", "Usuário", "Por que se afirma"]]
        linhas += [[x["app"], x["identificador"], x["usuario"], x["motivo"]] for x in self.d.contas]
        self._grade(linhas, [2.4, 3.4, 4, 6.2])

    def _achados(self) -> None:
        d = self.d
        self.secao = 4 if d.contas else 3
        self.doc.add_heading(f"{self.secao}. Achados", 1)
        n = 0
        for m in d.marcadores:
            n += 1
            self.doc.add_heading(f"{self.secao}.{n} {m['nome']}", 2)
            if m["comentario"]:
                self._texto(m["comentario"])
            if not m["itens"]:
                self.p(f"Nenhum {self.a} com este marcador.", italico=True, cor=CINZA)
            self._provas([d.audios[i] for i in m["itens"]])
        if not d.so_marcadores:
            n = self._sintese(n)
        if not n:
            self.p("Nenhum achado no escopo escolhido.", italico=True, cor=CINZA)

    def _sintese(self, n: int) -> int:
        """Dossiês (e, nas conversas sem dossiê, os fatos), sem repetir os itens já mostrados pelos marcadores."""
        d = self.d
        com_dossie = set()
        for ds in d.dossies:
            c, dd = ds["conversa"], ds["dossie"]
            com_dossie.add(c["id"])
            n += 1
            h = self.doc.add_heading(f"{self.secao}.{n} {c['nome'] or 'Conversa #' + str(c['id'])}", 2)
            if not ds.get("revisado_por"):
                self.marca(h)
            citados = []
            for e in dd["sintese"]:
                if e.get("sem_fonte") or not e["audios"]:  # sem item de apoio não é achado: fica no anexo técnico
                    continue
                self._texto(e["texto"], e["audios"])
                citados += e["audios"]
            self._provas([d.audios[i] for i in dict.fromkeys(citados) if i in d.audios and i not in self.mostrados])
        soltos: dict = {}
        for f in d.fatos:
            if f["conversa_id"] not in com_dossie and f["audio_id"] not in self.mostrados:
                soltos.setdefault((f.get("conversa") or {}).get("nome") or "Outros fatos", []).append(f)
        for nome, fatos in soltos.items():
            n += 1
            self.doc.add_heading(f"{self.secao}.{n} {nome}", 2)
            for f in fatos:
                par = self._texto(f["descricao"], [f["audio_id"]])
                if f["estado"] != "confirmado":
                    self.marca(par)
            ids = dict.fromkeys(f["audio_id"] for f in fatos)
            self._provas([d.audios[i] for i in ids if i in d.audios])
        return n

    def _conclusao(self, gerado_por: str | None) -> None:
        c = self.d.config
        self.doc.add_heading(f"{self.secao + 1}. Conclusão", 1)
        paragrafos = [t.strip() for t in (c.conclusao or "").split("\n") if t.strip()]
        if not paragrafos:
            self.p("[Escrever a conclusão.]", italico=True, cor=CINZA)
        for t in paragrafos:
            self._texto(t).paragraph_format.keep_with_next = True
        local = self.p("Local, data da assinatura eletrônica.")
        local.paragraph_format.keep_with_next = True
        local.paragraph_format.space_before = Pt(16)
        a = self.p(f"\n_______________________________\n{c.responsavel or gerado_por or 'Analista'}")
        a.alignment = WD_ALIGN_PARAGRAPH.CENTER

    # ─── provas ──────────────────────────────────────────────────────────────
    def _provas(self, itens: list[dict]) -> None:
        """Balões por conversa, na ordem recebida; a imagem vira figura e interrompe os balões."""
        bloco: list[dict] = []
        for a in itens:
            self.mostrados.add(a["id"])
            if bloco and bloco[-1]["conversa_id"] != a["conversa_id"]:
                self._baloes(bloco)
                bloco = []
            imagem = self._imagem(a)
            if imagem is None:
                bloco.append(a)
                continue
            self._baloes(bloco)
            bloco = []
            self._figura(a, *imagem)
        self._baloes(bloco)

    def _baloes(self, itens: list[dict]) -> None:
        """O titular do aparelho à direita, o interlocutor à esquerda."""
        if not itens:
            return
        t = self.doc.add_table(rows=1, cols=1)
        _sem_bordas(t)
        cel = t.cell(0, 0)
        _sombrear(cel, "334155")
        par = cel.paragraphs[0]
        par.paragraph_format.space_after = Pt(0)
        par.paragraph_format.keep_with_next = True
        r = par.add_run(itens[0]["conversa"] or "Sem conversa")
        r.bold, r.font.size, r.font.color.rgb = True, Pt(9), BRANCO
        for i, a in enumerate(itens):
            linha = t.add_row()
            linha._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
            par = linha.cells[0].paragraphs[0]
            titular = bool(a.get("de_titular"))
            pf = par.paragraph_format
            pf.left_indent, pf.right_indent = (Cm(3.5), Cm(0)) if titular else (Cm(0), Cm(3.5))
            pf.space_before = pf.space_after = Pt(3)
            # só os primeiros balões se prendem ao seguinte: prender todos empurraria uma conversa longa inteira
            pf.keep_with_next = i < 3 and i < len(itens) - 1
            sombra = OxmlElement("w:shd")
            sombra.set(qn("w:val"), "clear")
            sombra.set(qn("w:fill"), "E7F7E1" if titular else "F3F4F6")
            par._p.get_or_add_pPr().insert_element_before(
                sombra, "w:tabs", "w:suppressAutoHyphens", "w:spacing", "w:ind", "w:jc", "w:rPr"
            )
            r = par.add_run(self._quem(a))
            r.bold, r.font.size, r.font.color.rgb = True, Pt(8), AZUL
            r.add_break()
            r = par.add_run(self._corpo(a))
            r.font.size = Pt(9.5)
            r.add_break()
            rodape = f"{_dt(a['ts_local'])} · item #{a['id']}"
            if a.get("apagado"):
                rodape += " · APAGADO, recuperado"
            if a.get("encaminhada"):
                rodape += " · encaminhada"
            if self.d.marcar_ajustes and a["id"] in self.d.audios_ajustados:
                rodape += " · ajustado pelo administrador"
            r = par.add_run(rodape)
            r.font.size, r.font.color.rgb = Pt(7.5), CINZA
        _larguras(t, [16])
        self.doc.add_paragraph().paragraph_format.space_after = Pt(0)

    def _quem(self, a: dict) -> str:
        return a.get("de") or "Remetente não identificado"

    def _corpo(self, a: dict) -> str:
        if not self.m:
            return f"(áudio transcrito) {a['transcricao']}" if a["transcricao"] else "(áudio sem transcrição)"
        # descrições feitas pela IA não são o conteúdo da mensagem: ficam só no anexo de provas
        textos = [
            (f"({b['rotulo'].lower()}) " if a["tipo"] != "texto" else "") + b["texto"]
            for b in a.get("conteudo") or []
            if not b.get("ia")
        ]
        return "\n".join(textos) or f"({a['tipo_rotulo'].lower()} sem texto)"

    def _imagem(self, a: dict) -> tuple[bytes, str] | None:
        """(arquivo da foto, SHA-256): da cópia da entrega, da extração ou de dentro do zip (retorno da Apple)."""
        if a.get("tipo") != "imagem":
            return None
        copias = {c.get("seq"): c for c in self.copias.get(a["id"]) or [] if "quadro" not in c}
        for x in a.get("anexos") or []:
            c = copias.get(x["seq"]) or {}
            try:
                if c.get("arquivo"):
                    return (self.pasta / c["arquivo"]).read_bytes(), x["sha256"]
                with origem_da_linha(x).abrir() as f:
                    return f.read(), x["sha256"]
            except OSError:  # não está na extração, zip ausente ou alterado
                continue
        return None

    def _figura(self, a: dict, dados: bytes, sha256: str | None) -> None:
        par = self.doc.add_paragraph()
        par.alignment = WD_ALIGN_PARAGRAPH.CENTER
        par.paragraph_format.keep_with_next = True
        par.paragraph_format.line_spacing = 1.0
        try:
            forma = par.add_run().add_picture(io.BytesIO(_para_word(dados)))
            escala = min(1.0, Cm(11) / forma.width, Cm(10) / forma.height)
            forma.width, forma.height = int(forma.width * escala), int(forma.height * escala)
        except Exception:  # arquivo corrompido: a legenda diz onde está
            par.add_run("(imagem ilegível; ver o anexo de provas)").font.size = Pt(8)
        self.figuras += 1
        legenda = (
            f"Figura {self.figuras} – {self._quem(a)}, {_dt(a['ts_local'])} (item #{a['id']}). SHA-256 {_curto(sha256)}"
        )
        if a.get("texto"):
            legenda += f". Legenda na mensagem: “{a['texto'].strip()}”"
        if a.get("apagado"):
            legenda += " · APAGADO, recuperado"
        par = self.p(legenda, italico=True, tam=8.5, cor=CINZA)
        par.alignment = WD_ALIGN_PARAGRAPH.CENTER


def _para_word(dados: bytes) -> bytes:
    """JPEG de leitura para a figura: o Word não abre HEIC (iPhone) nem WebP, e a foto girada por EXIF sairia
    deitada. A prova continua sendo o original, cujo SHA-256 vai na legenda."""
    try:
        import pillow_heif

        pillow_heif.register_heif_opener()
    except ImportError:  # sem o decodificador, só o HEIC fica ilegível
        pass
    with Image.open(io.BytesIO(dados)) as original:
        im = ImageOps.exif_transpose(original).convert("RGBA")
        im.thumbnail((LADO_FIGURA, LADO_FIGURA))
        fundo = Image.new("RGB", im.size, "white")  # transparência viraria preto no JPEG
        fundo.paste(im, mask=im.getchannel("A"))
        saida = io.BytesIO()
        fundo.save(saida, "JPEG", quality=85)
        return saida.getvalue()


def _curto(sha256: str | None) -> str:
    return f"{sha256[:8]}…{sha256[-4:]}" if sha256 else "—"
