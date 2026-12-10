/* ─── Marcar e desmarcar pelo leitor ao vivo (a mesma API da página Análise: /api/marcadores) ─── */
// Só para quem pode editar o caso. O leitor não guarda marcador nenhum além do que está na tela: cada mudança vai ao servidor
// (com auditoria, como na Análise) e a tela é atualizada com o que voltou. Não confundir com a seleção das mensagens (S.selecao),
// que é temporária e só serve para copiar ou exportar.
const normMarc = (n) =>
  String(n || "")
    .replace(/\s+/g, " ")
    .trim()
    .toLowerCase();
// No pacote: os do analista que ainda não foram adotados (o item do cabeçalho é o da conversa já aberta) mais os próprios.
const marcadoresDe = (id) =>
  (VIVO ? porId.get(id)?.it?.marcadores : [...analistaDe(porId.get(id)?.it || {}), ...(MARCAS_LOCAIS?.itens[String(id)] || [])]) || [];
// Ao vivo os marcadores são os do caso (API); no pacote portátil, os próprios de quem abre (05-marcas-locais.js, só neste navegador) e os do
// analista ainda não adotados, sem tecla (a tecla só vem com a adoção: entra no fim da lista, as existentes não mudam).
const listaMarcadores = () =>
  VIVO
    ? INFO?.marcadores || []
    : [
        ...marcadoresLocais().map((m) => ({ ...m, tecla: teclaLocal(m.nome) })),
        ...(TEM("marcadores") ? infoAnalista() : []).map((m) => ({ nome: m.nome, cor: m.cor, tecla: "" })),
      ];
