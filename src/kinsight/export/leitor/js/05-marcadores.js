/* ─── Marcadores do analista (página Análise): nome e cor de cada um vêm no cabeçalho ─── */
const marcador = (nome) => infoAnalista().find((m) => m.nome === nome);
// Texto legível sobre a cor do marcador (pela luminância, como na interface do kinsight).
function corTextoMarc(c) {
  const n = parseInt(String(c || "").slice(1), 16);
  if (Number.isNaN(n)) return "#000";
  return (0.299 * ((n >> 16) & 255) + 0.587 * ((n >> 8) & 255) + 0.114 * (n & 255)) / 255 < 0.6 ? "#fff" : "#000";
}
// `idItem`: com ele (e podendo editar) o chip ganha o × que tira o marcador daquela mensagem.
function chipMarc(nome, idItem) {
  const m = marcador(nome),
    c = m?.cor || "#B4B4F0",
    x =
      idItem != null && (podeEditar() || podeMarcarLocal())
        ? `<button class="marca-x" data-tirar-marc="${esc(nome)}" data-id="${idItem}" title="Tirar o marcador desta mensagem" aria-label="Tirar o marcador ${esc(nome)}">×</button>`
        : "";
  return `<span class="marca" style="background:${esc(c)};color:${corTextoMarc(c)}" title="Marcador do analista${m?.comentario ? ": " + esc(m.comentario) : ""}">${esc(nome)}${x}</span>`;
}
function marcasHtml(it) {
  const chips = [
    ...(V("marcadores") ? analistaDe(it).map((n) => chipMarc(n, it.id)) : []),
    ...(V("minhas_marcas") ? marcasLocaisDe(it).map((m) => chipMarcaLocal(m, it.id)) : []),
  ];
  return chips.length ? `<div class="marcas">${chips.join("")}</div>` : "";
}
// Pacote: os marcadores com os seus itens, no topo da lista de conversas (recolhido; cada item leva à mensagem).
function painelMarcadores() {
  if (VIVO) return TEM("marcadores") ? painelMarcadoresVivo() : ""; // ao vivo: itens vêm do servidor (05-marcadores-edicao.js)
  const ms = infoAnalista().filter((m) => m.itens?.length);
  if (VIVO || !ms.length || !TEM("marcadores")) return "";
  const total = new Set(ms.flatMap((m) => m.itens)).size;
  const grupos = ms
    .map((m) => {
      const itens = m.itens
        .map((id) => {
          const p = porId.get(id) || itemFrag(id);
          if (!p) return "";
          return `<li class="pm-item" data-ir="${id}" title="Abrir na conversa, nesta mensagem"><span class="pm-quando">${dataBr(p.it.ts)} ${hora(p.it.ts)}</span><span class="pm-conv">${esc(p.c.nome || "")}</span><span class="pm-id">#${id}</span><span class="pm-prev">${esc(previa(p.it))}</span></li>`;
        })
        .join("");
      return `<div class="pm-grupo"><div class="pm-cab">${chipMarc(m.nome)}<span class="pequeno">${m.n} ${m.n === 1 ? "item" : "itens"}</span></div>${m.comentario ? `<div class="pm-coment">${esc(m.comentario)}</div>` : ""}<ul>${itens}</ul></div>`;
    })
    .join("");
  return `<details class="painel-marc"><summary><b>Marcadores do analista</b> <span class="pequeno">${ms.length} ${ms.length === 1 ? "marcador" : "marcadores"} · ${total} ${total === 1 ? "item" : "itens"}</span></summary>${grupos}</details>`;
}
// Depois de adotar, apagar ou restaurar: o painel do pacote é refeito (e some se não sobrou marcador do analista), mantendo-o aberto.
function atualizarPainelPacote() {
  if (VIVO) return;
  const atual = document.querySelector("details.painel-marc");
  const aberto = !!atual?.open;
  atual?.remove();
  const html = painelMarcadores();
  if (!html) return;
  $(".busca")?.insertAdjacentHTML("beforebegin", html);
  if (aberto) document.querySelector("details.painel-marc").open = true;
}

