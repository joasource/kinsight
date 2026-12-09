"""Prova de qualidade da janela de contexto: o modelo ainda acha o que importa com lotes maiores?

Monta uma conversa FICTÍCIA do tamanho de um lote real (fatos e dossiê) para a janela testada, com conversa
comum de enchimento e seis fatos plantados em posições conhecidas (começo, meio e fim). Roda os prompts e
esquemas reais da síntese e conta quantos fatos plantados o modelo encontrou citando o item certo, e quantos ele
achou mas atribuiu a outro item ("item errado"). Nenhum dado de caso é usado.

Os números dos itens imitam os de um caso de verdade (4 a 5 dígitos, com saltos onde há itens irrelevantes), e as
respostas passam pela mesma conversão ref → item da síntese real: o erro que a comparação em conversas de verdade
mostrou (lote maior, o modelo escrevia 392 em vez de 3392) aparece aqui como "item errado".

Regra: a janela é aceita se achar pelo menos ``TOLERANCIA`` do que a janela de referência acha.
"""

from __future__ import annotations

import random
import time
import unicodedata
from collections.abc import Callable

from kinsight.config import PerfilLLM
from kinsight.llm.provedores import ErroLLM, criar_provedor
from kinsight.sintese import dossie, fatos
from kinsight.sintese.base import ItemRel, Material, conferir_janela

TOLERANCIA = 0.95
BRIEFING = (
    "Investigação FICTÍCIA de teste: lavagem de dinheiro com pagamentos em espécie e Pix, bens em nome de "
    "terceiros (laranjas) e empresas de fachada. Interessam valores, contas, veículos, empresas, apelidos e "
    "encontros combinados."
)
CABECALHO = "Conversa fictícia de teste (dados inventados) · individual · 2 participantes"

# (frase, chave que precisa aparecer na resposta, posição relativa na conversa)
PLANTADOS: list[tuple[str, str, float]] = [
    ("Manda o Pix de R$ 4.730,00 pro Galego hoje ainda, na conta que ele passou ontem.", "4.730", 0.04),
    ("A entrega fica pro dia 14, no galpão da Rua das Acácias, depois das dez da noite.", "Acacias", 0.27),
    ("O carro novo vai no nome da cunhada, a Rosimeire, pra não aparecer no nosso.", "Rosimeire", 0.46),
    ("Separa 85 mil em espécie que o Tonhão busca na sexta, sem falar nada no telefone.", "Tonhao", 0.55),
    ("O depósito cai na conta da empresa Brasa Forte Eventos, aquela que só existe no papel.", "Brasa Forte", 0.74),
    ("Troca o chip, agora é o número final 7713, e apaga as mensagens antigas.", "7713", 0.96),
]

_PESSOAS = ["mãe", "Juninho", "a Cida", "o primo", "a vizinha", "o Marcão", "a Bia", "o tio Zé", "a madrinha"]
_COISAS = [
    "o bolo",
    "a feira",
    "o gás",
    "o remédio",
    "a roupa da escola",
    "o cachorro",
    "a conta de luz",
    "o carro na oficina",
    "a festa de domingo",
    "o jogo do Flamengo",
    "a chuva",
    "o almoço",
]
_FRASES = [
    "Oi, tudo bem? {p} perguntou de {c}, depois você vê isso com calma.",
    "Tô chegando aí umas {h} horas, segura {c} pra mim que eu levo.",
    "Kkkk viu {c}? {p} não para de falar disso desde cedo.",
    "Amanhã cedo eu passo na padaria e já resolvo {c}, fica tranquilo.",
    "{p} mandou um beijo, disse que semana que vem vem visitar por causa de {c}.",
    "Esqueci completamente de {c}, me lembra mais tarde por favor.",
    "Aqui tá tudo certo, só {c} que deu um trabalho hoje, mas resolveu.",
    "Você viu o grupo da família? {p} postou foto de {c}, ficou bonito.",
    "Vou deitar um pouco, depois a gente conversa sobre {c} e o resto.",
    "Liga pra {p} quando puder, é sobre {c}, nada urgente não.",
]


def _norm(t: str) -> str:
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    return " ".join(t.split())


