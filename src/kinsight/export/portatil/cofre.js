// Cofre do Caso portátil com senha (ver export/portatil/cofre.py). Roda nas duas páginas do pacote (index.html e
// conversas.html), antes dos dados. Sem window.COFRE_CFG (pacote sem senha) não faz nada.
//
// 1. Os arquivos dados/*.js do pacote chegam cifrados: window.COFRE["dados/x.js"] = base64(nonce || cifra || etiqueta).
// 2. Cofre.pronto resolve depois que a senha abriu o cofre e todos os arquivos já carregados foram decifrados e
//    executados. Cofre.abrir(caminho) faz o mesmo com um arquivo carregado depois (sob demanda).
// 3. A chave derivada fica só no sessionStorage da aba (a outra página do pacote a reaproveita sem pedir a senha de
//    novo); nunca em localStorage, no endereço nem em arquivo.
(function () {
  "use strict";
  var cfg = window.COFRE_CFG;
  if (!cfg) return;
  var enc = new TextEncoder();
  var dec = new TextDecoder();
  var chave = null;
  var CHAVE_SESSAO = "kinsight-cofre:" + cfg.sal;

  function bytes(b64) {
    var s = atob(b64);
    var a = new Uint8Array(s.length);
    for (var i = 0; i < s.length; i++) a[i] = s.charCodeAt(i);
    return a;
  }
  function b64(a) {
    var s = "";
    for (var i = 0; i < a.length; i++) s += String.fromCharCode(a[i]);
    return btoa(s);
  }
  function importar(bruta) {
    return crypto.subtle.importKey("raw", bruta, "AES-GCM", false, ["decrypt", "encrypt"]);
  }
  async function decifrar(caminho, bruto) {
    var buf = await crypto.subtle.decrypt(
      {
        name: "AES-GCM",
        iv: bruto.slice(0, 12),
        additionalData: enc.encode(caminho),
      },
      chave,
      bruto.slice(12),
    );
    return dec.decode(buf);
  }
  async function derivar(senha) {
    var base = await crypto.subtle.importKey("raw", enc.encode(senha), "PBKDF2", false, ["deriveBits"]);
    var bits = await crypto.subtle.deriveBits(
      {
        name: "PBKDF2",
        salt: bytes(cfg.sal),
        iterations: cfg.iteracoes,
        hash: "SHA-256",
      },
      base,
      256,
    );
    return new Uint8Array(bits);
  }
  // A frase cifrada no pacote só decifra com a chave certa (o GCM autentica): é como se sabe se a senha está certa.
  async function confere(bruta) {
    try {
      chave = await importar(bruta);
      return (await decifrar("canario", bytes(cfg.canario))) === "kinsight-cofre-ok";
    } catch (e) {
      chave = null;
      return false;
    }
  }
  function executar(texto) {
    return new Promise(function (ok, falhou) {
      var url = URL.createObjectURL(new Blob([texto], { type: "text/javascript" }));
      var s = document.createElement("script");
      s.src = url;
      s.onload = function () {
        URL.revokeObjectURL(url);
        s.remove();
        ok();
      };
      s.onerror = function () {
        URL.revokeObjectURL(url);
        falhou(new Error("Não foi possível abrir um arquivo do pacote."));
      };
      document.head.appendChild(s);
    });
  }
  function normalizar(caminho) {
    return String(caminho)
      .replace(/^\.\//, "")
      .replace(/^.*\/(dados\/)/, "$1");
  }
  async function abrir(caminho) {
    var k = normalizar(caminho);
    var cofre = window.COFRE || {};
    if (!(k in cofre)) return;
    var emb = cofre[k];
    delete cofre[k];
    await executar(await decifrar(k, bytes(emb)));
  }
  async function abrirTudo() {
    var ks = Object.keys(window.COFRE || {});
    for (var i = 0; i < ks.length; i++) await abrir(ks[i]);
  }

  // Texto avulso cifrado com a mesma chave da sessão (as marcações de quem abre o pacote, guardadas no navegador): o rótulo entra
  // como dado autenticado, então o valor guardado para um pacote não decifra em outro lugar. Nome de rótulo nunca é caminho de arquivo.
  async function cifrarTexto(rotulo, texto) {
    var iv = crypto.getRandomValues(new Uint8Array(12));
    var buf = await crypto.subtle.encrypt({ name: "AES-GCM", iv: iv, additionalData: enc.encode(rotulo) }, chave, enc.encode(texto));
    var saida = new Uint8Array(12 + buf.byteLength);
    saida.set(iv, 0);
    saida.set(new Uint8Array(buf), 12);
    return b64(saida);
  }
  function decifrarTexto(rotulo, emb) {
    return decifrar(rotulo, bytes(emb));
  }

  function pedirSenha() {
    return new Promise(function (resolve) {
      var tela = document.createElement("div");
      tela.setAttribute("role", "dialog");
      tela.setAttribute("aria-label", "Senha do pacote");
      tela.style.cssText =
        "position:fixed;inset:0;z-index:2147483647;display:flex;align-items:center;justify-content:center;background:#0f1522;color:#e6ebf5;font:16px system-ui,sans-serif;padding:1rem";
      var form = document.createElement("form");
      form.style.cssText = "width:100%;max-width:22rem;display:flex;flex-direction:column;gap:.75rem";
      var h = document.createElement("h1");
      h.textContent = "Pacote protegido por senha";
      h.style.cssText = "font-size:1.2rem;margin:0";
      var p = document.createElement("p");
      p.textContent = "Digite a senha para abrir o caso. Ela não fica gravada em lugar nenhum.";
      p.style.cssText = "margin:0;color:#9aa6bd;font-size:.9rem";
      var campo = document.createElement("input");
      campo.type = "password";
      campo.autocomplete = "off";
      campo.setAttribute("aria-label", "Senha");
      campo.style.cssText = "padding:.6rem .7rem;border-radius:8px;border:1px solid #33405c;background:#18213a;color:inherit;font:inherit";
      var erro = document.createElement("div");
      erro.setAttribute("role", "alert");
      erro.style.cssText = "min-height:1.2em;color:#ff8f8f;font-size:.9rem";
      var botao = document.createElement("button");
      botao.type = "submit";
      botao.textContent = "Abrir";
      botao.style.cssText = "padding:.6rem;border-radius:8px;border:0;background:#2f7df6;color:#fff;font:inherit;cursor:pointer";
      form.append(h, p, campo, erro, botao);
      tela.appendChild(form);
      document.body.appendChild(tela);
      campo.focus();
      form.addEventListener("submit", async function (ev) {
        ev.preventDefault();
        botao.disabled = true;
        erro.textContent = "Conferindo a senha…";
        var bruta = await derivar(campo.value);
        if (await confere(bruta)) {
          try {
            sessionStorage.setItem(CHAVE_SESSAO, b64(bruta));
          } catch (e) {
            /* sem sessionStorage: a outra página pede a senha de novo */
          }
          tela.remove();
          resolve();
        } else {
          erro.textContent = "Senha incorreta.";
          botao.disabled = false;
          campo.select();
        }
      });
    });
  }

  // Os arquivos de dados são <script src> que vêm depois deste no HTML: só quando a página terminou de ser lida eles já
  // registraram o que está em window.COFRE (e o body existe para a janela da senha).
  function paginaLida() {
    if (document.readyState !== "loading") return Promise.resolve();
    return new Promise(function (r) {
      document.addEventListener("DOMContentLoaded", r, { once: true });
    });
  }

  async function iniciar() {
    await paginaLida();
    var guardada = null;
    try {
      guardada = sessionStorage.getItem(CHAVE_SESSAO);
    } catch (e) {
      guardada = null;
    }
    if (!(guardada && (await confere(bytes(guardada))))) await pedirSenha();
    await abrirTudo();
  }

  window.Cofre = { pronto: iniciar(), abrir: abrir, cifrarTexto: cifrarTexto, decifrarTexto: decifrarTexto };
})();