/* ─── Comentário do analista (revisoes.nota; o mesmo campo da nota no Explorador) ─── */
// Gravado em UTC (…Z); mostrado no horário local de quem lê.
const quando = (ts) => {
  if (!ts) return "";
  const d = new Date(ts);
  if (isNaN(d)) return `${dataBr(ts)} ${ts.slice(11, 16)}`;
  const p2 = (n) => String(n).padStart(2, "0");
  return `${p2(d.getDate())}/${p2(d.getMonth() + 1)}/${d.getFullYear()} ${p2(d.getHours())}:${p2(d.getMinutes())}`;
};
function comentHtml(it) {
  if (!V("coment")) return "";
  if (S.editando === it.id) {
    return `<div class="coment editando" data-coment="${it.id}"><div class="rot">Comentário do analista</div>
      <textarea rows="3" maxlength="5000" placeholder="Escreva o comentário sobre esta mensagem">${esc(it.coment?.texto || "")}</textarea>
      <div class="acoes"><button data-csalvar>Salvar</button><button data-ccancelar>Cancelar</button>${it.coment ? `<button data-capagar>Apagar</button>` : ""}<span class="pequeno">Fica gravado no caso e na auditoria.</span></div></div>`;
  }
  if (it.coment) {
    return `<div class="coment" data-coment="${it.id}"><div class="rot">Comentário do analista${it.coment.por ? ` · ${esc(it.coment.por)}` : ""}${it.coment.em ? ` · ${quando(it.coment.em)}` : ""}${podeEditar() ? ` <button class="cedit" data-ceditar>editar</button>` : ""}</div><div class="tx">${esc(it.coment.texto)}</div></div>`;
  }
  return "";
}
// Ao lado do balão (como o botão de reação do WhatsApp), para não cobrir a hora; nos avisos centrais, abaixo.
function botaoComent(it, central) {
  if (!V("coment") || !podeEditar() || it.coment || S.editando === it.id) return "";
  return `<div class="${central ? "coment-novo" : "coment-lado"}" data-coment="${it.id}"><button data-ceditar title="Comentar esta mensagem">💬${central ? " Comentar" : ""}</button></div>`;
}
async function salvarComent(caixa, texto) {
  const id = +caixa.dataset.coment,
    it = achar(id)?.it;
  caixa.querySelectorAll("button, textarea").forEach((b) => (b.disabled = true));
  try {
    await api("PUT", `/audios/${id}/revisao`, { nota: texto || null });
    if (texto)
      it.coment = {
        texto,
        por: USUARIO?.login,
        em: new Date().toISOString().slice(0, 19) + "Z",
      };
    else delete it.coment;
    S.editando = null;
    manterRolagem(renderMensagens);
    toast(texto ? "Comentário salvo." : "Comentário apagado.");
  } catch (e) {
    falhaAcao(e);
    caixa.querySelectorAll("button, textarea").forEach((b) => (b.disabled = false));
  }
}
function limparAqui() {
  const c = CONV.get(S.conv);
  if (c) for (const it of c.itens) S.selecao.delete(it.id);
  guardarSel();
}
function relEfetiva(it) {
  if (!it.ia) return -1;
  if (it.ia.triagem === "descartado") return 0;
  if (it.ia.triagem === "ajustado" && it.rev?.rel != null) return it.rev.rel;
  return it.ia.rel;
}
// Casador da busca aberta (um por texto digitado; null = busca vazia).
let casadorCache = ["", null];
function casadorDaBusca() {
  if (casadorCache[0] !== S.busca) casadorCache = [S.busca, casadorBusca(S.busca)];
  return casadorCache[1];
}
// A busca só destaca: nenhuma mensagem some por causa dela. O nível de relevância esconde o que está abaixo dele,
// mas um acerto da busca aparece sempre (e o que o analista foi buscar pelo irPara, em S.revelar).
// Ao vivo os textos enormes chegam cortados (e.total = tamanho inteiro): quem responde pelo resto é o servidor.
function buscarNoCortado() {
  const q = S.busca,
    c = CONV.get(S.conv);
  if (!VIVO || !q || !c || S.noCortado?.q === q) return;
  if (!c.itens.some((it) => it.anexos?.some((a) => a.extr?.some((e) => e.total)))) return;
  const achado = (S.noCortado = { q, ids: new Set() });
  api("GET", `/audios/acertos-cortados?q=${encodeURIComponent(q)}`)
    .then((r) => {
      if (S.noCortado !== achado || S.busca !== q || !r.itens.length) return;
      achado.ids = new Set(r.itens);
      LISTADOS = null;
      renderMensagens();
      atualizarNav();
      if (S.buscaIdx < 0) irAcerto(1);
    })
    .catch(falhaAcao);
}
function ehAcerto(it) {
  if (S.busca && S.noCortado?.q === S.busca && S.noCortado.ids.has(it.id)) return true;
  const casa = casadorDaBusca();
  return !!casa && casa(conteudoTexto(it) + " " + (it.ia?.resumo || ""));
}
// Os filtros se somam (E): o marcador escolhido e o nível de relevância valem juntos. Sem filtro de marcador, o acerto da busca
// aparece mesmo abaixo do nível; com ele, não: "marcador X + Alta" nunca traz mensagem de relevância menor.
function visivel(it) {
  if (S.revelar.has(it.id)) return true;
  if (!passaMarcador(it)) return false;
  if (S.relMin > 0 && relEfetiva(it) < S.relMin) return filtroMarcAtivo() ? false : ehAcerto(it);
  return true;
}
// Acertos da busca na conversa aberta, na ordem da conversa (só os que estão na tela).
function acertos() {
  const c = CONV.get(S.conv);
  return c && S.busca ? vistos(c).acertos() : [];
}
// O que aparece na conversa (filtros de relevância, coleção, revelados), em índices de c.itens. Calculado a cada desenho e
// guardado: com a conversa em janela, o DOM não diz mais o que "está na lista" (só uma parte está desenhada).
let LISTADOS = null;
const naLista = (c, it) => (!ehColecao(c) || passaColecao(it)) && visivel(it);
function calcularVis(c) {
  const pos = [];
  c.itens.forEach((it, k) => {
    if (naLista(c, it)) pos.push(k);
  });
  let ac = null;
  LISTADOS = {
    c,
    pos,
    acertos: () => (ac ||= pos.map((k) => c.itens[k]).filter(ehAcerto)),
  };
  return LISTADOS;
}
const vistos = (c) => (LISTADOS?.c === c ? LISTADOS : calcularVis(c));
// Contorna os acertos, destaca o atual e atualiza o contador "2/12" e o aviso de termo ignorado.
function marcarAcertos() {
  document.querySelectorAll("#msgs .acerto").forEach((e) => e.classList.remove("acerto", "acerto-atual"));
  const l = acertos();
  if (S.buscaIdx >= l.length) S.buscaIdx = l.length - 1;
  l.forEach((it, k) => document.getElementById("i" + it.id)?.classList.add("acerto", ...(k === S.buscaIdx ? ["acerto-atual"] : [])));
  const info = S.busca ? (l.length ? `${S.buscaIdx >= 0 ? S.buscaIdx + 1 + "/" : ""}${l.length}` : "nenhum acerto") : "";
  for (const id of ["buscaInfo", "buscaInfoM"]) if ($("#" + id)) $("#" + id).textContent = info;
  const ign = S.busca ? analisar(S.busca).ignorados : [];
  const aviso = $("#buscaAviso");
  if (aviso) {
    aviso.textContent = ign.length ? `ignorado: ${ign.map((t) => `“${t}”`).join(", ")}` : "";
    aviso.hidden = !ign.length;
  }
  document.querySelectorAll(".busca-nav").forEach((e) => (e.hidden = !S.busca));
}
// d = +1 / -1 anda pelos acertos (dando a volta); sem indicação anterior, +1 vai ao primeiro.
function irAcerto(d) {
  const l = acertos();
  if (!l.length) return;
  S.buscaIdx = S.buscaIdx < 0 ? (d > 0 ? 0 : l.length - 1) : (S.buscaIdx + d + l.length) % l.length;
  marcarAcertos();
  irPara(l[S.buscaIdx].id);
}

