/* ─── O que aparece nos balões (painel Exibir; vale também para a cópia ao Word) ─── */
const VER = [
  ["ia", "Análise da IA", "relevância, categorias, resumo, fatos, menções e voz"],
  ["destaques", "Destaques dos trechos citados", "marcação amarela do que a IA citou"],
  ["bordas", "Bordas de relevância", "borda vermelha (alta) ou âmbar (média) no balão"],
  ["triagem", "Triagem e links", "botões do analista", true],
  ["extr_audio", "Transcrição do áudio", "texto gerado por máquina a partir da fala"],
  ["extr_ocr", "Texto na imagem (OCR)", "texto lido nas fotos e imagens, gerado por máquina"],
  ["extr_doc", "Texto do documento (PDF…)", "texto extraído de PDFs e outros documentos"],
  ["extr_fala", "Fala do vídeo", "transcrição do áudio dos vídeos, gerada por máquina"],
  ["avisos", "Avisos da extração", "apagada, lixeira, não enviada, repetido, arquivo não disponível…"],
  ["id", "Número do item", "o #123 ao lado da hora"],
  ["origem", "Referência de origem", "msg_uid, ID na origem (Cellebrite, Google…), decodificador, caminho e offset"],
  ["coment", "Comentário do analista", ""],
  ["marcadores", "Marcadores do analista", "etiquetas coloridas da página Análise; os que você editar passam para Minhas marcas"],
  ["minhas_marcas", "Minhas marcas", "marcadores seus (e os do analista que você alterou), só neste navegador (não vão para o Word nem o PDF)"],
  ["md5", "Hash MD5 das mídias", "abaixo de cada mídia"],
  ["sha256", "Hash SHA-256 das mídias", "abaixo de cada mídia"],
];
const CAMADA_VER = {
  destaques: "ia",
  bordas: "ia",
  extr_audio: "transcricao",
  extr_ocr: "transcricao",
  extr_doc: "transcricao",
  extr_fala: "transcricao",
  coment: "comentarios",
  md5: "hashes",
  sha256: "hashes",
  id: "_",
  minhas_marcas: "_",
  avisos: "_",
};
const EXTR_TIPO_VER = ["extr_audio", "extr_ocr", "extr_doc", "extr_fala"];
const CEGA = URLP.get("cega") === "1"; // aberto pela calibração às cegas: oculta a análise da IA sem mudar as preferências salvas
function lerVer() {
  const padrao = Object.fromEntries(VER.map(([k]) => [k, k !== "md5" && k !== "sha256"]));
  try {
    const g = JSON.parse(ler("ver") || "{}");
    // Antes havia uma caixa só ("Textos extraídos"): quem a desligou continua sem nenhum dos quatro textos.
    if (g.extraidos === false) for (const k of EXTR_TIPO_VER) if (!(k in g)) g[k] = false;
    delete g.extraidos;
    const base = { ...padrao, ...g };
    return CEGA ? { ...base, ia: false, destaques: false, bordas: false } : base;
  } catch {
    return CEGA ? { ...padrao, ia: false, destaques: false, bordas: false } : padrao;
  }
}
const V = (k) => !!S.ver[k];
// Texto extraído de um anexo: cada tipo tem a sua caixa; a descrição da IA de visão fica com a "Análise da IA".
const VEXTR = (tipo) => V({ ocr: "extr_ocr", documento: "extr_doc", fala: "extr_fala", descricao: "ia" }[tipo] || "extr_ocr");

let INFO = null,
  LISTA = [],
  USUARIO = null;
const CONV = new Map(); // id → conversa completa
const porId = new Map(); // id do item → { it, c }
const S = {
  conv: null,
  relMin: CEGA ? 0 : +(ler("relMin") ?? 0),
  marcF: { modo: "todos", nomes: [] }, // filtro por marcador (05-marcadores-filtro.js); vale junto da relevância e só nesta sessão
  obs: ler("obs") || "relevantes",
  busca: "",
  noCortado: null, // acertos da busca nos textos cortados (ao vivo): { q, ids }
  filtroLista: null,
  tipoLista: "", // tipo de conversa escolhido no menu Tipo ("" = todos | individual | grupo | status); soma-se ao chip
  tipoAberto: false,
  marcLista: [], // marcadores escolhidos no chip "Com marcador…" da lista de conversas (vazio = qualquer); só nesta sessão
  fontes: [], // fontes escolhidas na lista (vazio: todas)
  revelar: new Set(),
  info: CEGA ? false : ler("info") !== "0",
  achados: null,
  navIdx: -1,
  buscaIdx: -1,
  ver: lerVer(),
  menuVer: false,
  selecionando: false,
  selecao: new Set(), // mensagens selecionadas (temporário, só para copiar/exportar); não é o marcador do analista
  editando: null,
  origem: null,
  folha: null, // celular: o que está aberto na folha de baixo ("ajustes", {obs: id}, {menu: id})
  colOrig: ler("colOrig") || "",
  semCopias: ler("semCopias") === "1", // filtros das coleções
  pergSeg: null, // Pergunte à IA: pergunta anterior do seguimento
  pergApagar: null, // Pergunte à IA: pedindo o motivo para apagar esta
  pergAberto: false, // Pergunte à IA: seção recolhida até o analista abrir
  membrosAberto: null, // Membros do grupo: escolha do analista (null: aberta só em grupo pequeno)
  pessoa: null, // navegação pelas mensagens de um membro: {i: índice em c.membros, atual: id do item, em: quando saltou}
};
const podeEditar = () => VIVO && INFO?.acesso === "escrita"; // escrita no caso aberto (admin: todos)
// Mensagens selecionadas: valem entre conversas (para exportar várias de uma vez) e sobrevivem a recarregar a aba.
const CHAVE_SEL = () => "leitor:sel:" + (CASO || "pacote");
try {
  for (const id of JSON.parse(sessionStorage.getItem(CHAVE_SEL()) || "[]")) S.selecao.add(+id);
} catch {
  /* sem armazenamento */
}
const guardarSel = () => {
  try {
    sessionStorage.setItem(CHAVE_SEL(), JSON.stringify([...S.selecao]));
  } catch {
    /* sem armazenamento */
  }
};
const selecionadasAqui = (c) => (c ? c.itens.filter((it) => S.selecao.has(it.id)).length : 0);
// Recorte do pacote (o que ficou de fora não está nesta página).
const RECORTE = P?.recorte?.parcial ? P.recorte : null;
// Camada da análise presente nesta página (ao vivo e pacotes sem recorte: todas).
// "transcricao" (a camada de antes da etapa 3) vale com qualquer das duas novas: o pacote pode levar só a automática ou só a do analista.
const TEM = (k) =>
  k === "_" ||
  !P?.recorte?.camadas ||
  P.recorte.camadas.includes(k) ||
  (k === "transcricao" && (P.recorte.camadas.includes("transcricao_auto") || P.recorte.camadas.includes("transcricao_manual")));
