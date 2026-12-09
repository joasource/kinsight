/* ─── Visualizador de fotos e vídeos ───
   Antes a foto abria na resolução original, sem rolar nem mexer no tamanho, e sem dizer nada sobre ela. Agora abre
   encaixada na tela, com zoom (roda, pinça, botões, duplo clique), arrastar, as setas entre as mídias da conversa ou
   coleção aberta (na ordem da tela, já com os filtros) e o painel de informações, como a gaveta da página Conversas.
   Só usa os dados da página: funciona igual no pacote exportado, e o que o recorte tirou não aparece. */
const VIS = {
  lista: [],
  i: -1,
  atual: null,
  s: 1,
  fit: 1,
  x: 0,
  y: 0,
  nw: 0,
  nh: 0,
  dur: null,
  info: ler("visorInfo") !== "0",
};
const VIS_ICON = {
  info: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.5"/></svg>',
  abrir:
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M14 4h6v6M20 4l-7 7M10 20H4v-6M4 20l7-7"/></svg>',
  ant: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="m15 5-7 7 7 7"/></svg>',
  prox: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="m9 5 7 7-7 7"/></svg>',
};
const ESTADO_ORIG = {
  Intact: "íntegro",
  Deleted: "apagado (recuperado)",
  Trash: "na lixeira",
  Unknown: "desconhecido",
};
const SITUACAO = {
  Read: "lida",
  Delivered: "entregue",
  Sent: "enviada",
  Unsent: "não enviada",
  Received: "recebida",
};
const visorAberto = () => !$("#visor").hidden;
const palco = () => $("#visorPalco");
const imgVisor = () => $("#visorPalco img");

function montarVisor() {
  const v = $("#visor");
  if (v.dataset.pronto) return;
  v.dataset.pronto = "1";
  v.innerHTML = `<div class="visor-area">
    <div class="visor-barra">
      <div class="visor-tit" id="visorTit"></div>
      <div class="visor-zoom" id="visorZoom">
        <button data-vz="-" title="Diminuir (−)">−</button><span id="visorPct">100%</span><button data-vz="+" title="Aumentar (+)">+</button>
        <button data-vz="ajustar" title="Ajustar à tela (0)">Ajustar</button><button data-vz="real" title="Tamanho real, 1 pixel da tela por pixel da foto (1)">100%</button>
      </div>
      <a class="visor-orig" id="visorOrig" target="_blank" rel="noopener" title="Abrir o arquivo original em outra aba">${VIS_ICON.abrir}<span>Original</span></a>
      <button class="visor-bt" data-vinfo title="Informações (i)">${VIS_ICON.info}</button>
      <button class="visor-bt" data-vfechar title="Fechar (Esc)">${ICON.fechar}</button>
    </div>
    <div class="visor-palco" id="visorPalco"></div>
    <button class="visor-nav ant" data-vnav="-1" title="Anterior (←)">${VIS_ICON.ant}</button>
    <button class="visor-nav prox" data-vnav="1" title="Próxima (→)">${VIS_ICON.prox}</button>
  </div>
  <aside class="visor-info" id="visorInfo"></aside>`;
  v.addEventListener("click", cliqueVisor);
  const p = palco();
  p.addEventListener("wheel", rodaVisor, { passive: false });
  p.addEventListener("pointerdown", toqueVisor);
  p.addEventListener("pointermove", moveVisor);
  p.addEventListener("pointerup", soltaVisor);
  p.addEventListener("pointercancel", soltaVisor);
}

// Mídias da tela, na ordem: as fotos (data-zoom) e o botão de ampliar de cada vídeo.
const midiasNaTela = () =>
  [...document.querySelectorAll("#msgs [data-midia]")].map((el) => ({
    item: +el.dataset.item,
    anexo: +el.dataset.midia,
    video: "video" in el.dataset,
  }));

