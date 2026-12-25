/* ─── Ações do analista (ao vivo) ─── */
async function recarregar() {
  const abertas = new Set([...document.querySelectorAll(".obs.aberta")].map((o) => o.closest(".bolha")?.id));
  const c = await carregarConversa(S.conv, true);
  const nova = (await api("GET", "/leitor/conversas")).itens;
  LISTA = nova;
  const resumo = LISTA.find((x) => x.id === c.id);
  if (resumo)
    Object.assign(c, {
      altas: resumo.altas,
      medias: resumo.medias,
      a_triar: resumo.a_triar,
    });
  renderLista();
  manterRolagem(() => {
    renderMensagens();
    renderInfo(c);
    atualizarNav();
    for (const id of abertas) document.getElementById(id)?.querySelector(".obs")?.classList.add("aberta");
  });
  if (S.folha?.obs) abrirFolhaObs(S.folha.obs);
}
async function triar(btn) {
  const caixa = btn.closest("[data-item]");
  const id = +caixa.dataset.item;
  const corpo = {
    acao: btn.dataset.tri,
    ...(btn.dataset.rel ? { relevancia: +btn.dataset.rel } : {}),
  };
  caixa.querySelectorAll("button").forEach((b) => (b.disabled = true));
  try {
    await api("POST", `/audios/${id}/triagem`, corpo);
    await recarregar();
    toast("Triagem registrada.");
  } catch (e) {
    falhaAcao(e);
    caixa.querySelectorAll("button").forEach((b) => (b.disabled = false));
  }
}
async function decidirFato(btn) {
  const caixa = btn.closest("[data-fato]");
  caixa.querySelectorAll("button").forEach((b) => (b.disabled = true));
  try {
    await api("POST", `/sintese/fatos/${caixa.dataset.fato}`, {
      estado: btn.dataset.fest,
    });
    await recarregar();
    toast("Fato atualizado.");
  } catch (e) {
    falhaAcao(e);
    caixa.querySelectorAll("button").forEach((b) => (b.disabled = false));
  }
}
function falhaAcao(e) {
  if (e instanceof SemSessao) return falha(e);
  toast(e.message || "Erro", true);
}

/* ─── Painel Exibir ─── */
function renderMenuVer() {
  const m = $("#menuVer");
  if (!m) return;
  m.hidden = !S.menuVer;
  if (!S.menuVer) return;
  m.innerHTML =
    `<div class="presets"><button data-preset="original" title="Só o que a pessoa mandou: texto, mídia, hora e confirmação de leitura">Só o texto original</button><button data-preset="tudo">Tudo</button></div>` +
    VER.filter(([k, , , vivo]) => (!vivo || VIVO) && (k !== "minhas_marcas" || temMarcasLocais()) && TEM(CAMADA_VER[k] || k))
      .map(
        ([k, r, d]) =>
          `<label><input type="checkbox" data-ver="${k}"${V(k) ? " checked" : ""}><span><b>${esc(r)}</b>${d ? `<i>${esc(d)}</i>` : ""}</span></label>`,
      )
      .join("") +
    `<p class="pequeno">Vale para a tela e para o “Copiar para o Word”.</p>`;
}
function aplicarVer() {
  if (!CEGA) guardar("ver", JSON.stringify(S.ver));
  renderMenuVer();
  manterRolagem(renderMensagens);
  atualizarNav();
}

/* ─── Menu ⋯ da barra (Copiar para o Word, Salvar em PDF, Exportar): só no computador; no celular os três ficam na folha de Ajustes ─── */
function abrirMenuMais(abrir) {
  const m = $("#menuMais");
  if (!m) return;
  m.hidden = !abrir;
  $("[data-menumais]")?.setAttribute("aria-expanded", String(abrir));
  if (abrir) m.querySelector("button:not(:disabled)")?.focus();
}
function fecharMenuMais() {
  abrirMenuMais(false);
}