// "9 de 14" ao lado do seletor: mensagens da conversa aberta que alcançam o nível, de todas (some em "Tudo").
function atualizarContNivel() {
  const el = $("#relCont");
  if (!el) return;
  const c = CONV.get(S.conv);
  if (!c || !S.relMin) {
    el.textContent = "";
    return;
  }
  const base = ehColecao(c) ? c.itens.filter(passaColecao) : c.itens;
  el.textContent = `${base.filter((it) => relEfetiva(it) >= S.relMin).length} de ${base.length}`;
}
const ehIdItem = (e) => /^i\d+$/.test(e.id);
/* ─── Manter o lugar da leitura ───
   Redesenhar (filtro, Exibir, marcador, comentário) não pode tirar o analista de onde estava. A referência é a mensagem na
   linha de leitura (um terço da altura); a rolagem em pixels não serve, porque o que está acima muda de altura. */
// soTopo (abrir mais mensagens nas pontas): a primeira visível no topo. Senão o acerto ou o relevante atual valem só se estiverem
// na tela (quem navegou e depois rolou está lendo outra coisa). y é a posição na janela do navegador, para a barra poder crescer.
function ancoraDaTela(soTopo) {
  const box = $("#msgs");
  if (!box) return null;
  const caixa = box.getBoundingClientRect();
  const naTela = (e) => {
    const r = e?.getBoundingClientRect();
    return !!r && r.bottom > caixa.top && r.top < caixa.bottom;
  };
  let el = null;
  if (!soTopo) {
    el = box.querySelector(".acerto-atual");
    if (!naTela(el) && S.navIdx >= 0) {
      const r = relevantes()[S.navIdx];
      el = r && document.getElementById("i" + r.id);
    }
    if (!naTela(el)) el = null;
  }
  if (!el) {
    const linha = caixa.top + (soTopo ? 0 : box.clientHeight / 3);
    const itens = [...box.querySelectorAll('[id^="i"]')].filter(ehIdItem);
    el = itens.find((e) => e.getBoundingClientRect().bottom > linha) || itens.at(-1);
  }
  return el ? { id: +el.id.slice(1), y: el.getBoundingClientRect().top } : null;
}
// Depois de redesenhar: leva a mesma mensagem (ou a vizinha mais próxima que continua na conversa) ao mesmo ponto da tela.
let soltarAncora = null;
function restaurarAncora(ancora) {
  soltarAncora?.();
  const c = CONV.get(S.conv);
  const box = $("#msgs");
  if (!ancora || !c || !box) return;
  const v = vistos(c);
  const ficam = new Set(v.pos.map((k) => c.itens[k].id));
  const id = vizinhaMaisProxima(
    c.itens.map((it) => it.id),
    ancora.id,
    (i) => ficam.has(i),
  );
  if (id == null) return;
  if (!document.getElementById("i" + id)) {
    // Ficou fora da janela desenhada (o filtro estreito mostrava mais longe do que ela alcança): desenha em volta dele.
    const [pa, pb] = janelaAoRedor(
      v.pos,
      c.itens.findIndex((it) => it.id === id),
      JANELA.lado,
    );
    S.jan = limitesJanela(v.pos, c.itens.length, pa, pb);
    renderMensagens();
  }
  const repor = () => {
    const el = document.getElementById("i" + id);
    if (el) box.scrollTop += el.getBoundingClientRect().top - ancora.y;
  };
  repor();
  // imagens que terminam de carregar depois mudam a altura do que está acima: repõe até o analista mexer na rolagem
  const t0 = Date.now();
  const aoCarregar = (e) => {
    if (mexeuEm > t0) soltarAncora?.();
    else if (e.target.matches?.("img, video")) repor();
  };
  const fim = setTimeout(() => soltarAncora?.(), 2000);
  box.addEventListener("load", aoCarregar, true);
  soltarAncora = () => {
    clearTimeout(fim);
    box.removeEventListener("load", aoCarregar, true);
    soltarAncora = null;
  };
}
function manterRolagem(fn) {
  const ancora = ancoraDaTela();
  fn();
  restaurarAncora(ancora);
}
// Entrar e sair da seleção só troca classes: redesenhar a conversa aqui fazia perder o lugar.
function aplicarSelecao() {
  const el = $("#msgs");
  if (!el) return;
  manterRolagem(() => {
    el.classList.toggle("selecionando", S.selecionando);
    el.querySelectorAll("[data-sel]").forEach((n) => n.classList.toggle("marcado", S.selecao.has(+n.dataset.sel)));
    atualizarCopia();
  });
}
function alternarSelecao(ln) {
  const id = +ln.dataset.sel;
  if (S.selecao.has(id)) S.selecao.delete(id);
  else S.selecao.add(id);
  guardarSel();
  const box = $("#msgs");
  const antes = box.getBoundingClientRect().top;
  ln.classList.toggle("marcado", S.selecao.has(id));
  atualizarCopia();
  box.scrollTop += box.getBoundingClientRect().top - antes; // a barra pode ganhar uma linha (Marcador ▾)
}

