"""Execução da análise por LLM.

Fluxo por conversa (conversas diferentes rodam em paralelo, até ``max_concorrencia``):

1. monta o pedido do bloco (briefing + categorias + memória da conversa + itens);
2. se um pedido idêntico já foi respondido antes, reaproveita a resposta (retomada sem custo);
3. senão chama o modelo; itens que faltarem na resposta são pedidos de novo (até 2 vezes);
4. confere as citações ("trechos") contra o texto do item (transcrição, mensagem, legenda ou texto extraído
   do anexo; nunca a descrição por IA) e grava o resultado de cada item;
5. a memória devolvida alimenta o bloco seguinte da mesma conversa.

Cada bloco é gravado e confirmado no banco assim que termina (ponto de retomada).

Itens avulsos (``Plano.avulso``): blocos gravados com ``seq = -1``, começando pela memória que a conversa tinha
antes do item; a memória devolvida não substitui a da conversa (que é a da leitura em sequência).
"""

from __future__ import annotations

import difflib
import hashlib
import json
import re
import sqlite3
import threading
import unicodedata
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from typing import Any

from kinsight import llm_ajustes
from kinsight.casos import ConfigCaso
from kinsight.db import now_iso
from kinsight.llm.provedores import ErroDefinitivo, ErroLLM, Provedor
from kinsight.pipeline.blocos import ConversaPlano, Item, Plano, estimar_tokens
from kinsight.pipeline.conteudo import impressao, impressoes, texto_citavel
from kinsight.pipeline.prompt import (
    MAX_FIOS,
    MAX_PESSOAS,
    MEMORIA_VAZIA,
    TIPOS_ENTIDADE,
    contexto_hash,
    esquema_saida,
    mensagem_bloco,
    mensagem_sistema,
    versao_prompt,
)

REPEDIDOS = 2  # novas chamadas para itens que o modelo deixou de fora
LIMITE_FALHAS = 0.25  # aborta se mais de 25% dos blocos já processados falharem (mín. 8 blocos)


# ─── Conferência das citações ────────────────────────────────────────────────


def normalizar(texto: str) -> str:
    t = texto.casefold()
    if not t.isascii():  # ASCII não tem o que decompor nem acento para tirar (a maioria das mensagens)
        t = unicodedata.normalize("NFKD", t)
        t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"\W+", " ", t).strip()


def trecho_confere(trecho: str, transcricao_norm: str) -> bool:
    """O trecho aparece na transcrição (ignorando caixa, acentos e pontuação; aceita reticências)."""
    partes = [normalizar(p) for p in re.split(r"\.\.\.|…", trecho)]
    partes = [p for p in partes if p]
    return bool(partes) and all(p in transcricao_norm for p in partes)


SIMILARIDADE_MIN = 0.85  # para aceitar uma citação quase literal (ex.: "para" no lugar de "pra")
PALAVRAS_MIN = 4  # citações mais curtas só valem se forem literais
NEGACOES = {"nao", "nem", "nunca", "jamais", "ninguem", "nada"}
# Formas faladas que o modelo costuma "corrigir"; na comparação aproximada valem como iguais.
EQUIVALENTES = {"para": "pra", "estou": "to", "esta": "ta", "estava": "tava", "estavam": "tavam"}


def _palavras(texto: str) -> list[tuple[str, int, int]]:
    """Palavras normalizadas com a posição (início, fim) no texto original."""
    return [(normalizar(m.group()), m.start(), m.end()) for m in re.finditer(r"\w+", texto)]