/* ─── Filtros ▾ da barra (computador): relevância, marcador e Análise da IA num painel; o que foge do padrão vira etiqueta ─── */
const NIVEIS_REL = ["Tudo", "Baixa+", "Média+", "Alta"];
function abrirMenuFiltros(abrir) {
  const m = $("#menuFiltros");
  if (!m) return;
  m.hidden = !abrir;
  $("[data-menufiltros]")?.setAttribute("aria-expanded", String(abrir));
}
function fecharMenuFiltros() {
  abrirMenuFiltros(false);
}
function atualizarFiltrosBarra() {
  const bt = $("[data-menufiltros]");
  if (!bt) return;
  const obsFora = TEM("ia") && S.obs !== "relevantes"; // "Média+" é o padrão da Análise da IA
  const n = (S.relMin > 0 ? 1 : 0) + (filtroMarcAtivo() ? 1 : 0) + (obsFora ? 1 : 0);
  bt.textContent = `Filtros${n ? ` · ${n}` : ""} ▾`;
  bt.classList.toggle("on", n > 0);
  const chips = [];
  if (S.relMin > 0) chips.push(`<button class="chip-filtro" data-tirar-rel title="Tirar o filtro de relevância">${NIVEIS_REL[S.relMin]} ✕</button>`);
  if (filtroMarcAtivo())
    chips.push(`<button class="chip-filtro" data-tirar-marc title="Tirar o filtro de marcador">${rotuloFiltroMarc().replace(/ ▾$/, "")} ✕</button>`);
  const el = $("#chipsFiltro");
  if (el) el.innerHTML = chips.join("");
  // No celular a barra fica guardada na folha de ajustes: sem este aviso, a conversa filtrada parecia ter só aquelas mensagens.
  const av = $("#avisoFiltroM"),
    c = CONV.get(S.conv);
  if (!av || !c) return;
  const total = ehColecao(c) ? c.itens.filter(passaColecao).length : c.itens.length;
  av.innerHTML = chips.length ? `<span>Filtro: ${vistos(c).pos.length} de ${total}</span>${chips.join("")}` : "";
}

/* ─── Seleção e cópia ─── */
function atualizarCopia() {
  const b = $("[data-copiar]");
  if (!b) return;
  const aqui = selecionadasAqui(CONV.get(S.conv)),
    total = S.selecao.size;
  b.textContent = aqui ? `Copiar ${aqui} para o Word` : "Copiar para o Word";
  const rod = $(".ios-rodape");
  if (rod) {
    rod.classList.toggle("sel", S.selecionando);
    $("#iosSelN").textContent = aqui ? `${aqui} ${aqui === 1 ? "selecionada" : "selecionadas"}` : "Toque nas mensagens";
  }
  const sb = $("[data-selecionar]");
  if (sb) {
    sb.classList.toggle("on", S.selecionando);
    sb.textContent = S.selecionando ? (aqui ? "Limpar seleção" : "Concluir seleção") : "Selecionar";
  }
  document.querySelectorAll(".barra [data-exportar]").forEach((x) => {
    x.textContent = total ? `Exportar ${total}…` : "Exportar…";
    x.title = total
      ? `Gerar um pacote com as ${total} mensagens selecionadas${total > aqui ? " (inclusive em outras conversas)" : ""}`
      : "Gerar um pacote para entregar (abre no navegador, sem o kinsight), escolhendo o que vai";
  });
  $(".barra")?.classList.toggle("com-sel", S.selecionando || total > 0); // o Marcador ▾ da barra só aparece durante a seleção
  atualizarFiltrosBarra();
  $("[data-menumais]")?.classList.toggle("on", total > 0); // com seleção, o ⋯ avisa que as três ações valem para ela
  atualizarBotaoMarc();
}
function itensParaCopia(c) {
  const base = ehColecao(c) ? c.itens.filter(passaColecao) : c.itens;
  return selecionadasAqui(c) ? base.filter((it) => S.selecao.has(it.id)) : base.filter(visivel);
}
// Leva ao assistente de exportação do kinsight (Síntese → Leitor) as mensagens selecionadas ou, sem seleção, esta conversa.
function exportar() {
  const sel = [...S.selecao];
  const semente = {
    caso: CASO,
    itens: sel,
    conversa: sel.length ? null : ehColecao(CONV.get(S.conv)) ? null : S.conv,
    colecao: !sel.length && ehColecao(CONV.get(S.conv)) ? S.conv : null,
    em: Date.now(),
  };
  try {
    localStorage.setItem("kinsight.exportarLeitor", JSON.stringify(semente));
  } catch {
    toast("Não foi possível passar a seleção ao kinsight (armazenamento bloqueado).", true);
    return;
  }
  window.open(`/sintese?exportar=leitor${CASO ? "&caso=" + encodeURIComponent(CASO) : ""}`, "_blank", "noopener");
}