function renderMensagens() {
  const c = CONV.get(S.conv);
  const el = $("#msgs");
  const v = calcularVis(c);
  const [pa, pb] = janelaAtual(c, v);
  let h = "",
    dia = null,
    anterior = null;
  const col = ehColecao(c);
  if (RECORTE) h += recorteHtml("recorte-msg");
  h += legendaLadoHtml(c);
  // Só a janela é desenhada. Começa logo depois do último item que ficou de fora (a lacuna dos escondidos entre os dois vale).
  if (pa > 0) h += maisHtml(-1, pa);
  const de = pa > 0 ? v.pos[pa - 1] + 1 : 0,
    ate = pb < v.pos.length ? v.pos[pb] : c.itens.length;
  for (let k = de; k < ate; k++) {
    const it = c.itens[k];
    if (it.omit_antes) {
      h += lacunaHtml(it.omit_antes);
      anterior = null;
    }
    if (col && !passaColecao(it)) continue;
    if (!visivel(it)) {
      anterior = null; // o que sumiu quebra a sequência do mesmo autor
      continue;
    }
    const d = (it.ts || "").slice(0, 10);
    if (d !== dia) {
      h += `<div class="dia"><span>${diaLongo(it.ts)}</span></div>`;
      dia = d;
      anterior = null;
    }
    const central = it.tipo === "ligacao" || it.tipo === "sistema";
    const chave = central ? null : `${it.de_titular}|${autor(it)}${col ? "|" + it.conv?.id : ""}`;
    h += itemHtml(it, c, !central && chave !== anterior);
    anterior = chave;
  }
  if (pb < v.pos.length) h += maisHtml(1, v.pos.length - pb);
  else if (c.omit_fim) h += lacunaHtml(c.omit_fim);
  el.innerHTML = h || `<div class="central"><span class="pill">Nenhum item com esses filtros.</span></div>`;
  el.classList.toggle("selecionando", S.selecionando);
  // Último balão de cada sequência do mesmo autor: no celular é ele que leva o "rabinho", como no iPhone.
  for (const ln of el.querySelectorAll(".linha")) {
    const prox = ln.nextElementSibling;
    if (!prox || !prox.classList.contains("linha") || prox.classList.contains("primeira")) ln.classList.add("ultima");
  }
  waAudios(el);
  observarPontas(el);
  marcarPessoa();
  marcarAcertos();
  atualizarContNivel();
  atualizarContMarc();
  atualizarCopia();
}