def _localizar_aproximado(parte: str, texto: str, palavras: list[tuple[str, int, int]]) -> str | None:
    """Trecho literal do ``texto`` quase idêntico a ``parte``, ou None.

    Só aceita quando a semelhança palavra a palavra é alta e nada que mude o sentido difere:
    os números e as negações da citação têm de ser os mesmos do trecho encontrado.
    """
    alvo = [EQUIVALENTES.get(w, w) for w in normalizar(parte).split()]
    n = len(alvo)
    if n < PALAVRAS_MIN or not palavras:
        return None
    base = [EQUIVALENTES.get(p[0], p[0]) for p in palavras]
    sm = difflib.SequenceMatcher(autojunk=False)
    sm.set_seq2(alvo)
    melhor, inicio, fim = 0.0, 0, 0
    for tam in range(max(1, n - 2), n + 3):
        for i in range(0, max(1, len(base) - tam + 1)):
            sm.set_seq1(base[i : i + tam])
            if sm.real_quick_ratio() < SIMILARIDADE_MIN or sm.quick_ratio() < SIMILARIDADE_MIN:
                continue
            r = sm.ratio()
            if r > melhor:
                melhor, inicio, fim = r, i, i + tam
    if melhor < SIMILARIDADE_MIN:
        return None
    achado = base[inicio:fim]

    def sentido(ws: list[str]) -> tuple:
        return (sorted(w for w in ws if w.isdigit()), sum(w in NEGACOES for w in ws))

    if sentido(achado) != sentido(alvo):
        return None
    return texto[palavras[inicio][1] : palavras[fim - 1][2]]


def conferir_trecho(trecho: str, texto: str, norm: str, outros: dict[int, str] | None = None) -> dict:
    """Confere uma citação do modelo contra a transcrição do próprio áudio.

    - literal (ignorando caixa, acentos e pontuação): mantém a citação;
    - quase literal: troca pela redação exata da transcrição e guarda a do modelo em ``texto_llm``;
    - senão, ``confere`` = 0 e, se a frase for de outro áudio do mesmo bloco, ``outro_audio`` indica qual.
    """
    if trecho_confere(trecho, norm):
        return {"texto": trecho, "confere": 1}
    partes = [p.strip() for p in re.split(r"\.\.\.|…", trecho) if normalizar(p)]
    palavras = _palavras(texto)
    literais = []
    for p in partes:
        lit = p if normalizar(p) in norm else _localizar_aproximado(p, texto, palavras)
        if lit is None:
            break
        literais.append(lit)
    else:
        if literais:
            return {"texto": " … ".join(literais), "confere": 1, "texto_llm": trecho}
    r: dict[str, Any] = {"texto": trecho, "confere": 0}
    for audio_id, outro_norm in (outros or {}).items():
        if trecho_confere(trecho, outro_norm):
            r["outro_audio"] = audio_id
            break
    return r


def valor_confere(tipo: str, valor: str, transcricao_norm: str) -> bool:
    if tipo == "telefone":
        dig = re.sub(r"\D", "", valor)
        return len(dig) >= 4 and dig[-8:] in re.sub(r"\D", "", transcricao_norm)
    v = normalizar(valor)
    return bool(v) and v in transcricao_norm


# ─── Resultado ───────────────────────────────────────────────────────────────


@dataclass
class Estatisticas:
    blocos: int = 0
    blocos_cache: int = 0
    blocos_falha: int = 0
    itens: int = 0
    itens_faltando: int = 0
    tokens_entrada: int = 0
    tokens_saida: int = 0
    relevancia: dict[int, int] = field(default_factory=lambda: {0: 0, 1: 0, 2: 0, 3: 0})
    trechos_divergentes: int = 0
    trechos_ajustados: int = 0

    def somar(self, o: Estatisticas) -> None:
        for k in (
            "blocos",
            "blocos_cache",
            "blocos_falha",
            "itens",
            "itens_faltando",
            "tokens_entrada",
            "tokens_saida",
            "trechos_divergentes",
            "trechos_ajustados",
        ):
            setattr(self, k, getattr(self, k) + getattr(o, k))
        for k, v in o.relevancia.items():
            self.relevancia[k] += v


def _sanear_item(d: dict, categorias: set[str]) -> dict:
    rel = d.get("relevancia")
    rel = rel if isinstance(rel, int) and 0 <= rel <= 3 else 0
    cats = [c for c in (d.get("categorias") or []) if c in categorias]
    if rel < 2:
        return {"relevancia": rel, "categorias": cats, "resumo": "", "trechos": [], "entidades": []}
    ents = [e for e in (d.get("entidades") or []) if isinstance(e, dict) and str(e.get("valor") or "").strip()]
    return {
        "relevancia": rel,
        "categorias": cats,
        "resumo": str(d.get("resumo") or "").strip()[:500],
        "trechos": [str(t).strip()[:400] for t in (d.get("trechos") or []) if str(t).strip()][:3],
        "entidades": [
            {
                "tipo": e.get("tipo") if e.get("tipo") in TIPOS_ENTIDADE else "outro",
                "valor": str(e["valor"]).strip()[:200],
            }
            for e in ents
        ][:20],
    }


