/* ─── Salvar a conversa em PDF ───
   O PDF sai da impressão do navegador ("Salvar como PDF"), de um documento montado só para o papel: barra do topo no estilo do WhatsApp (foto de contato, nome e a conferência) só na primeira página, fundo bege com desenhos, mensagens em A4 (balão que não se parte entre páginas, dia que não fica sozinho no
   rodapé) e numeração "Página X de Y". Vale o que está na tela: as mesmas mensagens da cópia para o Word (marcadas ou,
   sem marcação, as que passam nos filtros) e as mesmas camadas do painel Exibir. Funciona igual ao vivo e no pacote
   (nada vai ao servidor; o texto do PDF é texto de verdade, pesquisável e copiável). */
const PDF_COR = {
  fundo: "#efeae2",
  sai: "#d9fdd3",
  entra: "#ffffff",
  meta: "#667781",
  texto: "#111b21",
  borda: "#c9d1d6",
  topo: "#008069",
  marca: "#ffe28a",
  sys: "#ffeecd",
};
// Desenhos do papel de parede do WhatsApp (traço claro sobre o bege), repetidos pela página toda.
const PDF_PAPEL =
  "url(\"data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='120' height='120' viewBox='0 0 120 120' fill='none' stroke='%23b9ad98' stroke-opacity='.32' stroke-width='1.2' stroke-linecap='round'><circle cx='16' cy='18' r='5'/><path d='M52 12l6 10-12 0z'/><rect x='88' y='10' width='11' height='9' rx='2'/><path d='M14 62q6-9 12 0t12 0'/><circle cx='66' cy='60' r='3'/><path d='M92 54l8 8m0-8l-8 8'/><path d='M20 100h14m-7-7v14'/><rect x='58' y='92' width='12' height='10' rx='5'/><path d='M96 96q5-8 10 0'/></svg>\")";