function abrirVisor(el) {
  montarVisor();
  if (el.dataset.midia) {
    VIS.lista = midiasNaTela();
    VIS.i = Math.max(
      0,
      VIS.lista.findIndex((m) => m.anexo === +el.dataset.midia && m.item === +el.dataset.item),
    );
    // o vídeo da conversa para (o do visualizador continua de onde estava)
    const vd = el.closest(".vid")?.querySelector("video");
    VIS.t0 = vd && !vd.paused ? vd.currentTime : 0;
    vd?.pause();
  } else {
    VIS.lista = [{ src: el.src }]; // foto de perfil: só a imagem
    VIS.i = 0;
  }
  const v = $("#visor");
  const jaAberto = visorAberto();
  v.hidden = false;
  document.body.classList.add("com-visor");
  if (celular() && !jaAberto) empilhar("visor");
  mostrarVisor();
}

function fecharVisor(peloHistorico) {
  if (!visorAberto()) return;
  if (!peloHistorico && celular() && history.state?.lv === "visor") {
    history.back(); // o popstate volta aqui
    return;
  }
  $("#visor").hidden = true;
  document.body.classList.remove("com-visor");
  palco().innerHTML = ""; // para o vídeo
  VIS.atual = null;
}

function mostrarVisor() {
  const m = VIS.lista[VIS.i];
  const p = m.src ? null : achar(m.item);
  const it = p?.it,
    a = it?.anexos?.find((x) => x.id === m.anexo);
  VIS.atual = { it, c: p?.c, a, video: !!m.video };
  VIS.nw = VIS.nh = 0;
  VIS.dur = null;
  const src = m.src || (m.video ? urlVideo(a) : urlImagem(a));
  const v = $("#visor");
  v.classList.toggle("eh-video", !!m.video);
  v.classList.toggle("com-info", VIS.info && !m.src);
  $("[data-vinfo]", v).hidden = !!m.src;
  if (m.video) {
    const poster = VIVO ? ` poster="/api/anexos/${a.id}/miniatura${qCaso()}"` : "";
    palco().innerHTML = `<video controls preload="metadata" playsinline${poster} src="${esc(src)}"></video>`;
    const vd = $("video", palco());
    vd.addEventListener("loadedmetadata", () => {
      VIS.nw = vd.videoWidth;
      VIS.nh = vd.videoHeight;
      VIS.dur = vd.duration;
      if (VIS.t0) vd.currentTime = VIS.t0;
      VIS.t0 = 0;
      renderInfoVisor();
    });
  } else {
    palco().innerHTML = `<img alt="${esc(a?.nome || "imagem")}" draggable="false" src="${esc(src)}">`;
    const img = imgVisor();
    img.addEventListener("load", () => {
      VIS.nw = img.naturalWidth;
      VIS.nh = img.naturalHeight;
      img.style.width = VIS.nw + "px";
      img.style.height = VIS.nh + "px";
      ajustarVisor();
      img.classList.add("pronta");
      renderTituloVisor();
      renderInfoVisor();
    });
  }
  const orig = $("#visorOrig");
  const urlOrig = m.src || urlAnexo(a);
  orig.hidden = !urlOrig;
  if (urlOrig) orig.href = urlOrig;
  $("[data-vnav='-1']", v).hidden = VIS.i <= 0;
  $("[data-vnav='1']", v).hidden = VIS.i >= VIS.lista.length - 1;
  renderTituloVisor();
  renderInfoVisor();
}

// Miniatura (menos de 300 px de altura): ampliada para ficar legível, com o aviso, como em Conversas.
const miniatura = () => VIS.nh > 0 && VIS.nh < 300;

function renderTituloVisor() {
  const { a, video } = VIS.atual || {};
  const n = VIS.lista.length;
  const res = VIS.nw ? `${VIS.nw}×${VIS.nh} px` : "";
  $("#visorTit").innerHTML =
    (n > 1 ? `<b>${VIS.i + 1} de ${n}</b>` : "") +
    (a?.nome ? `<span class="nm" title="${esc(a.nome)}">${esc(a.nome)}</span>` : "") +
    (res
      ? `<span class="res${miniatura() && !video ? " baixa" : ""}"${miniatura() && !video ? ' title="Imagem de baixa resolução (provável miniatura), mostrada ampliada"' : ""}>${res}${miniatura() && !video ? " · miniatura ampliada" : ""}</span>`
      : "");
}