const W = {
  // cores fixas do WhatsApp claro (o Word não tem tema escuro)
  fundo: "#efeae2",
  entra: "#ffffff",
  sai: "#d9fdd3",
  texto: "#111b21",
  meta: "#667781",
  lido: "#53bdeb",
  borda: "#d1d7db",
  dia: "#ffffff",
  sys: "#fff5c4",
  topo: "#008069",
  marca: "#ffe28a",
};
const fonte = `font-family:'Segoe UI',Helvetica,Arial,sans-serif`;
const BRANCO = "#fefefe"; // não #ffffff: ver o cabeçalho em montarCopia
// Imagem como data: URI (o Word não consegue buscar no kinsight sem a sessão); reduzida para não pesar o documento.
async function imagemDados(src, largura, fmt) {
  try {
    const r = await fetch(src, { credentials: "same-origin" });
    if (!r.ok) return null;
    const bmp = await createImageBitmap(await r.blob());
    const esc2 = Math.min(1, (largura * 2) / bmp.width);
    const cv = document.createElement("canvas");
    cv.width = Math.round(bmp.width * esc2);
    cv.height = Math.round(bmp.height * esc2);
    const ctx = cv.getContext("2d");
    ctx.drawImage(bmp, 0, 0, cv.width, cv.height);
    return {
      src: cv.toDataURL(fmt === "jpeg" ? "image/jpeg" : "image/png", 0.85),
      w: Math.min(largura, bmp.width),
    };
  } catch {
    return null;
  }
}
// Foto de perfil (ou iniciais, sem foto) já recortada em círculo, porque o Word não arredonda imagens. Sai em
// JPEG com o canto pintado na cor do fundo: PNG transparente embutido não aparece em todo Word.
const AVATARES = new Map();
async function avatarWord(nome, fotoId, px, fundo) {
  const chave = `${fotoId || ""}|${nome}|${px}|${fundo}`;
  if (AVATARES.has(chave)) return AVATARES.get(chave);
  const cv = document.createElement("canvas");
  cv.width = cv.height = px * 2;
  const ctx = cv.getContext("2d"),
    r = px;
  ctx.fillStyle = fundo;
  ctx.fillRect(0, 0, px * 2, px * 2);
  ctx.beginPath();
  ctx.arc(r, r, r, 0, Math.PI * 2);
  ctx.closePath();
  ctx.clip();
  let foto = false;
  const src = urlFoto(fotoId);
  if (src) {
    try {
      const resp = await fetch(src, { credentials: "same-origin" });
      if (resp.ok) {
        const bmp = await createImageBitmap(await resp.blob());
        const lado = Math.min(bmp.width, bmp.height);
        ctx.drawImage(bmp, (bmp.width - lado) / 2, (bmp.height - lado) / 2, lado, lado, 0, 0, px * 2, px * 2);
        foto = true;
      }
    } catch {
      /* sem a foto: iniciais */
    }
  }
  if (!foto) {
    ctx.fillStyle = cor(nome);
    ctx.fillRect(0, 0, px * 2, px * 2);
    ctx.fillStyle = "#fff";
    ctx.font = `600 ${Math.round(px * 0.8)}px 'Segoe UI', Helvetica, Arial, sans-serif`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(iniciais(nome), r, r + px * 0.05);
  }
  let url = null;
  try {
    url = cv.toDataURL("image/jpeg", 0.92);
  } catch {
    url = null;
  }
  // Dentro de parágrafo, como as fotos das mensagens: o Word descarta imagem embutida solta na célula.
  const html = url ? `<p style="margin:0"><img src="${url}" width="${px}" alt="${esc(nome)}" style="border:none"></p>` : "";
  AVATARES.set(chave, html);
  return html;
}
const marcarWord = (texto, trechos) =>
  marcar(texto, trechos)
    .replace(/<mark class="busca">([\s\S]*?)<\/mark>/g, "$1")
    .replace(/<mark>/g, `<span style="background:${W.marca}">`)
    .replace(/<\/mark>/g, "</span>")
    .replace(/\n/g, "<br>");

