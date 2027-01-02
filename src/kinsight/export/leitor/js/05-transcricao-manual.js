/* ─── Transcrição manual: o analista escreve (ou corrige) a transcrição de um áudio no leitor exportado e no Caso portátil ─── */
// Mesmo desenho das marcas locais (05-marcas-locais.js): fica só neste navegador, em `kinsight.transcricoes.<pacote_id>` (cifrado com a chave da
// sessão em pacote com senha). O texto do analista sempre prepondera: toma o lugar de `it.transcricao` e a da máquina vai para `transcricao_auto`,
// então busca, cópia e PDF (que leem `it.transcricao`) enxergam o texto certo sem mudar. Nada disso altera o pacote nem o caso.
let TRANSC_LOCAIS = {}; // { id: { texto, em } }
const CHAVE_TRANSC_LOCAIS = () => `kinsight.transcricoes.${P.pacote_id}`;
const TIPO_ARQUIVO_TRANSC = "kinsight-transcricoes-do-pacote";
const MAX_TEXTO_TRANSC = 200000;
// Só onde o leitor não tem servidor e grava no navegador (o pacote traz o pacote_id).
// Ao vivo (com escrita no caso) grava no próprio caso pela API; no pacote, só neste navegador.
const podeTranscrever = () => (VIVO ? podeEditar() : !!P?.pacote_id);
const temTranscLocais = () => Object.keys(TRANSC_LOCAIS).length > 0;
// Rótulo: o do analista (do pacote ou escrito aqui) é "manual"; o resto, da máquina.
const ehTranscManual = (it) => !!it.transcricao_manual;
// O que sai do leitor (Word, texto copiado, PDF) tem de dizer quando o texto é do analista, como o balão na tela.
const rotuloTransc = (it) => (ehTranscManual(it) ? "Transcrição manual" : `Transcrição${it.conf != null ? ` (confiança ${Math.round(it.conf * 100)}%)` : ""}`);
const rotuloExtr = (e) => (e.manual && e.tipo === "fala" ? `${e.rotulo} (transcrição manual)` : e.rotulo);
// O pacote levou a camada do analista? Sem ela, o texto escrito aqui continua valendo (é do próprio navegador).
const podeVerAutomatica = () => TEM("transcricao_auto") || TEM("transcricao");

async function carregarTranscLocais() {
  TRANSC_LOCAIS = {};
  if (!P?.pacote_id) return;
  try {
    let bruto = localStorage.getItem(CHAVE_TRANSC_LOCAIS());
    if (!bruto) return;
    if (window.COFRE_CFG) {
      if (!window.Cofre?.decifrarTexto) return;
      bruto = await window.Cofre.decifrarTexto(`transcricoes:${P.pacote_id}`, bruto);
    }
    const o = JSON.parse(bruto);
    if (o?.tipo !== TIPO_ARQUIVO_TRANSC || !o.itens || typeof o.itens !== "object" || Array.isArray(o.itens)) return;
    if (o.pacote !== P.pacote_id && !(o.caso && o.caso === P.caso_uid)) return;
    for (const [id, v] of Object.entries(o.itens))
      if (/^\d+$/.test(id) && v && typeof v.texto === "string" && v.texto.trim() && v.texto.length <= MAX_TEXTO_TRANSC)
        TRANSC_LOCAIS[id] = { texto: v.texto, em: typeof v.em === "string" ? v.em : null, sha: typeof v.sha === "string" ? v.sha : null };
  } catch {
    /* sem armazenamento, ilegível ou de outra senha: sem transcrições locais */
  }
}
let gravandoTransc = Promise.resolve();
function guardarTranscLocais() {
  const texto = JSON.stringify(
    { tipo: TIPO_ARQUIVO_TRANSC, versao: 1, caso: P.caso_uid || null, pacote: P.pacote_id, itens: TRANSC_LOCAIS, gerado_em: new Date().toISOString() },
    null,
    2,
  );
  gravandoTransc = gravandoTransc.then(async () => {
    try {
      const bruto = window.COFRE_CFG ? await window.Cofre.cifrarTexto(`transcricoes:${P.pacote_id}`, texto) : texto;
      localStorage.setItem(CHAVE_TRANSC_LOCAIS(), bruto);
    } catch {
      toast("Não foi possível guardar a transcrição neste navegador (armazenamento cheio ou bloqueado). Vale só até fechar a página.", true);
    }
  });
  return gravandoTransc;
}
// Põe o texto escrito aqui no lugar do que o item trazia; guarda o original em `_t0` para poder voltar.
function aplicarTranscLocal(it) {
  if (it.tipo !== "audio") return;
  const l = TRANSC_LOCAIS[String(it.id)];
  if (!it._t0) {
    if (!l) return;
    it._t0 = { transcricao: it.transcricao, conf: it.conf, manual: it.transcricao_manual, auto: it.transcricao_auto, conf_auto: it.conf_auto };
  }
  const o = it._t0;
  if (!l) {
    Object.assign(it, { transcricao: o.transcricao, conf: o.conf, transcricao_manual: o.manual, transcricao_auto: o.auto, conf_auto: o.conf_auto });
    delete it._t0;
    return;
  }
  // a automática que fica de lado: a que já estava guardada (o pacote tinha manual) ou a que estava em uso
  const auto = o.manual ? o.auto : o.transcricao;
  it.transcricao = l.texto;
  it.conf = null;
  it.transcricao_manual = 1;
  it.transcricao_auto = auto || undefined;
  it.conf_auto = o.manual ? o.conf_auto : o.conf;
}
function aplicarTranscLocaisTodas() {
  for (const { it } of porId.values()) aplicarTranscLocal(it);
}

