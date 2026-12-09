"""Calibração da IA com material do próprio caso.

- **Amostra de referência** (``amostra``): itens sorteados por faixa da nota da IA, rotulados pelo analista sem
  ver a nota; mede onde a IA erra neste caso (itens relevantes perdidos, falsos alarmes) e estima o efeito no
  caso inteiro.
- **Experimento** (``experimento``): refaz os pedidos dos itens da amostra com outra variante do prompt, sem
  gravar no resultado do caso, e compara com a linha de base.
- **Glossário** (``glossario``): apelidos, termos em código e grafias erradas confirmados pelo analista, que
  entram no pedido à IA só nos trechos em que aparecem.
"""