async function bolhaWord(it, c, primeira, falhas) {
  const out = it.de_titular === 1;
  const p = (estilo, html) => `<p style="margin:0 0 2pt 0;${estilo}">${html}</p>`;
  const peq = `font-size:8pt;color:${W.meta}`;
  let h = "";
  const quem = autor(it);
  if (ehColecao(c) && it.conv)
    h += p(peq, esc(`${ORIGEM_COL[it.orig] || ""} · ${it.conv.nome}${it.copias > 1 ? ` · ${it.copia_de ? "cópia · " : ""}${it.copias}× na coleção` : ""}`));
  if (!out && primeira && quem && (c.tipo === "grupo" || c.tipo === "proprio" || ehColecao(c) || !INFO.mensagens))
    h += p(`font-weight:bold;font-size:9.5pt;color:${cor(quem)}`, esc(quem));
  const todos = selosItem(it),
    selos = todos.filter((x) => x[0] !== "rosto"),
    rosto = todos.find((x) => x[0] === "rosto");
  if (selos.length) h += p(`font-size:8pt;font-weight:bold;color:#b3261e`, selos.map((x) => esc(x[1])).join(" · "));
  if (rosto) h += p(peq, esc(`${rosto[1]} (confirmado por analista; pista, não perícia)`));
  if (V("marcadores") && analistaDe(it).length)
    h += p(
      "font-size:8pt",
      analistaDe(it)
        .map((n) => {
          const c = marcador(n)?.cor || "#B4B4F0";
          return `<span style="background:${esc(c)};color:${corTextoMarc(c)};font-weight:bold">&nbsp;${esc(n)}&nbsp;</span>`;
        })
        .join(" "),
    );
  if (it.encaminhada) h += p(`font-style:italic;${peq}`, "↪ Encaminhada");
  if (it.resposta && porId.has(it.resposta)) {
    const q = porId.get(it.resposta).it;
    const mini = await miniaturaCitacaoDados(q);
    const celula = `border-left:3pt solid ${W.topo};background:#f0f0f0;padding:2pt 5pt;font-size:8.5pt;color:${W.meta}`;
    h += `<table cellspacing="0" cellpadding="0" width="100%" style="border-collapse:collapse;margin:0 0 3pt 0;width:100%"><tr><td style="${celula}"><b style="color:${W.topo}">${esc(autor(q) || "")}</b><br>${esc((mini ? previaSemIcone(q) : previa(q)).slice(0, 140))}</td>${mini ? `<td width="40" style="background:#f0f0f0;padding:2pt 3pt;width:40px;text-align:right"><p style="margin:0"><img src="${mini}" width="36" height="36" alt=""></p></td>` : ""}</tr></table>`;
  }
  const tr = trechosVisiveis(it);
  const anexos = it.anexos || [];
  if (it.tipo === "audio") {
    h += p(`font-size:9.5pt;color:${W.meta}`, `🎤 Áudio${it.duracao ? " · " + dur(it.duracao) : ""}`);
    if (!anexos.length) h += hashesWord(it);
  }
  for (const a of anexos) {
    const img = FMT_IMAGEM.includes(a.fmt) && urlImagem(a);
    const src = img || urlAnexo(a);
    if (it.tipo === "audio" || a.tipo === "audio") {
      /* já descrito acima */
    } else if (img && it.tipo !== "documento") {
      const larg = it.tipo === "figurinha" ? 110 : 240;
      const d = await imagemDados(src, larg, a.fmt === "heic" ? "jpeg" : a.fmt);
      if (d)
        h += `<p style="margin:0 0 3pt 0"><img src="${d.src}" width="${d.w}" alt="${esc(a.nome || "imagem")}" style="${it.tipo === "figurinha" ? "" : `border:1px solid ${W.borda}`}"></p>`;
      else {
        falhas.n++;
        h += p(
          `font-size:9.5pt;color:${W.meta}`,
          `${it.tipo === "figurinha" ? "Figurinha" : it.tipo === "video" ? "🎥 Vídeo" : "📷 Foto"}${a.nome ? " · " + esc(a.nome) : ""}`,
        );
      }
      if (it.tipo === "video") h += p(`font-size:9.5pt;color:${W.meta}`, "🎥 Vídeo");
    } else if (it.tipo === "documento" || a.tipo === "documento" || a.fmt === "pdf") {
      h += `<table cellspacing="0" cellpadding="0" style="border-collapse:collapse;margin:0 0 3pt 0"><tr><td style="background:#e2574c;color:#fff;font-size:7.5pt;font-weight:bold;padding:6pt 5pt">${esc((a.nome || "").includes(".") ? a.nome.split(".").pop().slice(0, 4).toUpperCase() : "DOC")}</td><td style="background:#f0f2f5;padding:4pt 7pt;font-size:9.5pt">${esc(a.nome || "Documento")}<br><span style="${peq}">${tam(a.tamanho)}</span></td></tr></table>`;
    } else if (a.url) {
      h += p(`font-size:9.5pt;color:${W.topo}`, esc(a.url));
    } else {
      h += p(
        `font-size:9.5pt;color:${W.meta}`,
        `${{ video: "🎥 Vídeo", imagem: "📷 Foto", figurinha: "Figurinha" }[it.tipo] || "📎 Mídia"}${a.nome ? " · " + esc(a.nome) : ""}`,
      );
    }
    if (!(it.tipo === "audio" || a.tipo === "audio") || anexos.length) h += hashesWord(a);
    for (const e of (a.extr || []).filter((x) => VEXTR(x.tipo)))
      h += p(
        `font-size:8.5pt;font-style:italic;color:#3b4a54`,
        `<span style="${peq};font-style:normal">${esc(e.rotulo)}${e.tipo === "descricao" ? " (IA, não vale como citação)" : ""}:</span> ${marcarWord(e.texto, tr)}`,
      );
  }
  if (it.tipo === "audio" && V("extr_audio") && it.transcricao)
    h += p(
      `font-size:9.5pt;font-style:italic`,
      `<span style="${peq};font-style:normal">Transcrição${it.conf != null ? ` (confiança ${Math.round(it.conf * 100)}%)` : ""}:</span> ${marcarWord(it.transcricao, tr)}`,
    );
  if (it.tipo !== "audio" && it.texto) h += p(`font-size:10.5pt;color:${W.texto}`, marcarWord(it.texto, tr));
  let ticks = "";
  if (out) ticks = it.status === "Read" ? ` <span style="color:${W.lido}">✓✓</span>` : it.status === "Delivered" ? " ✓✓" : it.status === "Sent" ? " ✓" : "";
  h += `<p style="margin:0;text-align:right;${peq}">${V("id") ? "#" + it.id + " · " : ""}${hora(it.ts)}${ticks}</p>`;
  if (V("ia") && it.ia) {
    const r = relEfetiva(it);
    h += `<table cellspacing="0" cellpadding="0" width="100%" style="border-collapse:collapse;margin:3pt 0 0 0;width:100%"><tr><td style="background:#f7f8fa;border:1px solid #e3e7ea;padding:3pt 5pt;font-size:8.5pt"><b style="color:${W.topo}">IA</b> · <b>${REL[Math.max(0, r)]}</b>${it.ia.cats?.length ? " · " + esc(it.ia.cats.map(catNome).join(", ")) : ""}${it.ia.resumo ? "<br>" + esc(it.ia.resumo) : ""}</td></tr></table>`;
  }
  if (V("origem"))
    h += p(
      `margin-top:2pt;${peq};font-family:Consolas,monospace;font-size:7pt`,
      esc(
        [
          "item #" + it.id,
          it.msg_uid && "msg_uid " + it.msg_uid,
          it.origem_id && rotuloOrigemId(it) + " " + it.origem_id,
          it.iped_id && "IPED " + it.iped_id,
          it.caminho,
          ...linhaGoogle(it, c),
        ]
          .filter(Boolean)
          .join(" · "),
      ),
    );
  if (V("coment") && it.coment) h += comentWord(it);
  // Largura do balão pela linha mais longa (o Word não ajusta tabela ao conteúdo de forma confiável).
  const linhas = [it.texto, V("extr_audio") ? it.transcricao : "", ...anexos.map((a) => a.nome || ""), quem || ""]
    .concat(anexos.flatMap((a) => (a.extr || []).filter((e) => VEXTR(e.tipo)).map((e) => e.texto)))
    .filter(Boolean)
    .join("\n")
    .split("\n");
  const maior = Math.max(8, ...linhas.map((l) => l.length));
  let larg = Math.round(maior * 1.25 + 10);
  if (anexos.some((a) => FMT_IMAGEM.includes(a.fmt))) larg = Math.max(larg, it.tipo === "figurinha" ? 25 : 45);
  if (anexos.some((a) => a.fmt === "pdf" || a.tipo === "documento")) larg = Math.max(larg, 40);
  if (V("md5") || V("sha256") || V("origem") || (V("ia") && it.ia) || (V("coment") && it.coment)) larg = 75;
  larg = Math.min(75, Math.max(20, larg));
  const comAvatar = c.tipo === "grupo" && !out;
  const av = comAvatar
    ? `<td width="30" style="width:22.5pt;background:${W.fundo};border:none;vertical-align:top;padding:0 3pt 0 0">${primeira && quem ? await avatarWord(quem, c.fotos?.[it.rem], 26, W.fundo) : "&nbsp;"}</td>`
    : "";
  const balao = `<td width="${larg}%" style="width:${larg}%;background:${out ? W.sai : W.entra};border:1px solid ${W.borda};padding:4pt 7pt;${fonte};vertical-align:top">${h}</td>`;
  const resto = 100 - larg;
  const vazio = `<td width="${resto}%" style="width:${resto}%;background:${W.fundo};border:none">&nbsp;</td>`;
  return `<table cellspacing="0" cellpadding="0" width="100%" style="border-collapse:collapse;width:100%"><tr>${out ? vazio + balao : av + balao + vazio}</tr></table>`;
}
function hashesWord(o) {
  const l = [V("md5") && o.md5 ? "MD5 " + o.md5.toLowerCase() : "", V("sha256") && o.sha256 ? "SHA-256 " + o.sha256.toLowerCase() : ""].filter(Boolean);
  return l.length
    ? `<p style="margin:0 0 3pt 0;font-family:Consolas,'Courier New',monospace;font-size:6.5pt;color:${W.meta};word-break:break-all">${l.map(esc).join("<br>")}</p>`
    : "";
}
function comentWord(it) {
  return `<table cellspacing="0" cellpadding="0" width="100%" style="border-collapse:collapse;margin:3pt 0 0 0;width:100%"><tr><td style="background:#fff8d6;border-left:3pt solid #e0a800;padding:3pt 6pt;font-size:9pt;${fonte}"><span style="font-size:7.5pt;font-weight:bold;color:#7a5c00">COMENTÁRIO DO ANALISTA${it.coment.por ? " · " + esc(it.coment.por) : ""}${it.coment.em ? " · " + quando(it.coment.em) : ""}</span><br>${esc(it.coment.texto).replace(/\n/g, "<br>")}</td></tr></table>`;
}

