/* ─── Levar e trazer as marcas em arquivo, no leitor ao vivo (rodapé do Gerenciar marcadores) ─── */
// O arquivo é o mesmo do pacote (v2). Levar baixa as marcas do caso; Trazer usa as rotas de importação da Análise (só o mesmo caso,
// só acrescenta, com prévia e uma decisão por marcador). No pacote quem cuida disso é 05-marcas-locais.js.
let gerImportar = null; // {arquivo, previa, decisoes} à espera de confirmar
const ACOES_IMPORTAR = { criar: "Criar", juntar: "Juntar ao existente", renomear: "Criar com outro nome", pular: "Pular" };
function rodapeMarcasVivo() {
  if (!podeEditar()) return "";
  return `<div class="gm-rodape">
    <div class="gm-acoes"><a class="btn-barra" href="/api/marcadores/exportar${qCaso()}" download title="Baixar um arquivo com os marcadores do caso e as mensagens marcadas">⬇ Levar marcas</a>
    <button class="btn-barra" data-gm-importar title="Trazer para o caso as marcas de um arquivo deste caso">⬆ Trazer marcas</button>
    <input type="file" id="gmImportar" accept="application/json,.json" hidden aria-label="Marcas em arquivo (.json)"></div>
    <p class="pequeno">Levar baixa um arquivo .json com os marcadores do caso (nome, cor e mensagens; fica na auditoria). Trazer lê o arquivo levado daqui, de um leitor exportado ou de um Caso portátil <b>deste caso</b> e só acrescenta.</p>
    ${previaImportarVivo()}</div>`;
}
function previaImportarVivo() {
  if (!gerImportar) return "";
  const { previa, decisoes } = gerImportar;
  const q = (n) => `${n} ${n === 1 ? "mensagem" : "mensagens"}`;
  const linha = (m, i) => {
    const d = decisoes[m.nome];
    const opcoes = Object.entries(ACOES_IMPORTAR)
      .map(([k, r]) => {
        const nao = (k === "criar" && m.existe) || (k === "juntar" && !m.existe);
        return `<option value="${k}"${d.acao === k ? " selected" : ""}${nao ? " disabled" : ""}>${r}</option>`;
      })
      .join("");
    const ja = m.existe ? `o caso já tem “${esc(m.nome_no_caso)}” (${m.ja_marcados} já marcadas)` : "marcador novo";
    return `<div class="gm-imp" data-gm-imp="${i}"><span class="mm-cor" style="background:${esc(m.cor)}"></span><div class="gm-texto"><b>${esc(m.nome)}</b> <span class="pequeno">${q(m.itens)} · ${ja}</span></div>
      <select data-gm-acao aria-label="O que fazer com ${esc(m.nome)}">${opcoes}</select>
      ${d.acao === "renomear" ? `<input type="text" data-gm-novo value="${esc(d.novo_nome)}" maxlength="60" placeholder="Novo nome do marcador" aria-label="Novo nome para ${esc(m.nome)}">` : ""}</div>`;
  };
  const fora = previa.itens_fora_do_caso;
  return `<div class="gm-previa" role="group" aria-label="Trazer marcas">
    <b>Trazer marcas</b>
    ${previa.marcadores.length ? previa.marcadores.map(linha).join("") : `<div class="pequeno">O arquivo não tem marcadores.</div>`}
    ${fora ? `<div class="pequeno">Marcas de itens que o caso não tem ficam de fora: ${fora}.</div>` : ""}
    <div class="gm-acoes">${previa.marcadores.length ? `<button class="btn-barra prim" data-gm-importar-ok>Trazer</button>` : ""}<button class="btn-barra" data-gm-importar-nao>Cancelar</button></div>
  </div>`;
}
async function lerArquivoImportar(f) {
  if (!f) return;
  gerImportar = null;
  gerAviso = "";
  let arquivo;
  try {
    arquivo = JSON.parse(await f.text());
  } catch {
    gerAviso = "Este arquivo não é de marcações (não é JSON).";
    return renderGerenciadorMarc();
  }
  try {
    const previa = await api("POST", "/marcadores/importar/previa", { arquivo });
    const decisoes = Object.fromEntries(previa.marcadores.map((m) => [m.nome, { acao: m.acao_sugerida, novo_nome: "" }]));
    gerImportar = { arquivo, previa, decisoes };
  } catch (e) {
    if (e instanceof SemSessao) return falha(e);
    gerAviso = e.message;
  }
  renderGerenciadorMarc();
}
async function confirmarImportar() {
  if (!gerImportar) return;
  const pedido = gerImportar;
  if (Object.values(pedido.decisoes).some((d) => d.acao === "renomear" && !d.novo_nome.trim())) return toast("Escreva o novo nome do marcador.", true);
  gerImportar = null;
  try {
    const r = await api("POST", "/marcadores/importar", { arquivo: pedido.arquivo, decisoes: pedido.decisoes });
    const n = r.marcadores.reduce((s, m) => s + m.ids.length, 0);
    gerAviso = "";
    const mudou = r.marcadores.some((m) => m.criado || m.ids.length);
    toast(
      mudou ? `Marcas trazidas: ${n} ${n === 1 ? "marca nova" : "marcas novas"}.` : "Nada de novo para trazer.",
      false,
      mudou ? { rotulo: "Desfazer", fazer: () => desfazerImportar(r) } : undefined,
    );
    await depoisDeGerenciar();
  } catch (e) {
    gerImportar = pedido; // a decisão recusada pelo servidor (nome já existe…) pode ser corrigida
    falhaAcao(e);
    renderGerenciadorMarc();
  }
}
// Tira só o que a importação pôs e apaga os marcadores que ela criou.
async function desfazerImportar(r) {
  try {
    for (const m of r.marcadores) {
      if (m.marcador && m.ids.length) await api("POST", "/marcadores/aplicar", { ids: m.ids, marcadores: [m.marcador], remover: true });
      if (m.marcador && m.criado) await api("DELETE", `/marcadores/${encodeURIComponent(m.marcador)}`);
    }
    toast("Importação desfeita.");
    await depoisDeGerenciar();
  } catch (e) {
    falhaAcao(e);
  }
}
document.addEventListener("click", (e) => {
  if (!gerAberto) return;
  if (e.target.closest("[data-gm-importar]")) return $("#gmImportar")?.click();
  if (e.target.closest("[data-gm-importar-ok]")) return confirmarImportar();
  if (e.target.closest("[data-gm-importar-nao]")) {
    gerImportar = null;
    renderGerenciadorMarc();
  }
});
const decisaoDaLinha = (el) => gerImportar?.decisoes[gerImportar.previa.marcadores[+el.closest("[data-gm-imp]")?.dataset.gmImp]?.nome];
document.addEventListener("input", (e) => {
  if (!gerAberto || !e.target.matches("[data-gm-novo]")) return;
  const d = decisaoDaLinha(e.target);
  if (d) d.novo_nome = e.target.value;
});
document.addEventListener("change", (e) => {
  if (!gerAberto) return;
  if (e.target.id === "gmImportar") {
    const f = e.target.files?.[0];
    e.target.value = "";
    void lerArquivoImportar(f);
  } else if (e.target.matches("[data-gm-acao]")) {
    const d = decisaoDaLinha(e.target);
    if (d) d.acao = e.target.value;
    renderGerenciadorMarc();
  }
});
