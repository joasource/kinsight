/* ─── Pergunte à IA ─── */
// Ao vivo: perguntar (quem tem escrita), acompanhar, cancelar, levar às notas e apagar (admin). No pacote: as
// respostas salvas que vieram com a camada "Perguntas à IA", só para ler e copiar.
const PERG = new Map(); // alvo → { perguntas, pode_perguntar, pode_apagar, previa }
const pergRasc = new Map(); // alvo → texto em digitação
const MODO_PERG = {
  inteira: "conversa inteira",
  trechos: "trechos ligados à pergunta",
  varredura: "conversa toda, em lotes",
};
let pergTimer = null;
const alvoDe = (c) => String(c.id);
const pergAtual = () => {
  const c = CONV.get(S.conv);
  return c ? PERG.get(alvoDe(c)) : null;
};
const dataHoraLocal = (iso) => {
  if (!iso) return "";
  const d = new Date(iso);
  return isNaN(d) ? iso : d.toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });
};
function secPerguntas(c) {
  if (!VIVO && !(TEM("perguntas") && c.perguntas?.length)) return "";
  const n = VIVO ? PERG.get(alvoDe(c))?.perguntas.length : c.perguntas.length;
  return `<div class="sec perg${S.pergAberto ? " aberta" : ""}" id="perg"><h3><button class="perg-abre" data-perg-abre aria-expanded="${S.pergAberto}" title="${S.pergAberto ? "Recolher" : "Expandir"}">${ICON.chevron}<span>Pergunte à IA</span><span class="n" id="pergN">${n || ""}</span></button></h3><div class="perg-corpo"${S.pergAberto ? "" : " hidden"}><div id="pergForm"></div><div id="pergLista"></div></div></div>`;
}
function abrirPerguntas(abrir) {
  S.pergAberto = abrir;
  const el = $("#perg");
  if (!el) return;
  el.classList.toggle("aberta", abrir);
  el.querySelector(".perg-corpo").hidden = !abrir;
  const b = el.querySelector("[data-perg-abre]");
  b.setAttribute("aria-expanded", abrir);
  b.title = abrir ? "Recolher" : "Expandir";
}
function iniciarPerguntas(c) {
  if (!$("#perg")) return;
  if (!VIVO) return renderPergLista(c);
  const alvo = alvoDe(c);
  renderPergForm(c);
  renderPergLista(c);
  if (!PERG.has(alvo)) carregarPerguntas(alvo);
  else vigiarPerguntas();
}
async function carregarPerguntas(alvo) {
  const q = `?alvo=${encodeURIComponent(alvo)}`;
  try {
    const [l, pv] = await Promise.all([api("GET", "/perguntas" + q), api("GET", "/perguntas/previa" + q).catch(() => null)]);
    PERG.set(alvo, { ...l, previa: pv });
  } catch (e) {
    if (e instanceof SemSessao) return falha(e);
    PERG.set(alvo, {
      perguntas: [],
      pode_perguntar: false,
      pode_apagar: false,
      previa: null,
      erro: e.message,
    });
  }
  const c = CONV.get(S.conv);
  if (c && alvoDe(c) === alvo && $("#perg")) {
    renderPergForm(c);
    renderPergLista(c);
    vigiarPerguntas();
  }
}
const plural = (n, um, varios) => `${n} ${n === 1 ? um : varios}`;
const duracao = (s) =>
  s < 60 ? `${Math.round(s)} s` : s < 3600 ? `${Math.round(s / 60)} min` : `${Math.floor(s / 3600)} h ${Math.round((s % 3600) / 60)} min`;
