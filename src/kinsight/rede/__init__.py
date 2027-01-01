"""Rede de vínculos do caso: quem se comunica com quem, com a prova de cada ligação.

**Nó é a pessoa**, não a conversa nem a conta:

- o telefone é comparado pela chave de ``chave_telefone`` (com/sem DDI, com/sem o nono dígito), depois de tirar o
  prefixo de operadora das ligações (``0 15 27 99999-9999``): o mesmo número no WhatsApp, no SMS e nas ligações é
  um nó só, também entre aparelhos diferentes;
- a entidade **confirmada** junta os seus telefones confirmados num nó (``e:<id>``). A entidade só sugerida não
  junta nada: vira uma dica de nome no nó do telefone;
- o titular do aparelho é o nó do telefone da conta; as contas sem telefone do mesmo aparelho (ligações e SMS do
  chip, Messenger, Instagram) entram nele quando o aparelho tem um telefone só — senão, cada uma vira um nó;
- identificador que não é telefone (usuário de rede social, LID) é um nó próprio; grupo é um nó (``g:<jid>``);
- **contas juntadas** (escolha do analista, por aparelho, guardada na visão): todas as contas do aparelho viram um
  titular só (``a:<fonte>``), e o que os outros aparelhos ligam a qualquer um dos nós dessas contas vai para ele.

**Camadas** (o tipo da aresta):

- ``direta``: conversa individual entre o titular e o interlocutor (mensagens e ligações), com o sentido;
- ``grupo``: a pessoa escreveu no grupo (o remetente de cada mensagem);
- ``resposta``: dentro de um grupo, A respondeu (citou) uma mensagem de B;
- ``membro``: membro do grupo sem nenhuma mensagem no recorte (o membro calado), com a marca de administrador;
- ``conteudo``: o mesmo arquivo (SHA-256) em conversas de pessoas diferentes — passou pelas duas, o que **não**
  indica que conversaram entre si. Figurinha não entra (circula sozinha entre todos).
  Presente em mais de ``max_direto`` pessoas, vira um nó próprio (estrela);
- ``circulacao``: como ``conteudo``, mas o arquivo tem a marca de encaminhado em alguma conversa do caso (meme,
  corrente, vídeo viral): mostra que o conteúdo circulou, não um vínculo pessoal. Desligada por padrão;
- ``repasse``: P mandou um arquivo (ou um texto longo/encaminhado) para A, e **depois** A mandou o mesmo para D: a
  aresta liga P a D, com o sentido e quem fez a ponte (``via``);
- ``mencao``: A marcou C no texto do grupo (``@5527…``);
- ``citou``: A escreveu na mensagem (texto, transcrição ou texto da mídia) o telefone de C, ou o CPF/CNPJ de uma
  pessoa cadastrada — os identificadores citados (``kinsight.identificadores``), por regra. Desligada por padrão;
- ``agenda``: o titular do aparelho tem a pessoa salva nos contatos (com o nome salvo). Só entra quem já está na rede
  por outra camada ou está salvo em dois aparelhos;
- ``pix``: o telefone tem chave Pix em nome do titular financeiro (CPF/CNPJ), pela consulta importada ou pela escolha
  do analista.
- ``google``: a conta Google e o aparelho Android dos retornos do Google (nós ``gc:<ID da conta>`` e
  ``ad:<Android ID>``), ligados entre si e a quem já está na rede (telefone da conta ou de recuperação, e-mail de pessoa
  confirmada, IMEI do aparelho extraído por UFDR, titular das conversas do retorno). Só o que toca o resto da rede;
  fora das comunidades, dos caminhos, da intermediação e da IA. Desligada por padrão.

**Inferido pela IA** (sugestão, ``origem = "ia"``; as outras são ``observado``):

- ``citacao``: na mensagem de A, a IA identificou uma menção a C (nome resolvido pelo analista ou nome confirmado de
  uma pessoa; sem identificação, o nome citado vira um nó próprio);
- ``fato``: um fato extraído pela IA (transação, bem, evento) envolve as duas partes, com a soma dos valores.

Os filtros do caso valem (período, fontes, contas, tipos de item; só as fontes ativas, cada mensagem uma vez). Cada
aresta guarda os itens que a sustentam, que ``itens_do_vinculo`` devolve para a prova.
"""

