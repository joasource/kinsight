/* ─── Avatares ─── */
function avatar(nome, fotoId, grupo, cls = "avatar", titulo = "", extra = "") {
  const f = urlFoto(fotoId);
  const ini = grupo ? ICON.grupo : esc(iniciais(nome));
  return `<div class="${cls}" style="background:${cor(nome)}" data-ini="${esc(grupo ? "" : iniciais(nome))}"${extra}${titulo ? ` title="${esc(titulo)}"` : ""}>${f ? `<img class="av" src="${esc(f)}" alt="" loading="lazy">` : ini}</div>`;
}
// Foto que não carrega (fora do pacote, apagada…): volta às iniciais.
document.addEventListener(
  "error",
  (e) => {
    const t = e.target;
    if (t.tagName === "IMG" && t.classList.contains("av")) {
      const p = t.parentElement;
      t.remove();
      p.innerHTML = esc(p.dataset.ini || "#");
    }
  },
  true,
);

/* ─── Texto de cada item ─── */
function conteudoTexto(it) {
  const partes = [];
  if (it.texto) partes.push(it.texto);
  if (it.transcricao) partes.push(it.transcricao);
  for (const a of it.anexos || []) for (const e of a.extr || []) partes.push(e.texto);
  return partes.join("\n");
}
function previa(it) {
  const pre =
    {
      audio: "🎤 ",
      imagem: "📷 ",
      video: "🎥 ",
      documento: "📄 ",
      ligacao: "📞 ",
    }[it.tipo] || "";
  const t =
    it.texto ||
    it.transcricao ||
    {
      audio: "Áudio",
      imagem: "Foto",
      video: "Vídeo",
      documento: "Documento",
      figurinha: "Figurinha",
      texto: "Mensagem sem texto",
    }[it.tipo] ||
    "";
  return pre + t.replace(/\s+/g, " ");
}
const trechosVisiveis = (it) => (V("destaques") && V("ia") ? it.ia?.trechos : null);
// Termos do destaque da busca aberta (calculados uma vez por texto digitado).
let termosCache = ["", []];
function termosDaBusca() {
  if (termosCache[0] !== S.busca) termosCache = [S.busca, termosBusca(S.busca)];
  return termosCache[1];
}
function marcar(texto, trechos) {
  if (!texto) return "";
  const faixas = [];
  const low = texto.toLowerCase();
  for (const t of trechos || []) {
    let alvo = String(t.texto || "")
      .trim()
      .toLowerCase();
    if (alvo.length < 2) continue;
    let i = low.indexOf(alvo);
    if (i < 0) {
      alvo = alvo.replace(/[.…]+$/, "").trim();
      i = alvo.length > 1 ? low.indexOf(alvo) : -1;
    }
    if (i >= 0) faixas.push([i, i + alvo.length, "t"]);
  }
  for (const [i, f] of marcasTermos(texto, termosDaBusca())) faixas.push([i, f, "b"]);
  faixas.sort((a, b) => a[0] - b[0]);
  let out = "",
    pos = 0;
  for (const [i, f, k] of faixas) {
    if (i < pos) continue;
    out += esc(texto.slice(pos, i)) + `<mark${k === "b" ? ' class="busca"' : ""}>` + esc(texto.slice(i, f)) + "</mark>";
    pos = f;
  }
  return out + esc(texto.slice(pos));
}
// Autor mostrado no balão: remetente da fonte; sem remetente (IPED), o falante provável pela voz.
// Conversa privada com quem falou no grupo (no pacote, só se ela também foi incluída).
const privada = (it, c) => {
  const id = c.privadas?.[it.rem];
  return id && id !== c.id && incluida(id) ? id : null;
};
const autor = (it) => (it.de_titular === 1 ? "Você" : it.de || (it.voz && V("ia") ? it.voz.pessoa || it.voz.voz : null));

