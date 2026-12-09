/* ─── Item do Google: de onde veio e o que o retorno diz dele ───
   Só no pacote e no portátil (ao vivo, a interface do kinsight já mostra). Os blocos repetem, linha a linha, os da
   interface (web/src/components/Bloco*.tsx), para o analista ler o mesmo nos dois lugares. */

const rotuloOrigemId = (it) => {
  const tipo = tipoFonte(it.fonte);
  return tipo === "ufdr" ? "id Cellebrite" : tipo === "google_telematico" ? "ID no Google" : "ID na origem";
};

// Datas dos detalhes vêm em UTC; no fuso do caso (sem ele, no de quem lê).
function dataGoogle(v) {
  if (!v) return "";
  const d = new Date(v);
  if (isNaN(d)) return String(v);
  try {
    return d.toLocaleString("pt-BR", { timeZone: INFO?.fuso || undefined }).replace(",", "");
  } catch {
    return d.toLocaleString("pt-BR").replace(",", "");
  }
}

const gLinha = (rot, v) => (v == null || v === "" || v === false ? "" : `<dt>${rot}</dt><dd>${v}</dd>`);
const gAviso = (t) => `<div class="nota-mini g-aviso">${t}</div>`;
const gKv = (linhas) => {
  const h = linhas.join("");
  return h ? `<dl class="kv g-kv">${h}</dl>` : "";
};
const gLista = (titulo, itens) => (itens.length ? `<h6>${titulo}</h6><ul class="g-lista">${itens.map((x) => `<li>${x}</li>`).join("")}</ul>` : "");
const gQuando = (v) => esc(dataGoogle(v));
const gMono = (v) => (v ? `<code>${esc(v)}</code>` : "");

// Os pares do relatório (ingest/google/citacao.py:pares), do mais geral ao mais específico.
// `a`: o anexo aberto; o vídeo da Live Photo tem o zip dele (outra parte da entrega que a da foto).
function citacaoGoogle(it, c, a) {
  if (!it.google) return [];
  const g = a?.google ? { conta: it.google.conta, produto: it.google.produto, ...a.google } : it.google;
  const z = (id) => (id != null && c?.zips_google?.[id]) || {};
  const ext = z(g.externo),
    int = z(g.interno),
    mbox = z(g.mbox);
  const pdf = int.sha512_google ? `${int.sha512_google} — ${int.confere}` : int.confere;
  return [
    ["Conta Google", g.conta],
    ["Produto do Google", g.produto],
    ["Zip entregue pelo Google", ext.nome],
    ["SHA-256 do zip entregue", ext.sha256],
    ["Zip de origem (dentro da entrega do Google)", int.nome],
    ["SHA-256 do zip", int.sha256],
    ["SHA-512 do zip (calculado)", int.sha512],
    ["SHA-512 do zip (PDF do Google)", pdf],
    ["Arquivo no zip", g.membro],
    ["SHA-256 do arquivo de e-mails (mbox)", mbox.sha256],
    ["Posição no arquivo", g.pos],
  ].filter((p) => p[1]);
}
const citacaoGoogleHtml = (it, c, a) => gKv(citacaoGoogle(it, c, a).map(([r, v]) => gLinha(r, `<span class="hash">${esc(v)}</span>`)));

// Uma linha para o PDF e o Word.
function linhaGoogle(it, c) {
  const g = it.google;
  if (!g) return [];
  const int = c?.zips_google?.[g.interno] || {};
  return [
    g.conta,
    g.produto,
    int.nome,
    int.sha512 && `SHA-512 ${int.sha512} (${int.confere === "confere" ? "confere com o PDF do Google" : int.confere})`,
  ].filter(Boolean);
}

