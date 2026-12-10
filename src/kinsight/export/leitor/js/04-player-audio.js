/* ─── Player de áudio no estilo do WhatsApp Web ───
   Parado: foto do remetente com o microfone. Tocando: no lugar da foto entra o botão de velocidade (1×, 1,5×, 2×).
   A barra de ondas é desenhada com as amplitudes reais do arquivo quando o navegador consegue decodificá-lo (lida uma
   vez, quando o balão aparece na tela); antes disso, e se não der, usa um desenho fixo gerado a partir do número do item
   (só enfeite; não representa o áudio). */
const WA_BARRAS = 44;
const WA_VELS = [1, 1.5, 2];
const waMmss = (s) => {
  s = Math.max(0, Math.round(s || 0));
  return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
};
// Desenho fixo por item (mesmo item = mesma forma), sem Math.random para a página não mudar a cada abertura.
function waOndaFalsa(id) {
  let x = (id * 2654435761) >>> 0 || 1;
  const v = [];
  for (let i = 0; i < WA_BARRAS; i++) {
    x ^= x << 13;
    x >>>= 0;
    x ^= x >>> 17;
    x ^= x << 5;
    x >>>= 0;
    const env = 0.45 + 0.55 * Math.sin((i / WA_BARRAS) * Math.PI);
    v.push(Math.max(0.12, Math.min(1, ((x % 1000) / 1000) * env + 0.1)));
  }
  return v;
}
function waBarrasHtml(v) {
  return v.map((h) => `<i style="height:${Math.round(h * 100)}%"></i>`).join("");
}
function playerAudioHtml(it, src, c) {
  const nome = autor(it) || "?";
  const av = avatar(nome, c?.fotos?.[it.rem], false, "wa-av", "");
  // Quem recebe (interlocutor): a foto vai para a direita, como no WhatsApp Web.
  const recebida = !(it.de_titular === 1 || (V("ia") && it.lado === "locutor"));
  return `<div class="wa-audio${recebida ? " recebida" : ""}" data-id="${it.id}"><div class="wa-lado">${av}<span class="wa-mic">${ICON.mic}</span><button type="button" class="wa-vel" aria-label="Velocidade" title="Velocidade da reprodução">1,0×</button></div><button type="button" class="wa-play" aria-label="Tocar">${ICON.play}</button><div class="wa-meio"><div class="wa-onda" role="slider" aria-label="Posição do áudio" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0" tabindex="0">${waBarrasHtml(waOndaFalsa(it.id))}<b class="wa-bola"></b></div><span class="wa-tempo">${waMmss(it.duracao)}</span></div><audio preload="none" src="${esc(src)}"></audio></div>`;
}
// Uma decodificação por vez: áudios longos pesam, e a conversa pode ter centenas deles na tela.
const waFila = [];
let waOcupado = false;
async function waProximo() {
  if (waOcupado) return;
  const w = waFila.shift();
  if (!w) return;
  waOcupado = true;
  try {
    const r = await fetch(w.audio.getAttribute("src"));
    const b = await r.arrayBuffer();
    if (b.byteLength > 6e6) throw new Error("grande");
    const Ctx = window.AudioContext || window.webkitAudioContext;
    const ctx = new Ctx();
    const buf = await ctx.decodeAudioData(b);
    ctx.close?.();
    const d = buf.getChannelData(0);
    const passo = Math.floor(d.length / WA_BARRAS) || 1;
    const pk = [];
    for (let i = 0; i < WA_BARRAS; i++) {
      let m = 0;
      for (let j = i * passo; j < Math.min(d.length, (i + 1) * passo); j += 8) m = Math.max(m, Math.abs(d[j]));
      pk.push(m);
    }
    const mx = Math.max(...pk) || 1;
    w.onda.querySelectorAll("i").forEach((e, i) => (e.style.height = Math.max(12, Math.round((pk[i] / mx) * 100)) + "%"));
  } catch {
    /* fica o desenho fixo */
  }
  waOcupado = false;
  waProximo();
}
// Pacote aberto do disco (file://): o navegador não deixa ler o arquivo por fetch, então fica o desenho fixo.
const waObs =
  typeof IntersectionObserver === "function" && location.protocol !== "file:"
    ? new IntersectionObserver((es) => {
        for (const e of es) {
          if (!e.isIntersecting) continue;
          waObs.unobserve(e.target);
          waFila.push(e.target._wa);
          waProximo();
        }
      })
    : null;

function waAudios(root) {
  for (const ui of root.querySelectorAll(".wa-audio")) {
    if (ui.dataset.ok) continue;
    ui.dataset.ok = "1";
    const a = ui.querySelector("audio"),
      bt = ui.querySelector(".wa-play"),
      vel = ui.querySelector(".wa-vel"),
      onda = ui.querySelector(".wa-onda"),
      tp = ui.querySelector(".wa-tempo"),
      barras = [...onda.querySelectorAll("i")];
    const total = achar(+ui.dataset.id)?.it.duracao || 0;
    const d = () => (isFinite(a.duration) && a.duration > 0 ? a.duration : total);
    const pos = () => {
      const t = d(),
        p = t ? Math.min(1, a.currentTime / t) : 0;
      const n = Math.round(p * barras.length);
      barras.forEach((b, i) => b.classList.toggle("lida", i < n));
      onda.style.setProperty("--p", p * 100 + "%");
      onda.setAttribute("aria-valuenow", Math.round(p * 100));
    };
    onda._wa = { audio: a, onda };
    if (waObs) waObs.observe(onda);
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
      tp.textContent = waMmss(a.currentTime > 0 ? a.currentTime : d());
    });
    a.addEventListener("loadedmetadata", () => {
      if (!a.currentTime) tp.textContent = waMmss(d());
    });
    a.addEventListener("ended", () => {
      a.currentTime = 0;
      pos();
      tp.textContent = waMmss(d());
    });
    // A velocidade vale para os próximos áudios também (como no WhatsApp), mas só muda o áudio deste player ao clicar.
    vel.onclick = (e) => {
      e.stopPropagation();
      const v = WA_VELS[(WA_VELS.indexOf(a.playbackRate) + 1) % WA_VELS.length] || 1;
      a.playbackRate = v;
      a.dataset.vel = v;
      vel.textContent = v.toFixed(1).replace(".", ",") + "×";
    };
    a.addEventListener("play", () => {
      const v = +a.dataset.vel || 1;
      a.playbackRate = v;
    });
    const buscar = (x) => {
      const r = onda.getBoundingClientRect(),
        t = d();
      if (t && r.width) a.currentTime = Math.max(0, Math.min(1, (x - r.left) / r.width)) * t;
      pos();
    };
    onda.onclick = (e) => buscar(e.clientX);
    onda.onkeydown = (e) => {
      if (e.key === "ArrowRight") a.currentTime = Math.min(d(), a.currentTime + 5);
      else if (e.key === "ArrowLeft") a.currentTime = Math.max(0, a.currentTime - 5);
      else if (e.key === " " || e.key === "Enter") bt.click();
      else return;
      e.preventDefault();
    };
  }
}
