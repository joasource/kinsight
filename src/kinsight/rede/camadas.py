"""As camadas da rede (marcações, repasses, citações, fatos, Pix, agenda, respostas, membros, conteúdo, Google), os
nós e os aparelhos."""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter, defaultdict

from kinsight.identificadores.extrair import ROTULOS as ROTULO_IDENTIFICADOR
from kinsight.identificadores.extrair import exibir as exibir_identificador
from kinsight.ingest.google import cruzar
from kinsight.ingest.paths import format_phone
from kinsight.ingest.sobreposicao import telefone_da_conta
from kinsight.pipeline.analise import normalizar
from kinsight.pix import formatar_documento
from kinsight.query import Filtros, ativa
from kinsight.rede.base import _APPS, _RE_MARCACAO, TITULAR_DA_CONTA, _exibir_conta, chave_tel
from kinsight.rede.modelo import _Ocorrencia, _Rede, _remetente


def _marcacoes(r: _Rede, it: sqlite3.Row, de: str) -> None:
    """``@5527…`` no texto do grupo: quem escreveu marcou a pessoa daquele telefone."""
    if not it["texto"] or "@" not in it["texto"]:
        return
    for k in dict.fromkeys(k for t in _RE_MARCACAO.findall(it["texto"]) if (k := chave_tel(t))):
        alvo = r.ident.no_tel(k)
        if alvo != de and (e := r.aresta(de, alvo, "mencao")):
            e.somar(it, de)
            e.notas[it["id"]] = "marcou no grupo"


def _repasses(r: _Rede, passagens: dict[str, list[_Ocorrencia]], item_do_id: dict[int, sqlite3.Row]) -> None:
    """P mandou o conteúdo para A e, depois, A mandou o mesmo para D: liga P a D (com A na ponte). Vale a primeira vez
    que A recebeu o conteúdo antes de repassá-lo."""
    for ocs in passagens.values():
        if len(ocs) < 2:
            continue
        ocs.sort(key=lambda o: (o.ts, o.id))
        for s in ocs:
            a = s.de
            origem = next((o for o in ocs if o.ts < s.ts and a in o.recebeu and o.de not in (a, s.destino)), None)
            if not origem or not (e := r.aresta(origem.de, s.destino, "repasse")):
                continue
            e.n += 1
            if origem.de == e.a:
                e.ab += 1
            else:
                e.ba += 1
            e.via[a] += 1
            e.primeiro = min(e.primeiro or origem.ts, origem.ts)
            e.ultimo = max(e.ultimo or s.ts, s.ts)
            for o, nota in ((origem, "recebeu"), (s, "repassou")):
                it = item_do_id[o.id]
                if o.id not in e.notas:
                    e.itens.append(o.id)
                    e.por_tipo[it["tipo"]] += 1
                    e.conversas.add(it["conversa_id"])
                e.notas[o.id] = nota


def _citacoes(
    r: _Rede, item_do_id: dict[int, sqlite3.Row], remetente_do_item: dict[int, str], titular_do_item: dict[int, str]
) -> None:
    """IA: a mensagem de A cita a pessoa C (nome ou telefone extraído pela análise)."""
    for m in r.conn.execute("SELECT audio_id, tipo, valor FROM mencoes WHERE tipo IN ('pessoa', 'telefone')"):
        it = item_do_id.get(m["audio_id"])
        de = remetente_do_item.get(m["audio_id"])
        if not it or not de:
            continue
        if m["tipo"] == "telefone":
            alvo = r.ident.no_tel(k) if (k := chave_tel(m["valor"])) else None
            if alvo:
                r.ver_tel(alvo, m["valor"])
        elif normalizar(m["valor"]).strip() == TITULAR_DA_CONTA:
            alvo = titular_do_item[m["audio_id"]]
        else:
            alvo = r.citado(m["valor"], it["conversa_id"])
        # Na conversa individual, citar o próprio interlocutor é só falar com ele (a conversa direta já mostra).
        individual = it["conversa_id"] in r.individuais
        if not alvo or (individual and alvo in r.participantes[it["conversa_id"]]):
            continue
        if not (e := r.aresta(de, alvo, "citacao")):
            continue
        if it["id"] not in e.notas:
            e.somar(it, de)
            e.notas[it["id"]] = f"cita “{m['valor']}”"
        elif m["valor"] not in e.notas[it["id"]]:
            e.notas[it["id"]] += f", “{m['valor']}”"
        if alvo.startswith("n:"):
            r.nome(alvo, 4, m["valor"])