function renderInfoVisor() {
  const el = $("#visorInfo");
  const { it, c, a, video } = VIS.atual || {};
  if (!it || !a) {
    el.innerHTML = "";
    return;
  }
  const kv = (rot, v) => (v == null || v === "" ? "" : `<dt>${rot}</dt><dd>${v}</dd>`);
  const sec = (tit, corpo) => (corpo ? `<div class="vi-sec"><h5>${tit}</h5>${corpo}</div>` : "");
  const col = ehColecao(c);
  const conta = fonteDeConta(it.fonte);
  const cv = col ? it.conv : c;
  const tipo = video ? "Vídeo" : it.tipo === "figurinha" ? "Figurinha" : it.tipo === "video" ? "Miniatura do vídeo" : "Foto";
  let h = `<div class="vi-cab"><b>${tipo}</b><span>item #${it.id}</span></div>`;
  const podeConv = col && cv && incluida(cv.id);
  h += `<div class="vi-acoes"><button data-vir>Ir para a mensagem</button>${podeConv ? `<button data-vconv>Abrir na conversa ↗</button>` : ""}</div>`;
  const selos = selosItem(it).map(([cls, t, tit]) => `<span class="selo ${cls}"${tit ? ` title="${esc(tit)}"` : ""}>${esc(t)}</span>`);
  if (selos.length) h += `<div class="selos">${selos.join("")}</div>`;
  if (V("marcadores")) h += marcasHtml(it);
  const ts = it.ts ? `${dataBr(it.ts)} ${it.ts.slice(11, 19)}` : "";
  h += sec(
    "Mensagem",
    `<dl class="kv">${[
      kv("Data e hora (local)", esc(ts)),
      kv("Remetente", esc(autor(it) || "")),
      kv("Identificador", esc(it.rem || "")),
      kv("Conversa", cv ? esc(cv.nome || "") : ""),
      kv(conta ? "Conta" : "Aparelho", FONTES().length > 1 && it.fonte ? esc(nomeFonte(it.fonte)) : ""),
      kv("Situação", it.status ? esc(SITUACAO[it.status] || it.status) : ""),
      kv(conta ? "Estado na origem" : "Estado no aparelho", it.estado ? esc(ESTADO_ORIG[it.estado] || it.estado) : ""),
      kv("Encaminhada", it.encaminhada ? "sim" : ""),
    ].join("")}</dl>${it.texto ? `<div class="vi-texto">${esc(it.texto)}</div>` : ""}`,
  );
  const res = VIS.nw ? `${VIS.nw}×${VIS.nh} px${miniatura() && !video ? ' <span class="nok">baixa resolução (provável miniatura)</span>' : ""}` : "";
  h += sec(
    "Arquivo",
    `<dl class="kv">${[
      kv("Nome", esc(a.nome || "")),
      kv("Tipo", esc(a.mime || "")),
      kv("Tamanho", a.tamanho ? `${tam(a.tamanho)} <span class="pequeno">(${a.tamanho.toLocaleString("pt-BR")} bytes)</span>` : ""),
      kv("Resolução", res),
      kv("Duração", VIS.dur && isFinite(VIS.dur) ? dur(VIS.dur) : ""),
      kv("Exibição", video && a.exibicao ? "cópia H.264 para o navegador (o original segue no pacote)" : ""),
      kv("Cópias", col && it.copias > 1 ? `${it.copias}× nesta coleção${it.copia_de ? ` (a primeira é o item #${it.copia_de})` : ""}` : ""),
      kv("MD5", a.md5 ? `<span class="hash">${esc(a.md5.toLowerCase())}</span>` : ""),
      kv("SHA-256", a.sha256 ? `<span class="hash">${esc(a.sha256.toLowerCase())}</span>` : ""),
      kv(conta ? "Caminho na origem" : "Caminho no aparelho", esc(a.caminho || "")),
    ].join("")}</dl>${urlAnexo(a) ? "" : '<div class="nota-mini">Arquivo original não disponível.</div>'}`,
  );
  const extr = (a.extr || [])
    .map((e) => {
      const ehIa = e.tipo === "descricao";
      return `<details class="extr"${ehIa ? "" : " open"}><summary>${esc(e.rotulo)}${ehIa ? " — não vale como citação" : ""}</summary><div class="tx${ehIa ? " ia" : ""}">${esc(e.texto)}</div><div class="mot">${esc(e.motor || "")}${e.conf != null ? ` · confiança ${Math.round(e.conf * (e.conf <= 1 ? 100 : 1))}%` : ""}</div></details>`;
    })
    .join("");
  h += sec("Textos extraídos", extr);
  if (V("ia") && it.ia) {
    const ia = it.ia;
    h += sec(
      "Análise da IA <span class='pequeno'>(sugestão)</span>",
      `<dl class="kv">${kv("Relevância", REL[relEfetiva(it)] || "")}${kv("Categorias", esc((ia.cats || []).map(catNome).join(", ")))}</dl>${ia.resumo ? `<div class="vi-texto">${esc(ia.resumo)}</div>` : ""}`,
    );
  }
  if (V("ia") && it.rostos?.length)
    h += sec(
      "Pessoas pelo rosto",
      `<div>${it.rostos.map((r) => `<b>${esc(r.pessoa)}</b>${r.rostos > 1 ? ` (${r.rostos} rostos)` : ""}`).join("; ")} <span class="pequeno">(confirmada por analista; pista, não perícia)</span></div>`,
    );
  if (V("coment") && it.coment) h += sec("Comentário do analista", `<div class="vi-texto">${esc(it.coment.texto)}</div>`);
  const ref = [
    kv("msg_uid", esc(it.msg_uid || "")),
    kv(rotuloOrigemId(it), esc(it.origem_id || "")),
    kv("Decodificador", esc(it.decodificador || "")),
    kv("ID IPED", esc(it.iped_id || "")),
    ...(it.origem || []).map((o) => kv("Origem", [o.arquivo, o.tabela, o.offset != null ? "offset " + o.offset : ""].filter(Boolean).map(esc).join(" · "))),
  ].join("");
  h += sec("Referência de origem", ref && `<dl class="kv">${ref}</dl>`);
  if (V("origem")) {
    const citacao = citacaoGoogleHtml(it, c, a);
    h += sec("Origem no Google", citacao);
    for (const [titulo, corpo] of blocosGoogle(it)) h += sec(titulo, corpo);
  }
  if (VIVO) h += linksItem(it, c);
  el.innerHTML = h;
}

