"""Caso portátil."""

from __future__ import annotations

import sqlite3

from pydantic import BaseModel, Field, field_validator

from kinsight.api.respostas.operacoes import entregas as resp
from kinsight.casos import ConfigCaso, conferir_pasta_saida, normalizar_pasta_saida, pasta_saida
from kinsight.tarefas.base import Contexto, Operacao, registrar

# ─── Relatório (Etapa 3d) ────────────────────────────────────────────────────


class ParamsPortatil(BaseModel):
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

    modulos: list[str] = Field(
        default_factory=list,
        title="Módulos",
        description="Vazio: todos os módulos já disponíveis (os fixos entram sempre).",
    )
    conversas: list[int] = Field(
        default_factory=list,
        title="Conversas",
        description="Vazio: todas as conversas do caso (e não só as analisadas pela IA, como no leitor).",
        json_schema_extra={"formato": "conversas"},
    )
    midia: str | None = Field(
        default=None,
        title="Mídias",
        description="Como as mídias vão: nenhuma | originais | miniaturas | originais_e_miniaturas (padrão). Original "
        "com SHA-256 reconferido; miniatura é um JPEG pequeno feito pelo kinsight (não é o original; áudio não tem). "
        "Pacote só com miniaturas não serve de prova das mídias.",
    )
    tipos_midia: list[str] | None = Field(
        default=None,
        title="Tipos de mídia",
        description="Quais tipos entram: imagem, figurinha, video, audio, documento, outros. Nulo: todos. Tipo "
        "fora não leva nem original nem miniatura (o item fica com o texto).",
    )
    emails_html: bool = Field(
        default=True,
        title="E-mails com o HTML original",
        description="Com o módulo E-mails: leva o HTML original higienizado de cada e-mail (sem script e sem imagem "
        "remota), que é a leitura padrão no computador. Pesa bem mais e alonga a geração; sem ele, só o texto.",
    )
    emails_anexos: bool = Field(
        default=True,
        title="E-mails com os anexos",
        description="Com o módulo E-mails: copia o arquivo de cada anexo (SHA-256 reconferido; o que o navegador "
        "executaria, como HTML, vai com o nome neutralizado). Não vale no pacote com senha.",
    )
    emails_eml: bool = Field(
        default=True,
        title="E-mails com o .eml",
        description="Com o módulo E-mails: leva o .eml original de cada e-mail que o tem, byte a byte. Não vale no "
        "pacote com senha.",
    )
    copiar_arquivos: bool | None = Field(
        default=None,
        title="Copiar mídias e fotos (antigo)",
        description="Controle de antes do modo de mídia, mantido para tarefas e predefinições antigas: falso vale "
        "``nenhuma`` e verdadeiro vale ``originais``. Só vale sem ``midia``.",
    )
    # Recorte global (o do leitor): o que fica de fora não entra em arquivo nenhum do pacote.
    modelo: str | None = Field(default=None, title="Modelo", description="Só registro; os campos abaixo valem.")
    de: str | None = Field(default=None, title="De (AAAA-MM-DD)")
    ate: str | None = Field(default=None, title="Até (AAAA-MM-DD)")
    relevancia_min: int = Field(default=0, ge=0, le=3, title="Relevância mínima")
    tipos: list[str] = Field(default_factory=list, title="Tipos de mensagem", description="Vazio: todos.")
    remetentes: list[str] = Field(
        default_factory=list, title="Remetentes", description='"titular": o dono do aparelho.'
    )
    contexto: int = Field(default=0, ge=0, le=50, title="Contexto")
    itens: list[int] = Field(default_factory=list, title="Mensagens escolhidas")
    marcadores: list[str] = Field(default_factory=list, title="Marcadores")
    fontes: list[int] = Field(
        default_factory=list,
        title="Fontes",
        description="Só os itens destas fontes; vazio: todas. A fonte que ficar de fora não aparece em arquivo "
        "nenhum do pacote (nem o rótulo, nem o aparelho, nem o IMEI).",
        json_schema_extra={"formato": "fontes"},
    )
    camadas: list[str] | None = Field(
        default=None, title="Camadas", description="O que vai além do texto original. Vazio/nulo: todas."
    )
    video_max_mb: int | None = Field(default=None, ge=1, title="Limite de vídeo (MB)")
    acessos: bool | None = Field(
        default=None,
        title="Acessos às contas",
        description="Retorno do Google: logins, IPs e aparelhos das contas, para o “No mesmo momento”. São da conta, "
        "não de uma conversa: vão os das fontes com item no pacote, no período do recorte. "
        "Sem escolha: vão, menos quando o recorte é por itens ou por marcadores.",
    )
    senha: str | None = Field(
        default=None,
        title="Senha do pacote",
        description="Cifra o conteúdo do pacote (AES-256-GCM, aberto no navegador). Nunca é gravada: fica só na "
        "memória até a geração. O pacote com senha não leva mídia.",
        json_schema_extra={"writeOnly": True},
    )
    predefinicao: str | None = Field(
        default=None,
        title="Predefinição",
        description="Só registro (a página e a linha de comando já preencheram os campos): vai no manifesto, com o "
        "aviso de que foi alterada quando os valores do pacote não são mais os dela.",
    )

    def modo_midia(self) -> str:
        from kinsight.export.leitor import midia_pacote as mp

        return mp.resolver_modo(self.midia, self.copiar_arquivos)

    def leva_acessos(self) -> bool:
        """O que o analista escolheu; sem escolha, o recorte por itens ou marcadores não leva os acessos (são da
        conta inteira e diriam mais do que o recorte quis levar)."""
        return not (self.itens or self.marcadores) if self.acessos is None else self.acessos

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
            fontes=list(dict.fromkeys(self.fontes)),
            camadas=list(TODAS if self.camadas is None else self.camadas),
            video_max_mb=self.video_max_mb,
        )


