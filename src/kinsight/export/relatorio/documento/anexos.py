"""Anexos de áudios ou itens citados, cadeia de custódia e ajustes do administrador."""

from __future__ import annotations

import io
from datetime import datetime
from pathlib import Path

from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm, Pt

from kinsight import DESENVOLVEDOR, EMAIL_DESENVOLVEDOR
from kinsight.export.relatorio.coleta import ROTULO_VINCULO, TELEMATICOS, onde_no_zip, texto_ajustes
from kinsight.export.relatorio.documento.base import (
    ALERTA,
    CINZA,
    _Base,
    _dt,
    _dur,
    _linha_hash,
    _membro,
    _mmss,
    qtd,
)
from kinsight.midia.motores import com_jfif
from kinsight.versao import VERSAO_COMPLETA


def _aviso_apagados(apagados: list[dict]) -> str:
    provedor = sum(a.get("fonte_tipo") in TELEMATICOS for a in apagados)
    if not provedor:
        origem = "foram apagados no aparelho e recuperados pela extração"
    elif provedor == len(apagados):
        origem = "foram entregues pelo provedor como apagados ou na lixeira"
    else:
        origem = (
            "foram apagados (recuperados pela extração do aparelho ou entregues pelo provedor como apagados ou na "
            "lixeira)"
        )
    ids = ", ".join(f"#{a['id']}" for a in apagados)
    return f"{len(apagados)} item(ns) citado(s) {origem} (destacados): {ids}."


def _o_que_e_a_referencia(itens: list[dict]) -> str:
    """Abertura do Anexo I conforme os tipos de fonte dos itens citados (podem vir misturados)."""
    tipos = {a.get("fonte_tipo") for a in itens}
    frases = ["A “referência de origem” localiza cada item no material de origem."]
    if tipos - set(TELEMATICOS):
        frases.append(
            "Nos itens de aparelho: o arquivo de extração (UFDR) com o seu SHA-256, o id do item no relatório da "
            "ferramenta, o id da mensagem no aplicativo e o banco de dados, a tabela e o offset de onde foi lido; "
            "os arquivos anexos trazem o caminho no aparelho, o caminho dentro do UFDR e o SHA-256 registrado na "
            "extração."
        )
    if "apple_telematico" in tipos:
        frases.append("Nos itens da Apple: o zip entregue com o seu SHA-256 e o arquivo dentro dele.")
    if "google_telematico" in tipos:
        frases.append(
            "Nos itens do Google: a conta, o produto, o zip entregue com o seu SHA-256, o zip interno com o SHA-512 "
            "calculado e o informado no PDF do Google, e o arquivo dentro dele."
        )
    return " ".join(frases)[:-1]


def _onde_esta(a: dict, x: dict) -> list[str]:
    if a.get("fonte_tipo") == "apple_telematico":
        return [f"No zip da Apple: {onde_no_zip(a, x)}"]
    if a.get("fonte_tipo") == "google_telematico":
        return [f"No zip do Google: {onde_no_zip(a, x)}"]
    return [f"No aparelho: {x['caminho_origem'] or '—'}", f"No UFDR: {_membro(x['membro'])}"]


