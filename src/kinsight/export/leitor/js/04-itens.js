/* ─── Itens ─── */
function acoesTriagem(it) {
  if (!podeEditar() || !it.ia) return "";
  const t = it.ia.triagem;
  const relFinal = it.rev?.rel ?? it.ia.rel;
  return `<div class="acoes" data-item="${it.id}"><span class="rot">Triagem:</span>
    <button data-tri="confirmar" class="${t === "confirmado" ? "on" : ""}" title="A relevância da IA está certa">Confirmar</button>
    <button data-tri="descartar" class="${t === "descartado" ? "on" : ""}" title="Sem relevância">Descartar</button>
    ${[1, 2, 3].map((n) => `<button data-tri="ajustar" data-rel="${n}" class="${t === "ajustado" && relFinal === n ? "on" : ""}" title="Ajustar para ${REL[n]}">${REL[n]}</button>`).join("")}
    ${t ? `<button data-tri="desfazer" title="Voltar a pendente">Desfazer</button>` : ""}</div>`;
}
function linksItem(it, c) {
  if (!VIVO) return "";
  const cid = ehColecao(c) ? it.conv?.id : c.id;
  return `<div class="acoes"><span class="rot">Abrir:</span><a href="/explorar?conversas=${cid}&audio=${it.id}" target="_blank" rel="noopener">Explorador</a><a href="/conversas/${cid}?audio=${it.id}" target="_blank" rel="noopener">Conversas</a><a href="${urlMomento(it.id)}" target="_blank" rel="noopener" title="O que aconteceu em volta deste horário em todas as conversas e aparelhos do caso">No mesmo momento</a></div>`;
}

function refHtml(it, c) {
  const ref = [
    `<dt>Item</dt><dd>#${it.id}</dd>`,
    it.estado ? `<dt>Estado</dt><dd>${esc(it.estado)}</dd>` : "",
    it.msg_uid ? `<dt>msg_uid</dt><dd>${esc(it.msg_uid)}</dd>` : "",
    it.origem_id ? `<dt>${rotuloOrigemId(it)}</dt><dd>${esc(it.origem_id)}</dd>` : "",
    it.decodificador ? `<dt>Decodificador</dt><dd>${esc(it.decodificador)}</dd>` : "",
    it.iped_id ? `<dt>ID IPED</dt><dd>${esc(it.iped_id)}</dd>` : "",
    it.caminho ? `<dt>Caminho</dt><dd>${esc(it.caminho)}</dd>` : "",
    ...(it.origem || []).map(
      (o) => `<dt>Origem</dt><dd>${[o.arquivo, o.tabela, o.offset != null ? "offset " + o.offset : ""].filter(Boolean).map(esc).join(" · ")}</dd>`,
    ),
    ...(it.anexos || []).filter((a) => a.caminho).map((a) => `<dt>Anexo</dt><dd>${esc(a.caminho)}</dd>`),
  ].join("");
  const blocos = blocosGoogle(it)
    .map(([t, corpo]) => `<details class="g-bloco"><summary>${t}</summary>${corpo}</details>`)
    .join("");
  return `<details class="extr ref"><summary>Referência de origem</summary><dl class="kv" style="margin-top:4px">${ref}</dl>${citacaoGoogleHtml(it, c)}${blocos}</details>`;
}

