"""Filtros prontos da página Análise (o combo "Filtro", como os pré-definidos do IPED).

Cada um é só uma combinação dos filtros que já existem, com os parâmetros da URL do Explorador: escolher um deles
na interface é o mesmo que marcar esses filtros à mão. A interface esconde os que não mostram nada no caso.
"""

from __future__ import annotations

# (id, nome, dica, parâmetros da URL, condição para valer no caso — SQL, opcional)
FILTROS: tuple[tuple[str, str, str, dict[str, str], str | None], ...] = (
    ("apagados", "Apagados no aparelho", "Recuperados pela extração", {"apagado": "true"}, None),
    (
        "sem-miniaturas",
        "Sem as miniaturas do backup",
        "Esconde as imagens de que só a miniatura veio no backup do WhatsApp (a mídia não está lá)",
        {"so_miniatura": "false"},
        "EXISTS (SELECT 1 FROM audios WHERE estado_origem = 'so_miniatura')",
    ),
    (
        "so-miniaturas",
        "Só miniaturas do backup",
        "A mídia não está no backup do WhatsApp; só a miniatura de ~1,5 KB (prova de que ela existiu)",
        {"so_miniatura": "true"},
        "EXISTS (SELECT 1 FROM audios WHERE estado_origem = 'so_miniatura')",
    ),
    (
        "nao-localizados",
        "Áudios sem arquivo localizado",
        "O áudio está no relatório da extração, mas o arquivo não foi achado",
        {"itens": "audio", "localizado": "false"},
        None,
    ),
    (
        "texto-midias",
        "Com texto lido das mídias",
        "OCR, PDF, fala do vídeo ou descrição de imagem",
        {"com_midia": "true"},
        None,
    ),
    (
        "repetidas",
        "Repetidas entre fontes",
        "A mesma mensagem registrada por mais de um aparelho",
        {"duplicatas": "so"},
        None,
    ),
    (
        "emails-pessoais",
        "E-mails pessoais e enviados",
        "Gmail: a categoria Pessoal e o que o titular enviou (sem promoções, atualizações e redes sociais)",
        {"categoria_gmail": "Pessoal,Enviados"},
        "EXISTS (SELECT 1 FROM audios WHERE app = 'email' AND origem = 'google')",
    ),
    (
        "drive-compartilhados",
        "Drive: compartilhados",
        "Arquivos do Google Drive com link público ou compartilhados com pessoas ou grupos",
        {"compartilhado": "true"},
        "EXISTS (SELECT 1 FROM audios WHERE app = 'google_drive')",
    ),
    (
        "pesquisas-google",
        "Pesquisas no Google",
        "Minha Atividade: o que foi pesquisado, pedido ao Assistente ou perguntado ao Gemini, e as rotas",
        {"atividade": "pesquisa"},
        "EXISTS (SELECT 1 FROM audios WHERE app = 'google_atividade')",
    ),
    (
        "lugares-consultados",
        "Lugares consultados",
        "Minha Atividade: lugares abertos ou pesquisados, com coordenadas (não é onde o aparelho estava)",
        {"lugar_consultado": "true"},
        "EXISTS (SELECT 1 FROM audios WHERE app = 'google_atividade')",
    ),
    (
        "lugar-reconhecido",
        "Lugar reconhecido na imagem",
        "Google Fotos: o Google reconheceu um lugar pelo que aparece na imagem. É palpite, não é a localização",
        {"com_lugar_reconhecido": "true"},
        "EXISTS (SELECT 1 FROM audios WHERE app = 'google_fotos' "
        "AND json_array_length(detalhes, '$.google_fotos.ponto_sugerido') > 0)",
    ),
    ("madrugada", "De madrugada (0h–5h)", "Entre 0h e 5h59 no fuso do caso", {"hora_de": "0", "hora_ate": "5"}, None),
    ("fim-de-semana", "Fim de semana", "Sábado ou domingo, no fuso do caso", {"dia_semana": "0,6"}, None),
    (
        "ia-nao-triados",
        "Relevantes pela IA, não triados",
        "Relevância da IA 2 ou mais, sem decisão na Triagem",
        {"llm_rel_min": "2", "triagem": "pendente"},
        None,
    ),
    (
        "fora-da-triagem",
        "Fora da Triagem",
        "Sem análise de texto ou com relevância da IA abaixo de 2",
        {"fora_da_triagem": "true"},
        "EXISTS (SELECT 1 FROM llm_itens)",
    ),
    (
        "voz-diverge",
        "Voz diferente do remetente",
        "A voz do áudio não é a do remetente declarado",
        {"voz_remetente": "diverge"},
        None,
    ),
    ("sem-marcador", "Sem marcador", "Itens sem nenhum marcador do analista", {"com_tag": "false"}, None),
    ("nao-verificados", "Não verificados", "Ainda não marcados como verificados", {"verificado": "false"}, None),
    (
        "audios-longos",
        "Áudios com mais de 1 minuto",
        "Duração de 60 segundos ou mais",
        {"itens": "audio", "dur_min": "60"},
        None,
    ),
)


def valor(v: str) -> bool | int | str:
    """O parâmetro da URL no tipo que ``get_filtros`` recebe."""
    if v in ("true", "false"):
        return v == "true"
    return int(v) if v.isdigit() else v
