"""O que o relatório coleta (``Dados``), as constantes e os textos curtos que várias partes usam."""

from __future__ import annotations

from dataclasses import dataclass, field

from kinsight.casos import ConfigCaso
from kinsight.ingest.paths import format_phone

CONTEXTO = 3  # mensagens vizinhas (antes e depois) de cada item citado, só como contexto


MAX_TEXTO_CONTEXTO = 300


ESTADOS_APAGADO = ("Deleted", "Trash", "Lixeira")


ROTULO_ESTADO = {
    "Intact": "íntegro",
    "Deleted": "APAGADO (recuperado)",
    "Trash": "APAGADO (lixeira, recuperado)",
    "Lixeira": "APAGADO (na lixeira do iCloud Mail, ainda guardado pela Apple)",
    "Unknown": "desconhecido",
}


ROTULO_DECODIFICADOR = {
    "nativo": "decodificador nativo do aplicativo",
    "genie": "Genie (reconstrução a partir de dados do aparelho)",
    "apple": "leitura direta do retorno telemático da Apple (iCloud)",
    "arquivo": "arquivo do sistema de arquivos do aparelho, sem vínculo com mensagem",
}


ROTULO_VINCULO = {
    "file_id": "referência do próprio relatório",
    "msgstore": "base de mensagens do WhatsApp (msgstore.db)",
    "chatstorage": "base de mensagens do WhatsApp no iPhone (ChatStorage.sqlite)",
    "nome": "nome único do arquivo",
    "arquivo": "o próprio arquivo do aparelho (sem mensagem)",
}


@dataclass
class Dados:
    config: ConfigCaso
    caso: str
    so_revisado: bool
    conversas_filtro: list[int]
    dossies: list[dict] = field(default_factory=list)
    fatos: list[dict] = field(default_factory=list)
    linha_do_tempo: list[dict] = field(default_factory=list)
    fios: list[dict] = field(default_factory=list)
    temas: list[dict] = field(default_factory=list)
    pessoas: list[dict] = field(default_factory=list)
    audios: dict[int, dict] = field(default_factory=dict)  # áudios citados, por id
    # Só as fontes ativas no caso (kinsight.fontes_ativas): a deixada fora não aparece no relatório.
    fontes: list[dict] = field(default_factory=list)
    analises: list[dict] = field(default_factory=list)
    modelos_sintese: list[str] = field(default_factory=list)
    execucoes: list[dict] = field(default_factory=list)
    revisores: list[dict] = field(default_factory=list)
    numeros: dict = field(default_factory=dict)
    briefing_sha256: str | None = None
    # Casos com mensagens (UFDR): os "áudios citados" são itens de qualquer tipo, com referência de origem.
    mensagens: bool = False
    aparelhos: list[dict] = field(default_factory=list)
    # Várias fontes (v20): o que elas têm em comum (kinsight.cruzamento), só com mais de uma fonte.
    cruzamento: dict | None = None
    # Ajustes do administrador (modo administrador): marcação nos itens e anexo próprio.
    marcar_ajustes: bool = True
    anexo_ajustes: bool = True
    ajustes: list[dict] = field(default_factory=list)
    audios_ajustados: dict[int, list[dict]] = field(default_factory=dict)
    conversas_ajustadas: dict[int, list[dict]] = field(default_factory=dict)
    # Anexo "Visão geral do material": o essencial do painel, no escopo do relatório.
    visao: dict | None = None
    # Rostos (v19): só pessoas confirmadas pelo analista (kinsight.rostos.saidas); buscas registradas na custódia.
    rostos: list[dict] = field(default_factory=list)
    rostos_linhas: list[dict] = field(default_factory=list)
    rostos_buscas: list[dict] = field(default_factory=list)
    rostos_numeros: dict = field(default_factory=dict)
    # Anexo "Rede de vínculos": as visões salvas escolhidas (kinsight.rede.saidas.para_relatorio).
    rede: list[dict] = field(default_factory=list)
    # Itens marcados pelo analista (v26): [{nome, cor, comentario, itens: [ids em ordem cronológica]}].
    marcadores: list[dict] = field(default_factory=list)
    so_marcadores: bool = False
    # Identificadores citados confirmados pelo analista (v32, kinsight.identificadores), com os primeiros itens de
    # cada um (entram no Anexo I). Fora do relatório só com os itens marcados.
    identificadores: list[dict] = field(default_factory=list)
    # Retorno do Google (v40): por fonte, os dados cadastrais e o resumo dos acessos; a lista completa vai à planilha.
    google: list[dict] = field(default_factory=list)
    acessos_google: list[dict] = field(default_factory=list)
    # Retorno de dados cadastrais do Google (v46): a seção do relatório, que sai do mesmo texto da certidão de
    # recebimento (export/google_cadastral.py): corpo, anexos, linhas da planilha e as fontes só cadastrais.
    cadastral: dict | None = None
    # Zips entregues pela Apple e pelo Google (fontes ativas): custódia e conferência no disco.
    arquivos_entregues: list[dict] = field(default_factory=list)
    zips: list[dict] = field(default_factory=list)
    # Contas dos aparelhos, para "Linhas e contas": [{app, identificador, usuario, motivo}].
    contas: list[dict] = field(default_factory=list)


def _valor_id(i: dict) -> str:
    return format_phone(i["valor_norm"]) if i["tipo"] == "telefone" else i["valor"]


def _no_filtro(d: Dados, conversa_id: int | None) -> bool:
    return not d.conversas_filtro or conversa_id in d.conversas_filtro


def texto_ajustes(ops: list[dict]) -> str:
    """ "op. #12 em 29/09/2026 (adm): Editou a transcrição…" — para as marcações do relatório."""

    def um(o: dict) -> str:
        data = f"{o['ts'][8:10]}/{o['ts'][5:7]}/{o['ts'][:4]}"
        return f"op. #{o['id']} em {data} ({o['usuario'] or '—'}): {o['descricao']}"

    return "; ".join(um(o) for o in ops)


def nome_conta(numero: str | None, rotulo: str | None, nome: str | None, email: str | None) -> str | None:
    """Como a conta é citada. As do retorno telemático (``google:``/``icloud:``) não são telefone: vão como
    "Nome <e-mail>", sem o "+" que ``format_phone`` poria."""
    if rotulo:
        return rotulo
    esquema, _, resto = (numero or "").partition(":")
    if esquema not in ("google", "icloud"):
        return format_phone(numero) or numero
    email = email or resto
    return f"{nome} <{email}>" if nome and nome != email else email


def apagado(r) -> bool:
    """Item apagado no aparelho e recuperado pela extração (ou recuperado de área não alocada)."""
    return (r["estado_origem"] in ESTADOS_APAGADO) or bool(r["deleted"]) or bool(r["carved"])


# ─── Itens de casos com mensagens (UFDR) ─────────────────────────────────────


def rotulo_fato(tipo: str) -> str:
    return {"transacao": "Transação", "bem": "Bem", "vinculo": "Vínculo", "evento": "Evento"}.get(tipo, tipo)


def partes_texto(partes: list[dict]) -> str:
    out = []
    for p in partes:
        if p.get("entidade") and p["entidade"] != p["texto"]:
            out.append(f"{p['texto']} ({p['entidade']}{'' if p.get('estado') == 'confirmado' else '?'})")
        else:
            out.append(p["texto"])
    return ", ".join(out)
