"""Os dados de cada módulo do pacote."""

from __future__ import annotations

import dataclasses
import sqlite3
from collections.abc import Callable
from pathlib import Path

from kinsight import marcadores as mk
from kinsight.casos import ConfigCaso
from kinsight.export.leitor import midia_pacote as mp
from kinsight.export.leitor.recorte import Recorte

from . import acervos as modulo_acervos
from . import biometria as modulo_biometria
from . import biometria_grupos as modulo_grupos
from . import contatos as modulo_contatos
from . import cruzamento as modulo_cruzamento
from . import emails as modulo_emails
from . import financeiro as modulo_financeiro
from . import identificadores as modulo_identificadores
from . import mascaras
from . import painel as modulo_painel
from . import pessoas as modulo_pessoas
from . import rede as modulo_rede
from . import sintese as modulo_sintese
from .conversas import Passada
from .escrita import Escritor, carga_js, dados_js


def _rotulos_fonte(conn: sqlite3.Connection, ids: list[int]) -> dict[int, str]:
    """O rótulo das fontes (aparelhos) que têm item no pacote, para a faceta de aparelho do Explorador."""
    if not ids:
        return {}
    marcas = ",".join("?" * len(ids))
    return {
        x["id"]: x["rotulo"] or f"fonte #{x['id']}"
        for x in conn.execute(f"SELECT id, rotulo FROM fontes WHERE id IN ({marcas})", ids)
    }


@dataclasses.dataclass
class DadosModulos:
    """O que os módulos deixam para a casca e o manifesto."""

    scripts_dados: object
    painel_abas: object
    sintese_abas: object
    contatos_total: object
    emails_resumo: object
    rede_total: object
    cruzamento_resumo: object
    biometria_resumo: object
    grupos_resumo: object
    explorador_total: object
    dados_pessoas: object
    total_ident: object