// Ícones discretos do rótulo da transcrição (copiar e corrigir): sem texto, com dica; o mesmo código serve ao ao vivo, ao pacote e ao portátil.
const ICO_COPIAR =
  '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>';
const ICO_LAPIS =
  '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z"/></svg>';

// O bloco de transcrição do balão do áudio: rótulo (manual ou automática) com os ícones de copiar e corrigir, texto e a automática substituída.
function transcricaoHtml(it, tr) {
  const dica = `Escrever ou corrigir a transcrição deste áudio${VIVO ? " (grava no caso)" : " (fica só neste navegador)"}`;
  if (!it.transcricao) {
    const botao = podeTranscrever() ? `<div class="tm-acoes"><button class="tm-btn" data-tm="${it.id}" title="${dica}">Transcrever à mão</button></div>` : "";
    return aviso(`Sem transcrição${it.st_transc ? ` (${esc(it.st_transc.replace(/_/g, " "))})` : ""}.`) + botao;
  }
  const manual = ehTranscManual(it);
  const rot = manual ? "Transcrição manual" : `Transcrição automática${it.conf != null ? ` · confiança ${Math.round(it.conf * 100)}%` : ""}`;
  const icones =
    `<button class="tm-ico" type="button" data-tmcopiar="${it.id}" title="Copiar transcrição" aria-label="Copiar transcrição">${ICO_COPIAR}</button>` +
    (podeTranscrever()
      ? `<button class="tm-ico" type="button" data-tm="${it.id}" title="${dica}" aria-label="Corrigir transcrição">${ICO_LAPIS}</button>`
      : "");
  let h = `<div class="transc${manual ? " manual" : ""}"><span class="rot rot-tm"><span class="rot-txt">${rot}${it.duracao ? " · " + dur(it.duracao) : ""}</span>${icones}</span>${marcar(it.transcricao, tr)}</div>`;
  if (manual && it.transcricao_auto && podeVerAutomatica())
    h += `<details class="transc-auto"><summary>Transcrição automática (substituída)${it.conf_auto != null ? ` · confiança ${Math.round(it.conf_auto * 100)}%` : ""}</summary><div class="transc">${marcar(it.transcricao_auto, tr)}</div></details>`;
  return h;
}

async function copiarTranscricao(id) {
  const tx = porId.get(id)?.it.transcricao;
  if (!tx) return;
  let ok = false;
  try {
    await navigator.clipboard.writeText(tx);
    ok = true;
  } catch {
    ok = copiarAntigo({ html: esc(tx), texto: tx });
  }
  toast(ok ? "Transcrição copiada." : "Não foi possível copiar.", !ok);
}