function obsHtml(it, c) {
  const ia = V("ia") ? it.ia : null;
  const fatosItem = V("ia") ? (c.fatos || []).filter((f) => f.item === it.id) : [];
  const voz = V("ia") ? it.voz : null,
    mencoes = V("ia") ? it.mencoes : null,
    rostos = V("ia") ? it.rostos : null;
  if (!ia && !fatosItem.length && !voz && !mencoes && !rostos) return V("origem") ? refHtml(it, c) : "";
  // Irrelevante sem mais nada a dizer só aparece com "Abertas" (não polui os balões).
  if (ia && ia.rel === 0 && !ia.triagem && S.obs !== "todas" && !fatosItem.length && !mencoes && !rostos) return V("origem") ? refHtml(it, c) : "";
  const aberta = S.obs === "todas" || (S.obs === "relevantes" && ia && ia.rel >= 2);
  const tri = ia?.triagem
    ? `<span class="decisao ${esc(ia.triagem)}">${esc(ia.triagem)}${it.rev?.rel != null && ia.triagem === "ajustado" ? " → " + REL[it.rev.rel] : ""}</span>`
    : "";
  const cab = ia
    ? `<span class="ia-tag">IA</span><span class="rel r${ia.rel}">${REL[ia.rel]}</span><span class="cat">${ia.cats.map(catNome).map(esc).join(" · ")}</span>${tri}`
    : `<span class="ia-tag">ANÁLISE DA IA</span>`;
  let corpo = "";
  if (ia?.resumo) corpo += `<div class="resumo">${esc(ia.resumo)}</div>`;
  if (ia?.trechos?.length)
    corpo +=
      `<h5>Trechos citados</h5>` +
      ia.trechos
        .map(
          (t) =>
            `<div class="trecho">“${esc(t.texto)}” ${t.confere === 1 ? '<span class="ok">✓ confere com o texto</span>' : t.confere === 0 ? '<span class="nok">✗ não encontrado no texto</span>' : ""}</div>`,
        )
        .join("");
  if (fatosItem.length)
    corpo +=
      `<h5>Fatos extraídos</h5>` +
      fatosItem
        .map(
          (f) =>
            `<div class="fato-item"><b>${esc(f.tipo)}</b> · ${esc(f.descricao)}${f.valor ? ` <span class="tag"><i>valor</i>${esc(f.valor)}</span>` : ""} <span class="decisao ${esc(f.estado)}">${esc(f.estado)}</span></div>`,
        )
        .join("");
  if (mencoes?.length)
    corpo += `<h5>Menções</h5><div class="tags">${mencoes.map((m) => `<span class="tag" title="${m.confere ? "confere com o texto" : "não conferida"}${m.entidade ? " · " + esc(m.entidade) : ""}"><i>${esc(m.tipo.replace(/_/g, " "))}</i>${esc(m.valor)}${m.entidade ? ` → <b>${esc(m.entidade)}</b>` : ""}</span>`).join("")}</div>`;
  if (voz) {
    const v = voz;
    corpo += `<h5>Voz</h5><div>${esc(v.voz)}${v.pessoa ? ` = <b>${esc(v.pessoa)}</b>` : ""} <span class="pequeno">(similaridade ${(v.sim ?? 0).toFixed(2)}; pista, não perícia de locutor)</span> ${v.confere === 1 ? '<span class="ok">✓ confere com o remetente</span>' : v.confere === 0 ? '<span class="nok">✗ voz diferente do remetente</span>' : ""}</div>`;
  }
  if (rostos?.length)
    corpo += `<h5>Pessoas pelo rosto</h5><div>${rostos.map((r) => `<b>${esc(r.pessoa)}</b>${r.rostos > 1 ? ` (${r.rostos} rostos)` : ""}`).join("; ")} <span class="pequeno">(identificação confirmada por analista; pista, não perícia de comparação facial)</span></div>`;
  if (ia)
    corpo += `<h5>Análise</h5><div class="pequeno">${esc(ia.modelo || "")} · roteiro ${esc(ia.prompt || "")}${ia.herdado ? ` · reaproveitada do item #${ia.herdado} (mesmo conteúdo)` : ""}${ia.triagem ? ` · triagem: ${esc(ia.triagem)}${ia.triagem_por ? " por " + esc(ia.triagem_por) : ""}${ia.triagem_em ? " em " + dataBr(ia.triagem_em) : ""}` : ""}${it.rev?.rel != null ? ` · relevância do analista: ${REL[it.rev.rel]}` : ""}</div>`;
  if (V("triagem")) corpo += acoesTriagem(it) + linksItem(it, c);
  if (V("origem")) corpo += refHtml(it, c);
  return `<div class="obs${aberta ? " aberta" : ""}"><div class="obs-cab" data-obs>${cab}<span class="seta">▾</span></div><div class="obs-corpo">${corpo}</div></div>`;
}

function hashesHtml(o) {
  const l = [
    V("md5") && o.md5 ? `<div><b>MD5</b> ${esc(o.md5.toLowerCase())}</div>` : "",
    V("sha256") && o.sha256 ? `<div><b>SHA-256</b> ${esc(o.sha256.toLowerCase())}</div>` : "",
  ].join("");
  return l ? `<div class="hashes">${l}</div>` : "";
}
const aviso = (t) => (V("avisos") ? `<div class="nota-mini">${t}</div>` : "");

