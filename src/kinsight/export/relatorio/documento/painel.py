"""Anexos do painel: visão geral do material, reconhecimento facial e rede de vínculos."""

from __future__ import annotations

import io
from datetime import datetime

from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm, Pt

from kinsight.casos import rotulo_categoria
from kinsight.export.relatorio.coleta import TELEMATICOS
from kinsight.export.relatorio.documento.base import (
    CINZA,
    _Base,
    _dt,
    _horas,
    _mmss,
)
from kinsight.midia.motores import com_jfif
from kinsight.pipeline.conteudo import ROTULO_TIPO


class _Painel(_Base):
    def anexo_visao(self, numero: str) -> None:
        v = self.d.visao
        if not v:
            return
        h = self.doc.add_heading(f"Anexo {numero} — Visão geral do material", 1)
        h.paragraph_format.page_break_before = True
        r = v["resumo"]
        escopo = (
            f"nas {len(self.d.conversas_filtro)} conversa(s) do relatório"
            if self.d.conversas_filtro
            else "em todo o caso"
        )
        par = self.p(
            f"Quadro do material examinado {escopo}, gerado pelo kinsight a partir dos mesmos dados do "
            "painel da interface. As classificações por IA são sugestões; os números de itens "
            "“confirmados” refletem a triagem do analista no momento da geração.",
            tam=9,
        )
        par.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        lig = next((t for t in v["por_tipo"] if t["tipo"] == "ligacao"), None)
        self.tabela(
            ["Indicador", "Valor"],
            [
                ["Itens (sem mensagens de sistema)", f"{r['itens']:,}".replace(",", ".")],
                ["Período", f"{_dt(r['inicio'], False)} a {_dt(r['fim'], False)}"],
                ["Conversas · contas", f"{r['conversas']} · {r['contas']}"],
                [
                    "Apagados"
                    if any(f["tipo"] in TELEMATICOS for f in self.d.fontes)
                    else "Apagados no aparelho (recuperados)",
                    str(r["apagados"] or 0),
                ],
                ["Analisados pela IA · relevantes (média ou alta)", f"{r['analisados'] or 0} · {r['relevantes'] or 0}"],
                ["Relevância alta ainda sem triagem", str(r["graves_pendentes"] or 0)],
                ["Ligações · tempo total", f"{lig['n']} · {_horas(lig['segundos'])}" if lig else "—"],
            ],
            [9, 7],
        )

        self.doc.add_heading("Volume por tipo de item", 2)
        self.barras(
            [
                (
                    ROTULO_TIPO.get(t["tipo"], t["tipo"]).capitalize(),
                    t["n"],
                    f"{t['n']}" + (f" ({t['apagados']} apag.)" if t["apagados"] else ""),
                )
                for t in v["por_tipo"]
                if t["tipo"] != "sistema"
            ]
        )

        self.doc.add_heading("Atividade por mês", 2)
        self.barras(
            [(datetime.strptime(m["mes"], "%Y-%m").strftime("%m/%Y"), m["n"], str(m["n"])) for m in v["por_mes"]],
            cor="0891B2",
        )
        if v["picos"]:
            self.p(
                "Dias com volume anormal (z-score ≥ 3): "
                + "; ".join(f"{_dt(x['dia'], False)} ({x['n']} itens)" for x in v["picos"])
                + ".",
                tam=9,
            )

        self.doc.add_heading("Período do dia", 2)
        nomes = {
            "madrugada": "Madrugada (0–6h)",
            "manha": "Manhã (6–12h)",
            "tarde": "Tarde (12–18h)",
            "noite": "Noite (18–24h)",
        }
        tot = sum(v["faixas"].values()) or 1
        fx = {k: v["faixas"].get(k, 0) for k in nomes}
        self.barras([(nomes[k], n, f"{n} ({n * 100 / tot:.0f}%)") for k, n in fx.items()], cor="7C3AED")

        if v["categorias"]:
            self.doc.add_heading("Assuntos (categorias da IA)", 2)
            self.barras(
                [
                    (rotulo_categoria(c["categoria"]), c["n"], f"{c['n']} ({c['relevancia'][3]} altas)")
                    for c in v["categorias"]
                ],
                cor="B45309",
            )

        self.doc.add_heading("Conversas mais ativas", 2)
        self.tabela(
            ["Conversa", "Itens", "Relevantes", "Período"],
            [
                [c["conversa"], c["n"], c["relevantes"], f"{_dt(c['inicio'], False)} a {_dt(c['fim'], False)}"]
                for c in v["conversas"]
            ],
            [7, 2, 2.5, 4.5],
        )

        lg = v["ligacoes"]
        if lg["resumo"]:
            self.doc.add_heading("Ligações", 2)
            dirs = {"feita": "Feitas", "recebida": "Recebidas", "outra": "Outras"}
            res = {
                "atendida": "completadas",
                "perdida": "perdidas",
                "recusada": "recusadas",
                "nao_completada": "não completadas",
            }
            self.tabela(
                ["Direção", "Resultado", "Quantidade", "Duração"],
                [
                    [dirs[x["direcao"]], res[x["resultado"]], x["n"], _horas(x["segundos"])]
                    for x in sorted(lg["resumo"], key=lambda x: -x["n"])
                ],
                [4, 4, 3, 3],
            )
            self.p(
                "Com quem mais falou por telefone (tempo total): "
                + "; ".join(f"{c['conversa']} ({c['n']}, {_horas(c['segundos'])})" for c in lg["contatos"][:8])
                + ".",
                tam=9,
            )

        if v["uf"]:
            self.doc.add_heading("Estados (DDD) dos interlocutores", 2)
            self.barras([(u["uf"], u["n"], f"{u['n']} ({u['conversas']} conv.)") for u in v["uf"]], cor="059669")

        if v["cobertura"]:
            self.doc.add_heading("Cobertura das fontes", 2)
            self.tabela(
                ["Fonte", "Primeiro item", "Último item", "Dias com itens", "Lacunas de 7+ dias"],
                [
                    [
                        c["rotulo"] or f"Fonte {c['fonte_id']}",
                        _dt(c["inicio"], False),
                        _dt(c["fim"], False),
                        c["dias_ativos"],
                        "; ".join(
                            f"{_dt(x['de'], False)} → {_dt(x['ate'], False)} ({x['dias']} d)" for x in c["lacunas"][:6]
                        )
                        or "—",
                    ]
                    for c in v["cobertura"]
                ],
                [3.5, 2.5, 2.5, 2.2, 5.3],
            )

        f = v["funil"]
        self.doc.add_heading("Andamento da análise", 2)
        self.barras(
            [
                ("Itens", f["itens"], str(f["itens"])),
                ("Com texto", f["com_texto"], str(f["com_texto"])),
                ("Classificados pela IA", f["classificados"], str(f["classificados"])),
                ("Triados pelo analista", f["triados"], str(f["triados"])),
                ("Confirmados", f["confirmados"], str(f["confirmados"])),
                ("Sustentam fatos confirmados", f["em_fatos_confirmados"], str(f["em_fatos_confirmados"])),
            ],
            cor="4B5563",
        )

        hs = v["hashes"]
        self.doc.add_heading("Integridade dos arquivos", 2)
        if self.d.conversas_filtro:
            self.p("Este quadro cobre todo o caso, não só as conversas do relatório.", italico=True, cor=CINZA, tam=9)
        self.tabela(
            ["Arquivos", "Conferem", "Divergem", "Sem hash na origem", "Sem cópia local"],
            [
                [nome, x["conferem"], x["divergem"], x["sem_hash"], x["sem_arquivo"]]
                for nome, x in (("Itens", hs["itens"]), ("Anexos", hs["anexos"]), ("Fotos de perfil", hs["fotos"]))
                if x["total"]
            ],
            [4, 2.5, 2.5, 3.5, 3.5],
        )
        self._zips_no_disco()

    def _zips_no_disco(self) -> None:
        """Zips da Apple e do Google: estão onde o caso os lê? No Google, também a comparação com o PDF."""
        if not self.d.zips:
            return
        self.p("Zips entregues pelo provedor (presença e tamanho no disco; o SHA-256 não é recalculado aqui):", tam=9)
        linhas = []
        for z in self.d.zips:
            pdf = "—"
            if z["tipo"] == "Google":
                pdf = f"{z['iguais_pdf']} de {z['internos']} iguais"
                for chave, nome in (
                    ("divergentes", "DIVERGEM"),
                    ("pendentes", "pendentes"),
                    ("sem_hash_pdf", "sem hash"),
                ):
                    if z[chave]:
                        pdf += f"; {z[chave]} {nome}"
            linhas.append(
                [f"#{z['fonte_id']} {z['tipo']}", z["total"], z["presentes"], z["ausentes"], z["tamanho_alterado"], pdf]
            )
        self.tabela(
            ["Fonte", "Zips", "Presentes", "Ausentes", "Tamanho diferente", "Internos × PDF"],
            linhas,
            [3, 1.5, 2, 2, 2.5, 5],
            tam=8,
        )

    def anexo_rostos(self, numero: str, copias: dict) -> None:
        """Cada pessoa identificada pelo rosto: recortes, grupos, quem confirmou, em que se apoiou e onde aparece."""
        h = self.doc.add_heading(f"Anexo {numero} — Reconhecimento facial", 1)
        h.paragraph_format.page_break_before = True
        escopo = (
            f"nas {len(self.d.conversas_filtro)} conversa(s) do relatório"
            if self.d.conversas_filtro
            else "em todo o caso"
        )
        par = self.p(
            f"Pessoas associadas a grupos de rostos pelo analista, {escopo}. Os recortes são os rostos "
            "mais nítidos de cada pessoa, como detectados no material (o arquivo original prevalece). "
            "Os números “#” são os dos itens em que a pessoa aparece. Pista para orientar a análise, não "
            "perícia de comparação facial.",
            tam=9,
        )
        par.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        for p in self.d.rostos:
            self.doc.add_heading(("● " if p["alvo"] else "") + p["pessoa"], 2)
            if p["amostras"]:
                t = self.doc.add_table(rows=1, cols=len(p["amostras"]))
                t.alignment = WD_TABLE_ALIGNMENT.CENTER
                for cel, a in zip(t.rows[0].cells, p["amostras"], strict=True):
                    par = cel.paragraphs[0]
                    par.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    try:
                        par.add_run().add_picture(io.BytesIO(com_jfif(a["caminho"].read_bytes())), height=Cm(3))
                    except Exception:  # recorte ilegível: fica só a legenda
                        par.add_run("(recorte ilegível)").font.size = Pt(7)
                    c = copias.get(a["rosto_id"])
                    leg = cel.add_paragraph()
                    leg.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    r = leg.add_run(
                        f"item #{a['item_id']}"
                        + (f" · {_mmss(a['tempo'])} do vídeo" if a["tempo"] is not None else "")
                        + f" · qualidade {a['qualidade']}\nSHA-256 {(a['sha256'] or '—')[:16]}…"
                        + (f"\n{c['arquivo']}" if c and c.get("arquivo") else "")
                    )
                    r.font.size, r.font.color.rgb = Pt(7), CINZA
            meta = [
                (
                    "Grupo(s)",
                    "; ".join(
                        f"{g['rotulo']} — confirmado por {g['decidido_por'] or '—'} em {_dt(g['decidido_em'])}"
                        for g in p["grupos"]
                    )
                    or "—",
                ),
                (
                    "Em que se apoiou",
                    "\n".join(
                        f"{a['tipo']}{' (' + a['detalhe'] + ')' if a['detalhe'] else ''}: {a['justificativa']}"
                        for g in p["grupos"]
                        for a in g["apoios"]
                    )
                    or "reconhecimento do analista",
                ),
                (
                    "Aparece em",
                    f"{len(p['itens'])} item(ns), {p['n_arquivos']} arquivo(s), {p['n_rostos']} "
                    "rosto(s)" + (f"; {p['n_perfis']} foto(s) de perfil" if p["n_perfis"] else ""),
                ),
            ]
            if p["itens"]:
                ids = p["itens"]
                meta.append(
                    (
                        "Itens",
                        ", ".join(f"#{i}" for i in ids[:60])
                        + (
                            f" … e mais {len(ids) - 60} (lista completa na planilha, aba Rostos)"
                            if len(ids) > 60
                            else ""
                        ),
                    )
                )
            self._meta(meta)
        if not self.d.rostos:
            self.p("Nenhuma pessoa identificada pelo rosto no escopo deste relatório.", italico=True, cor=CINZA)

    def anexo_rede(self, numero: str) -> None:
        """Cada visão salva da rede escolhida: o recorte, a figura, as comunidades e as ligações mais fortes com a
        prova; a lista completa vai em CSV na pasta do relatório."""
        h = self.doc.add_heading(f"Anexo {numero} — Rede de vínculos", 1)
        h.paragraph_format.page_break_before = True
        par = self.p(
            "Figuras e tabelas geradas pelo kinsight a partir das visões salvas pelo analista na página Rede, com os "
            "dados do caso no momento da geração (as visões guardam o recorte e a posição dos nós, não os dados). "
            "Cada nó é uma pessoa: o mesmo telefone em aplicativos e aparelhos diferentes é um nó só, a pessoa "
            "confirmada pelo analista junta os seus telefones e o titular reúne as contas do aparelho. O tamanho do "
            "nó acompanha a quantidade de itens em conversas; a espessura da linha, a quantidade de itens da ligação. "
            "As ligações “observadas” saem do material (mensagens, ligações, grupos, agenda, Pix); as marcadas “IA” "
            "foram inferidas pelo modelo de linguagem e são só sugestão. Comunidade é um agrupamento estatístico "
            "(Louvain) de quem conversa mais entre si — orienta a leitura, não prova vínculo nem associação. Cada "
            f"ligação pode ser conferida pelos {self.as_} indicados (# = número interno; UFDR/IPED = id na "
            "extração, com a fonte).",
            tam=9,
        )
        par.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        for r in self.d.rede:
            v = r["visao"]
            self.doc.add_heading(f"Visão: {v['nome']}", 2)
            if v.get("descricao"):
                self.p(v["descricao"], italico=True)
            per = r["periodo"]
            self.p(
                f"Recorte: {'; '.join(r['recorte'])}. {r['pessoas']} pessoa(s), {r['grupos']} grupo(s) e "
                f"{r['n_ligacoes']} ligação(ões)"
                + (f", {r['ia']} inferida(s) pela IA" if r["ia"] else "")
                + f"; de {_dt(per['primeiro'], False)} a {_dt(per['ultimo'], False)}. Visão salva por "
                f"{v['autor'] or '—'}, alterada em {_dt(v['alterada_em'])}.",
                tam=9,
            )
            fig = self.doc.add_paragraph()
            fig.alignment = WD_ALIGN_PARAGRAPH.CENTER
            fig.add_run().add_picture(io.BytesIO(r["figura"]), width=Cm(16.5))
            leg = (
                f"Figura — {v['nome']}. Cor "
                + ("pela comunidade (titulares na cor do tipo)" if r["cor"] == "comunidade" else "pelo tipo do nó")
                + f"; nomes dos titulares, investigados e dos nós maiores. Arquivo: {r['arquivo_figura']}."
            )
            if r["sem_posicao"]:
                leg += (
                    f" {r['sem_posicao']} nó(s) entraram na rede depois que a visão foi salva e foram posicionados "
                    "automaticamente."
                )
            self.p(leg, italico=True, cor=CINZA, tam=8).alignment = WD_ALIGN_PARAGRAPH.CENTER
            if r["comunidades"]:
                self.doc.add_heading("Comunidades", 3)
                self.tabela(
                    ["Nº", "Membros (na rede toda)", "Itens entre membros", "Principais", "Pontes (comunidades)"],
                    [
                        [
                            str(c["id"]),
                            f"{c['pessoas']} pessoa(s), {c['grupos']} grupo(s)",
                            str(c["itens"]),
                            ", ".join(x["label"] for x in c["principais"]),
                            "; ".join(f"{x['label']} ({', '.join(map(str, x['comunidades']))})" for x in c["pontes"])
                            or "—",
                        ]
                        for c in r["comunidades"]
                    ],
                    [1, 3, 2.2, 5, 5.3],
                    tam=8,
                )
            self.doc.add_heading("Ligações mais fortes", 3)
            mais = (
                f" (as {len(r['ligacoes'])} com mais itens, de {r['n_ligacoes']})"
                if r["n_ligacoes"] > len(r["ligacoes"])
                else ""
            )
            self.p(
                f"Ligações da figura{mais}, da mais forte para a mais fraca, com até três {self.as_} de prova em "
                f"ordem de tempo. Lista completa: {r['arquivo_csv']}.",
                tam=9,
            )
            self.tabela(
                ["Pessoa A", "Pessoa B", "Ligação", "Itens", "Período", f"Prova ({self.as_})"],
                [
                    [
                        x["a"],
                        x["b"],
                        x["camada"] + (" — IA, sugestão" if x["ia"] else ""),
                        str(x["n"]),
                        f"{_dt(x['primeiro'], False)} a {_dt(x['ultimo'], False)}" if x["primeiro"] else "—",
                        "\n".join(x["provas"] + ([x["detalhe"]] if x["detalhe"] else [])) or "—",
                    ]
                    for x in r["ligacoes"]
                ],
                [2.4, 2.4, 2.0, 1.0, 2.0, 6.8],
                tam=7,
            )
            self._intermediarios_rede(r["intermediarios"])
            self._sugestoes_rede(r["sugestoes"])

    def _intermediarios_rede(self, lista: list[dict]) -> None:
        """Intermediários confirmados pelo analista: quem liga blocos, aparelhos ou pessoas que não se falam."""
        if not lista:
            return
        self.doc.add_heading("Intermediários confirmados pelo analista", 3)
        par = self.p(
            "O kinsight aponta, por regra, quem ocupa posição de ligação na rede (ponte entre comunidades, conversa "
            "direta com titulares de aparelhos que não se falam, intermediação alta com poucos itens, valores em fatos "
            "extraídos pela IA); o analista confirmou as pessoas abaixo. Os sinais descrevem a posição na rede, no "
            "momento da geração, e não afirmam conduta: valem os itens das ligações.",
            tam=9,
        )
        par.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        self.tabela(
            ["Pessoa", "Sinais", "Itens", "Comunidade", "Nota do analista"],
            [
                [
                    x["pessoa"],
                    "\n".join(x["sinais"]) or "— (não aparece mais como candidata neste recorte)",
                    str(x["itens"]) if x["itens"] is not None else "—",
                    str(x["comunidade"]) if x["comunidade"] else "—",
                    (x["nota"] or "—") + f"\nConfirmado por {x['revisado_por']}",
                ]
                for x in lista
            ],
            [2.6, 6.4, 1.2, 1.8, 4.6],
            tam=7,
        )

    def _sugestoes_rede(self, sug: dict) -> None:
        """Relacionamentos e papéis prováveis sugeridos pela IA sobre as pessoas da figura."""
        if not sug["relacoes"] and not sug["papeis"]:
            return
        self.doc.add_heading("Relacionamentos e papéis sugeridos pela IA", 3)
        par = self.p(
            "Textos redigidos pelo modelo de linguagem a partir dos itens indicados (as referências que não existiam "
            "no material foram descartadas pelo kinsight; a afirmação que ficou sem item está marcada). São sugestões "
            "para orientar a leitura, não prova: valem os itens citados. O papel provável parte das descrições de "
            "relacionamento, dos dossiês e dos fatos, e das métricas da rede calculadas pelo programa."
            + (
                ""
                if all(x["revisado"] for x in sug["relacoes"] + sug["papeis"])
                else " O que não foi revisado pelo analista está marcado “não revisado”."
            ),
            tam=9,
        )
        par.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

        def situacao(x: dict) -> str:
            s = f"revisado por {x['revisado_por']}" if x["revisado"] else "não revisado"
            if x["desatualizado"]:
                s += "; o material mudou depois da geração"
            return s

        def linha(e: dict, data: bool = False) -> str:
            pre = f"{_dt(e['data'], False)}: " if data and e.get("data") else ""
            prova = " [" + "; ".join(e["provas"]) + "]" if e["provas"] else ""
            return pre + e["texto"] + (" (sem item de apoio)" if e["sem_fonte"] else prova)

        for x in sug["relacoes"]:
            p = self.doc.add_paragraph()
            nomes = p.add_run(f"{x['a']} – {x['b']}")
            nomes.bold, nomes.font.size = True, Pt(9)
            p.add_run(
                f" · natureza: {', '.join(x['naturezas']) or '—'} · {x['periodo']}"
                + (f" · amostra de {x['amostra']['usados']} de {x['amostra']['total']} itens" if x["amostra"] else "")
                + f" · {situacao(x)}"
            ).font.size = Pt(9)
            for titulo, s, data in (
                ("Síntese", "sintese", False),
                ("Natureza", "natureza", False),
                ("Marcos", "marcos", True),
                ("Assuntos", "assuntos", False),
                ("Pontos de atenção", "pontos_atencao", False),
            ):
                for e in x[s]:
                    self.p(f"{titulo}: {linha(e, data)}", tam=8).paragraph_format.left_indent = Cm(0.5)
            if x["nota"]:
                self.p(f"Nota do analista: {x['nota']}", tam=8, italico=True).paragraph_format.left_indent = Cm(0.5)
        if sug["papeis"]:
            self.tabela(
                ["Pessoa", "Papel provável", "Justificativa e prova", "O que contradiz", "Situação"],
                [
                    [
                        x["pessoa"],
                        "\n".join(f"{k['papel']} (confiança {k['confianca']})" for k in x["candidatos"]) or "—",
                        "\n".join(
                            f"{k['papel']}: {k['justificativa']}"
                            + (" (sem evidência de apoio)" if k["sem_fonte"] else "")
                            + ("\n" + "\n".join(k["provas"]) if k["provas"] else "")
                            for k in x["candidatos"]
                        )
                        or "—",
                        "\n".join(f"{k['papel']}: {k['contradiz']}" for k in x["candidatos"] if k["contradiz"]) or "—",
                        situacao(x) + (f"\nNota: {x['nota']}" if x["nota"] else ""),
                    ]
                    for x in sug["papeis"]
                ],
                [2.4, 2.6, 6.6, 3.0, 2.0],
                tam=7,
            )