const PDF_CSS = `
@page { size: A4; margin: 14mm 13mm 16mm 13mm; background-color: ${PDF_COR.fundo}; background-image: ${PDF_PAPEL}; background-size: 32mm 32mm;
  @bottom-left { content: var(--rodape); font: 7.5pt "Segoe UI", Arial, sans-serif; color: ${PDF_COR.meta}; }
  @bottom-right { content: "Página " counter(page) " de " counter(pages); font: 7.5pt "Segoe UI", Arial, sans-serif; color: ${PDF_COR.meta}; } }
@page :first { margin-top: 0; }
* { box-sizing: border-box; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
html { font: 10pt/1.38 "Segoe UI", "Helvetica Neue", Arial, sans-serif; color: ${PDF_COR.texto}; background-color: ${PDF_COR.fundo}; background-image: ${PDF_PAPEL}; background-size: 32mm 32mm; }
body { margin: 0; }
.barra { background: ${PDF_COR.topo}; color: #fff; display: flex; align-items: center; gap: 3.5mm; margin: 0; padding: 4.5mm 5mm; break-inside: avoid; }
.barra .av { width: 12mm; height: 12mm; border-radius: 50%; overflow: hidden; flex: none; }
.barra .av p { margin: 0; } .barra .av img { display: block; width: 12mm; height: 12mm; }
.barra h1 { margin: 0; font-size: 13pt; line-height: 1.2; font-weight: 600; }
.barra .sub { font-size: 8.5pt; opacity: .88; }
.ficha { background: #f0f2f5; color: #3b4a54; font-size: 7.5pt; padding: 1.6mm 5mm; margin: 0 0 3mm; border-bottom: 1px solid #dfe3e6; break-inside: avoid; }
.ficha span { display: inline-block; margin-right: 4mm; } .ficha b { color: ${PDF_COR.texto}; font-weight: 600; }
.ficha .aviso { display: block; margin-top: 1pt; }
.dia { text-align: center; margin: 8pt 0 5pt; break-after: avoid; break-inside: avoid; }
.dia span { display: inline-block; background: #fff; color: #54656f; font-size: 8pt; padding: 2pt 9pt; border-radius: 5pt; box-shadow: 0 1px 0.5px rgba(11,20,26,.13); letter-spacing: .02em; }
.sis { text-align: center; margin: 4pt 0; font-size: 8.5pt; break-inside: avoid; }
.sis span { display: inline-block; background: ${PDF_COR.sys}; color: #54656f; padding: 2pt 9pt; border-radius: 5pt; box-shadow: 0 1px 0.5px rgba(11,20,26,.13); }
.sis.lig span { background: #fff; }
.lac { text-align: center; margin: 4pt 0; font-size: 8pt; color: ${PDF_COR.meta}; font-style: italic; }
.l { display: flex; margin: 0 0 2.2pt; } .l.out { justify-content: flex-end; }
.l.primeira { margin-top: 5pt; }
.b { position: relative; max-width: 78%; min-width: 16%; border-radius: 6pt; padding: 3.5pt 7pt 2.5pt; background: ${PDF_COR.entra}; box-shadow: 0 1px 0.5px rgba(11,20,26,.13); break-inside: avoid; overflow-wrap: anywhere; }
.out .b { background: ${PDF_COR.sai}; }
.l.primeira .b { border-top-left-radius: 0; } .l.out.primeira .b { border-top-left-radius: 6pt; border-top-right-radius: 0; }
.l.primeira .b::before { content: ""; position: absolute; top: 0; left: -5pt; border-top: 6pt solid ${PDF_COR.entra}; border-left: 6pt solid transparent; }
.l.out.primeira .b::before { left: auto; right: -5pt; border-top-color: ${PDF_COR.sai}; border-left: 0; border-right: 6pt solid transparent; }
.b.alta { border-left: 3.5pt solid #c62828; } .b.media { border-left: 3.5pt solid #e0a800; }
.b.longo { break-inside: auto; }
.quem { font-weight: 600; font-size: 9pt; }
.peq { font-size: 7.5pt; color: ${PDF_COR.meta}; }
.aviso-it { font-size: 7.5pt; font-weight: 700; color: #b3261e; }
.txt { white-space: pre-wrap; font-size: 10pt; }
.extr { font-size: 8.5pt; font-style: italic; color: #2c3a43; white-space: pre-wrap; margin-top: 2pt; }
.extr .rot { font-style: normal; font-size: 7.5pt; color: ${PDF_COR.meta}; }
.resp { border-left: 3pt solid #06cf9c; background: rgba(11,20,26,.06); border-radius: 3pt; padding: 1.5pt 5pt; margin: 1pt 0 3pt; font-size: 8pt; color: #54656f; }
.resp.com-mini { overflow: hidden; min-height: 22pt; }
.resp img { float: right; width: 22pt; height: 22pt; margin: 0 0 0 5pt; }
.resp b { color: #06a97f; }
.midia { margin: 2pt 0; } .midia img { display: block; max-width: 100%; max-height: 95mm; border-radius: 3pt; }
.midia.fig img { max-height: 30mm; }
.doc { display: inline-block; background: rgba(11,20,26,.06); border-left: 4pt solid #e2574c; border-radius: 3pt; padding: 3pt 7pt; font-size: 9pt; margin: 2pt 0; }
.hora { text-align: right; font-size: 7.5pt; color: ${PDF_COR.meta}; margin-top: 1pt; }
.hora .lida { color: #53bdeb; }
.hash { font: 6.5pt Consolas, "Courier New", monospace; color: ${PDF_COR.meta}; overflow-wrap: anywhere; }
.ia, .coment, .orig { margin-top: 3pt; padding: 2.5pt 5pt; font-size: 8pt; break-inside: avoid; border-radius: 3pt; }
.ia { background: rgba(11,20,26,.05); } .coment { background: #fff8d6; border-left: 3pt solid #e0a800; }
.orig { font: 6.5pt Consolas, "Courier New", monospace; color: ${PDF_COR.meta}; padding: 0; }
.marc { display: inline-block; font-size: 7.5pt; font-weight: 700; padding: 0 4pt; margin-right: 3pt; border-radius: 2pt; }
mark { background: ${PDF_COR.marca}; color: inherit; }
`;

