import { useEffect, useRef } from "react";
import { PAGINAS } from "@/lib/paginas";
import { definir, lerPreferencias, usePreferencias, type Valores } from "@/lib/preferencias";

// Atalhos de teclado: registro único (id, onde vale, teclas padrão, descrição) e um só ouvinte de teclado para a
// interface toda. Cada tela registra o que sabe fazer com useAtalhos(contexto, ações); a pessoa troca as teclas em
// Personalizar › Atalhos (chave atalhos.teclas, só as diferenças) e pode desligar os de uma tecla só.
//
// Tecla escrita como "j", "?", "space", "esc", "arrowdown", "ctrl+k" (Ctrl ou ⌘), "shift+arrowdown"; sequência com
// espaço entre as teclas ("g e": g e depois e). Letras não distinguem maiúscula.

export type Contexto = "global" | "analise" | "gaveta" | "triagem" | "calibracao" | "imagem" | "menu";

export const CONTEXTOS: { id: Contexto; rotulo: string; sub: string; junto: Contexto[] }[] = [
  { id: "global", rotulo: "Em qualquer página", sub: "menos com uma janela aberta", junto: ["analise", "gaveta", "triagem"] },
  { id: "analise", rotulo: "Página Análise", sub: "tabela, visualizador e relacionamentos", junto: ["global", "gaveta", "triagem"] },
  { id: "gaveta", rotulo: "Gaveta do item", sub: "item aberto no Explorador, Conversas, Análise e outras listas", junto: ["global", "analise", "triagem"] },
  { id: "triagem", rotulo: "Triagem da IA na gaveta", sub: "item com sugestão da IA", junto: ["global", "analise", "gaveta"] },
  // Tela cheia: enquanto aberta, só os atalhos dela valem.
  { id: "calibracao", rotulo: "Rotulagem da calibração", sub: "Calibração da IA › Rotular (tela cheia)", junto: [] },
  { id: "imagem", rotulo: "Imagem ampliada e mídia aberta", sub: "foto, vídeo ou áudio aberto em tela cheia", junto: [] },
  { id: "menu", rotulo: "Menu aberto", sub: "menu do usuário, menu do celular e menu do item na Análise", junto: [] },
];

/** ``tambem``: outros contextos em que o mesmo atalho (com as mesmas teclas) vale. */
export type Atalho = { id: string; contexto: Contexto; tambem?: Contexto[]; teclas: readonly string[]; descricao: string };

/** Páginas do menu com atalho padrão "g" + letra; as demais podem ganhar um em Personalizar. */
const IR: Record<string, string> = { painel: "p", explorar: "e", analise: "a", conversas: "c", pessoas: "s", rede: "r", triagem: "t", tarefas: "f" };

