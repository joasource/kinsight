"""Conta iCloud do alvo: Apple ID, titular e telefones, do ``AccountDetails.xlsx`` do zip ACCOUNT.

O caminho do membro também traz o Apple ID (``<id>@icloud.com-<alvo>``): se a planilha não lê, é dele que vem."""

from __future__ import annotations

import io
import re
import warnings
from dataclasses import dataclass, field

from kinsight.ingest.apple.zips import ZipIlegivel, _abrir, decodificar_nome

_ID_NO_CAMINHO = re.compile(r"([^/\\]+@[^/\\]+?)-\d{5,}(?=[/\\]|$)")
_TELEFONES = ("FaceTime / iMessage Phone", "Verified Phone", "Day Phone", "Evening Phone")
_LIMITE_XLSX = 20 * 1024 * 1024  # a planilha da conta tem alguns KB; acima disso não é a que se espera


@dataclass
class ContaApple:
    apple_id: str | None = None
    ds_id: str | None = None
    nome: str | None = None
    tipo: str | None = None
    situacao: str | None = None
    fuso: str | None = None
    pais: str | None = None
    telefones: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)

    def como_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if k != "avisos"}


def _texto(v) -> str | None:
    t = str(v).strip() if v is not None else ""
    return t or None


def _linhas(dados: bytes):
    import openpyxl

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # "Workbook contains no default style": a Apple não grava o estilo
        wb = openpyxl.load_workbook(io.BytesIO(dados), read_only=True, data_only=True)
        try:
            ws = wb.worksheets[0]
            return [list(r) for r in ws.iter_rows(values_only=True, max_row=60)]
        finally:
            wb.close()


def ler_conta(caminho_zip: str) -> ContaApple:
    """Nunca levanta por causa da planilha: o que não deu para ler vira aviso."""
    conta = ContaApple()
    try:
        z = _abrir(caminho_zip)
    except ZipIlegivel as e:
        conta.avisos.append(f"Zip ACCOUNT ilegível: {e}")
        return conta
    with z:
        membros = [(i, decodificar_nome(i.orig_filename, i.flag_bits)[0]) for i in z.infolist() if not i.is_dir()]
        for _, nome in membros:
            if m := _ID_NO_CAMINHO.search(nome):
                conta.apple_id = m.group(1)
                break
        xlsx = next(((i, n) for i, n in membros if n.lower().endswith(".xlsx")), None)
        if xlsx is None:
            conta.avisos.append("O zip ACCOUNT não tem planilha; só o Apple ID do caminho foi aproveitado.")
            return conta
        info, nome = xlsx
        if info.file_size > _LIMITE_XLSX:
            conta.avisos.append(f"Planilha da conta grande demais para ler ({info.file_size} bytes): {nome}")
            return conta
        try:
            linhas = _linhas(z.read(info))
        except Exception as e:  # xlsx fora do padrão: não derruba a importação
            conta.avisos.append(
                f"Não consegui ler a planilha da conta ({type(e).__name__}); usei o Apple ID do caminho."
            )
            return conta
    cab = next((i for i, r in enumerate(linhas) if r and _texto(r[0]) == "Apple ID"), None)
    if cab is None or cab + 1 >= len(linhas):
        conta.avisos.append("A planilha da conta não tem o cabeçalho esperado (Apple ID); usei o do caminho.")
        return conta
    campos = {_texto(c): _texto(v) for c, v in zip(linhas[cab], linhas[cab + 1], strict=False) if _texto(c)}
    conta.apple_id = campos.get("Apple ID") or conta.apple_id
    conta.ds_id = campos.get("DS ID")
    conta.nome = " ".join(p for p in (campos.get("First Name"), campos.get("Last Name")) if p) or None
    conta.tipo, conta.situacao = campos.get("Account Type"), campos.get("Account Status")
    conta.fuso, conta.pais = campos.get("Time Zone"), campos.get("Country")
    for rotulo in _TELEFONES:
        t = campos.get(rotulo)
        if t and t not in conta.telefones:
            conta.telefones.append(t)
    return conta