/* Zoom: a imagem fica no tamanho natural e o transform faz escala e posição (canto superior esquerdo no palco). */
function limitesVisor() {
  const p = palco();
  return { W: p.clientWidth, H: p.clientHeight };
}
function ajustarVisor() {
  if (!VIS.nw) return;
  const { W, H } = limitesVisor();
  VIS.fit = miniatura() ? Math.min(W / VIS.nw, (H * 0.6) / VIS.nh) : Math.min(W / VIS.nw, H / VIS.nh, 1);
  VIS.s = VIS.fit;
  aplicarVisor();
}
function aplicarVisor() {
  const img = imgVisor();
  if (!img || !VIS.nw) return;
  const { W, H } = limitesVisor();
  const w = VIS.nw * VIS.s,
    h = VIS.nh * VIS.s;
  // centrada no eixo em que cabe; no outro, sem deixar sobrar borda
  VIS.x = w <= W ? (W - w) / 2 : Math.min(0, Math.max(W - w, VIS.x));
  VIS.y = h <= H ? (H - h) / 2 : Math.min(0, Math.max(H - h, VIS.y));
  img.style.transform = `translate(${VIS.x}px, ${VIS.y}px) scale(${VIS.s})`;
  img.classList.toggle("pixel", VIS.s >= 2.5 || miniatura());
  palco().classList.toggle("movel", w > W + 1 || h > H + 1);
  $("#visorPct").textContent = Math.round(VIS.s * 100) + "%";
}
function zoomVisor(s2, px, py) {
  if (!VIS.nw) return;
  const { W, H } = limitesVisor();
  px ??= W / 2;
  py ??= H / 2;
  s2 = Math.min(Math.max(8, VIS.fit * 4), Math.max(Math.min(VIS.fit, 1) * 0.5, s2));
  VIS.x = px - (px - VIS.x) * (s2 / VIS.s);
  VIS.y = py - (py - VIS.y) * (s2 / VIS.s);
  VIS.s = s2;
  aplicarVisor();
}
// Duplo clique/toque: ajustada ↔ ampliada no ponto (100%, ou 2,5× se a foto já cabe inteira).
function alternarZoom(px, py) {
  if (VIS.s > VIS.fit * 1.05) ajustarVisor();
  else zoomVisor(Math.max(1, VIS.fit * 2.5), px, py);
}
function pontoNoPalco(e) {
  const r = palco().getBoundingClientRect();
  return [e.clientX - r.left, e.clientY - r.top];
}
function rodaVisor(e) {
  if (VIS.atual?.video || !VIS.nw) return;
  e.preventDefault();
  const passo = e.deltaMode === 1 ? e.deltaY * 16 : e.deltaY;
  zoomVisor(VIS.s * Math.exp(-passo * 0.0015), ...pontoNoPalco(e));
}

