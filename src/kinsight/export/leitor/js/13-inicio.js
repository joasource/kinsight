/* ─── Início ─── */
(async () => {
  const tema = ler("tema");
  if (tema) document.documentElement.dataset.theme = tema;
  try {
    if (VIVO) {
      if (!CASO) throw new Error("Nenhum caso escolhido. Abra o leitor pelo kinsight (menu Leitor).");
      [USUARIO, INFO] = await Promise.all([api("GET", "/auth/me"), api("GET", "/leitor/info")]);
      LISTA = (await api("GET", "/leitor/conversas")).itens;
      const volta = $("#voltarApp");
      volta.hidden = false;
    } else {
      INFO = P;
      LISTA = P.lista;
      if (FRAG) {
        const volta = $("#voltarApp");
        volta.href = "index.html"; // o caso portátil: de volta à casca com os módulos
        volta.title = "Voltar ao caso";
        volta.hidden = false;
      } else
        for (const c of Object.values(P.conversas)) {
          CONV.set(c.id, c);
          indexar(c);
        }
    }
  } catch (e) {
    return falha(e);
  }
  await carregarMarcasLocais();
  await carregarTranscLocais();
  aplicarTranscLocaisTodas();
  document.title = `Leitor · ${INFO.caso}`;
  $("#caso").textContent = INFO.caso;
  const ap = (INFO.aparelhos || []).map((a) => [a.fabricante, a.modelo].filter(Boolean).join(" ") || a.nome).filter(Boolean);
  $("#aparelho").textContent = [ap.join(", "), `${LISTA.length} conversas`].filter(Boolean).join(" · ");
  const modelos = [...new Set((INFO.analises || []).map((a) => `${a.modelo} v${a.prompt_versao}`))];
  $("#rodapeVazio").textContent = [
    ...(INFO.fontes || []).map((f) => `Fonte: ${f.rotulo || "#" + f.id}${f.sha256 ? ` (SHA-256 ${f.sha256.slice(0, 16)}…)` : ""}`),
    modelos.length ? `Análises: ${modelos.join(", ")}` : TEM("ia") ? "Sem análise da IA" : "",
    P ? `Pacote gerado em ${dataBr(P.gerado_em)}${P.gerado_por ? " por " + P.gerado_por : ""}` : "",
  ]
    .filter(Boolean)
    .join(" · ");
  $("#rodapeLista").textContent = $("#rodapeVazio").textContent;
  if (!TEM("ia")) {
    const p0 = $(".vazio p");
    if (p0) p0.textContent = "Escolha uma conversa à esquerda.";
  }
  $(".busca").insertAdjacentHTML("beforebegin", painelMarcadores());
  if (RECORTE) {
    $(".painel-marc, .busca").insertAdjacentHTML("beforebegin", recorteHtml("recorte-lista"));
    $("#rodapeVazio").insertAdjacentHTML("beforebegin", recorteHtml("recorte-msg"));
  }
  $("#iosSub").textContent = [INFO.caso, ap.join(", ")].filter(Boolean).join(" · ");
  const lado = $(".lado"); // celular: o título grande "Conversas" vira o pequeno da barra ao rolar
  lado.addEventListener(
    "scroll",
    () => {
      lado.classList.toggle("rolou", lado.scrollTop > 40);
      if (S.tipoAberto) {
        S.tipoAberto = false; // o menu Tipo é fixo na tela: não fica para trás quando a lista rola
        renderFiltroLista();
      }
    },
    { passive: true },
  );
  S.fontes = lerFontesSel();
  renderFiltroFontes();
  S.filtroLista = ler("filtro");
  S.tipoLista = ler("tipo") || "";
  // O chip "Grupos" virou o menu Tipo: quem tinha escolhido o chip continua vendo só os grupos.
  if (S.filtroLista === "grupos") {
    S.tipoLista = "grupo";
    S.filtroLista = "todas";
    guardar("tipo", "grupo");
    guardar("filtro", "todas");
  }
  renderFiltroLista();
  renderLista();
  const m = location.pathname.match(/\/leitor\/(\d+|todos-[\w-]+)/);
  const inicial = idConv(URLP.get("conversa") || (m && m[1]) || 0);
  const item = +(URLP.get("item") || 0);
  if (inicial) abrirConversa(inicial, item || undefined);
})();