// Miniatura do PDF que o servidor não gerou: volta o ícone (sem onerror inline, que a CSP bloqueia).
document.addEventListener(
  "error",
  (e) => {
    const t = e.target;
    if (t instanceof HTMLImageElement && t.classList.contains("cit-mini")) {
      t.remove(); // sem miniatura: a citação volta ao ícone (o CSS só esconde o emoji enquanto a miniatura existe)
    } else if (t instanceof HTMLImageElement && t.classList.contains("capa")) {
      if (t.nextElementSibling) t.nextElementSibling.hidden = false;
      t.remove();
    }
  },
  true,
);

// O ícone do tipo (📷 🎥…) fica à parte para o CSS escondê-lo enquanto a miniatura da citação existe.
function previaCitacao(q) {
  const m = /^(\p{Extended_Pictographic}\uFE0F? )(.*)$/su.exec(previa(q).slice(0, 140));
  return m ? `<i class="cit-ic">${esc(m[1])}</i>${esc(m[2])}` : esc(previa(q).slice(0, 140));
}

// Endereço da miniatura da citação de uma foto, vídeo, figurinha ou PDF (ao vivo pelo servidor; no pacote, a miniatura gravada ou a própria imagem).
function urlMiniaturaCitacao(q) {
  const a = (q.anexos || []).find((x) => ["imagem", "video", "figurinha"].includes(x.tipo) || x.fmt === "pdf");
  if (!a) return null;
  const pdf = a.fmt === "pdf" || /\.pdf$/i.test(a.nome || "");
  let src = null;
  if (VIVO) src = !a.tem_arquivo ? null : `/api/anexos/${a.id}/${pdf ? "capa" : "miniatura"}${qCaso()}`;
  else src = a.miniatura || (FMT_IMAGEM.includes(a.fmt) ? urlImagem(a) : null);
  return src ? { src, video: q.tipo === "video" || a.tipo === "video" } : null;
}
function miniaturaCitacao(q) {
  const m = urlMiniaturaCitacao(q);
  if (!m) return "";
  const play = m.video ? '<i class="cit-play">▶</i>' : "";
  return `<span class="cit-foto"><img class="cit-mini" src="${esc(m.src)}" alt="" loading="lazy">${play}</span>`;
}
// Para o PDF e o Word (que não buscam nada sozinhos): quadrado de 88 px em JPEG, com o ▶ já desenhado no vídeo. null se não houver.
async function miniaturaCitacaoDados(q) {
  const m = urlMiniaturaCitacao(q);
  if (!m) return null;
  try {
    const r = await fetch(m.src, { credentials: "same-origin" });
    if (!r.ok) return null;
    const bmp = await createImageBitmap(await r.blob());
    const L = 88;
    const cv = document.createElement("canvas");
    cv.width = cv.height = L;
    const ctx = cv.getContext("2d");
    const k = Math.max(L / bmp.width, L / bmp.height);
    ctx.drawImage(bmp, (L - bmp.width * k) / 2, (L - bmp.height * k) / 2, bmp.width * k, bmp.height * k);
    if (m.video) {
      ctx.fillStyle = "rgba(0,0,0,.55)";
      ctx.beginPath();
      ctx.arc(L / 2, L / 2, 18, 0, 7);
      ctx.fill();
      ctx.fillStyle = "#fff";
      ctx.beginPath();
      ctx.moveTo(L / 2 - 6, L / 2 - 10);
      ctx.lineTo(L / 2 + 11, L / 2);
      ctx.lineTo(L / 2 - 6, L / 2 + 10);
      ctx.fill();
    }
    return cv.toDataURL("image/jpeg", 0.85);
  } catch {
    return null;
  }
}
// Texto da citação para o PDF e o Word: sem o emoji do tipo quando a miniatura o substitui.
const previaSemIcone = (q) => previa(q).replace(/^\p{Extended_Pictographic}\uFE0F? /u, "");

// Por que a mídia não veio no pacote (o servidor grava `fora` no item ou no anexo); "tamanho" tem o aviso próprio abaixo.
const MOTIVO_FORA = {
  tipo: "mídia não incluída neste pacote (o tipo não foi escolhido na exportação)",
  sem_miniatura: "mídia não incluída neste pacote (só com miniaturas, e este arquivo não tem miniatura)",
  tamanho: "",
};