def material_sintetico(alvo_tokens: int, custo: Callable[[ItemRel], int], semente: int) -> tuple[Material, dict]:
    """Conversa fictícia com cerca de ``alvo_tokens`` (na conta do lote) e os fatos plantados; devolve o material
    e {id do item plantado: chave}."""
    rnd = random.Random(semente)
    itens: list[ItemRel] = []
    total, n, num = 0, 0, rnd.randint(1200, 9000)
    while total < alvo_tokens * 0.95:
        n += 1
        num += rnd.randint(1, 3) if rnd.random() < 0.85 else rnd.randint(40, 900)
        texto = " ".join(
            rnd.choice(_FRASES).format(p=rnd.choice(_PESSOAS), c=rnd.choice(_COISAS), h=rnd.randint(5, 11))
            for _ in range(rnd.randint(1, 3))
        )
        it = ItemRel(
            audio_id=num,
            data=f"2024-03-{1 + n * 28 // 2000:02d} {8 + n % 12:02d}:{n % 60:02d}",
            relevancia=2,
            resumo=texto[:160],
            trechos=[texto[:80]],
            texto=texto,
            herdado=False,
        )
        itens.append(it)
        total += custo(it)
    plantados: dict[int, str] = {}
    for frase, chave, pos in PLANTADOS:
        i = min(len(itens) - 1, int(pos * len(itens)))
        it = itens[i]
        it.texto, it.resumo, it.trechos, it.relevancia = frase, frase, [frase], 3
        plantados[it.audio_id] = chave
    return Material(conversa_id=0, cabecalho=CABECALHO, memoria={}, itens=itens), plantados


def _conferir(entradas: list[tuple[str, list]], plantados: dict[int, str]) -> tuple[set[int], set[int]]:
    """(plantados achados citando o item certo, plantados achados só citando outro item). ``entradas`` são pares
    (texto da resposta, itens que ela cita)."""
    achou, errado = set(), set()
    for texto, refs in entradas:
        texto = _norm(texto)
        for a, chave in plantados.items():
            if _norm(chave) in texto:
                (achou if a in refs else errado).add(a)
    return achou, errado - achou


def _achados_fatos(dados: dict, plantados: dict[int, str]) -> tuple[set[int], set[int]]:
    return _conferir(
        [
            (
                " ".join(str(f.get(k) or "") for k in ("descricao", "valor", "trecho", "quando"))
                + " "
                + " ".join(str(x) for x in f.get("partes") or []),
                [f.get("audio")],
            )
            for f in dados.get("fatos") or []
            if isinstance(f, dict)
        ],
        plantados,
    )


def _achados_dossie(dados: dict, plantados: dict[int, str]) -> tuple[set[int], set[int]]:
    return _conferir(
        [
            (f"{e.get('nome') or ''} {e.get('papel') or ''} {e.get('texto') or ''}", list(e.get("audios") or []))
            for s in dossie.SECOES
            for e in dados.get(s) or []
            if isinstance(e, dict)
        ],
        plantados,
    )


def _posicoes(perdidos: list[int], plantados: dict[int, str]) -> list[str]:
    ordem = sorted(plantados)
    nomes = []
    for a in perdidos:
        rel = ordem.index(a) / max(1, len(ordem) - 1)
        nomes.append("começo" if rel < 0.2 else "fim" if rel > 0.8 else "meio")
    return nomes


def provar_janela(
    nome: str,
    perfil: PerfilLLM,
    janela: int,
    saida: int,
    repeticoes: int = 2,
    log: Callable[[str], None] = print,
    verificar: Callable[[], None] = lambda: None,
    fabrica=criar_provedor,
) -> dict:
    """Roda fatos e dossiê com lotes do tamanho que a janela usaria e conta os fatos plantados encontrados."""
    pw = perfil.model_copy(update={"context_window": janela, "max_tokens_saida": saida})
    lote_f, lote_d = fatos.tokens_lote(pw), dossie.tokens_lote(pw)
    res = {
        "janela": janela,
        "max_tokens_saida": saida,
        "lote_fatos": lote_f,
        "lote_dossie": lote_d,
        "achados": 0,
        "item_errado": 0,
        "total": 0,
        "perdidos_em": [],
        "erros": [],
        "chamadas": [],
    }
    prov = fabrica(nome, pw)
    try:
        for rep in range(repeticoes):
            for parte, lote, custo in (("fatos", lote_f, fatos._custo), ("dossie", lote_d, dossie._custo)):
                verificar()
                mat, plant = material_sintetico(lote, custo, semente=janela * 10 + rep)
                if parte == "fatos":
                    msgs = fatos.mensagens(mat, mat.itens, BRIEFING)
                    esquema = fatos.ESQUEMA
                else:
                    msgs = dossie._pedido(mat, mat.itens, BRIEFING, None)
                    esquema = dossie.ESQUEMA
                res["total"] += len(plant)
                t0 = time.monotonic()
                try:
                    r = prov.gerar(conferir_janela(pw, msgs, f"de teste ({parte})"), esquema, parte)
                except ErroLLM as e:
                    res["erros"].append(f"{parte}: {e}")
                    res["perdidos_em"] += _posicoes(list(plant), plant)
                    log(f"  {parte} (rodada {rep + 1}): falhou ({e})")
                    continue
                dt = time.monotonic() - t0
                if parte == "fatos":
                    achou, errado = _achados_fatos({"fatos": fatos.com_ids(r.dados, mat.itens)}, plant)
                else:
                    achou, errado = _achados_dossie(dossie.validar(r.dados, mat)[0], plant)
                res["achados"] += len(achou)
                res["item_errado"] += len(errado)
                res["perdidos_em"] += _posicoes([a for a in plant if a not in achou], plant)
                res["chamadas"].append(
                    {
                        "parte": parte,
                        "itens": len(mat.itens),
                        "tokens_entrada": r.tokens_entrada,
                        "tokens_saida": r.tokens_saida,
                        "segundos": round(dt, 1),
                    }
                )
                log(
                    f"  {parte} (rodada {rep + 1}): {len(achou)} de {len(plant)} fatos plantados"
                    + (f" ({len(errado)} achado(s) citando o item errado)" if errado else "")
                    + f" · {r.tokens_entrada} tokens de entrada · {round(dt)} s"
                )
    finally:
        prov.fechar()
    res["taxa"] = round(res["achados"] / res["total"], 3) if res["total"] else 0.0
    return res