// Itens (de todas as conversas já abertas) com algum dos ids: o mesmo item pode estar numa conversa e numa coleção.
function itensCarregados(ids) {
  const alvo = new Set(ids),
    achados = [];
  for (const c of CONV.values()) for (const it of c.itens) if (alvo.has(it.id)) achados.push(it);
  return achados;
}
function infoMarcador(nome) {
  return infoAnalista().find((m) => m.nome === nome);
}
// Cria o marcador no caso (cor automática) se ainda não existe; devolve o nome normalizado.
async function garantirMarcador(nome) {
  if (!VIVO) {
    const novo = garantirMarcadorLocal(nome);
    if (novo) await guardarMarcasLocais();
    return novo;
  }
  const n = normMarc(nome);
  if (!n) return null;
  if (infoMarcador(n)) return n;
  try {
    const m = await api("POST", "/marcadores", { nome: n });
    (INFO.marcadores ||= []).push({ nome: m.nome, cor: m.cor, comentario: m.comentario, n: 0, tecla: m.tecla });
    return m.nome;
  } catch (e) {
    await sincronizarMarcas(true); // alguém criou o mesmo nome em outra tela
    if (infoMarcador(n)) return n;
    throw e;
  }
}
async function marcarItens(ids, nomes, remover) {
  if (!podeMarcar() || !ids.length || !nomes.length) return;
  try {
    // No pacote, pôr ou tirar um marcador do analista o adota antes (vira seu, só neste navegador).
    const adotou = VIVO ? [] : nomes.filter((n) => ehAnalistaVisivel(n)).filter((n) => adotarDoAnalista(n));
    const r = VIVO ? await api("POST", "/marcadores/aplicar", { ids, marcadores: nomes, remover: !!remover }) : { ids: marcarLocal(ids, nomes, remover) };
    if (adotou.length) {
      await guardarMarcasLocais();
      atualizarPainelPacote();
    }
    const q = nomes.length === 1 ? `“${nomes[0]}”` : `${nomes.length} marcadores`;
    if (!r.ids.length) {
      toast(remover ? `Nenhuma das ${ids.length} mensagens tinha ${q}.` : `As ${ids.length} mensagens já tinham ${q}.`);
      return;
    }
    const mudou = new Set(r.ids);
    if (VIVO) {
      ajustarMarcasDaLista(mudou, nomes, remover);
      for (const it of itensCarregados(r.ids)) {
        const atual = new Set(it.marcadores || []);
        for (const n of nomes) remover ? atual.delete(n) : atual.add(n);
        it.marcadores = [...atual].sort();
      }
      for (const n of nomes) {
        const m = infoMarcador(n);
        if (m) m.n = Math.max(0, (m.n || 0) + (remover ? -1 : 1) * mudou.size);
      }
    }
    const um = r.ids.length === 1;
    const que = um ? `mensagem #${r.ids[0]}` : `${r.ids.length} mensagens`;
    const pl = nomes.length === 1 ? "" : "s";
    toast(remover ? `${q} tirado${pl} ${um ? "da" : "de"} ${que}.` : `${q} posto${pl} ${um ? "na" : "em"} ${que}.`, false, {
      rotulo: "Desfazer",
      fazer: () => marcarItens(r.ids, nomes, !remover),
    });
    manterRolagem(renderMensagens);
    atualizarPainelMarc();
    renderMenuMarc();
  } catch (e) {
    falhaAcao(e);
  }
}
// A contagem de marcas por conversa (chip "Com marcador…" da lista) acompanha o pôr e tirar. Conversa aberta: soma direta; mensagem
// vista por coleção (todos os vídeos…) não diz a que conversa pertence, e aí a lista é pedida de novo ao servidor.
function ajustarMarcasDaLista(mudou, nomes, remover) {
  const sem = new Set(mudou);
  for (const [chave, c] of CONV) {
    const reg = LISTA.find((x) => x.id === chave);
    if (!reg || ehColecao(reg)) continue;
    const q = c.itens.filter((it) => sem.has(it.id)).length;
    if (!q) continue;
    reg.marcas ||= {};
    for (const n of nomes) {
      reg.marcas[n] = Math.max(0, (reg.marcas[n] || 0) + (remover ? -q : q));
      if (!reg.marcas[n]) delete reg.marcas[n];
    }
    for (const it of c.itens) sem.delete(it.id);
  }
  if (sem.size) atualizarMarcasDaLista();
  else refazerFiltroLista();
}
let marcasListaSeq = 0;
async function atualizarMarcasDaLista() {
  const seq = ++marcasListaSeq;
  try {
    const nova = (await api("GET", "/leitor/conversas")).itens;
    if (seq !== marcasListaSeq) return;
    const por = new Map(nova.map((c) => [c.id, c.marcas]));
    for (const c of LISTA) if (por.has(c.id)) c.marcas = por.get(c.id);
    refazerFiltroLista();
  } catch {
    /* sem rede: a contagem se acerta na próxima atualização */
  }
}
function refazerFiltroLista() {
  const antes = S.filtroLista;
  renderFiltroLista(); // sem conversa marcada o chip some e o filtro cai para o primeiro da fila
  if (antes === "marcador") renderLista();
}
const selecionados = () => [...S.selecao];

/* Menu "Marcador ▾": põe ou tira marcadores das mensagens selecionadas (e cria um novo, já pondo). */
let menuMarcAberto = false,
  menuMarcItem = null; // id: menu de uma mensagem só (etiqueta ao lado do balão); null: das selecionadas