// A transcrição da máquina deste item, esteja ou não coberta pela do analista.
const automaticaDe = (it) => (it._t0 ? (it._t0.manual ? it._t0.auto : it._t0.transcricao) : ehTranscManual(it) ? it.transcricao_auto : it.transcricao) || "";
// O que passa a valer quando o analista desfaz o texto dele (no pacote, pode ser a manual que veio do caso).
function efeitoDeDesfazer(it) {
  if (it._t0?.manual) return "Apaga o seu texto e volta a valer a transcrição manual que veio no pacote.";
  if (automaticaDe(it)) return "Apaga o seu texto e volta a valer a transcrição automática.";
  return "Apaga o seu texto e o áudio volta a ficar sem transcrição.";
}
function fecharEditorTransc() {
  $(".tm-fundo")?.remove();
}
function abrirEditorTransc(id) {
  const reg = porId.get(id);
  if (!reg || !podeTranscrever()) return;
  fecharEditorTransc();
  const it = reg.it;
  const f = document.createElement("div");
  f.className = "tm-fundo modal";
  const tem = VIVO ? ehTranscManual(it) : !!TRANSC_LOCAIS[String(id)];
  f.innerHTML = `<div class="tm-caixa" role="dialog" aria-modal="true" aria-label="Transcrição manual do item #${id}">
    <h3>Transcrição manual · item #${id}</h3>
    <p class="tm-ajuda">Escreva o que a pessoa diz. ${VIVO ? "Grava no caso (com registro na auditoria)" : "Fica só neste navegador (use “Levar transcrições” para guardar em arquivo)"} e passa a valer no lugar da automática, que continua visível ao lado.</p>
    <textarea class="tm-texto" rows="10" spellcheck="true"></textarea>
    ${automaticaDe(it) ? `<button class="tm-copiar" type="button">Partir do texto automático</button>` : ""}
    ${tem ? `<div class="tm-desfazer"><span>${efeitoDeDesfazer(it)}</span><button class="tm-descartar" type="button">Desfazer transcrição manual</button></div>` : ""}
    <div class="tm-rodape">
      ${
        VIVO
          ? ""
          : `<button class="tm-levar" type="button" title="Salvar em arquivo todas as transcrições que você escreveu neste pacote">Levar todas</button>
      <button class="tm-trazer" type="button" title="Trazer transcrições de um arquivo levado antes">Trazer…</button>
      <input class="tm-arquivo" type="file" accept=".json,application/json" hidden>`
      }
      <span class="tm-esp"></span>
      <button class="tm-cancelar" type="button">Cancelar</button>
      <button class="tm-salvar" type="button">Salvar</button>
    </div></div>`;
  document.body.appendChild(f);
  const ta = $(".tm-texto", f);
  ta.value = (VIVO ? null : TRANSC_LOCAIS[String(id)]?.texto) ?? (ehTranscManual(it) ? it.transcricao : "");
  ta.focus();
  const refazer = () => manterRolagem(renderMensagens);
  f.addEventListener("click", async (e) => {
    const t = e.target;
    if (VIVO && (t.closest(".tm-descartar") || t.closest(".tm-salvar"))) {
      const salvar = !!t.closest(".tm-salvar");
      const texto = ta.value.replace(/\r\n/g, "\n").trim();
      if (salvar && !texto) return toast("Escreva a transcrição ou use Cancelar.", true);
      if (salvar && texto.length > MAX_TEXTO_TRANSC) return toast("O texto é grande demais.", true);
      try {
        if (salvar)
          await api("PUT", `/transcricao/audios/${id}/manual`, {
            segmentos: [{ texto }],
          });
        else await api("DELETE", `/transcricao/audios/${id}/manual`);
        await carregarConversa(reg.c.id, true); // o servidor devolve o item já com a camada certa
      } catch (err) {
        return toast("Não foi possível gravar: " + err.message, true);
      }
      fecharEditorTransc();
      refazer();
      return toast(salvar ? "Transcrição manual gravada no caso." : "Transcrição manual desfeita.");
    }
    if (t === f || t.closest(".tm-cancelar")) return fecharEditorTransc();
    if (t.closest(".tm-levar")) return levarTranscLocais();
    if (t.closest(".tm-trazer")) return $(".tm-arquivo", f).click();
    if (t.closest(".tm-copiar")) {
      ta.value = automaticaDe(it);
      ta.focus();
      return;
    }
    if (t.closest(".tm-descartar")) {
      delete TRANSC_LOCAIS[String(id)];
      aplicarTranscLocal(it);
      guardarTranscLocais();
      fecharEditorTransc();
      refazer();
      return toast("Transcrição manual desfeita.");
    }
    if (t.closest(".tm-salvar")) {
      const texto = ta.value.replace(/\r\n/g, "\n").trim();
      if (!texto) return toast("Escreva a transcrição ou use Cancelar.", true);
      if (texto.length > MAX_TEXTO_TRANSC) return toast("O texto é grande demais.", true);
      // `sha`: o SHA-256 da mídia, para quem importar no kinsight conferir que o número do item aponta para a mesma mídia.
      TRANSC_LOCAIS[String(id)] = {
        texto,
        em: new Date().toISOString(),
        sha: it.sha256 || null,
      };
      aplicarTranscLocal(it);
      guardarTranscLocais();
      fecharEditorTransc();
      refazer();
      toast("Transcrição manual salva neste navegador.");
    }
  });
  $(".tm-arquivo", f)?.addEventListener("change", async (e) => {
    const arq = e.target.files?.[0];
    if (!arq) return;
    const r = lerArquivoTransc(await arq.text());
    if (r.erro) return toast(r.erro, true);
    const { entraram, mantidas } = trazerTranscLocais(r.ok);
    fecharEditorTransc();
    refazer();
    toast(`${entraram} transcrição(ões) trazida(s)${mantidas ? `; ${mantidas} ficou(aram) como estava(m) por serem mais recentes aqui` : ""}.`);
  });
  f.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      e.stopPropagation();
      fecharEditorTransc();
    }
  });
}
document.addEventListener("click", (e) => {
  const c = e.target.closest?.("[data-tmcopiar]");
  if (c) return copiarTranscricao(+c.dataset.tmcopiar);
  const b = e.target.closest?.("[data-tm]");
  if (b) abrirEditorTransc(+b.dataset.tm);
});

