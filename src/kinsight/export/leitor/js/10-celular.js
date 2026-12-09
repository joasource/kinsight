/* ─── Celular: folha de baixo, menu da mensagem, voltar do aparelho e player de áudio ─── */
const mmss = (s) => {
  s = Math.max(0, Math.round(s || 0));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
};
// O gesto de voltar do iPhone (borda da tela) e o botão voltar do Android andam pelo histórico do navegador.
function empilhar(lv) {
  try {
    history.pushState({ lv }, "", location.href);
  } catch {
    /* sem histórico (arquivo local restrito) */
  }
}
function fecharFolha() {
  const app = $("#app");
  if (!app) return;
  S.folha = null;
  app.classList.remove("ajustes");
  $("#iosFolha")?.classList.remove("on");
  $("#iosVeu")?.classList.remove("on");
  document.querySelectorAll(".pressionado").forEach((el) => el.classList.remove("pressionado"));
  if (S.menuVer) {
    S.menuVer = false;
    renderMenuVer();
  }
}
function abrirFolha(html, folha, cls = "") {
  S.folha = folha;
  const f = $("#iosFolha");
  f.className = "ios-folha on" + (cls ? " " + cls : "");
  f.innerHTML = (cls ? "" : `<div class="alca"></div>`) + html;
  f.scrollTop = 0;
  $("#iosVeu").classList.add("on");
}
function abrirAjustes() {
  fecharFolha();
  S.folha = "ajustes";
  $("#app").classList.add("ajustes");
  $("#iosVeu").classList.add("on");
}
function abrirFolhaObs(id) {
  const obs = document.getElementById("i" + id)?.querySelector(".obs");
  if (!obs) {
    fecharFolha();
    return;
  }
  const cab = obs.querySelector(".obs-cab").innerHTML;
  abrirFolha(
    `<div class="ios-folha-cab"><span class="ios-obs-cab">${cab}</span><button data-ios-fechar>OK</button></div><div class="ios-folha-corpo obs-corpo">${obs.querySelector(".obs-corpo").innerHTML}</div>`,
    { obs: id },
  );
}
function abrirMenu(id) {
  const p = achar(id);
  if (!p) return;
  const it = p.it,
    temObs = !!document.getElementById("i" + id)?.querySelector(".obs");
  const ops = [];
  if (temObs) ops.push(`<button data-ios-obs="${id}">Ver análise da IA</button>`);
  if (V("coment") && podeEditar()) ops.push(`<button data-ios-coment="${id}">${it.coment ? "Editar comentário" : "Comentar"}</button>`);
  if (podeMarcar()) ops.push(`<button data-ios-marc="${id}">Marcadores…</button>`);
  ops.push(`<button data-ios-copiartexto="${id}">Copiar texto</button>`, `<button data-ios-sel="${id}">Selecionar</button>`);
  if (VIVO)
    ops.push(
      `<a href="/explorar?conversas=${p.c.id}&audio=${id}" target="_blank" rel="noopener">Abrir no Explorador</a>`,
      `<a href="${urlMomento(id)}" target="_blank" rel="noopener">No mesmo momento</a>`,
    );
  const quem = it.tipo === "sistema" ? "Aviso" : autor(it) || "";
  const cab = `<div class="ios-menu-cab"><b>${esc(quem)}</b>${quem ? " · " : ""}${dataBr(it.ts)} ${hora(it.ts)}${V("id") ? ` · #${id}` : ""}<div>${esc(previa(it).slice(0, 160))}</div></div>`;
  abrirFolha(
    `<div class="ios-grupo">${cab}${ops.join("")}</div><div class="ios-grupo"><button data-ios-fechar class="forte">Cancelar</button></div>`,
    { menu: id },
    "ios-acoes",
  );
}
async function copiarTexto(id) {
  const it = achar(id)?.it;
  if (!it) return;
  const tx = textoPlano(it);
  let ok = false;
  try {
    await navigator.clipboard.writeText(tx);
    ok = true;
  } catch {
    ok = copiarAntigo({ html: esc(tx), texto: tx });
  }
  toast(ok ? "Texto copiado." : "Não foi possível copiar.", !ok);
}
// O <audio> do navegador fica escondido; no lugar, o player redondo do WhatsApp (tocar, posição, tempo, velocidade).
function iosAudios(root) {
  for (const a of root.querySelectorAll(".bolha audio")) {
    if (a.dataset.ios) continue;
    a.dataset.ios = "1";
    const total = achar(+a.closest(".bolha").id.slice(1))?.it.duracao || 0;
    const ui = document.createElement("div");
    ui.className = "ios-audio";
    ui.innerHTML = `<button class="play" aria-label="Tocar">${ICON.play}</button><input type="range" min="0" max="1000" value="0" aria-label="Posição do áudio"><span class="tempo">${mmss(total)}</span><button class="vel" aria-label="Velocidade">1×</button>`;
    a.after(ui);
    const bt = ui.querySelector(".play"),
      rg = ui.querySelector("input"),
      tp = ui.querySelector(".tempo"),
      vel = ui.querySelector(".vel");
    const d = () => (isFinite(a.duration) && a.duration > 0 ? a.duration : total);
    const pos = () => {
      const t = d();
      const v = t ? Math.min(1000, Math.round((a.currentTime / t) * 1000)) : 0;
      rg.value = v;
      rg.style.setProperty("--p", v / 10 + "%");
    };
    bt.onclick = () => {
      if (a.paused) {
        document.querySelectorAll("#msgs audio").forEach((o) => o !== a && o.pause());
        a.play().catch(() => toast("Não foi possível tocar o áudio.", true));
      } else a.pause();
    };
    a.addEventListener("play", () => {
      bt.innerHTML = ICON.pausa;
      ui.classList.add("tocando");
    });
    a.addEventListener("pause", () => {
      bt.innerHTML = ICON.play;
      ui.classList.remove("tocando");
    });
    a.addEventListener("timeupdate", () => {
      pos();
      tp.textContent = mmss(a.currentTime > 0 ? a.currentTime : d());
    });
    a.addEventListener("loadedmetadata", () => {
      if (!a.currentTime) tp.textContent = mmss(d());
    });
    a.addEventListener("ended", () => {
      a.currentTime = 0;
      pos();
      tp.textContent = mmss(d());
    });
    rg.oninput = () => {
      const t = d();
      rg.style.setProperty("--p", rg.value / 10 + "%");
      if (t) a.currentTime = (rg.value / 1000) * t;
    };
    vel.onclick = () => {
      const v = { 1: 1.5, 1.5: 2, 2: 1 }[a.playbackRate] || 1;
      a.playbackRate = v;
      vel.textContent = String(v).replace(".", ",") + "×";
    };
  }
}
// Segurar o dedo na mensagem abre o menu dela (como no iPhone); ao soltar, o toque não vira clique.
let lp = null;
document.addEventListener(
  "touchstart",
  (e) => {
    if (!celular() || S.selecionando || e.touches.length > 1) return;
    const alvo = e.target.closest("#msgs [data-sel]");
    if (!alvo || e.target.closest("audio, video, a, button, input, textarea, summary, .ios-audio")) return;
    const t0 = e.touches[0];
    const id = +alvo.dataset.sel;
    lp = {
      x: t0.clientX,
      y: t0.clientY,
      timer: setTimeout(() => {
        if (!lp) return;
        lp.disparou = true;
        (alvo.querySelector(".bolha, .pill") || alvo).classList.add("pressionado");
        navigator.vibrate?.(10);
        abrirMenu(id);
      }, 450),
    };
  },
  { passive: true },
);
document.addEventListener(
  "touchmove",
  (e) => {
    if (!lp || lp.disparou) return;
    const t = e.touches[0];
    if (Math.hypot(t.clientX - lp.x, t.clientY - lp.y) > 10) {
      clearTimeout(lp.timer);
      lp = null;
    }
  },
  { passive: true },
);
const fimToque = (e) => {
  if (!lp) return;
  clearTimeout(lp.timer);
  if (lp.disparou && e.cancelable) e.preventDefault();
  lp = null;
};
document.addEventListener("touchend", fimToque);
document.addEventListener("touchcancel", fimToque);
document.addEventListener("contextmenu", (e) => {
  // Android: o toque longo também chega como menu de contexto
  if (!celular()) return;
  const alvo = e.target.closest("#msgs [data-sel]");
  if (!alvo || e.target.closest("a, img, video, textarea")) return;
  e.preventDefault();
  if (!S.folha && !S.selecionando) abrirMenu(+alvo.dataset.sel);
});
addEventListener("popstate", () => {
  if (visorAberto()) {
    fecharVisor(true); // voltar do Android / gesto do iPhone fecha só o visualizador
    if (history.state?.lv !== "visor") return;
  }
  if (!celular()) return;
  const lv = history.state?.lv;
  fecharFolha();
  if (S.info && lv !== "info") {
    S.info = false;
    $("#app").classList.remove("info-aberto");
    document.querySelectorAll(".chat-topo .iconbtn[data-info]").forEach((b) => b.classList.remove("ativo"));
  }
  if (!lv) {
    $("#app").classList.remove("em-conversa", "info-aberto");
    S.info = false;
  }
});
MQ.addEventListener("change", () => {
  fecharFolha();
  if (S.conv && CONV.has(S.conv) && $("#msgs")) manterRolagem(renderMensagens);
});
function cliqueCelular(t) {
  // true: o clique foi tratado aqui
  if (t.closest("[data-ios-fechar]")) {
    fecharFolha();
    return true;
  }
  if (t.closest("[data-ios-ajustes]")) {
    abrirAjustes();
    return true;
  }
  if (t.closest("[data-ios-selfim]")) {
    S.selecionando = false;
    limparAqui();
    aplicarSelecao();
    return true;
  }
  const o = t.closest("[data-ios-obs]");
  if (o) {
    abrirFolhaObs(+o.dataset.iosObs);
    return true;
  }
  const cm = t.closest("[data-ios-coment]");
  if (cm) {
    fecharFolha();
    S.editando = +cm.dataset.iosComent;
    manterRolagem(renderMensagens);
    const ta = document.querySelector(".coment.editando textarea");
    if (ta) {
      ta.focus();
      ta.scrollIntoView({ block: "center" });
    }
    return true;
  }
  const mc = t.closest("[data-ios-marc]");
  if (mc) {
    fecharFolha();
    abrirMenuMarcItem(+mc.dataset.iosMarc);
    return true;
  }
  const ct = t.closest("[data-ios-copiartexto]");
  if (ct) {
    fecharFolha();
    copiarTexto(+ct.dataset.iosCopiartexto);
    return true;
  }
  const sl = t.closest("[data-ios-sel]");
  if (sl) {
    fecharFolha();
    S.selecionando = true;
    S.selecao.add(+sl.dataset.iosSel);
    guardarSel();
    aplicarSelecao();
    return true;
  }
  if (t.closest("#iosFolha a")) {
    fecharFolha();
    return false;
  }
  if (!celular()) return false;
  const ob = t.closest("[data-obs]");
  if (ob) {
    abrirFolhaObs(+ob.closest(".bolha").id.slice(1));
    return true;
  }
  if (t.closest("[data-voltar]") && history.state?.lv === "conv") {
    history.back();
    return true;
  }
  if (t.closest("[data-info]")) {
    if (S.info && history.state?.lv === "info") {
      history.back();
      return true;
    }
    if (!S.info) empilhar("info");
    return false; // segue o fluxo normal, que abre o painel
  }
  return false;
}