const alvosDoMenu = () => (menuMarcItem != null ? [menuMarcItem] : selecionados());
// Etiqueta ao lado do balão (e no canto dos avisos centrais): marca a mensagem sem passar pelo Selecionar.
const ICONE_MARC = `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" aria-hidden="true"><path d="M20.6 13.4 13.4 20.6a2 2 0 0 1-2.8 0L3 13V3h10l7.6 7.6a2 2 0 0 1 0 2.8z"/><circle cx="7.5" cy="7.5" r="1.5"/></svg>`;
function botaoMarc(it, central) {
  if (!podeMarcar()) return "";
  return `<div class="${central ? "marc-central" : "coment-lado marc-lado"}"><button data-marc-item="${it.id}" title="Marcadores desta mensagem (ou passe o mouse e tecle 1 a 0)" aria-label="Marcadores da mensagem #${it.id}">${ICONE_MARC}</button></div>`;
}
function abrirMenuMarcItem(id, botao) {
  menuMarcAberto = true;
  menuMarcItem = id;
  renderMenuMarc(botao);
}
function renderMenuMarc(botao) {
  let m = $("#menuMarc");
  const ids = menuMarcAberto ? alvosDoMenu() : [];
  if (!ids.length) {
    m?.remove();
    menuMarcAberto = false;
    menuMarcItem = null;
    return;
  }
  if (!m) {
    m = document.createElement("div");
    m.id = "menuMarc";
    m.className = "menu-marc";
    document.body.appendChild(m);
  }
  const lista = listaMarcadores();
  const titulo =
    menuMarcItem != null
      ? `Marcadores da mensagem #${menuMarcItem}`
      : `Marcador nas ${ids.length} ${ids.length === 1 ? "mensagem selecionada" : "mensagens selecionadas"}`;
  m.innerHTML =
    `<div class="mm-tit">${titulo}</div><ul>` +
    (lista.length
      ? lista
          .map((x) => {
            const todos = ids.every((id) => marcadoresDe(id).includes(x.nome)),
              alguns = !todos && ids.some((id) => marcadoresDe(id).includes(x.nome));
            return `<li><button class="mm-item" data-marcar="${esc(x.nome)}" data-tirar="${todos ? 1 : 0}" title="${todos ? "Tirar" : "Pôr"}"><span class="mm-cor" style="background:${esc(x.cor)}"></span><span class="mm-nome">${todos ? "✓ " : alguns ? "– " : ""}${esc(x.nome)}</span>${x.tecla ? `<kbd>${esc(x.tecla)}</kbd>` : ""}</button></li>`;
          })
          .join("")
      : `<li class="pequeno mm-vazio">Nenhum marcador ainda. Crie um abaixo.</li>`) +
    `</ul><form class="mm-novo" data-novomarc><input type="text" id="novoMarc" maxlength="60" placeholder="Novo marcador" aria-label="Novo marcador" autocomplete="off"><button type="submit" class="btn-barra prim">Criar e pôr</button></form><button class="mm-gerenciar" data-gerenciar>Gerenciar marcadores…</button>`;
  if (botao) {
    const r = botao.getBoundingClientRect();
    if (celular()) {
      m.style.left = m.style.top = "";
    } else {
      m.style.left = Math.max(8, Math.min(r.left, innerWidth - 280)) + "px";
      m.style.top = Math.min(r.bottom + 6, innerHeight - 340) + "px";
    }
  }
}
function fecharMenuMarc() {
  menuMarcAberto = false;
  renderMenuMarc();
}
function atualizarBotaoMarc() {
  document.querySelectorAll("[data-menumarc]").forEach((b) => (b.disabled = !S.selecao.size));
  if (menuMarcAberto) renderMenuMarc();
}
document.addEventListener("click", (e) => {
  const t = e.target;
  const um = t.closest("[data-marc-item]");
  if (um) {
    const id = +um.dataset.marcItem;
    if (menuMarcAberto && menuMarcItem === id) fecharMenuMarc();
    else {
      abrirMenuMarcItem(id, um);
      $("#novoMarc")?.focus({ preventScroll: true });
    }
    return;
  }
  const abrir = t.closest("[data-menumarc]");
  if (abrir) {
    menuMarcAberto = menuMarcItem != null || !menuMarcAberto;
    menuMarcItem = null;
    renderMenuMarc(abrir);
    $("#novoMarc")?.focus({ preventScroll: true });
    return;
  }
  const xl = t.closest("[data-tirar-local]");
  if (xl) {
    e.stopPropagation();
    marcarItens([+xl.dataset.id], [xl.dataset.tirarLocal], true);
    return;
  }
  const x = t.closest("[data-tirar-marc]");
  if (x) {
    e.stopPropagation();
    marcarItens([+x.dataset.id], [x.dataset.tirarMarc], true);
    return;
  }
  const mk = t.closest("[data-marcar]");
  if (mk) {
    const ids = alvosDoMenu();
    if (menuMarcItem == null) fecharMenuMarc(); // das selecionadas fecha (no celular taparia o Desfazer); de uma só, fica para pôr outros
    marcarItens(ids, [mk.dataset.marcar], mk.dataset.tirar === "1");
    return;
  }
  if (menuMarcAberto && !t.closest(".menu-marc")) fecharMenuMarc();
});
document.addEventListener("submit", async (e) => {
  if (!e.target.matches("[data-novomarc]")) return;
  e.preventDefault();
  const campo = e.target.querySelector("input"),
    nome = campo.value;
  if (!normMarc(nome)) return;
  campo.disabled = true;
  try {
    const n = await garantirMarcador(nome);
    const ids = alvosDoMenu();
    if (menuMarcItem == null) fecharMenuMarc();
    if (n) await marcarItens(ids, [n], false);
  } catch (err) {
    falhaAcao(err);
    fecharMenuMarc();
  }
});
// Teclas dos marcadores (as mesmas da página Análise): o algarismo põe o marcador; Alt ou Shift tira. Vale para a mensagem do
// menu aberto, senão para as selecionadas, senão para a que está sob o mouse.
function alvosDaTecla() {
  if (menuMarcAberto && menuMarcItem != null) return [menuMarcItem];
  if (S.selecao.size) return selecionados();
  const sob = !S.selecionando && !celular() && !visorAberto() && document.querySelector("#msgs [data-sel]:hover");
  return sob ? [+sob.dataset.sel] : [];
}
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    if (menuMarcAberto) return fecharMenuMarc();
    // seleção feita com Ctrl+clique (fora do modo Selecionar): Esc desfaz
    const outro =
      e.target.closest?.("input, textarea, select") || visorAberto() || document.querySelector("#menuFiltros:not([hidden]), #menuMais:not([hidden]), .modal");
    if (!outro && !S.selecionando && !S.menuVer && selecionadasAqui(CONV.get(S.conv))) {
      limparAqui();
      aplicarSelecao();
    }
    return;
  }
  if (!podeMarcar() || e.ctrlKey || e.metaKey) return;
  if (e.target.closest?.("input:not([type=checkbox]), textarea, select, [contenteditable]")) return;
  const d = /^(?:Digit|Numpad)(\d)$/.exec(e.code);
  if (!d) return;
  const m = listaMarcadores().find((x) => x.tecla === d[1]),
    ids = m ? alvosDaTecla() : [];
  if (!ids.length) return;
  e.preventDefault();
  marcarItens(ids, [m.nome], e.altKey || e.shiftKey);
});
// O menu de uma mensagem fica parado na tela: rolando a conversa, ele fecha.
document.addEventListener(
  "wheel",
  (e) => {
    if (menuMarcItem != null && e.target.closest?.("#msgs")) fecharMenuMarc();
  },
  { passive: true },
);

