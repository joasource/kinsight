"""Pré-requisitos da Central de processamento: Ollama, modelo da busca, Whisper, rostos e GPU.

Para o analista saber, antes de pôr horas de tarefa na fila, o que falta na máquina e o comando que resolve. Só
consulta o que é barato: a lista de modelos do Ollama (``/api/tags``, que não carrega nenhum na GPU), a presença dos
pacotes (sem importá-los: o faster-whisper puxa o CTranslate2 e o CUDA) e os avisos dos rostos que já existiam. O
perfil remoto do caso não é consultado daqui (nada sai da máquina sem a tarefa que o usa)."""

from __future__ import annotations

import importlib.util

import httpx

from kinsight.llm import provedores


def _item(chave: str, titulo: str, ok: bool, mensagem: str, comando: str | None = None) -> dict:
    return {"chave": chave, "titulo": titulo, "ok": ok, "mensagem": mensagem, "comando": comando}


def _perfil_do_caso(cfg, nome: str):
    """(perfil, modelo) do nome do perfil do caso; detectado (``ollama/<modelo>``) herda o Ollama base. Sem chamar o
    Ollama (``perfil_por_nome`` confere a lista de modelos e recusaria o que saiu dele: aqui isso vira pendência)."""
    if nome in cfg.llm.perfis:
        p = cfg.llm.perfis[nome]
        return p, p.modelo
    if nome.startswith(provedores.PREFIXO_DETECTADO) and (base := provedores.perfil_base_ollama(cfg)):
        modelo = nome[len(provedores.PREFIXO_DETECTADO) :]
        return base[1], modelo
    return None, None


def requisitos(cfg, perfil: str | None = None) -> list[dict]:
    """Um item por pré-requisito, na ordem das etapas que dependem dele. ``perfil``: o perfil de IA do caso (vazio:
    o ativo da instalação)."""
    from kinsight.rostos.instalacao import avisos as avisos_rostos
    from kinsight.rostos.instalacao import ha_gpu_nvidia

    out: list[dict] = []
    # Uma consulta por endereço do Ollama (o perfil e o modelo da busca costumam estar no mesmo).
    listas: dict[str, set[str] | Exception] = {}

    def modelos(url: str) -> set[str] | Exception:
        url = url.rstrip("/")
        if url not in listas:
            try:
                listas[url] = {provedores._nome_modelo(m["name"]) for m in provedores._tags(url) if m.get("name")}
            except (httpx.HTTPError, ValueError, OSError) as e:
                listas[url] = e
        return listas[url]

    nome = perfil or cfg.llm.perfil_ativo
    p, modelo = _perfil_do_caso(cfg, nome)
    titulo = "IA local (Ollama)"
    if p is None:
        out.append(_item("ollama", titulo, False, f"O perfil de IA do caso ({nome}) não existe mais na instalação."))
    elif p.tipo != "ollama" or provedores.endpoint_remoto(p.base_url):
        out.append(
            _item(
                "ollama",
                "IA do caso",
                True,
                f"O caso usa o perfil {nome}, fora do Ollama local: não é consultado daqui.",
            )
        )
    else:
        lista = modelos(p.base_url)
        if isinstance(lista, Exception):
            out.append(
                _item(
                    "ollama",
                    titulo,
                    False,
                    f"O Ollama não responde em {p.base_url}: descrição, classificação e síntese não rodam.",
                    "ollama serve",
                )
            )
        elif provedores._nome_modelo(modelo) not in lista:
            out.append(
                _item(
                    "ollama",
                    titulo,
                    False,
                    f"O modelo {modelo} do perfil {nome} não está no Ollama: "
                    "descrição, classificação e síntese não rodam.",
                    f"ollama pull {modelo}",
                )
            )
        else:
            out.append(_item("ollama", titulo, True, f"Ollama no ar, com o modelo {modelo} (perfil {nome})."))

    emb = cfg.llm.embeddings
    lista = modelos(emb.base_url)
    titulo = "Modelo da busca"
    if isinstance(lista, Exception):
        msg = f"O Ollama não responde em {emb.base_url}: a busca por significado não indexa."
        out.append(_item("busca", titulo, False, msg, "ollama serve"))
    elif provedores._nome_modelo(emb.modelo) not in lista:
        msg = f"O modelo {emb.modelo} não está no Ollama: a busca por significado não indexa."
        out.append(_item("busca", titulo, False, msg, f"ollama pull {emb.modelo}"))
    else:
        out.append(_item("busca", titulo, True, f"Modelo {emb.modelo} no Ollama."))

    # O modelo do Whisper é baixado na primeira transcrição: conferir os arquivos dependeria do formato do cache
    # do Hugging Face, que muda entre versões.
    if importlib.util.find_spec("faster_whisper") is None:
        msg = "faster-whisper não instalado: a transcrição, a fala dos vídeos e as vozes não rodam."
        out.append(_item("whisper", "Whisper", False, msg, 'pip install -e ".[whisper,vozes]"'))
    else:
        msg = f"faster-whisper instalado; o modelo {cfg.transcricao.modelo} é baixado na primeira transcrição."
        out.append(_item("whisper", "Whisper", True, msg))

    avisos = avisos_rostos(cfg)
    falta = [a for a in avisos if a["tipo"] != "gpu"]
    if falta:
        mensagem = " ".join(a["mensagem"] for a in falta)
        out.append(_item("rostos", "Modelos de rosto", False, mensagem, falta[0]["comando"]))
    else:
        out.append(_item("rostos", "Modelos de rosto", True, "Detector e vetor de rostos baixados."))

    na_gpu = [
        n
        for n, d in (
            ("transcrição", cfg.transcricao.device),
            ("vozes", cfg.vozes.device),
            ("rostos", cfg.rostos.device),
        )
        if d.startswith("cuda")
    ]
    gpu = ha_gpu_nvidia()
    lenta = next((a for a in avisos if a["tipo"] == "gpu"), None)
    if na_gpu and not gpu:
        msg = (
            f"Configurado para a GPU ({', '.join(na_gpu)}), mas não há placa NVIDIA visível: "
            "essas etapas falham ou ficam muito lentas."
        )
        out.append(_item("gpu", "GPU", False, msg, "nvidia-smi"))
    elif lenta:
        out.append(_item("gpu", "GPU", False, lenta["mensagem"], lenta["comando"]))
    elif gpu:
        out.append(_item("gpu", "GPU", True, "Placa NVIDIA visível."))
    else:
        out.append(_item("gpu", "GPU", True, "Sem GPU; a configuração usa a CPU (bem mais devagar)."))
    return out
