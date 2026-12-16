/* ─── Painel de análise ─── */
const refs = (ids) =>
  ids?.length
    ? `<span class="refs">${ids.map((i) => (!VIVO && !porId.has(i) ? `<span class="ref fora" title="Mensagem não incluída neste pacote">#${i}</span>` : `<span class="ref" data-ir="${i}">#${i}</span>`)).join("")}</span>`
    : "";
function acoesFato(f) {
  if (!podeEditar()) return "";
  return `<div class="acoes" data-fato="${f.id}">
    <button data-fest="confirmado" class="${f.estado === "confirmado" ? "on" : ""}">Confirmar</button>
    <button data-fest="descartado" class="${f.estado === "descartado" ? "on" : ""}">Descartar</button>
    ${f.estado !== "sugerido" ? `<button data-fest="sugerido">Voltar a sugerido</button>` : ""}</div>`;
}
function renderInfo(c) {
  $("#app").classList.toggle("info-aberto", S.info);
  if (ehColecao(c)) return renderInfoColecao(c);
  const d = c.dossie,
    m = c.memoria;
  const dataFoto = c.foto && c.fotos_data ? c.fotos_data[c.foto] : null;
  let h = `<div class="info-topo"><button class="iconbtn" data-info title="Fechar">${ICON.fechar}</button><button class="ios-volta" data-info>${ICON.chevron}<span>Voltar</span></button><span class="t">${TEM("ia") ? "Análise da conversa" : "Sobre a conversa"}</span></div><div class="info-corpo">`;
  h += `<div class="sec perfil">${avatar(c.nome, c.foto, c.tipo === "grupo", "avatar", c.foto ? "Ampliar a foto" : "")}<div class="nm">${esc(c.nome)}</div><div class="sb">${esc(c.sub)}${c.app ? " · " + esc(c.app) : ""}</div>
    ${c.foto ? `<div class="pequeno" style="margin-top:6px">Foto de perfil em cache no aparelho${dataFoto ? ` · modificada em ${dataBr(dataFoto)}` : ""} — não necessariamente a atual</div>` : ""}
    <div class="contagens">${TEM("ia") ? `<span class="a"><b>${c.altas || 0}</b>alta</span><span class="m"><b>${c.medias || 0}</b>média</span><span><b>${c.analisados || 0}</b>analisados</span>` : ""}<span><b>${c.itens.length}</b>itens</span></div>
    ${VIVO ? `<div class="acoes" style="justify-content:center"><a href="/conversas/${c.id}" target="_blank" rel="noopener">Abrir em Conversas</a><a href="/sintese?conversa=${c.id}" target="_blank" rel="noopener">Abrir na Síntese</a></div>` : ""}</div>`;
  if (c.notas) h += `<div class="sec"><h3>Notas do analista</h3><p class="notas">${esc(c.notas)}</p></div>`;
  h += secPerguntas(c);
  if (d) {
    h += `<div class="sec"><h3>Dossiê <span class="n">${esc(d.modelo || "")} · ${diaCurto(d.gerado)}${d.revisado_em && d.revisado_em !== "None" ? ` · revisado por ${esc(d.revisado_por)}` : " · não revisado"}</span></h3><div class="aviso-ia">Texto gerado por IA a partir dos itens citados — confira nas mensagens (toque nos números).</div>`;
    if (d.periodo)
      h += `<p class="pequeno">Período: ${esc(typeof d.periodo === "string" ? d.periodo : [d.periodo.inicio, d.periodo.fim].filter(Boolean).join(" a "))}</p>`;
    h += (d.sintese || []).map((s) => `<p>${esc(s.texto)}${refs(s.audios)}</p>`).join("") + `</div>`;
    if (d.pessoas?.length)
      h += `<div class="sec"><h3>Pessoas <span class="n">${d.pessoas.length}</span></h3>${d.pessoas.map((p) => `<div class="pessoa">${avatar(p.nome, null, false, "avatar p")}<div><div class="nm">${esc(p.nome)}</div><div class="pp">${esc(p.papel)}${p.sem_fonte ? " · só mencionado" : ""}${refs(p.audios)}</div></div></div>`).join("")}</div>`;
    if (d.cronologia?.length)
      h += `<div class="sec"><h3>Cronologia</h3><div class="crono">${d.cronologia.map((e) => `<div class="ev"><div class="dt">${esc(e.data ? diaLongo(e.data) : "")}</div>${esc(e.texto)}${refs(e.audios)}</div>`).join("")}</div></div>`;
    if (d.pontos_atencao?.length)
      h += `<div class="sec"><h3>Pontos de atenção</h3><ul class="pa">${d.pontos_atencao.map((p) => (typeof p === "string" ? `<li>${esc(p)}</li>` : `<li>${esc(p.texto)}${refs(p.audios)}</li>`)).join("")}</ul></div>`;
  }
  if (c.fatos?.length) {
    const sug = c.fatos.filter((f) => f.estado === "sugerido").length;
    h +=
      `<div class="sec"><h3>Fatos <span class="n">${c.fatos.length}${sug ? ` · ${sug} sugeridos pela IA, não revisados` : ""}</span></h3>` +
      c.fatos
        .map(
          (
            f,
          ) => `<div class="fato"><div class="cab"><span class="tp">${esc(f.tipo)}</span><span class="decisao ${esc(f.estado)}">${esc(f.estado)}${f.decidido_por ? " por " + esc(f.decidido_por) : ""}</span>${refs(f.item ? [f.item] : [])}</div><div>${esc(f.descricao)}</div>
      ${f.trecho ? `<div class="trecho">“${esc(f.trecho)}” ${f.confere === 1 ? '<span class="ok">✓ confere</span>' : f.confere === 0 ? '<span class="nok">✗ não confere</span>' : ""}</div>` : ""}
      <div class="q">${[f.quando && f.quando !== "não informado" ? "Quando: " + f.quando : "", f.valor ? "Valor: " + f.valor : "", f.partes?.length ? "Partes: " + f.partes.join(", ") : "", f.nota ? "Nota: " + f.nota : ""].filter(Boolean).map(esc).join(" · ")}</div>${acoesFato(f)}</div>`,
        )
        .join("") +
      `</div>`;
  }
  if (m) {
    h += `<div class="sec"><h3>Memória da IA <span class="n">contexto acumulado durante a análise</span></h3>${m.resumo ? `<p>${esc(m.resumo)}</p>` : ""}`;
    if (m.pessoas?.length)
      h += `<div class="tags" style="margin-bottom:10px">${m.pessoas.map((p) => `<span class="tag" title="${esc(p.papel)}"><i>${esc(p.nome)}</i>${esc(p.papel)}</span>`).join("")}</div>`;
    if (m.fios_abertos?.length)
      h +=
        `<h3 style="font-size:13px;margin-top:6px">Fios em aberto</h3>` +
        m.fios_abertos.map((f) => `<div class="fio">${esc(typeof f === "string" ? f : f.texto || JSON.stringify(f))}</div>`).join("");
    h += `</div>`;
  }
  if (!d && !m && !c.fatos?.length && TEM("ia") && TEM("dossie"))
    h += `<div class="sec"><p class="pequeno">Esta conversa tem só as observações item a item (sem dossiê, fatos ou memória da IA).</p></div>`;
  h += secMembros(c) + secVozes(c);
  const cats = new Set(c.itens.flatMap((it) => it.ia?.cats || []));
  if (cats.size)
    h += `<div class="sec"><h3>Categorias usadas</h3><dl class="leg">${[...cats].map((k) => `<dt>${esc(catNome(k))}</dt><dd>${esc(INFO.categorias?.[k] || "")}</dd>`).join("")}</dl></div>`;
  h += `</div>`;
  $("#info").innerHTML = h;
  iniciarPerguntas(c);
}

