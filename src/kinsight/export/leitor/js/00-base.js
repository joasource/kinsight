// Leitor de conversas do kinsight. Dois modos:
// - pacote: window.LEITOR traz o caso, a lista e as conversas; mídias e fotos ao lado (midia/, fotos/);
// - ao vivo (/leitor no kinsight): dados de /api/leitor/…, mídias pelas rotas auditadas, triagem e fatos.
"use strict";

const P = window.LEITOR || null;
const VIVO = !P;
// Caso portátil: a página traz só a lista; cada conversa (e o índice de busca) vem de um arquivo de dados ao lado, sob demanda.
const FRAG = P?.frag || null;
const URLP = new URLSearchParams(location.search);
// Endereço por hash (conversas.html#conversa=12&item=345): abre a conversa e o item, também do disco (file://). É o
// que os links do Painel do Caso portátil usam.
new URLSearchParams(location.hash.slice(1)).forEach((v, k) => URLP.set(k, v));
const guardar = (k, v) => {
  try {
    localStorage.setItem("leitor:" + k, v);
  } catch {
    /* sem armazenamento */
  }
};
const ler = (k) => {
  try {
    return localStorage.getItem("leitor:" + k);
  } catch {
    return null;
  }
};
const CASO =
  URLP.get("caso") ||
  (VIVO
    ? (() => {
        try {
          return localStorage.getItem("kinsight.caso");
        } catch {
          return null;
        }
      })()
    : null);

const REL = ["Irrelevante", "Baixa", "Média", "Alta"];
const CORES = ["#e17076", "#7bc862", "#65aadd", "#a695e7", "#ee7aae", "#6ec9cb", "#faa774", "#d4a15a", "#4fae4e", "#c47ee0"];
const ICON = {
  relogio:
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>',
  grupo:
    '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M16 11a3 3 0 1 0-3-3 3 3 0 0 0 3 3zm-8 0a3 3 0 1 0-3-3 3 3 0 0 0 3 3zm0 2c-2.3 0-7 1.2-7 3.5V19h14v-2.5C15 14.2 10.3 13 8 13zm8 0c-.3 0-.6 0-1 .1 1.2.8 2 2 2 3.4V19h6v-2.5c0-2.3-4.7-3.5-7-3.5z"/></svg>',
  info: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M9 3h6l1 3h4v14H4V6h4z"/><path d="M8 11h8M8 15h5"/></svg>',
  voltar: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M19 12H5m6-6-6 6 6 6"/></svg>',
  fechar: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M6 6l12 12M18 6 6 18"/></svg>',
  tick: '<svg viewBox="0 0 16 11" fill="currentColor"><path d="M11.1.7 5.4 7.6 2.9 5.2l-1 1 3.6 3.4 6.7-8z"/></svg>',
  tick2:
    '<svg viewBox="0 0 16 11" fill="currentColor"><path d="M11.1.7 5.4 7.6 2.9 5.2l-1 1 3.6 3.4 6.7-8z"/><path d="M15.1.7 9.4 7.6l-.8-.8-1 1.1 1.9 1.7 6.7-8z"/></svg>',
  encam: '<svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor"><path d="M14 5v4C7 10 4 15 3 20c2.5-3.5 6-5.1 11-5.1V19l7-7z"/></svg>',
  fone: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M6.6 10.8a15.1 15.1 0 0 0 6.6 6.6l2.2-2.2a1 1 0 0 1 1-.2 11.4 11.4 0 0 0 3.6.6 1 1 0 0 1 1 1V20a1 1 0 0 1-1 1A17 17 0 0 1 3 4a1 1 0 0 1 1-1h3.5a1 1 0 0 1 1 1 11.4 11.4 0 0 0 .6 3.6 1 1 0 0 1-.3 1z"/></svg>',
  chevron:
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"><path d="M15 4l-8 8 8 8"/></svg>',
  ajustes:
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 7h10M18 7h2M4 17h4M12 17h8"/><circle cx="16" cy="7" r="2"/><circle cx="10" cy="17" r="2"/></svg>',
  cima: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M6 15l6-6 6 6"/></svg>',
  baixo:
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9l6 6 6-6"/></svg>',
  mic: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M12 14.5a3.5 3.5 0 0 0 3.5-3.5V6a3.5 3.5 0 0 0-7 0v5a3.5 3.5 0 0 0 3.5 3.5zm6-3.5a1 1 0 1 0-2 0 4 4 0 0 1-8 0 1 1 0 1 0-2 0 6 6 0 0 0 5 5.9V19H9a1 1 0 1 0 0 2h6a1 1 0 1 0 0-2h-2v-2.1A6 6 0 0 0 18 11z"/></svg>',
  play: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M8 5.5v13a1 1 0 0 0 1.5.9l10.4-6.5a1 1 0 0 0 0-1.8L9.5 4.6A1 1 0 0 0 8 5.5z"/></svg>',
  pausa:
    '<svg viewBox="0 0 24 24" fill="currentColor"><rect x="6.5" y="5" width="4" height="14" rx="1.2"/><rect x="13.5" y="5" width="4" height="14" rx="1.2"/></svg>',
  cadeado:
    '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M17 9h-1V7a4 4 0 0 0-8 0v2H7a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-9a2 2 0 0 0-2-2zm-7-2a2 2 0 0 1 4 0v2h-4z"/></svg>',
};
const $ = (s, el = document) => el.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const cor = (s) => {
  let h = 0;
  for (const ch of String(s)) h = (h * 31 + ch.codePointAt(0)) >>> 0;
  return CORES[h % CORES.length];
};
const iniciais = (n) => {
  const p = String(n)
    .replace(/[^\p{L}\p{N} ]/gu, " ")
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  return p.length ? (p[0][0] + (p[1]?.[0] || "")).toUpperCase() : "#";
};
const MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"];
const diaLongo = (ts) => {
  if (!ts) return "Data desconhecida";
  const [a, m, d] = ts.slice(0, 10).split("-");
  return `${+d} de ${MESES[+m - 1]} de ${a}`;
};
const diaCurto = (ts) => (ts ? ts.slice(8, 10) + "/" + ts.slice(5, 7) + "/" + ts.slice(2, 4) : "");
const dataBr = (ts) => (ts ? `${ts.slice(8, 10)}/${ts.slice(5, 7)}/${ts.slice(0, 4)}` : "");
const hora = (ts) => (ts ? ts.slice(11, 16) : "");
const dur = (s) => {
  if (!s) return "";
  s = Math.round(s);
  return s >= 60 ? `${Math.floor(s / 60)}min ${s % 60}s` : `${s}s`;
};
const tam = (b) => (!b ? "" : b > 1048576 ? (b / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(b / 1024)) + " KB");
// Celular (até 900 px): visual de WhatsApp de iPhone. Tudo o que é só de celular passa por aqui; no computador,
// o leitor continua exatamente como era.
const MQ = matchMedia("(max-width: 900px)");
const celular = () => MQ.matches;
const catNome = (k) => k.replace(/_/g, " ");
const nFatos = (c) => (Array.isArray(c.fatos) ? c.fatos.length : c.fatos || 0);