class _Anexos(_Base):
    def anexo_audios(self, copias: dict[int, dict]) -> None:
        self.doc.add_heading(f"Anexo I — {self.titulo_anexo_i}", 1).paragraph_format.page_break_before = True
        self.p(
            f"{len(self.d.audios)} áudios, em ordem cronológica. O SHA-256 é o registrado na extração (IPED)"
            + (
                "; a coluna “cópia” indica a conferência do arquivo copiado para a pasta audios/ deste relatório."
                if copias
                else "."
            ),
            tam=9,
            cor=CINZA,
        )
        for a in self.d.audios.values():
            self.doc.add_heading(f"#{a['id']} — {_dt(a['ts_local'])} — {a['conversa'] or 'sem conversa'}", 3)
            copia = copias.get(a["id"])
            meta = [
                ("Arquivo", a["nome"]),
                ("SHA-256", a["sha256"] or "—"),
                ("Duração", _dur(a["duracao"])),
                ("Conta (backup)", a["conta_nome"] or "—"),
                ("ID no IPED", str(a["iped_id"] or "—")),
                ("Hash na importação", {1: "confere", 0: "DIVERGE"}.get(a["hash_ok"], "não verificado")),
                (
                    "Relevância",
                    f"{a['relevancia']}" + (" (analista)" if a["revisado"] else " (IA)")
                    if a["relevancia"] is not None
                    else "—",
                ),
            ]
            if a.get("falante_voz"):
                meta.append(
                    (
                        "Falante provável (voz)",
                        f"{a['falante_voz']} — pista por semelhança de voz, não perícia de locutor",
                    )
                )
            meta += self.meta_marcadores(a)
            if copia:
                meta.append(("Cópia", copia["situacao"] + (f" — {copia['arquivo']}" if copia.get("arquivo") else "")))
            if self.d.marcar_ajustes and a["id"] in self.d.audios_ajustados:
                meta.append(("Ajustado pelo administrador", texto_ajustes(self.d.audios_ajustados[a["id"]])))
            self._meta(meta)
            tx = self.p("Transcrição automática: ", tam=9)
            tx.runs[0].bold = True
            r = tx.add_run(a["transcricao"] or "(sem transcrição)")
            r.font.size = Pt(9)
            tx.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

    def anexo_itens(self, copias: dict) -> None:
        """Casos com mensagens: cada item citado com conteúdo, remetente, referência de origem, anexos e contexto."""
        itens = list(self.d.audios.values())
        apagados = [a for a in itens if a["apagado"]]
        self.doc.add_heading(f"Anexo I — {self.titulo_anexo_i}", 1).paragraph_format.page_break_before = True
        par = self.p(
            f"{qtd(len(itens), 'item', 'itens')}, em ordem cronológica. {_o_que_e_a_referencia(itens)}"
            + (
                "; a linha “cópia” indica a conferência do arquivo copiado para a pasta arquivos/ deste relatório."
                if copias
                else "."
            )
            + " As mensagens vizinhas aparecem em cinza, só como contexto: não foram citadas.",
            tam=9,
            cor=CINZA,
        )
        par.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        if apagados:
            aviso = self.p(_aviso_apagados(apagados), tam=9)
            aviso.runs[0].font.color.rgb = ALERTA
            aviso.runs[0].bold = True
        for a in itens:
            h = self.doc.add_heading(
                f"#{a['id']} — {a['tipo_rotulo']} — {_dt(a['ts_local'])} — {a['conversa'] or 'sem conversa'}", 3
            )
            if a["apagado"]:
                r = h.add_run("  [APAGADO — RECUPERADO]")
                r.font.color.rgb = ALERTA
            de = (a["de"] or "não informado") + (
                " — mensagem ENCAMINHADA (não é de autoria do remetente)" if a["encaminhada"] else ""
            )
            meta = [
                ("Tipo", a["tipo_rotulo"] + (f" · {_dur(a['duracao'])}" if a["duracao"] else "")),
                ("Remetente", de),
                ("Conta" if a.get("fonte_tipo") in TELEMATICOS else "Conta (aparelho)", a["conta_nome"] or "—"),
            ]
            if a.get("destinatarios"):  # e-mail: o assunto é o nome do item; para quem foi, o Para e o Cc
                meta.insert(2, ("Destinatários", a["destinatarios"]))
                if a.get("nome"):
                    meta.insert(2, ("Assunto", a["nome"]))
            if a["status_msg"]:
                meta.append(("Situação no aplicativo", a["status_msg"]))
            meta.append(
                (
                    "Relevância",
                    f"{a['relevancia']}" + (" (analista)" if a["revisado"] else " (IA)")
                    if a["relevancia"] is not None
                    else "—",
                )
            )
            if a.get("falante_voz"):
                meta.append(
                    (
                        "Falante provável (voz)",
                        f"{a['falante_voz']} — pista por semelhança de voz, não perícia de locutor",
                    )
                )
            if a.get("rostos"):
                meta.append(
                    (
                        "Pessoa(s) pelo rosto",
                        "; ".join(
                            r["pessoa"] + (f" ({r['rostos']} rostos)" if r["rostos"] > 1 else "") for r in a["rostos"]
                        )
                        + " — identificação confirmada por analista; pista, não perícia de comparação facial",
                    )
                )
            meta += self.meta_marcadores(a)
            if self.d.marcar_ajustes and a["id"] in self.d.audios_ajustados:
                meta.append(("Ajustado pelo administrador", texto_ajustes(self.d.audios_ajustados[a["id"]])))
            meta += [(k, v) for k, v in a["origem_ref"]]
            if a.get("duplicata_de"):
                meta.append(("Mesma mensagem que", f"#{a['duplicata_de']}, registrada por outra fonte (conta uma vez)"))
            if a.get("tambem"):
                meta.append(
                    ("Também registrada em", "; ".join(f"{self._nome_fonte(f)}, item #{i}" for i, f in a["tambem"]))
                )
            cps = {c["seq"]: c for c in (copias.get(a["id"]) or []) if "quadro" not in c}
            cps_quadros = {(c["seq"], c["quadro"]): c for c in (copias.get(a["id"]) or []) if "quadro" in c}
            arquivos = [x for x in a["anexos"] if x["tipo"] != "link"]
            for n, x in enumerate(arquivos, 1):
                rot = f"Arquivo {n}" if len(arquivos) > 1 else "Arquivo"
                linhas = [
                    f"{x['nome'] or '—'} ({x['tipo']}{', ' + x['mime'] if x['mime'] else ''}"
                    f"{', ' + str(x['tamanho']) + ' bytes' if x['tamanho'] else ''})",
                    *_onde_esta(a, x),
                    _linha_hash(x),
                ]
                if x["vinculo"]:
                    linhas.append(f"Ligado à mensagem por: {ROTULO_VINCULO.get(x['vinculo'], x['vinculo'])}")
                if (c := cps.get(x["seq"])) is not None:
                    linhas.append(f"Cópia: {c['situacao']}" + (f" — {c['arquivo']}" if c.get("arquivo") else ""))
                meta.append((rot, "\n".join(linhas)))
            self._meta(meta, {"Estado na origem"} if a["apagado"] else set())
            self._contexto(a["contexto"]["antes"])
            self._conteudo_item(a, cps_quadros)
            self._contexto(a["contexto"]["depois"])

    def _quadros(self, b: dict, copias: dict) -> None:
        """Quadros que a IA analisou no vídeo: miniatura, instante, SHA-256 e a cópia neste relatório."""
        qs = b["quadros"]
        por_linha = 3
        t = self.doc.add_table(rows=0, cols=por_linha)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        for i in range(0, len(qs), por_linha):
            cel = t.add_row().cells
            for k, q in enumerate(qs[i : i + por_linha]):
                par = cel[k].paragraphs[0]
                par.alignment = WD_ALIGN_PARAGRAPH.CENTER
                if q["caminho"]:
                    try:
                        dados = com_jfif(Path(q["caminho"]).read_bytes())  # quadros antigos sem JFIF
                        par.add_run().add_picture(io.BytesIO(dados), height=Cm(3.6))
                    except Exception:  # imagem ilegível: fica só a legenda
                        par.add_run("(quadro ilegível)").font.size = Pt(7)
                else:
                    par.add_run("(quadro não localizado)").font.size = Pt(7)
                c = copias.get((b.get("seq"), q["tempo"]))
                leg = cel[k].add_paragraph()
                leg.alignment = WD_ALIGN_PARAGRAPH.CENTER
                r = leg.add_run(
                    f"{_mmss(q['tempo'])} do vídeo\nSHA-256 {q['sha256'][:16]}…"
                    + (f"\n{c['arquivo']}" if c and c.get("arquivo") else "")
                )
                r.font.size, r.font.color.rgb = Pt(7), CINZA
        self.p(
            "Quadros escolhidos automaticamente (o mais nítido de cada trecho do vídeo) e enviados ao modelo; o "
            "vídeo original prevalece.",
            tam=7.5,
            italico=True,
            cor=CINZA,
        )

    def _conteudo_item(self, a: dict, copias_quadros: dict | None = None) -> None:
        if not a["conteudo"]:
            self.p(f"({a['tipo_rotulo']} sem texto)", italico=True, cor=CINZA, tam=9)
        for b in a["conteudo"]:
            motor = (
                f" ({b['motor']}" + (f", confiança {round(b['confianca'] * 100)}%" if b.get("confianca") else "") + ")"
                if b.get("motor")
                else ""
            )
            if b.get("ia"):
                par = self.p(
                    f"{b['rotulo']}{motor} — leitura de outro modelo, não é conteúdo do arquivo e não vale "
                    "como citação: ",
                    tam=9,
                    italico=True,
                    cor=CINZA,
                )
                r = par.add_run(b["texto"])
                r.italic, r.font.size, r.font.color.rgb = True, Pt(9), CINZA
                if "\n" in b["texto"]:  # justificado esticaria as linhas que terminam em quebra
                    par.alignment = WD_ALIGN_PARAGRAPH.LEFT
                if b.get("quadros"):
                    self._quadros(b, copias_quadros or {})
                if "\n" in b["texto"] or b.get("quadros"):
                    continue
            else:
                par = self.p(f"{b['rotulo']}{motor}: ", tam=9, negrito=True)
                par.add_run(b["texto"]).font.size = Pt(9)
            par.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

    def _contexto(self, linhas: list[dict]) -> None:
        for c in linhas:
            txt = (
                f"#{c['id']} · {_dt(c['ts_local'])}"
                + (f" · {c['de']}" if c["de"] else "")
                + f" · {c['tipo']}{' (encaminhada)' if c['encaminhada'] else ''}"
                + (" [apagado]" if c["apagado"] else "")
                + f": {c['texto']}"
            )
            par = self.p(txt, tam=8, cor=CINZA)
            par.paragraph_format.left_indent = Cm(0.6)
            par.paragraph_format.space_after = Pt(1)

    def anexo_custodia(self, gerado_por: str | None, parametros: dict) -> None:
        d = self.d
        self.doc.add_heading("Anexo II — Cadeia de custódia e procedência", 1).paragraph_format.page_break_before = True
        self.p(f"Datas e horas no fuso do caso ({d.config.timezone}).", tam=8, cor=CINZA)
        self.p("Fontes de dados", negrito=True)
        self.tabela(
            ["#", "Arquivo de origem", "SHA-256", "Tamanho (bytes)", "Importado por"],
            [
                [f["id"], f["caminho"], f["sha256"] or "—", f["tamanho"] or "—", f["importado_por"] or "—"]
                for f in d.fontes
            ],
            [0.8, 5.5, 5.5, 2, 2.4],
            tam=7.5,
        )
        self._arquivos_entregues()
        if d.aparelhos:
            self.p("Aparelhos (dados do relatório de extração)", negrito=True)
            self.tabela(
                ["Fonte", "Aparelho", "IMEI", "Extração (início – fim)", "Ferramenta", "Examinador"],
                [
                    [
                        f"#{ap['fonte_id']}",
                        " · ".join(x for x in (ap["nome"], ap["modelo"]) if x) or "—",
                        ap["imei"] or "—",
                        f"{ap['extracao_tipo'] or '—'}: {ap['extracao_inicio'] or '—'} – {ap['extracao_fim'] or '—'}",
                        " ".join(x for x in (ap["ferramenta"], ap["ferramenta_versao"]) if x) or "—",
                        ap["examinador"] or "—",
                    ]
                    for ap in d.aparelhos
                ],
                [1, 4.5, 2.6, 4.2, 2.3, 1.6],
                tam=7.5,
            )
        self.p("Operações executadas no caso", negrito=True)
        if not d.execucoes:
            self.p("Nenhuma operação registrada.", italico=True, cor=CINZA)
        else:
            self.tabela(
                ["Operação", "Início", "Fim", "Situação", "Usuário", "Versão"],
                [
                    [
                        e["tipo"],
                        _dt(e["iniciado_em"]),
                        _dt(e["finalizado_em"]),
                        e["estado"] or "",
                        e["usuario"] or "",
                        e["versao"] or "",
                    ]
                    for e in d.execucoes
                ],
                [3.5, 2.8, 2.8, 2, 3, 2.1],
                tam=7.5,
            )
        if d.revisores:
            self.p("Revisão humana", negrito=True)
            self.tabela(
                [
                    "Analista",
                    f"{self.As} revisados",
                    "Fatos decididos",
                    "Dossiês revisados",
                    "Identificações decididas",
                ],
                [[r["usuario"], r["audios"], r["fatos"], r["dossies"], r["pessoas"]] for r in d.revisores],
                [4, 3, 3, 3, 3.2],
                tam=8,
            )
        if d.rostos_buscas:
            self.p("Buscas por rosto", negrito=True)
            self.p(
                "Cada busca compara um rosto (de foto enviada pelo analista, de um rosto ou de um grupo do caso) "
                "com os rostos do caso. Os resultados ficam registrados no caso, como estavam no momento da "
                "busca, e não são reproduzidos aqui.",
                tam=8,
                cor=CINZA,
            )
            self.tabela(
                ["#", "Data", "Usuário", "Origem", "Motivo", "Resultados"],
                [
                    [
                        b["id"],
                        _dt(b["criado_em"]),
                        b["usuario"] or "—",
                        b["descricao"],
                        b["motivo"] or "—",
                        b["n_resultados"],
                    ]
                    for b in d.rostos_buscas
                ],
                [0.8, 2.6, 2, 6.6, 3.2, 1.4],
                tam=7.5,
            )
        self.p("Geração deste relatório", negrito=True)
        par = self.p(
            f"Gerado por {gerado_por or '—'} em {datetime.now().strftime('%d/%m/%Y %H:%M')} com o kinsight "
            f"{VERSAO_COMPLETA}, desenvolvido por {DESENVOLVEDOR} ({EMAIL_DESENVOLVEDOR}). Parâmetros: "
            f"{parametros}. O SHA-256 deste documento e dos demais arquivos do "
            "pacote está no arquivo SHA256SUMS e em manifesto.json, gerados junto com ele (verificação: "
            "sha256sum -c SHA256SUMS).",
            tam=9,
        )
        par.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

    def _arquivos_entregues(self) -> None:
        """Resumo dos zips da Apple e do Google por fonte; a lista inteira (passa de mil linhas) vai na planilha."""
        if not self.d.arquivos_entregues:
            return
        self.p("Arquivos entregues pelo provedor", negrito=True)
        for f in self.d.arquivos_entregues:
            externos, internos = f["externos"], f["internos"]
            google = f["tipo"] == "google_telematico"
            texto = f"Fonte #{f['fonte_id']} ({'Google' if google else 'Apple'}): "
            texto += f"{qtd(len(externos), 'zip entregue', 'zips entregues')}, "
            texto += f"{sum(x['tamanho'] or 0 for x in externos)} bytes"
            if sem := sum(not x["sha256"] for x in externos):
                texto += f"; {sem} sem SHA-256 (não importados)"
            if google:
                outros = [x for x in internos if x["comparacao"] != "confere"]
                texto += f"; {qtd(len(internos), 'zip interno', 'zips internos')}"
                if pdf := f["pdf"]:
                    texto += (
                        f". PDF “{pdf['nome']}” (SHA-256 {pdf['sha256']}), com {qtd(pdf['hashes'], 'hash', 'hashes')}"
                    )
                if internos and not outros:
                    texto += (
                        ". Todos os zips internos têm o SHA-512 calculado igual ao do PDF do Google."
                        if len(internos) > 1
                        else ". O zip interno tem o SHA-512 calculado igual ao do PDF do Google."
                    )
                elif outros:
                    iguais = qtd(len(internos) - len(outros), "confere", "conferem")
                    texto += f". {iguais} com o PDF do Google; não conferem:"
                else:
                    texto += "."
            else:
                texto += "."
            self.p(texto, tam=9)
            if google and outros:
                self.tabela(
                    ["Zip interno", "Situação"],
                    [[x["zip_nome"], x["comparacao"]] for x in outros],
                    [11, 5],
                    tam=7.5,
                )
        self.p(
            "Um mesmo zip entregue pode servir a mais de uma conta e aparece em cada uma delas. A lista completa, com "
            "os hashes de cada arquivo, está na aba “Arquivos entregues” da planilha.",
            tam=8,
            cor=CINZA,
        )

    def anexo_cadastral(self, numero: str) -> None:
        """Hashes dos arquivos e identificadores sem registro do retorno de dados cadastrais do Google, os mesmos
        anexos da certidão de recebimento (o relatório os cita como "anexo técnico")."""
        h = self.doc.add_heading(f"Anexo {numero} — Dados cadastrais do Google", 1)
        h.paragraph_format.page_break_before = True
        for titulo, linhas in self.d.cadastral["anexos"]:
            self.p(titulo, negrito=True)
            self.linhas_certidao(["\n".join(linhas)], tam=8)

    def anexo_ajustes(self) -> None:
        d = self.d
        self.doc.add_heading("Anexo III — Ajustes do administrador", 1).paragraph_format.page_break_before = True
        par = self.p(
            "Alterações feitas no modo administrador do kinsight (edições, exclusões, restaurações) que "
            "continuam valendo na data deste relatório. Elas mudam o que foi extraído ou produzido pela "
            "análise, nunca o material de origem ("
            + (
                "o material entregue pelo provedor"
                if d.fontes and all(f["tipo"] in TELEMATICOS for f in d.fontes)
                else "o relatório de extração e os arquivos"
                if self.m
                else "a extração do IPED e os arquivos de áudio"
            )
            + "). Cada uma "
            "tem registro, motivo e instantâneo do estado anterior."
            + (
                " Os itens tocados estão marcados como “ajustado pelo administrador” no corpo do relatório."
                if d.marcar_ajustes
                else ""
            ),
            tam=9,
        )
        par.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        if not d.ajustes:
            self.p("Nenhum ajuste do administrador neste caso.", italico=True, cor=CINZA)
            return
        self.tabela(
            ["#", "Data", "Usuário", "O que foi feito", "Motivo", "Linhas"],
            [
                [
                    o["id"],
                    _dt(o["ts"]),
                    o["usuario"] or "—",
                    o["descricao"] + (" (forçada)" if o["forcada"] else ""),
                    o["motivo"],
                    o["n_linhas"],
                ]
                for o in d.ajustes
            ],
            [0.8, 2.6, 2, 6.2, 3.6, 1.4],
            tam=7.5,
        )
