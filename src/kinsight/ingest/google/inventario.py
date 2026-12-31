"""Inventário da entrega: as duas camadas de zip, agrupadas por conta e produto, só pelos diretórios centrais.

Os zips internos pequenos são abertos para saber se têm registros ou só ``NoRecords.txt`` (e, pelo ExportSummary, o
que foi pedido e a que o Google chegou); os grandes têm.

O retorno de dados cadastrais vem com **um ofício por pasta** (zip externo, carta com os hashes e anexo), e o analista
costuma juntar vários numa pasta-mãe: cada subpasta com zip externo vira uma ``Entrega``, conferida com a própria
carta (o mesmo nome de zip interno pode aparecer em dois ofícios). O pedido por IMEI não tem conta: vira uma
``Consulta`` do retorno, ligada à conta quando o Android ID a que o IMEI chegou é um aparelho dela."""

from __future__ import annotations

import io
import os
import zipfile
import zlib
from dataclasses import dataclass, field

from kinsight.ingest.google import resumo
from kinsight.ingest.google.hashes_pdf import Carta, HashesPdf, achar_anexo, achar_carta, achar_pdf, ler_carta, ler_pdf
from kinsight.ingest.google.nomes import (
    PRODUTO_APARELHO,
    PRODUTO_BACKUP,
    PRODUTO_FOTOS,
    PRODUTOS_CADASTRO,
    ROTULOS,
    NomeInterno,
    analisar_externo,
    analisar_interno,
    grupo_do_produto,
)

_PEQUENO = 64 * 1024  # zip interno até este tamanho é aberto na prévia


@dataclass(frozen=True)
class Interno:
    nome: str
    dados: NomeInterno
    externo: str  # nome do zip externo
    tamanho: int  # descomprimido (o tamanho do zip interno)
    comprimido: int
    vazio: bool
    sha512_google: str | None
    resolucao: dict | None = None  # do ExportSummary (zips pequenos): ver ``resumo.ler_resolucao``

    @property
    def grupo(self) -> str:
        return grupo_do_produto(self.dados.produto)


@dataclass
class Externo:
    nome: str
    caminho: str
    tamanho: int
    numero: int
    protocolo: str
    internos: list[Interno] = field(default_factory=list)
    so_fotos: bool = False  # só Google Fotos: na etapa 6 pode mudar de lugar
    erro: str | None = None
    ruins: list[str] = field(default_factory=list)  # zips internos ilegíveis: os outros do externo valem

    @property
    def categoria(self) -> str:
        return "ENTREGA_FOTOS" if self.so_fotos else "ENTREGA"


@dataclass
class ContaGoogle:
    chave: str  # Google Account ID (ou o e-mail, se a entrega não trouxe ID): é uma fonte
    email: str
    gaia: str | None
    android_ids: list[str]
    internos: list[Interno]
    duplicados: set[str]  # nomes cujo conteúdo repete o de outro (mesmo SHA-512 no PDF)

    def por_produto(self) -> list[dict]:
        grupos: dict[str, list[Interno]] = {}
        for i in self.internos:
            grupos.setdefault(i.dados.produto, []).append(i)
        return [
            {
                "produto": p,
                "rotulo": ROTULOS.get(p, p),
                "arquivos": len(v),
                "vazios": sum(i.vazio for i in v),
                "duplicados": sum(i.nome in self.duplicados for i in v),
                "tamanho": sum(i.tamanho for i in v),
            }
            for p, v in sorted(grupos.items())
        ]


@dataclass
class Entrega:
    """Uma pasta com zips externos: a do retorno telemático, ou a de um ofício do retorno de dados cadastrais."""

    pasta: str
    rotulo: str  # nome da pasta (no cadastral, o do ofício)
    externos: list[Externo]
    pdf: str | None = None  # o PDF "Valores de Hash" ou, sem ele, a carta
    hashes: HashesPdf | None = None
    carta: Carta | None = None
    anexo: str | None = None
    sem_hash: list[str] = field(default_factory=list)  # arquivos da entrega que o PDF não lista
    nao_entregues: list[str] = field(default_factory=list)  # arquivos do PDF que não estão na entrega

    @property
    def internos(self) -> list[Interno]:
        return [i for e in self.externos for i in e.internos]

    @property
    def ref(self) -> str:
        """Ref. interna do Google (a da carta; sem carta, o protocolo do externo): identifica o retorno no caso."""
        if self.carta and self.carta.ref_interna:
            return self.carta.ref_interna
        return self.externos[0].protocolo if self.externos else self.rotulo

    @property
    def registrar(self) -> bool:
        """Vira um retorno do caso (``retornos_google``): veio com carta ou tem pedido sem conta (IMEI)."""
        return self.carta is not None or any(i.dados.email is None for i in self.internos)