// Arrastar (foto maior que a tela), pinça com dois dedos, deslizar para o lado (foto inteira) troca de mídia.
const PTR = new Map();
let gesto = null,
  ultimoToque = null;
function toqueVisor(e) {
  VIS.arrastou = false;
  if (VIS.atual?.video || !VIS.nw || (e.pointerType === "mouse" && e.button !== 0)) return;
  PTR.set(e.pointerId, [e.clientX, e.clientY]);
  if (PTR.size === 2) {
    const [[x1, y1], [x2, y2]] = [...PTR.values()];
    gesto = {
      tipo: "pinca",
      d0: Math.hypot(x2 - x1, y2 - y1),
      s0: VIS.s,
      moveu: true,
    };
    for (const id of PTR.keys()) palco().setPointerCapture(id);
  } else if (PTR.size === 1) {
    gesto = {
      tipo: "arrastar",
      x0: e.clientX,
      y0: e.clientY,
      ox: VIS.x,
      oy: VIS.y,
      t0: Date.now(),
      moveu: false,
      naImg: e.target.tagName === "IMG",
    };
  }
}
function moveVisor(e) {
  if (!gesto || !PTR.has(e.pointerId)) return;
  PTR.set(e.pointerId, [e.clientX, e.clientY]);
  if (gesto.tipo === "pinca" && PTR.size === 2) {
    const [[x1, y1], [x2, y2]] = [...PTR.values()];
    const r = palco().getBoundingClientRect();
    zoomVisor(gesto.s0 * (Math.hypot(x2 - x1, y2 - y1) / gesto.d0), (x1 + x2) / 2 - r.left, (y1 + y2) / 2 - r.top);
    gesto.s0 = VIS.s;
    gesto.d0 = Math.hypot(x2 - x1, y2 - y1);
    return;
  }
  if (gesto.tipo !== "arrastar") return;
  const dx = e.clientX - gesto.x0,
    dy = e.clientY - gesto.y0;
  // a captura só começa ao mexer: um clique simples continua sendo na foto (não fecha) ou no fundo (fecha)
  if (!gesto.moveu && Math.hypot(dx, dy) > 6) {
    gesto.moveu = true;
    palco().setPointerCapture(e.pointerId);
  }
  if (palco().classList.contains("movel")) {
    VIS.x = gesto.ox + dx;
    VIS.y = gesto.oy + dy;
    aplicarVisor();
  } else if (gesto.moveu) {
    imgVisor().style.transform = `translate(${VIS.x + dx}px, ${VIS.y}px) scale(${VIS.s})`; // acompanha o dedo
  }
}
function soltaVisor(e) {
  PTR.delete(e.pointerId);
  if (!gesto) return;
  const g = gesto;
  if (g.tipo === "pinca") {
    if (PTR.size === 0) gesto = null;
    else gesto = { tipo: "nada", moveu: true };
    return;
  }
  gesto = null;
  if (g.tipo !== "arrastar") return;
  const dx = e.clientX - g.x0,
    dy = e.clientY - g.y0;
  VIS.arrastou = g.moveu; // o clique que vem depois não fecha o visualizador
  if (!g.moveu) {
    const [px, py] = pontoNoPalco(e);
    const agora = Date.now();
    if (g.naImg && ultimoToque && agora - ultimoToque.t < 320 && Math.hypot(px - ultimoToque.x, py - ultimoToque.y) < 30) {
      ultimoToque = null;
      alternarZoom(px, py);
      VIS.arrastou = true;
    } else ultimoToque = { t: agora, x: px, y: py };
    return;
  }
  if (!palco().classList.contains("movel")) {
    if (Math.abs(dx) > 60 && Math.abs(dx) > Math.abs(dy) * 1.5) navegarVisor(dx < 0 ? 1 : -1);
    else aplicarVisor();
  }
}