def _citou(
    r: _Rede, item_do_id: dict[int, sqlite3.Row], remetente_do_item: dict[int, str], so_texto: bool = False
) -> None:
    """Regra: no texto de A aparece o telefone de C (ou o CPF/CNPJ de uma pessoa cadastrada), pelos identificadores
    citados (``kinsight.identificadores``). A marcação ``@5527…`` do grupo fica em ``mencao``; citar o próprio
    interlocutor na conversa individual é só falar com ele; o identificador descartado pelo analista não entra.
    ``so_texto``: só os achados no texto da mensagem (Caso portátil sem a camada de transcrição)."""
    # Sem junção com os itens (o texto já está na linha do item, e a junção custava a primeira abertura a frio).
    descartados = {
        (d["tipo"], d["valor_norm"])
        for d in r.conn.execute("SELECT tipo, valor_norm FROM identificadores_decisoes WHERE decisao = 'descartado'")
    }
    for m in r.conn.execute(
        "SELECT i.audio_id, i.tipo, i.valor_norm, i.campo, i.inicio FROM identificadores i "
        "WHERE i.tipo IN ('telefone', 'cpf', 'cnpj')"
        + (" AND i.campo = 'texto'" if so_texto else "")
        + " ORDER BY i.audio_id, i.campo, i.inicio"
    ):
        it = item_do_id.get(m["audio_id"])
        de = remetente_do_item.get(m["audio_id"])
        if not it or not de or (m["tipo"], m["valor_norm"]) in descartados:
            continue
        # a letra antes do achado: "@5511…" é a marcação do grupo, que já está em "menção"
        i = m["inicio"]
        if m["campo"] == "texto" and i and i > 0 and (it["texto"] or "")[i - 1 : i] == "@":
            continue
        if m["tipo"] == "telefone":
            alvo = r.ident.no_tel(m["valor_norm"])
        else:
            eid = r.ident.por_documento.get(m["valor_norm"])
            alvo = r.ident.ver(f"e:{eid}") if eid else None
        individual = it["conversa_id"] in r.individuais
        if not alvo or alvo == de or (individual and alvo in r.participantes[it["conversa_id"]]):
            continue
        if not (e := r.aresta(de, alvo, "citou")):
            continue
        nota = f"escreveu {ROTULO_IDENTIFICADOR[m['tipo']]} {exibir_identificador(m['tipo'], m['valor_norm'])}"
        if it["id"] not in e.notas:
            e.somar(it, de)
            e.notas[it["id"]] = nota
        elif nota not in e.notas[it["id"]]:
            e.notas[it["id"]] += f"; {nota}"