export const ATALHOS: Atalho[] = [
  { id: "global.ajuda", contexto: "global", teclas: ["?"], descricao: "Mostrar os atalhos" },
  { id: "global.busca", contexto: "global", teclas: ["/"], descricao: "Ir para a busca da barra de filtros" },
  { id: "global.ir-item", contexto: "global", teclas: ["ctrl+k"], descricao: "Ir para item pelo número" },
  ...PAGINAS.filter((p) => !p.externo).map((p) => ({
    id: `ir.${p.id}`,
    contexto: "global" as const,
    teclas: IR[p.id] ? [`g ${IR[p.id]}`] : [],
    descricao: `Abrir ${p.rotulo}`,
  })),
  { id: "explorador.selecionar-todos", contexto: "global", teclas: ["ctrl+a"], descricao: "Explorador e Análise: selecionar todos os itens do filtro" },
  { id: "analise.selecionar", contexto: "analise", teclas: ["s"], descricao: "Selecionar ou tirar da seleção o item destacado" },
  {
    id: "analise.disposicao",
    contexto: "analise",
    teclas: ["d"],
    descricao: "Disposição padrão: passar entre horizontal e vertical (troca o arranjo; dá para desfazer)",
  },
  { id: "analise.cabecalho", contexto: "analise", teclas: ["h"], descricao: "Recolher ou mostrar o cabeçalho com a busca e os filtros" },
  { id: "analise.maximizar", contexto: "analise", teclas: ["m"], descricao: "Maximizar ou restaurar o grupo do visualizador" },
  { id: "analise.proxima-ocorrencia", contexto: "analise", teclas: ["f3"], descricao: "Próxima ocorrência da busca na aba Texto" },
  { id: "analise.ocorrencia-anterior", contexto: "analise", teclas: ["shift+f3"], descricao: "Ocorrência anterior da busca na aba Texto" },
  { id: "analise.galeria", contexto: "analise", teclas: ["shift+g"], descricao: "Passar entre a Tabela, a Galeria, a Linha do tempo e a Rotina" },
  { id: "analise.desfoque", contexto: "analise", teclas: ["shift+b"], descricao: "Desfocar ou mostrar as imagens (galeria e visualizador)" },
  { id: "analise.cinza", contexto: "analise", teclas: ["shift+c"], descricao: "Imagens em tons de cinza ou coloridas (galeria e visualizador)" },
  {
    id: "analise.abrir",
    contexto: "analise",
    teclas: ["enter"],
    descricao: "Abrir a mídia do item destacado (foto, vídeo e áudio em tela cheia; documento numa aba nova)",
  },
  { id: "analise.marcadores", contexto: "analise", tambem: ["imagem"], teclas: ["ctrl+b"], descricao: "Abrir o gerenciador de marcadores" },
  { id: "analise.menu", contexto: "analise", teclas: ["shift+f10", "contextmenu"], descricao: "Abrir o menu do item destacado (o mesmo do clique direito)" },
  {
    id: "analise.relacionamentos",
    contexto: "analise",
    teclas: ["r"],
    descricao: "Levar as teclas ao painel de relacionamentos (↑ ↓ andam, Enter abre, Shift+F10 menu, Esc volta à tabela)",
  },
  { id: "gaveta.tocar", contexto: "gaveta", teclas: ["space"], descricao: "Tocar ou pausar" },
  { id: "gaveta.proximo", contexto: "gaveta", teclas: ["j", "arrowdown"], descricao: "Próximo item" },
  { id: "gaveta.anterior", contexto: "gaveta", teclas: ["k", "arrowup"], descricao: "Item anterior" },
  ...[0, 1, 2, 3].map((n) => ({
    id: `gaveta.relevancia-${n}`,
    contexto: "gaveta" as const,
    tambem: ["imagem" as const],
    teclas: [String(n)],
    descricao: `Relevância ${n} (também na mídia aberta)`,
  })),
  { id: "gaveta.verificado", contexto: "gaveta", tambem: ["imagem"], teclas: ["v"], descricao: "Marcar ou desmarcar verificado (também na mídia aberta)" },
  { id: "gaveta.fechar", contexto: "gaveta", teclas: ["esc"], descricao: "Fechar a gaveta" },
  { id: "triagem.confirmar", contexto: "triagem", teclas: ["c"], descricao: "Aceitar a relevância sugerida pela IA" },
  { id: "triagem.descartar", contexto: "triagem", teclas: ["x"], descricao: "Descartar a sugestão (falso positivo)" },
  ...[0, 1, 2, 3].map((n) => ({ id: `calibracao.${n}`, contexto: "calibracao" as const, teclas: [String(n)], descricao: `Rotular com relevância ${n}` })),
  { id: "calibracao.incerto", contexto: "calibracao", teclas: ["s", "?"], descricao: "Não sei / pular" },
  { id: "calibracao.nota", contexto: "calibracao", teclas: ["n"], descricao: "Escrever uma nota" },
  { id: "calibracao.anterior", contexto: "calibracao", teclas: ["arrowleft"], descricao: "Item anterior" },
  { id: "calibracao.proximo", contexto: "calibracao", teclas: ["arrowright"], descricao: "Próximo item" },
  { id: "calibracao.sair", contexto: "calibracao", teclas: ["esc"], descricao: "Sair da rotulagem" },
  { id: "imagem.anterior", contexto: "imagem", teclas: ["arrowleft"], descricao: "Imagem anterior (na Análise: mídia anterior do resultado)" },
  { id: "imagem.proximo", contexto: "imagem", teclas: ["arrowright"], descricao: "Próxima imagem (na Análise: próxima mídia do resultado)" },
  { id: "imagem.fechar", contexto: "imagem", teclas: ["esc"], descricao: "Fechar a imagem" },
  { id: "imagem.tocar", contexto: "imagem", teclas: ["space"], descricao: "Tocar ou pausar o vídeo ou o áudio aberto" },
  { id: "imagem.info", contexto: "imagem", teclas: ["i"], descricao: "Mostrar ou esconder as informações da mídia (Análise)" },
  { id: "imagem.marcadores", contexto: "imagem", teclas: ["t"], descricao: "Pôr ou tirar marcadores do item aberto (mídia aberta)" },
  { id: "imagem.novo-marcador", contexto: "imagem", teclas: ["n"], descricao: "Criar um marcador e pôr no item aberto (mídia aberta)" },
  { id: "menu.fechar", contexto: "menu", teclas: ["esc"], descricao: "Fechar o menu" },
];