function navegarVisor(passo) {
  const i = VIS.i + passo;
  if (i < 0 || i >= VIS.lista.length) return aplicarVisor();
  VIS.i = i;
  mostrarVisor();
}

function cliqueVisor(e) {
  e.stopPropagation(); // nada daqui chega aos cliques do leitor por trás
  const t = e.target;
  const z = t.closest("[data-vz]");
  if (z) {
    const k = z.dataset.vz;
    if (k === "ajustar") ajustarVisor();
    else if (k === "real") zoomVisor(1);
    else zoomVisor(VIS.s * (k === "+" ? 1.25 : 0.8));
    return;
  }
  const nv = t.closest("[data-vnav]");
  if (nv) return navegarVisor(+nv.dataset.vnav);
  if (t.closest("[data-vfechar]")) return fecharVisor();
  if (t.closest("[data-vinfo]")) {
    VIS.info = !VIS.info;
    guardar("visorInfo", VIS.info ? "1" : "0");
    $("#visor").classList.toggle("com-info", VIS.info);
    requestAnimationFrame(() => (VIS.s <= VIS.fit * 1.001 ? ajustarVisor() : aplicarVisor()));
    return;
  }
  const { it, c } = VIS.atual || {};
  if (t.closest("[data-vir]") && it) {
    fecharVisor();
    setTimeout(() => irPara(it.id), celular() ? 120 : 0); // no celular, depois do voltar do histórico
    return;
  }
  if (t.closest("[data-vconv]") && it?.conv) {
    fecharVisor();
    const cid = it.conv.id;
    setTimeout(
      () =>
        abrirConversa(cid, it.id, {
          conv: S.conv,
          item: it.id,
          nome: c?.nome || "coleção",
        }),
      celular() ? 120 : 0,
    );
    return;
  }
  // Clique no fundo (fora da foto e sem ter arrastado) fecha, como antes.
  if (t === palco() || t.classList.contains("visor-area")) {
    if (VIS.arrastou) VIS.arrastou = false;
    else fecharVisor();
  }
}

addEventListener("resize", () => {
  if (!visorAberto() || !VIS.nw) return;
  if (VIS.s <= VIS.fit * 1.001) ajustarVisor();
  else aplicarVisor();
});
// Teclado do visualizador: antes dos atalhos do leitor (Esc não fecha a folha de trás, as setas não rolam a conversa).
addEventListener(
  "keydown",
  (e) => {
    if (!visorAberto() || e.target.closest?.("input, textarea")) return;
    const k = e.key;
    const acoes = {
      Escape: () => fecharVisor(),
      ArrowLeft: () => navegarVisor(-1),
      ArrowRight: () => navegarVisor(1),
      "+": () => zoomVisor(VIS.s * 1.25),
      "=": () => zoomVisor(VIS.s * 1.25),
      "-": () => zoomVisor(VIS.s * 0.8),
      0: () => ajustarVisor(),
      1: () => zoomVisor(1),
      i: () => $("[data-vinfo]").click(),
    };
    if (e.ctrlKey || e.metaKey || e.altKey || !acoes[k]) return;
    // no vídeo, as setas ficam com o player quando ele tem o foco
    if (VIS.atual?.video && e.target.tagName === "VIDEO" && (k === "ArrowLeft" || k === "ArrowRight")) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    acoes[k]();
  },
  true,
);