// Janela atual em posições de LISTADOS.pos; a primeira vez abre no começo da conversa. S.jan (limites em c.itens) só muda
// por escolha do analista (rolar, saltar): o que o filtro acrescenta para dar o mínimo vale só para o desenho, senão voltar de
// "Alta" para "Tudo" abriria a conversa inteira.
function janelaAtual(c, v) {
  if (!S.jan) S.jan = limitesJanela(v.pos, c.itens.length, 0, Math.min(v.pos.length, JANELA.inicial));
  return recortarJanela(v.pos, S.jan[0], S.jan[1], JANELA.minimo);
}
// Aviso na ponta da janela: o que ficou de fora e como chegar lá (rolar até aqui abre mais sozinho).
function maisHtml(dir, n) {
  const t = n === 1 ? "mensagem" : "mensagens";
  return dir < 0
    ? `<div class="mais-msgs" data-mais="-1"><span>▲ ${n} ${t} anteriores</span><button data-jan="mais-">Mostrar mais</button><button data-jan="inicio">Ir ao início</button></div>`
    : `<div class="mais-msgs" data-mais="1"><span>▼ ${n} ${t} seguintes</span><button data-jan="mais+">Mostrar mais</button><button data-jan="fim">Ir ao fim</button></div>`;
}
let observadorPontas = null;
function observarPontas(box) {
  observadorPontas?.disconnect();
  observadorPontas = null;
  if (!window.IntersectionObserver) return;
  const pontas = box.querySelectorAll(".mais-msgs");
  if (!pontas.length) return;
  observadorPontas = new IntersectionObserver(
    (es) => {
      const e = es.find((x) => x.isIntersecting);
      if (e) moverJanela(+e.target.dataset.mais);
    },
    { root: box, rootMargin: "1200px 0px" },
  );
  pontas.forEach((p) => observadorPontas.observe(p));
}
// Abre mais mensagens na ponta (dir) sem tirar da tela o que se está lendo.
function moverJanela(dir) {
  const c = CONV.get(S.conv);
  if (!c) return;
  const v = vistos(c);
  const [pa, pb] = janelaAtual(c, v);
  const [na, nb] = estenderJanela(v.pos, pa, pb, dir, JANELA.passo, JANELA.maximo);
  if (na === pa && nb === pb) return;
  S.jan = limitesJanela(v.pos, c.itens.length, na, nb);
  const ancora = ancoraDaTela(true);
  renderMensagens();
  restaurarAncora(ancora);
}
// "Ir ao início" / "Ir ao fim": janela na ponta da conversa, rolada até lá.
function irAoExtremo(fim) {
  const c = CONV.get(S.conv);
  if (!c) return;
  const v = vistos(c);
  const n = v.pos.length;
  S.jan = limitesJanela(v.pos, c.itens.length, fim ? Math.max(0, n - JANELA.inicial) : 0, fim ? n : Math.min(n, JANELA.inicial));
  renderMensagens();
  const box = $("#msgs");
  box.scrollTop = fim ? box.scrollHeight : 0;
}

