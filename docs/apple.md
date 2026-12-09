# Retorno da Apple como fonte do caso

Nota de desenho: como o kinsight lê a resposta da Apple a uma quebra de dados do iCloud. O código está em `src/kinsight/ingest/apple/`; os testes usam só `tests/apple_sintetico.py`.

## O que chega

- Zips nomeados `<alvo>-<CATEGORIA>-<id>.zip`; o alvo é o prefixo numérico de cada conta iCloud, e a categoria pode ter hífen (`FACETIME-LOG`, `MAIL-LOG`). A mesma categoria pode vir em várias partes.
- Em geral **stored** (sem compressão) e sem zip dentro de zip: um membro é um intervalo de bytes, o que permite leitura direta, pulo em vídeo e Range HTTP sem descompactar. Zip comprimido também é aceito (ramo próprio em `anexos_io`).
- Nomes de membro sem a flag UTF-8 estão em **CP850** (`zips.py`).
- Categorias: ACCOUNT (planilha da conta), CONTACTS (`.vcf`), MAIL / MAILHEADER (`.eml`), NOTES, CALENDARS (`.ics`), FACETIME-LOG, CLOUDPHOTOLIBRARY (fotos e vídeos, com `Deleted/` e `Expunged/`), ICLOUDDRIVE (inclui o backup do WhatsApp: `.enc` cifrados e `.tar` de mídia), BACKUP (backup do aparelho) e registros pequenos.

## Manter em zip, ler por membro

Princípios preservados: SHA-256 de tudo, todo resultado aponta para a origem, nada duplicado em disco.

- `fontes.tipo='apple_telematico'`, **uma fonte por alvo**.
- `fonte_arquivos`: um registro por zip, com SHA-256 conferido na importação e reconferível; zip alterado depois é recusado (divergente).
- `anexos.contentor_id` / `contentor_offset` / `contentor_tamanho` (e `audios.contentor_*` para o áudio dentro do zip) apontam a fatia; para membro dentro de `.tar`, o deslocamento soma o do tar e o do cabeçalho.
- **Acesso único em `anexos_io.py`:** `abrir_anexo` (arquivo solto ou fatia, seekable), `caminho_real` (caminho solto, ou cópia temporária/cache para quem precisa de arquivo de verdade: HEIC→JPEG, ffmpeg, OCR, Whisper, rostos) e a rota `/api/anexos/{id}/arquivo` com Range. Sempre `tem_arquivo_sql(...)` / `referencia(...)`, nunca `arquivo_local IS NOT NULL`.

## O que cada categoria vira

- **Conta:** `contas(numero='icloud:<apple id em minúsculas>', app='icloud')`, uma por Apple ID (o mesmo Apple ID em duas fontes junta numa conta). Os telefones da ACCOUNT ficam em `fontes.parametros.conta`, sem virar contas.
- **E-mail** → item `texto`, `app='email'`, conversa por correspondente; `Date:` em UTC; Enviados ou From = Apple ID dão `de_titular`; lixeira como apagado. MAILHEADER só entra se não há MAIL do alvo. Anexos pela **parte MIME** do `.eml` (`mime.py`, `anexos.contentor_parte`): `Origem.parte` confere o SHA-256 ao abrir.
- **Notas** → item `texto`; sem data no `.txt`, usa-se a do membro no zip com `ts_fonte='data_no_zip'`. As imagens da mesma pasta são anexos lidos do zip.
- **Agenda** → um item por evento, conversa por calendário; dia inteiro = meia-noite no fuso do caso.
- **Contatos** → `contatos` (agenda do titular), não itens.
- **FaceTime** → `ligacao`; o horário vem em hora do Pacífico e é convertido para UTC. Convite não prova que a ligação aconteceu: o texto diz isso.
- **Fotos do iCloud** (`itens/fotos.py`) → itens `imagem`/`video` a partir do `Metadata.txt`, com `Deleted/` como apagado; SHA-256 numa passada única por zip; HEIC→JPEG sob demanda (`midia/legivel.py`). Caminhos repetidos no mesmo zip (versões editadas) são arquivos diferentes.
- **iCloud Drive** (`itens/drive.py`) → conversa `arquivos` por pasta; `.zip`/`.dmg` nunca abertos.
- **WhatsApp no Drive** (`itens/whatsapp.py`, `tar.py`) → `.enc` só contados; os `.tar` percorridos; conversa reconstruída pelo JID do caminho; conta pelo telefone; sem remetente nem direção; `ts_fonte='mtime_backup'` (fora do "No mesmo momento"); miniatura sem mídia = `estado_origem='so_miniatura'`.
- **BACKUP do aparelho** (`backup.py`, `itens/backup_icloud.py`) → o `FileInfoList.zip` do último zip é o manifesto, com caminho original e datas de cada `F_<snapshot>_<hash>_<tam>_<sufixo>`. **Não é JSON:** lido por regex por registro (início em `[{"id":"F:`), com a junção sempre da ficha para o nome (`:`→`_`, `/`→`__`). `keyBag.txt` só para domínios, aparelho e snapshots, nunca chaves. Mídias do WhatsApp entram nas **mesmas conversas por JID** do Drive; mesmo SHA-256 de um item da fonte não cria segundo item (acrescenta a origem em `detalhes.backup_icloud[]`); documentos de `Documents/` em conversas `arquivos`; perfil, status e plist só inventário; miniaturas do backup desligadas por padrão.

As duas operações são `importar_apple` (inventário + SHA-256 + itens) e `ler_itens_apple` (relê os itens das fontes já importadas sem recalcular o SHA-256 dos zips). Ambas são idempotentes pelo `origem_id = "<zip>:<membro>"`.

## Fotos e backup: agora ou depois, de outro lugar, e mover

Os grupos grandes (`nomes.GRANDES`: fotos, backup) podem ser adiados (zip adiado = `sha256` NULL), importados depois de outra pasta e movidos; o estado fica em `fontes.parametros.grupos` (`grupos.py`, operações `importar_grupo_apple` e `mover_grupo`).

## Entregas

O leitor marca HEIC (`fmt="heic"`) e o pacote leva original + `.navegador.jpg`; o pacote do caso registra os zips em `pacote.json` (ao importar, `pasta_zips` e `pacote_caso.procurar_zips` os acham pelo SHA-256); a Integridade confere os zips (`stats/painel/integridade.py:zips_apple`); `export/contas_brutas/` entrega os zips do alvo inteiros, com manifesto.
