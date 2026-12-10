"""Dados do retorno do Google: cruzamentos dos aparelhos, acessos às contas e IPs em comum."""

from __future__ import annotations

from typing import Literal

from kinsight.api.respostas import Resposta
from kinsight.api.respostas.identificadores import LigacaoIdentificador

ResultadoConsulta = Literal["com_registros", "sem_registros", "nao_localizado"]
# o que o valor é na conta (ingest/google/cruzar.py, PAPEIS)
PapelConta = Literal[
    "email_conta", "email_recuperacao", "email_contato", "email_alternativo", "sms_recuperacao", "telefone"
]


class FonteUfdr(Resposta):
    """Fonte de extração de aparelho (UFDR) com o IMEI (14 primeiros dígitos)."""

    fonte_id: int
    rotulo: str | None
    modelo: str | None


class AparelhoEmUfdr(Resposta):
    """Fonte de extração de aparelho com o mesmo IMEI (14 primeiros dígitos)."""

    fonte_id: int
    rotulo: str | None
    modelo: str | None
    imei: str


class ImeiCitado(Resposta):
    valor: str  # para o filtro identificador=imei:<valor>
    itens: int


class OutraConta(Resposta):
    email: str
    fonte_id: int | None  # se essa conta também é fonte do caso


class AparelhoGoogle(Resposta):
    fonte_id: int
    email: str | None
    android_id: str
    modelo: str | None
    mesmo_aparelho: list[AparelhoEmUfdr]
    citado: list[ImeiCitado]
    outras_contas: list[OutraConta]


class AparelhoNoGoogle(Resposta):
    """Do lado do UFDR: a conta Google em cuja ficha de aparelho está o IMEI dele."""

    fonte_id: int
    email: str | None
    modelo: str | None


TipoAcesso = Literal["login", "logout", "falha", "outro", "email", "drive", "fotos"]


class Acesso(Resposta):
    id: int
    fonte_id: int
    fonte_rotulo: str | None
    conta: str | None
    ts_utc: str
    ts_local: str  # no fuso do caso
    tipo: TipoAcesso
    tipo_original: str | None
    ip: str
    android_id: str | None
    android_hex: str | None
    aparelho: str | None  # modelo, quando há ficha do Android ID
    imeis: list[str]
    idfv: str | None
    user_agent: str | None
    agente: str | None  # resumo do user agent
    arquivo: str | None  # zip interno de origem
    item_id: int | None  # ação no Gmail: o e-mail


class FonteComAcessos(Resposta):
    id: int
    rotulo: str | None
    email: str | None
    acessos: int


class AparelhoComAcessos(Resposta):
    android_id: str
    modelo: str | None
    acessos: int


class Acessos(Resposta):
    total: int  # com os filtros
    itens: list[Acesso]
    fontes: list[FonteComAcessos]
    aparelhos: list[AparelhoComAcessos]
    aviso: str


class IpDaFonte(Resposta):
    fonte_id: int
    email: str | None
    acessos: int
    primeiro: str
    ultimo: str


class IpComum(Resposta):
    tipo: Literal["ip", "rede"]  # "rede": mesmo prefixo IPv6 /64 (não é o mesmo IP)
    ip: str
    ips: list[str]
    acessos: int
    fontes: list[IpDaFonte]


class IpsComuns(Resposta):
    itens: list[IpComum]
    aviso: str


class OficioGoogle(Resposta):
    """Um ofício do retorno de dados cadastrais."""

    id: int
    ref_interna: str
    rotulo: str
    autos: str | None
    data_carta: str | None  # AAAA-MM-DD
    inicio: str | None  # período pedido (UTC)
    fim: str | None
    carta_nome: str | None
    anexo_nome: str | None
    hashes_carta: int | None
    nao_localizados: list[str]  # pedidos sem registro, como a carta os escreve
    arquivos: int  # zips internos
    consultas: int


class ConsultaGoogle(Resposta):
    """Um identificador consultado: o aparelho por IMEI, a conta por e-mail ou o que a carta diz não ter localizado."""

    id: int
    retorno_id: int
    oficio: str
    ref_interna: str
    tipo: str  # imei | email | android_id | conta | outro
    valor: str
    android_id: str | None
    gaia: str | None
    caminho: list[list[str]]  # Resolution Path: [[valor, tipo], ...]
    resultado: ResultadoConsulta
    preservado: int | None
    arquivo: str | None  # zip interno
    fonte_id: int | None  # conta (fonte) a que se liga
    fonte_rotulo: str | None
    email: str | None
    citado: ImeiCitado | None  # itens do caso que citam o IMEI (filtro identificador=imei:<valor>)
    ufdr: list[FonteUfdr]  # aparelhos extraídos no caso com o mesmo IMEI
    inicio: str | None
    fim: str | None


class RetornosGoogle(Resposta):
    retornos: list[OficioGoogle]
    consultas: list[ConsultaGoogle]
    indicios: list[str]


class OficioCertidao(Resposta):
    id: int
    ref_interna: str
    rotulo: str


class CertidaoGoogle(Resposta):
    """Certidão de recebimento do retorno de dados cadastrais: o texto pronto (a interface deixa editar e copia)."""

    texto: str
    oficios: list[OficioCertidao]
    fuso: str  # como o texto o escreve: "UTC", "horário de Brasília", "fuso Europe/Lisbon"


class ValorNoCaso(Resposta):
    """Telefone ou e-mail da conta Google e onde mais ele aparece no caso (aba Conta)."""

    tipo: Literal["telefone", "email"]
    valor: str  # como o Google escreveu
    valor_norm: str  # para o filtro identificador=<tipo>:<valor_norm>
    exibir: str
    papel: PapelConta
    itens: int  # itens que o citam no texto
    ligacoes: list[LigacaoIdentificador]  # sem a da própria conta
    ligacoes_total: int


class NoCasoConta(Resposta):
    fonte_id: int
    itens: list[ValorNoCaso]


class NoCasoGoogle(Resposta):
    contas: list[NoCasoConta]  # só as contas com algo que bate


class ConsultaImei(Resposta):
    valor: str
    oficio: str
    ref_interna: str
    resultado: ResultadoConsulta
    android_id: str | None
    fonte_id: int | None  # conta (fonte ativa) a que a consulta chegou
    email: str | None


class ImeiNoUfdr(Resposta):
    """IMEI consultado num ofício que é de um aparelho extraído por UFDR no caso."""

    imei: str
    consultas: list[ConsultaImei]
    ufdr: list[FonteUfdr]


class ContaComValor(Resposta):
    fonte_id: int
    conta: str
    papel: PapelConta
    rotulo: str


class RecuperacaoComum(Resposta):
    """O mesmo telefone ou e-mail em duas contas Google ou mais; ``e_conta``: numa delas é o próprio e-mail da conta."""

    tipo: Literal["telefone", "email"]
    chave: str
    valor: str
    e_conta: bool
    contas: list[ContaComValor]


class DadosGoogle(Resposta):
    imeis_ufdr: list[ImeiNoUfdr]
    recuperacao: list[RecuperacaoComum]


class LoginGoogle(Resposta):
    """Último acesso informado no cadastro da conta (``Last Logins``): só o instante, sem IP nem aparelho."""

    fonte_id: int
    conta: str
    ts_utc: str
    ts_local: str