def escrever_modulos(
    conn: sqlite3.Connection,
    config: ConfigCaso,
    esc: Escritor,
    pasta: Path,
    p: Passada,
    *,
    mods: list,
    r: Recorte,
    r_email: Recorte,
    alvos: list[int],
    ids_todos: list[int],
    conversas: list[int] | None,
    modo: str,
    acessos: bool,
    emails_html: bool,
    emails_eml: bool,
    etapa: Callable[[str, int | None], None] | None,
) -> DadosModulos:
    """Os arquivos de dados de cada módulo escolhido, só com o que ficou no recorte."""

    def _etapa(n: str, total: int | None = None) -> None:
        if etapa:
            etapa(n, total)

    copias = p.copias
    indice_itens = p.indice_itens
    indice_hashes = p.indice_hashes
    tabela_itens = p.tabela_itens
    ids_itens = p.ids_itens
    nomes_conversa = p.nomes_conversa
    itens_email = p.itens_email
    anexos_email = p.anexos_email
    scripts_dados: list[str] = []
    painel_abas: list[str] = []
    dados_pessoas: dict = {}
    dados_ident: dict = {}
    total_ident: tuple[int, int] | None = None
    sintese_abas: list[str] = []
    if any(m.chave == "painel" for m in mods):
        _etapa("Calculando o Painel")
        dados_painel, painel_abas = modulo_painel.gerar(conn, config, ids_itens, r)
        esc.texto("dados/painel.js", dados_js(dados_painel))
        scripts_dados.append("dados/painel.js")

    chaves_mods = {m.chave for m in mods}
    parcial = bool(r.filtra_mensagens() or conversas or len(alvos) < len(ids_todos))  # o pacote não é o caso inteiro
    pessoas_ids: set[int] = set()
    if "pessoas" in chaves_mods:
        _etapa("Montando as pessoas")
        dados_pessoas = modulo_pessoas.gerar(conn, ids_itens, r, parcial)
        pessoas_ids = {int(k.rsplit("/", 1)[1]) for k in dados_pessoas if k != "/entidades"}
        perfis = {k: v for k, v in dados_pessoas.items() if k != "/entidades"}
        carga = {k: f"dados/pessoas/{k.rsplit('/', 1)[1]}.js" for k in perfis}
        for k, arq in carga.items():
            esc.texto(arq, dados_js({k: perfis[k]}))
        esc.texto("dados/pessoas.js", dados_js({"/entidades": dados_pessoas["/entidades"]}) + carga_js(carga))
        scripts_dados.append("dados/pessoas.js")

    if "identificadores" in chaves_mods:
        _etapa("Montando os identificadores")
        dados_ident = modulo_identificadores.gerar(
            conn, ids_itens, set(alvos), r, pessoas_ids, "financeiro" in chaves_mods and not parcial
        )
        total_ident = (
            dados_ident["/identificadores"]["total"],
            len(dados_ident["/identificadores"]["identificadores"]),
        )
        esc.texto("dados/identificadores.js", dados_js(dados_ident))
        scripts_dados.append("dados/identificadores.js")

    if "financeiro" in chaves_mods:
        _etapa("Montando o financeiro")
        numeros = modulo_financeiro.numeros_das_conversas(conn, alvos) if parcial else None
        esc.texto("dados/financeiro.js", dados_js(modulo_financeiro.gerar(conn, numeros)))
        scripts_dados.append("dados/financeiro.js")

    if any(m.chave == "sintese" for m in mods):
        _etapa("Montando a síntese")
        dados_sintese, detalhes, sintese_abas = modulo_sintese.gerar(
            conn, set(ids_itens), r, None if parcial else set(alvos)
        )
        carga = {}
        for k, v in detalhes.items():  # /sintese/temas/12 → dados/sintese/tema-12.js (lido quando a aba abre o tema)
            _, tipo, n = k.rsplit("/", 2)
            carga[k] = f"dados/sintese/{ {'temas': 'tema', 'dossies': 'dossie'}[tipo] }-{n}.js"
            esc.texto(carga[k], dados_js({k: v}))
        esc.texto("dados/sintese.js", dados_js(dados_sintese) + (carga_js(carga) if carga else ""))
        scripts_dados.append("dados/sintese.js")

    contatos_total: dict[str, int] | None = None
    if "contatos" in chaves_mods:
        _etapa("Montando contatos, ligações e apagados")
        dados_contatos, contatos_total = modulo_contatos.gerar(
            conn, ids_itens, set(alvos), nomes_conversa, parcial, r.transcricao_inteira
        )
        carga = {}
        for k, v in dados_contatos.items():  # cada lista em arquivo próprio, lida quando a aba a abre
            carga[k] = f"dados/contatos/{k.rsplit('/', 1)[1]}.js"
            esc.texto(carga[k], dados_js({k: v}))
        esc.texto("dados/contatos.js", carga_js(carga))
        scripts_dados.append("dados/contatos.js")

    emails_resumo: dict | None = None
    if "emails" in chaves_mods:
        _etapa("Montando os e-mails")
        carga = {}

        def gravar_html(arq: str, chave: str, conteudo: dict) -> None:
            carga[chave] = arq
            esc.texto(arq, dados_js({chave: conteudo}))

        dados_emails, arquivos_emails, emails_resumo = modulo_emails.gerar(
            conn,
            itens_email,
            r_email,
            pasta=pasta,
            anexos=anexos_email,
            com_eml=emails_eml,
            gravar_html=gravar_html if emails_html else None,
            etapa=etapa,
        )
        for arq, conteudo in arquivos_emails.items():  # a lista e cada bloco de fios, lidos quando a página os pede
            chave = (
                "/portatil/emails"
                if arq == modulo_emails.ARQUIVO_LISTA
                else f"/portatil/emails/bloco/{arq.rsplit('/', 1)[1][1:-3]}"
            )
            carga[chave] = arq
            esc.texto(arq, dados_js({chave: conteudo}))
        esc.texto("dados/emails.js", dados_js(dados_emails) + carga_js(carga))
        scripts_dados.append("dados/emails.js")

    rede_total: dict[str, int] | None = None
    if "rede" in chaves_mods:
        _etapa("Montando a rede de vínculos")
        dados_rede, redes, rede_total = modulo_rede.gerar(conn, config.timezone, ids_itens, r, parcial)
        carga = {k: f"dados/rede/{k.rsplit('#', 1)[1]}.js" for k in redes}
        for k, v in redes.items():  # cada rede em arquivo próprio, lido quando a página a pede
            esc.texto(carga[k], dados_js({k: v}))
        esc.texto("dados/rede.js", dados_js(dados_rede) + carga_js(carga))
        scripts_dados.append("dados/rede.js")

    cruzamento_resumo: dict | None = None
    if "cruzamento" in chaves_mods:
        _etapa("Cruzando as fontes")
        dados_cruz, cruzamento_resumo = modulo_cruzamento.gerar(
            conn, config.timezone, ids_itens, parcial, "explorador" in chaves_mods, r, acessos
        )
        carga = {}
        # listas grandes: arquivo próprio, só lido quando a Análise pede o "No mesmo momento"
        for chave, arq in (("/portatil/momento", "dados/momento.js"), ("/portatil/acessos", "dados/acessos.js")):
            if chave in dados_cruz:
                carga[chave] = arq
                esc.texto(arq, dados_js({chave: dados_cruz.pop(chave)}))
        esc.texto("dados/cruzamento.js", dados_js(dados_cruz) + (carga_js(carga) if carga else ""))
        scripts_dados.append("dados/cruzamento.js")

    biometria_resumo: dict | None = None
    if "biometria" in chaves_mods:
        _etapa("Montando vozes e rostos")
        dados_bio, biometria_resumo = modulo_biometria.gerar(
            conn, ids_itens, pasta, copias if modo != mp.NENHUMA else None, nomes_conversa
        )
        esc.texto("dados/biometria.js", dados_js(dados_bio))
        scripts_dados.append("dados/biometria.js")

    grupos_resumo: dict | None = None
    quais = tuple(c for c in ("rostos", "vozes") if c in chaves_mods)
    if quais:
        _etapa("Montando os grupos de rostos e de vozes")
        arquivos, carga, grupos_resumo = modulo_grupos.gerar(
            conn,
            ids_itens,
            pasta,
            copias if modo != mp.NENHUMA else None,
            nomes_conversa,
            quais,
            parcial=parcial,
            triagem=r.tem("triagem"),
        )
        principal = arquivos.pop("dados/biometria-grupos.js")
        for arq, dados in arquivos.items():
            esc.texto(arq, dados_js(dados))
        esc.texto("dados/biometria-grupos.js", dados_js(principal) + carga_js(carga))
        scripts_dados.append("dados/biometria-grupos.js")

    explorador_total: int | None = None
    if tabela_itens:
        _etapa("Montando o Explorador")
        marcadores_caso = {m["nome"]: m for m in mk.listar(conn)} if r.tem("marcadores") else {}
        meta, blocos = tabela_itens.saida(_rotulos_fonte(conn, tabela_itens.fontes()), marcadores_caso)
        meta["marcadores_paleta"] = list(mk.PALETA) if meta["marcadores"] else []
        explorador_total = meta["total"]
        carga = {}
        for n, bloco in enumerate(blocos):  # cada bloco em arquivo próprio, lido quando a página abre
            carga[f"/portatil/explorador/{n}"] = f"dados/explorador/t{n}.js"
            esc.texto(carga[f"/portatil/explorador/{n}"], dados_js({f"/portatil/explorador/{n}": bloco}))
        meta["pessoas"], meta["identificadores_itens"], meta["hashes"] = [], False, False
        if dados_pessoas:  # filtro por pessoa: só com o módulo Pessoas (os perfis dele já são do recorte)
            meta["pessoas"], por_pessoa = mascaras.pessoas(dados_pessoas)
            for pessoa, dados in por_pessoa.items():
                k = f"/portatil/pessoa-itens/{pessoa}"
                carga[k] = f"dados/pessoa-itens/{pessoa}.js"
                esc.texto(carga[k], dados_js({k: dados}))
        if dados_ident:  # filtro por identificador: só os valores que a lista do módulo traz
            listados = {(i["tipo"], i["valor_norm"]) for i in dados_ident["/identificadores"]["identificadores"]}
            for pre, valores in mascaras.identificadores(conn, ids_itens, listados, r).items():
                tipo, hexa = pre.split("/")
                k = f"/portatil/ident-itens/{pre}"
                carga[k] = f"dados/ident-itens/{tipo}-{hexa}.js"
                esc.texto(carga[k], dados_js({k: valores}))
                meta["identificadores_itens"] = True
        if indice_hashes:
            for pre, fatia in indice_hashes.saida().items():
                k = f"/portatil/busca-hash/{pre}"
                carga[k] = f"dados/busca-hash/{pre}.js"
                esc.texto(carga[k], dados_js({k: fatia}))
                meta["hashes"] = True
        if indice_itens:  # busca comum por item: fatias carregadas só quando alguém busca (ver 21.3 do projeto)
            for pre, termos in indice_itens.saida().items():
                k = f"/portatil/busca-itens/{pre}"
                carga[k] = f"dados/busca-itens/{pre}.js"
                esc.texto(carga[k], dados_js({k: termos}))
        esc.texto("dados/explorador.js", dados_js({"/portatil/explorador": meta}) + carga_js(carga))
        scripts_dados.append("dados/explorador.js")
        # As páginas de acervo (Notas, Calendário…): os itens já vão acima; aqui, o que cada página pede.
        paginas_acervo = modulo_acervos.gerar(conn, config, ids_itens, r)
        if paginas_acervo:
            carga = {}
            for nome, dados in paginas_acervo.items():  # cada página em arquivo próprio, lido quando ela abre
                k = f"/portatil/acervo/{nome}"
                carga[k] = f"dados/acervos/{nome}.js"
                esc.texto(carga[k], dados_js({k: dados}))
            totais = {
                nome: d["resumo"]["analisados"] if "resumo" in d else len(d["itens"])
                for nome, d in paginas_acervo.items()
            }
            esc.texto("dados/acervos.js", dados_js({"/portatil/acervos": totais}) + carga_js(carga))
            scripts_dados.append("dados/acervos.js")

    return DadosModulos(
        scripts_dados=scripts_dados,
        painel_abas=painel_abas,
        sintese_abas=sintese_abas,
        contatos_total=contatos_total,
        emails_resumo=emails_resumo,
        rede_total=rede_total,
        cruzamento_resumo=cruzamento_resumo,
        biometria_resumo=biometria_resumo,
        grupos_resumo=grupos_resumo,
        explorador_total=explorador_total,
        dados_pessoas=dados_pessoas,
        total_ident=total_ident,
    )
