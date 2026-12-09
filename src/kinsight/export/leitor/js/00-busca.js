// Gramática única da busca por texto, portada de web/src/lib/busca.ts (que, junto com src/kinsight/busca.py, a descreve por inteiro).
// As três leem a mesma tabela de casos (web/src/lib/busca.casos.json, conferida em busca.leitor.test.ts): mudou a regra, muda a tabela.
// Aqui ela vale para o pacote comum e o portátil; ao vivo, a lista de conversas continua pelo servidor (FTS5).

/** Sem acento nem caixa (decompõe, tira as marcas, minúscula). */
const semAcento = (s) => String(s).normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

// Palavras como o índice do pacote as grava: de 2 a 40 letras/números, sem "_".
const PALAVRA = /[\p{L}\p{N}]{2,40}/gu;
const SEGMENTO = /[\p{L}\p{N}]+/gu;

// Palavras buscáveis do trecho e os pedaços curtos demais (1 caractere).
function pedacos(bruto) {
  const palavras = [];
  const curtas = [];
  for (const seg of semAcento(bruto).match(SEGMENTO) || []) {
    if (Array.from(seg).length < 2) curtas.push(seg);
    else palavras.push(...(seg.match(PALAVRA) || []));
  }
  return { palavras, curtas };
}

const ehNao = (solta) => solta === solta.toUpperCase() && semAcento(solta) === "nao";

// { grupos: [{ mais: [{ palavras, frase }], menos: [...] }], ignorados: [] } — grupos são alternativas (OU).
function analisar(texto) {
  const grupos = [{ mais: [], menos: [] }];
  const ignorados = [];
  let negar = false;
  for (const m of String(texto).matchAll(/(-)?(?:"([^"]*)"|(\S+))/g)) {
    const sinal = m[1] !== undefined;
    const frase = m[2];
    const solta = m[3];
    if (solta !== undefined && !sinal) {
      if (solta.toUpperCase() === "OU") {
        if (negar) ignorados.push("NÃO"); // NÃO sem termo antes do OU
        const g = grupos[grupos.length - 1];
        if (g.mais.length || g.menos.length) grupos.push({ mais: [], menos: [] });
        negar = false;
        continue;
      }
      if (solta.toUpperCase() === "E") continue;
      if (ehNao(solta)) {
        negar = true;
        continue;
      }
    }
    const neg = sinal || negar;
    negar = false;
    const { palavras, curtas } = pedacos(frase ?? solta);
    ignorados.push(...curtas);
    if (!palavras.length) continue;
    const g = grupos[grupos.length - 1];
    // A negação de várias palavras é a frase (não existe "nem uma nem outra" dentro de um termo só).
    if (neg) g.menos.push({ palavras, frase: palavras.length > 1 });
    else if (frase !== undefined && palavras.length > 1) g.mais.push({ palavras, frase: true });
    else g.mais.push(...palavras.map((p) => ({ palavras: [p], frase: false })));
  }
  if (negar) ignorados.push("NÃO"); // NÃO no fim da busca, sem termo depois
  const saida = [];
  for (const g of grupos) {
    if (g.mais.length) saida.push(g);
    else if (g.menos.length) ignorados.push(...g.menos.map((t) => "-" + t.palavras.join(" ")));
  }
  return { grupos: saida, ignorados };
}

// Uma palavra casa por começo de palavra; a frase, palavra por palavra, inteiras e em ordem.
function termoNoTexto(t, ws) {
  if (t.palavras.length === 1) return ws.some((w) => w.startsWith(t.palavras[0]));
  for (let i = 0; i + t.palavras.length <= ws.length; i++) if (t.palavras.every((p, k) => ws[i + k] === p)) return true;
  return false;
}

// Função que diz se um texto atende à busca (alguma alternativa com todos os termos e nenhum negado); null = busca vazia, não restringe.
function casadorBusca(q) {
  const { grupos } = analisar(q || "");
  if (!grupos.length) return null;
  return (texto) => {
    const ws = semAcento(texto).match(SEGMENTO) || [];
    return grupos.some((g) => g.mais.every((t) => termoNoTexto(t, ws)) && !g.menos.some((t) => termoNoTexto(t, ws)));
  };
}

// Termos positivos para o destaque (sem OU, E, NÃO, -termo nem aspas); frase vem com as palavras separadas por espaço.
function termosBusca(q) {
  const out = [];
  for (const g of analisar(q || "").grupos)
    for (const t of g.mais) {
      const s = t.palavras.join(" ");
      if (!out.includes(s)) out.push(s);
    }
  return out;
}