def _sanear_memoria(m: Any) -> dict:
    if not isinstance(m, dict):
        return dict(MEMORIA_VAZIA)
    pessoas = [
        {"nome": str(p.get("nome", ""))[:120], "papel": str(p.get("papel", ""))[:200]}
        for p in (m.get("pessoas") or [])
        if isinstance(p, dict) and p.get("nome")
    ]
    return {
        "resumo": str(m.get("resumo") or "")[:1500],
        "pessoas": pessoas[:MAX_PESSOAS],
        "fios_abertos": [str(f)[:300] for f in (m.get("fios_abertos") or []) if str(f).strip()][:MAX_FIOS],
    }


# ─── Analisador ──────────────────────────────────────────────────────────────


class Analisador:
    def __init__(
        self,
        conn: sqlite3.Connection,
        provedor: Provedor,
        config: ConfigCaso,
        *,
        reanalisar: bool = False,
        usuario: str | None = None,
        tarefa_uid: str | None = None,
        escopo: dict | None = None,
        log: Callable[[str, str], None] | None = None,
        paralelo: int | None = None,
    ):
        self.conn, self.prov, self.cc = conn, provedor, config
        self.paralelo = paralelo
        self.reanalisar = reanalisar
        self.lock = threading.Lock()
        self.parar = threading.Event()
        self.erro_fatal: Exception | None = None
        self._log = log or (lambda msg, nivel="info": None)
        self._mensagens_pendentes: list[tuple[str, str]] = []
        from kinsight.pipeline.conteudo import com_mensagens

        com_falante = conn.execute("SELECT 1 FROM vozes WHERE estado = 'confirmada' LIMIT 1").fetchone() is not None
        self.com_mensagens = com_mensagens(conn)
        versao = versao_prompt(self.com_mensagens)
        self.sistema = mensagem_sistema(config.briefing, config.categorias, com_falante, self.com_mensagens)
        self.schema = esquema_saida(config.categorias)
        self.chaves_cat = {c.chave for c in config.categorias}
        # Glossário do caso (calibração da IA): só quando o caso o liga, e só nos blocos em que os termos aparecem.
        from kinsight.calibracao_ia import glossario

        self.glossario = glossario.carregar(conn) if config.glossario_na_analise else []
        self.stats = Estatisticas()
        self.feitos = 0
        self.avulso = False
        p = provedor.perfil
        self.assinatura = {
            "tipo": p.tipo,
            "modelo": p.modelo,
            "temperature": p.temperature,
            "reasoning_effort": p.reasoning_effort,
            "think": p.think,
            "prompt": versao,
        }
        self.analise_id = conn.execute(
            "INSERT INTO analises(iniciado_em, estado, perfil, provedor, modelo, base_url, remoto, autorizacao, "
            "prompt_versao, contexto_hash, escopo, usuario, tarefa_uid) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                now_iso(),
                "executando",
                provedor.nome,
                p.tipo,
                p.modelo,
                p.base_url,
                int(provedor.remoto),
                config.autorizacao_llm_externo if provedor.remoto else None,
                versao,
                contexto_hash(
                    config.briefing, config.categorias, self.com_mensagens, glossario.assinatura(self.glossario)
                ),
                json.dumps(escopo or {}, ensure_ascii=False),
                usuario,
                tarefa_uid,
            ),
        ).lastrowid
        conn.commit()

    def log(self, mensagem: str, nivel: str = "info") -> None:
        """Pode ser chamado de qualquer thread; a gravação acontece na thread principal."""
        with self.lock:
            self._mensagens_pendentes.append((mensagem, nivel))

    def _descarregar_log(self) -> None:
        with self.lock:
            pend, self._mensagens_pendentes = self._mensagens_pendentes, []
        for msg, nivel in pend:
            self._log(msg, nivel)

    # ─── execução ────────────────────────────────────────────────────────────
    def executar(self, plano: Plano, ao_progredir: Callable[[int, int], None] | None = None) -> Estatisticas:
        """Roda o plano. ``ao_progredir(feitos, total)`` é chamado na thread de quem executa (pode levantar
        exceção para cancelar: as conversas em andamento terminam o bloco atual e param)."""
        total = plano.blocos
        self.avulso = plano.avulso
        conc = max(1, min(self.paralelo or self.prov.perfil.max_concorrencia, len(plano.conversas) or 1))
        estado = "concluida"
        try:
            with ThreadPoolExecutor(max_workers=conc, thread_name_prefix="kinsight-llm") as ex:
                pend = {ex.submit(self._conversa, c) for c in plano.conversas}
                try:
                    while pend:
                        _, pend = wait(pend, timeout=1.0, return_when=FIRST_COMPLETED)
                        self._descarregar_log()
                        if ao_progredir:
                            ao_progredir(self.feitos, total)
                        if self.erro_fatal:
                            raise self.erro_fatal
                except BaseException:
                    self.parar.set()
                    for f in pend:
                        f.cancel()
                    raise
            self._propagar_duplicatas(plano.duplicatas)
            if ao_progredir:
                ao_progredir(self.feitos, total)
        except BaseException as e:
            estado = "falhou" if isinstance(e, (ErroLLM, ErroDefinitivo, RuntimeError)) else "cancelada"
            raise
        finally:
            self._descarregar_log()
            self._finalizar(estado, len(plano.conversas))
        return self.stats

    def _finalizar(self, estado: str, n_conversas: int) -> None:
        s = self.stats
        with self.lock:
            self.conn.execute(
                "UPDATE analises SET estado=?, finalizado_em=?, conversas=?, blocos=?, blocos_cache=?, blocos_falha=?, "
                "itens=?, itens_faltando=?, tokens_entrada=?, tokens_saida=?, custo_usd=? WHERE id=?",
                (
                    estado,
                    now_iso(),
                    n_conversas,
                    s.blocos,
                    s.blocos_cache,
                    s.blocos_falha,
                    s.itens,
                    s.itens_faltando,
                    s.tokens_entrada,
                    s.tokens_saida,
                    self.prov.custo(s.tokens_entrada, s.tokens_saida),
                    self.analise_id,
                ),
            )
            self.conn.commit()

    def _conversa(self, cp: ConversaPlano) -> None:
        memoria = dict(cp.memoria or MEMORIA_VAZIA)
        for seq, bloco in enumerate(cp.blocos):
            if self.parar.is_set():
                return
            try:
                memoria = self._bloco(cp, seq, bloco, memoria)
            except ErroDefinitivo as e:
                self.erro_fatal = e
                self.parar.set()
                return
            with self.lock:
                self.feitos += 1
                s = self.stats
                if s.blocos >= 8 and s.blocos_falha / s.blocos > LIMITE_FALHAS and not self.erro_fatal:
                    self.erro_fatal = RuntimeError(
                        f"{s.blocos_falha} de {s.blocos} blocos falharam; análise interrompida. Veja o log."
                    )
                    self.parar.set()

    # ─── um bloco ────────────────────────────────────────────────────────────
    def _mensagens(self, cp: ConversaPlano, memoria: dict, itens: list[dict], so: list[int] | None = None):
        from kinsight.calibracao_ia.glossario import com_glossario

        user = mensagem_bloco(cp.cabecalho, memoria, itens, so)
        return [
            {"role": "system", "content": self.sistema},
            {"role": "user", "content": com_glossario(user, self.glossario) if self.glossario else user},
        ]

    def _hash(self, mensagens: list[dict]) -> str:
        bruto = json.dumps({"a": self.assinatura, "s": self.schema, "m": mensagens}, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(bruto.encode()).hexdigest()

    def _bloco(self, cp: ConversaPlano, seq: int, bloco: list[Item], memoria: dict) -> dict:
        itens = [
            {
                "ref": i + 1,
                "data": (it.ts_local or "data desconhecida")[:16].replace("T", " "),
                "duracao": it.duracao,
                "texto": it.texto,
                "duvidosa": it.duvidosa,
                "falante": it.falante,
            }
            for i, it in enumerate(bloco)
        ]
        if self.com_mensagens:
            for d, it in zip(itens, bloco, strict=True):
                d.update(
                    tipo=it.tipo,
                    de=it.de,
                    encaminhada=it.encaminhada,
                    partes=it.partes,
                    descricao=it.descricao,
                    contexto=it.contexto,
                )
        else:
            for d, it in zip(itens, bloco, strict=True):
                if it.contexto:  # só itens avulsos (o pedido em sequência continua igual)
                    d["contexto"] = it.contexto
        mensagens = self._mensagens(cp, memoria, itens)
        h = self._hash(mensagens)
        st = Estatisticas(blocos=1)

        anterior = None
        if not self.reanalisar:
            with self.lock:
                anterior = self.conn.execute(
                    "SELECT id, resposta, memoria FROM analise_blocos WHERE entrada_hash = ? AND estado IN "
                    "('ok','parcial') AND resposta IS NOT NULL ORDER BY id DESC LIMIT 1",
                    (h,),
                ).fetchone()
        if anterior:
            resposta, nova_mem = json.loads(anterior["resposta"]), json.loads(anterior["memoria"])
            estado, reuso, chamadas, dur, erro = "cache", anterior["id"], 0, 0.0, None
            st.blocos_cache = 1
        else:
            reuso, chamadas, dur, erro = None, 0, 0.0, None
            try:
                r = self.prov.gerar(mensagens, self.schema, "triagem")
                chamadas, dur = 1, r.duracao_s
                st.tokens_entrada += r.tokens_entrada
                st.tokens_saida += r.tokens_saida
                resposta = {"itens": [x for x in (r.dados.get("itens") or []) if isinstance(x, dict)]}
                nova_mem = _sanear_memoria(r.dados.get("memoria"))
                for _ in range(REPEDIDOS):
                    faltam = sorted({it["ref"] for it in itens} - {x.get("ref") for x in resposta["itens"]})
                    if not faltam or self.parar.is_set():
                        break
                    sub = [it for it in itens if it["ref"] in faltam]
                    r2 = self.prov.gerar(self._mensagens(cp, memoria, sub, faltam), self.schema, "triagem")
                    chamadas += 1
                    dur += r2.duracao_s
                    st.tokens_entrada += r2.tokens_entrada
                    st.tokens_saida += r2.tokens_saida
                    resposta["itens"] += [
                        x for x in (r2.dados.get("itens") or []) if isinstance(x, dict) and x.get("ref") in faltam
                    ]
                faltam = sorted({it["ref"] for it in itens} - {x.get("ref") for x in resposta["itens"]})
                estado = "parcial" if faltam else "ok"
                if faltam:
                    erro = f"sem resposta para as refs {faltam}"
            except ErroDefinitivo:
                raise
            except (ErroLLM, AttributeError, TypeError) as e:
                resposta, nova_mem, estado, erro = None, memoria, "falha", str(e)
                st.blocos_falha = 1
                st.itens_faltando += len(itens)  # sem resposta: também ficam sem classificação
                self.log(f"Bloco {seq + 1} da conversa #{cp.conversa_id} falhou: {e}", "aviso")

        audio_ids = [it.audio_id for it in bloco]
        with self.lock:
            bloco_id = self.conn.execute(
                "INSERT INTO analise_blocos(analise_id, conversa_id, seq, audio_ids, entrada_hash, pedido, resposta, "
                "memoria, estado, reuso_de, chamadas, tokens_entrada, tokens_saida, duracao_s, erro, criado_em) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    self.analise_id,
                    cp.conversa_id,
                    -1 if self.avulso else seq,
                    json.dumps(audio_ids),
                    h,
                    None if reuso else json.dumps(mensagens, ensure_ascii=False),
                    json.dumps(resposta, ensure_ascii=False) if resposta is not None else None,
                    json.dumps(nova_mem, ensure_ascii=False),
                    estado,
                    reuso,
                    chamadas,
                    st.tokens_entrada,
                    st.tokens_saida,
                    round(dur, 2),
                    erro,
                    now_iso(),
                ),
            ).lastrowid
            if resposta is not None:
                self._gravar_itens(bloco, resposta, bloco_id, st)
            if resposta is not None and not self.avulso:
                self.conn.execute(
                    "INSERT INTO memorias_conversa(conversa_id, bloco_id, memoria, atualizado_em) VALUES (?,?,?,?) "
                    "ON CONFLICT(conversa_id) DO UPDATE SET bloco_id=excluded.bloco_id, memoria=excluded.memoria, "
                    "atualizado_em=excluded.atualizado_em",
                    (cp.conversa_id, bloco_id, json.dumps(nova_mem, ensure_ascii=False), now_iso()),
                )
            self.conn.commit()
            self.stats.somar(st)
        return nova_mem

    def _gravar_itens(self, bloco: list[Item], resposta: dict, bloco_id: int, st: Estatisticas) -> None:
        por_ref = {}
        for x in resposta["itens"]:
            por_ref.setdefault(x.get("ref"), x)  # primeira resposta vale
        agora = now_iso()
        normas = {it.audio_id: normalizar(it.texto) for it in bloco}
        for i, it in enumerate(bloco):
            bruto = por_ref.get(i + 1)
            if bruto is None:
                st.itens_faltando += 1
                continue
            d = _sanear_item(bruto, self.chaves_cat)
            norm = normas[it.audio_id]
            outros = {a: n for a, n in normas.items() if a != it.audio_id}
            trechos = [conferir_trecho(t, it.texto, norm, outros) for t in d["trechos"]]
            if it.descricao:
                # Citação tirada da descrição por IA: não é texto do item (fica sem conferir, com o motivo).
                desc = normalizar(it.descricao)
                for t in trechos:
                    if not t["confere"] and trecho_confere(t["texto"], desc):
                        t["descricao_ia"] = 1
            st.trechos_divergentes += sum(1 for t in trechos if not t["confere"])
            st.trechos_ajustados += sum(1 for t in trechos if "texto_llm" in t)
            self._gravar_item(
                it.audio_id,
                d,
                trechos,
                bloco_id,
                agora,
                norm,
                herdado_de=None,
                texto_hash=impressao(it.texto, it.descricao),
            )
            st.itens += 1
            st.relevancia[d["relevancia"]] += 1

    def _gravar_item(
        self,
        audio_id: int,
        d: dict,
        trechos: list[dict],
        bloco_id: int,
        agora: str,
        norm: str,
        herdado_de: int | None,
        texto_hash: str | None,
    ) -> None:
        c = self.conn
        antes = c.execute("SELECT relevancia, triagem FROM llm_itens WHERE audio_id = ?", (audio_id,)).fetchone()
        manter_triagem = antes is not None and antes["relevancia"] == d["relevancia"]
        trechos_ok = None if not trechos else int(all(t["confere"] for t in trechos))
        c.execute(
            """
            INSERT INTO llm_itens(audio_id, bloco_id, analise_id, relevancia, categorias, resumo, trechos, trechos_ok,
                                  herdado_de, texto_hash, atualizado_em) VALUES (?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(audio_id) DO UPDATE SET bloco_id=excluded.bloco_id, analise_id=excluded.analise_id,
                relevancia=excluded.relevancia, categorias=excluded.categorias, resumo=excluded.resumo,
                trechos=excluded.trechos, trechos_ok=excluded.trechos_ok, herdado_de=excluded.herdado_de,
                texto_hash=excluded.texto_hash, atualizado_em=excluded.atualizado_em""",
            (
                audio_id,
                bloco_id,
                self.analise_id,
                d["relevancia"],
                json.dumps(d["categorias"]),
                d["resumo"] or None,
                json.dumps(trechos, ensure_ascii=False) if trechos else None,
                trechos_ok,
                herdado_de,
                texto_hash,
                agora,
            ),
        )
        if not manter_triagem:
            c.execute(
                "UPDATE llm_itens SET triagem=NULL, triagem_por=NULL, triagem_em=NULL WHERE audio_id=?", (audio_id,)
            )
        c.execute("DELETE FROM llm_item_categorias WHERE audio_id = ?", (audio_id,))
        c.executemany(
            "INSERT OR IGNORE INTO llm_item_categorias(audio_id, categoria) VALUES (?,?)",
            [(audio_id, k) for k in d["categorias"]],
        )
        c.execute("DELETE FROM mencoes WHERE audio_id = ?", (audio_id,))
        c.executemany(
            "INSERT INTO mencoes(audio_id, bloco_id, tipo, valor, valor_norm, confere) VALUES (?,?,?,?,?,?)",
            [
                (
                    audio_id,
                    bloco_id,
                    e["tipo"],
                    e["valor"],
                    normalizar(e["valor"]),
                    int(valor_confere(e["tipo"], e["valor"], norm)),
                )
                for e in d["entidades"]
            ],
        )
        # o que o analista tirou/pôs/trocou continua valendo sobre o resultado novo da IA
        llm_ajustes.aplicar(c, audio_id)

    def _propagar_duplicatas(self, duplicatas: dict[int, list[int]]) -> None:
        """Ocorrências repetidas (mesmo SHA-256) recebem o resultado da ocorrência analisada."""
        if not duplicatas:
            return
        with self.lock:
            agora = now_iso()
            for origem, copias in duplicatas.items():
                r = self.conn.execute("SELECT * FROM llm_itens WHERE audio_id = ?", (origem,)).fetchone()
                if r is None or r["analise_id"] != self.analise_id:
                    continue
                d = {
                    "relevancia": r["relevancia"],
                    "categorias": json.loads(r["categorias"] or "[]"),
                    "resumo": r["resumo"] or "",
                    "entidades": [
                        {"tipo": m["tipo"], "valor": m["valor"]}
                        for m in self.conn.execute("SELECT tipo, valor FROM mencoes WHERE audio_id = ?", (origem,))
                    ],
                }
                trechos = json.loads(r["trechos"] or "[]")
                imp = impressoes(self.conn, copias)
                for cid in copias:
                    self._gravar_item(
                        cid,
                        d,
                        trechos,
                        r["bloco_id"],
                        agora,
                        normalizar(texto_citavel(self.conn, cid)),
                        herdado_de=origem,
                        texto_hash=imp.get(cid, (None,))[0],
                    )
            self.conn.commit()