/* Membros do grupo segundo a extração, com as mensagens de cada um nesta página (pelos remetentes); os ex-membros
   (banco do WhatsApp) à parte. Grupos grandes abrem recolhidos. */
const COMO_SAIU = {
  saiu: "saiu",
  removido: "foi removido",
  ex: "saiu ou foi removido",
};
// Quem escreveu cada item, como índice em c.membros (-1: ninguém da lista).
function autoriaMembros(c) {
  const dono = new Map();
  c.membros.forEach((m, i) => m.rem.forEach((r) => dono.set(r, i)));
  const titular = c.membros.findIndex((m) => m.titular && !m.ex);
  return (it) => (it.de_titular === 1 ? titular : it.rem ? (dono.get(it.rem) ?? -1) : -1);
}
function secMembros(c) {
  if (!c.membros?.length) return "";
  const de = autoriaMembros(c);
  const n = c.membros.map(() => 0);
  for (const it of c.itens) {
    const i = de(it);
    if (i >= 0) n[i]++;
  }
  const ordem = c.membros
    .map((m, i) => ({ m, n: n[i], i }))
    .sort((a, b) => b.m.titular - a.m.titular || b.n - a.n || b.m.admin - a.m.admin || a.m.nome.localeCompare(b.m.nome, "pt-BR"));
  const atuais = ordem.filter((x) => !x.m.ex);
  const ex = ordem.filter((x) => x.m.ex).sort((a, b) => (b.m.saiu_em || "").localeCompare(a.m.saiu_em || "") || b.n - a.n);
  const admins = atuais.filter((x) => x.m.admin).length;
  const linha = ({ m, n, i }) => {
    const foto = m.rem.map((r) => c.fotos?.[r]).find((f) => f != null);
    const extra = [
      m.nome_relatorio && m.nome_relatorio !== m.nome ? `no relatório: ${m.nome_relatorio}` : "",
      m.titular ? "titular do aparelho" : "",
      m.dono ? "criador do grupo" : m.admin ? "administrador" : "",
      m.entrou_em ? `entrou em ${dataHoraLocal(m.entrou_em)}` : "",
      m.ex ? COMO_SAIU[m.como_saiu] + (m.saiu_em ? ` em ${dataHoraLocal(m.saiu_em)}` : "") : "",
    ].filter(Boolean);
    const nav = n ? ` data-pessoa="${i}" title="Navegar pelas mensagens de ${esc(m.nome)}, a partir de onde você está"` : "";
    return `<div class="pessoa${n ? " navegavel" : ""}${S.pessoa?.i === i ? " on" : ""}"${nav}>${avatar(m.nome, foto, false, "avatar p")}<div class="grow"><div class="nm">${esc(m.nome)}</div><div class="pp">${[m.telefone && m.telefone !== m.nome ? m.telefone : "", ...extra].filter(Boolean).map(esc).join(" · ")}</div></div><div class="pp membro-n">${n ? `${n} ${n === 1 ? "mensagem" : "mensagens"}` : m.ex ? "" : "calado"}</div></div>`;
  };
  const LIM = 300;
  const resto = atuais.length - LIM;
  const secEx = ex.length
    ? `<details class="ex-membros"><summary class="pequeno"><b>Ex-membros: ${ex.length}</b> (saíram ou foram removidos antes da extração, segundo o banco do WhatsApp)</summary>${ex.map(linha).join("")}</details>`
    : "";
  return `<details class="sec membros"${(S.membrosAberto ?? atuais.length <= 30) ? " open" : ""}><summary><h3>Membros do grupo <span class="n">${atuais.length}${admins ? ` · ${admins} ${admins === 1 ? "administrador" : "administradores"}` : ""}${ex.length ? ` · ${ex.length} ex-membros` : ""}</span></h3></summary>
    <p class="pequeno">Participantes segundo o relatório da extração (a composição do grupo na data da extração). Mensagens: as que estão nesta página.</p>
    ${atuais.slice(0, LIM).map(linha).join("")}${resto > 0 ? `<details><summary class="pequeno">Mostrar os outros ${resto}</summary>${atuais.slice(LIM).map(linha).join("")}</details>` : ""}${secEx}</details>`;
}