@dataclass(frozen=True)
class Consulta:
    """Um identificador pedido ao Google: um por zip interno de aparelho ou cadastro, mais um por identificador que a
    carta diz não ter localizado (``interno`` None)."""

    entrega: str  # rótulo da entrega
    tipo: str  # imei | email | android_id | conta | outro
    valor: str
    resultado: str  # com_registros | sem_registros | nao_localizado
    interno: Interno | None = None
    android_id: str | None = None
    gaia: str | None = None
    caminho: tuple = ()  # ((valor, tipo), ...) do Resolution Path
    preservado: int | None = None
    conta: str | None = None  # chave da conta desta importação a que se liga
    inicio: str | None = None
    fim: str | None = None


@dataclass
class Inventario:
    pasta: str
    externos: list[Externo]
    contas: dict[str, ContaGoogle]
    pdf: str | None  # o da entrega única; com várias, cada uma tem o seu (``entregas``)
    hashes: HashesPdf | None
    sem_hash: list[str]  # arquivos da entrega que o PDF não lista (de todas)
    nao_entregues: list[str]  # arquivos do PDF que não estão na entrega (de todas)
    ignorados: list[str]
    avisos: list[str]
    entregas: list[Entrega] = field(default_factory=list)
    consultas: list[Consulta] = field(default_factory=list)

    def entrega_de(self, externo: str) -> Entrega | None:
        return next((g for g in self.entregas if any(e.nome == externo for e in g.externos)), None)


def _abrir(z: zipfile.ZipFile, info: zipfile.ZipInfo) -> tuple[bool, dict | None]:
    """(só ``NoRecords.txt``?, resolução do ExportSummary) do zip interno pequeno."""
    if info.file_size > _PEQUENO or not info.filename.lower().endswith(".zip"):
        return False, None
    vazio, resolucao = False, None
    with zipfile.ZipFile(io.BytesIO(z.read(info))) as dentro:
        for n in sorted(dentro.namelist()):
            base = n.rsplit("/", 1)[-1]
            if base.endswith("NoRecords.txt"):
                vazio = True
            elif base.lower().endswith(".exportsummary.txt") and resolucao is None:
                resolucao = resumo.ler_resolucao(dentro.read(n))
    return vazio, resolucao


def _externos(pasta: str, ignorados: list[str], prefixo: str = "") -> list[Externo]:
    externos = []
    for nome in sorted(os.listdir(pasta)):
        caminho = os.path.join(pasta, nome)
        n = analisar_externo(nome)
        if not n or not os.path.isfile(caminho):
            if nome.lower().endswith(".zip") or (prefixo and os.path.isdir(caminho)):
                ignorados.append(prefixo + nome + ("/" if os.path.isdir(caminho) else ""))
            continue
        externos.append(Externo(nome, caminho, os.path.getsize(caminho), n.numero, n.protocolo))
    return sorted(externos, key=lambda e: (e.protocolo, e.numero, e.nome))


def _entregas(pasta: str, ignorados: list[str]) -> list[Entrega]:
    """A própria pasta, se tem zip externo; senão, cada subpasta que tem (pasta-mãe com um ofício por subpasta)."""
    if externos := _externos(pasta, ignorados):
        return [Entrega(pasta, os.path.basename(pasta.rstrip(os.sep)) or pasta, externos)]
    entregas = []
    for nome in sorted(os.listdir(pasta)):
        sub = os.path.join(pasta, nome)
        if not os.path.isdir(sub):
            continue
        dentro: list[str] = []
        if externos := _externos(sub, dentro, f"{nome}/"):
            entregas.append(Entrega(sub, nome, externos))
            ignorados += dentro
        else:
            ignorados.append(f"{nome}/")
    return entregas


def _ler_hashes(g: Entrega, avisos: list[str], rotulo: str) -> None:
    """O PDF "Valores de Hash" (telemático) vale; sem ele, a carta do ofício (cadastral)."""
    pdf, carta = achar_pdf(g.pasta), achar_carta(g.pasta)
    # A carta é lida mesmo quando a pasta também tem o "Valores de Hash": é ela que faz da entrega um ofício do retorno
    # cadastral (``registrar``) e dá as consultas; os hashes, havendo o PDF, são os dele.
    if carta:
        try:
            g.carta = ler_carta(carta)
        except (OSError, RuntimeError) as e:
            avisos.append(rotulo + str(e))
    if pdf:
        g.pdf = pdf
        try:
            g.hashes = ler_pdf(pdf)
        except (OSError, RuntimeError) as e:
            avisos.append(rotulo + str(e))
    elif carta:
        g.pdf = carta
        if g.carta:
            g.hashes = g.carta.hashes
            if g.carta.sem_secao:
                avisos.append(f"{rotulo}a carta não tem a seção de hashes: os zips internos não serão conferidos.")
    else:
        avisos.append(f"{rotulo}sem o PDF de hashes na pasta: os zips internos não serão conferidos com o Google.")
    g.anexo = achar_anexo(g.pasta)


