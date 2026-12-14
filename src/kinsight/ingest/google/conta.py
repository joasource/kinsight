"""``GoogleAccount.SubscriberInfo``: um HTML com os dados cadastrais (``<li>Rótulo: valor</li>``), a recuperação, os
telefones e a tabela de acessos (IP ACTIVITY). Só texto → estruturas; nada de banco."""

from __future__ import annotations

from dataclasses import dataclass, field

from kinsight.ingest.google import datas
from kinsight.ingest.google.html import Linha, Tabela, blocos

_CAMPOS = {
    "google account id": "id",
    "name": "nome",
    "given name": "nome_proprio",
    "family name": "sobrenome",
    "e-mail": "email",
    "alternate e-mails": "emails_alternativos",
    "created on": "criacao",
    "terms of service ip": "termos_ip",
    "terms of service language": "termos_idioma",
    "terms of service country": "termos_pais",
    "provider for consumer services": "fornecedor",
    "birthday (month day, year)": "nascimento",
    "services": "servicos",
    "deletion date": "exclusao",
    "deletion ip": "exclusao_ip",
    "end of service date": "fim_servico",
    "status": "status",
    "last updated date": "atualizado",
    "last logins": "ultimos_logins",
    "contact e-mail": "email_contato",
    "recovery e-mail": "email_recuperacao",
    "recovery sms": "sms_recuperacao",
}
_LISTAS = ("emails_alternativos", "servicos")
_DATAS = ("criacao", "exclusao", "fim_servico", "atualizado")
_TELEFONE = {
    "phone number": "numero",
    "country": "pais",
    "last updated": "atualizado",
    "is default device": "padrao",
    "send method": "metodo",
    "is device verified": "verificado",
    "device added by": "incluido_por",
    "nickname": "apelido",
}
_ACESSOS = ("Timestamp", "IP Address", "Activity Type", "Android ID", "Apple iOS IDFV", "Raw User Agents")
_TIPOS = {"login": "login", "logout": "logout", "failed login": "falha"}


@dataclass(frozen=True)
class Acesso:
    ts_utc: str
    tipo: str  # login | logout | falha | outro
    tipo_original: str | None
    ip: str
    android_id: str | None  # decimal
    idfv: str | None
    user_agent: str | None


@dataclass
class DadosConta:
    conta: dict = field(default_factory=dict)
    acessos: list[Acesso] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)


def android_decimal(hexa: str) -> str | None:
    """Nos acessos o Android ID vem em hexadecimal; na ficha do aparelho e no nome do zip, em decimal."""
    h = hexa.strip()
    if not h:
        return None
    try:
        return str(int(h, 16))
    except ValueError:
        return h


def _acessos(t: Tabela, d: DadosConta) -> None:
    cab = [c.lower() for c in t.linhas[0]]
    try:
        col = [cab.index(c.lower()) for c in _ACESSOS]
    except ValueError:
        d.avisos.append(f"tabela de acessos com colunas não previstas ({', '.join(t.linhas[0])}): não lida")
        return
    ruins = 0
    for ln in t.linhas[1:]:
        v = [ln[i] if i < len(ln) else "" for i in col]
        ts, ip = datas.iso(v[0]), v[1].strip()
        if not ts or not ip:
            ruins += 1
            continue
        tipo = v[2].strip()
        d.acessos.append(
            Acesso(
                ts,
                _TIPOS.get(tipo.lower(), "outro"),
                tipo or None,
                ip,
                android_decimal(v[3]),
                v[4].strip() or None,
                v[5].strip() or None,
            )
        )
    if ruins:
        d.avisos.append(f"{ruins} linhas de acesso sem data ou IP legíveis")


def lista_logins(valor: str | list[str] | None) -> list[str]:
    """``ultimos_logins`` como lista. Conta importada antes de o campo virar lista o tem gravado como texto, com as
    datas separadas por vírgula, e percorrer esse texto como lista quebrava a página Fontes."""
    if isinstance(valor, str):
        return [datas.iso(x) or x.strip() for x in valor.split(",") if x.strip()]
    return list(valor or [])


def ler_subscriber(dados: bytes) -> DadosConta:
    d = DadosConta()
    madison: list[str] = []
    em_madison = False
    tem_acessos = False
    for b in blocos(dados):
        if isinstance(b, Tabela):
            if not b.linhas:
                continue
            cab = [c.lower() for c in b.linhas[0]]
            if "phone number" in cab:
                for ln in b.linhas[1:]:
                    tel = {_TELEFONE.get(c, c): v for c, v in zip(cab, ln, strict=False) if v}
                    if "atualizado" in tel:
                        tel["atualizado"] = datas.iso(tel["atualizado"]) or tel["atualizado"]
                    d.conta.setdefault("telefones", []).append(tel)
            elif "ip address" in cab or "timestamp" in cab:
                tem_acessos = True
                _acessos(b, d)
            continue
        assert isinstance(b, Linha)
        rotulo, dois_pontos, valor = b.texto.partition(":")
        if b.texto.upper().startswith("MADISON INFORMATION"):
            em_madison = True
        elif em_madison:
            cabecalho = b.texto.upper().startswith(("MADISON ", "OUTSTANDING MADISON", "NO MADISON"))
            if not cabecalho and "Google Confidential" not in b.texto:  # o rodapé fecha o arquivo
                madison.append(b.texto)
        elif b.item and dois_pontos:
            chave = _CAMPOS.get(rotulo.strip().lower())
            valor = valor.strip()
            if not valor:
                continue
            if not chave:
                d.conta.setdefault("outros", {})[rotulo.strip()] = valor
            elif chave in _LISTAS:
                d.conta[chave] = [x.strip() for x in valor.split(",") if x.strip()]
            elif chave == "ultimos_logins":
                # só datas, sem IP (o retorno cadastral não traz a tabela de acessos): lista para a linha do tempo
                d.conta[chave] = lista_logins(valor)
            elif chave in _DATAS:
                d.conta[chave] = datas.iso(valor) or valor
            elif chave == "nascimento":
                d.conta[chave] = datas.dia(valor) or valor
            else:
                d.conta[chave] = valor
    if madison:
        d.conta["madison"] = madison
    if not d.conta:
        d.avisos.append("SubscriberInfo sem os dados cadastrais no formato previsto")
    # conta sem acesso nenhum não traz a tabela: só avisa se o título dela está lá
    if not tem_acessos and b"<td>" in dados.lower().partition(b"ip activity")[2]:
        d.avisos.append("tabela de acessos não reconhecida")
    return d


def unir_contas(versoes: list[dict]) -> dict:
    """Partes repetidas da mesma conta (exportações de dias diferentes): vale a de ``Last Updated Date`` mais recente;
    o que mudou fica em ``diferencas`` (campo → valores das outras)."""
    ordem = sorted(versoes, key=lambda c: c.get("atualizado") or "")
    if not ordem:
        return {}
    atual = dict(ordem[-1])
    diferencas: dict[str, list] = {}
    for v in ordem[:-1]:
        for k in sorted(set(v) | set(atual)):
            if k in ("atualizado", "diferencas") or v.get(k) == atual.get(k) or v.get(k) is None:
                continue
            if v[k] not in diferencas.setdefault(k, []):
                diferencas[k].append(v[k])
    if diferencas:
        atual["diferencas"] = diferencas
    return atual