def _fatos(r: _Rede, item_do_id: dict[int, sqlite3.Row], titular_do_item: dict[int, str]) -> None:
    """IA: o fato extraído (transação, bem, evento, vínculo) liga as partes citadas, duas a duas."""
    for ft in r.conn.execute(
        "SELECT id, tipo, descricao, valor, valor_num, partes, estado, audio_id, conversa_id FROM fatos "
        "WHERE estado != 'descartado' ORDER BY id"
    ):
        it = item_do_id.get(ft["audio_id"])
        if not it:
            continue
        partes: dict[str, str] = {}
        for nome in json.loads(ft["partes"] or "[]"):
            if not isinstance(nome, str):
                continue
            no = (
                titular_do_item[it["id"]]
                if normalizar(nome).strip() == TITULAR_DA_CONTA
                else r.citado(nome, it["conversa_id"])
            )
            if no:
                partes.setdefault(no, nome)
                if no.startswith("n:"):
                    r.nome(no, 4, nome)
        nos = sorted(partes)
        resumo = {
            "id": ft["id"],
            "tipo": ft["tipo"],
            "descricao": ft["descricao"],
            "valor": ft["valor"],
            "valor_num": ft["valor_num"],
            "estado": ft["estado"],
            "item_id": it["id"],
        }
        for x in range(len(nos)):
            for y in range(x + 1, len(nos)):
                e = r.aresta(nos[x], nos[y], "fato")
                if it["id"] not in e.notas:
                    e.somar(it, None)
                    e.notas[it["id"]] = ft["descricao"]
                e.fatos.append(resumo)
                e.valor += ft["valor_num"] or 0


def _pix(r: _Rede) -> None:
    """Telefones da rede com chave Pix: o titular financeiro (a escolha do analista vale sobre a consulta)."""
    usados = {x for e in r.arestas.values() for x in (e.a, e.b)}
    escolhidos = {x["numero"]: x for x in r.conn.execute("SELECT numero, cpf_cnpj, nome FROM pix_titular_escolhido")}
    for c in r.conn.execute(
        "SELECT p.chave, p.numero, p.cpf_cnpj, p.nome, p.instituicao, p.status FROM pix_chaves p "
        "WHERE p.numero IS NOT NULL AND p.id = (SELECT id FROM pix_chaves q WHERE q.chave = p.chave "
        "ORDER BY q.importacao_id DESC LIMIT 1)"
    ):
        k = chave_tel(c["numero"])
        no = r.ident.no_tel(k) if k else None
        if not no or no not in usados:
            continue
        esc = escolhidos.get(c["numero"])
        doc = re.sub(r"\D", "", (esc["cpf_cnpj"] if esc else c["cpf_cnpj"]) or "")
        if not doc:
            continue
        nome = (esc["nome"] if esc else c["nome"]) or formatar_documento(doc)
        eid = r.ident.por_documento.get(doc)
        titular = r.ident.ver(f"e:{eid}") if eid else f"f:{doc}"
        if titular == no or not (e := r.aresta(no, titular, "pix")):
            continue
        e.n += 1
        e.pix.append(
            {
                "chave": c["chave"],
                "nome": nome,
                "documento": formatar_documento(doc),
                "instituicao": c["instituicao"],
                "status": c["status"],
                "escolhido": bool(esc),
            }
        )
        if not eid:
            r.nome(titular, 0, nome)


def _agenda(r: _Rede, f: Filtros) -> None:
    """O titular tem a pessoa salva nos contatos do aparelho ou do aplicativo. Só entra quem já está na rede ou está
    salvo por dois titulares (a agenda inteira de cada aparelho encheria o gráfico)."""
    usados = {x for e in r.arestas.values() for x in (e.a, e.b)}
    salvos: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))  # contato → titular → nomes
    fontes_filtro = set(f.fontes_do_recorte())
    for c in r.conn.execute(
        f"""SELECT c.fonte_id, c.app, c.nome, i.tipo, i.valor FROM contatos c JOIN contato_ids i ON i.contato_id = c.id
            WHERE i.tipo IN ('telefone', 'usuario') AND {ativa("c.fonte_id")}"""
    ):
        if fontes_filtro and c["fonte_id"] not in fontes_filtro:
            continue
        titular = r.ident.titular_fonte.get(c["fonte_id"])
        app = c["app"] or "telefone"
        no = (
            r.ident.no_tel(k)
            if c["tipo"] == "telefone" and (k := chave_tel(c["valor"]))
            else r.ident.no(c["valor"], app)
            if c["tipo"] == "usuario"
            else None
        )
        if not titular or not no or no == titular:
            continue
        if c["tipo"] == "telefone":
            r.ver_tel(no, c["valor"])
        nomes = salvos[no][titular]
        if not any(x["nome"] == c["nome"] and x["app"] == app for x in nomes):
            nomes.append({"de": titular, "nome": c["nome"], "app": app})
    for no, por_titular in salvos.items():
        if no not in usados and len(por_titular) < 2:
            continue
        for titular, nomes in por_titular.items():
            e = r.aresta(titular, no, "agenda")
            e.n += 1
            if titular == e.a:
                e.ab += 1
            else:
                e.ba += 1
            com_nome = [x for x in nomes if x["nome"]]
            e.nomes.extend(com_nome or nomes[:1])
            for x in com_nome:
                r.nome(no, 2, x["nome"])


