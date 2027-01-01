"""Tarefas: execução de operações com fila, progresso, cancelamento e registro.

- A fila e o andamento ficam no banco da instância (``tarefas``), visíveis para a CLI e a web.
- Só uma tarefa por caso executa de cada vez (vale entre processos: CLI e servidor).
- Ao final, a execução é registrada de forma permanente no banco do caso (``execucoes``).
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
import traceback
import uuid
from dataclasses import replace
from typing import Any

from pydantic import ValidationError

from kinsight import formatos
from kinsight.api.respostas import conferir
from kinsight.casos import Caso, abrir_caso, ler_config, obter_caso
from kinsight.config import Config
from kinsight.db import audit, connect, now_iso
from kinsight.llm import uso
from kinsight.log import logger
from kinsight.tarefas.base import ESTADOS_FINAIS, Cancelada, Contexto, operacao
from kinsight.versao import VERSAO_COMPLETA

__all__ = ["Despachante", "Ocupado", "cancelar", "criar", "executar", "publica", "recuperar_interrompidas"]


log = logger(__name__)


class Ocupado(Exception):
    """Outra tarefa está executando neste caso."""


class _Encerrada(Exception):
    """A tarefa saiu da fila sem executar (cancelada antes de começar ou operação inexistente)."""


_PROCESSO_MORTO = "O processo que executava a tarefa terminou inesperadamente."


def _vivo(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def publica(row: sqlite3.Row) -> dict:
    d = dict(row)
    for k in ("parametros", "resultado"):
        d[k] = json.loads(d[k]) if d.get(k) else None
    d["cancelar"] = bool(d.get("cancelar"))
    return d


# Segredos das tarefas na fila (uid → campo → valor): só neste processo, apagados ao executar. Se o processo reinicia
# antes de a tarefa rodar, o segredo se perde e a tarefa falha com mensagem clara (nunca roda sem ele).
SEGREDO_OCULTO = "__segredo_oculto__"
_SEGREDOS: dict[str, dict[str, Any]] = {}


def _sem_segredos(op, params) -> str:
    """O JSON dos parâmetros como vai para o banco: o segredo vira ``SEGREDO_OCULTO`` (numa lista de um elemento,
    se o campo for uma lista, para o JSON continuar validando no tipo declarado do campo)."""
    d = params.model_dump(mode="json")
    for campo in op.segredos:
        valor = d.get(campo)
        if valor:
            d[campo] = [SEGREDO_OCULTO] if isinstance(valor, list) else SEGREDO_OCULTO
    return json.dumps(d, ensure_ascii=False)


def _com_segredos(op, params, uid: str):
    """Os parâmetros de volta com o segredo que a memória guardou; sem ele, a tarefa não roda."""
    guardados = _SEGREDOS.pop(uid, {})
    for campo in op.segredos:
        if getattr(params, campo, None) in (SEGREDO_OCULTO, [SEGREDO_OCULTO]):
            if campo not in guardados:
                raise ValueError(
                    f"O segredo “{campo}” só existe na memória do processo que criou a tarefa (que reiniciou ou é "
                    "outro): peça de novo."
                )
            params = params.model_copy(update={campo: guardados[campo]})
    return params


def criar(
    inst: sqlite3.Connection,
    caso: Caso,
    conn_caso: sqlite3.Connection,
    nome_op: str,
    parametros: dict[str, Any],
    *,
    usuario: str | None,
    origem: str,
    ip: str | None = None,
) -> dict:
    """Valida os parâmetros e põe a tarefa na fila. Levanta ValueError com mensagem para o usuário."""
    op = operacao(nome_op)
    try:
        params = op.Params.model_validate(parametros)
    except ValidationError as e:
        raise ValueError(
            "; ".join(f"{'.'.join(map(str, err['loc'])) or 'parâmetros'}: {err['msg']}" for err in e.errors())
        ) from e
    op.validar(params, conn_caso)
    uid = uuid.uuid4().hex
    gravaveis = _sem_segredos(op, params)
    if op.segredos:
        _SEGREDOS[uid] = {c: getattr(params, c) for c in op.segredos if getattr(params, c, None)}
    tid = inst.execute(
        "INSERT INTO tarefas(uid, caso_id, operacao, titulo, parametros, estado, usuario, origem, criado_em) "
        "VALUES (?,?,?,?,?,'fila',?,?,?)",
        (uid, caso.id, op.nome, op.rotulo(params), gravaveis, usuario, origem, now_iso()),
    ).lastrowid
    # Auditoria antes de confirmar a tarefa: se o caso está ocupado por outra operação longa gravando (o banco espera
    # 30 s e desiste), a tarefa não fica na fila sem registro e o pedido falha com mensagem clara em vez de 500.
    try:
        audit(conn_caso, usuario or origem, "tarefa_criar", f"{op.nome} #{tid}", gravaveis, ip)
    except sqlite3.OperationalError as e:
        inst.rollback()
        _SEGREDOS.pop(uid, None)
        raise ValueError("O caso está ocupado com outra operação gravando; tente de novo em instantes.") from e
    inst.commit()
    return publica(inst.execute("SELECT * FROM tarefas WHERE id = ?", (tid,)).fetchone())


def recuperar_interrompidas(inst: sqlite3.Connection, *, ao_iniciar: bool = False) -> int:
    """Marca como interrompidas as tarefas cujo processo não existe mais.

    ``ao_iniciar``: chamada pelo servidor antes de assumir qualquer tarefa, então uma tarefa gravada com o PID
    deste processo é de uma execução anterior que reutilizou o número. No contêiner o servidor é sempre o PID 1:
    sem isso, a tarefa em andamento quando o contêiner caiu ficaria "executando" para sempre e travaria o caso."""
    n = 0
    for t in inst.execute("SELECT id, pid FROM tarefas WHERE estado = 'executando'").fetchall():
        if not _vivo(t["pid"]) or (ao_iniciar and t["pid"] == os.getpid()):
            _interromper(inst, t["id"])
            n += 1
    inst.commit()
    return n


def _interromper(inst: sqlite3.Connection, tarefa_id: int) -> None:
    inst.execute(
        "UPDATE tarefas SET estado='interrompida', finalizado_em=?, erro=coalesce(erro, ?) WHERE id=?",
        (now_iso(), _PROCESSO_MORTO, tarefa_id),
    )


def _exclusiva(nome_op: str) -> bool:
    try:
        return operacao(nome_op).exclusiva
    except KeyError:
        return True


def _assumir(inst: sqlite3.Connection, tarefa_id: int) -> sqlite3.Row:
    """Marca a tarefa como executando se não houver outra ativa no mesmo caso (atômico).

    Levanta ``_Encerrada`` se a tarefa foi finalizada aqui sem executar (cancelada, ou operação que não existe
    mais nesta versão: sem isso ela voltaria à fila a cada rodada do despachante, para sempre)."""
    inst.execute("BEGIN IMMEDIATE")
    try:
        t = inst.execute("SELECT * FROM tarefas WHERE id = ?", (tarefa_id,)).fetchone()
        if t is None:
            raise KeyError(f"Tarefa {tarefa_id} não existe.")
        if t["estado"] != "fila":
            raise ValueError(f"Tarefa {tarefa_id} não está na fila (estado: {t['estado']}).")
        try:
            exclusiva = operacao(t["operacao"]).exclusiva
        except KeyError:
            log.error("Tarefa #%s: a operação %r não existe nesta versão", tarefa_id, t["operacao"])
            inst.execute(
                "UPDATE tarefas SET estado='falhou', finalizado_em=?, erro=? WHERE id=?",
                (now_iso(), f"A operação {t['operacao']!r} não existe nesta versão do kinsight.", tarefa_id),
            )
            inst.commit()
            raise _Encerrada() from None
        for outra in inst.execute(
            "SELECT id, pid, titulo, operacao FROM tarefas WHERE caso_id = ? AND estado = 'executando'", (t["caso_id"],)
        ).fetchall():
            if not _vivo(outra["pid"]):
                _interromper(inst, outra["id"])
            elif exclusiva or _exclusiva(outra["operacao"]) or outra["operacao"] == t["operacao"]:
                raise Ocupado(f"O caso já está executando a tarefa #{outra['id']} ({outra['titulo']}).")
        if t["cancelar"]:
            inst.execute("UPDATE tarefas SET estado='cancelada', finalizado_em=? WHERE id=?", (now_iso(), t["id"]))
            inst.commit()
            raise _Encerrada()
        inst.execute(
            "UPDATE tarefas SET estado='executando', pid=?, iniciado_em=?, batida_em=? WHERE id=?",
            (os.getpid(), now_iso(), now_iso(), tarefa_id),
        )
        inst.commit()
    except BaseException:
        if inst.in_transaction:
            inst.rollback()
        raise
    return inst.execute("SELECT * FROM tarefas WHERE id = ?", (tarefa_id,)).fetchone()


def _ler_formatos(ctx: Contexto, antes: formatos.Pendentes | None) -> None:
    """Lê o formato do que a operação gravou (``antes``: os que já estavam por ler e ficam para a operação Ler formato
    dos arquivos). A operação já terminou: cancelar ou falhar aqui só deixa os formatos por ler, nunca desfaz nem
    marca como falha o que ela gravou."""
    conn = ctx.conn
    conn.commit()  # o que a operação deixou aberto não pode ir junto num rollback da leitura
    try:
        alvo = formatos.pendentes(conn, antes)
        if n := formatos.total(alvo):
            ctx.etapa("Lendo o formato dos arquivos", n)
            formatos.preencher(conn, ctx.contador(n), alvo)
    except Cancelada:
        ctx.log("Leitura dos formatos interrompida (operação Ler formato dos arquivos).", "aviso")
    except Exception as e:
        conn.rollback()
        log.exception("Leitura dos formatos falhou")
        msg = f"Leitura dos formatos falhou ({type(e).__name__}: {e}); use a operação Ler formato dos arquivos."
        ctx.log(msg, "aviso")


def executar(cfg: Config, tarefa_id: int, ao_progredir=None) -> dict:
    """Executa uma tarefa da fila no processo/thread atual e devolve a tarefa finalizada.

    Levanta ``Ocupado`` se outra tarefa estiver executando no mesmo caso (a tarefa continua na fila).
    """
    inst = connect(cfg.instancia_db)
    try:
        try:
            t = _assumir(inst, tarefa_id)
        except _Encerrada:
            return publica(inst.execute("SELECT * FROM tarefas WHERE id = ?", (tarefa_id,)).fetchone())
        estado, resultado, erro = "concluida", None, None
        conn = None
        inicio = time.monotonic()
        try:
            # Já marcada como executando: daqui em diante qualquer falha precisa finalizar a tarefa, senão ela fica
            # "executando" com o PID vivo do servidor e o caso responde Ocupado até o servidor reiniciar.
            caso = obter_caso(inst, inst.execute("SELECT slug FROM casos WHERE id = ?", (t["caso_id"],)).fetchone()[0])
            op = operacao(t["operacao"])
            log.info("Tarefa #%s (%s) iniciada no caso %s por %s", tarefa_id, t["operacao"], caso.slug, t["usuario"])
            conn = abrir_caso(caso)
            params = _com_segredos(op, op.Params.model_validate_json(t["parametros"]), t["uid"])
            ctx = Contexto(cfg, caso, conn, ler_config(conn, caso.nome), inst, tarefa_id, t["usuario"], ao_progredir)
            # Consumo de IA: os provedores criados pela operação registram cada chamada no caso (llm/uso.py)
            with uso.medir(caso.db_path, origem=op.nome, tarefa_id=tarefa_id, usuario=t["usuario"]):
                antes = formatos.pendentes(conn) if op.formatos_depois == "novos" else None
                resultado = op.executar(ctx, params)
                if op.formatos_depois:
                    _ler_formatos(ctx, antes)
            if resultado:
                conferir(op.Resultado, resultado)
            if resultado and (aviso := op.parcial(resultado)):
                estado, erro = "parcial", aviso
                ctx.log(f"Concluída parcialmente: {aviso}", "aviso")
            else:
                ctx.log("Concluída.")
        except (Cancelada, KeyboardInterrupt):
            estado, erro = "cancelada", "Cancelada pelo usuário."
        except Exception as e:
            estado, erro = "falhou", f"{type(e).__name__}: {e}"
            log.exception("Tarefa #%s (%s) falhou após %.0f s", tarefa_id, t["operacao"], time.monotonic() - inicio)
            inst.execute(
                "INSERT INTO tarefa_eventos(tarefa_id, ts, nivel, mensagem) VALUES (?,?,?,?)",
                (tarefa_id, now_iso(), "erro", traceback.format_exc(limit=6)),
            )
        if estado != "falhou":
            log.info("Tarefa #%s (%s) %s em %.0f s", tarefa_id, t["operacao"], estado, time.monotonic() - inicio)
        fim = now_iso()
        inst.execute(
            "UPDATE tarefas SET estado=?, resultado=?, erro=?, finalizado_em=?, batida_em=? WHERE id=?",
            (
                estado,
                json.dumps(resultado, ensure_ascii=False, default=str) if resultado else None,
                erro,
                fim,
                fim,
                tarefa_id,
            ),
        )
        inst.commit()
        if conn is not None:
            try:
                # Falha/cancelamento: descarta qualquer escrita pendente antes de registrar a execução.
                if conn.in_transaction:
                    (conn.commit if estado in ("concluida", "parcial") else conn.rollback)()
                if (pasta := obter_caso(inst, caso.slug).pasta) != caso.pasta:
                    # O caso foi movido (mover_caso): a execução fica registrada no banco da pasta nova.
                    conn.close()
                    conn = abrir_caso(replace(caso, pasta=pasta))
                conn.execute(
                    "INSERT INTO execucoes(tipo, iniciado_em, finalizado_em, parametros, resultado, estado, usuario, "
                    "origem, versao, tarefa_uid) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (
                        t["operacao"],
                        t["iniciado_em"],
                        fim,
                        t["parametros"],
                        json.dumps(resultado if resultado else {"erro": erro}, ensure_ascii=False, default=str),
                        estado,
                        t["usuario"],
                        t["origem"],
                        VERSAO_COMPLETA,
                        t["uid"],
                    ),
                )
                conn.commit()
            finally:
                conn.close()
        return publica(inst.execute("SELECT * FROM tarefas WHERE id = ?", (tarefa_id,)).fetchone())
    finally:
        inst.close()


def cancelar(inst: sqlite3.Connection, tarefa_id: int) -> dict:
    """Pede o cancelamento. Na fila: cancela na hora. Executando: a operação para no próximo ponto seguro."""
    t = inst.execute("SELECT * FROM tarefas WHERE id = ?", (tarefa_id,)).fetchone()
    if t is None:
        raise KeyError(f"Tarefa {tarefa_id} não existe.")
    if t["estado"] in ESTADOS_FINAIS:
        return publica(t)
    if t["estado"] == "fila":
        inst.execute(
            "UPDATE tarefas SET estado='cancelada', cancelar=1, finalizado_em=?, "
            "erro='Cancelada antes de iniciar.' WHERE id=?",
            (now_iso(), tarefa_id),
        )
    else:
        inst.execute("UPDATE tarefas SET cancelar=1 WHERE id=?", (tarefa_id,))
    inst.commit()
    return publica(inst.execute("SELECT * FROM tarefas WHERE id = ?", (tarefa_id,)).fetchone())


class Despachante:
    """Executa em segundo plano, no servidor, as tarefas da fila (uma por caso de cada vez)."""

    def __init__(self, cfg: Config, intervalo: float = 2.0):
        self.cfg, self.intervalo = cfg, intervalo
        self._acordar = threading.Event()
        self._parar = threading.Event()
        self._ativos: dict[int, threading.Thread] = {}
        self._thread: threading.Thread | None = None

    def iniciar(self) -> None:
        inst = connect(self.cfg.instancia_db)
        try:
            recuperar_interrompidas(inst, ao_iniciar=True)
        finally:
            inst.close()
        self._thread = threading.Thread(target=self._laco, name="kinsight-despachante", daemon=True)
        self._thread.start()

    def parar(self) -> None:
        self._parar.set()
        self._acordar.set()

    def acordar(self) -> None:
        self._acordar.set()

    def _laco(self) -> None:
        while not self._parar.is_set():
            try:
                self._rodada()
            except Exception:
                log.exception("Falha no laço do despachante de tarefas (tenta de novo em %.0f s)", self.intervalo)
            self._acordar.wait(self.intervalo)
            self._acordar.clear()

    def _rodada(self) -> None:
        self._ativos = {c: th for c, th in self._ativos.items() if th.is_alive()}
        inst = connect(self.cfg.instancia_db)
        try:
            proximas = inst.execute(
                "SELECT caso_id, min(id) AS id FROM tarefas WHERE estado = 'fila' AND origem = 'web' GROUP BY caso_id"
            ).fetchall()
        finally:
            inst.close()
        for r in proximas:
            if r["caso_id"] in self._ativos:
                continue
            th = threading.Thread(target=self._rodar, args=(r["id"],), name=f"kinsight-tarefa-{r['id']}", daemon=True)
            self._ativos[r["caso_id"]] = th
            th.start()

    def _rodar(self, tarefa_id: int) -> None:
        try:
            executar(self.cfg, tarefa_id)
        except Ocupado:
            pass  # tarefa da CLI em andamento; tenta de novo na próxima rodada
        except Exception:
            log.exception("Falha ao executar a tarefa #%s", tarefa_id)
        finally:
            self._acordar.set()
