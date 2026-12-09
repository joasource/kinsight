/* ─── Filtrar as mensagens da conversa por marcador (junto da relevância) ─── */
// O filtro e o nível de relevância se somam (E): "marcador X" + "Alta" mostra só as mensagens de X que a IA pôs em Alta. Entre
// vários marcadores escolhidos vale o OU. Só esconde na tela da conversa aberta; não muda nada no caso nem a cópia por seleção.
// S.marcF = { modo: "todos" | "qualquer" | "sem" | "nomes", nomes: [...] } e só vale nesta sessão (o nível de relevância é que fica guardado).
const filtroMarcAtivo = () => S.marcF.modo !== "todos";
// Marcadores do analista (que o recorte pode ter tirado do pacote) e os do próprio navegador, num só conjunto de nomes.
const marcadoresDoItem = (it) => [...(TEM("marcadores") ? it.marcadores || [] : []), ...marcasLocaisDe(it).map((m) => m.nome)];
function passaMarcador(it) {
  const f = S.marcF;
  if (f.modo === "todos") return true;
  const ms = marcadoresDoItem(it);
  if (f.modo === "qualquer") return ms.length > 0;
  if (f.modo === "sem") return ms.length === 0;
  return ms.some((n) => f.nomes.includes(n));
}
// Os que se pode escolher: ao vivo, os do caso; no pacote, os do analista (se a camada foi) e os seus.
function marcadoresParaFiltro() {
  const analista = (TEM("marcadores") ? INFO?.marcadores || [] : []).map((m) => ({ nome: m.nome, cor: m.cor, local: false }));
  const locais = VIVO ? [] : marcadoresLocais().map((m) => ({ nome: m.nome, cor: m.cor, local: true }));
  return [...analista, ...locais];
}
const filtroMarcDisponivel = () => TEM("marcadores") || podeMarcar();
function rotuloFiltroMarc() {
  const f = S.marcF;
  const t =
    f.modo === "todos"
      ? "todos"
      : f.modo === "qualquer"
        ? "algum"
        : f.modo === "sem"
          ? "nenhum"
          : f.nomes.length === 1
            ? f.nomes[0]
            : `${f.nomes.length} escolhidos`;
  return `Marcador: ${esc(t)} ▾`;
}
function filtroMarcHtml() {
  return `<span class="b-marc"><button class="btn-barra${filtroMarcAtivo() ? " filtrando" : ""}" id="btnFiltroMarc" data-menufm title="Mostrar só as mensagens com certos marcadores. Vale junto do nível de relevância.">${rotuloFiltroMarc()}</button><span class="rel-cont" id="contMarc" title="Mensagens com o filtro de marcador (e o nível de relevância), de todas as que passam pelo marcador"></span></span>`;
}
// "5 de 40": das mensagens que passam pelo marcador, quantas alcançam também o nível de relevância.
function atualizarContMarc() {
  const el = $("#contMarc");
  if (!el) return;
  const c = CONV.get(S.conv);
  if (!c || !filtroMarcAtivo()) {
    el.textContent = "";
    return;
  }
  const base = (ehColecao(c) ? c.itens.filter(passaColecao) : c.itens).filter(passaMarcador);
  el.textContent = `${S.relMin ? base.filter((it) => relEfetiva(it) >= S.relMin).length : base.length} de ${base.length}`;
}
// Tira do filtro o que deixou de existir (apagado ou renomeado em Gerenciar marcadores).
function limparFiltroMarc() {
  const f = S.marcF;
  if (f.modo !== "nomes") return;
  const existem = new Set(marcadoresParaFiltro().map((m) => m.nome));
  f.nomes = f.nomes.filter((n) => existem.has(n));
  if (!f.nomes.length) f.modo = "todos";
}
function refazerPorFiltroMarc() {
  limparFiltroMarc();
  const b = $("#btnFiltroMarc");
  if (b) {
    b.innerHTML = rotuloFiltroMarc();
    b.classList.toggle("filtrando", filtroMarcAtivo());
  }
  if (!CONV.has(S.conv)) return renderMenuFiltroMarc();
  manterRolagem(() => {
    S.revelar.clear();
    renderMensagens();
    S.navIdx = -1;
    atualizarNav();
  });
  renderMenuFiltroMarc();
}

