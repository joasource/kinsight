"""Mescla de cada domínio do pacote no caso de destino: um módulo por família de resultado. Todos têm a mesma
assinatura (conexão, linhas, mapas, contagens, exemplos de conflito, progresso, contexto) e devolvem os itens tocados;
quem os chama, na ordem dos domínios e dentro do savepoint, é ``kinsight.resultados.mesclar``."""