def _respostas(
    r: _Rede, respostas: list[tuple[int, int]], remetente_do_item: dict[int, str], item_do_id: dict[int, sqlite3.Row]
) -> None:
    """A respondeu B dentro de um grupo: a citada pode estar fora do recorte (vem do banco)."""
    faltam = {q for _, q in respostas if q not in remetente_do_item}
    if faltam:
        for q in r.conn.execute(
            "SELECT a.id, a.remetente, a.de_titular, a.conta_id, a.app FROM audios a WHERE a.id IN "
            "(SELECT value FROM json_each(?))",
            (json.dumps(sorted(faltam)),),
        ):
            de = _remetente(r, q, r.ident.titular_conta.get(q["conta_id"]), None)
            if de:
                remetente_do_item[q["id"]] = de
    for i, q in respostas:
        a, b = remetente_do_item.get(i), remetente_do_item.get(q)
        if a and b and (e := r.aresta(a, b, "resposta")):
            e.somar(item_do_id[i], a)


def _membros(r: _Rede, escreveu: set[tuple[str, str]]) -> None:
    """Membros dos grupos do recorte: a marca de administrador, quem nunca escreveu (o membro calado) e quem saiu ou
    foi removido antes da extração (``saiu``, pelo banco do WhatsApp; membro atual por outro lado não conta)."""
    grupos = {n for n in r.fontes if n.startswith("g:")}
    if not grupos:
        return
    atual: set[tuple[str, str]] = set()
    saidas: dict[tuple[str, str], dict] = {}
    for m in r.conn.execute(
        f"""SELECT c.jid, c.id AS conversa_id, c.app, m.identificador, m.telefone, m.nome, m.admin, m.como_saiu,
                   m.saiu_em
            FROM conversa_membros m JOIN conversas c ON c.id = m.conversa_id
            WHERE c.tipo = 'grupo' AND (m.fonte_id IS NULL OR {ativa("m.fonte_id")})"""
    ):
        g = f"g:{m['jid']}"
        if g not in grupos:
            continue
        no = r.ident.no(m["telefone"] or m["identificador"], m["app"])
        if not no:
            continue
        r.nome(no, 4, m["nome"])
        r.ver_tel(no, m["telefone"] or m["identificador"])
        if m["como_saiu"]:
            s = saidas.get((no, g))
            if s is None or (m["saiu_em"] or "") > (s["em"] or ""):
                saidas[(no, g)] = {"como": m["como_saiu"], "em": m["saiu_em"]}
        else:
            atual.add((no, g))
        admin = bool(m["admin"]) and not m["como_saiu"]  # quem saiu deixa de ser administrador
        if (no, g) in escreveu:
            if admin and (e := r.arestas.get((*sorted((no, g)), "grupo"))):
                e.admin = True
            continue
        if e := r.aresta(no, g, "membro"):
            e.conversas.add(m["conversa_id"])
            e.admin = e.admin or admin
    for (no, g), s in saidas.items():
        if (no, g) in atual:
            continue
        for camada in ("grupo", "membro"):
            if e := r.arestas.get((*sorted((no, g)), camada)):
                e.saiu = s