function barraColecao(c) {
  const o = c.origens || {};
  const ops = [
    ["", "Todas"],
    ...Object.keys(ORIGEM_COL)
      .filter((k) => o[k])
      .map((k) => [k, { mensagens: "Mensagens", status: "Status", aparelho: "Aparelho" }[k] + ` (${o[k]})`]),
  ];
  if (S.colOrig && !o[S.colOrig]) S.colOrig = "";
  return (
    `<label>Origem</label><span class="seg" id="segColOrig">${ops.map(([v, r]) => `<button data-colorig="${v}" class="${S.colOrig === v ? "on" : ""}">${esc(r)}</button>`).join("")}</span>` +
    (c.copias
      ? `<button class="btn-barra${S.semCopias ? " on" : ""}" data-semcopias title="O mesmo arquivo (SHA-256) em mais de um lugar aparece uma vez só, no primeiro">${S.semCopias ? "✓ " : ""}Ocultar cópias (${c.copias})</button>`
      : "")
  );
}

function contagem(c) {
  const t = {};
  for (const it of c.itens) t[it.tipo] = (t[it.tipo] || 0) + 1;
  const nomes = {
    texto: "mensagens",
    audio: "áudios",
    imagem: "imagens",
    video: "vídeos",
    documento: "documentos",
    figurinha: "figurinhas",
    ligacao: "ligações",
    sistema: "avisos",
  };
  return Object.entries(t)
    .sort((a, b) => b[1] - a[1])
    .map(([k, n]) => `${n} ${nomes[k] || k}`)
    .join(" · ");
}

function atualizarEndereco(id) {
  if (!VIVO) return;
  const q = new URLSearchParams();
  if (CASO) q.set("caso", CASO);
  if (CEGA) q.set("cega", "1");
  history.replaceState(history.state, "", `/leitor/${id}${q.toString() ? "?" + q : ""}`);
}

