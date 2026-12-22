/* ─── Eventos ─── */
document.addEventListener("click", (e) => {
  const t = e.target;
  if (cliqueCelular(t)) return;
  // Ctrl (⌘ no Mac) + clique seleciona sem entrar no modo Selecionar.
  if ((e.ctrlKey || e.metaKey) && !celular()) {
    const ln = t.closest("#msgs [data-sel]");
    if (ln && !t.closest("audio, video, a, button, summary, textarea, input, .obs, .coment, .citacao, [data-privada]")) {
      e.preventDefault();
      alternarSelecao(ln);
      return;
    }
  }
  if (t.closest("[data-fcopia]")) {
    t.closest(".copia-manual").remove();
    return;
  }
  if (S.menuVer && !t.closest(".menu-ver, [data-menuver]")) {
    // um só painel aberto: abrir Filtros ou Mais fecha o Exibir (antes ficavam um sobre o outro)
    S.menuVer = false;
    renderMenuVer();
  }
  if (t.closest("[data-menufiltros]")) {
    const m = $("#menuFiltros");
    if (m) abrirMenuFiltros(m.hidden);
    return;
  }
  if (t.closest("[data-tirar-rel]")) {
    $('#segRel [data-relmin="0"]')?.click();
    return;
  }
  if (t.closest("[data-tirar-marc]")) {
    S.marcF = { modo: "todos", nomes: [] };
    refazerPorFiltroMarc();
    return;
  }
  if (!t.closest(".filtros-caixa, .menu-marc, .modal")) fecharMenuFiltros();
  if (t.closest("[data-menumais]")) {
    const m = $("#menuMais");
    if (m) abrirMenuMais(m.hidden);
    return;
  }
  if (!t.closest(".menu-mais")) fecharMenuMais();
  if (t.closest("[data-menuver]")) {
    S.menuVer = !S.menuVer;
    renderMenuVer();
    return;
  }
  const vk = t.closest("[data-ver]");
  if (vk) {
    S.ver[vk.dataset.ver] = vk.checked;
    aplicarVer();
    return;
  }
  const pr = t.closest("[data-preset]");
  if (pr) {
    for (const [k] of VER) S.ver[k] = pr.dataset.preset === "tudo";
    aplicarVer();
    return;
  }
  if (S.menuVer && !t.closest(".menu-ver")) {
    S.menuVer = false;
    renderMenuVer();
  }
  if (t.closest("[data-exportar]")) {
    fecharMenuMais();
    exportar();
    if (celular()) fecharFolha();
    return;
  }
  const jan = t.closest("[data-jan]");
  if (jan) {
    const k = jan.dataset.jan;
    if (k === "inicio" || k === "fim") irAoExtremo(k === "fim");
    else moverJanela(k === "mais+" ? 1 : -1);
    return;
  }
  if (t.closest("[data-selecionar]")) {
    if (S.selecionando && selecionadasAqui(CONV.get(S.conv))) limparAqui();
    else S.selecionando = !S.selecionando;
    if (celular()) fecharFolha();
    aplicarSelecao();
    return;
  }
  const cp = t.closest("[data-copiar]");
  if (cp) {
    Promise.resolve(copiarWord(cp)).finally(fecharMenuMais); // o menu fica aberto enquanto o botão diz "Preparando…"
    if (celular()) fecharFolha();
    return;
  }
  const pdf = t.closest("[data-pdf]");
  if (pdf) {
    Promise.resolve(salvarPdf(pdf)).finally(fecharMenuMais);
    return;
  }
  const ce = t.closest("[data-ceditar]");
  if (ce) {
    S.editando = +ce.closest("[data-coment]").dataset.coment;
    manterRolagem(renderMensagens);
    document.querySelector(".coment.editando textarea")?.focus();
    return;
  }
  if (t.closest("[data-ccancelar]")) {
    S.editando = null;
    manterRolagem(renderMensagens);
    return;
  }
  const cs = t.closest("[data-csalvar]");
  if (cs) {
    const cx = cs.closest("[data-coment]");
    salvarComent(cx, cx.querySelector("textarea").value.trim());
    return;
  }
  const ca = t.closest("[data-capagar]");
  if (ca) {
    salvarComent(ca.closest("[data-coment]"), "");
    return;
  }
  if (S.selecionando && !t.closest("audio, video, a, button, summary, textarea, .obs, .coment")) {
    const ln = t.closest("[data-sel]");
    if (ln) {
      alternarSelecao(ln);
      return;
    }
  }
  const conv = t.closest(".conv");
  if (conv) {
    const id = idConv(conv.dataset.id);
    const q = $("#buscaConv").value.trim();
    abrirConversa(id, undefined, undefined, q && S.achados?.[id] ? q : "");
    return;
  }
  const ac = t.closest("[data-abrir-conv]");
  if (ac) {
    const item = ac.dataset.abrirItem ? +ac.dataset.abrirItem : undefined;
    abrirConversa(+ac.dataset.abrirConv, item, {
      conv: S.conv,
      item,
      nome: CONV.get(S.conv)?.nome || "coleção",
    });
    return;
  }
  const co = t.closest("[data-colorig]");
  if (co) {
    S.colOrig = co.dataset.colorig;
    guardar("colOrig", S.colOrig);
    document.querySelectorAll("#segColOrig button").forEach((b) => b.classList.toggle("on", b === co));
    manterRolagem(() => {
      renderMensagens();
      S.navIdx = -1;
      atualizarNav();
    });
    return;
  }
  const sc = t.closest("[data-semcopias]");
  if (sc) {
    S.semCopias = !S.semCopias;
    guardar("semCopias", S.semCopias ? "1" : "0");
    sc.classList.toggle("on", S.semCopias);
    sc.textContent = `${S.semCopias ? "✓ " : ""}Ocultar cópias (${CONV.get(S.conv)?.copias || 0})`;
    manterRolagem(() => {
      renderMensagens();
      S.navIdx = -1;
      atualizarNav();
    });
    return;
  }
  // Menu Tipo e blocos da lista (coleções, status): antes do seletor de fontes e dos chips.
  const tp = t.closest("[data-tipo]");
  if (tp) {
    S.tipoLista = tp.dataset.tipo;
    S.tipoAberto = false;
    guardar("tipo", S.tipoLista);
    renderFiltroLista();
    renderLista();
    return;
  }
  if (t.closest("[data-tipo-btn]")) {
    S.tipoAberto = !S.tipoAberto;
    renderFiltroLista();
    return;
  }
  if (S.tipoAberto) {
    S.tipoAberto = false;
    renderFiltroLista();
  }
  const bl = t.closest("[data-bloco]");
  if (bl) {
    guardar("bloco:" + bl.dataset.bloco, bl.getAttribute("aria-expanded") === "true" ? "recolhidas" : "abertas");
    renderLista();
    return;
  }
  if (t.closest("[data-fsel]")) {
    S.fontesAberto = !S.fontesAberto;
    S.buscaFontes = "";
    S.foco = true;
    renderFiltroFontes();
    return;
  }
  const fch = t.closest("#filtroFontes [data-fonte]");
  if (fch) {
    escolherFonte(+fch.dataset.fonte || 0);
    return;
  }
  if (S.fontesAberto && !t.closest("#filtroFontes")) {
    S.fontesAberto = false;
    renderFiltroFontes();
  }
  const ch = t.closest("#filtroLista .chip");
  if (ch && ch.dataset.marc !== undefined) {
    const n = ch.dataset.marc;
    S.marcLista = S.marcLista.includes(n) ? S.marcLista.filter((x) => x !== n) : [...S.marcLista, n];
    renderFiltroLista();
    renderLista();
    return;
  }
  if (ch) {
    S.filtroLista = ch.dataset.k;
    guardar("filtro", S.filtroLista);
    renderFiltroLista();
    renderLista();
    return;
  }
  if (t.closest("#perg button")) {
    acaoPergunta(t);
    return;
  }
  const tri = t.closest("[data-tri]");
  if (tri) {
    triar(tri);
    return;
  }
  const fe = t.closest("[data-fest]");
  if (fe) {
    decidirFato(fe);
    return;
  }
  const pv = t.closest("[data-privada]");
  if (pv) {
    const ln = pv.closest("[data-sel]");
    abrirConversa(+pv.dataset.privada, undefined, {
      conv: S.conv,
      item: ln ? +ln.dataset.sel : undefined,
      nome: CONV.get(S.conv)?.nome || "grupo",
    });
    return;
  }
  if (t.closest("[data-volta-origem]") && S.origem) {
    const o = S.origem;
    abrirConversa(o.conv, o.item);
    return;
  }
  const ir = t.closest("[data-ir]");
  if (ir) {
    irPara(+ir.dataset.ir);
    return;
  }
  if (t.closest("[data-obs]")) {
    t.closest(".obs").classList.toggle("aberta");
    return;
  }
  const perfil = t.closest(".perfil .avatar img");
  if (perfil) {
    abrirVisor(perfil);
    return;
  }
  if (t.closest("[data-info]")) {
    S.info = !S.info;
    if (!CEGA) guardar("info", S.info ? "1" : "0");
    renderInfo(CONV.get(S.conv));
    document.querySelectorAll(".chat-topo .iconbtn[data-info]").forEach((b) => b.classList.toggle("ativo", S.info));
    return;
  }
  if (t.closest("[data-voltar]")) {
    $("#app").classList.remove("em-conversa", "info-aberto");
    S.info = false;
    return;
  }
  const rel = t.closest("[data-relmin]");
  if (rel) {
    manterRolagem(() => {
      S.relMin = +rel.dataset.relmin;
      if (!CEGA) guardar("relMin", S.relMin);
      S.revelar.clear();
      document.querySelectorAll("#segRel button").forEach((b) => b.classList.toggle("on", b === rel));
      renderMensagens();
      S.navIdx = -1;
      atualizarNav();
    });
    return;
  }
  const om = t.closest("[data-obsm]");
  if (om) {
    S.obs = om.dataset.obsm;
    guardar("obs", S.obs);
    document.querySelectorAll("#segObs button").forEach((b) => b.classList.toggle("on", b === om));
    manterRolagem(renderMensagens);
    return;
  }
  const bn = t.closest("[data-bnav]");
  if (bn) {
    irAcerto(+bn.dataset.bnav);
    return;
  }
  const pe = t.closest(".membros [data-pessoa]");
  if (pe) {
    const i = +pe.dataset.pessoa;
    S.pessoa = S.pessoa?.i === i ? S.pessoa : { i, atual: null };
    navPessoa(0);
    return;
  }
  const vz = t.closest(".membros [data-voz]");
  if (vz) {
    const voz = +vz.dataset.voz;
    S.pessoa = S.pessoa?.voz === voz ? S.pessoa : { voz, atual: null };
    navPessoa(0);
    return;
  }
  const pn = t.closest("[data-pnav]");
  if (pn) {
    navPessoa(+pn.dataset.pnav);
    return;
  }
  if (t.closest("[data-pfechar]")) {
    S.pessoa = null;
    marcarPessoa();
    barraPessoa();
    return;
  }
  const nv = t.closest("[data-nav]");
  if (nv) {
    const l = relevantes();
    if (!l.length) return;
    S.navIdx = (S.navIdx + +nv.dataset.nav + l.length) % l.length;
    irPara(l[S.navIdx].id);
    atualizarNav();
    return;
  }
  const z = t.closest("#msgs [data-midia]");
  if (z) {
    abrirVisor(z);
    return;
  }
  if (t.closest("#tema")) {
    const at = document.documentElement.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
    const novo = at === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = novo;
    guardar("tema", novo);
  }
});
let tBusca, tLista;
document.addEventListener("input", (e) => {
  if (e.target.id === "buscaFontes") {
    S.buscaFontes = e.target.value;
    renderOpcoesFontes();
    return;
  }
  if (e.target.id === "buscaConv") {
    const q = e.target.value.trim();
    clearTimeout(tLista);
    if (q.length < 2) {
      S.achados = null;
      renderLista();
      return;
    }
    renderLista();
    tLista = setTimeout(
      async () => {
        try {
          S.achados = VIVO ? (await api("GET", `/leitor/conversas?q=${encodeURIComponent(q)}`)).achados || {} : await buscaLocal(q);
        } catch (err) {
          S.achados = {};
          falhaAcao(err);
        }
        if ($("#buscaConv").value.trim() === q) renderLista();
      },
      VIVO ? 350 : 150,
    );
  }
  if (e.target.id === "buscaMsg" || e.target.id === "buscaMsgM") {
    const outro = $(e.target.id === "buscaMsg" ? "#buscaMsgM" : "#buscaMsg");
    if (outro) outro.value = e.target.value;
    clearTimeout(tBusca);
    tBusca = setTimeout(() => {
      S.busca = e.target.value.trim();
      S.revelar.clear();
      S.buscaIdx = -1;
      S.navIdx = -1;
      // apagar a busca deixa o analista onde está; digitar leva ao acerto
      if (S.busca) renderMensagens();
      else manterRolagem(renderMensagens);
      atualizarNav();
      irAcerto(1); // digitar leva ao primeiro acerto
      buscarNoCortado();
    }, 200);
  }
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && S.fontesAberto) {
    S.fontesAberto = false;
    renderFiltroFontes();
  }
  if (e.key === "Escape" && S.folha) fecharFolha();
  if (e.key === "Escape" && !$("#menuFiltros")?.hidden) {
    fecharMenuFiltros();
    $("[data-menufiltros]")?.focus();
  }
  if (e.key === "Escape" && !$("#menuMais")?.hidden) {
    fecharMenuMais();
    $("[data-menumais]")?.focus();
  }
  if (e.altKey && S.pessoa && (e.key === "ArrowUp" || e.key === "ArrowDown")) {
    e.preventDefault();
    navPessoa(e.key === "ArrowUp" ? -1 : 1);
  }
  if (e.target.id === "buscaMsg" && e.key === "Enter") {
    e.preventDefault();
    clearTimeout(tBusca);
    if (S.busca !== e.target.value.trim()) e.target.dispatchEvent(new Event("input", { bubbles: true }));
    else irAcerto(e.shiftKey ? -1 : 1);
  }
  if (e.target.id === "buscaMsg" && e.key === "Escape" && e.target.value) {
    e.target.value = "";
    e.target.dispatchEvent(new Event("input", { bubbles: true }));
  }
  if (e.key === "Enter" && e.target.id === "buscaMsgM") e.target.blur(); // fecha o teclado do celular
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && e.target.id === "pergTexto") {
    e.preventDefault();
    perguntar(false);
  }
  if (e.key === "Enter" && e.target.id === "pergMotivo") $("[data-perg-apagar-ok]")?.click();
});
document.addEventListener("input", (e) => {
  if (e.target.id === "pergTexto" && S.conv != null) pergRasc.set(String(S.conv), e.target.value);
});

function falha(e) {
  if (e instanceof SemSessao) {
    document.body.innerHTML = `<div class="erro-pag"><h2>Sessão encerrada</h2><p>Entre no kinsight e abra o leitor de novo.</p><p><a href="/">Ir para o kinsight</a></p></div>`;
  } else {
    document.body.innerHTML = `<div class="erro-pag"><h2>Não foi possível abrir o leitor</h2><p>${esc(e.message || e)}</p><p><a href="/">Voltar ao kinsight</a></p></div>`;
  }
}