_COM_LEITOR = PRODUTOS_CADASTRO | {"Calendar", "Drive", "Mail", "MyActivity", PRODUTO_BACKUP, PRODUTO_FOTOS}


def varrer(pasta: str | os.PathLike, contas: list[str] | None = None) -> Inventario:
    """``contas``: e-mails a considerar (vazio: todas). A ordem de tudo é determinística."""
    pasta = os.fspath(pasta)
    quer = {c.lower() for c in contas or []}
    ignorados: list[str] = []
    avisos: list[str] = []
    entregas = _entregas(pasta, ignorados)
    varias = len(entregas) > 1
    for g in entregas:
        rotulo = f"{g.rotulo}: " if varias else ""
        _ler_hashes(g, avisos, rotulo)
        _ler_internos(g, ignorados, avisos, rotulo)
    externos = [e for g in entregas for e in g.externos]
    resultado = _contas(externos, quer, avisos)
    unica = entregas[0] if len(entregas) == 1 else None
    return Inventario(
        pasta,
        externos,
        resultado,
        unica.pdf if unica else None,
        unica.hashes if unica else None,
        sorted(n for g in entregas for n in g.sem_hash),
        [n for g in entregas for n in g.nao_entregues],
        ignorados,
        avisos,
        entregas,
        _consultas(entregas, resultado),
    )


def _ler_internos(g: Entrega, ignorados: list[str], avisos: list[str], rotulo: str) -> None:
    hashes = g.hashes
    todos: set[str] = set()
    sem_hash: list[str] = []
    for e in g.externos:
        try:
            with zipfile.ZipFile(e.caminho) as z:
                for info in sorted(z.infolist(), key=lambda i: i.filename):
                    if info.is_dir():
                        continue
                    todos.add(info.filename)
                    d = analisar_interno(info.filename)
                    if not d:
                        ignorados.append(f"{e.nome}: {info.filename}")
                        continue
                    sha = hashes.de(info.filename) if hashes else None
                    if hashes and not sha:
                        sem_hash.append(info.filename)
                    try:
                        vazio, resolucao = _abrir(z, info)
                    except (zipfile.BadZipFile, OSError, EOFError, ValueError, NotImplementedError, zlib.error) as erro:
                        e.ruins.append(f"{info.filename} (em {e.nome}): {erro}")
                        avisos.append(f"{rotulo}{info.filename}: zip interno ilegível ({erro})")
                        continue
                    e.internos.append(
                        Interno(info.filename, d, e.nome, info.file_size, info.compress_size, vazio, sha, resolucao)
                    )
        except (zipfile.BadZipFile, OSError, EOFError, ValueError, NotImplementedError, zlib.error) as erro:
            e.erro = str(erro)
            e.internos = []
            avisos.append(f"{rotulo}{e.nome}: zip ilegível ({erro})")
        e.so_fotos = bool(e.internos) and all(i.dados.produto == PRODUTO_FOTOS for i in e.internos)

    nomes = {e.nome for e in g.externos}
    if fora := sorted(x for x in ignorados if x.partition(": ")[0] in nomes and ": " in x):
        avisos.append(f"{rotulo}{len(fora)} arquivos da entrega não são reconhecidos e não são lidos: {fora[0]}…")
    sem_leitor = sorted({i.dados.produto for e in g.externos for i in e.internos if not i.vazio} - _COM_LEITOR)
    if sem_leitor:
        avisos.append(f"{rotulo}o kinsight ainda não lê: {', '.join(sem_leitor)}. O conteúdo fica só nos zips.")
    g.sem_hash = sorted(sem_hash)
    if hashes:
        g.nao_entregues = [n for n in hashes.sem_arquivo(todos) if analisar_interno(n)]
        if hashes.ilegiveis:
            avisos.append(f"{rotulo}{hashes.ilegiveis} hashes do PDF não puderam ser lidos.")
        if g.nao_entregues:
            avisos.append(f"{rotulo}o PDF de hashes lista {len(g.nao_entregues)} arquivos que não estão na pasta.")
        if sem_hash:
            avisos.append(f"{rotulo}{len(sem_hash)} arquivos da entrega não estão no PDF de hashes.")