const porId = new Map(ATALHOS.map((a) => [a.id, a]));
export const atalho = (id: string) => porId.get(id);

// ─── Teclas ─────────────────────────────────────────────────────────────────

const NOMES: Record<string, string> = { " ": "space", escape: "esc", "|": "pipe", spacebar: "space", esc: "esc" };
const MODIFICADORES = new Set(["Control", "Shift", "Alt", "Meta", "AltGraph", "CapsLock", "Dead", "Unidentified", "Process"]);

/** A tecla do evento no formato do registro; null para Shift/Ctrl sozinhos e teclas mortas. ``shiftLetra``:
 * Shift + letra vira "shift+b" (atalho próprio; ao teclar, sem atalho nela vale a letra sozinha). */
export function teclaDoEvento(e: Pick<KeyboardEvent, "key" | "ctrlKey" | "metaKey" | "altKey" | "shiftKey">, shiftLetra = false): string | null {
  if (!e.key || MODIFICADORES.has(e.key)) return null;
  const k = e.key.toLowerCase();
  const nome = NOMES[k] ?? k;
  const ctrl = e.ctrlKey || e.metaKey;
  // Shift só conta nas teclas sem caractere ("shift+arrowdown") e junto de Ctrl/Alt; "?" já é Shift + "/".
  const shift = e.shiftKey && (nome.length > 1 || ctrl || e.altKey || (shiftLetra && /^[a-z]$/.test(nome))) && nome !== "space";
  return [ctrl && "ctrl", e.altKey && "alt", shift && "shift", nome].filter(Boolean).join("+");
}

/** De uma tecla só, sem Ctrl/Alt (desligáveis): letras, números, "/", "g e". Esc fica sempre. */
export const umaTecla = (t: string) => t !== "esc" && !/(^|\s)(ctrl|alt)\+/.test(t);

const ROTULOS: Record<string, string> = {
  space: "espaço",
  esc: "Esc",
  arrowdown: "↓",
  arrowup: "↑",
  arrowleft: "←",
  arrowright: "→",
  enter: "Enter",
  tab: "Tab",
  backspace: "⌫",
  delete: "Del",
  pipe: "|",
  ctrl: "Ctrl",
  alt: "Alt",
  shift: "Shift",
  f3: "F3",
  f10: "F10",
  contextmenu: "Menu",
};

/** Cada tecla da sequência, como aparece num <kbd>: "ctrl+k" → ["Ctrl+K"], "g e" → ["g", "e"]. */
export function partesTecla(t: string): string[] {
  return t.split(" ").map((passo) =>
    passo
      .split("+")
      .map((p, i, todas) => ROTULOS[p] ?? (i < todas.length - 1 || todas.length > 1 ? p.toUpperCase() : p))
      .join("+"),
  );
}
export const rotuloTecla = (t: string) => partesTecla(t).join(" ");