/* Painel "Marcadores do analista" do leitor ao vivo: cada marcador com os seus itens; cada item leva à mensagem. */
const painelMarcAberto = () => !!$("#painelMarcVivo")?.open;
function painelMarcadoresVivo() {
  const ms = (INFO?.marcadores || []).filter((m) => m.n);
  if (!ms.length) return "";
  return `<details class="painel-marc" id="painelMarcVivo"${painelMarcAberto() ? " open" : ""}><summary><b>Marcadores do analista</b> <span class="pequeno">${resumoMarc(ms)}</span></summary><div id="pmCorpo" class="pequeno" style="padding:6px 12px">Carregando…</div></details>`;
}
function resumoMarc(ms) {
  const total = ms.reduce((s, m) => s + m.n, 0);
  return `${ms.length} ${ms.length === 1 ? "marcador" : "marcadores"} · ${total} ${total === 1 ? "marca" : "marcas"}`;
}
let pmSeq = 0;
async function carregarPainelMarc() {
  const corpo = $("#pmCorpo");
  if (!corpo) return;
  const seq = ++pmSeq;
  try {
    const d = await api("GET", "/leitor/marcadores");
    if (seq !== pmSeq || !$("#pmCorpo")) return;
    corpo.className = "";
    corpo.style.padding = "0";
    corpo.innerHTML = d.marcadores
      .map((m) => {
        const itens = m.itens
          .map(
            (p) =>
              `<li class="pm-item" data-abrir-conv="${p.conversa_id}" data-abrir-item="${p.id}" title="Abrir na conversa, nesta mensagem"><span class="pm-quando">${dataBr(p.ts)} ${hora(p.ts)}</span><span class="pm-conv">${esc(p.conversa)}</span><span class="pm-id">#${p.id}</span><span class="pm-prev">${esc(p.previa)}</span></li>`,
          )
          .join("");
        const resto = m.n > m.itens.length ? `<div class="pequeno">Mostrando os ${m.itens.length} primeiros de ${m.n}.</div>` : "";
        return `<div class="pm-grupo"><div class="pm-cab">${chipMarc(m.nome)}<span class="pequeno">${m.n} ${m.n === 1 ? "item" : "itens"}</span></div>${m.comentario ? `<div class="pm-coment">${esc(m.comentario)}</div>` : ""}<ul>${itens}</ul>${resto}</div>`;
      })
      .join("");
  } catch (e) {
    if (seq === pmSeq && $("#pmCorpo")) $("#pmCorpo").textContent = "Não foi possível carregar os marcadores.";
  }
}
// Chamado depois de qualquer mudança: refaz o resumo (ou cria/some o painel) e recarrega os itens se estiver aberto.
function atualizarPainelMarc() {
  if (!VIVO) return;
  const atual = $("#painelMarcVivo"),
    ms = (INFO?.marcadores || []).filter((m) => m.n);
  if (!ms.length) return atual?.remove();
  if (!atual) {
    $(".busca")?.insertAdjacentHTML("beforebegin", painelMarcadoresVivo());
    return;
  }
  atual.querySelector("summary .pequeno").textContent = resumoMarc(ms);
  if (atual.open) carregarPainelMarc();
}
document.addEventListener(
  "toggle",
  (e) => {
    if (e.target.id === "painelMarcVivo" && e.target.open) carregarPainelMarc();
  },
  true,
);