// Onde os termos aparecem no texto, em ordem e sem sobreposição: [início, fim) nas posições do texto original. Mesma regra do casador:
// sem acento nem caixa, a palavra solta marca só o pedaço digitado (começo da palavra) e a frase, do começo da primeira ao fim da última.
function marcasTermos(texto, termos) {
  if (!termos.length || !texto) return [];
  // Texto sem acento com a posição original de cada letra (tirar a marca pode encurtar, minúscula pode alongar).
  let base = "";
  const origem = [];
  for (let i = 0; i < texto.length;) {
    const c = String.fromCodePoint(texto.codePointAt(i));
    const n = semAcento(c);
    for (let k = 0; k < n.length; k++) origem.push(i);
    base += n;
    i += c.length;
  }
  const palavras = [...base.matchAll(SEGMENTO)].map((m) => ({
    ini: m.index,
    txt: m[0],
  }));
  const fim = (pos) => {
    const o = origem[pos];
    return o + String.fromCodePoint(texto.codePointAt(o)).length;
  };
  const marcas = [];
  for (const termo of termos) {
    const alvo = pedacos(termo).palavras;
    if (!alvo.length) continue;
    if (alvo.length === 1) {
      for (const w of palavras) if (w.txt.startsWith(alvo[0])) marcas.push([origem[w.ini], fim(w.ini + alvo[0].length - 1)]);
    } else {
      for (let i = 0; i + alvo.length <= palavras.length; i++) {
        if (alvo.every((a, k) => palavras[i + k].txt === a)) {
          const u = palavras[i + alvo.length - 1];
          marcas.push([origem[palavras[i].ini], fim(u.ini + u.txt.length - 1)]);
        }
      }
    }
  }
  marcas.sort((a, b) => a[0] - b[0] || b[1] - a[1]);
  let corte = 0;
  return marcas.filter(([ini, f]) => (ini < corte ? false : ((corte = f), true)));
}

// Âncora ao trocar o nível de relevância: dado o item de referência e o que continua na tela, devolve o item que fica no lugar dele.
// O próprio item, se ficou; senão a vizinha mais próxima na ordem da conversa (empate = a seguinte). null se nada ficou.
function vizinhaMaisProxima(ids, ref, presente) {
  const i = ids.indexOf(ref);
  if (i < 0) return null;
  for (let d = 0; d < ids.length; d++) {
    if (i + d < ids.length && presente(ids[i + d])) return ids[i + d];
    if (d && i - d >= 0 && presente(ids[i - d])) return ids[i - d];
  }
  return null;
}

// Janela de desenho da conversa: uma conversa de dezenas de milhares de mensagens não cabe inteira no DOM (desenhada inteira,
// levava segundos para abrir e de novo a cada redesenho). Só uma janela é desenhada; as pontas pedem mais ao rolar.
// pos = índices em c.itens dos itens que aparecem (passam pelos filtros), em ordem; a janela é um intervalo [pa, pb) de posições.
// Guardada como [a, b) em c.itens (S.jan), que continua valendo quando o filtro muda quais itens aparecem.
const JANELA = {
  inicial: 500,
  lado: 250,
  passo: 300,
  minimo: 300,
  maximo: 1500,
};
// Primeira posição de pos cujo índice é >= k (busca binária).
function primeiraPosicao(pos, k) {
  let a = 0,
    b = pos.length;
  while (a < b) {
    const m = (a + b) >> 1;
    if (pos[m] < k) a = m + 1;
    else b = m;
  }
  return a;
}
// Janela [a, b) de c.itens, em posições; abre para os lados até ter o mínimo (o filtro pode ter deixado poucos itens dentro dela).
function recortarJanela(pos, a, b, minimo) {
  let pa = primeiraPosicao(pos, a),
    pb = primeiraPosicao(pos, b);
  const alvo = Math.min(minimo, pos.length),
    falta = alvo - (pb - pa);
  if (falta > 0) {
    pa = Math.max(0, pa - Math.ceil(falta / 2));
    pb = Math.min(pos.length, pb + Math.ceil(falta / 2));
    if (pb - pa < alvo) {
      if (pa === 0) pb = alvo;
      else pa = pos.length - alvo;
    }
  }
  return [pa, pb];
}
// Janela centrada no item de índice k de c.itens (ou no que vem depois dele, se k não aparece).
function janelaAoRedor(pos, k, lado) {
  const p = Math.min(primeiraPosicao(pos, k), Math.max(0, pos.length - 1));
  return [Math.max(0, p - lado), Math.min(pos.length, p + lado + 1)];
}
// Abre mais itens na ponta (dir -1 = para cima, +1 = para baixo); passando do máximo, solta a outra ponta.
function estenderJanela(pos, pa, pb, dir, passo, maximo) {
  if (dir < 0) {
    pa = Math.max(0, pa - passo);
    if (pb - pa > maximo) pb = pa + maximo;
  } else {
    pb = Math.min(pos.length, pb + passo);
    if (pb - pa > maximo) pa = pb - maximo;
  }
  return [pa, pb];
}
// Posições → limites [a, b) em c.itens (total = c.itens.length).
function limitesJanela(pos, total, pa, pb) {
  return [pa > 0 ? pos[pa] : 0, pb < pos.length ? pos[pb] : total];
}