// ─── Teclas de cada atalho (padrão ou da pessoa) ────────────────────────────

function trocadas(v: Pick<Valores, "atalhos.teclas">): Map<string, string[]> {
  const m = new Map<string, string[]>();
  for (const x of v["atalhos.teclas"]) {
    const i = x.indexOf("=");
    if (porId.has(x.slice(0, i))) m.set(x.slice(0, i), x.slice(i + 1) ? x.slice(i + 1).split("|") : []);
  }
  return m;
}

export function teclasDe(id: string, v: Pick<Valores, "atalhos.teclas">): readonly string[] {
  return trocadas(v).get(id) ?? atalho(id)?.teclas ?? [];
}

/** Lista nova de atalhos.teclas com as teclas de ``id`` (as padrão tiram o id da lista). */
export function comTeclas(v: Pick<Valores, "atalhos.teclas">, id: string, teclas: readonly string[]): string[] {
  const resto = v["atalhos.teclas"].filter((x) => x.slice(0, x.indexOf("=")) !== id);
  const padrao = atalho(id)?.teclas ?? [];
  if (JSON.stringify([...teclas]) === JSON.stringify([...padrao])) return resto;
  return [...resto, `${id}=${teclas.join("|")}`];
}

const contexto = (c: Contexto) => CONTEXTOS.find((x) => x.id === c)!;
/** Dois atalhos podem valer ao mesmo tempo (mesmo contexto, ou contextos que aparecem juntos)? */
export const coexistem = (a: Contexto, b: Contexto) => a === b || contexto(a).junto.includes(b);

/** Atalho que já usa a tecla (ou uma sequência que começa por ela, ou é começo dela) onde ``id`` também vale. */
export function conflito(id: string, tecla: string, v: Pick<Valores, "atalhos.teclas">): Atalho | null {
  const meu = atalho(id);
  if (!meu) return null;
  const choca = (a: string, b: string) => a === b || a.startsWith(`${b} `) || b.startsWith(`${a} `);
  const onde = (a: Atalho) => [a.contexto, ...(a.tambem ?? [])];
  const juntos = (a: Atalho) => onde(meu).some((x) => onde(a).some((y) => coexistem(x, y)));
  for (const outro of ATALHOS) if (outro.id !== id && juntos(outro) && teclasDe(outro.id, v).some((t) => choca(t, tecla))) return outro;
  return null;
}

/** Atalho que já usa a tecla na página Análise (onde valem as teclas dos marcadores, 0 a 9): essa tecla fica com o
 *  atalho, e o marcador não pode tomá-la. */
export function teclaOcupada(tecla: string, v: Pick<Valores, "atalhos.teclas">): Atalho | null {
  for (const a of ATALHOS) if (coexistem("analise", a.contexto) && teclasDe(a.id, v).includes(tecla)) return a;
  return null;
}

// ─── Despachante ────────────────────────────────────────────────────────────

/** Ação de um atalho; devolver false = não se aplica agora (a tecla segue o caminho normal). */
type Acao = (e: KeyboardEvent) => void | boolean;
type Registro = { contexto: Contexto; acoes: () => Partial<Record<string, Acao>> };

const registros: Registro[] = [];
let pendente = "";
let timerSeq: ReturnType<typeof setTimeout> | undefined;
/** Personalizar › Atalhos capturando uma tecla: nada dispara. */
let pausado = 0;
export const pausarAtalhos = () => {
  pausado++;
  return () => void pausado--;
};

export const emCampo = (el: EventTarget | null) =>
  el instanceof HTMLElement && (el.isContentEditable || !!el.closest("input, textarea, select, [contenteditable='true']"));

/** Registros que valem agora, do mais novo ao mais velho. Uma tela cheia (calibração, imagem, menu) vale sozinha,
 * a mais nova delas, mesmo que uma tela de trás se registre de novo depois (ex.: a gaveta ao trocar de item). */