# ─── Estimativa (pré-visualização) ───────────────────────────────────────────


def estimar(plano: Plano, provedor: Provedor, config: ConfigCaso, paralelo: int | None = None) -> dict:
    sistema = estimar_tokens(mensagem_sistema(config.briefing, config.categorias, com_mensagens=plano.com_mensagens))
    memoria_media = 350
    entrada = plano.blocos * (sistema + memoria_media + 150) + plano.tokens_itens
    saida = plano.itens * 30 + int(plano.itens * 0.15 * 110) + plano.blocos * 250
    p = provedor.perfil
    conc = max(1, min(paralelo or p.max_concorrencia, len(plano.conversas) or 1))
    if p.tipo == "ollama":
        seg_bloco = lambda tin, tout: tin / 1500 + tout / 70 + 0.5  # medido: RTX 3060, gemma4:e4b  # noqa: E731
    else:
        seg_bloco = lambda tin, tout: 1.5 + tout / 90  # noqa: E731
    # Em paralelo, o tempo é limitado pela maior conversa (cadeia sequencial) ou pelo volume total.
    por_bloco_in = entrada / max(plano.blocos, 1)
    por_bloco_out = saida / max(plano.blocos, 1)
    t_bloco = seg_bloco(por_bloco_in, por_bloco_out)
    maior = max((len(c.blocos) for c in plano.conversas), default=0)
    segundos = max(plano.blocos * t_bloco / conc, maior * t_bloco)
    return {
        "perfil": provedor.nome,
        "modelo": p.modelo,
        "remoto": provedor.remoto,
        "concorrencia": conc,
        "conversas": len(plano.conversas),
        "blocos": plano.blocos,
        "itens": plano.itens,
        "itens_escopo": plano.itens_escopo,
        "sem_texto": plano.sem_texto,
        "repetidos": plano.repetidos,
        "com_mensagens": plano.com_mensagens,
        "por_tipo": plano.por_tipo,
        "contexto": plano.contexto,
        "tokens_entrada": entrada,
        "tokens_saida": saida,
        "segundos": int(segundos),
        "custo_usd": provedor.custo(entrada, saida),
        "observacao": "Estimativa. Blocos já respondidos com o mesmo pedido são reaproveitados sem custo.",
    }
