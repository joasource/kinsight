/* ─── Gerenciar marcadores: renomear, cor, comentário, tecla e apagar ─── */
// Ao vivo (quem pode editar o caso) usa as mesmas rotas da página Análise (PATCH e DELETE em /api/marcadores, com auditoria). No Caso
// portátil mexe-se nos próprios e, adotando-os na primeira mudança, nos do analista (o pacote em si nunca muda).
let gerAberto = false;
let gerApagando = null; // nome do marcador à espera da confirmação de apagar
let gerAviso = "";
let gerRestaurando = false; // à espera da confirmação de restaurar os marcadores do analista
let gerTrazer = null; // {entrada, previa} do arquivo lido, à espera de confirmar
function marcadoresGerenciaveis() {
  if (VIVO) return (INFO?.marcadores || []).map((m) => ({ ...m, local: false }));
  const itens = Object.values(MARCAS_LOCAIS?.itens || {});
  const locais = marcadoresLocais().map((m) => ({
    nome: m.nome,
    cor: m.cor,
    comentario: "",
    tecla: "",
    n: itens.filter((ns) => ns.includes(m.nome)).length,
    local: true,
    origem: m.origem,
  }));
  const doAnalista = (TEM("marcadores") ? infoAnalista() : []).map((m) => ({
    nome: m.nome,
    cor: m.cor,
    comentario: "",
    tecla: "",
    n: new Set([...(m.itens || []), ...(P?.marcadores_email?.[m.nome] || [])]).size,
    local: false,
    analista: true,
  }));
  return [...locais, ...doAnalista];
}
function abrirGerenciadorMarc() {
  if (!podeMarcar()) return;
  gerAberto = true;
  gerApagando = null;
  gerAviso = "";
  gerRestaurando = false;
  gerTrazer = null;
  gerImportar = null;
  renderGerenciadorMarc();
}
function fecharGerenciadorMarc() {
  gerAberto = false;
  $("#gerMarc")?.remove();
}
function renderGerenciadorMarc() {
  let el = $("#gerMarc");
  if (!gerAberto) return el?.remove();
  if (!el) {
    el = document.createElement("div");
    el.id = "gerMarc";
    el.className = "gm-fundo";
    el.setAttribute("role", "dialog");
    el.setAttribute("aria-modal", "true");
    el.setAttribute("aria-label", "Gerenciar marcadores");
    document.body.appendChild(el);
  }
  const lista = marcadoresGerenciaveis();
  const linha = (m) => {
    const q = `${m.n} ${m.n === 1 ? "mensagem" : "mensagens"}`;
    if (gerApagando === m.nome)
      return `<div class="gm-linha gm-conf" data-gm="${esc(m.nome)}"><span class="mm-cor" style="background:${esc(m.cor)}"></span><div class="gm-texto"><b>Apagar “${esc(m.nome)}”?</b> ${
        m.analista
          ? `Some das ${q} que o têm, só neste navegador: o pacote não muda e dá para trazer de volta por “Restaurar marcadores do analista”.`
          : `Sai das ${q} que o têm${VIVO ? " e fica na auditoria" : ""}. Não dá para desfazer.`
      }</div><button class="btn-barra perigo" data-gm-apagar-ok>Apagar</button><button class="btn-barra" data-gm-apagar-nao>Cancelar</button></div>`;
    const teclas = ["", ..."1234567890"].map((t) => `<option value="${t}"${m.tecla === t ? " selected" : ""}>${t || "sem tecla"}</option>`).join("");
    return `<div class="gm-linha" data-gm="${esc(m.nome)}">
      <input type="color" data-gm-cor value="${esc(m.cor)}" aria-label="Cor de ${esc(m.nome)}">
      <input type="text" data-gm-nome value="${esc(m.nome)}" maxlength="60" aria-label="Nome">
      ${m.analista ? `<span class="pequeno" title="Ao salvar, vira seu e fica só neste navegador">do analista</span>` : m.origem ? `<span class="pequeno" title="Era do analista (${esc(m.origem)}); agora é seu, só neste navegador">era do analista</span>` : ""}
      ${VIVO ? `<select data-gm-tecla aria-label="Tecla">${teclas}</select><input type="text" data-gm-coment value="${esc(m.comentario || "")}" placeholder="Comentário" maxlength="2000" aria-label="Comentário">` : ""}
      <span class="pequeno gm-n">${q}</span>
      <button class="btn-barra prim" data-gm-salvar>Salvar</button><button class="btn-barra perigo" data-gm-apagar>Apagar</button></div>`;
  };
  const aviso = !VIVO && (INFO?.marcadores || []).length ? `<p class="pequeno">Os do analista podem ser editados: viram seus, só neste navegador.</p>` : "";
  el.innerHTML = `<div class="gm-caixa"><div class="gm-cab"><b>Gerenciar marcadores</b><button class="iconbtn" data-gm-fechar aria-label="Fechar">✕</button></div>
    ${aviso}${gerAviso ? `<p class="gm-aviso">${esc(gerAviso)}</p>` : ""}
    <div class="gm-lista">${lista.length ? lista.map(linha).join("") : `<p class="pequeno">Nenhum marcador ainda. Crie um pelo menu Marcador, com mensagens selecionadas.</p>`}</div>${VIVO ? rodapeMarcasVivo() : rodapeLevarMarcas() + rodapeRestaurar()}</div>`;
}
// Devolve os marcadores do analista que a pessoa editou ou apagou, descartando as alterações (as cópias com «era do analista» somem).
function rodapeRestaurar() {
  const n = MARCAS_LOCAIS?.adotados?.length || 0;
  if (!n) return "";
  const corpo = gerRestaurando
    ? `<div class="gm-aviso">Restaurar ${n === 1 ? "o marcador" : `os ${n} marcadores`} do analista? As cópias suas (nome, cor e marcas) são descartadas.</div><div class="gm-acoes"><button class="btn-barra perigo" data-gm-restaurar-ok>Restaurar</button><button class="btn-barra" data-gm-restaurar-nao>Cancelar</button></div>`
    : `<div class="gm-acoes"><button class="btn-barra" data-gm-restaurar title="Devolve os marcadores do analista como vieram no pacote">Restaurar marcadores do analista (${n})</button></div>`;
  return `<div class="gm-rodape">${corpo}</div>`;
}
// Levar e trazer as marcas em arquivo: no pacote, ver 05-marcas-locais.js; ao vivo, 05-marcadores-levar.js.
function rodapeLevarMarcas() {
  if (!podeLevarMarcas()) return "";
  const p = gerTrazer?.previa;
  const q = (n) => `${n} ${n === 1 ? "mensagem" : "mensagens"}`;
  const previa = p
    ? `<div class="gm-previa" role="group" aria-label="Trazer marcas">
        <b>Trazer marcas</b>
        ${p.novos.length ? `<div>Marcadores novos: ${p.novos.map((m) => `${esc(m.nome)} (${q(m.itens)})`).join(", ")}.</div>` : ""}
        ${p.juntam.length ? `<div>Juntam-se aos seus: ${p.juntam.map((m) => `${esc(m.nome)} (+${m.itens})`).join(", ")}.</div>` : ""}
        ${p.recusados.length ? `<div class="gm-aviso">Não entram, por terem nome de marcador do analista: ${p.recusados.map(esc).join(", ")}.</div>` : ""}
        ${p.fora ? `<div class="pequeno">${q(p.fora)} marcadas no arquivo não estão neste pacote e ficam de fora.</div>` : ""}
        ${!p.novos.length && !p.juntam.length ? `<div class="pequeno">Nada para trazer.</div>` : ""}
        <div class="gm-acoes"><button class="btn-barra prim" data-gm-trazer-ok>Trazer</button><button class="btn-barra" data-gm-trazer-nao>Cancelar</button></div>
      </div>`
    : "";
  return `<div class="gm-rodape">
    <div class="gm-acoes"><button class="btn-barra" data-gm-levar title="Baixar um arquivo com os seus marcadores e as mensagens marcadas">⬇ Levar marcas</button>
    <button class="btn-barra" data-gm-trazer title="Trazer as marcas de um arquivo de outro pacote deste caso">⬆ Trazer marcas</button>
    <input type="file" id="gmArquivo" accept="application/json,.json" hidden aria-label="Marcas em arquivo (.json)"></div>
    <p class="pequeno">Levar baixa um arquivo .json com os seus marcadores. Ele entra no kinsight por “Importar marcas…” (mesmo caso) ou em outro pacote do mesmo caso por “Trazer marcas”. Trazer só acrescenta: nada do que você marcou é tirado.</p>
    ${previa}</div>`;
}
async function lerArquivoTrazer(arquivo) {
  if (!arquivo) return;
  const r = lerArquivoMarcas(await arquivo.text());
  if ("erro" in r) {
    gerTrazer = null;
    gerAviso = r.erro;
  } else {
    gerAviso = "";
    gerTrazer = { entrada: r.ok, previa: previaTrazerMarcas(r.ok) };
  }
  renderGerenciadorMarc();
}
async function confirmarTrazer() {
  if (!gerTrazer) return;
  const { entrada, previa } = gerTrazer;
  const n = [...previa.novos, ...previa.juntam].reduce((s, m) => s + m.itens, 0);
  gerTrazer = null;
  try {
    await trazerMarcasLocais(entrada, previa);
    gerAviso = "";
    toast(n ? `Marcas trazidas: ${n} ${n === 1 ? "marca nova" : "marcas novas"}.` : "Nada de novo para trazer.");
    await depoisDeGerenciar();
  } catch (e) {
    falhaAcao(e);
  }
}
// Depois de mudar: reflete nas mensagens já carregadas, no painel e nos filtros.
async function depoisDeGerenciar() {
  if (VIVO) await sincronizarMarcas(true);
  else atualizarPainelPacote();
  limparFiltroMarc();
  if (CONV.has(S.conv)) manterRolagem(renderMensagens);
  const b = $("#btnFiltroMarc");
  if (b) {
    b.innerHTML = rotuloFiltroMarc();
    b.classList.toggle("filtrando", filtroMarcAtivo());
  }
  atualizarPainelMarc();
  renderMenuFiltroMarc();
  renderGerenciadorMarc();
}
async function salvarMarcadorGer(linha) {
  const nome = linha.dataset.gm,
    m = marcadoresGerenciaveis().find((x) => x.nome === nome);
  if (!m) return;
  const novo = linha.querySelector("[data-gm-nome]").value,
    cor = linha.querySelector("[data-gm-cor]").value;
  try {
    if (VIVO) {
      const mud = {};
      if (normMarc(novo) !== nome) mud.nome = novo;
      if (cor.toLowerCase() !== String(m.cor).toLowerCase()) mud.cor = cor;
      const tecla = linha.querySelector("[data-gm-tecla]").value;
      if (tecla !== (m.tecla || "")) mud.tecla = tecla;
      const coment = linha.querySelector("[data-gm-coment]").value.trim();
      if (coment !== (m.comentario || "")) mud.comentario = coment;
      if (!Object.keys(mud).length) return toast("Nada mudou.");
      const r = await api("PATCH", `/marcadores/${encodeURIComponent(nome)}`, mud);
      if (S.marcF.modo === "nomes" && mud.nome) S.marcF.nomes = S.marcF.nomes.map((x) => (x === nome ? r.nome : x));
      gerAviso = r.tecla_de ? `A tecla ${r.tecla} passou para “${r.nome}” (antes era de “${r.tecla_de}”).` : "";
    } else {
      const n = normMarc(novo) !== normMarc(nome) ? novo : undefined;
      if (m.analista) {
        if (n === undefined && cor.toLowerCase() === String(m.cor).toLowerCase()) return toast("Nada mudou.");
        if (n !== undefined) nomeLocalValido(n, nome); // confere antes de adotar: nome inválido não deve deixar o marcador adotado à toa
        adotarDoAnalista(nome);
      }
      editarMarcadorLocal(nome, { novoNome: n, cor });
      if (S.marcF.modo === "nomes" && n !== undefined) S.marcF.nomes = S.marcF.nomes.map((x) => (x === nome ? n.trim().replace(/\s+/g, " ") : x));
      gerAviso = "";
    }
    toast("Marcador salvo.");
    await depoisDeGerenciar();
  } catch (e) {
    falhaAcao(e);
  }
}
async function apagarMarcadorGer(nome) {
  try {
    const n = VIVO
      ? (await api("DELETE", `/marcadores/${encodeURIComponent(nome)}`)).n
      : ehAnalistaVisivel(nome)
        ? esconderDoAnalista(nome)
        : apagarMarcadorLocal(nome);
    gerApagando = null;
    gerAviso = "";
    toast(`Marcador “${nome}” apagado (estava em ${n} ${n === 1 ? "mensagem" : "mensagens"}).`);
    await depoisDeGerenciar();
  } catch (e) {
    falhaAcao(e);
  }
}
async function restaurarGer() {
  gerRestaurando = false;
  const { restaurados, recusados } = restaurarDoAnalista();
  gerAviso = recusados.length ? `Renomeie ou apague seu marcador ${recusados.map((x) => `“${x}”`).join(", ")} antes de restaurar o do analista.` : "";
  toast(
    restaurados ? `${restaurados} ${restaurados === 1 ? "marcador do analista restaurado" : "marcadores do analista restaurados"}.` : "Nada foi restaurado.",
  );
  await depoisDeGerenciar();
}
document.addEventListener("click", (e) => {
  if (!gerAberto) return;
  const t = e.target;
  if (t.id === "gerMarc" || t.closest("[data-gm-fechar]")) return fecharGerenciadorMarc();
  if (t.closest("[data-gm-levar]")) return levarMarcasLocais();
  if (t.closest("[data-gm-trazer]")) return $("#gmArquivo")?.click();
  if (t.closest("[data-gm-trazer-ok]")) return confirmarTrazer();
  if (t.closest("[data-gm-trazer-nao]")) {
    gerTrazer = null;
    return renderGerenciadorMarc();
  }
  const linha = t.closest("[data-gm]");
  if (t.closest("[data-gm-salvar]") && linha) return salvarMarcadorGer(linha);
  if (t.closest("[data-gm-apagar]") && linha) {
    gerApagando = linha.dataset.gm;
    return renderGerenciadorMarc();
  }
  if (t.closest("[data-gm-apagar-nao]")) {
    gerApagando = null;
    return renderGerenciadorMarc();
  }
  if (t.closest("[data-gm-apagar-ok]") && linha) return apagarMarcadorGer(linha.dataset.gm);
  if (t.closest("[data-gm-restaurar]")) {
    gerRestaurando = true;
    return renderGerenciadorMarc();
  }
  if (t.closest("[data-gm-restaurar-nao]")) {
    gerRestaurando = false;
    return renderGerenciadorMarc();
  }
  if (t.closest("[data-gm-restaurar-ok]")) return restaurarGer();
});
document.addEventListener("change", (e) => {
  if (gerAberto && e.target.id === "gmArquivo") {
    const f = e.target.files?.[0];
    e.target.value = "";
    void lerArquivoTrazer(f);
  }
});
document.addEventListener(
  "keydown",
  (e) => {
    if (gerAberto && e.key === "Escape") {
      e.stopPropagation();
      fecharGerenciadorMarc();
    }
  },
  true,
);