/* ─── Fontes (aparelhos): escolher uma ou várias; cada uma com a sua cor, a mesma do kinsight ─── */
const CORES_FONTE = ["#22d3ee", "#a78bfa", "#f59e0b", "#34d399", "#f472b6", "#60a5fa", "#fb7185", "#facc15"];
const FONTES = () => INFO?.fontes || [];
const corFonte = (id) => {
  const i = FONTES().findIndex((f) => f.id === id);
  return CORES_FONTE[(i < 0 ? id : i) % CORES_FONTE.length];
};
const nomeFonte = (id) => FONTES().find((f) => f.id === id)?.rotulo || `fonte #${id}`;
const tipoFonte = (id) => FONTES().find((f) => f.id === id)?.tipo;
// Retorno da Apple ou do Google é uma conta, não um aparelho apreendido: muda o que o visualizador escreve.
const fonteDeConta = (id) => ["apple_telematico", "google_telematico"].includes(tipoFonte(id));
const chaveFontes = () => "fontes:" + (CASO || INFO?.caso || "pacote");
function lerFontesSel() {
  try {
    const ids = new Set(FONTES().map((f) => f.id));
    const v = JSON.parse(ler(chaveFontes()) || "[]").filter((x) => ids.has(x));
    return v.length === ids.size ? [] : v;
  } catch {
    return [];
  }
}
const seloFonte = (id) =>
  FONTES().length > 1 && id != null
    ? `<span class="selo-fonte" style="--cf:${corFonte(id)}" title="Fonte: ${esc(nomeFonte(id))}">${esc(nomeFonte(id))}</span>`
    : "";
// Seletor suspenso (como em Conversas do kinsight): uma linha com 3 fontes ou com 30; busca a partir de 8.
const ESC_A_VISTA = 2;
const BUSCA_FONTES_A_PARTIR_DE = 8;
function renderFiltroFontes() {
  const el = $("#filtroFontes");
  el.hidden = FONTES().length < 2;
  if (el.hidden) return;
  const sel = S.fontes;
  const n = FONTES().length;
  const esc_ = FONTES().filter((f) => sel.includes(f.id));
  let h = `<button type="button" class="fsel-btn${sel.length ? " on" : ""}" data-fsel aria-expanded="${!!S.fontesAberto}" aria-haspopup="listbox" title="Escolher de quais fontes a lista mostra as conversas"><span class="t">${sel.length ? `Fontes: ${sel.length} de ${n}` : `Fontes: todas (${n})`}</span><svg class="seta" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="m6 9 6 6 6-6"/></svg></button>`;
  if (esc_.length)
    h +=
      `<div class="fsel-esc">` +
      esc_
        .slice(0, ESC_A_VISTA)
        .map(
          (f) =>
            `<button type="button" class="chip fch on" data-fonte="${f.id}" style="--cf:${corFonte(f.id)}" title="${esc(nomeFonte(f.id))} — toque para tirar">${esc(nomeFonte(f.id))} ×</button>`,
        )
        .join("") +
      (esc_.length > ESC_A_VISTA
        ? `<span class="fsel-mais" title="${esc(
            esc_
              .slice(ESC_A_VISTA)
              .map((f) => nomeFonte(f.id))
              .join(", "),
          )}">+${esc_.length - ESC_A_VISTA}</span>`
        : "") +
      `</div>`;
  if (S.fontesAberto) {
    h += `<div class="fsel-menu">${n >= BUSCA_FONTES_A_PARTIR_DE ? `<input type="search" id="buscaFontes" placeholder="Buscar fonte…" aria-label="Buscar fonte" value="${esc(S.buscaFontes || "")}">` : ""}<div class="fsel-lista" role="listbox" aria-multiselectable="true" id="listaFontes"></div></div>`;
  }
  const rolou = $("#listaFontes")?.scrollTop || 0;
  el.innerHTML = h;
  if (S.fontesAberto) {
    renderOpcoesFontes();
    $("#listaFontes").scrollTop = rolou;
    const b = $("#buscaFontes");
    if (b && S.foco) {
      b.focus();
      S.foco = false;
    }
  }
}
function renderOpcoesFontes() {
  const lista = $("#listaFontes");
  if (!lista) return;
  const t = semAcento(S.buscaFontes || "");
  const vis = FONTES().filter((f) => !t || semAcento(nomeFonte(f.id)).includes(t));
  const sel = S.fontes;
  lista.innerHTML =
    (t
      ? ""
      : `<button type="button" class="fsel-op" role="option" aria-selected="${!sel.length}" data-fonte=""><span class="cx${sel.length ? "" : " on"}">${sel.length ? "" : "✓"}</span><span class="nm">Todas as fontes</span></button>`) +
    vis
      .map((f) => {
        const on = sel.includes(f.id);
        return `<button type="button" class="fsel-op" role="option" aria-selected="${on}" data-fonte="${f.id}" style="--cf:${corFonte(f.id)}" title="${esc(nomeFonte(f.id))}"><span class="cx${on ? " on" : ""}">${on ? "✓" : ""}</span><span class="pt"></span><span class="nm">${esc(nomeFonte(f.id))}</span></button>`;
      })
      .join("") +
    (vis.length ? "" : `<div class="fsel-vazio">Nenhuma fonte com esse nome.</div>`);
}
function escolherFonte(id) {
  if (!id) S.fontes = [];
  else {
    const n = S.fontes.includes(id) ? S.fontes.filter((x) => x !== id) : [...S.fontes, id];
    S.fontes = n.length === FONTES().length ? [] : n.sort((a, b) => a - b); // todas = nenhuma
  }
  guardar(chaveFontes(), JSON.stringify(S.fontes));
  renderFiltroFontes();
  renderFiltroLista();
  renderLista();
}
// A conversa só com as fontes escolhidas: contagens somadas das fontes marcadas (sem escolha, como veio).
function vista(c) {
  if (!S.fontes.length || ehColecao(c) || !c.por_fonte) return c;
  const v = { ...c, n: 0, analisados: 0, altas: 0, medias: 0, a_triar: 0 };
  for (const id of S.fontes) {
    const x = c.por_fonte[String(id)];
    if (x) for (const k of ["n", "analisados", "altas", "medias", "a_triar"]) v[k] += x[k] || 0;
  }
  return v;
}
function passaFonte(c) {
  if (!S.fontes.length) return true;
  if (ehColecao(c)) return c.fonte == null || S.fontes.includes(c.fonte);
  return !c.por_fonte || vista(c).n > 0; // pacote antigo, sem as contagens por fonte: não esconde
}