const milTokens = (t) => (t >= 1000 ? `${Math.round(t / 1000).toLocaleString("pt-BR")} mil` : String(t));
// Chamadas e tempo previstos da varredura (média por chamada no caso)
const custoVarredura = (pv) => `${plural(pv.chamadas_varredura, "chamada", "chamadas")} à IA, ~${duracao(pv.chamadas_varredura * (pv.segundos_chamada || 15))}`;
function textoPrevia(pv) {
  if (!pv) return "";
  if (pv.erro) return `<span class="perg-alerta">Perfil de IA do caso com problema: ${esc(pv.erro)}</span>`;
  const n = `${pv.itens} ${pv.itens === 1 ? "item" : "itens"}`;
  let t = pv.cabe_inteira
    ? `${n} · cabe inteira na janela do modelo <b>${esc(pv.modelo)}</b>: a IA lê a conversa toda.`
    : `${n} · não cabe de uma vez na janela do modelo <b>${esc(pv.modelo)}</b> (${pv.janela} tokens): a pergunta usa os trechos mais ligados a ela (${pv.busca_significado ? "busca por significado e por palavras" : "busca por palavras; a busca por significado não foi preparada neste caso"}). Para ler tudo, use “Varrer a conversa toda” (${custoVarredura(pv)}).`;
  if (pv.remoto) t += ` <span class="perg-alerta">Perfil externo: o conteúdo sai desta máquina.</span>`;
  return t;
}
function renderPergForm(c) {
  const el = $("#pergForm");
  if (!el) return;
  const alvo = alvoDe(c),
    st = PERG.get(alvo);
  if (!st) {
    el.innerHTML = `<p class="pequeno">Carregando…</p>`;
    return;
  }
  if (st.erro) {
    el.innerHTML = `<p class="pequeno perg-alerta">${esc(st.erro)}</p>`;
    return;
  }
  if (!st.pode_perguntar) {
    el.innerHTML = `<p class="pequeno">Só quem tem acesso de escrita ao caso pode perguntar. As respostas salvas aparecem abaixo.</p>`;
    return;
  }
  const seg = S.pergSeg && st.perguntas.find((p) => p.id === S.pergSeg);
  const pv = st.previa;
  el.innerHTML = `${seg ? `<div class="perg-seg">Em seguida a: <i>${esc(seg.pergunta)}</i><button class="iconbtn" data-perg-semseg title="Pergunta nova, sem seguimento">${ICON.fechar}</button></div>` : ""}
    <textarea id="pergTexto" rows="3" maxlength="2000" placeholder="${seg ? "Pergunta de seguimento…" : "Ex.: Quando e onde combinam a entrega do dinheiro?"}">${esc(pergRasc.get(alvo) || "")}</textarea>
    <div class="acoes perg-bts"><button class="prim" data-perguntar title="Ctrl+Enter">Perguntar</button>${pv && !pv.cabe_inteira && !pv.erro ? `<button data-perg-varrer title="Lê a conversa toda em lotes e junta as respostas no fim (${custoVarredura(pv)})">Varrer a conversa toda</button>` : ""}</div>
    <p class="pequeno perg-info">${textoPrevia(pv)}</p>`;
}
const refsNoTexto = (t) =>
  esc(t).replace(/\(#\d+(?:, #\d+)*\)/g, (m) =>
    m.replace(/#(\d+)/g, (_, n) =>
      !VIVO && !porId.has(+n)
        ? `<span class="ref fora" title="Mensagem não incluída neste pacote">#${n}</span>`
        : `<span class="ref" data-ir="${n}">#${n}</span>`,
    ),
  );
// Quanto a resposta leu e custou; os tokens só chegam para o admin (a API tira dos demais e o pacote não leva)
function rodapePergunta(p) {
  const total = p.itens_total,
    lidos = p.itens_lidos ?? total;
  const partes = [esc(MODO_PERG[p.modo] || p.modo)];
  if (total) {
    const pct = lidos >= total ? 100 : Math.min(99, Math.round((lidos / total) * 100));
    partes.push(`leu ${lidos} de ${plural(total, "item", "itens")} (${pct}%)`);
  }
  if (p.modo === "varredura" && p.chamadas) partes.push(plural(p.chamadas, "chamada", "chamadas") + " à IA");
  if (p.tokens_entrada != null) partes.push(`~${milTokens((p.tokens_entrada || 0) + (p.tokens_saida || 0))} tokens`);
  if (p.segundos != null) partes.push(duracao(p.segundos));
  if (p.modelo) partes.push(esc(p.modelo));
  return (
    `<div class="pequeno perg-rodape">${partes.join(" · ")}</div>` +
    (p.busca === "significado_falhou"
      ? `<div class="pequeno perg-alerta">A busca por significado não respondeu a tempo: os trechos vieram só da busca por palavras.</div>`
      : "")
  );
}
// "Conferir lendo a conversa toda": some quando já há varredura da mesma pergunta (pronta ou em andamento)
const temVarredura = (st, p) =>
  st.perguntas.some(
    (x) => x.modo === "varredura" && x.pergunta === p.pergunta && x.anterior_id === p.anterior_id && (x.estado === "pronta" || x.estado === "pensando"),
  );
function cartaoPergunta(p, st, c) {
  const pode = VIVO && st?.pode_perguntar,
    conversa = !ehColecao(c);
  const meta = [p.autor, dataHoraLocal(p.criada_em), p.anterior_id ? "seguimento" : ""].filter(Boolean).map(esc).join(" · ");
  let corpo = "",
    acoes = [];
  if (p.estado === "pensando") {
    const seg = Math.max(0, Math.round((Date.now() - new Date(p.criada_em)) / 1000));
    const lote = p.modo === "varredura" && p.total ? ` · parte ${Math.min(p.feito + 1, p.total)} de ${p.total}` : "";
    corpo = `<div class="perg-pensa"><span class="perg-spin"></span>${p.cancelar ? "Cancelando…" : `A IA está lendo (${esc(MODO_PERG[p.modo])})${lote}`} · ${seg} s</div>`;
    if (pode && !p.cancelar) acoes.push(`<button data-perg-cancelar="${p.id}">Cancelar</button>`);
  } else if (p.estado === "pronta" && p.resposta) {
    corpo =
      `<div class="aviso-ia">Texto gerado por IA a partir dos itens citados — confira nas mensagens (toque nos números).</div>` +
      p.resposta.paragrafos
        .map(
          (x) =>
            `<p${x.divergencia ? ` class="perg-div"` : ""}>${x.divergencia ? `<span class="perg-div-r">${DIVERGENCIA}</span>` : ""}${refsNoTexto(x.texto)}${/\(#\d/.test(x.texto) ? "" : refs(x.itens)}${x.sem_fonte ? ` <span class="perg-sf">sem item de apoio</span>` : ""}${x.data_conferir ? `<span class="perg-data">${esc(avisoData(x))}</span>` : ""}</p>`,
        )
        .join("") +
      rodapePergunta(p);
    const pv = st?.previa;
    if (pode && p.modo === "trechos" && !temVarredura(st, p))
      acoes.push(
        `<button data-perg-conferir="${p.id}" title="Faz a mesma pergunta lendo a conversa toda em lotes; esta resposta continua salva">Conferir lendo a conversa toda${pv && !pv.erro ? ` (${custoVarredura(pv)})` : ""}</button>`,
      );
    acoes.push(`<button data-perg-copiar="${p.id}">Copiar para o Word</button>`);
    if (pode && conversa) acoes.push(`<button data-perg-nota="${p.id}">Virar nota do analista</button>`);
    if (pode) acoes.push(`<button data-perg-seguir="${p.id}">Perguntar em seguida</button>`);
  } else {
    corpo = `<div class="perg-erro">${p.estado === "cancelada" ? "Cancelada." : esc(p.erro || "A IA não respondeu.")}</div>`;
    if (pode) acoes.push(`<button data-perg-denovo="${p.id}">Perguntar de novo</button>`);
  }
  if (VIVO && st?.pode_apagar && p.estado !== "pensando") {
    acoes.push(
      S.pergApagar === p.id
        ? `<input class="perg-motivo" id="pergMotivo" maxlength="500" placeholder="Motivo (fica na auditoria)"><button class="perigo" data-perg-apagar-ok="${p.id}">Apagar</button><button data-perg-apagar-nao>Voltar</button>`
        : `<button class="perigo" data-perg-apagar="${p.id}">Apagar</button>`,
    );
  }
  return `<div class="perg-item" data-perg="${p.id}"><div class="perg-q">${esc(p.pergunta)}</div>${meta ? `<div class="perg-meta">${meta}</div>` : ""}${corpo}${acoes.length ? `<div class="acoes">${acoes.join("")}</div>` : ""}</div>`;
}
function renderPergLista(c) {
  const el = $("#pergLista");
  if (!el) return;
  const st = VIVO ? PERG.get(alvoDe(c)) : null;
  const lista = VIVO ? st?.perguntas || [] : c.perguntas || [];
  if ($("#pergN")) $("#pergN").textContent = lista.length || "";
  const foco = document.activeElement?.id === "pergMotivo" ? $("#pergMotivo").value : null;
  el.innerHTML = lista.length
    ? [...lista]
        .reverse()
        .map((p) => cartaoPergunta(p, st, c))
        .join("")
    : VIVO && st
      ? `<p class="pequeno">Nenhuma pergunta ainda. A resposta fica salva aqui, com os itens citados, para quem abrir esta conversa.</p>`
      : "";
  if (foco != null && $("#pergMotivo")) {
    $("#pergMotivo").value = foco;
    $("#pergMotivo").focus();
  }
}
function vigiarPerguntas() {
  clearTimeout(pergTimer);
  const st = pergAtual();
  if (!st?.perguntas.some((p) => p.estado === "pensando")) return;
  pergTimer = setTimeout(async () => {
    const c = CONV.get(S.conv),
      agora = pergAtual();
    if (!c || agora !== st) return;
    for (const p of st.perguntas.filter((x) => x.estado === "pensando")) {
      try {
        const novo = await api("GET", `/perguntas/${p.id}`);
        Object.assign(p, novo);
        if (novo.estado === "pronta") toast("A IA respondeu.");
      } catch (e) {
        if (e instanceof SemSessao) return falha(e);
      }
    }
    renderPergLista(c);
    vigiarPerguntas();
  }, 1500);
}
async function perguntar(varrer) {
  const c = CONV.get(S.conv),
    st = pergAtual(),
    ta = $("#pergTexto");
  if (!c || !st || !ta) return;
  const texto = ta.value.trim();
  if (texto.length < 3) {
    toast("Escreva a pergunta.", true);
    ta.focus();
    return;
  }
  const bts = document.querySelectorAll(".perg-bts button");
  bts.forEach((b) => (b.disabled = true));
  if (
    await enviarPergunta(c, st, {
      pergunta: texto,
      varrer: !!varrer,
      anterior_id: S.pergSeg || null,
    })
  ) {
    pergRasc.delete(alvoDe(c));
    S.pergSeg = null;
    renderPergForm(c);
  } else bts.forEach((b) => (b.disabled = false));
}
async function enviarPergunta(c, st, corpo) {
  try {
    st.perguntas.push(await api("POST", "/perguntas", { alvo: alvoDe(c), ...corpo }));
  } catch (e) {
    falhaAcao(e);
    return false;
  }
  renderPergLista(c);
  vigiarPerguntas();
  return true;
}
async function acaoPergunta(t) {
  const c = CONV.get(S.conv),
    st = pergAtual();
  if (!c) return;
  const achar = (id) => (VIVO ? st?.perguntas : c.perguntas)?.find((p) => p.id === +id);
  let b;
  if (t.closest("[data-perg-abre]")) return abrirPerguntas(!S.pergAberto);
  if ((b = t.closest("[data-perguntar]"))) return perguntar(false);
  if ((b = t.closest("[data-perg-varrer]"))) return perguntar(true);
  if ((b = t.closest("[data-perg-copiar]"))) return copiarResposta(achar(b.dataset.pergCopiar), c);
  if ((b = t.closest("[data-perg-conferir]"))) {
    const p = achar(b.dataset.pergConferir);
    b.disabled = true;
    if (
      p &&
      (await enviarPergunta(c, st, {
        pergunta: p.pergunta,
        varrer: true,
        anterior_id: p.anterior_id || null,
      }))
    )
      toast("A IA vai ler a conversa toda; a resposta nova aparece acima.");
    else b.disabled = false;
    return;
  }
  if ((b = t.closest("[data-perg-semseg]"))) {
    S.pergSeg = null;
    return renderPergForm(c);
  }
  if ((b = t.closest("[data-perg-seguir]")) || (b = t.closest("[data-perg-denovo]"))) {
    const p = achar(b.dataset.pergSeguir || b.dataset.pergDenovo);
    if (b.dataset.pergSeguir) S.pergSeg = p.id;
    else {
      pergRasc.set(alvoDe(c), p.pergunta);
      S.pergSeg = p.anterior_id && achar(p.anterior_id) ? p.anterior_id : null;
    }
    renderPergForm(c);
    const ta = $("#pergTexto");
    ta?.focus();
    ta?.scrollIntoView({ block: "center", behavior: "smooth" });
    return;
  }
  if ((b = t.closest("[data-perg-cancelar]"))) {
    b.disabled = true;
    try {
      Object.assign(achar(b.dataset.pergCancelar), await api("POST", `/perguntas/${b.dataset.pergCancelar}/cancelar`));
    } catch (e) {
      falhaAcao(e);
    }
    return renderPergLista(c);
  }
  if ((b = t.closest("[data-perg-nota]"))) {
    b.disabled = true;
    try {
      await api("POST", `/perguntas/${b.dataset.pergNota}/nota`);
      toast("Pergunta e resposta acrescentadas às notas da conversa.");
      await recarregar();
    } catch (e) {
      falhaAcao(e);
      b.disabled = false;
    }
    return;
  }
  if ((b = t.closest("[data-perg-apagar]"))) {
    S.pergApagar = +b.dataset.pergApagar;
    renderPergLista(c);
    $("#pergMotivo")?.focus();
    return;
  }
  if (t.closest("[data-perg-apagar-nao]")) {
    S.pergApagar = null;
    return renderPergLista(c);
  }
  if ((b = t.closest("[data-perg-apagar-ok]"))) {
    const motivo = ($("#pergMotivo")?.value || "").trim();
    if (motivo.length < 3) {
      toast("Escreva o motivo (fica na auditoria).", true);
      $("#pergMotivo")?.focus();
      return;
    }
    b.disabled = true;
    try {
      await api("POST", `/perguntas/${b.dataset.pergApagarOk}/apagar`, {
        motivo,
      });
      st.perguntas = st.perguntas.filter((p) => p.id !== +b.dataset.pergApagarOk);
      if (S.pergSeg === +b.dataset.pergApagarOk) S.pergSeg = null;
      S.pergApagar = null;
      toast("Pergunta apagada.");
      renderPergForm(c);
      renderPergLista(c);
    } catch (e) {
      falhaAcao(e);
      b.disabled = false;
    }
  }
}
const DIVERGENCIA = "Divergência entre partes da conversa";
function avisoData(x) {
  const dc = x.data_conferir;
  if (!dc) return "";
  const um = dc.datas.length === 1;
  const itens = dc.itens.length ? `dos itens citados (${dc.itens.join(", ")})` : "dos itens citados";
  return `${um ? "Data" : "Datas"} ${dc.datas.join(", ")} ${um ? "não bate com a data" : "não batem com as datas"} ${itens}, confira.`;
}
// O quanto do material a resposta leu, para quem recebe o texto no Word
function baseResposta(p, c) {
  const total = p.itens_total;
  if (!total) return "";
  const de = ehColecao(c) ? "da coleção" : "da conversa";
  if (p.modo === "trechos")
    return `Resposta baseada em ${p.itens_lidos ?? "?"} de ${plural(total, "item", "itens")} ${de} (trechos ligados à pergunta); o restante não foi lido pela IA.`;
  return `Resposta baseada ${total === 1 ? "no único item" : `nos ${total} itens`} ${de} (${p.modo === "varredura" ? "lida toda, em lotes" : "lida inteira"}).`;
}
async function copiarResposta(p, c) {
  if (!p?.resposta) return;
  const f = "font-family:Calibri,Arial,sans-serif;font-size:11pt;margin:0 0 8pt";
  const itens = (x) => (x.itens.length && !/\(#\d/.test(x.texto) ? ` (itens ${x.itens.map((i) => "#" + i).join(", ")})` : "");
  const cab = `Pergunta à IA — ${c.nome} · ${dataHoraLocal(p.respondida_em || p.criada_em)}${p.modelo ? " · " + p.modelo : ""}`;
  const aviso = "Texto gerado por IA a partir dos itens citados — conferir nos itens.";
  const base = baseResposta(p, c);
  const r = {
    html: `<html><head><meta charset="utf-8"></head><body><p style="${f}"><b>${esc(cab)}</b></p><p style="${f}"><i>${esc(p.pergunta)}</i></p>${base ? `<p style="${f};font-size:9pt;color:#555">${esc(base)}</p>` : ""}${p.resposta.paragrafos.map((x) => `<p style="${f}">${x.divergencia ? `<b>${DIVERGENCIA}:</b> ` : ""}${esc(x.texto + itens(x))}${x.data_conferir ? ` <span style="color:#9a6700">[${esc(avisoData(x))}]</span>` : ""}</p>`).join("")}<p style="${f};font-size:9pt;color:#9a6700">${esc(aviso)}</p></body></html>`,
    texto: [
      cab,
      p.pergunta,
      ...(base ? [base] : []),
      ...p.resposta.paragrafos.map((x) => (x.divergencia ? DIVERGENCIA + ": " : "") + x.texto + itens(x) + (x.data_conferir ? ` [${avisoData(x)}]` : "")),
      aviso,
    ].join("\n\n"),
  };
  let ok = false;
  try {
    if (window.ClipboardItem && navigator.clipboard?.write && window.isSecureContext) {
      await navigator.clipboard.write([
        new ClipboardItem({
          "text/html": new Blob([r.html], { type: "text/html" }),
          "text/plain": new Blob([r.texto], { type: "text/plain" }),
        }),
      ]);
      ok = true;
    }
  } catch {
    ok = false;
  }
  if (!ok) ok = copiarAntigo(r);
  if (ok) toast("Resposta copiada — cole no Word (Ctrl+V).");
  else mostrarParaCopiar(r);
}