// Imagem reduzida a data: URI (limita o tamanho do PDF e converte o HEIC); null se o arquivo não vem daqui.
async function pdfImagem(a, figurinha) {
  const src = urlImagem(a);
  if (!src) return null;
  return imagemDados(src, figurinha ? 150 : 520, a.fmt === "png" || figurinha ? "png" : "jpeg");
}
const pdfMarcar = (t, tr) =>
  marcarWord(t, tr)
    .replace(/<span style="background:[^"]*">/g, "<mark>")
    .replace(/<\/span>/g, "</mark>");
const pdfHashes = (o) => {
  const l = [V("md5") && o.md5 ? "MD5 " + o.md5.toLowerCase() : "", V("sha256") && o.sha256 ? "SHA-256 " + o.sha256.toLowerCase() : ""].filter(Boolean);
  return l.length ? `<div class="hash">${l.map(esc).join("<br>")}</div>` : "";
};

async function bolhaPdf(it, c, primeira, falhas) {
  const out = it.de_titular === 1;
  const quem = autor(it);
  const anexos = it.anexos || [];
  const tr = trechosVisiveis(it);
  let h = "";
  if (ehColecao(c) && it.conv)
    h += `<div class="peq">${esc(`${ORIGEM_COL[it.orig] || ""} · ${it.conv.nome}${it.copias > 1 ? ` · ${it.copias}× na coleção` : ""}`)}</div>`;
  if (!out && primeira && quem && (c.tipo === "grupo" || c.tipo === "proprio" || ehColecao(c) || !INFO.mensagens))
    h += `<div class="quem" style="color:${cor(quem)}">${esc(quem)}</div>`;
  const selos = selosItem(it);
  if (selos.length) h += `<div class="aviso-it">${selos.map((x) => esc(x[1])).join(" · ")}</div>`;
  if (V("marcadores") && analistaDe(it).length)
    h += `<div>${analistaDe(it)
      .map((n) => {
        const k = marcador(n)?.cor || "#B4B4F0";
        return `<span class="marc" style="background:${esc(k)};color:${corTextoMarc(k)}">${esc(n)}</span>`;
      })
      .join("")}</div>`;
  if (it.encaminhada) h += `<div class="peq"><i>↪ Encaminhada</i></div>`;
  if (it.resposta && porId.has(it.resposta)) {
    const q = porId.get(it.resposta).it;
    const mini = await miniaturaCitacaoDados(q);
    h += `<div class="resp${mini ? " com-mini" : ""}"><b>${esc(autor(q) || "")}</b><br>${esc((mini ? previaSemIcone(q) : previa(q)).slice(0, 160))}${mini ? `<img src="${mini}" alt="">` : ""}</div>`;
  }
  if (it.tipo === "audio") {
    h += `<div class="peq">🎤 Áudio${it.duracao ? " · " + dur(it.duracao) : ""}</div>`;
    if (!anexos.length) h += pdfHashes(it);
  }
  for (const a of anexos) {
    const ehAudio = it.tipo === "audio" || a.tipo === "audio";
    const img = FMT_IMAGEM.includes(a.fmt) && it.tipo !== "documento" && !ehAudio;
    if (img) {
      const d = await pdfImagem(a, it.tipo === "figurinha");
      if (d) h += `<div class="midia${it.tipo === "figurinha" ? " fig" : ""}"><img src="${d.src}" alt="${esc(a.nome || "imagem")}"></div>`;
      else {
        falhas.n++;
        h += `<div class="peq">${it.tipo === "figurinha" ? "Figurinha" : "📷 Foto"}${a.nome ? " · " + esc(a.nome) : ""} (arquivo não disponível)</div>`;
      }
    } else if (!ehAudio) {
      if (it.tipo === "documento" || a.tipo === "documento" || a.fmt === "pdf")
        h += `<div class="doc">${esc(a.nome || "Documento")} <span class="peq">${tam(a.tamanho)}</span></div>`;
      else if (a.url) h += `<div class="peq">${esc(a.url)}</div>`;
      else
        h += `<div class="peq">${{ video: "🎥 Vídeo", imagem: "📷 Foto", figurinha: "Figurinha" }[it.tipo] || "📎 Mídia"}${a.nome ? " · " + esc(a.nome) : ""}</div>`;
    }
    if (!ehAudio || anexos.length) h += pdfHashes(a);
    for (const e of (a.extr || []).filter((x) => VEXTR(x.tipo)))
      h += `<div class="extr"><span class="rot">${esc(e.rotulo)}${e.tipo === "descricao" ? " (IA, não vale como citação)" : ""}:</span> ${pdfMarcar(e.texto, tr)}${e.total ? ` <span class="rot">[texto cortado: o completo tem ${e.total.toLocaleString("pt-BR")} caracteres]</span>` : ""}</div>`;
  }
  if (it.tipo === "audio" && V("extr_audio") && it.transcricao)
    h += `<div class="extr"><span class="rot">Transcrição${it.conf != null ? ` (confiança ${Math.round(it.conf * 100)}%)` : ""}:</span> ${pdfMarcar(it.transcricao, tr)}</div>`;
  if (it.tipo !== "audio" && it.texto) h += `<div class="txt">${pdfMarcar(it.texto, tr)}</div>`;
  let ticks = "";
  if (out) ticks = it.status === "Read" ? ` <span class="lida">✓✓</span>` : it.status === "Delivered" ? " ✓✓" : it.status === "Sent" ? " ✓" : "";
  h += `<div class="hora">${V("id") ? "#" + it.id + " · " : ""}${hora(it.ts)}${ticks}</div>`;
  if (V("ia") && it.ia) {
    const r = relEfetiva(it);
    h += `<div class="ia"><b>IA (sugestão)</b> · ${REL[Math.max(0, r)]}${it.ia.cats?.length ? " · " + esc(it.ia.cats.map(catNome).join(", ")) : ""}${it.ia.resumo ? "<br>" + esc(it.ia.resumo) : ""}</div>`;
  }
  if (V("origem"))
    h +=
      `<div class="orig">` +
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
      ) +
      `</div>`;
  if (V("coment") && it.coment)
    h += `<div class="coment"><b class="peq">COMENTÁRIO DO ANALISTA${it.coment.por ? " · " + esc(it.coment.por) : ""}${it.coment.em ? " · " + esc(quando(it.coment.em)) : ""}</b><br>${esc(it.coment.texto).replace(/\n/g, "<br>")}</div>`;
  const alta = V("bordas") && V("ia") && it.ia ? relEfetiva(it) : -1;
  const longo = (it.texto || "").length + (it.transcricao || "").length > 1800 ? " longo" : "";
  return `<div class="l${out ? " out" : ""}${primeira ? " primeira" : ""}"><div class="b${alta >= 3 ? " alta" : alta === 2 ? " media" : ""}${longo}">${h}</div></div>`;
}

