"""Seções da análise: pessoas, dossiês, fatos, linha do tempo, fios e temas."""

from __future__ import annotations

import re

from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt

from kinsight.export.relatorio.coleta import partes_texto, rotulo_fato
from kinsight.export.relatorio.documento.base import (
    CINZA,
    _Base,
    _brl,
    _dt,
)
from kinsight.identificadores import ITENS_NO_RELATORIO
from kinsight.identificadores import ROTULOS as ROTULOS_IDENTIFICADOR


class _Analise(_Base):
    _max_itens_id = ITENS_NO_RELATORIO

    def pessoas(self) -> None:
        self.doc.add_heading("2. Pessoas e entidades", 1)
        if not self.d.pessoas:
            self.p("Nenhuma pessoa cadastrada.", italico=True, cor=CINZA)
            self.identificadores_citados()
            return
        self.tabela(
            ["Nome", "Tipo", "Identificadores confirmados", "Descrição", "Citações"],
            [
                [
                    ("● " if e["alvo"] else "") + e["nome"],
                    e["tipo"],
                    "; ".join(e["identificadores"]) or "—",
                    e["descricao"] or "",
                    e["citacoes"],
                ]
                for e in self.d.pessoas
            ],
            [4, 1.8, 4.5, 5, 1.5],
            tam=8,
        )
        self.p("● = investigado (alvo).", tam=8, cor=CINZA)
        self.identificadores_citados()

    def identificadores_citados(self) -> None:
        ids = self.d.identificadores
        if not ids:
            return
        self.doc.add_heading("Identificadores citados", 2)
        par = self.p(
            "Telefones, documentos, chaves PIX, e-mails, placas e outros identificadores citados no texto das "
            "mensagens, nas transcrições e no texto lido das mídias, achados por regra (CPF e CNPJ só com dígito "
            "verificador válido; telefones com DDD existente) e confirmados um a um pelo analista. As contagens "
            "contam cada mensagem uma vez; “ligado a” é o que o próprio material diz do identificador (conta, "
            "conversa, participante de grupo, agenda, chave PIX consultada, pessoa cadastrada). Os itens indicados "
            f"(até {self._max_itens_id} por identificador, os primeiros no tempo) estão no Anexo I.",
            tam=9,
        )
        par.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        self.tabela(
            ["Tipo", "Identificador", "Itens · conversas · fontes", "Ligado a", "Itens (#)", "Nota"],
            [
                [
                    ROTULOS_IDENTIFICADOR.get(x["tipo"], x["tipo"]),
                    x["exibir"],
                    f"{x['itens']} · {x['conversas']} · {x['fontes']}",
                    "; ".join(g["rotulo"] for g in x["ligacoes"])
                    + (
                        f" (e mais {x['ligacoes_total'] - len(x['ligacoes'])})"
                        if x["ligacoes_total"] > len(x["ligacoes"])
                        else ""
                    )
                    or "—",
                    ", ".join(f"#{i}" for i in x["itens_ids"]),
                    x["nota"] or "",
                ]
                for x in ids
            ],
            [2.2, 3.4, 2.2, 4.4, 2.6, 2.2],
            tam=7.5,
        )

    def dossies(self) -> None:
        self.doc.add_heading("3. Dossiês por conversa", 1)
        if not self.d.dossies:
            self.p("Nenhum dossiê no escopo.", italico=True, cor=CINZA)
            return
        for i, ds in enumerate(self.d.dossies, 1):
            c, dd = ds["conversa"], ds["dossie"]
            self.doc.add_heading(f"3.{i} {c['nome'] or 'Conversa #' + str(c['id'])}", 2)
            periodo = re.sub(r"(\d{4})-(\d{2})-(\d{2})", r"\3/\2/\1", dd.get("periodo") or "")
            meta = self.p(
                f"{periodo} · {ds['itens']} {self.as_} relevantes · redigido em "
                f"{_dt(ds['gerado_em'])} ({ds['modelo']})",
                tam=9,
                cor=CINZA,
            )
            if ds.get("revisado_por"):
                meta.add_run(f" · revisado por {ds['revisado_por']} em {_dt(ds['revisado_em'])}").font.size = Pt(9)
            else:
                self.marca(meta, " · dossiê não revisado pelo analista")
            if ds.get("desatualizado"):
                self.marca(meta, " · a triagem mudou depois da redação")
            if self.d.marcar_ajustes and c["id"] in self.d.conversas_ajustadas:
                self.marca(meta, " · conversa com dados ajustados pelo administrador (ver Anexo III)")
            if ds.get("nota"):
                self.p(f"Nota do analista: {ds['nota']}", italico=True)
            for e in dd["sintese"]:
                par = self.p(e["texto"])
                par.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                self.refs(par, e["audios"])
                if e.get("sem_fonte"):
                    self.marca(par, f" (sem {self.a} de apoio)")
            if dd["pessoas"]:
                self.doc.add_heading("Pessoas e papéis", 3)
                for pz in dd["pessoas"]:
                    par = self.p(estilo="List Bullet")
                    ident = pz.get("identificacao") or {}
                    nome = pz["nome"]
                    if ident.get("entidade") and ident["entidade"] != nome:
                        nome += f" ({ident['entidade']}{'' if ident.get('estado') == 'confirmado' else '?'})"
                    par.add_run(nome).bold = True
                    par.add_run(f" — {pz['papel']}")
                    self.refs(par, pz["audios"])
            if dd["cronologia"]:
                self.doc.add_heading("Cronologia", 3)
                self.tabela(
                    ["Data", "Acontecimento", f"{self.As}"],
                    [
                        [
                            _dt(e.get("data"), hora=False),
                            e["texto"] + (f" (sem {self.a} de apoio)" if e.get("sem_fonte") else ""),
                            ", ".join(f"#{a}" for a in e["audios"]),
                        ]
                        for e in dd["cronologia"]
                    ],
                    [2.2, 11.5, 3],
                )
            if dd["pontos_atencao"]:
                self.doc.add_heading("Pontos de atenção", 3)
                for e in dd["pontos_atencao"]:
                    par = self.p(e["texto"], estilo="List Bullet")
                    self.refs(par, e["audios"])

    def fatos(self) -> None:
        self.doc.add_heading("4. Fatos", 1)
        if not self.d.fatos:
            self.p("Nenhum fato no escopo.", italico=True, cor=CINZA)
            return
        soma = sum(f["valor_num"] or 0 for f in self.d.fatos if f["tipo"] == "transacao")
        if soma:
            self.p(
                f"Soma dos valores interpretados nas transações: R$ {_brl(soma)} (valores ditos nos {self.as_}; "
                "podem se repetir entre fatos e não representam movimentação comprovada).",
                tam=9,
                cor=CINZA,
            )
        for n, tipo in enumerate(("transacao", "bem", "vinculo", "evento"), 1):
            fs = [f for f in self.d.fatos if f["tipo"] == tipo]
            if not fs:
                continue
            self.doc.add_heading(f"4.{n} {rotulo_fato(tipo)}s" if tipo != "bem" else f"4.{n} Bens", 2)
            linhas = []
            for f in fs:
                desc = f["descricao"]
                if f["trecho"]:
                    desc += f"\n“{f['trecho']}”" + ("" if f["trecho_confere"] else " [citação não confere]")
                linhas.append(
                    [
                        _dt(f["data_audio"], hora=False),
                        desc,
                        f["valor"] or "",
                        partes_texto(f["partes"]),
                        (f["conversa"] or {}).get("nome") or "",
                        f"#{f['audio_id']}",
                        "confirmado" if f["estado"] == "confirmado" else "não revisado",
                    ]
                )
            self.tabela(
                ["Data", "Fato", "Valor", "Partes", "Conversa", self.A, "Situação"],
                linhas,
                [1.8, 6.2, 1.8, 2.5, 2.2, 1.3, 1.6],
                tam=8,
            )

    def linha_do_tempo(self) -> None:
        self.doc.add_heading("5. Linha do tempo", 1)
        if not self.d.linha_do_tempo:
            self.p("Sem eventos no escopo.", italico=True, cor=CINZA)
            return
        self.p(
            f"Fatos datados pelo {self.a} de origem e {self.as_} de relevância 3 sem fato extraído.", tam=9, cor=CINZA
        )
        linhas = []
        for e in self.d.linha_do_tempo:
            tipo = rotulo_fato(e["subtipo"]) if e["tipo"] == "fato" else f"{self.A} (relevância 3)"
            texto = e["texto"] + (f" — {e['valor']}" if e.get("valor") else "")
            if e["tipo"] == "fato" and e.get("estado") != "confirmado":
                texto += " (não revisado)"
            linhas.append([_dt(e["ts_local"]), tipo, texto, e["conversa"] or "", f"#{e['audio_id']}"])
        self.tabela(["Data/hora", "Tipo", "Evento", "Conversa", self.A], linhas, [2.6, 2.2, 7.6, 2.7, 1.5], tam=8)

    def fios(self) -> None:
        self.doc.add_heading("6. Assuntos pendentes (fios abertos)", 1)
        if not self.d.fios:
            self.p("Nenhum fio pendente no escopo.", italico=True, cor=CINZA)
            return
        self.p(f"Assuntos que continuavam pendentes no último {self.a} analisado de cada conversa.", tam=9, cor=CINZA)
        self.tabela(
            ["Assunto", "Conversa", "Surgiu em", "Situação", self.A],
            [
                [
                    f["texto"] + (f"\nNota: {f['nota']}" if f.get("nota") else ""),
                    f["conversa"] or "",
                    _dt(f["inicio"], hora=False),
                    "acompanhar" if f["estado"] == "acompanhar" else "não revisado",
                    f"#{f['audio_inicio']}" if f["audio_inicio"] else "",
                ]
                for f in self.d.fios
            ],
            [8, 3, 2.2, 2, 1.5],
            tam=8,
        )

    def temas(self) -> None:
        if not self.d.temas:
            return
        self.doc.add_heading("7. Temas", 1)
        self.p(
            f"{self.As} relevantes agrupados automaticamente por semelhança de conteúdo; nomes sugeridos pela IA, "
            "salvo os definidos pelo analista.",
            tam=9,
            cor=CINZA,
        )
        self.tabela(
            ["Tema", "Descrição", f"{self.As}", "Conversas", "Período"],
            [
                [
                    t["nome"] + (" (IA)" if t["nome_origem"] == "llm" else ""),
                    t["descricao"] or "",
                    t["n_audios"],
                    t["conversas"],
                    f"{_dt(t['inicio'], False)} – {_dt(t['fim'], False)}",
                ]
                for t in self.d.temas
            ],
            [3.5, 7, 1.5, 1.7, 3.3],
            tam=8,
        )