function ativos(): Registro[] {
  for (let i = registros.length - 1; i >= 0; i--) if (!contexto(registros[i].contexto).junto.length) return [registros[i]];
  return [...registros].reverse();
}

function procurar(tecla: string, regs: Registro[], v: Valores): { acao: Acao } | "prefixo" | null {
  let prefixo = false;
  for (const reg of regs) {
    const acoes = reg.acoes();
    for (const [id, acao] of Object.entries(acoes)) {
      if (!acao) continue;
      const teclas = teclasDe(id, v).filter((t) => v["atalhos.simples"] || !umaTecla(t));
      if (teclas.includes(tecla)) return { acao };
      if (teclas.some((t) => t.startsWith(`${tecla} `))) prefixo = true;
    }
  }
  return prefixo ? "prefixo" : null;
}

function aoTeclar(e: KeyboardEvent) {
  if (pausado || e.defaultPrevented || e.isComposing) return;
  const tecla = teclaDoEvento(e);
  if (!tecla) return;
  const exata = teclaDoEvento(e, true)!;
  // Janela (Modal) aberta: os atalhos das telas de trás não podem agir por baixo dela.
  if (document.querySelector(".k-modal")) return;
  // Num campo de texto, só os com Ctrl/Alt (a tecla é do texto).
  if (emCampo(e.target) && umaTecla(tecla)) return;
  const regs = ativos();
  const v = lerPreferencias();
  const tentar = (t: string) => {
    const r = procurar(t, regs, v);
    if (r && r !== "prefixo" && r.acao(e) !== false) {
      e.preventDefault();
      return true;
    }
    return r;
  };
  if (pendente) {
    const seq = `${pendente} ${tecla}`;
    pendente = "";
    clearTimeout(timerSeq);
    if (tentar(seq) === true) return;
  }
  // Shift + letra: o atalho dela, se houver; senão a letra sozinha (Shift+J anda como j).
  if (exata !== tecla && tentar(exata) === true) return;
  const r = tentar(tecla);
  if (r === "prefixo") {
    pendente = tecla;
    e.preventDefault();
    timerSeq = setTimeout(() => (pendente = ""), 1500);
  }
}

function registrar(reg: Registro) {
  if (!registros.length) window.addEventListener("keydown", aoTeclar);
  registros.push(reg);
  return () => {
    registros.splice(registros.indexOf(reg), 1);
    if (!registros.length) window.removeEventListener("keydown", aoTeclar);
  };
}

/** Liga os atalhos de uma tela enquanto ela estiver montada (e ``ativo``). Ação ausente = atalho desligado ali. */
export function useAtalhos(ctx: Contexto, acoes: Partial<Record<string, Acao | false | null | undefined>>, ativo = true) {
  const ref = useRef(acoes);
  ref.current = acoes;
  useEffect(() => {
    if (!ativo) return;
    return registrar({
      contexto: ctx,
      acoes: () => Object.fromEntries(Object.entries(ref.current).filter(([, a]) => typeof a === "function")) as Record<string, Acao>,
    });
  }, [ctx, ativo]);
}

/** Primeira tecla do atalho, para o title dos botões: comTecla("Próximo", "gaveta.proximo") → "Próximo (j)". */
export function useTecla() {
  const v = usePreferencias();
  return (texto: string, id: string) => {
    const t = teclasDe(id, v).find((x) => v["atalhos.simples"] || !umaTecla(x));
    return t ? `${texto} (${rotuloTecla(t)})` : texto;
  };
}

/** Teclas que valem para o atalho agora (sem as de uma tecla, se desligadas). */
export function useTeclas(id: string): readonly string[] {
  const v = usePreferencias();
  return teclasDe(id, v).filter((x) => v["atalhos.simples"] || !umaTecla(x));
}

export function trocarTeclas(id: string, teclas: readonly string[]) {
  definir("atalhos.teclas", comTeclas(lerPreferencias(), id, teclas));
}

/** Só para testes: zera o despachante. */
export function _zerar() {
  registros.splice(0);
  pendente = "";
  pausado = 0;
  window.removeEventListener("keydown", aoTeclar);
}