if (!TEM("ia")) S.relMin = 0; // filtro guardado de outra vez esconderia tudo num pacote sem a análise
function recorteHtml(cls) {
  if (!RECORTE) return "";
  const l = RECORTE.descricao || [];
  return `<div class="${cls}"><div><b>Exportação parcial</b>${RECORTE.modelo ? ` · ${esc(RECORTE.modelo)}` : ""}</div><span>${l.map(esc).join(" · ")}</span><span class="pequeno">O que ficou fora deste recorte não está no pacote; as lacunas aparecem nas conversas.</span></div>`;
}
const lacunaHtml = (n) => `<div class="lacuna"><span>… ${n} ${n === 1 ? "mensagem não incluída" : "mensagens não incluídas"} neste pacote …</span></div>`;

// Coleção (todos os vídeos, fotos ou documentos): os itens são os mesmos das conversas; o índice continua apontando
// para a conversa de origem, e a coleção só entra quando a conversa ainda não foi carregada.
const ehColecao = (c) => c?.tipo === "colecao";
const idConv = (v) => (/^\d+$/.test(String(v)) ? +v : String(v));
function indexar(c) {
  for (const it of c.itens)
    if (!ehColecao(c) || !porId.has(it.id)) {
      porId.set(it.id, { it, c });
      if (temTranscLocais()) aplicarTranscLocal(it);
    }
}
// Caso portátil: item de um marcador numa conversa que ainda não foi aberta (ts, prévia e nome vêm na página).
function itemFrag(id) {
  const m = FRAG?.marcados?.[id];
  return m ? { it: { ts: m.ts, texto: m.previa }, c: { id: m.conv, nome: m.nome } } : null;
}
// O item na conversa (ou coleção) aberta; senão, onde estiver.
function achar(id) {
  const c = CONV.get(S.conv);
  const it = c?.itens.find((x) => x.id === id);
  return it ? { it, c } : porId.get(id);
}
// Caso portátil: os dados são arquivos .js (fetch não funciona em file://) que se registram em window.LEITOR_FRAG.
const FR = (window.LEITOR_FRAG = window.LEITOR_FRAG || { c: {}, b: {}, i: {} });
const carregarScript = (src) =>
  new Promise((ok, falhou) => {
    const s = document.createElement("script");
    s.src = src;
    // Pacote com senha (Caso portátil): o arquivo chega cifrado e o cofre o decifra antes de os dados existirem.
    s.onload = () => (window.Cofre ? window.Cofre.abrir(src).then(ok, falhou) : ok());
    s.onerror = () => falhou(new Error(`Arquivo ausente neste pacote: ${src}`));
    document.head.appendChild(s);
  });
async function conversaFragmentada(id) {
  const k = String(id);
  const arqs = [];
  if (!FR.c[k]) arqs.push(carregarScript(`dados/conversas/${k}.js`));
  await Promise.all(arqs);
  const cab = FR.c[k];
  if (!cab) return null;
  const blocos = [];
  for (let n = 0; n < cab.blocos; n++) if (!FR.b[`${k}-${n}`]) blocos.push(carregarScript(`dados/conversas/${k}-${n}.js`));
  await Promise.all(blocos);
  const itens = [];
  for (let n = 0; n < cab.blocos; n++) itens.push(...FR.b[`${k}-${n}`]);
  return { ...cab, itens };
}
// A conversa faz parte do pacote? (Carregada ou não: no pacote fragmentado nem todas estão na memória.)
const incluida = (id) => (VIVO ? true : FRAG ? FRAG.ids.includes(id) : CONV.has(id));
async function carregarConversa(id, forcar) {
  if (!forcar && CONV.has(id)) return CONV.get(id);
  const c = VIVO ? await api("GET", `/leitor/conversas/${id}`) : FRAG ? await conversaFragmentada(id) : P.conversas[String(id)];
  if (!c) throw new Error("Conversa fora deste pacote.");
  CONV.set(id, c);
  indexar(c);
  return c;
}

// `acao` ({rotulo, fazer}): botão no aviso (o Desfazer dos marcadores); o aviso fica mais tempo na tela.
function toast(msg, erro, acao) {
  const t = document.createElement("div");
  t.className = "toast" + (erro ? " erro" : "");
  t.textContent = msg;
  if (acao) {
    const b = document.createElement("button");
    b.textContent = acao.rotulo;
    b.onclick = () => {
      t.remove();
      acao.fazer();
    };
    t.appendChild(b);
  }
  document.body.appendChild(t);
  setTimeout(() => t.remove(), acao ? 7000 : 3500);
}