function blocoGmail(g, outras) {
  const DATAS = {
    aberto: "Aberto",
    arquivado: "Arquivado",
    respondido: "Respondido",
    estrela: "Estrela",
    lixeira: "Lixeira",
    apagado: "Apagado",
  };
  const e = g.entrega;
  let h = gKv([
    gLinha("Categoria", esc(g.categoria || "")),
    gLinha("Rótulos", esc((g.rotulos || []).join(", "))),
    gLinha("Conversa (thread)", gMono(g.thread)),
    ...Object.entries(DATAS).map(([k, rot]) => gLinha(rot, gQuando(g.datas?.[k]))),
    gLinha("Apagado definitivamente", gQuando(g.apagado_em)),
    gLinha("Também na conta", esc((outras || []).join(", "))),
  ]);
  if (g.sem_informacao) h += gAviso("O retorno não trouxe o MessageInformation deste e-mail.");
  if (e?.ip_conexao)
    h +=
      gKv([
        gLinha("IP de conexão", gMono(e.ip_conexao)),
        gLinha("Servidor", esc([e.host, e.ehlo && `EHLO ${e.ehlo}`].filter(Boolean).join(" · "))),
        gLinha(
          "SPF",
          esc(
            [e.spf, e.spf_resultado != null && `resultado ${e.spf_resultado}`, e.spf_alinhado === false && "domínio não alinhado"].filter(Boolean).join(" · "),
          ),
        ),
        gLinha("DMARC", e.dmarc_resultado != null ? `resultado ${esc(e.dmarc_resultado)}` : ""),
        gLinha("Certificado TLS", e.tls_certificado_valido == null ? "" : e.tls_certificado_valido ? "válido" : "não válido"),
      ]) + gAviso("É o IP do servidor que entregou ao Gmail, não o do remetente.");
  return (
    h +
    gLista(
      "Histórico de ações na conta",
      (g.historico || []).map((x) => [gQuando(x.data) || "sem data", esc(x.acao), esc(x.cliente || ""), gMono(x.ip)].filter(Boolean).join(" · ")),
    )
  );
}

function blocoDrive(d) {
  const comp = d.compartilhamento || {};
  const pessoa = (p) => `${p.email ?? "grupo"} (${p.papel})${p.propria ? " · esta conta" : ""}${p.apagada ? " · conta apagada" : ""}`;
  const anteriores = (d.versoes || []).filter((v) => !v.igual).length;
  return (
    gKv([
      gLinha("Tipo", esc(d.nativo || "")),
      gLinha("Dono", esc(d.dono || "")),
      gLinha("Criado por", esc(d.criador || "")),
      gLinha("Criado", gQuando(d.criado)),
      gLinha("Modificado", gQuando(d.modificado)),
      gLinha("Criado no servidor", gQuando(d.criado_servidor)),
      gLinha("Modificado no servidor", gQuando(d.modificado_servidor)),
      gLinha("Visto pela conta", gQuando(d.visto)),
      gLinha("Compartilhado comigo", gQuando(d.compartilhado_comigo)),
      gLinha("Estrela", d.estrela ? "sim" : ""),
      gLinha("Link público", comp.link_publico ? `qualquer pessoa com o link (${esc(comp.link_publico)})` : ""),
      gLinha("Pessoas", esc((comp.pessoas || []).map(pessoa).join(", "))),
      gLinha("Grupos", esc((comp.grupos || []).map(pessoa).join(", "))),
      gLinha("IP de envio", gMono(d.ip_envio)),
      gLinha("Versões anteriores", anteriores ? `${anteriores} diferentes da atual (nos arquivos do item)` : ""),
    ]) +
    gLista(
      "Revisões",
      (d.versoes || []).map((v) => [gQuando(v.data), v.fixada ? "fixada" : "", v.igual ? "igual à atual" : "diferente"].filter(Boolean).join(" · ")),
    ) +
    gLista(
      "Atividade no arquivo",
      (d.atividade || []).map((x) => `${gQuando(x.data) || "sem data"} · ${esc(x.quem || "")} ${esc(x.acao)}${x.ip ? " · " + gMono(x.ip) : ""}`),
    ) +
    gLista(
      "Outros registros de mudança",
      (d.mudancas || []).map((m) => `${gQuando(m.data)} · ${esc(m.tipos.join(", "))}${m.ip ? " · " + gMono(m.ip) : ""}`),
    )
  );
}

function blocoBackup(b) {
  return gKv([
    gLinha("WhatsApp", b.telefone ? `${esc(b.telefone)}${b.business ? " (Business)" : ""}` : ""),
    gLinha("Aparelho (Google One)", esc(b.aparelho || "")),
    gLinha("Pasta do WhatsApp", esc((b.pastas || []).join(" e "))),
    gLinha("Nome no backup", esc(b.nome_no_backup || "")),
    gLinha("Última atualização", gQuando(b.ultima_atualizacao)),
    gLinha("Versão do backup", esc(b.versao_do_backup || "")),
    gLinha("MD5", b.md5 ? `<span class="hash">${esc(b.md5)}</span>${b.md5_conferido ? " · conferido com o do Google" : ""}` : ""),
  ]);
}