// origem: {conv, item, nome} quando se chega pela pessoa num grupo (botão para voltar ao mesmo ponto).
// termo: a busca da lista que levou até aqui (vai para a caixa da conversa, que abre no primeiro acerto); sem ele a caixa vem limpa.
async function abrirConversa(id, alvo, origem, termo) {
  S.origem = origem || null;
  S.busca = termo || "";
  S.conv = id;
  S.revelar.clear();
  S.jan = null; // janela de desenho da conversa: volta ao começo
  S.navIdx = -1;
  S.buscaIdx = -1;
  S.pessoa = null;
  S.selecionando = false;
  S.editando = null;
  S.menuVer = false;
  fecharMenuMarc();
  soltarAncora?.();
  if (celular()) {
    fecharFolha();
    S.info = false; // no celular a conversa abre nas mensagens; a análise fica no botão do topo
    if (!$("#app").classList.contains("em-conversa")) empilhar("conv");
  }
  $("#app").classList.add("em-conversa");
  renderLista();
  $("#chat").innerHTML = `<div class="carregando">Carregando a conversa…</div>`;
  let c;
  try {
    c = await carregarConversa(id);
  } catch (e) {
    return falha(e);
  }
  if (S.conv !== id) return;
  atualizarEndereco(id);
  $("#chat").innerHTML = `
    <div class="chat-topo">
      <button class="iconbtn voltar" data-voltar title="Voltar">${ICON.chevron}</button>
      ${ehColecao(c) ? `<div class="avatar p av-col">${esc(c.icone || "▦")}</div>` : avatar(c.nome, c.foto, c.tipo === "grupo", "avatar p")}
      <div class="grow" data-info><div class="nome">${esc(c.nome)}</div><div class="sub">${ehColecao(c) ? seloFonte(c.fonte) : ""}${esc([c.sub, c.conta ? "conta " + c.conta : "", contagem(c)].filter(Boolean).join(" · "))}</div></div>
      ${S.origem ? `<button class="btn-barra" data-volta-origem title="Voltar a ${esc(S.origem.nome)}, na mesma mensagem">↩ ${esc(S.origem.nome)}</button>` : ""}
      <button class="iconbtn${S.info ? " ativo" : ""}" data-info title="Análise da conversa">${ICON.info}</button>
    </div>
    <div class="barra${S.selecionando || S.selecao.size ? " com-sel" : ""}">
      <div class="ios-folha-cab"><span>Ajustes da conversa</span><button data-ios-fechar>OK</button></div>
      ${
        TEM("ia") || filtroMarcDisponivel() || ehColecao(c)
          ? `<span class="filtros-caixa"><button class="btn-barra btn-filtros" data-menufiltros aria-haspopup="true" aria-expanded="false" title="Relevância, marcador e análise da IA">Filtros ▾</button><div class="menu-filtros" id="menuFiltros" hidden>`
          : ""
      }
      ${
        TEM("ia")
          ? `<label>Relevância</label>
      <span class="seg" id="segRel">${[
        [0, "Tudo"],
        [1, "Baixa+"],
        [2, "Média+"],
        [3, "Alta"],
      ]
        .map(([v, r]) => `<button data-relmin="${v}" class="${S.relMin === v ? "on" : ""}">${r}</button>`)
        .join("")}</span><span class="rel-cont" id="relCont" title="Mensagens que alcançam o nível, de todas as da conversa"></span>`
          : ""
      }
      ${filtroMarcDisponivel() ? filtroMarcHtml() : ""}
      ${ehColecao(c) ? barraColecao(c) : ""}
      ${
        TEM("ia")
          ? `<label class="b-obs">Análise da IA</label>
      <span class="seg b-obs" id="segObs">${[
        ["todas", "Abertas"],
        ["relevantes", "Média+"],
        ["fechadas", "Fechadas"],
      ]
        .map(([v, r]) => `<button data-obsm="${v}" class="${S.obs === v ? "on" : ""}">${r}</button>`)
        .join("")}</span>`
          : ""
      }
      ${TEM("ia") || filtroMarcDisponivel() || ehColecao(c) ? `</div></span><span class="chips-filtro" id="chipsFiltro"></span>` : ""}
      <span class="ver-caixa"><button class="btn-barra" data-menuver title="O que aparece nos balões (e na cópia para o Word)">Exibir ▾</button><div class="menu-ver" id="menuVer" hidden></div></span>
      <button class="btn-barra" data-selecionar title="Escolher as mensagens que vão para a cópia">Selecionar</button>
      ${podeMarcar() ? `<button class="btn-barra" data-menumarc disabled title="Pôr ou tirar marcadores das mensagens selecionadas (teclas 1 a 0; Alt ou Shift tira)">Marcador ▾</button>` : ""}
      <span class="mais-caixa"><button class="btn-barra btn-mais" data-menumais aria-haspopup="true" aria-expanded="false" title="Copiar para o Word, salvar em PDF ou exportar">⋯</button><div class="menu-mais" id="menuMais" hidden>
      <button class="btn-barra prim" data-copiar title="Copiar com cara de WhatsApp para colar no Word">Copiar para o Word</button>
      <button class="btn-barra" data-pdf title="Salvar em PDF as mensagens selecionadas (ou a conversa, com os filtros e as camadas do Exibir), com capa, hash e numeração de páginas">Salvar em PDF</button>
      ${podeEditar() ? `<button class="btn-barra" data-exportar title="Gerar um pacote para entregar (abre no navegador, sem o kinsight), escolhendo o que vai">Exportar…</button>` : ""}
      </div></span>
      <input type="search" id="buscaMsg" placeholder="Buscar nesta conversa" value="${esc(S.busca)}" title="Enter vai ao próximo acerto, Shift+Enter ao anterior, Esc limpa">
      <span class="busca-nav" hidden><span id="buscaInfo"></span><button data-bnav="-1" title="Acerto anterior (Shift+Enter)">▲</button><button data-bnav="1" title="Próximo acerto (Enter)">▼</button></span>
      <span class="aviso-busca-barra" id="buscaAviso" hidden></span>
      <span class="nav"${TEM("ia") ? "" : " hidden"}><span id="navInfo"></span><button data-nav="-1" title="Item relevante anterior">▲</button><button data-nav="1" title="Próximo item relevante">▼</button></span>
    </div>
    <div class="barra-pessoa" id="barraPessoa" hidden></div>
    <div class="mensagens" id="msgs"></div>
    <div class="ios-rodape">
      <div class="aviso-filtro-m" id="avisoFiltroM"></div>
      <div class="ios-normal">
        <button class="ios-bt" data-ios-ajustes title="Relevância, Exibir, Selecionar e Copiar para o Word">${ICON.ajustes}</button>
        <input type="search" id="buscaMsgM" placeholder="Buscar nesta conversa" value="${esc(S.busca)}" enterkeyhint="search">
        <span class="ios-nav busca-nav" hidden><button class="ios-bt" data-bnav="-1" title="Acerto anterior">${ICON.cima}</button><span id="buscaInfoM"></span><button class="ios-bt" data-bnav="1" title="Próximo acerto">${ICON.baixo}</button></span>
        <span class="ios-nav"${TEM("ia") ? "" : " hidden"}><button class="ios-bt" data-nav="-1" title="Item relevante anterior">${ICON.cima}</button><span id="navInfoM"></span><button class="ios-bt" data-nav="1" title="Próximo item relevante">${ICON.baixo}</button></span>
      </div>
      <div class="ios-sel">
        <button class="ios-txt" data-ios-selfim>Cancelar</button>
        <span id="iosSelN"></span>
        ${podeMarcar() ? `<button class="ios-txt" data-menumarc disabled>Marcador</button>` : ""}
        ${podeEditar() ? `<button class="ios-txt" data-exportar>Exportar</button>` : ""}
        <button class="ios-txt forte" data-copiar>Copiar</button>
      </div>
    </div>`;
  renderMensagens();
  renderInfo(c);
  if (alvo) irPara(alvo);
  else if (S.busca) irAcerto(1);
  else $("#msgs").scrollTop = 0;
  atualizarNav();
  buscarNoCortado();
}