/* Quem fala nesta conversa, pela voz: contado nos áudios desta página, para o pacote não dizer nada dos que ficaram
   de fora dele. O clique navega pelos áudios da voz, como nos membros. */
function secVozes(c) {
  if (!V("ia")) return "";
  const vozes = new Map();
  for (const it of c.itens) {
    if (it.voz?.id == null) continue;
    let v = vozes.get(it.voz.id);
    if (!v)
      vozes.set(
        it.voz.id,
        (v = {
          id: it.voz.id,
          rotulo: it.voz.voz,
          pessoa: it.voz.pessoa,
          n: 0,
          difere: 0,
        }),
      );
    v.n++;
    if (it.voz.confere === 0) v.difere++;
  }
  if (!vozes.size) return "";
  const linha = (v) => {
    const nome = v.pessoa || v.rotulo;
    const extra = [v.pessoa ? v.rotulo : "", v.difere ? `${v.difere} com voz diferente do remetente` : ""].filter(Boolean);
    return `<div class="pessoa navegavel${S.pessoa?.voz === v.id ? " on" : ""}" data-voz="${v.id}" title="Navegar pelos áudios desta voz, a partir de onde você está">${avatar(nome, null, false, "avatar p")}<div class="grow"><div class="nm">${esc(nome)}</div><div class="pp">${extra.map(esc).join(" · ")}</div></div><div class="pp membro-n">${v.n} ${v.n === 1 ? "áudio" : "áudios"}</div></div>`;
  };
  const ordem = [...vozes.values()].sort((a, b) => b.n - a.n || a.id - b.id);
  return `<details class="sec membros vozes"${(S.vozesAberta ?? ordem.length <= 15) ? " open" : ""}><summary><h3>Quem fala (pela voz) <span class="n">${ordem.length}</span></h3></summary>
    <p class="pequeno">Vozes dos áudios que estão nesta página. É uma pista, não perícia de locutor.</p>
    ${ordem.map(linha).join("")}</details>`;
}