def _conteudo(
    r: _Rede,
    por_sha: dict[str, dict[tuple[str, ...], tuple[str, list[int]]]],
    max_direto: int,
    item_do_id: dict[int, sqlite3.Row],
    encaminhados: set[str] = frozenset(),
) -> None:
    """O mesmo arquivo em conversas de pessoas diferentes (não indica contato entre elas). O período da ligação é a
    primeira e a última vez que o arquivo aparece nas conversas das duas pontas. O arquivo encaminhado em alguma
    conversa do caso vai para ``circulacao``; cada item diz o motivo na prova."""

    def ligar(e, ids: list[int], circula: bool) -> None:
        e.itens.extend(ids)
        for i in ids:
            e.notas[i] = (
                ("encaminhado" if item_do_id[i]["encaminhada"] else "encaminhado em outra conversa")
                if circula
                else "não encaminhado"
            )

    for sha, locais in por_sha.items():
        por_no: dict[str, list[int]] = defaultdict(list)
        for no, ids in locais.values():
            por_no[no].extend(ids)
        alvos = sorted(por_no)
        if len(alvos) < 2:
            continue
        circula = sha in encaminhados
        camada = "circulacao" if circula else "conteudo"
        if len(alvos) <= max_direto:
            for x in range(len(alvos)):
                for y in range(x + 1, len(alvos)):
                    e = r.aresta(alvos[x], alvos[y], camada)
                    e.n += 1
                    ligar(e, por_no[alvos[x]][:1] + por_no[alvos[y]][:1], circula)
                    for i in por_no[alvos[x]] + por_no[alvos[y]]:
                        e.datar(item_do_id[i]["ts_local"])
            continue
        h = f"h:{sha}"
        rotulo = f"Arquivo {'encaminhado ' if circula else ''}em {len(alvos)} conversas"
        r.nos[h] = {"id": h, "tipo": "conteudo", "label": rotulo, "sha256": sha}
        for no in alvos:
            e = r.aresta(h, no, camada)
            e.n += len(por_no[no])
            ligar(e, por_no[no], circula)
            for i in por_no[no]:
                e.datar(item_do_id[i]["ts_local"])


def _motivo(texto: str, valor: str | None = None, oficio: str | None = None, fonte_id: int | None = None) -> dict:
    """Por que a conta ou o aparelho do Google se liga ao outro nó: o texto, o valor que bateu (telefone, e-mail, IMEI
    ou Android ID), o ofício e a fonte de onde veio o dado."""
    return {"texto": texto, "valor": valor, "oficio": oficio, "fonte_id": fonte_id}