@registrar
class GerarPortatil(Operacao):
    nome = "portatil"
    segredos = ("senha",)
    titulo = "Caso portátil"
    descricao = (
        "Gera uma pasta que abre em qualquer navegador, sem servidor, sem internet e sem o kinsight: as conversas "
        "(com busca em todo o caso), as mídias copiadas com SHA-256 reconferido, SHA256SUMS, manifesto.json e "
        "verificar.py. Somente leitura. O que ficar fora do recorte não entra em arquivo nenhum do pacote."
    )
    Params = ParamsPortatil
    Previa = resp.PreviaPortatil
    Resultado = resp.ResultadoPortatil
    tem_previa = True
    exclusiva = False  # só lê o caso (e grava a auditoria)

    def rotulo(self, p: ParamsPortatil) -> str:
        return "Caso portátil · " + (f"{len(p.conversas)} conversa(s)" if p.conversas else "caso inteiro")

    def validar(self, p: ParamsPortatil, conn: sqlite3.Connection) -> None:
        from kinsight.export import portatil
        from kinsight.export.leitor import recorte as rc

        conferir_pasta_saida(p.pasta_destino)
        p.recorte().validar()
        portatil.predefinicoes.validar(p.predefinicao, p.marcadores)
        from kinsight.export.leitor import midia_pacote as mp

        mp.validar(p.modo_midia(), p.tipos_midia)
        if p.senha:
            if p.modo_midia() != mp.NENHUMA:
                raise ValueError(
                    "Pacote com senha não leva mídia: escolha “Sem mídia” (o navegador não lê arquivo binário "
                    "de uma página aberta do disco, então a mídia ficaria à mostra)."
                )
            if len(p.senha) < 8:
                raise ValueError("A senha do pacote precisa de pelo menos 8 caracteres.")
        if p.fontes:
            ativas = {r[0] for r in conn.execute("SELECT id FROM fontes WHERE fora_em IS NULL")}
            if faltam := sorted(set(p.fontes) - ativas):
                raise ValueError(f"Fontes inexistentes ou fora do caso: {', '.join(map(str, faltam))}.")
        portatil.escolhidos(p.modulos, p.recorte().camadas)
        rc.validar_marcadores(conn, p.marcadores)
        # O visualizador compilado só faz falta ao gravar (``geracao.gerar`` confere): a prévia não precisa dele.
        if p.conversas:
            achadas = {
                r[0]
                for r in conn.execute(
                    f"SELECT id FROM conversas WHERE id IN ({','.join('?' * len(p.conversas))})", p.conversas
                )
            }
            if faltam := sorted(set(p.conversas) - achadas):
                raise ValueError(f"Conversas inexistentes: {', '.join(map(str, faltam))}.")

    def prever(self, p: ParamsPortatil, conn: sqlite3.Connection, config: ConfigCaso) -> dict:
        from kinsight.export import portatil

        return portatil.previa(
            conn,
            p.conversas,
            p.recorte(),
            p.modulos,
            midia=p.modo_midia(),
            tipos_midia=p.tipos_midia,
            fuso=config.timezone,
            emails_anexos=p.emails_anexos and not p.senha,
            emails_eml=p.emails_eml and not p.senha,
            emails_html=p.emails_html,
        )

    def executar(self, ctx: Contexto, p: ParamsPortatil) -> dict:
        from kinsight.export import portatil

        r = portatil.gerar(
            ctx.conn,
            ctx.config,
            pasta_saida(ctx.caso, ctx.config, p.pasta_destino),
            usuario=ctx.usuario,
            modulos=p.modulos,
            conversas=p.conversas,
            midia=p.modo_midia(),
            tipos_midia=p.tipos_midia,
            recorte=p.recorte(),
            predefinicao=p.predefinicao,
            acessos=p.leva_acessos(),
            senha=p.senha or None,
            emails_html=p.emails_html,
            emails_anexos=p.emails_anexos,
            emails_eml=p.emails_eml,
            etapa=lambda nome, total=None: ctx.etapa(nome, total),
            progresso=lambda f, t: ctx.progresso(f, t),
        )
        if r["mensagens_fora_do_recorte"] or r["conversas_sem_mensagem_no_recorte"]:
            ctx.log(
                f"Recorte: {r['mensagens_fora_do_recorte']} mensagem(ns) fora do pacote"
                + (
                    f"; {r['conversas_sem_mensagem_no_recorte']} conversa(s) sem nenhuma mensagem no recorte"
                    if r["conversas_sem_mensagem_no_recorte"]
                    else ""
                )
            )
        if r["fatos_fora_do_recorte"]:
            ctx.log(f"{r['fatos_fora_do_recorte']} fato(s) fora do pacote por citarem mensagem fora do recorte.")
        if r["videos_fora_por_tamanho"]:
            ctx.log(f"{r['videos_fora_por_tamanho']} vídeo(s) acima do limite de tamanho: fora do pacote.", "aviso")
        if r["anexos_fora_por_tipo"]:
            ctx.log(f"{r['anexos_fora_por_tipo']} anexo(s) de tipo não escolhido: fora do pacote.")
        if r["midia"] == "miniaturas":
            ctx.log("Pacote só com miniaturas: não contém os arquivos originais.", "aviso")
        ctx.log(
            f"{r['conversas']} conversas · {r['itens']} itens · {r['arquivos_copiados']} arquivos de mídia · "
            f"{r['miniaturas']} miniaturas · {r['palavras_indexadas']} palavras no índice de busca → {r['pasta']}"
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


# ─── Pacote do caso (exportar / importar o caso inteiro) ─────────────────────