function anexosHtml(it) {
  let h = "";
  const lista = it.anexos || [];
  if (it.tipo === "audio" && !lista.length) {
    const src = urlAudio(it);
    h += it.fora
      ? `<div class="nota-mini">🎤 Áudio${it.duracao ? " · " + dur(it.duracao) : ""} — ${esc(MOTIVO_FORA[it.fora] || "mídia não incluída neste pacote")}</div>`
      : src
        ? `<audio controls preload="none" src="${esc(src)}"></audio>`
        : V("avisos")
          ? aviso("Arquivo de áudio não disponível.")
          : `<div class="nota-mini">🎤 Áudio${it.duracao ? " · " + dur(it.duracao) : ""}</div>`;
    h += hashesHtml(it);
  }
  // Live Photo: o vídeo não vira um anexo à parte; abre pelo botão ao lado da foto.
  const fotos = lista.filter((a) => a.vinculo !== "live");
  const live = fotos.length ? lista.filter((a) => a.vinculo === "live") : [];
  for (const a of fotos.length ? fotos : lista) {
    const src = urlAnexo(a);
    const img = FMT_IMAGEM.includes(a.fmt);
    const srcImg = urlImagem(a);
    // Só no pacote: a foto reduzida ou o quadro do vídeo no lugar do original (modo "só miniaturas", ou vídeo acima do limite).
    const soMini = !VIVO && a.so_miniatura && a.miniatura;
    if (MOTIVO_FORA[a.fora] && a.fora !== "tamanho") {
      h += `<div class="nota-mini">${a.tipo === "video" ? "🎥" : a.tipo === "audio" ? "🎤" : "📎"} ${esc(a.nome || "Mídia")}${a.tamanho ? " · " + tam(a.tamanho) : ""} — ${esc(MOTIVO_FORA[a.fora])}</div>${hashesHtml(a)}`;
      continue;
    }
    if (a.fora === "tamanho" && !soMini) {
      h +=
        `<div class="nota-mini">🎥 ${esc(a.nome || "Vídeo")} · ${tam(a.tamanho)} — não incluído neste pacote (acima do limite de tamanho escolhido na exportação)</div>` +
        hashesHtml(a);
      continue;
    }
    if (soMini) {
      h +=
        `<img class="midia-img" src="${esc(a.miniatura)}" alt="${esc(a.nome || "miniatura")}" loading="lazy">` +
        `<div class="nota-mini selo-mini">só miniatura, o original está no caso${a.fora === "tamanho" ? " (vídeo acima do limite de tamanho)" : ""}</div>`;
    } else if (it.tipo === "audio" || a.tipo === "audio") {
      h += src
        ? `<audio controls preload="none" src="${esc(src)}"></audio>`
        : V("avisos")
          ? aviso("Arquivo de áudio não disponível na extração.")
          : `<div class="nota-mini">🎤 Áudio${it.duracao ? " · " + dur(it.duracao) : ""}</div>`;
    } else if (it.tipo === "figurinha") {
      h += src ? `<img src="${esc(src)}" alt="figurinha" loading="lazy">` : `<div class="nota-mini">Figurinha</div>`;
    } else if (it.tipo === "video" && src && (a.fmt === "mp4" || (a.exibicao && !img) || (VIVO && !img && a.fmt !== "pdf"))) {
      // Ao vivo, só busca ao tocar (a cópia, se faltar, é feita nessa hora); a miniatura fica no lugar.
      const vid = VIVO
        ? `<video class="midia-img" controls preload="none" poster="/api/anexos/${a.id}/miniatura${qCaso()}" src="${esc(urlVideo(a))}"></video>`
        : `<video class="midia-img" controls preload="metadata" src="${esc(urlVideo(a))}"></video>`;
      h += `<div class="vid">${vid}<button class="vid-abrir" data-midia="${a.id}" data-item="${it.id}" data-video title="Ampliar e ver as informações do vídeo">${VIS_ICON.abrir}</button></div>`;
    } else if (img && srcImg) {
      h += `<img class="midia-img" src="${esc(srcImg)}" alt="${esc(a.nome || "imagem")}" loading="lazy" data-zoom data-midia="${a.id}" data-item="${it.id}">`;
      if (it.tipo === "video") h += aviso("Só a miniatura do vídeo foi extraída.");
    } else if (it.tipo === "documento" || a.tipo === "documento" || a.fmt === "pdf") {
      const ext = (a.nome || "").includes(".") ? a.nome.split(".").pop().slice(0, 4).toUpperCase() : "DOC";
      // Ao vivo, o PDF ganha a miniatura da 1ª página (se o servidor não gerar, volta o ícone).
      const capa =
        VIVO && src && (a.fmt === "pdf" || /\.pdf$/i.test(a.nome || ""))
          ? `<img class="capa" src="/api/anexos/${a.id}/capa${qCaso()}" alt="" loading="lazy">`
          : "";
      h += `<a class="doc" ${src ? `href="${esc(src)}" target="_blank" rel="noopener"` : ""}>${capa}<span class="ic"${capa ? " hidden" : ""}>${esc(ext)}</span><span><div class="nm">${esc(a.nome || "Documento")}</div><div class="sz">${tam(a.tamanho)}${src ? "" : " · arquivo não disponível"}</div></span></a>`;
    } else if (a.url) {
      h += `<div class="doc"><span class="ic" style="background:var(--accent)">URL</span><span class="nm">${esc(a.url)}</span></div>`;
    } else {
      h += V("avisos") ? aviso(`${esc(a.nome || "Mídia")} — arquivo não disponível na extração.`) : `<div class="nota-mini">${esc(a.nome || "Mídia")}</div>`;
    }
    h += hashesHtml(a);
    for (const e of (a.extr || []).filter((x) => VEXTR(x.tipo))) {
      const ehIa = e.tipo === "descricao";
      const resto = e.total
        ? `<div class="mot">Só o começo: o texto inteiro tem ${e.total.toLocaleString("pt-BR")} caracteres. <a href="/api/anexos/${a.id}/texto${qCaso() ? qCaso() + "&" : "?"}tipo=${e.tipo}" target="_blank" rel="noopener">Abrir texto completo</a></div>`
        : "";
      h += `<details class="extr"${ehIa ? "" : " open"}><summary>${esc(e.rotulo)}${ehIa ? " — não vale como citação" : ""}</summary><div class="tx${ehIa ? " ia" : ""}">${marcar(e.texto, trechosVisiveis(it))}</div>${resto}<div class="mot">${esc(e.motor || "")}${e.conf != null ? ` · confiança ${Math.round(e.conf * (e.conf <= 1 ? 100 : 1))}%` : ""}</div></details>`;
    }
  }
  for (const a of live) h += liveHtml(it, a);
  return h;
}