/* Em dia com as outras telas: ao voltar para a aba, lê as marcas do caso (uma consulta barata, só os itens marcados). */
let marcasEm = 0;
async function sincronizarMarcas(forcar) {
  if (!VIVO || !INFO || (!forcar && Date.now() - marcasEm < 5000)) return;
  marcasEm = Date.now();
  try {
    const d = await api("GET", "/marcadores/marcas");
    const antes = JSON.stringify(INFO.marcadores);
    INFO.marcadores = d.marcadores.map((m) => ({ nome: m.nome, cor: m.cor, comentario: m.comentario, n: m.n, tecla: m.tecla }));
    let mudou = antes !== JSON.stringify(INFO.marcadores);
    for (const c of CONV.values())
      for (const it of c.itens) {
        const novas = d.marcas[it.id] || [],
          velhas = it.marcadores || [];
        if (novas.length !== velhas.length || novas.some((n, i) => n !== velhas[i])) {
          it.marcadores = novas;
          mudou = true;
        }
      }
    if (!mudou) return;
    atualizarMarcasDaLista(); // outra tela pode ter marcado em conversa que não está aberta aqui
    if (CONV.has(S.conv)) manterRolagem(renderMensagens);
    atualizarPainelMarc();
    renderMenuMarc();
  } catch {
    /* sem rede ou sessão vencida: a próxima ação mostra o erro */
  }
}
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible") sincronizarMarcas();
});
