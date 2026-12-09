"""De onde cada item e arquivo veio: zip, membro, fonte e a referência de origem."""

from __future__ import annotations

import json
import sqlite3

from kinsight.ingest.google import citacao as citacao_google

from .base import ROTULO_DECODIFICADOR, ROTULO_ESTADO

TELEMATICOS = ("apple_telematico", "google_telematico")


def onde_no_zip(a: dict, x: dict) -> str:
    """Onde está o anexo de um item entregue pela Apple ou pelo Google: ``zip › arquivo`` e, no anexo de e-mail, o
    e-mail e qual anexo dele (no Gmail, o mbox entra uma vez só, e o e-mail vai pela posição nele)."""
    if a.get("fonte_tipo") == "apple_telematico":
        partes = [a.get("container") or "—", x.get("membro") or "—"]
    elif x.get("aninhado"):  # Gmail: ``contentor_nome`` é a linha do mbox, que já inclui o caminho do zip interno
        interno, _, _, mbox, _ = json.loads(x["aninhado"])
        inicio, tamanho = x.get("contentor_offset") or 0, x.get("contentor_tamanho") or 0
        partes = [
            interno,
            mbox.removeprefix(interno + "/"),
            f"e-mail ({tamanho} bytes a partir do byte {inicio} do mbox)",
        ]
    else:
        partes = [
            x.get("contentor_nome") or a.get("container") or "—",
            x.get("contentor_membro") or x.get("membro") or "—",
        ]
    if x.get("contentor_parte") is not None:  # índice a partir de 0 na lista de anexos do e-mail
        partes.append(f"anexo n.º {int(x['contentor_parte']) + 1} do e-mail")
    return " › ".join(partes)


def arquivos_entregues(conn: sqlite3.Connection, fontes: list[dict]) -> list[dict]:
    """Os zips que a Apple ou o Google entregaram, por fonte, com os hashes (cadeia de custódia)."""
    saida = []
    for f in fontes:
        if f["tipo"] not in TELEMATICOS:
            continue
        linhas = [
            dict(r)
            for r in conn.execute(
                "SELECT zip_nome, tamanho, sha256, sha512, sha512_google, contentor_pai_id FROM fonte_arquivos "
                "WHERE fonte_id = ? AND coalesce(categoria, '') <> 'mbox' ORDER BY zip_nome",
                (f["id"],),
            )
        ]
        par = f.get("parametros") or {}
        par = json.loads(par) if isinstance(par, str) else par
        saida.append(
            {
                "fonte_id": f["id"],
                "rotulo": f["rotulo"],
                "tipo": f["tipo"],
                "pdf": par.get("pdf_hashes"),
                "externos": [x for x in linhas if x["contentor_pai_id"] is None],
                "internos": [
                    x | {"comparacao": citacao_google.comparacao_pdf(x["sha512"], x["sha512_google"])}
                    for x in linhas
                    if x["contentor_pai_id"] is not None
                ],
            }
        )
    return saida