async function montarCopia(c) {
  const itens = itensParaCopia(c);
  const falhas = { n: 0 };
  // Cada mensagem numa linha da tabela externa (fundo do WhatsApp; o recuo da célula dá o espaço entre balões e
  // evita que o Word funda tabelas vizinhas). Balões sem "align", que vira tabela flutuante e sobrepõe mensagens.
  const linha = (html, topo) => `<tr><td style="background:${W.fundo};padding:${topo}pt 10pt 0 10pt;${fonte}">${html}</td></tr>`;
  const pilula = (html, fundo) =>
    `<p align="center" style="text-align:center;margin:0;${fonte};font-size:8.5pt;color:#54656f"><span style="background:${fundo};padding:2pt 8pt">&nbsp;${html}&nbsp;</span></p>`;
  let h =
    `<table cellspacing="0" cellpadding="0" width="100%" style="border-collapse:collapse;width:100%">` +
    `<tr><td bgcolor="${W.topo}" style="background:${W.topo};color:${BRANCO};padding:5pt 10pt;${fonte}"><table cellspacing="0" cellpadding="0" width="100%" style="border-collapse:collapse;width:100%"><tr>` +
    `<td width="42" bgcolor="${W.topo}" style="width:31.5pt;background:${W.topo};vertical-align:middle;padding:0 7pt 0 0;border:none">${await avatarWord(c.nome, c.foto, 34, W.topo)}</td>` +
    // Cor no <span> e no <font> dentro de parágrafo: o Word ignora a cor posta na célula ou no <b>. Branco quase puro
    // (o Word pode trocar #ffffff por "Automática", que sai preta) e o fundo verde também nesta célula (com a cor
    // "Automática", o Word escolhe a letra pelo fundo da própria célula, não pelo da célula de fora).
    `<td width="100%" bgcolor="${W.topo}" style="width:100%;background:${W.topo};vertical-align:middle;border:none;${fonte}"><p style="margin:0;color:${BRANCO}"><font color="${BRANCO}"><span style="color:${BRANCO};font-size:11.5pt;font-weight:bold">${esc(c.nome)}</span></font></p>` +
    (c.sub ? `<p style="margin:0;color:${BRANCO}"><font color="${BRANCO}"><span style="color:${BRANCO};font-size:8.5pt">${esc(c.sub)}</span></font></p>` : "") +
    `</td></tr></table></td></tr>`;
  let dia = null,
    anterior = null,
    txt = [`${c.nome}${c.sub ? " (" + c.sub + ")" : ""}`];
  if (RECORTE) {
    const r = `Exportação parcial${RECORTE.modelo ? " · " + RECORTE.modelo : ""}: ${(RECORTE.descricao || []).join(" · ")}`;
    h += linha(pilula(esc(r), W.sys), 6);
    txt.push(r);
  }
  for (const it of itens) {
    if (it.omit_antes && !selecionadasAqui(c)) {
      const l = `… ${it.omit_antes} ${it.omit_antes === 1 ? "mensagem não incluída" : "mensagens não incluídas"} neste pacote …`;
      h += linha(pilula(esc(l), W.sys), 4);
      txt.push(l);
      anterior = null;
    }
    const d = (it.ts || "").slice(0, 10);
    if (d !== dia) {
      h += linha(pilula(esc(diaLongo(it.ts).toUpperCase()), W.dia), 6);
      dia = d;
      anterior = null;
      txt.push("", `— ${diaLongo(it.ts)} —`);
    }
    const central = it.tipo === "ligacao" || it.tipo === "sistema";
    if (central) {
      h += linha(
        pilula(
          `${it.tipo === "ligacao" ? "📞 " : ""}${esc(it.texto || "Ligação")}${it.duracao ? " · " + dur(it.duracao) : ""}${c.tipo === "grupo" && it.de && it.tipo === "ligacao" ? " · " + esc(it.de) : ""} · ${V("id") ? "#" + it.id + " " : ""}${hora(it.ts)}`,
          it.tipo === "sistema" ? W.sys : W.dia,
        ) + (V("coment") && it.coment ? comentWord(it) : ""),
        2,
      );
      anterior = null;
    } else {
      const chave = `${it.de_titular}|${autor(it)}`;
      h += linha(await bolhaWord(it, c, chave !== anterior, falhas), chave !== anterior ? 6 : 2);
      anterior = chave;
    }
    txt.push(textoPlano(it));
  }
  h += linha("&nbsp;", 4) + `</table>`;
  return {
    html: `<html><head><meta charset="utf-8"></head><body>${h}</body></html>`,
    texto: txt.join("\n"),
    n: itens.length,
    falhas: falhas.n,
  };
}
function textoPlano(it) {
  const partes = [];
  if (it.encaminhada) partes.push("(encaminhada)");
  if (it.tipo === "audio") partes.push(`[Áudio${it.duracao ? " " + dur(it.duracao) : ""}]`);
  for (const a of it.anexos || []) if (!(it.tipo === "audio" || a.tipo === "audio")) partes.push(`[${a.nome || it.tipo}]`);
  if (V("extr_audio") && it.tipo === "audio" && it.transcricao) partes.push(`(transcrição) ${it.transcricao}`);
  for (const a of it.anexos || []) for (const e of (a.extr || []).filter((x) => VEXTR(x.tipo))) partes.push(`(${e.rotulo}) ${e.texto}`);
  if (it.tipo !== "audio" && it.texto) partes.push(it.texto);
  const hs = new Set();
  for (const o of [it, ...(it.anexos || [])]) {
    if (V("md5") && o.md5) hs.add("MD5 " + o.md5.toLowerCase());
    if (V("sha256") && o.sha256) hs.add("SHA-256 " + o.sha256.toLowerCase());
  }
  partes.push(...hs);
  if (V("coment") && it.coment) partes.push(`[Comentário do analista: ${it.coment.texto}]`);
  if (V("marcadores") && analistaDe(it).length) partes.push(`[Marcadores: ${analistaDe(it).join(", ")}]`);
  const quem = it.tipo === "sistema" ? "" : (autor(it) || "?") + ": ";
  return `[${dataBr(it.ts)} ${hora(it.ts)}]${V("id") ? " #" + it.id : ""} ${quem}${partes.join(" ")}`;
}