from kinsight.rede.base import (
    _APPS,
    _RE_MARCACAO,
    _RE_TEL,
    _SUFIXOS_TEL,
    APPS_TELEFONE,
    CAMADAS,
    CAMADAS_CAMINHO,
    CAMADAS_COMUNIDADE,
    CAMADAS_IA,
    CAMADAS_SEM_CAMINHO,
    ESTADOS_CONTA,
    LIMIAR_FRONTEIRA,
    LIMITE_INTERMEDIACAO_EXATA,
    MAX_PASSOS_CAMINHO,
    MIN_COMUNIDADE,
    MIN_TEXTO_ENCAMINHADO,
    MIN_TEXTO_REPASSE,
    NOS_REDE_GRANDE,
    RODADAS_ESTABILIDADE,
    RODADAS_ESTABILIDADE_REDE_GRANDE,
    TIPOS_GOOGLE,
    TITULAR_DA_CONTA,
    Identidades,
    _Entidade,
    _exibir_conta,
    _id_bruto,
    chave_tel,
    digitos_tel,
    escolha_contas,
)
from kinsight.rede.camadas import (
    _agenda,
    _aparelhos,
    _citacoes,
    _conteudo,
    _fatos,
    _google,
    _marcacoes,
    _melhor_nome,
    _membros,
    _nos,
    _pix,
    _repasses,
    _respostas,
)
from kinsight.rede.modelo import (
    SQL_ITENS,
    _Aresta,
    _chave_conteudo,
    _contraparte,
    _Ocorrencia,
    _Rede,
    _remetente,
)
from kinsight.rede.montagem import (
    MAX_CACHE,
    MAX_VIGIAS,
    _cache,
    _construir,
    _impressao,
    _montar,
    _trava,
    _trava_vigias,
    _versao_dados,
    _vigias,
    aparelhos_separaveis,
)
from kinsight.rede.pessoa import (
    _ORIGEM_NOME,
    _entidade,
    identidade,
)
from kinsight.rede.saida import (
    _calcular_saida,
    _comunidades,
    _intermediacao,
    _itens,
    _rotulos,
    _saida,
    caminhos,
    custo_passo,
    itens_do_vinculo,
    juntar_dos_nos,
    provas_das_arestas,
    rede,
    rede_compactada,
    refazer,
)
from kinsight.stats.painel import _segundos  # a IA da rede usa rd._segundos

__all__ = [
    "APPS_TELEFONE",
    "CAMADAS",
    "CAMADAS_CAMINHO",
    "CAMADAS_COMUNIDADE",
    "CAMADAS_IA",
    "CAMADAS_SEM_CAMINHO",
    "ESTADOS_CONTA",
    "LIMIAR_FRONTEIRA",
    "LIMITE_INTERMEDIACAO_EXATA",
    "MAX_CACHE",
    "MAX_PASSOS_CAMINHO",
    "MAX_VIGIAS",
    "MIN_COMUNIDADE",
    "MIN_TEXTO_ENCAMINHADO",
    "MIN_TEXTO_REPASSE",
    "NOS_REDE_GRANDE",
    "RODADAS_ESTABILIDADE",
    "RODADAS_ESTABILIDADE_REDE_GRANDE",
    "SQL_ITENS",
    "TIPOS_GOOGLE",
    "TITULAR_DA_CONTA",
    "_APPS",
    "_ORIGEM_NOME",
    "_RE_MARCACAO",
    "_RE_TEL",
    "_SUFIXOS_TEL",
    "Identidades",
    "_Aresta",
    "_Entidade",
    "_Ocorrencia",
    "_Rede",
    "_agenda",
    "_aparelhos",
    "_cache",
    "_calcular_saida",
    "_chave_conteudo",
    "_citacoes",
    "_comunidades",
    "_construir",
    "_conteudo",
    "_contraparte",
    "_entidade",
    "_exibir_conta",
    "_fatos",
    "_google",
    "_id_bruto",
    "_impressao",
    "_intermediacao",
    "_itens",
    "_marcacoes",
    "_melhor_nome",
    "_membros",
    "_montar",
    "_nos",
    "_pix",
    "_remetente",
    "_repasses",
    "_respostas",
    "_rotulos",
    "_saida",
    "_segundos",
    "_trava",
    "_trava_vigias",
    "_versao_dados",
    "_vigias",
    "aparelhos_separaveis",
    "caminhos",
    "chave_tel",
    "custo_passo",
    "digitos_tel",
    "escolha_contas",
    "identidade",
    "itens_do_vinculo",
    "juntar_dos_nos",
    "provas_das_arestas",
    "rede",
    "rede_compactada",
    "refazer",
]