def _google(r: _Rede, f: Filtros) -> None:
    """Contas Google (``gc:<ID da conta>``) e aparelhos Android (``ad:<Android ID>``) dos retornos do Google, na camada
    ``google`` (sem itens: cada ligação diz o motivo). Ligam-se entre si (o aparelho da conta, pela ficha, pelo nome dos
    arquivos ou pelo IMEI consultado num ofício; a conta cuja recuperação é o e-mail de outra) e ao resto da rede: à
    pessoa que já está nela pelo telefone da conta ou de recuperação (a regra do Pix), à pessoa confirmada com o e-mail,
    ao titular do aparelho extraído por UFDR com o mesmo IMEI e ao titular das conversas do próprio retorno.

    **Entra só o que toca o resto da rede**: o pedaço só de Google (a conta com o aparelho dela, o aparelho de dois
    chips que nenhuma conta usa) fica fora, e está em Retornos do Google. É aviso, nada é juntado: a conta não vira a
    pessoa, e fica fora das comunidades, dos caminhos, da intermediação e da IA. Respeita o filtro de fontes."""
    filtro = set(f.fontes_do_recorte())

    def no_filtro(fid: int) -> bool:
        return not filtro or fid in filtro

    ancoras = {x for e in r.arestas.values() for x in (e.a, e.b)}
    ancoras |= set(r.ident.titular_conta.values()) & set(r.fontes)
    nos: dict[str, dict] = {}
    motivos: dict[tuple[str, str], list[dict]] = defaultdict(list)
    contas: dict[int, str] = {}  # fonte Google → nó da conta
    email_da_fonte: dict[int, str] = {}
    conta_do_email: dict[str, str] = {}

    def ligar(x: str, y: str, m: dict) -> None:
        par = (x, y) if x < y else (y, x)
        if m not in motivos[par]:
            motivos[par].append(m)

    def aparelho(android: str) -> dict:
        no = f"ad:{android}"
        return nos.setdefault(no, {"tipo": "aparelho_android", "android_id": android, "imeis": {}, "oficios": set()})

    def imei(a: dict, valor: str) -> None:
        if (k := cruzar.imei14(valor)) and len(valor) > len(a["imeis"].get(k, "")):
            a["imeis"][k] = valor

    fontes = [(fl, par) for fl, par in cruzar.fontes_google(r.conn) if no_filtro(fl["id"])]
    repetidos = Counter((par.get("email") or "").casefold() for _, par in fontes)
    for fl, par in fontes:
        email = par.get("email") or (par.get("conta") or {}).get("email") or fl["rotulo"] or f"Fonte {fl['id']}"
        gaia = str(par.get("gaia") or "").strip()
        no = f"gc:{gaia or 'fonte-' + str(fl['id'])}"
        conta = nos.setdefault(no, {"tipo": "conta_google", "email": email, "id_google": gaia or None, "fontes": set()})
        conta["fontes"].add(fl["id"])
        if repetidos[email.casefold()] > 1 and gaia:  # o mesmo e-mail em duas contas (uma apagada e recriada)
            conta["label"] = f"{email} (ID {gaia})"
        contas[fl["id"]], email_da_fonte[fl["id"]] = no, email
        if "@" in email:
            conta_do_email.setdefault(email.strip().casefold(), no)
        androids = [(str(ap.get("android_id") or "").strip(), ap) for ap in par.get("aparelhos") or []]
        androids += [(str(x).strip(), {}) for x in par.get("android_ids") or []]
        for android, ap in androids:
            if not android:
                continue
            a = aparelho(android)
            a.setdefault("fontes", set()).add(fl["id"])
            a["modelo"] = a.get("modelo") or ap.get("modelo")
            for v in ap.get("imeis") or []:
                imei(a, str(v))
            texto = f"aparelho (Android ID {android}) no retorno da conta Google {email}"
            ligar(no, f"ad:{android}", _motivo(texto, android, None, fl["id"]))
    for consultas in cruzar.imeis_consultados(r.conn).values():
        for c in consultas:
            if not c["android_id"]:
                continue
            a = aparelho(c["android_id"])
            imei(a, c["valor"])
            a["oficios"].add(c["oficio"])
            if c["fonte_id"] in contas:
                # a frase dos identificadores citados e de Retornos do Google, com o IMEI
                texto = cruzar.rotulo_consulta(c | {"email": email_da_fonte[c["fonte_id"]]})
                texto = texto.replace("IMEI consultado", f"IMEI {c['valor']} consultado", 1)
                m = _motivo(texto, c["valor"], c["oficio"], c["fonte_id"])
                ligar(contas[c["fonte_id"]], f"ad:{c['android_id']}", m)

    # o que liga ao resto da rede (e uma conta à outra)
    pessoas_email: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for x in r.conn.execute(
        "SELECT i.valor_norm, e.id, e.nome FROM entidade_ids i JOIN entidades e ON e.id = i.entidade_id "
        "WHERE i.tipo = 'email' AND i.estado = 'confirmado' AND e.estado = 'ativa' ORDER BY e.id"
    ):
        pessoas_email[(x["valor_norm"] or "").strip().casefold()].append((x["id"], x["nome"]))
    for v in cruzar.valores_contas(r.conn):
        if not (gc := contas.get(v.fonte_id)):
            continue
        if v.tipo == "telefone":
            if (alvo := r.ident.no_tel(chave_tel(v.valor) or v.chave)) in ancoras:
                ligar(gc, alvo, _motivo(v.rotulo, v.valor, None, v.fonte_id))
            continue
        if v.papel != "email_conta" and (outra := conta_do_email.get(v.chave)) and outra != gc:
            texto = f"{v.rotulo} é a conta Google {nos[outra]['email']}"
            ligar(gc, outra, _motivo(texto, v.valor, None, v.fonte_id))
        for eid, nome in pessoas_email.get(v.chave, ()):
            if (alvo := r.ident.ver(f"e:{eid}")) in ancoras:
                ligar(gc, alvo, _motivo(f"{v.rotulo}, e-mail confirmado de {nome}", v.valor, None, v.fonte_id))
    for fid, gc in contas.items():
        if (t := r.ident.titular_fonte.get(fid)) in ancoras:
            ligar(
                gc,
                t,
                _motivo(f"titular das conversas do retorno da conta Google {email_da_fonte[fid]}", None, None, fid),
            )
    ufdr = cruzar.imeis_ufdr(r.conn)
    for no, a in nos.items():
        for k, valor in sorted(a.get("imeis", {}).items()):
            for x in ufdr.get(k, ()):
                if no_filtro(x["fonte_id"]) and (t := r.ident.titular_fonte.get(x["fonte_id"])) in ancoras:
                    ligar(no, t, _motivo(f"IMEI {valor} é do {cruzar.rotulo_ufdr(x)}", valor, None, x["fonte_id"]))

    # só os pedaços do Google que tocam o resto da rede
    pai = {no: no for no in nos}

    def raiz(x: str) -> str:
        while pai[x] != x:
            pai[x] = pai[pai[x]]
            x = pai[x]
        return x

    for x, y in motivos:
        if x in nos and y in nos and (a := raiz(x)) != (b := raiz(y)):
            pai[max(a, b)] = min(a, b)
    ancorados = {raiz(x if x in nos else y) for x, y in motivos if (x in nos) != (y in nos)}
    ficam = {no for no in nos if raiz(no) in ancorados}
    for (x, y), ms in sorted(motivos.items()):
        if any(p in nos and p not in ficam for p in (x, y)):
            continue
        e = r.aresta(x, y, "google")
        e.google = sorted(ms, key=lambda m: (m["texto"], m["valor"] or ""))
        e.n = len(e.google)
    for no in sorted(ficam):
        d = nos[no]
        base = {"id": no, "titular": False, "alvo": False, "entidade_id": None, "sugestao": None, "telefones": []}
        if d["tipo"] == "conta_google":
            r.nos[no] = base | {
                "tipo": "conta_google",
                "label": d.get("label") or d["email"],
                "fontes": sorted(d["fontes"]),
                "email": d["email"],
                "id_google": d["id_google"],
            }
        else:
            android = d["android_id"]
            r.nos[no] = base | {
                "tipo": "aparelho_android",
                "label": d.get("modelo") or f"Android …{android[-4:]}",
                "fontes": sorted(d.get("fontes", ())),
                "android_id": android,
                "imeis": [d["imeis"][k] for k in sorted(d["imeis"])],
                "oficios": sorted(d["oficios"]),
            }


