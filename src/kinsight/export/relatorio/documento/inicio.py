"""Capa e metodologia (material, cruzamento de fontes, triagem, texto das mídias, rostos, limitações)."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK

from kinsight.export.relatorio.coleta import TELEMATICOS
from kinsight.export.relatorio.documento.base import (
    AVISO_IA,
    AVISO_IA_MSG,
    AVISO_MARCADORES,
    CINZA,
    _Base,
    _campo,
    _dt,
    qtd,
)
from kinsight.pipeline.conteudo import ROTULO_TIPO


class _Inicio(_Base):
    def capa(self, gerado_por: str | None) -> None:
        c, d = self.d.config, self.d
        if c.orgao:
            self.p(c.orgao.upper(), negrito=True, tam=12).alignment = WD_ALIGN_PARAGRAPH.CENTER
        t = self.doc.add_paragraph(f"Anexo técnico — {self.titulo}", style="Title")
        t.alignment = WD_ALIGN_PARAGRAPH.CENTER
        self.p(d.caso, tam=16).alignment = WD_ALIGN_PARAGRAPH.CENTER
        if c.procedimento:
            self.p(f"Procedimento: {c.procedimento}", tam=12).alignment = WD_ALIGN_PARAGRAPH.CENTER
        self.doc.add_paragraph()
        info = [
            ("Responsável", c.responsavel),
            ("Gerado por", gerado_por),
            ("Data", datetime.now().strftime("%d/%m/%Y %H:%M")),
            (
                "Conteúdo",
                "itens marcados pelo analista, sem a síntese da IA"
                if d.so_marcadores
                else "somente itens revisados pelo analista"
                if d.so_revisado
                else "sugestões da IA e itens revisados (os não revisados estão marcados)",
            ),
            ("Marcadores", ", ".join(m["nome"] for m in d.marcadores)),
            (
                "Escopo",
                f"{len(d.conversas_filtro)} conversa(s) selecionada(s)" if d.conversas_filtro else "todo o caso",
            ),
        ]
        for k, v in info:
            if v:
                par = self.p()
                par.alignment = WD_ALIGN_PARAGRAPH.CENTER
                par.add_run(f"{k}: ").bold = True
                par.add_run(v)
        self.doc.add_paragraph()
        aviso = self.p(
            AVISO_MARCADORES if d.so_marcadores else AVISO_IA_MSG if self.m else AVISO_IA,
            italico=True,
            cor=CINZA,
            tam=9,
        )
        aviso.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        self.doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
        self.doc.add_paragraph("Sumário", style="Heading 1")
        _campo(self.p(), 'TOC \\o "1-2" \\h \\z \\u', "Atualize o sumário (F9) se ele não aparecer.")
        self.doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    def metodologia(self) -> None:
        d, n = self.d, self.d.numeros
        self.doc.add_heading("1. Material e metodologia", 1)
        self.doc.add_heading("1.1 Material examinado", 2)
        if self.m:
            self._material_mensagens()
        else:
            self.p(
                f"{n['audios']} áudios de WhatsApp em {n['conversas']} conversas, extraídos pelo IPED; "
                f"{n['com_transcricao']} com transcrição automática. Fontes importadas:"
            )
        self.tabela(
            ["#", "Fonte", "Arquivo", "SHA-256", "Itens", "Importado em"],
            [
                [
                    f["id"],
                    f["rotulo"] or f["tipo"],
                    Path(f["caminho"]).name,
                    f["sha256"] or "—",
                    f["itens"],
                    _dt(f["importado_em"]),
                ]
                for f in d.fontes
            ],
            [0.8, 3, 3.5, 5.5, 1.3, 2.5],
            tam=8,
        )
        self.doc.add_heading("1.2 Triagem por IA", 2)
        if self.m:
            self._triagem_mensagens()
        else:
            rel = n["relevancia"]
            self.p(
                f"{n['analisados']} áudios foram classificados por relevância (0 a 3) por modelo de linguagem "
                "executado localmente, lendo cada conversa em ordem, com memória dos assuntos em aberto. "
                f"Distribuição atual (com a relevância do analista prevalecendo): 3 → {rel.get('3', 0)}; "
                f"2 → {rel.get('2', 0)}; 1 → {rel.get('1', 0)}; 0 → {rel.get('0', 0)}. {n['revisados']} áudios "
                "têm relevância atribuída ou confirmada por analista."
            )
            self.p(
                "As citações devolvidas pelo modelo são conferidas contra a transcrição do próprio áudio: citações "
                "literais são mantidas; quase literais são substituídas pela redação exata da transcrição; as "
                f"demais ficam marcadas como divergentes ({n['trechos_divergentes']} áudios com alguma citação "
                "divergente)."
            )
        if d.analises:
            self.tabela(
                ["Análise", "Modelo", "Prompt", "Provedor", "Período", "Itens vigentes"],
                [
                    [
                        f"#{a['id']}",
                        a["modelo"],
                        a["prompt_versao"],
                        a["provedor"] + (" (externo)" if a["remoto"] else " (local)"),
                        f"{_dt(a['iniciado_em'])} – {_dt(a['finalizado_em'])}",
                        a["itens_vigentes"],
                    ]
                    for a in d.analises
                ],
                [1.5, 3, 1.3, 2.7, 5, 2],
                tam=8,
            )
            if any(a["remoto"] for a in d.analises):
                self.p(
                    "Autorização para envio a provedor externo registrada no caso: "
                    + "; ".join(sorted({a["autorizacao"] or "—" for a in d.analises if a["remoto"]})),
                    tam=9,
                )
        if d.briefing_sha256:
            self.p(
                f"O objeto da investigação (briefing) usado para orientar o modelo está registrado no caso "
                f"(SHA-256 {d.briefing_sha256}).",
                tam=9,
                cor=CINZA,
            )
        sec = 3
        if self.d.marcadores:
            self.doc.add_heading(f"1.{sec} Itens marcados pelo analista", 2)
            sec += 1
            self._metodo_marcadores()
        if not d.so_marcadores:
            self.doc.add_heading(f"1.{sec} Síntese", 2)
            sec += 1
            self._metodo_sintese()
        if self.m and n.get("motores"):
            self.doc.add_heading(f"1.{sec} Texto das mídias", 2)
            sec += 1
            self._texto_midias()
        if any(a.get("falante_voz") for a in d.audios.values()):
            self.doc.add_heading(f"1.{sec} Falante provável pela voz", 2)
            sec += 1
            self.p(
                "Os áudios foram agrupados automaticamente por semelhança de voz (impressão de voz ECAPA-TDNN, "
                "processada localmente) e alguns grupos foram associados a pessoas por analista. O “falante "
                "provável (voz)” indicado no Anexo I vem dessas associações confirmadas. É pista para orientar a "
                "análise, não perícia de comparação de locutor; para uso como prova, recomenda-se exame pericial."
            )
        if d.rostos_numeros.get("arquivos"):
            self.doc.add_heading(f"1.{sec} Pessoas reconhecidas pelo rosto", 2)
            sec += 1
            self._metodo_rostos()
        if d.cruzamento and d.cruzamento.get("varias"):
            self.doc.add_heading(f"1.{sec} Cruzamento entre as fontes", 2)
            sec += 1
            self._cruzamento()
        self.doc.add_heading(f"1.{sec} Limitações", 2)
        if self.m:
            limites = self._limitacoes_mensagens()
        else:
            limites = [
                "As transcrições são automáticas e contêm erros de reconhecimento; o áudio original prevalece.",
                "O remetente de cada áudio não é identificado neste material (não há base de mensagens do "
                "WhatsApp); a autoria de falas não deve ser presumida.",
                f"Os horários são os de gravação da mídia no backup, convertidos para o fuso {d.config.timezone}.",
                "Identificações de pessoas marcadas com “?” são sugestões ainda não confirmadas.",
            ]
        for t in limites:
            self.p(t, estilo="List Bullet")

    def _metodo_sintese(self) -> None:
        d, n = self.d, self.d.numeros
        if self.m:
            self.p(
                "A partir da triagem, o modelo redigiu o dossiê de cada conversa e extraiu fatos (transações, "
                "bens, vínculos e eventos), sabendo o tipo de cada item e quem o enviou. Toda afirmação cita entre "
                "colchetes os itens que a sustentam, pelo número interno do item (#), descrito no Anexo I com "
                "data, remetente, conteúdo integral e referência de origem. Referências a itens que não "
                "constavam do material enviado ao modelo são descartadas automaticamente "
                f"({n['refs_invalidas']} nos dossiês); afirmações que ficaram sem apoio são sinalizadas. A data "
                "de cada entrada da cronologia é a do item citado. Os fatos trazem uma citação conferida contra o "
                "texto do item."
            )
        else:
            self.p(
                "A partir da triagem, o modelo redigiu o dossiê de cada conversa e extraiu fatos (transações, "
                "bens, vínculos e eventos). Toda afirmação cita entre colchetes os áudios que a sustentam, pelo "
                "número interno do áudio (#), descrito no Anexo I com data, arquivo, hash e transcrição integral. "
                "Referências a áudios que não constavam do material enviado ao modelo são descartadas "
                f"automaticamente ({n['refs_invalidas']} nos dossiês); afirmações que ficaram sem apoio são "
                "sinalizadas. A data de cada item da cronologia é a do áudio citado. Os fatos trazem uma citação "
                "conferida contra a transcrição."
            )
        if d.modelos_sintese:
            self.p(f"Modelo(s) da síntese: {', '.join(d.modelos_sintese)}.", tam=9, cor=CINZA)

    def _metodo_rostos(self) -> None:
        n = self.d.rostos_numeros
        par = self.p(
            f"As imagens e os vídeos do material ({n['arquivos']} conteúdos distintos, cada um examinado uma vez) "
            "passaram por detecção de rostos e cálculo de uma impressão facial (detector SCRFD e modelo ArcFace, "
            "do InsightFace, processados localmente, sem envio a serviço externo; motor: "
            f"{', '.join(n['motores']) or '—'}). Foram achados {n['rostos']} rostos em {n['com_rosto']} "
            "conteúdos. Os rostos parecidos foram agrupados automaticamente; cabe ao analista associar um grupo a "
            "uma pessoa, apoiado em fotos de perfil, documentos de identidade e selfies achados no próprio "
            "material. "
            + (
                "Só as associações confirmadas aparecem neste relatório (Anexo I, linha “Pessoa(s) pelo rosto”, e "
                "anexo “Reconhecimento facial”). "
                if self.d.rostos
                else "Nenhuma associação confirmada no escopo deste relatório, por isso nenhuma pessoa é indicada pelo "
                "rosto. "
            )
            + "Não há estimativa de idade, gênero ou etnia. É pista para orientar a análise, não perícia de "
            "comparação facial; para uso como prova, recomenda-se exame pericial."
        )
        par.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        if n["buscas"]:
            self.p(
                f"Foram feitas {n['buscas']} busca(s) por rosto dentro do caso, todas registradas (quem buscou, "
                "quando, o motivo e a origem da foto, com o SHA-256 quando enviada de fora); a relação está no "
                "Anexo II.",
                tam=9,
            )

    def _nome_fonte(self, fid: int) -> str:
        f = next((x for x in self.d.fontes if x["id"] == fid), None)
        return f"fonte #{fid}" + (f" ({f['rotulo']})" if f and f["rotulo"] else "")

    def _origens(self) -> tuple[bool, list[str]]:
        """(há extração de aparelho?, provedores que entregaram material) entre as fontes do relatório."""
        tipos = {f["tipo"] for f in self.d.fontes}
        nomes = (("apple_telematico", "pela Apple"), ("google_telematico", "pelo Google"))
        return bool(tipos - set(TELEMATICOS)), [nome for tipo, nome in nomes if tipo in tipos]

    def _cruzamento(self) -> None:
        """Várias fontes: critérios das duplicatas, conversas entre os aparelhos, grupos e números em comum."""
        c, n = self.d.cruzamento, self.d.numeros
        extracao, provedores = self._origens()
        # o que cada fonte é: aparelho (extração), conta (só Apple/Google) ou simplesmente fonte (misturadas)
        um = "aparelho" if not provedores else "fonte" if extracao else "conta"
        o, do, outro = ("a", "da", "outra") if um != "aparelho" else ("o", "do", "outro")
        exemplo = {
            "aparelho": "nos aparelhos de quem enviou e de quem recebeu, ou em duas extrações do mesmo aparelho",
            "conta": "nas contas de quem enviou e de quem recebeu",
            "fonte": "no material de quem enviou e no de quem recebeu",
        }[um]
        par = self.p(
            f"O caso reúne {len(c['fontes'])} fontes. A mesma mensagem registrada por mais de uma delas (por exemplo, "
            f"{exemplo}) foi marcada "
            "como duplicata e conta uma vez; cada registro continua no caso com a sua origem. Critérios, do mais "
            "forte ao mais fraco: mesmo identificador da mensagem no aplicativo, mesmo aplicativo, remetente "
            "compatível e horários a até 1 dia; quando um dos lados não tem identificador, o mesmo arquivo (SHA-256) "
            "na mesma conversa, a até 2 horas; sem identificador nos dois lados, o mesmo tipo, texto, conteúdo e "
            "duração na mesma conversa, no mesmo segundo"
            + (
                "; sem identificador nem horário (decodificador Genie), o mesmo conteúdo na mesma conversa, pareado "
                "na ordem do relatório"
                if extracao
                else ""
            )
            + ". Nunca se juntam dois itens da mesma "
            "fonte. "
            f"{qtd(n.get('duplicatas', 0), 'item foi marcado', 'itens foram marcados')} como duplicata"
            + (
                " (" + "; ".join(f"{v} por {k}" for k, v in (c.get("duplicatas") or {}).items()) + ")"
                if c.get("duplicatas")
                else ""
            )
            + ".",
            tam=10,
        )
        par.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        dialogos = [(f"Entre {o}s {um}s", d) for d in c.get("entre_aparelhos") or []] + [
            ("Grupo " + (d.get("nome") or d.get("jid") or ""), d) for d in (c.get("grupos") or [])[:15]
        ]
        if dialogos:
            self.p(
                f"A mesma conversa presente em mais de {'um' if o == 'o' else 'uma'} {um}. “Só neste lado” são "
                f"mensagens que o outro lado não tem: podem ter sido apagadas n{o} {outro} {um} "
                f"ou estar fora do período "
                f"{do} {outro} {'extração' if um == 'aparelho' else um}.",
                tam=9,
                cor=CINZA,
            )
            linhas = []
            for rot, d in dialogos:
                for i, lado in enumerate(d["lados"]):
                    linhas.append(
                        [
                            rot if i == 0 else "",
                            f"{lado['conta_nome'] or lado['conta_telefone'] or '—'} — "
                            + ", ".join(self._nome_fonte(f) for f in lado["fontes"]),
                            lado["itens"],
                            d["comuns"] if i == 0 else "",
                            lado["so_neste"],
                            f"{_dt(lado['de'])} – {_dt(lado['ate'])}",
                        ]
                    )
            self.tabela(
                ["Conversa", f"Visto n{o} {um} de", "Itens", "Nos dois lados", "Só neste lado", "Período"],
                linhas,
                [3.2, 4.6, 1.3, 1.6, 1.6, 4.2],
                tam=7.5,
            )
        if c.get("numeros"):
            self.p(
                f"Números de terceiros em mais de uma fonte: {c['numeros_total']}"
                + (f" (os {min(25, len(c['numeros']))} mais relevantes abaixo)" if c["numeros_total"] > 25 else "")
                + f". Cada coluna traz o nome que aquel{'a' if o == 'a' else 'e'} {um} dá ao número.",
                tam=9,
            )
            fontes = c["fontes"]
            linhas = []
            for x in c["numeros"][:25]:
                cel = []
                for f in fontes:
                    d = x["por_fonte"].get(f["id"]) or x["por_fonte"].get(str(f["id"]))
                    cel.append(
                        "—"
                        if not d
                        else ", ".join(d["nomes"][:2] or ["sem nome"])
                        + f" ({d['itens']} itens, {d['grupos']} grupos{', agenda' if d['contato'] else ''})"
                    )
                linhas.append([x["telefone"], *cel])
            larg = 3.2
            self.tabela(
                ["Número", *[self._nome_fonte(f["id"]) for f in fontes]],
                linhas,
                [larg, *[(16.5 - larg) / len(fontes)] * len(fontes)],
                tam=7.5,
            )
        if c.get("arquivos_total"):
            self.p(
                f"{c['arquivos_total']} arquivos idênticos (SHA-256) aparecem em mais de uma fonte fora da mesma "
                f"mensagem: circularam entre {o}s {um}s ou chegaram {'às duas' if o == 'a' else 'aos dois'} por outro "
                "caminho.",
                tam=9,
            )

    def _material_mensagens(self) -> None:
        d, n = self.d, self.d.numeros
        tipos = ", ".join(f"{v} × {ROTULO_TIPO.get(k, k)}" for k, v in n["por_tipo"].items())
        extracao, provedores = self._origens()
        google, apple = "pelo Google" in provedores, "pela Apple" in provedores
        origem = " e ".join(
            (["do relatório de extração (UFDR) do aparelho"] if extracao else [])
            + ([f"do material entregue {' e '.join(provedores)}"] if provedores else [])
        )
        referencias = "; ".join(
            (
                ["id do item no relatório, id da mensagem no aplicativo, banco de dados, tabela e offset"]
                if extracao
                else []
            )
            + (["na Apple, zip entregue e arquivo dentro dele"] if apple else [])
            + (["no Google, conta, produto, zip entregue, zip interno e arquivo dentro dele"] if google else [])
        )
        no_provedor = n.get("apagados_provedor", 0)
        apagados = []
        if extracao:
            x = n["apagados"] - no_provedor
            apagados.append(
                qtd(x, "item apagado no aparelho e recuperado", "itens apagados no aparelho e recuperados")
                + " pela extração"
            )
        if provedores:
            apagados.append(
                qtd(
                    no_provedor,
                    "item entregue pelo provedor como apagado",
                    "itens entregues pelo provedor como apagados",
                )
                + " ou na lixeira"
            )
        self.p(
            f"{qtd(n['itens'], 'item em', 'itens em')} {qtd(n['conversas'], 'conversa', 'conversas')} ({tipos}), "
            f"lidos {origem}. Cada item guarda a "
            f"referência de onde foi lido ({referencias}), reproduzida no Anexo I para os itens citados. "
            f"{qtd(n['com_transcricao'], 'áudio', 'áudios')} com transcrição automática; "
            f"{qtd(n['com_remetente'], 'item', 'itens')} com remetente "
            f"registrado {'no material' if provedores else 'pelo aplicativo'} (sem contar ligações e avisos do "
            f"sistema); {'; '.join(apagados)}."
            + (
                f" {qtd(n['genie'], 'item foi reconstruído', 'itens foram reconstruídos')} pelo decodificador Genie "
                "(sem estado de origem conhecido)."
                if n["genie"]
                else ""
            )
            + (
                f" Outros {n['duplicatas']} itens são a mesma mensagem registrada por mais de uma fonte e "
                "contam uma vez (ver “Cruzamento entre as fontes”)."
                if n.get("duplicatas")
                else ""
            )
        )
        if d.aparelhos:
            self.tabela(
                ["Aparelho", "Modelo", "IMEI", "Extração", "Ferramenta", "Examinador"],
                [
                    [
                        ap["nome"] or "—",
                        ap["modelo"] or "—",
                        ap["imei"] or "—",
                        f"{ap['extracao_tipo'] or '—'} · {ap['extracao_inicio'] or '—'}",
                        " ".join(x for x in (ap["ferramenta"], ap["ferramenta_versao"]) if x) or "—",
                        ap["examinador"] or "—",
                    ]
                    for ap in d.aparelhos
                ],
                [4, 2.3, 2.8, 3.8, 2.4, 1.7],
                tam=8,
            )
        self._arquivos_aparelho()
        self.p("Fontes importadas:")

    def _arquivos_aparelho(self) -> None:
        """Arquivos do aparelho sem vínculo com mensagem: o que entrou, o que ficou de fora e por quê."""
        for f in self.d.fontes:
            if f["tipo"] != "ufdr":
                continue
            try:
                r = (json.loads(f.get("parametros") or "{}") or {}).get("arquivos_aparelho")
            except ValueError:
                r = None
            fonte = f"Fonte #{f['id']}"
            if not r:
                self.p(
                    f"{fonte}: só os arquivos anexos a mensagens foram importados; os demais arquivos do aparelho "
                    "(sem vínculo com mensagem) não foram importados nem examinados.",
                    tam=9,
                )
                continue
            pastas = "; ".join(f"{k}: {v}" for k, v in sorted(r["por_pasta"].items(), key=lambda x: -x[1]))
            fora = "; ".join(f"{v} {k}" for k, v in r["fora"].items())
            self.p(
                f"{fonte}: dos {r['no_relatorio']} arquivos listados no relatório, {r['em_mensagens']} são anexo "
                f"de mensagem. Outros {r['incluidos']} arquivos, das pastas do usuário e sem vínculo com nenhuma "
                "mensagem, foram incluídos como itens próprios, agrupados por pasta (“Arquivos do aparelho”), "
                "copiados com o SHA-256 conferido e datados pelo sistema de arquivos do aparelho (modificação "
                "ou, na falta, criação)"
                + (f" ({pastas})" if pastas else "")
                + "."
                + (
                    f" Ficaram de fora, só contados: {fora} (cache e recursos de aplicativos, miniaturas do "
                    "sistema e arquivos de dentro de outros arquivos)."
                    if fora
                    else ""
                )
                + f" Regras: {r.get('regras') or '—'}.",
                tam=9,
            )

    def _triagem_mensagens(self) -> None:
        n = self.d.numeros
        rel = n["relevancia"]
        self.p(
            f"{qtd(n['analisados'], 'item', 'itens')} (áudios transcritos, mensagens de texto e mídias com legenda "
            "ou texto "
            "extraído) foram classificados por relevância (0 a 3) por modelo de linguagem executado localmente, "
            "lendo cada conversa em ordem, com o remetente de cada item e memória dos assuntos em aberto. "
            "Mensagens triviais (saudações, concordâncias), ligações e avisos do sistema entram só como contexto, "
            "sem classificação. Distribuição atual (com a relevância do analista prevalecendo): "
            f"3 → {rel.get('3', 0)}; 2 → {rel.get('2', 0)}; 1 → {rel.get('1', 0)}; 0 → {rel.get('0', 0)}. "
            f"{qtd(n['revisados'], 'item tem', 'itens têm')} relevância atribuída ou confirmada por analista."
        )
        self.p(
            "As citações devolvidas pelo modelo são conferidas contra o texto do próprio item (transcrição, corpo "
            "da mensagem, legenda ou texto extraído da mídia): citações literais são mantidas; quase literais são "
            "substituídas pela redação exata; as demais ficam marcadas como divergentes "
            f"({qtd(n['trechos_divergentes'], 'item', 'itens')} com alguma citação divergente). A descrição de "
            "imagens por IA, "
            "quando usada, é mostrada ao modelo marcada como tal e nunca vale como citação."
        )

    def _texto_midias(self) -> None:
        rot = {
            "ocr": "texto em imagem (OCR)",
            "documento": "texto de documento",
            "fala": "fala de vídeo",
            "descricao": "descrição de imagem ou vídeo por IA",
        }
        # Visão por provedor de API (Azure…): o relatório não pode dizer que tudo ficou na máquina
        motores = self.d.numeros["motores"]
        externo = any(m["tipo"] == "descricao" and not m["versao"].startswith("ollama:") for m in motores)
        visao = "o modelo de visão do provedor externo autorizado no caso" if externo else "o modelo de visão local"
        self.p(
            "O texto das imagens e documentos (OCR) foi extraído localmente, a partir da cópia dos arquivos com "
            "hash conferido. O Anexo I indica, em cada item, o motor e a versão que produziram o texto. A "
            "descrição de imagens por IA é leitura de outro modelo, não conteúdo do arquivo: aparece marcada e "
            "não sustenta citação."
            + (
                " As imagens e os quadros descritos por IA foram enviados ao provedor externo indicado na tabela "
                "abaixo, com autorização registrada no caso."
                if externo
                else ""
            )
        )
        if any(b.get("quadros") for x in self.d.audios.values() for b in x.get("conteudo") or []):
            self.p(
                "Na análise de vídeo por IA, até seis quadros de cada vídeo são escolhidos automaticamente (o vídeo "
                "é dividido em trechos iguais e de cada trecho fica o quadro mais nítido; quadros quase idênticos "
                "são descartados). Os quadros, o texto lido neles por OCR e a transcrição automática da fala vão "
                f"juntos a{visao}, que descreve cada quadro e resume o vídeo. Cada quadro fica "
                "guardado com o instante e o SHA-256, aparece no Anexo I junto do item e é copiado para a pasta "
                "arquivos/ deste relatório. O que acontece entre os quadros não é visto pelo modelo."
            )
        self.tabela(
            ["Extração", "Motor e versão", "Arquivos com texto"],
            [[rot.get(m["tipo"], m["tipo"]), m["versao"], m["n"]] for m in self.d.numeros["motores"]],
            [5, 7, 4],
            tam=8,
        )

    def _limitacoes_mensagens(self) -> list[str]:
        extracao, provedores = self._origens()
        fuso = self.d.config.timezone
        remetente = []
        if extracao:
            remetente.append(
                "O remetente é o registrado pelo aplicativo na base do aparelho. Itens marcados como encaminhados "
                "não são de autoria de quem os enviou, e um aparelho pode ser usado por outra pessoa."
            )
        if provedores:
            remetente.append(
                "No material entregue pelo provedor, o remetente é o registrado no próprio material (as mídias de "
                "backup do WhatsApp não trazem remetente), e uma conta pode ser usada por outra pessoa."
            )
        horarios = (
            f"Os horários são os registrados {'na origem' if provedores else 'pelo aplicativo'}, convertidos para o "
            f"fuso {fuso}."
        )
        if provedores:  # Apple: mtime no backup; Google: última atualização no backup ou a data do nome do arquivo
            horarios += (
                " Nas mídias de backup do WhatsApp, a data não é a da mensagem: é a do arquivo no backup ou a que "
                "consta do nome dele."
            )
        apagados = []
        if extracao:
            apagados.append(
                "Itens apagados foram recuperados pela ferramenta de extração e podem estar incompletos; os "
                "reconstruídos pelo Genie não trazem estado de origem."
            )
        if provedores:
            apagados.append(
                "No material entregue pelo provedor, só aparece como apagado o que veio com essa marca (ou na "
                "lixeira); a entrega não traz necessariamente tudo o que foi apagado."
            )
        sem_arquivo = (
            "no material entregue"
            if not extracao
            else "na extração (mídia não baixada pelo aparelho, expirada no servidor do aplicativo ou não copiada "
            "pela extração)" + (" ou no material entregue pelo provedor" if provedores else "")
        )
        return [
            "As transcrições dos áudios, o OCR das imagens e a fala dos vídeos são automáticos e contêm erros; "
            "o arquivo original prevalece.",
            *remetente,
            horarios,
            *apagados,
            "As mensagens de contexto do Anexo I não foram analisadas nem citadas; servem só para a leitura.",
            *(
                [
                    f"{self.d.numeros['anexos_no_tar']} arquivos de mídia foram lidos do backup do WhatsApp gravado em "
                    "arquivos .tar dentro do UFDR (iPhone). Quando o relatório não traz o hash do arquivo, o SHA-256 "
                    "foi calculado na importação, e a integridade se apoia no hash do .tar, conferido com o do "
                    "relatório."
                ]
                if self.d.numeros.get("anexos_no_tar")
                else []
            ),
            *(
                [
                    f"{self.d.numeros['anexos_sem_arquivo']} anexos não têm arquivo {sem_arquivo}; constam só como "
                    "referência."
                ]
                if self.d.numeros.get("anexos_sem_arquivo")
                else []
            ),
            *(
                [
                    "Os arquivos do aparelho sem conversa não têm remetente nem diálogo; a data deles é a do sistema "
                    "de arquivos (modificação ou criação), que muda com cópia, download ou restauração, e não prova "
                    "quando o conteúdo foi produzido ou recebido."
                ]
                if self.d.numeros.get("arquivos_aparelho")
                else []
            ),
            *(
                [
                    "As pessoas indicadas pelo rosto vêm de comparação automática confirmada por analista: rostos "
                    "pequenos, de lado, borrados ou de pessoas parecidas podem levar a erro, e a ausência de um rosto "
                    "não prova que a pessoa não aparece."
                ]
                if self.d.rostos
                else []
            ),
            "Identificações de pessoas marcadas com “?” são sugestões ainda não confirmadas.",
        ]