// O painel é redesenhado (perguntas carregando, triagem…): a seção dos membros fica como o analista deixou.
document.addEventListener(
  "toggle",
  (e) => {
    if (e.target.matches?.("details.vozes")) S.vozesAberta = e.target.open;
    else if (e.target.matches?.("details.membros")) S.membrosAberto = e.target.open;
  },
  true,
);

function renderInfoColecao(c) {
  const o = c.origens || {};
  const convs = new Map();
  for (const it of c.itens)
    if (it.conv) {
      const x = convs.get(it.conv.id) || { ...it.conv, n: 0 };
      x.n++;
      convs.set(it.conv.id, x);
    }
  const lista = [...convs.values()].sort((a, b) => b.n - a.n);
  let h = `<div class="info-topo"><button class="iconbtn" data-info title="Fechar">${ICON.fechar}</button><button class="ios-volta" data-info>${ICON.chevron}<span>Voltar</span></button><span class="t">Sobre a coleção</span></div><div class="info-corpo">`;
  h += `<div class="sec perfil"><div class="avatar av-col">${esc(c.icone || "▦")}</div><div class="nm">${esc(c.nome)}</div>${seloFonte(c.fonte)}<div class="sb">${esc(c.sub || "")}</div>
    <div class="contagens"><span><b>${c.itens.length}</b>itens</span>${Object.keys(ORIGEM_COL)
      .filter((k) => o[k])
      .map((k) => `<span><b>${o[k]}</b>${{ mensagens: "mensagens", status: "status", aparelho: "aparelho" }[k]}</span>`)
      .join("")}${c.copias ? `<span><b>${c.copias}</b>cópias</span>` : ""}</div></div>`;
  h += `<div class="sec"><p class="pequeno">Reúne, em ordem de data, os itens deste tipo de todas as conversas (inclusive status) e os arquivos encontrados no aparelho sem mensagem. Nenhum item muda de lugar: cada balão mostra de onde veio, com o link para abrir na conversa. Nos arquivos do aparelho, o horário é o do sistema de arquivos, não o de envio. Cópias = o mesmo arquivo (SHA-256) em mais de um lugar.</p></div>`;
  h += `<div class="sec"><h3>De onde vêm <span class="n">${lista.length}</span></h3>${lista.map((x) => `<div class="pessoa"><div><div class="nm">${incluida(x.id) ? `<a data-abrir-conv="${x.id}">${esc(x.nome)}</a>` : esc(x.nome)}</div><div class="pp">${x.n} ${x.n === 1 ? "item" : "itens"}</div></div></div>`).join("")}</div>`;
  h += secPerguntas(c);
  $("#info").innerHTML = h + `</div>`;
  iniciarPerguntas(c);
}