/* ─── Lista de conversas ─── */
function filtrosLista() {
  const ops = [["todas", "Todas"]];
  const l = LISTA.filter(passaFonte).map(vista);
  if (l.some((c) => c.analisados)) ops.unshift(["analisadas", "Analisadas"]);
  if (l.some((c) => c.altas)) ops.push(["alta", "Relevância alta"]);
  if (l.some((c) => c.a_triar) && podeEditar()) ops.push(["triar", "A triar"]);
  if (l.some((c) => c.dossie || nFatos(c))) ops.push(["sintese", "Dossiê/fatos"]);
  if (marcadoresDaLista().length) ops.push(["marcador", "Com marcador…"]);
  return ops;
}
// O servidor devolve em cada conversa `marcas` (marcador → mensagens marcadas). No pacote só vem com a camada Marcadores e conta o que o recorte levou.
function marcadoresDaLista() {
  const n = new Map();
  // c.marcas é pré-calculado só com os marcadores do analista: os adotados (que o navegador já escondeu) não contam; as cópias próprias
  // não entram aqui (limitação: o chip "Com marcador…" da lista acompanha só o que veio no pacote).
  for (const c of LISTA) for (const [m, q] of Object.entries(c.marcas || {})) if (q > 0 && !adotadoLocal(m)) n.set(m, (n.get(m) || 0) + 1);
  return [...n].sort((a, b) => a[0].localeCompare(b[0], "pt-BR")).map(([nome, conversas]) => ({ nome, conversas }));
}
// Menu Tipo: individuais, grupos e status (stories) entre as conversas das fontes escolhidas; some o tipo que não existe.
// "Todos" conta todas as conversas (LID, própria conta, arquivos… também), para bater com a lista sem tipo escolhido.
const TIPOS_LISTA = [
  ["individual", "Individuais"],
  ["grupo", "Grupos"],
  ["status", "Status (stories)"],
];
function contagemTipos() {
  const n = {};
  for (const c of LISTA) if (!ehColecao(c) && passaFonte(c)) n[c.tipo] = (n[c.tipo] || 0) + 1;
  return n;
}
function htmlTipo(n) {
  const ops = TIPOS_LISTA.filter(([k]) => n[k] > 0);
  if (!ops.length) return "";
  const atual = ops.find(([k]) => k === S.tipoLista);
  const menu = S.tipoAberto
    ? `<div class="tsel-menu" role="listbox">${[["", "Todos", Object.values(n).reduce((t, q) => t + q, 0)], ...ops.map(([k, r]) => [k, r, n[k]])]
        .map(
          ([k, r, q]) =>
            `<button type="button" class="tsel-op${S.tipoLista === k ? " on" : ""}" role="option" aria-selected="${S.tipoLista === k}" data-tipo="${k}"><span class="nm">${r}</span><span class="q">${q}</span></button>`,
        )
        .join("")}</div>`
    : "";
  return `<div class="tsel"><button type="button" class="tsel-btn${atual ? " on" : ""}" data-tipo-btn aria-expanded="${!!S.tipoAberto}" aria-haspopup="listbox" title="Filtrar a lista por tipo de conversa (soma-se aos filtros ao lado)">Tipo: ${atual ? atual[1] : "todos"} ▾</button>${menu}</div>`;
}
function renderFiltroLista() {
  const ops = filtrosLista();
  const nTipos = contagemTipos();
  if (S.tipoLista && !(nTipos[S.tipoLista] > 0)) {
    S.tipoLista = ""; // mudaram as fontes e esse tipo não existe mais
    guardar("tipo", "");
  }
  if (!ops.some(([k]) => k === S.filtroLista)) S.filtroLista = ops[0][0];
  let h = ops.map(([k, r]) => `<button class="chip${S.filtroLista === k ? " on" : ""}" data-k="${k}">${r}</button>`).join("");
  if (S.filtroLista === "marcador") {
    const ms = marcadoresDaLista();
    S.marcLista = S.marcLista.filter((n) => ms.some((m) => m.nome === n)); // o marcador que deixou de ter conversa sai da escolha
    h += ms
      .map((m) => {
        const cor = infoMarcador(m.nome)?.cor || "#B4B4F0";
        return `<button class="chip chip-marc${S.marcLista.includes(m.nome) ? " on" : ""}" data-marc="${esc(m.nome)}" style="border-left:4px solid ${esc(cor)}" title="Conversas que têm mensagens com este marcador">${esc(m.nome)} · ${m.conversas}</button>`;
      })
      .join("");
  }
  $("#filtroLista").innerHTML = h + htmlTipo(nTipos);
  const m = S.tipoAberto && $("#filtroLista .tsel-menu");
  if (m) {
    const r = $("#filtroLista [data-tipo-btn]").getBoundingClientRect();
    m.style.top = r.bottom + 2 + "px";
    m.style.right = Math.max(8, innerWidth - r.right) + "px";
  }
}
function passaFiltro(c) {
  if (!passaFonte(c)) return false;
  c = vista(c);
  if (ehColecao(c)) return !S.tipoLista && (S.filtroLista === "todas" || S.filtroLista === "analisadas");
  if (S.tipoLista && c.tipo !== S.tipoLista) return false; // o tipo soma-se ao chip
  switch (S.filtroLista) {
    case "analisadas":
      return c.analisados > 0;
    case "alta":
      return c.altas > 0;
    case "triar":
      return c.a_triar > 0;
    case "sintese":
      return c.dossie || nFatos(c) > 0;
    case "marcador": {
      // Sem marcador escolhido: qualquer um; com escolha: algum deles (OU), como no filtro das mensagens.
      const m = Object.fromEntries(Object.entries(c.marcas || {}).filter(([n]) => !adotadoLocal(n)));
      return S.marcLista.length ? S.marcLista.some((n) => m[n] > 0) : Object.values(m).some((q) => q > 0);
    }
    default:
      return true;
  }
}
// Caso portátil: índice de palavras em fatias por prefixo (dados/busca/<ab>.js): palavra → [conversa, primeiro item, …].
// Mesma gramática da busca (00-busca.js): acha pelo começo das palavras, com todas as digitadas (E) em cada alternativa (OU).
// O índice só diz que a palavra existe na conversa: frase vira as suas palavras e a negação (NÃO, -termo) não se aplica à lista;
// dentro da conversa aberta o filtro das mensagens aplica a gramática inteira.
// Nome do arquivo de uma fatia: os dois primeiros caracteres em hexadecimal (só ASCII, igual em qualquer sistema de arquivos).
const chavePrefixo = (p) =>
  Array.from(p)
    .slice(0, 2)
    .map((ch) => ch.codePointAt(0).toString(16))
    .join("-");
