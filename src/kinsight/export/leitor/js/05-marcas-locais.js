/* ─── Minhas marcas: os marcadores de quem abre o Caso portátil, feitos na Análise e guardados só neste navegador ─── */
// A Análise e o Leitor põem e tiram (fase 4). Ficam em `kinsight.marcas.<pacote_id>` no armazenamento do navegador, no formato do arquivo de
// marcações v2 (cifrado com a chave da sessão em pacote com senha). Nada vai para o Word, o PDF nem a cópia: só aparecem na tela, com chip
// tracejado para não se confundirem com os marcadores do analista.
// Os marcadores do analista também podem ser editados por quem abre o pacote (pôr, tirar, renomear, cor, apagar). O pacote não muda: na
// primeira mudança o marcador é ADOTADO, isto é, vira uma cópia sua (mesmo nome, `origem` = o nome original) e o original passa a ficar
// escondido em toda leitura (`adotados`). Adotar na hora da edição, e não semear tudo, mantém separado o que é do analista do que é seu
// (chip tracejado, Word/PDF/cópia só imprimem o do analista, "Levar marcas" leva só o seu trabalho).
let MARCAS_LOCAIS = null; // { marcadores: [{nome, cor, origem?}] (a ordem dá as teclas 1 a 0), itens: { id: [nomes] }, adotados: [nomes do analista, minúsculos] } ou null
const CHAVE_MARCAS_LOCAIS = () => `kinsight.marcas.${P.pacote_id}`;
const CORES_MARCAS_LOCAIS = ["#2F7DF6", "#E5484D", "#30A46C", "#F5A524", "#8E4EC6", "#12A594", "#E93D82", "#8B8D98"];
// Só no pacote portátil (que traz o pacote_id): é lá que o leitor não tem servidor e grava no navegador.
const podeMarcarLocal = () => !VIVO && !!P?.pacote_id;
const podeMarcar = () => podeEditar() || podeMarcarLocal();
async function carregarMarcasLocais() {
  MARCAS_LOCAIS = null;
  if (!P?.pacote_id) return;
  try {
    let bruto = localStorage.getItem(CHAVE_MARCAS_LOCAIS());
    if (!bruto) return;
    if (window.COFRE_CFG) {
      if (!window.Cofre?.decifrarTexto) return;
      bruto = await window.Cofre.decifrarTexto(`marcas:${P.pacote_id}`, bruto);
    }
    const o = JSON.parse(bruto);
    if (o?.tipo !== "kinsight-marcacoes-do-pacote" || !Array.isArray(o.marcadores)) return;
    if (o.pacote !== P.pacote_id && !(o.caso && o.caso === P.caso_uid)) return;
    if (!o.itens || typeof o.itens !== "object" || Array.isArray(o.itens)) return;
    const marcadores = o.marcadores
      .filter((m) => m && typeof m.nome === "string" && /^#[0-9a-fA-F]{6}$/.test(m.cor))
      .map((m) => (typeof m.origem === "string" && m.origem ? { nome: m.nome, cor: m.cor, origem: m.origem } : { nome: m.nome, cor: m.cor }));
    const adotados = Array.isArray(o.adotados) ? [...new Set(o.adotados.filter((n) => typeof n === "string" && n).map(normAdotado))] : [];
    const nomes = new Set(marcadores.map((m) => m.nome));
    const itens = {};
    for (const [id, ns] of Object.entries(o.itens)) {
      const bons = Array.isArray(ns) ? ns.filter((n) => nomes.has(n)) : [];
      if (bons.length) itens[id] = bons;
    }
    if (marcadores.length || adotados.length) MARCAS_LOCAIS = { marcadores, itens, adotados };
  } catch {
    /* sem armazenamento, ilegível ou de outra senha: sem marcas locais */
  }
}
const normAdotado = (n) => String(n).trim().toLowerCase();
const adotadoLocal = (nome) => !!MARCAS_LOCAIS?.adotados?.includes(normAdotado(nome));
// O que sobra do analista depois das adoções (em VIVO MARCAS_LOCAIS é null e tudo isto é identidade).
const analistaDe = (it) => (MARCAS_LOCAIS?.adotados?.length ? (it.marcadores || []).filter((n) => !adotadoLocal(n)) : it.marcadores || []);
const infoAnalista = () => (MARCAS_LOCAIS?.adotados?.length ? (INFO?.marcadores || []).filter((m) => !adotadoLocal(m.nome)) : INFO?.marcadores || []);
const ehAnalistaVisivel = (nome) => infoAnalista().some((m) => normAdotado(m.nome) === normAdotado(nome));
const temMarcasLocais = () => !!MARCAS_LOCAIS && Object.keys(MARCAS_LOCAIS.itens).length > 0;
const marcadoresLocais = () => MARCAS_LOCAIS?.marcadores || [];
const origemLocal = (nome) => marcadoresLocais().find((m) => m.nome === nome)?.origem;
const corLocal = (nome) => marcadoresLocais().find((m) => m.nome === nome)?.cor;
const teclaLocal = (nome) => {
  const i = marcadoresLocais().findIndex((m) => m.nome === nome);
  return i < 0 || i > 9 ? "" : String((i + 1) % 10);
};
const marcasLocaisDe = (it) =>
  (MARCAS_LOCAIS?.itens[String(it.id)] || []).map((n) => ({
    nome: n,
    cor: corLocal(n),
  }));
function chipMarcaLocal(m, idItem) {
  const x =
    idItem != null && podeMarcarLocal()
      ? `<button class="marca-x" data-tirar-local="${esc(m.nome)}" data-id="${idItem}" title="Tirar o marcador desta mensagem" aria-label="Tirar o marcador ${esc(m.nome)}">×</button>`
      : "";
  const titulo = origemLocal(m.nome)
    ? `Era do analista («${esc(origemLocal(m.nome))}»); agora é seu, só neste navegador`
    : "Marcador seu, guardado só neste navegador";
  return `<span class="marca marca-local" style="--c:${esc(m.cor)}" title="${titulo}">${esc(m.nome)}${x}</span>`;
}
// Grava no mesmo arquivo v2 que a Análise lê (kinsight.marcas.<pacote_id>); com senha, cifrado pela chave da sessão. Em fila, uma por vez.
let gravandoMarcas = Promise.resolve();
function guardarMarcasLocais() {
  const m = MARCAS_LOCAIS || { marcadores: [], itens: {}, adotados: [] };
  const texto = JSON.stringify(
    {
      tipo: "kinsight-marcacoes-do-pacote",
      versao: 2,
      caso: P.caso_uid || null,
      pacote: P.pacote_id,
      marcadores: m.marcadores,
      itens: m.itens,
      ...(m.adotados?.length ? { adotados: m.adotados } : {}),
      gerado_em: new Date().toISOString(),
    },
    null,
    2,
  );
  gravandoMarcas = gravandoMarcas.then(async () => {
    try {
      const bruto = window.COFRE_CFG ? await window.Cofre.cifrarTexto(`marcas:${P.pacote_id}`, texto) : texto;
      localStorage.setItem(CHAVE_MARCAS_LOCAIS(), bruto);
    } catch {
      toast("Não foi possível guardar as marcas neste navegador (armazenamento cheio ou bloqueado). Valem só até fechar a página.", true);
    }
  });
  return gravandoMarcas;
}
// Cria o marcador próprio; recusa nome igual ao de um marcador do analista ainda visível (o chip se confundiria; o adotado já saiu de
// cena). Para nome de marcador visível do analista devolve o próprio nome sem criar: marcarItens adota na hora de pôr. Devolve o nome ou lança Error.
function garantirMarcadorLocal(nome) {
  const n = String(nome || "")
    .replace(/\s+/g, " ")
    .trim();
  if (!n) return null;
  if (n.length > 60) throw new Error("O nome tem no máximo 60 letras.");
  const igual = (a) => a.trim().toLowerCase() === n.toLowerCase();
  const ja = marcadoresLocais().find((m) => igual(m.nome));
  if (ja) return ja.nome;
  const doAnalista = infoAnalista().find((m) => igual(m.nome));
  if (doAnalista) return doAnalista.nome;
  MARCAS_LOCAIS ||= { marcadores: [], itens: {}, adotados: [] };
  MARCAS_LOCAIS.marcadores.push({ nome: n, cor: CORES_MARCAS_LOCAIS[MARCAS_LOCAIS.marcadores.length % CORES_MARCAS_LOCAIS.length] });
  return n;
}
function marcarLocal(ids, nomes, remover) {
  if (!podeMarcarLocal() || !MARCAS_LOCAIS) return [];
  const mudou = new Set();
  for (const nome of nomes) {
    if (!corLocal(nome)) continue;
    for (const id of ids) {
      const k = String(id),
        atual = MARCAS_LOCAIS.itens[k] || [],
        tem = atual.includes(nome);
      if (tem === !remover) continue;
      const novo = remover ? atual.filter((x) => x !== nome) : [...atual, nome];
      if (novo.length) MARCAS_LOCAIS.itens[k] = novo;
      else delete MARCAS_LOCAIS.itens[k];
      mudou.add(id);
    }
  }
  if (mudou.size) guardarMarcasLocais();
  return [...mudou];
}
// Outra página do mesmo pacote (a Análise) pode ter marcado: ao voltar à aba, lê de novo.
document.addEventListener("visibilitychange", async () => {
  if (document.visibilityState !== "visible" || !podeMarcarLocal()) return;
  const antes = JSON.stringify(MARCAS_LOCAIS);
  await carregarMarcasLocais();
  if (JSON.stringify(MARCAS_LOCAIS) !== antes && CONV.has(S.conv)) manterRolagem(renderMensagens);
});

// Adota o marcador do analista: copia (nome, cor e todos os itens, e-mails inclusive) para os seus e esconde o original. Idempotente.
// Devolve true se adotou agora.
function adotarDoAnalista(nome) {
  if (!podeMarcarLocal()) return false;
  const a = infoAnalista().find((m) => normAdotado(m.nome) === normAdotado(nome));
  if (!a) return false;
  MARCAS_LOCAIS ||= { marcadores: [], itens: {}, adotados: [] };
  MARCAS_LOCAIS.adotados ||= [];
  MARCAS_LOCAIS.adotados.push(normAdotado(a.nome));
  const cor = /^#[0-9a-fA-F]{6}$/.test(a.cor || "") ? a.cor.toUpperCase() : "#808080";
  MARCAS_LOCAIS.marcadores.push({ nome: a.nome, cor, origem: a.nome });
  const ids = new Set([...(a.itens || []), ...(P?.marcadores_email?.[a.nome] || [])]);
  for (const id of ids) {
    const k = String(id),
      atual = MARCAS_LOCAIS.itens[k] || [];
    if (!atual.includes(a.nome)) MARCAS_LOCAIS.itens[k] = [...atual, a.nome];
  }
  return true;
}
// Apagar um do analista: só o esconde (não há cópia). Devolve em quantas mensagens ele estava.
function esconderDoAnalista(nome) {
  const a = infoAnalista().find((m) => normAdotado(m.nome) === normAdotado(nome));
  if (!a || !podeMarcarLocal()) return 0;
  const n = new Set([...(a.itens || []), ...(P?.marcadores_email?.[a.nome] || [])]).size;
  MARCAS_LOCAIS ||= { marcadores: [], itens: {}, adotados: [] };
  (MARCAS_LOCAIS.adotados ||= []).push(normAdotado(a.nome));
  guardarMarcasLocais();
  return n;
}
// Devolve os originais: tira dos adotados e apaga as cópias com `origem`. Recusa o nome que tem um marcador seu comum (sem origem) igual.
// Devolve { restaurados, recusados }.
function restaurarDoAnalista() {
  const m = MARCAS_LOCAIS;
  if (!m?.adotados?.length) return { restaurados: 0, recusados: [] };
  const recusados = [];
  const voltam = new Set();
  for (const chave of m.adotados) {
    const conflito = m.marcadores.find((x) => !x.origem && normAdotado(x.nome) === chave);
    if (conflito) recusados.push(conflito.nome);
    else voltam.add(chave);
  }
  const cai = new Set(m.marcadores.filter((x) => x.origem && voltam.has(normAdotado(x.origem))).map((x) => x.nome));
  m.marcadores = m.marcadores.filter((x) => !cai.has(x.nome));
  for (const [k, ns] of Object.entries(m.itens)) {
    const resto = ns.filter((n) => !cai.has(n));
    if (resto.length) m.itens[k] = resto;
    else delete m.itens[k];
  }
  m.adotados = m.adotados.filter((c) => !voltam.has(c));
  guardarMarcasLocais();
  return { restaurados: voltam.size, recusados };
}

/* Gerenciar os marcadores próprios (05-marcadores-gerenciar.js): renomear, mudar a cor e apagar. Os do analista são adotados na primeira mudança. */
function nomeLocalValido(nome, atual) {
  const n = String(nome || "")
    .replace(/\s+/g, " ")
    .trim();
  if (!n) throw new Error("O nome não pode ficar vazio.");
  if (n.length > 60) throw new Error("O nome tem no máximo 60 letras.");
  const igual = (a) => a.trim().toLowerCase() === n.toLowerCase();
  if (marcadoresLocais().some((m) => m.nome !== atual && igual(m.nome))) throw new Error("Você já tem um marcador com esse nome.");
  if (infoAnalista().some((m) => igual(m.nome))) throw new Error("Já existe um marcador do analista com esse nome. Escolha outro.");
  return n;
}
function editarMarcadorLocal(nome, { novoNome, cor }) {
  const m = marcadoresLocais().find((x) => x.nome === nome);
  if (!m) return;
  if (cor && /^#[0-9a-fA-F]{6}$/.test(cor)) m.cor = cor;
  const n = novoNome === undefined ? nome : nomeLocalValido(novoNome, nome);
  if (n !== nome) {
    m.nome = n;
    for (const [k, ns] of Object.entries(MARCAS_LOCAIS.itens)) MARCAS_LOCAIS.itens[k] = ns.map((x) => (x === nome ? n : x));
  }
  guardarMarcasLocais();
}
// Tira o marcador de todas as mensagens e o apaga. Devolve em quantas mensagens ele estava.
function apagarMarcadorLocal(nome) {
  if (!MARCAS_LOCAIS) return 0;
  let n = 0;
  for (const [k, ns] of Object.entries(MARCAS_LOCAIS.itens)) {
    if (!ns.includes(nome)) continue;
    n++;
    const resto = ns.filter((x) => x !== nome);
    if (resto.length) MARCAS_LOCAIS.itens[k] = resto;
    else delete MARCAS_LOCAIS.itens[k];
  }
  MARCAS_LOCAIS.marcadores = MARCAS_LOCAIS.marcadores.filter((m) => m.nome !== nome);
  guardarMarcasLocais();
  return n;
}

/* Levar e trazer as marcas em arquivo (pacotes que trazem `levar_marcas`: leitor exportado e Caso portátil; o portátil tem também os botões no menu lateral). No pacote fragmentado os itens vêm sob demanda: não há como saber quais o pacote leva, e a Análise ignora os ids que não estão na tabela.
   Mesmo arquivo v2 do portátil e do "Importar marcas…" do kinsight: só vale para o mesmo caso, e trazer só acrescenta. */
const podeLevarMarcas = () => !VIVO && !!P?.levar_marcas && !!P?.pacote_id && podeMarcarLocal();
const TIPO_ARQUIVO_MARCAS = "kinsight-marcacoes-do-pacote";
function levarMarcasLocais() {
  if (!MARCAS_LOCAIS?.marcadores.length) return toast("Você ainda não marcou nada neste pacote.", true);
  const texto = JSON.stringify(
    {
      tipo: TIPO_ARQUIVO_MARCAS,
      versao: 2,
      caso: P.caso_uid || null,
      pacote: P.pacote_id,
      marcadores: MARCAS_LOCAIS.marcadores,
      itens: MARCAS_LOCAIS.itens,
      ...(MARCAS_LOCAIS.adotados?.length ? { adotados: MARCAS_LOCAIS.adotados } : {}),
      gerado_em: new Date().toISOString(),
    },
    null,
    2,
  );
  const url = URL.createObjectURL(new Blob([texto], { type: "application/json" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = `marcacoes-${P.pacote_id}.json`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
// Confere o arquivo antes de aceitar (tipo, versão, mesmo caso, forma de cada campo). Devolve {erro} ou {ok: {marcadores, itens}}.
function lerArquivoMarcas(texto) {
  let o;
  try {
    o = JSON.parse(texto);
  } catch {
    return { erro: "Este arquivo não é de marcações (não é JSON)." };
  }
  if (!o || typeof o !== "object" || o.tipo !== TIPO_ARQUIVO_MARCAS) return { erro: "Este arquivo não é de marcações do kinsight." };
  if (o.versao !== 1 && o.versao !== 2) return { erro: "Este arquivo é de uma versão que este pacote não entende." };
  const mesmoCaso = typeof o.caso === "string" && !!P.caso_uid && o.caso === P.caso_uid;
  if (o.versao === 1 ? o.pacote !== P.pacote_id : o.pacote !== P.pacote_id && !mesmoCaso)
    return {
      erro:
        o.versao === 2 && typeof o.caso === "string" && P.caso_uid
          ? "Estas marcações são de outro caso e não podem ser importadas neste."
          : "Estas marcações são de outro pacote e não podem ser importadas neste.",
    };
  if (!Array.isArray(o.marcadores) || !o.itens || typeof o.itens !== "object" || Array.isArray(o.itens)) return { erro: "O arquivo está incompleto." };
  const marcadores = [];
  for (const m of o.marcadores) {
    if (!m || typeof m.nome !== "string" || typeof m.cor !== "string" || !/^#[0-9a-fA-F]{6}$/.test(m.cor) || !m.nome.trim() || m.nome.length > 60)
      return { erro: "Há um marcador inválido no arquivo." };
    if (marcadores.some((y) => y.nome.trim().toLowerCase() === m.nome.trim().toLowerCase())) return { erro: "O arquivo repete o nome de um marcador." };
    marcadores.push({ nome: m.nome.trim(), cor: m.cor.toUpperCase() });
  }
  const entradas = Object.entries(o.itens);
  if (entradas.length > 2_000_000) return { erro: "O arquivo tem itens demais." };
  const itens = {};
  for (const [id, nomes] of entradas) {
    if (!/^\d+$/.test(id) || !Array.isArray(nomes)) return { erro: "Há um item inválido no arquivo." };
    const bons = nomes.filter((n) => typeof n === "string" && marcadores.some((m) => m.nome === n));
    if (bons.length !== nomes.length) return { erro: "Um item usa um marcador que o arquivo não define." };
    if (bons.length) itens[id] = [...new Set(bons)];
  }
  return { ok: { marcadores, itens } };
}
// O que entraria: marcadores novos (cor do arquivo), os de mesmo nome (juntam, sem mudar nome nem cor daqui), os que têm nome de marcador do
// analista (recusados, com as marcas deles) e as marcas de itens que este pacote não leva (fora). Nada do que já está marcado é tirado.
function previaTrazerMarcas(entrada) {
  const igual = (a) => a.trim().toLowerCase();
  const ana = new Set(infoAnalista().map((m) => igual(m.nome))); // só os visíveis: um adotado já saiu de cena
  const aqui = new Map(marcadoresLocais().map((m) => [igual(m.nome), m.nome]));
  const recusados = entrada.marcadores.filter((m) => ana.has(igual(m.nome))).map((m) => m.nome);
  const nomeAqui = (n) => aqui.get(igual(n)) ?? n;
  const noPacote = new Set();
  for (const c of Object.values(P.conversas || {})) for (const it of c.itens || []) noPacote.add(String(it.id));
  const pares = new Map(); // nome final → ids novos
  let fora = 0;
  for (const [id, nomes] of Object.entries(entrada.itens))
    for (const n of nomes) {
      if (recusados.includes(n)) continue;
      if (!FRAG && !noPacote.has(id)) {
        fora++;
        continue;
      }
      const final = nomeAqui(n);
      if ((MARCAS_LOCAIS?.itens[id] || []).includes(final)) continue;
      if (!pares.has(final)) pares.set(final, new Set());
      pares.get(final).add(id);
    }
  const novos = [],
    juntam = [];
  for (const m of entrada.marcadores) {
    if (recusados.includes(m.nome)) continue;
    const q = pares.get(nomeAqui(m.nome))?.size ?? 0;
    if (aqui.has(igual(m.nome))) juntam.push({ nome: nomeAqui(m.nome), itens: q });
    else novos.push({ nome: m.nome, cor: m.cor, itens: q });
  }
  return { novos, juntam, recusados, fora, pares };
}
// Junta ao que já há: a ordem dos marcadores daqui não muda (as teclas continuam), os novos entram no fim.
function trazerMarcasLocais(entrada, previa) {
  MARCAS_LOCAIS ||= { marcadores: [], itens: {}, adotados: [] };
  for (const m of previa.novos) MARCAS_LOCAIS.marcadores.push({ nome: m.nome, cor: m.cor }); // sem `origem` nem `adotados` do arquivo: só acrescenta
  for (const [nome, ids] of [...previa.pares].sort(([a], [b]) => a.localeCompare(b))) for (const id of ids) (MARCAS_LOCAIS.itens[id] ||= []).push(nome);
  return guardarMarcasLocais();
}