async function montarPdf(c) {
  const itens = itensParaCopia(c);
  const falhas = { n: 0 };
  const marcadas = selecionadasAqui(c) > 0;
  const corpo = [];
  let dia = null,
    anterior = null;
  for (const it of itens) {
    if (it.omit_antes && !marcadas) {
      corpo.push(`<div class="lac">… ${it.omit_antes} ${it.omit_antes === 1 ? "mensagem não incluída" : "mensagens não incluídas"} neste pacote …</div>`);
      anterior = null;
    }
    const d = (it.ts || "").slice(0, 10);
    if (d !== dia) {
      corpo.push(`<div class="dia"><span>${esc(diaLongo(it.ts).toUpperCase())}</span></div>`);
      dia = d;
      anterior = null;
    }
    if (it.tipo === "ligacao" || it.tipo === "sistema") {
      corpo.push(
        `<div class="sis${it.tipo === "ligacao" ? " lig" : ""}"><span>${it.tipo === "ligacao" ? "📞 " : ""}${esc(it.texto || "Ligação")}${it.duracao ? " · " + dur(it.duracao) : ""}${c.tipo === "grupo" && it.de && it.tipo === "ligacao" ? " · " + esc(it.de) : ""} · ${V("id") ? "#" + it.id + " " : ""}${hora(it.ts)}</span></div>`,
      );
      anterior = null;
    } else {
      const chave = `${it.de_titular}|${autor(it)}`;
      corpo.push(await bolhaPdf(it, c, chave !== anterior, falhas));
      anterior = chave;
    }
  }
  const comTs = itens.filter((i) => i.ts);
  const periodo = comTs.length ? `${dataBr(comTs[0].ts)} ${hora(comTs[0].ts)} a ${dataBr(comTs.at(-1).ts)} ${hora(comTs.at(-1).ts)}` : "—";
  const dataFoto = c.foto && c.fotos_data ? c.fotos_data[c.foto] : null;
  // Foto de contato só na barra do topo da primeira página (como no aplicativo); sem foto, iniciais.
  const av = ehColecao(c) ? "" : await avatarWord(c.nome, c.foto, 48, PDF_COR.topo);
  const ficha = [
    ["Caso", INFO.caso],
    ["Período", periodo],
    ...(c.foto ? [["Foto", `em cache no aparelho${dataFoto ? ` (${dataBr(dataFoto)})` : ""}, pode não ser a atual`]] : []),
  ]
    .map(([k, v]) => `<span><b>${esc(k)}</b> ${esc(v)}</span>`)
    .join("");
  const aviso = [
    RECORTE ? `Exportação parcial${RECORTE.modelo ? " · " + RECORTE.modelo : ""}: ${(RECORTE.descricao || []).join(" · ")}` : "",
    "Transcrições de áudio, OCR e análises de IA são geradas por processamento automático, sem revisão humana e podem conter erros.",
    falhas.n ? `${falhas.n} imagem(ns) não puderam ser incluídas (arquivo não disponível aqui).` : "",
  ].filter(Boolean);
  const rodape = `${INFO.caso} · ${c.nome}`.replace(/["\\\n]/g, " ").slice(0, 90);
  const titulo = `${c.nome} - ${INFO.caso}`.replace(/[\\/:*?"<>|]+/g, " ").trim();
  const html =
    `<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><title>${esc(titulo)}</title><style>:root{--rodape:"${rodape}"}${PDF_CSS}</style></head><body>` +
    `<header class="barra">${av ? `<div class="av">${av}</div>` : ""}<div><h1>${esc(c.nome)}</h1><div class="sub">${esc(c.sub || "Conversa extraída do aparelho")}</div></div></header>` +
    `<section class="ficha">${ficha}${aviso.map((x) => `<span class="aviso">${esc(x)}</span>`).join("")}</section>` +
    corpo.join("") +
    `</body></html>`;
  return { html, n: itens.length, titulo, falhas: falhas.n };
}

async function salvarPdf(btn) {
  const c = CONV.get(S.conv);
  if (!c) return;
  const n = itensParaCopia(c).length;
  if (!n) {
    toast("Nada para salvar com esses filtros.", true);
    return;
  }
  if (n > 1500) toast(`São ${n} itens: o PDF pode demorar e ficar grande. Para algo mais leve, selecione ou filtre.`);
  const rot = btn.textContent;
  btn.disabled = true;
  btn.textContent = "Preparando…";
  let r;
  try {
    r = await montarPdf(c);
  } catch (e) {
    btn.disabled = false;
    btn.textContent = rot;
    toast("Não foi possível preparar o PDF: " + (e.message || e), true);
    return;
  }
  btn.disabled = false;
  btn.textContent = rot;
  // Moldura invisível: a janela de impressão pega só este documento, e sem janela nova (que o bloqueador barraria).
  const quadro = document.createElement("iframe");
  quadro.setAttribute("aria-hidden", "true");
  quadro.style.cssText = "position:fixed;right:0;bottom:0;width:0;height:0;border:0;visibility:hidden";
  const tituloAntes = document.title;
  const limpar = () => {
    document.title = tituloAntes;
    quadro.remove();
  };
  quadro.onload = () => {
    const w = quadro.contentWindow;
    // O Chromium sugere o nome do arquivo pelo título da página de cima.
    document.title = r.titulo;
    w.addEventListener("afterprint", limpar, { once: true });
    Promise.all([...w.document.images].map((i) => i.decode().catch(() => {}))).then(() => {
      w.focus();
      w.print();
      setTimeout(() => quadro.isConnected && limpar(), 120000); // navegador que não avisa o fim da impressão
    });
  };
  quadro.srcdoc = r.html;
  document.body.appendChild(quadro);
  toast(
    `${r.n} ${r.n === 1 ? "item" : "itens"} no PDF — na janela que abriu, escolha “Salvar como PDF”.${r.falhas ? ` ${r.falhas} imagem(ns) ficaram de fora.` : ""}`,
  );
}