def _nos(r: _Rede) -> None:
    titulares = set(r.ident.titular_conta.values())
    usados = {x for e in r.arestas.values() for x in (e.a, e.b)}
    ents = {f"e:{e.id}": e for e in r.ident.entidades.values()}
    for cid, no in r.ident.titular_conta.items():
        c = r.ident.contas[cid]
        r.nome(no, 0, c["rotulo"])
        r.nome(no, 3, c["nome"])
        r.ver_tel(no, telefone_da_conta(c["numero"]))
    rotulos_fonte = dict(r.conn.execute("SELECT id, rotulo FROM fontes").fetchall())
    _aparelhos(r, rotulos_fonte)
    # em ordem fixa: a ordem de um conjunto muda a cada processo, e a lista de nós saía diferente sem nada ter mudado
    for no in sorted(usados | (titulares & set(r.fontes))):
        if no in r.nos:
            continue
        d: dict = {"id": no, "titular": no in titulares, "alvo": False, "entidade_id": None, "sugestao": None}
        if no.startswith("g:"):
            d["tipo"] = "grupo"
        elif no.startswith("n:"):
            d["tipo"] = "citado"
        elif no.startswith("f:"):
            d |= {"tipo": "financeiro", "documento": formatar_documento(no[2:])}
        else:
            d["tipo"] = "titular" if no in titulares else "pessoa"
        if no.startswith("a:"):
            d["aparelho"] = int(no[2:])
            juntadas = {x for x, a in r.ident.alias.items() if a == no}
            e = ents.get(next(iter(juntadas))) if len(juntadas) == 1 else None
            if e:  # o aparelho é de uma pessoa só confirmada: o nome dela
                d |= {"entidade_id": e.id, "alvo": e.alvo}
            label = e.nome if e else rotulos_fonte.get(int(no[2:])) or f"Aparelho {no[2:]}"
        elif e := ents.get(no):
            d |= {"entidade_id": e.id, "alvo": e.alvo}
            label = e.nome
        else:
            label = _melhor_nome(r.nomes.get(no))
            if no.startswith("t:") and (s := r.ident.sugerida.get(no[2:])):
                d["sugestao"] = {"entidade_id": s.id, "nome": s.nome}
        tels = sorted(r.telefones.get(no, ()))
        if not label and d["tipo"] == "titular":
            rot = [rotulos_fonte.get(f) for f in sorted(r.fontes[no]) if rotulos_fonte.get(f)]
            label = f"Titular — {rot[0]}" if rot else None
        if not label:
            label = format_phone(tels[0]) if tels else no.split(":", 1)[1].split("@")[0]
            if d["tipo"] == "grupo":
                label = "Grupo " + label[-8:]
        d["label"] = label
        d["telefones"] = [format_phone(t) for t in tels]
        d["fontes"] = sorted(r.fontes.get(no, ()))
        r.nos[no] = d