function liveHtml(it, a) {
  const motivo = a.fora === "tamanho" ? "vídeo acima do limite de tamanho escolhido na exportação" : MOTIVO_FORA[a.fora];
  const corpo = motivo
    ? `<div class="nota-mini">Live: ${esc(motivo)}</div>`
    : urlVideo(a)
      ? `<button type="button" class="live-bt" data-midia="${a.id}" data-item="${it.id}" data-video title="Ver o vídeo da Live Photo">▶ Live</button>`
      : `<div class="nota-mini">Live: vídeo não disponível</div>`;
  return corpo + hashesHtml(a);
}

function metaHtml(it) {
  let ticks = "";
  if (it.de_titular === 1) {
    if (it.status === "Read") ticks = `<span class="lido">${ICON.tick2}</span>`;
    else if (it.status === "Delivered") ticks = ICON.tick2;
    else if (it.status === "Sent") ticks = ICON.tick;
  }
  // Ao vivo: o relógio abre a Análise com tudo o que aconteceu em volta deste horário em todas as conversas e aparelhos
  // (no celular, a mesma coisa fica no menu da mensagem). O pacote exportado não tem o kinsight por trás.
  const momento = VIVO
    ? `<a class="momento" href="${urlMomento(it.id)}" target="_blank" rel="noopener" title="No mesmo momento: o que aconteceu em volta deste horário em todas as conversas e aparelhos do caso">${ICON.relogio}</a>`
    : "";
  return `<span class="meta">${momento}${V("id") ? `<span class="id">#${it.id}</span> ` : ""}${hora(it.ts)} ${ticks}</span>`;
}
const urlMomento = (id) => `/analise?audio=${id}&rel=momento`;

