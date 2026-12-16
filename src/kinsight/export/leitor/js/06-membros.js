/* ─── Mensagens de um membro do grupo (clique no painel Membros) ───
   A referência é onde o analista está lendo: a mensagem atual da pessoa, se ainda está na tela; senão, o item no
   meio da tela. Itens escondidos pelo filtro contam pela ordem e são mostrados ao chegar neles (irPara). */
// p é S.pessoa: um membro ({i}) ou uma voz ({voz}).
function itensDaPessoa(c, p) {
  const de = p.voz != null ? (it) => it.voz?.id : autoriaMembros(c);
  const alvo = p.voz ?? p.i;
  const l = [];
  c.itens.forEach((it, k) => {
    if (de(it) === alvo) l.push(k);
  });
  return l;
}
// Posição em c.itens do item desenhado mais perto do meio da tela (busca binária: os itens estão em ordem vertical).
function itemNoMeio(c) {
  const box = $("#msgs");
  const els = box.querySelectorAll("[id^='i']");
  if (!els.length) return { k: -1 };
  const r0 = box.getBoundingClientRect();
  const meio = r0.top + box.clientHeight / 2;
  let a = 0,
    b = els.length - 1;
  while (a < b) {
    const m = (a + b) >> 1;
    if (els[m].getBoundingClientRect().bottom < meio) a = m + 1;
    else b = m;
  }
  const id = +els[a].id.slice(1);
  return {
    k: c.itens.findIndex((x) => x.id === id),
    y: els[a].getBoundingClientRect(),
    meio,
  };
}
function naTela(el) {
  if (!el) return false;
  const r = el.getBoundingClientRect(),
    r0 = $("#msgs").getBoundingClientRect();
  return r.bottom > r0.top && r.top < r0.bottom;
}
// passo 0: a mais próxima do meio da tela; 1/-1: a seguinte/anterior a partir da referência.
function navPessoa(passo) {
  const c = CONV.get(S.conv);
  if (!c || !S.pessoa) return;
  const l = itensDaPessoa(c, S.pessoa);
  if (!l.length) return;
  const posAtual = S.pessoa.atual != null ? c.itens.findIndex((x) => x.id === S.pessoa.atual) : -1;
  let alvo;
  // a atual vale enquanto o analista não rolou depois do salto (imagens carregando também mexem na tela) ou se segue visível
  if (passo && posAtual >= 0 && (mexeuEm < S.pessoa.em || naTela(document.getElementById("i" + S.pessoa.atual)))) {
    const j = l.indexOf(posAtual) + passo;
    alvo = l[(j + l.length) % l.length];
  } else {
    const ref = itemNoMeio(c);
    if (ref.k < 0) alvo = l[0];
    else if (passo > 0) alvo = l.find((k) => k > ref.k) ?? l[0];
    else if (passo < 0) alvo = l.findLast((k) => k < ref.k) ?? l[l.length - 1];
    else {
      const depois = l.find((k) => k >= ref.k),
        antes = l.findLast((k) => k < ref.k);
      if (depois == null || antes == null) alvo = depois ?? antes;
      else {
        // as duas desenhadas: vale a distância na tela; senão, a ordem
        const dist = (k) => {
          const el = document.getElementById("i" + c.itens[k].id);
          if (!el) return null;
          const r = el.getBoundingClientRect();
          return Math.abs((r.top + r.bottom) / 2 - ref.meio);
        };
        const da = dist(antes),
          dd = dist(depois);
        alvo = da != null && dd != null ? (da < dd ? antes : depois) : ref.k - antes < depois - ref.k ? antes : depois;
      }
    }
  }
  S.pessoa.atual = c.itens[alvo].id;
  S.pessoa.em = Date.now();
  irPara(S.pessoa.atual);
  marcarPessoa();
  barraPessoa();
}
function barraPessoa() {
  const el = $("#barraPessoa");
  if (!el) return;
  const c = CONV.get(S.conv);
  const voz = S.pessoa?.voz != null ? c?.itens.find((it) => it.voz?.id === S.pessoa.voz)?.voz : null;
  const m = voz ? { nome: voz.pessoa || voz.voz, rem: [] } : S.pessoa && c?.membros?.[S.pessoa.i];
  el.hidden = !m;
  document.querySelectorAll(".membros .pessoa[data-pessoa]").forEach((p) => p.classList.toggle("on", +p.dataset.pessoa === S.pessoa?.i));
  document.querySelectorAll(".membros .pessoa[data-voz]").forEach((p) => p.classList.toggle("on", +p.dataset.voz === S.pessoa?.voz));
  if (!m) return (el.innerHTML = "");
  const l = itensDaPessoa(c, S.pessoa);
  const pos = l.findIndex((k) => c.itens[k].id === S.pessoa.atual);
  const foto = m.rem.map((r) => c.fotos?.[r]).find((f) => f != null);
  el.innerHTML = `${avatar(m.nome, foto, false, "avatar p")}<div class="grow"><div class="nm">${esc(m.nome)}</div><div class="pp">${pos >= 0 ? `${pos + 1} de ` : ""}${l.length} ${voz ? (l.length === 1 ? "áudio" : "áudios") : l.length === 1 ? "mensagem" : "mensagens"} nesta página</div></div>
    <button data-pnav="-1" title="Mensagem anterior de ${esc(m.nome)} (Alt+↑)">▲</button><button data-pnav="1" title="Próxima mensagem de ${esc(m.nome)} (Alt+↓)">▼</button><button data-pfechar title="Parar de navegar por ${esc(m.nome)}">✕</button>`;
}
function marcarPessoa() {
  const box = $("#msgs");
  if (!box) return;
  box.querySelectorAll(".da-pessoa").forEach((e) => e.classList.remove("da-pessoa"));
  const c = CONV.get(S.conv);
  if (!S.pessoa || !c) return;
  for (const k of itensDaPessoa(c, S.pessoa)) document.getElementById("i" + c.itens[k].id)?.classList.add("da-pessoa");
}