def _aparelhos(r: _Rede, rotulos_fonte: dict[int, str]) -> None:
    """Cada aparelho com as suas contas, os nós em que elas ficam sem juntar e o estado de cada uma nesta rede (o que
    o analista pode juntar, separar ou ocultar)."""
    ident = r.ident
    ents = ident.entidades
    for f, contas in sorted(ident.contas_fonte.items()):
        linhas = []
        for cid, itens in sorted(contas.items(), key=lambda kv: -kv[1]):
            if cid not in ident.contas:  # arquivos do aparelho: não é conta de conversa
                continue
            c, no = ident.contas[cid], ident.separado[cid]
            if no.startswith("e:") and (e := ents.get(int(no[2:]))):
                rotulo = e.nome
            elif tel := telefone_da_conta(c["numero"]):
                rotulo = format_phone(tel) or tel
            else:
                rotulo = c["rotulo"] or _exibir_conta(c["numero"])
            app = _APPS.get(c["app"] or "whatsapp", c["app"])
            linhas.append(
                {
                    "conta_id": cid,
                    "conta": f"{app} {_exibir_conta(c['numero'])}",
                    "itens": itens,
                    "no": no,
                    "rotulo": rotulo,
                    "estado": ident.estado_conta(cid),
                }
            )
        if linhas:
            r.aparelhos.append(
                {
                    "fonte_id": f,
                    "rotulo": rotulos_fonte.get(f) or f"Fonte {f}",
                    "contas": linhas,
                    "nos": len({x["no"] for x in linhas}),
                    "junto": f in ident.juntados,
                    "no": f"a:{f}" if f in ident.juntados else None,
                }
            )


def _melhor_nome(nomes: Counter | None) -> str | None:
    if not nomes:
        return None
    (_, nome), _n = min(nomes.items(), key=lambda kv: (kv[0][0], -kv[1]))
    return nome