// O endereço é só texto: abrir o site denunciaria a investigação.
function blocoAtividade(m) {
  return gKv([
    gLinha("Produto", esc(m.produto || "")),
    gLinha("Ação original", esc(m.acao || "")),
    gLinha("Endereço", gMono(m.url)),
    gLinha("Domínio", esc(m.dominio || "")),
    gLinha("Canal", esc(m.canal || "")),
    gLinha("Detalhes do Google", esc((m.detalhes || []).join(", "))),
    gLinha("Registros iguais", m.vezes ? `${esc(m.vezes)} vezes no mesmo arquivo` : ""),
    gLinha("No HTML original", m.com_e_sem_porque ? "O registro aparece com e sem a explicação “Why is this here?”; conta como um só." : ""),
    gLinha(
      "Lugar consultado",
      m.local ? `<code>${esc(m.local.lat)}, ${esc(m.local.lon)}</code>${gAviso("Lugar que foi consultado; não é a localização do aparelho.")}` : "",
    ),
    gLinha("Gravação", m.grupo === "voz" ? "Voz cadastrada na conta Google (treino do Voice Match)" : ""),
  ]);
}

function blocoFotos(f) {
  const ORIGEM_DATA = {
    EXIF: "gravada na mídia (EXIF)",
    EXIF_UTC: "gravada na mídia (EXIF, em UTC)",
    CLIENT: "informada pelo aparelho ao Google, não gravada na mídia",
    COMPOSITION: "da montagem feita pelo Google",
  };
  const juntar = (...v) => esc(v.filter(Boolean).join(" "));
  const data = f.data_fonte ? esc(ORIGEM_DATA[f.data_fonte] ?? f.data_fonte) : "";
  return gKv([
    gLinha("Arquivo", esc(f.arquivo || "")),
    gLinha("Descrição", esc(f.descricao || "")),
    gLinha("Data da captura", data + (f.fuso_do_ip ? gAviso("O fuso foi deduzido pelo Google a partir do IP: o horário pode estar errado.") : "")),
    gLinha("Enviada em", gQuando(f.envio?.data)),
    gLinha("IP do envio", gMono(f.envio?.ip)),
    gLinha("Aparelho do envio", juntar(f.envio?.fabricante, f.envio?.modelo)),
    gLinha("Câmera", juntar(f.camera?.fabricante, f.camera?.modelo)),
    gLinha(
      "Local (EXIF)",
      f.local ? `<code>${esc(f.local.lat)}, ${esc(f.local.lon)}${f.local.altitude ? ` · ${Math.round(f.local.altitude)} m` : ""}</code>` : "",
    ),
    gLinha("Álbuns", esc((f.albuns || []).join(", "))),
    gLinha("Origem", f.copia ? "Cópia (a ficha a marca como copiada para a conta)" : ""),
    gLinha("Excluída", f.excluida ? `${gQuando(f.excluida.data) || "sem data"}${f.excluida.pelo_google ? " · pelo próprio Google" : ""}` : ""),
    gLinha("Expurgo previsto", gQuando(f.expurgo)),
    gLinha(
      "Ficha",
      f.sem_ficha ? "O retorno não trouxe a ficha desta mídia." : f.consertada ? "O arquivo da ficha veio com erro e foi consertado na leitura." : "",
    ),
  ]);
}

// [título, corpo] de cada bloco que o item tem.
function blocosGoogle(it) {
  const d = it.det;
  if (!d) return [];
  return [
    ["Gmail", d.gmail && blocoGmail(d.gmail, d.tambem_nas_contas)],
    ["Drive", d.drive && blocoDrive(d.drive)],
    ["Backup do Google", d.backup_google && blocoBackup(d.backup_google)],
    ["Minha Atividade", d.atividade && blocoAtividade(d.atividade)],
    ["Google Fotos", d.google_fotos && blocoFotos(d.google_fotos)],
  ].filter((b) => b[1]);
}
