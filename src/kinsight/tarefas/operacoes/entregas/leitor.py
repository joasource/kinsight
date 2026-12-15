"""Pacote do leitor."""

from __future__ import annotations

import sqlite3

from pydantic import BaseModel, Field, field_validator

from kinsight.api.respostas.operacoes import entregas as resp
from kinsight.casos import ConfigCaso, conferir_pasta_saida, normalizar_pasta_saida, pasta_saida
from kinsight.tarefas.base import Contexto, Operacao, registrar

# ─── Relatório (Etapa 3d) ────────────────────────────────────────────────────


class ParamsLeitor(BaseModel):
    pasta_destino: str | None = Field(
        default=None,
        title="Pasta de destino",
        description="Pasta (no servidor) onde gravar só este pacote. Vazio: a pasta de saída do caso (ou exports/). "
        "Pacote gravado fora dela não entra na lista de pacotes gerados.",
        json_schema_extra={"formato": "diretorio"},
    )

    @field_validator("pasta_destino")
    @classmethod
    def _pasta_destino(cls, v: str | None) -> str | None:
        return normalizar_pasta_saida(v)

    conversas: list[int] = Field(
        default_factory=list,
        title="Conversas",
        description="Vazio: as conversas com itens analisados pela IA.",
        json_schema_extra={"formato": "conversas"},
    )
    colecoes: list[str] = Field(
        default_factory=list,
        title="Coleções",
        description="Todos os vídeos, todas as fotos e/ou todos os documentos do aparelho "
        "(todos-video, todos-imagem, todos-documento), além das conversas.",
    )

    @field_validator("colecoes")
    @classmethod
    def _chaves(cls, v: list[str]) -> list[str]:
        from kinsight import colecoes as col

        for k in v:
            try:
                col.ler_chave(k)
            except KeyError as e:
                raise ValueError(f"Coleção inválida: {k}.") from e
        return list(dict.fromkeys(v))

    copiar_arquivos: bool = Field(
        default=True,
        title="Copiar mídias e fotos",
        description="Copia áudios, imagens, vídeos, documentos e fotos de perfil para o "
        "pacote (SHA-256 reconferido). Sem isso, o leitor mostra só os textos.",
    )
    # Recorte (o que fica de fora não entra no pacote). Sem nada escolhido: tudo, como antes.
    modelo: str | None = Field(
        default=None,
        title="Modelo",
        description="integral | analise | escolhidas | marcados (só registro; os campos abaixo valem).",
    )
    de: str | None = Field(default=None, title="De (AAAA-MM-DD)")
    ate: str | None = Field(default=None, title="Até (AAAA-MM-DD)")
    relevancia_min: int = Field(
        default=0,
        ge=0,
        le=3,
        title="Relevância mínima",
        description="0: todas, inclusive as não analisadas; 1 baixa; 2 média; 3 alta.",
    )
    tipos: list[str] = Field(default_factory=list, title="Tipos de mensagem", description="Vazio: todos.")
    remetentes: list[str] = Field(
        default_factory=list, title="Remetentes", description='Vazio: todos; "titular" é o dono do aparelho.'
    )
    contexto: int = Field(
        default=0,
        ge=0,
        le=50,
        title="Contexto",
        description="Mensagens antes e depois de cada uma que passou nos filtros.",
    )
    itens: list[int] = Field(
        default_factory=list, title="Mensagens escolhidas", description="Seleção manual (ids dos itens)."
    )
    marcadores: list[str] = Field(
        default_factory=list,
        title="Marcadores",
        description="Só os itens com algum destes marcadores (página Análise). Sem conversa escolhida, entram as "
        "conversas dos itens marcados.",
    )
    camadas: list[str] | None = Field(
        default=None, title="Camadas", description="O que vai além do texto original. Vazio/nulo: todas."
    )
    video_max_mb: int | None = Field(
        default=None, ge=1, title="Limite de vídeo (MB)", description="Vídeos maiores ficam fora do pacote."
    )

    def recorte(self):
        from kinsight.export.leitor.recorte import TODAS, Recorte

        return Recorte(
            modelo=self.modelo,
            de=self.de,
            ate=self.ate,
            relevancia_min=self.relevancia_min,
            tipos=list(self.tipos),
            remetentes=list(self.remetentes),
            contexto=self.contexto,
            itens=list(self.itens),
            marcadores=list(dict.fromkeys(self.marcadores)),
            camadas=list(TODAS if self.camadas is None else self.camadas),
            video_max_mb=self.video_max_mb,
        )


