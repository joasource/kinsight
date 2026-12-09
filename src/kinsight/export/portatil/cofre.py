"""Caso portátil (F5): o cofre — o pacote protegido por senha (AES-256-GCM, aberto no navegador).

**O que protege.** Com senha, tudo o que carrega conteúdo do caso fica cifrado: os arquivos ``dados/*.js`` (conversas,
índice de busca, módulos, manifesto dos módulos), e o ``manifesto.json``, o ``LEIA-ME.html`` e as duas páginas deixam
de trazer nome do caso, fontes, aparelhos ou contagens (ficam só o que confere a integridade). **Mídias não entram**:
o navegador não lê arquivo binário de uma página aberta do disco (``fetch`` e ``XMLHttpRequest`` não funcionam em
``file://``), então cifrar mídia exigiria embuti-la em texto (base64) e decifrar tudo na memória; um pacote com senha é
por isso sempre sem mídia (``copiar_arquivos=False``), em vez de deixar mídia à mostra num pacote "protegido".

**Como.** A chave sai da senha por PBKDF2-HMAC-SHA256 (``ITERACOES``, sal aleatório por pacote); cada arquivo é cifrado
com AES-GCM, nonce aleatório de 96 bits próprio e o caminho do arquivo como dado autenticado (trocar um arquivo de lugar
é detectado). O arquivo ``dados/cofre.js`` (em claro) guarda só o sal, as iterações e uma frase conhecida cifrada, que
o navegador decifra para saber se a senha está certa. ``SHA256SUMS`` e o ``verificar.py`` valem sobre o texto cifrado,
então a integridade se confere sem a senha. Nada da senha ou da chave é gravado em arquivo."""

from __future__ import annotations

import base64
import hashlib
import json
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ITERACOES = 600_000  # OWASP 2023 para PBKDF2-HMAC-SHA256
TAM_SAL = 16
TAM_NONCE = 12
FRASE = "kinsight-cofre-ok"
ARQUIVO_CFG = "dados/cofre.js"
VERSAO = 1


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode("ascii")


def derivar(senha: str, sal: bytes, iteracoes: int = ITERACOES) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), sal, iteracoes, dklen=32)


class Cofre:
    """Cifra os arquivos de um pacote. ``Cofre(senha)`` gera o sal; ``Cofre(senha, sal=…)`` reabre um (testes)."""

    def __init__(self, senha: str, sal: bytes | None = None, iteracoes: int = ITERACOES) -> None:
        if not senha:
            raise ValueError("A senha do pacote não pode ser vazia.")
        self.sal = sal if sal is not None else os.urandom(TAM_SAL)
        self.iteracoes = iteracoes
        self._aes = AESGCM(derivar(senha, self.sal, iteracoes))

    def cifrar(self, relativo: str, conteudo: bytes) -> bytes:
        """``nonce || texto cifrado || etiqueta``: o caminho entra como dado autenticado."""
        nonce = os.urandom(TAM_NONCE)
        return nonce + self._aes.encrypt(nonce, conteudo, relativo.encode("utf-8"))

    def decifrar(self, relativo: str, bruto: bytes) -> bytes:
        try:
            return self._aes.decrypt(bruto[:TAM_NONCE], bruto[TAM_NONCE:], relativo.encode("utf-8"))
        except InvalidTag as e:
            raise ValueError(f"Não foi possível decifrar {relativo}: senha errada ou arquivo alterado.") from e

    def embrulhar(self, relativo: str, texto_js: str) -> str:
        """O arquivo ``.js`` que vai no pacote no lugar de ``texto_js``: o conteúdo cifrado num texto que o navegador
        carrega por ``<script src>`` (o único jeito de ler um arquivo do disco) e decifra na memória."""
        bruto = self.cifrar(relativo, texto_js.encode("utf-8"))
        return f'window.COFRE=window.COFRE||{{}};window.COFRE["{relativo}"]="{_b64(bruto)}";\n'

    def configuracao(self) -> str:
        """``dados/cofre.js`` (em claro): como derivar a chave e a frase que confere a senha."""
        canario = _b64(self.cifrar("canario", FRASE.encode("utf-8")))
        cfg = {"versao": VERSAO, "kdf": "PBKDF2-SHA256", "iteracoes": self.iteracoes, "sal": _b64(self.sal)}
        return f"window.COFRE_CFG={json.dumps(cfg | {'canario': canario}, separators=(',', ':'))};\n"

    def e_wrapper(self, texto: str) -> bool:
        return texto.startswith('window.COFRE=window.COFRE||{};window.COFRE["')


def abrir_wrapper(senha: str, relativo: str, texto: str, cfg_sal: bytes, iteracoes: int = ITERACOES) -> str:
    """Decifra um arquivo embrulhado (para testes e para conferir o pacote em Python)."""
    marca = f'window.COFRE["{relativo}"]="'
    ini = texto.index(marca) + len(marca)
    bruto = base64.b64decode(texto[ini : texto.index('"', ini)])
    return Cofre(senha, cfg_sal, iteracoes).decifrar(relativo, bruto).decode("utf-8")