// Levar em arquivo (e trazer de volta): só acrescenta/atualiza; o mesmo caso é exigido, como nas marcas.
function levarTranscLocais() {
  if (!temTranscLocais()) return toast("Você ainda não escreveu nenhuma transcrição neste pacote.", true);
  const texto = JSON.stringify(
    { tipo: TIPO_ARQUIVO_TRANSC, versao: 1, caso: P.caso_uid || null, pacote: P.pacote_id, itens: TRANSC_LOCAIS, gerado_em: new Date().toISOString() },
    null,
    2,
  );
  const url = URL.createObjectURL(new Blob([texto], { type: "application/json" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = `transcricoes-${P.pacote_id}.json`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function lerArquivoTransc(texto) {
  let o;
  try {
    o = JSON.parse(texto);
  } catch {
    return { erro: "Este arquivo não é de transcrições (não é JSON)." };
  }
  if (!o || o.tipo !== TIPO_ARQUIVO_TRANSC) return { erro: "Este arquivo não é de transcrições do kinsight." };
  if (o.versao !== 1) return { erro: "Este arquivo é de uma versão que este pacote não entende." };
  const mesmoCaso = typeof o.caso === "string" && !!P.caso_uid && o.caso === P.caso_uid;
  if (o.pacote !== P.pacote_id && !mesmoCaso) return { erro: "Estas transcrições são de outro caso e não podem ser importadas neste." };
  if (!o.itens || typeof o.itens !== "object" || Array.isArray(o.itens)) return { erro: "O arquivo está incompleto." };
  const itens = {};
  for (const [id, v] of Object.entries(o.itens)) {
    if (!/^\d+$/.test(id) || !v || typeof v.texto !== "string" || !v.texto.trim() || v.texto.length > MAX_TEXTO_TRANSC)
      return { erro: "Há uma transcrição inválida no arquivo." };
    itens[id] = { texto: v.texto, em: typeof v.em === "string" ? v.em : null, sha: typeof v.sha === "string" ? v.sha : null };
  }
  return { ok: { itens } };
}
// Trazer: o que não existia entra; se já há texto diferente aqui, vale o mais recente (`em`). Devolve quantas entraram e quantas ficaram como estavam.
function trazerTranscLocais(entrada) {
  let entraram = 0,
    mantidas = 0;
  for (const [id, v] of Object.entries(entrada.itens)) {
    const atual = TRANSC_LOCAIS[id];
    if (atual && atual.texto === v.texto) continue;
    if (atual && (atual.em || "") >= (v.em || "")) {
      mantidas++;
      continue;
    }
    TRANSC_LOCAIS[id] = v;
    entraram++;
  }
  if (entraram) {
    aplicarTranscLocaisTodas();
    guardarTranscLocais();
  }
  return { entraram, mantidas };
}