const ORIGEM_COL = {
  mensagens: "Mensagem",
  status: "Status",
  aparelho: "Arquivo do aparelho",
};
function origemColHtml(it) {
  const cv = it.conv;
  if (!cv) return "";
  const pode = incluida(cv.id); // pacote: só se a conversa também foi incluída
  const nome = esc(cv.nome);
  const copias =
    it.copias > 1
      ? `<span class="copias" title="O mesmo arquivo (SHA-256) aparece ${it.copias} vezes nesta coleção${it.copia_de ? ` — a primeira é o item #${it.copia_de}` : ""}">${it.copia_de ? "cópia · " : ""}${it.copias}×</span>`
      : "";
  return `<div class="col-orig"><span>${esc(ORIGEM_COL[it.orig] || "")}${cv.tipo === "grupo" ? " no grupo" : it.orig === "mensagens" ? " na conversa" : ""} · ${pode ? `<a data-abrir-conv="${cv.id}" data-abrir-item="${it.id}" title="Abrir na conversa, nesta mensagem">${nome} ↗</a>` : `<span title="Conversa fora deste pacote">${nome}</span>`}</span>${copias}</div>`;
}
function passaColecao(it) {
  if (S.colOrig && it.orig !== S.colOrig) return false;
  return !(S.semCopias && it.copia_de);
}

// Fonte sem remetente (itens com `lado`): uma linha no topo diz que o lado vem da voz e, se quase todos os áudios com voz
// caem num lado só (≥ 10 áudios, ≥ 95%), que a conversa não deve ser lida como unilateral. Só avisa; não muda lado.
function legendaLadoHtml(c) {
  if (!V("ia") || !c.itens.some((it) => it.lado)) return "";
  let loc = 0,
    inter = 0;
  for (const it of c.itens) {
    if (it.lado === "locutor") loc++;
    else if (it.lado === "interlocutor") inter++;
  }
  const n = loc + inter;
  const umLado = n >= 10 && Math.max(loc, inter) / n >= 0.95;
  return `<div class="legenda-lado" role="note">Fonte sem remetente registrado: o lado vem da voz (titular à direita); tracejado = remetente não identificado.${umLado ? '<br><span class="um-lado">Só um dos lados tem áudio com voz identificada: não leia a conversa como unilateral.</span>' : ""}</div>`;
}