// ★ Relevantes: sem busca, todos os de nível 2 ou mais na tela; com busca ativa, só os que também são acertos.
function relevantes() {
  const c = CONV.get(S.conv);
  if (!c) return [];
  const piso = Math.max(2, S.relMin);
  return vistos(c)
    .pos.map((k) => c.itens[k])
    .filter((it) => relEfetiva(it) >= piso && (!S.busca || ehAcerto(it)));
}
function atualizarNav() {
  const el = $("#navInfo");
  if (!el) return;
  const n = relevantes().length;
  const pos = S.navIdx >= 0 ? S.navIdx + 1 + "/" : "";
  el.textContent = n ? `${pos}${n} relevantes${S.busca ? " entre os acertos" : ""}` : S.busca ? "nenhum acerto relevante" : "";
  const m = $("#navInfoM");
  if (m) m.textContent = n ? `${pos}${n}` : "";
}

// Última vez que o analista rolou as mensagens com a mão (roda, dedo ou teclado)
let mexeuEm = 0;
for (const ev of ["wheel", "touchmove", "pointerdown"])
  document.addEventListener(ev, (e) => e.target.closest?.("#msgs") && (mexeuEm = Date.now()), { capture: true, passive: true });
document.addEventListener(
  "keydown",
  (e) => !e.altKey && ["PageUp", "PageDown", "ArrowUp", "ArrowDown", "Home", "End", " "].includes(e.key) && (mexeuEm = Date.now()),
  true,
);
function irPara(id) {
  const p = achar(id) || itemFrag(id);
  if (!p) return;
  if (p.c.id !== S.conv) {
    abrirConversa(p.c.id, id);
    return;
  }
  let redesenhou = false;
  if (!document.getElementById("i" + id)) {
    redesenhou = true;
    // Fora da janela (ou escondido pelo filtro): revela e desenha uma janela em volta dele.
    const c = CONV.get(S.conv);
    if (!naLista(c, p.it)) S.revelar.add(id);
    const v = calcularVis(c);
    const [pa, pb] = janelaAoRedor(v.pos, c.itens.indexOf(p.it), JANELA.lado);
    S.jan = limitesJanela(v.pos, c.itens.length, pa, pb);
    renderMensagens();
  }
  if (!document.getElementById("i" + id)) return;
  const box = $("#msgs");
  // Sempre o elemento de agora: abrir mais mensagens nas pontas da janela redesenha a lista e troca os nós.
  const centrar = (behavior) => {
    const el = document.getElementById("i" + id);
    if (!el) return;
    const r1 = el.getBoundingClientRect(),
      r0 = box.getBoundingClientRect();
    box.scrollTo({
      top: box.scrollTop + r1.top - r0.top - box.clientHeight / 2 + Math.min(r1.height, box.clientHeight) / 2,
      behavior,
    });
  };
  centrar(redesenhou ? "auto" : "smooth"); // janela nova: o alvo está a milhares de pixels, sem animação
  setTimeout(() => {
    centrar("auto"); // imagens carregadas no caminho mudam a altura
    piscar();
  }, 700);
  // e as que terminam depois disso também, até o analista mexer na rolagem
  const t0 = Date.now();
  const recentrar = (e) => {
    if (Date.now() - t0 > 4000 || mexeuEm > t0) box.removeEventListener("load", recentrar, true);
    else if (e.target.matches?.("img, video")) centrar("auto");
  };
  box.addEventListener("load", recentrar, true);
  setTimeout(() => box.removeEventListener("load", recentrar, true), 4000);
  const piscar = () => {
    const el = document.getElementById("i" + id);
    if (!el) return;
    el.classList.remove("flash");
    void el.offsetWidth;
    el.classList.add("flash");
  };
  piscar();
  if (matchMedia("(max-width: 900px)").matches && S.info) {
    S.info = false;
    $("#app").classList.remove("info-aberto");
  }
}