def referencia_origem(x: dict) -> list[tuple[str, str]]:
    """Onde o item está no material de origem, em pares (campo, valor), do mais geral ao mais específico."""
    fonte = x.get("fonte_rotulo") or f"fonte #{x['fonte_id']}"
    arq = (x.get("fonte_caminho") or "").replace("\\", "/").rsplit("/", 1)[-1]
    out = [
        ("Fonte", f"#{x['fonte_id']} {fonte}" + (f" — {arq}" if arq else "")),
        ("SHA-256 da fonte", x.get("fonte_sha256") or "—"),
    ]
    if x.get("fonte_tipo") == "ufdr" and x.get("decodificador") == "arquivo":
        try:
            arq = (json.loads(x.get("detalhes") or "{}") or {}).get("arquivo_aparelho") or {}
        except ValueError:
            arq = {}
        out += [
            ("ID do arquivo no relatório (UFDR)", x.get("origem_id") or "—"),
            ("Caminho no aparelho", x.get("path") or "—"),
            ("Pasta", arq.get("pasta") or "—"),
            ("Criado / modificado (aparelho, UTC)", f"{arq.get('criado') or '—'} / {arq.get('modificado') or '—'}"),
            ("Estado na origem", ROTULO_ESTADO.get(x.get("estado_origem"), x.get("estado_origem") or "—")),
            ("Vínculo com mensagem", "nenhum (arquivo encontrado no aparelho)"),
        ]
    elif x.get("fonte_tipo") == "apple_telematico":
        try:
            det = json.loads(x.get("detalhes") or "{}") or {}
        except ValueError:
            det = {}
        locais = det.get("origem") or []
        backup = det.get("backup_icloud") or []
        proprio = next((e for e in backup if e.get("origem_id") == x.get("origem_id")), None)
        # No backup do iCloud o arquivo do zip não tem nome (``F_<snapshot>_<hash>…``): o caminho e a data vêm do
        # manifesto (FileInfoList) e ``path`` do item já é o caminho no aparelho.
        no_zip = (proprio["arquivo"].split(" › ", 1)[-1] if proprio else None) or x.get("path") or "—"
        out += [
            ("Zip de origem", x.get("container") or "—"),
            ("SHA-256 do zip", x.get("zip_sha256") or "—"),
            ("Arquivo no zip", no_zip),
            *(
                [
                    ("Caminho no aparelho (manifesto do backup)", proprio.get("caminho_original") or "—"),
                    ("Modificado no aparelho (UTC, manifesto)", proprio.get("modificado_em") or "—"),
                    ("Snapshot do backup", proprio.get("snapshot") or "—"),
                ]
                if proprio
                else []
            ),
            ("Aplicativo", x.get("app") or "—"),
            ("ID da mensagem", x.get("msg_uid") or "—"),
            ("Decodificação", ROTULO_DECODIFICADOR.get(x.get("decodificador"), x.get("decodificador") or "—")),
            ("Estado na origem", ROTULO_ESTADO.get(x.get("estado_origem"), x.get("estado_origem") or "—")),
        ]
        # o mesmo conteúdo também está no backup (item do Drive que ganhou a origem do backup, ou repetido nele)
        for e in (e for e in backup if e is not proprio):
            out.append(
                (
                    "Também no backup do iCloud",
                    f"{e.get('arquivo') or '—'} · caminho no aparelho {e.get('caminho_original') or '—'} · "
                    f"modificado {e.get('modificado_em') or '—'} (UTC, manifesto)",
                )
            )
        for o in locais:
            if o.get("tabela") or o.get("offset"):
                out.append(("Lido de", " · ".join(p for p in (o.get("tabela"), o.get("offset")) if p)))
    elif x.get("fonte_tipo") == "google_telematico":
        try:
            det = json.loads(x.get("detalhes") or "{}") or {}
        except ValueError:
            det = {}
        out += citacao_google.pares(x["origem_google"])
        out.append(("ID do evento", x.get("msg_uid") or "—"))
        if det.get("data_aproximada"):
            out.append(("Sobre a data", det["data_aproximada"]))
    elif x.get("fonte_tipo") == "ufdr":
        out += [
            ("ID do item no relatório (UFDR)", x.get("origem_id") or "—"),
            ("ID da mensagem no aplicativo", x.get("msg_uid") or "—"),
            ("Aplicativo", x.get("app") or "—"),
            ("Decodificação", ROTULO_DECODIFICADOR.get(x.get("decodificador"), x.get("decodificador") or "—")),
            ("Estado na origem", ROTULO_ESTADO.get(x.get("estado_origem"), x.get("estado_origem") or "—")),
        ]
        try:
            locais = (json.loads(x.get("detalhes") or "{}") or {}).get("origem") or []
        except ValueError:
            locais = []
        for n, o in enumerate(locais, 1):
            partes = [o.get("arquivo") or "?"]
            if o.get("tabela"):
                partes.append(f"tabela {o['tabela']}")
            if o.get("offset"):
                partes.append(f"offset {o['offset']}")
            out.append((f"Lido de ({n})" if len(locais) > 1 else "Lido de", " · ".join(partes)))
    else:
        out += [("ID no IPED", str(x.get("iped_id") or "—")), ("Caminho no IPED", x.get("path") or "—")]
    return out