def _contas(externos: list[Externo], quer: set[str], avisos: list[str]) -> dict[str, ContaGoogle]:
    """Uma conta por Google Account ID: o mesmo e-mail pode ter duas (conta apagada e recriada). O que não traz o ID
    da conta (aparelhos Android, arquivos soltos) fica na conta do e-mail com mais registros."""
    por_email: dict[str, list[Interno]] = {}
    for e in externos:
        for i in e.internos:
            if i.dados.email:  # o pedido por IMEI não tem conta: é uma consulta do retorno
                por_email.setdefault(i.dados.email, []).append(i)
    resultado: dict[str, ContaGoogle] = {}
    for email, todos in sorted(por_email.items()):
        por_gaia: dict[str, list[Interno]] = {}
        sem_gaia: list[Interno] = []
        for i in todos:
            if i.dados.codigo and not i.dados.aparelho:
                por_gaia.setdefault(i.dados.codigo, []).append(i)
            else:
                sem_gaia.append(i)
        if len(por_gaia) > 1:
            avisos.append(f"{email}: {len(por_gaia)} contas Google com este e-mail (IDs diferentes), uma fonte cada.")
        principal = min(por_gaia, key=lambda g: (-sum(not i.vazio for i in por_gaia[g]), g), default=None)
        grupos = por_gaia or {None: []}
        for gaia, internos in sorted(grupos.items(), key=lambda kv: kv[0] or ""):
            internos = internos + (sem_gaia if gaia == principal else [])
            chave = gaia or email
            if quer and email not in quer and chave not in quer:
                continue
            internos.sort(key=lambda i: (i.nome, i.externo))
            androids = sorted({i.dados.codigo for i in internos if i.dados.codigo and i.dados.aparelho})
            vistos: set[str] = set()
            duplicados = set()
            for i in internos:
                if i.sha512_google and not i.vazio:
                    if i.sha512_google in vistos:
                        duplicados.add(i.nome)
                    vistos.add(i.sha512_google)
            resultado[chave] = ContaGoogle(chave, email, gaia, androids, internos, duplicados)
    return resultado


_TIPOS = {"imei": "imei", "email address": "email", "android id": "android_id", "google account id": "conta"}
_CONSULTADOS = frozenset({"GoogleAccount", PRODUTO_APARELHO})


def _tipo_identificador(valor: str) -> str:
    if "@" in valor:
        return "email"
    if valor.isdigit() and 14 <= len(valor) <= 16:
        return "imei"
    return "outro"


def _consultas(entregas: list[Entrega], contas: dict[str, ContaGoogle]) -> list[Consulta]:
    """O que cada ofício registrado pediu e o que voltou. A ligação com a conta olha a pasta-mãe inteira: o IMEI de
    um ofício pode chegar ao Android ID de um aparelho de conta pedida em outro."""
    dono = {(i.externo, i.nome): c.chave for c in contas.values() for i in c.internos}
    aparelho: dict[str, str] = {}
    for c in contas.values():
        for a in c.android_ids:
            aparelho.setdefault(a, c.chave)
    saida: list[Consulta] = []
    for g in entregas:
        if not g.registrar:
            continue
        for i in g.internos:
            if i.dados.produto not in _CONSULTADOS:
                continue
            r = i.resolucao or {}
            caminho = tuple(tuple(x) for x in r.get("caminho") or ())
            pelo_tipo = {(t or "").lower(): v for v, t in caminho}
            tipo = _TIPOS.get((r.get("tipo_origem") or "").lower())
            valor = r.get("origem") or i.dados.imei or i.dados.email or ""
            tipo = tipo or ("imei" if i.dados.imei else "email" if i.dados.email else _tipo_identificador(valor))
            android = i.dados.codigo if i.dados.aparelho else pelo_tipo.get("android id")
            gaia = pelo_tipo.get("google account id")
            if not gaia and i.dados.produto == "GoogleAccount":
                gaia = i.dados.codigo
            conta = dono.get((i.externo, i.nome)) or (aparelho.get(android) if android else None)
            saida.append(
                Consulta(
                    g.rotulo,
                    tipo,
                    valor,
                    "sem_registros" if i.vazio else "com_registros",
                    i,
                    android,
                    gaia,
                    caminho,
                    i.dados.preservado,
                    conta,
                    r.get("inicio"),
                    r.get("fim"),
                )
            )
        for valor in g.carta.nao_localizados if g.carta else []:
            saida.append(Consulta(g.rotulo, _tipo_identificador(valor), valor, "nao_localizado"))
    return saida