async function copiarWord(btn) {
  const c = CONV.get(S.conv);
  if (!c) return;
  const n = itensParaCopia(c).length;
  if (!n) {
    toast("Nada para copiar com esses filtros.", true);
    return;
  }
  if (n > 400) toast(`São ${n} itens: a cópia pode demorar. Para algo mais leve, selecione ou filtre.`);
  btn.disabled = true;
  const rot = btn.textContent;
  btn.textContent = "Preparando…";
  const pronto = montarCopia(c);
  let ok = false;
  try {
    if (window.ClipboardItem && navigator.clipboard?.write && window.isSecureContext) {
      // As promessas mantêm o gesto do clique enquanto as imagens são preparadas.
      await navigator.clipboard.write([
        new ClipboardItem({
          "text/html": pronto.then((r) => new Blob([r.html], { type: "text/html" })),
          "text/plain": pronto.then((r) => new Blob([r.texto], { type: "text/plain" })),
        }),
      ]);
      ok = true;
    }
  } catch {
    ok = false;
  }
  const r = await pronto;
  if (!ok) ok = copiarAntigo(r);
  btn.disabled = false;
  btn.textContent = rot;
  if (ok)
    toast(
      `${r.n} ${r.n === 1 ? "item copiado" : "itens copiados"} — cole no Word (Ctrl+V).${r.falhas ? ` ${r.falhas} imagem(ns) foram como texto (arquivo não acessível daqui).` : ""}`,
    );
  else mostrarParaCopiar(r);
}
function copiarAntigo(r) {
  const fn = (e) => {
    e.clipboardData.setData("text/html", r.html);
    e.clipboardData.setData("text/plain", r.texto);
    e.preventDefault();
  };
  document.addEventListener("copy", fn);
  let ok = false;
  try {
    ok = document.execCommand("copy");
  } catch {
    ok = false;
  }
  document.removeEventListener("copy", fn);
  return ok;
}
function mostrarParaCopiar(r) {
  // último recurso: o conteúdo na tela, já selecionado, para o Ctrl+C
  const fundo = document.createElement("div");
  fundo.className = "copia-manual";
  fundo.innerHTML = `<div class="caixa"><div class="cab"><b>Copie com Ctrl+C</b><button class="iconbtn" data-fcopia>${ICON.fechar}</button></div><div class="conteudo" contenteditable="true"></div></div>`;
  document.body.appendChild(fundo);
  const el = fundo.querySelector(".conteudo");
  el.innerHTML = r.html.replace(/^[\s\S]*<body>|<\/body>[\s\S]*$/g, "");
  const sel = getSelection(),
    rg = document.createRange();
  rg.selectNodeContents(el);
  sel.removeAllRanges();
  sel.addRange(rg);
}