let menuFiltroMarcAberto = false;
function renderMenuFiltroMarc(botao) {
  let m = $("#menuFiltroMarc");
  if (!menuFiltroMarcAberto) {
    m?.remove();
    return;
  }
  if (!m) {
    m = document.createElement("div");
    m.id = "menuFiltroMarc";
    m.className = "menu-marc";
    document.body.appendChild(m);
  }
  const f = S.marcF,
    c = CONV.get(S.conv),
    lista = marcadoresParaFiltro();
  const contagem = (nome) => (c ? c.itens.filter((it) => marcadoresDoItem(it).includes(nome)).length : 0);
  const modo = (k, rotulo) => `<li><button class="mm-item" data-fm="${k}"><span class="mm-nome">${f.modo === k ? "● " : "○ "}${rotulo}</span></button></li>`;
  m.innerHTML =
    `<div class="mm-tit">Mostrar as mensagens com…</div><ul>` +
    modo("todos", "Todas (sem filtro de marcador)") +
    modo("qualquer", "Algum marcador") +
    modo("sem", "Nenhum marcador") +
    (lista.length ? `<li class="mm-sep"></li>` : "") +
    lista
      .map(
        (x) =>
          `<li><button class="mm-item" data-fm-nome="${esc(x.nome)}" title="Marca ou desmarca; várias valem como OU"><span class="mm-cor" style="background:${esc(x.cor)}"></span><span class="mm-nome">${f.modo === "nomes" && f.nomes.includes(x.nome) ? "☑ " : "☐ "}${esc(x.nome)}${x.local ? " (meu)" : ""}</span><kbd title="Mensagens com este marcador nesta conversa">${contagem(x.nome)}</kbd></button></li>`,
      )
      .join("") +
    `</ul>` +
    (lista.length ? "" : `<div class="pequeno mm-vazio">Nenhum marcador ainda.</div>`) +
    (podeMarcar() ? `<button class="mm-gerenciar" data-gerenciar>Gerenciar marcadores…</button>` : "");
  if (botao) {
    const r = botao.getBoundingClientRect();
    if (celular()) {
      m.style.left = m.style.top = "";
    } else {
      m.style.left = Math.max(8, Math.min(r.left, innerWidth - 290)) + "px";
      m.style.top = Math.min(r.bottom + 6, innerHeight - 340) + "px";
    }
  }
}
document.addEventListener("click", (e) => {
  const t = e.target;
  const abrir = t.closest("[data-menufm]");
  if (abrir) {
    menuFiltroMarcAberto = !menuFiltroMarcAberto;
    renderMenuFiltroMarc(abrir);
    return;
  }
  const modo = t.closest("[data-fm]");
  if (modo) {
    S.marcF = { modo: modo.dataset.fm, nomes: [] };
    refazerPorFiltroMarc();
    return;
  }
  const nome = t.closest("[data-fm-nome]");
  if (nome) {
    const n = nome.dataset.fmNome,
      atuais = S.marcF.modo === "nomes" ? S.marcF.nomes : [];
    const novos = atuais.includes(n) ? atuais.filter((x) => x !== n) : [...atuais, n];
    S.marcF = novos.length ? { modo: "nomes", nomes: novos } : { modo: "todos", nomes: [] };
    refazerPorFiltroMarc();
    return;
  }
  if (t.closest("[data-gerenciar]")) {
    menuFiltroMarcAberto = false;
    renderMenuFiltroMarc();
    fecharMenuMarc();
    abrirGerenciadorMarc();
    return;
  }
  if (menuFiltroMarcAberto && !t.closest("#menuFiltroMarc")) {
    menuFiltroMarcAberto = false;
    renderMenuFiltroMarc();
  }
});