def escolher(provas: list[dict]) -> tuple[int | None, str]:
    """A maior janela, sem erros, que fica a até (1 − TOLERANCIA) da melhor taxa de acerto: uma janela maior só é
    escolhida se acha (quase) tanto quanto a melhor."""
    if not provas:
        return None, "sem prova de qualidade"
    base = min(provas, key=lambda p: p["janela"])
    sem_erro = [p for p in provas if not p["erros"]] or [base]
    melhor = max(p["taxa"] for p in sem_erro)
    if melhor == 0:
        return base["janela"], "o modelo não achou os fatos plantados em nenhuma janela: fique na menor"
    boas = [p for p in sem_erro if p["taxa"] >= TOLERANCIA * melhor]
    escolhida = max(boas or [base], key=lambda p: p["janela"])
    resumo = ", ".join(f"{p['janela']}: {round(p['taxa'] * 100)}%" for p in sorted(provas, key=lambda p: p["janela"]))
    return escolhida["janela"], (
        f"maior janela que acha tanto quanto a melhor ({resumo}; poucas rodadas: diferença de um fato pode ser acaso)"
    )


def estimar_caso(conn, perfil: PerfilLLM, provas: list[dict], medidas: list[dict]) -> list[dict]:
    """Tempo aproximado da síntese (fatos + dossiês) do caso em cada janela provada: número de chamadas pelo
    material do caso; tempo por chamada = leitura do pedido (medida na prova) + resposta (tamanho médio das
    respostas reais do caso, ou o da prova) na velocidade medida."""
    from statistics import mean

    from kinsight.sintese.base import conversas_com_material, material

    mats = [m for m in (material(conn, c) for c in conversas_com_material(conn)) if m]
    if not mats or not provas:
        return []
    hist = {
        parte: conn.execute(
            "SELECT avg(tokens_saida) FROM sintese_ia WHERE chave LIKE ? AND tokens_saida > 0", (f"{parte}|%",)
        ).fetchone()[0]
        for parte in ("fatos", "dossie")
    }
    velocidade = {m["janela"]: m["tokens_s"] for m in medidas if m.get("tokens_s")}
    out = []
    for p in provas:
        pw = perfil.model_copy(update={"context_window": p["janela"], "max_tokens_saida": p["max_tokens_saida"]})
        vel = velocidade.get(p["janela"]) or (mean(velocidade.values()) if velocidade else 40.0)
        n = {
            "fatos": sum(fatos.lotes_previstos(m, pw) for m in mats),
            "dossie": sum(dossie.chamadas_previstas(m, pw) for m in mats),
        }
        seg = 0.0
        for parte in ("fatos", "dossie"):
            cs = [c for c in p["chamadas"] if c["parte"] == parte]
            if not cs:
                continue
            leitura = mean(max(0.0, c["segundos"] - c["tokens_saida"] / vel) for c in cs)
            saida = hist[parte] or mean(c["tokens_saida"] for c in cs)
            if hist[parte] and parte == "fatos":
                saida *= p["lote_fatos"] / fatos.TOKENS_LOTE  # lote maior, mais fatos por resposta
            seg += n[parte] * (leitura + saida / vel)
        out.append(
            {
                "janela": p["janela"],
                "chamadas_fatos": n["fatos"],
                "chamadas_dossie": n["dossie"],
                "segundos": round(seg),
            }
        )
    return out