@registrar
class GerarLeitor(Operacao):
    nome = "leitor"
    titulo = "Pacote do leitor de conversas"
    descricao = (
        "Gera uma página única (index.html) que mostra as conversas como num aplicativo de mensagens, com as "
        "observações da análise em cada item, o dossiê, os fatos e a memória da IA; com as mídias e as fotos "
        "de perfil copiadas, SHA256SUMS e manifesto.json. Abre em qualquer navegador, sem o kinsight."
    )
    Params = ParamsLeitor
    Previa = resp.PreviaLeitor
    Resultado = resp.ResultadoLeitor
    tem_previa = True
    exclusiva = False  # só lê o caso (e grava a auditoria)

    def rotulo(self, p: ParamsLeitor) -> str:
        from kinsight.export.leitor.recorte import MODELOS

        quais = (
            f"{len(p.itens)} mensagem(ns) escolhida(s)"
            if p.itens
            else f"{len(p.conversas)} conversa(s)"
            if p.conversas
            else "marcadores " + ", ".join(p.marcadores)
            if p.marcadores
            else "conversas analisadas"
        )
        return (
            "Leitor · "
            + (f"{MODELOS[p.modelo]['titulo']} · " if p.modelo in MODELOS else "")
            + quais
            + (f" + {len(p.colecoes)} coleção(ões)" if p.colecoes else "")
        )

    def validar(self, p: ParamsLeitor, conn: sqlite3.Connection) -> None:
        from kinsight import colecoes as col
        from kinsight.export.leitor import conversas_padrao
        from kinsight.export.leitor import recorte as rc

        conferir_pasta_saida(p.pasta_destino)
        p.recorte().validar()
        rc.validar_marcadores(conn, p.marcadores)
        if p.itens:
            achados = set()
            for i in range(0, len(p.itens), 500):
                lote = p.itens[i : i + 500]
                achados.update(
                    r[0] for r in conn.execute(f"SELECT id FROM audios WHERE id IN ({','.join('?' * len(lote))})", lote)
                )
            if faltam := sorted(set(p.itens) - achados):
                raise ValueError(f"Mensagens inexistentes: {', '.join(map(str, faltam[:20]))}.")
        if p.marcadores and not p.conversas and not p.colecoes and not rc.itens_marcados(conn, p.marcadores):
            raise ValueError("Nenhum item com os marcadores escolhidos.")
        if not p.conversas and not p.colecoes and not p.itens and not p.marcadores and not conversas_padrao(conn):
            raise ValueError("O caso ainda não tem itens analisados pela IA: escolha as conversas do leitor.")
        existentes = {c["id"] for c in col.listar(conn)} if p.colecoes else set()
        if faltam := [k for k in p.colecoes if k not in existentes]:
            raise ValueError(f"Coleções inexistentes ou vazias: {', '.join(faltam)}.")
        if p.conversas:
            achadas = {
                r[0]
                for r in conn.execute(
                    f"SELECT id FROM conversas WHERE id IN ({','.join('?' * len(p.conversas))})", p.conversas
                )
            }
            if faltam := sorted(set(p.conversas) - achadas):
                raise ValueError(f"Conversas inexistentes: {', '.join(map(str, faltam))}.")

    def prever(self, p: ParamsLeitor, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        from kinsight.export.leitor import previa

        return previa(conn, p.conversas, p.colecoes, p.recorte())

    def executar(self, ctx: Contexto, p: ParamsLeitor) -> dict:
        from kinsight.export.leitor import gerar

        r = gerar(
            ctx.conn,
            ctx.config,
            pasta_saida(ctx.caso, ctx.config, p.pasta_destino),
            usuario=ctx.usuario,
            conversas=p.conversas,
            colecoes=p.colecoes,
            copiar=p.copiar_arquivos,
            recorte=p.recorte(),
            etapa=lambda nome, total=None: ctx.etapa(nome, total),
            progresso=lambda f, t: ctx.progresso(f, t),
        )
        if r["mensagens_fora_do_recorte"] or r["conversas_sem_mensagem_no_recorte"]:
            ctx.log(
                f"Recorte: {r['mensagens_fora_do_recorte']} mensagem(ns) fora do pacote"
                + (
                    f"; {r['conversas_sem_mensagem_no_recorte']} conversa(s)/coleção(ões) sem nenhuma mensagem no "
                    "recorte (não entraram)"
                    if r["conversas_sem_mensagem_no_recorte"]
                    else ""
                )
            )
        if r["fatos_fora_do_recorte"]:
            ctx.log(f"{r['fatos_fora_do_recorte']} fato(s) fora do pacote por citarem mensagem fora do recorte.")
        if r["videos_fora_por_tamanho"]:
            ctx.log(f"{r['videos_fora_por_tamanho']} vídeo(s) acima do limite de tamanho: fora do pacote.", "aviso")
        if r["videos_com_copia_navegador"]:
            ctx.log(
                f"{r['videos_com_copia_navegador']} vídeo(s) que o navegador não toca (HEVC…) vão também com a "
                "cópia H.264 para assistir; o original segue no pacote."
            )
        if r["colecoes"]:
            ctx.log(f"{r['colecoes']} coleção(ões) · {r['itens_colecoes']} itens (os mesmos das conversas, reunidos)")
        ctx.log(
            f"{r['conversas']} conversas · {r['itens']} itens ({r['itens_analisados']} analisados) · "
            f"{r['arquivos_copiados']} arquivos e {r['fotos_perfil']} fotos copiados → {r['pasta']}"
        )
        if r["copias_divergentes"]:
            ctx.log(
                f"{r['copias_divergentes']} cópia(s) com SHA-256 DIFERENTE do registrado na extração (veja o "
                "manifesto).",
                "aviso",
            )
        if r["nao_localizados"]:
            ctx.log(f"{r['nao_localizados']} arquivo(s) não localizado(s): não copiado(s).", "aviso")
        ctx.log(f"SHA-256 do manifesto: {r['manifesto_sha256']}")
        return r


# ─── Caso portátil ───────────────────────────────────────────────────────────