function itemHtml(it, c, primeira) {
  if (it.tipo === "ligacao" || it.tipo === "sistema") {
    const ic = it.tipo === "ligacao" ? ICON.fone : /criptograf|encrypted/i.test(it.texto || "") ? ICON.cadeado : "";
    const quem = it.tipo === "ligacao" && c.tipo === "grupo" && it.de ? ` · ${esc(it.de)}` : "";
    const extra = marcasHtml(it) + comentHtml(it) + botaoComent(it, true) + (V("origem") && it.tipo === "ligacao" ? refHtml(it, c) : "");
    return `<div class="central${S.selecao.has(it.id) ? " marcado" : ""}" id="i${it.id}" data-sel="${it.id}">${botaoMarc(it, true)}<span class="pill${it.tipo === "sistema" ? " sys" : ""}">${ic}<span>${esc(it.texto || "Ligação")}${it.duracao ? " · " + dur(it.duracao) : ""}${quem}</span><span class="hora">${V("id") ? "#" + it.id + " " : ""}${hora(it.ts)}</span></span>${extra ? `<div class="central-extra">${extra}</div>` : ""}</div>`;
  }
  // Fonte sem remetente: o lado vem da voz (locutor = titular da conta); sem voz, balão neutro "remetente não identificado".
  const ladoVoz = V("ia") ? it.lado : null;
  const out = it.de_titular === 1 || ladoVoz === "locutor";
  const r = it.ia ? (it.ia.triagem === "descartado" ? 0 : it.ia.triagem === "ajustado" && it.rev?.rel != null ? it.rev.rel : it.ia.rel) : -1;
  const grupo = c.tipo === "grupo" && !out;
  const quem = autor(it);
  let h = "";
  const mostraAutor = !out && primeira && quem && (c.tipo === "grupo" || c.tipo === "proprio" || ehColecao(c) || !INFO.mensagens);
  const pv = grupo ? privada(it, c) : null;
  if (ehColecao(c)) h += origemColHtml(it);
  const ligaPv = pv ? ` data-privada="${pv}" title="Abrir a conversa privada com ${esc(quem)}"` : "";
  if (ladoVoz === "neutro" && primeira)
    h += `<div class="sem-aut-rot" title="A fonte (backup da nuvem) não registra quem enviou esta mensagem, e ela não tem áudio para comparar a voz. A mensagem está íntegra; só o lado do balão não é conhecido.">remetente não identificado</div>`;
  if (mostraAutor)
    h += `<div class="autor${pv ? " link" : ""}" style="color:${cor(quem)}"${ligaPv}>${esc(quem)}${!it.de && it.voz ? ' <span class="pequeno">(pela voz)</span>' : ""}</div>`;
  const selos = selosItem(it).map(([cls, t, tit]) => `<span class="selo ${cls}"${tit ? ` title="${esc(tit)}"` : ""}>${esc(t)}</span>`);
  if (selos.length) h += `<div class="selos">${selos.join("")}</div>`;
  h += marcasHtml(it);
  if (it.encaminhada) h += `<div class="encam">${ICON.encam} Encaminhada</div>`;
  if (it.resposta && porId.has(it.resposta)) {
    const q = porId.get(it.resposta).it;
    h += `<div class="citacao" data-ir="${q.id}"><div class="cit-tx"><b>${esc(autor(q) || "")}</b><span>${previaCitacao(q)}</span></div>${miniaturaCitacao(q)}</div>`;
  } else if (it.resposta && RECORTE) {
    h += `<div class="citacao fora"><span>Responde a uma mensagem não incluída neste pacote</span></div>`;
  } else if (it.resposta_sem_alvo) {
    h += `<div class="citacao fora"><span>Responde a uma mensagem (não identificada no relatório)</span></div>`;
  }
  h += anexosHtml(it);
  const tr = trechosVisiveis(it);
  if (it.tipo === "audio") {
    if (!V("extr_audio")) {
      /* só o player */
    } else h += transcricaoHtml(it, tr);
  } else if (it.texto) {
    h += `<div class="texto">${marcar(it.texto, tr)}</div>`;
  } else if (it.tipo === "texto") {
    h += aviso("Mensagem sem texto na extração (ver referência de origem).");
  }
  h += metaHtml(it) + `<div class="clear"></div>` + obsHtml(it, c) + comentHtml(it);
  const cls = ["bolha", r >= 2 && V("bordas") ? "r" + r : "", it.tipo === "figurinha" ? "figurinha" : "", it.tipo === "audio" ? "audio" : ""]
    .filter(Boolean)
    .join(" ");
  const av = grupo
    ? primeira
      ? avatar(quem || "?", c.fotos?.[it.rem], false, pv ? "av-grupo link" : "av-grupo", "", ligaPv)
      : `<div class="av-vazio"></div>`
    : "";
  const bolha = `<div class="${cls}" id="i${it.id}">${h}</div>`,
    bt = botaoComent(it) + botaoMarc(it);
  return `<div class="linha${out ? " out" : ""}${ladoVoz === "neutro" ? " sem-autoria" : ""}${primeira ? " primeira" : ""}${S.selecao.has(it.id) ? " marcado" : ""}" data-sel="${it.id}">${av}${out ? bt + bolha : bolha + bt}</div>`;
}

function selosItem(it) {
  if (!V("avisos")) return [];
  const l = [];
  if (it.apagado) l.push(["del", "Apagada · recuperada"]);
  if (it.estado === "Trash") l.push(["del", "Lixeira"]);
  if (it.status === "Unsent") l.push(["aviso", "Não enviada"]);
  if (it.voz?.confere === 0 && V("ia")) l.push(["aviso", "Voz diferente do remetente"]);
  if (it.rostos?.length && V("ia"))
    l.push(["rosto", "Rosto: " + it.rostos.map((r) => r.pessoa).join(", "), "Pessoa identificada pelo rosto (confirmada por analista; pista, não perícia)"]);
  if (it.repetido) l.push(["aviso", `Repetido · ${it.repetido}×`, "Arquivo idêntico (SHA-256) em outros locais"]);
  return l;
}