async function conversasComPalavra(p) {
  const pre = chavePrefixo(p);
  if (!FR.i[pre]) {
    if (FRAG.prefixos.includes(pre)) await carregarScript(`dados/busca/${pre}.js`);
    else FR.i[pre] = {}; // nenhuma palavra do caso começa assim
  }
  const achou = new Map();
  for (const [termo, pares] of Object.entries(FR.i[pre] || {}))
    if (termo.startsWith(p)) for (let k = 0; k < pares.length; k += 2) if (!achou.has(pares[k])) achou.set(pares[k], pares[k + 1]);
  return achou;
}
async function buscaIndice(q) {
  const out = {};
  for (const g of analisar(q).grupos) {
    let comum = null;
    for (const p of new Set(g.mais.flatMap((t) => t.palavras))) {
      const achou = await conversasComPalavra(p);
      comum = comum ? new Map([...achou].filter(([c]) => comum.has(c))) : achou;
      if (!comum.size) break;
    }
    for (const [c, item] of comum || []) if (!out[c]) out[c] = { id: item, previa: `🔎 Encontrado na mensagem #${item}` };
  }
  return out;
}
function buscaLocal(q) {
  if (FRAG) return buscaIndice(q);
  // pacote: tudo já está na página
  const out = {};
  const casa = casadorBusca(q);
  if (!casa) return out;
  for (const c of LISTA) {
    const conv = P.conversas[String(c.id)];
    if (ehColecao(conv)) continue;
    const hit = conv?.itens.find((it) => casa(conteudoTexto(it) + " " + (it.ia?.resumo || "")));
    if (hit)
      out[c.id] = {
        id: hit.id,
        previa: previa(hit),
        n: conv.itens.filter((it) => casa(conteudoTexto(it) + " " + (it.ia?.resumo || ""))).length,
      };
  }
  return out;
}
function renderLista() {
  const q = $("#buscaConv").value.trim();
  const achados = q ? S.achados || {} : {};
  // Pelo nome: a mesma gramática (sem acento, aspas, OU, NÃO); busca sem termo (só uma letra) casa o texto digitado.
  const casa = casadorBusca(q) || ((t) => semAcento(t).includes(semAcento(q)));
  const convs = LISTA.filter((c) => passaFiltro(c) && (!q || casa(c.nome + " " + c.sub) || achados[c.id]));
  // Ao vivo, o servidor devolve as conversas pela relevância do melhor acerto (bm25): quem tem acerto sobe, na ordem dele.
  if (q && VIVO) {
    const ordem = new Map(Object.keys(achados).map((k, i) => [Number(k), i]));
    convs.sort((x, y) => (ordem.has(x.id) ? ordem.get(x.id) : 1e9) - (ordem.has(y.id) ? ordem.get(y.id) : 1e9));
  }
  // O que a busca descartou (palavra de uma letra, negação sem termo) é avisado: sem isso a lista parece não ter achado nada.
  const ignorados = q ? analisar(q).ignorados : [];
  const aviso = ignorados.length
    ? `<p class="aviso-busca" role="status">Ignorado na busca: ${ignorados.map((t) => `“${esc(t)}”`).join(", ")} (a busca não usa palavras de uma letra, nem NÃO ou -termo sem outro termo ao lado).</p>`
    : "";
  // A busca da lista olha todas as mensagens de todas as conversas, em todos os níveis de relevância.
  const com = convs.filter((c) => achados[c.id]);
  const resumo =
    q && com.length
      ? `<p class="resumo-busca" role="status" data-testid="busca-resumo">${
          com.every((c) => achados[c.id].n)
            ? `${plural(
                com.reduce((t, c) => t + achados[c.id].n, 0),
                "mensagem",
                "mensagens",
              )} em ${plural(com.length, "conversa", "conversas")}`
            : `Achado em ${plural(com.length, "conversa", "conversas")}`
        }, em todos os níveis</p>`
      : "";
  const linha = (c, disc) => {
    c = vista(c);
    const a = achados[c.id],
      u = c.ultimo;
    const col = ehColecao(c);
    const quem = a ? "🔎 " : !u ? "" : u.de_titular === 1 ? "Você: " : c.tipo === "grupo" && u.de ? u.de.split(" (")[0] + ": " : "";
    const texto = a ? a.previa : u ? u.previa : "";
    // Coleção: segunda linha diz o que é; no bloco discreto só os badges de relevância dos status (podem importar) ficam.
    const prev =
      disc && col
        ? `<span class="prev">Coleção do aparelho</span>${seloFonte(c.fonte)}`
        : `${col ? seloFonte(c.fonte) : ""}<span class="prev">${esc(quem + texto)}</span>`;
    const badges =
      col && disc
        ? ""
        : `${c.altas ? `<span class="badge alta" title="${c.altas} itens de relevância alta">${c.altas}</span>` : ""}${c.medias ? `<span class="badge media" title="${c.medias} itens de relevância média">${c.medias}</span>` : ""}`;
    return `<button class="conv${disc ? " disc" : ""}${S.conv === c.id ? " sel" : ""}${col ? " colecao" : ""}" data-id="${c.id}">
      ${col ? `<div class="avatar av-col">${esc(c.icone || "▦")}</div>` : avatar(c.nome, c.foto, c.tipo === "grupo")}
      <div class="corpo">
        <div class="l1"><span class="nome">${esc(c.nome)}</span><span class="data">${col && disc ? "" : diaCurto(u?.ts)}</span></div>
        <div class="l2">${prev}${a && a.n > 1 ? `<span class="badge" title="${a.n} mensagens com a busca">${a.n}</span>` : ""}${badges}</div>
      </div></button>`;
  };
  // Coleções do aparelho e status (stories) ficam em blocos recolhíveis e discretos, como em Conversas, para não afogar as conversas.
  const cols = convs.filter(ehColecao);
  const stat = convs.filter((c) => !ehColecao(c) && c.tipo === "status");
  const resto = convs.filter((c) => !ehColecao(c) && c.tipo !== "status");
  const bloco = (nome, rotulo, linhas) => {
    if (!linhas.length) return { html: "", aberto: false };
    const pref = ler("bloco:" + nome);
    const auto = nome === "colecoes" ? FONTES().length <= 1 : false; // status começa sempre recolhido
    const aberto = (pref ? pref === "abertas" : auto) || !!q || (nome === "status" && S.tipoLista === "status") || linhas.some((c) => c.id === S.conv);
    return {
      aberto,
      html: `<button type="button" class="col-cab" data-bloco="${nome}" aria-expanded="${aberto}"><svg class="seta" width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3"><path d="m9 6 6 6-6 6"/></svg><span class="rot">${rotulo}</span><span class="qt">${linhas.length}</span></button>${aberto ? linhas.map((c) => linha(c, true)).join("") : ""}`,
    };
  };
  const bc = bloco("colecoes", "Coleções do aparelho", cols);
  const bs = bloco("status", "Status (stories)", stat);
  $("#lista").innerHTML =
    aviso +
    resumo +
    bc.html +
    bs.html +
    ((bc.aberto || bs.aberto) && resto.length ? `<div class="col-sep"></div>` : "") +
    (resto.map((c) => linha(c, false)).join("") ||
      (cols.length || stat.length ? "" : `<p class="pequeno" style="padding:20px;text-align:center">Nenhuma conversa encontrada.</p>`));
}
