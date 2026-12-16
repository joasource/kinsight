import clsx from "clsx";
import {
  Check,
  ChevronRight,
  CircleCheck,
  Cog,
  Copy,
  Clock,
  Crosshair,
  Download,
  ExternalLink,
  Eye,
  Filter,
  ListChecks,
  LocateFixed,
  MessageSquare,
  Minus,
  Play,
  ScanFace,
  Square,
  Star,
  SquareCheck,
  Tags,
  X,
  type LucideIcon,
} from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { urlAnexo, urlArquivo } from "@/api/client";
import type { AudioItem } from "@/api/types";
import { useRevisarLote } from "@/components/AcoesLote";
import { abrirFiltroRosto } from "@/components/FiltroRosto";
import { anexosVisiveis, descricaoLigacao, ehAudio, nomeTipo } from "@/components/ItemConversa";
import { useAplicarMarcadores } from "@/components/Marcadores";
import { useToast } from "@/components/ui";
import { rotuloTecla, teclasDe, umaTecla, useAtalhos } from "@/lib/atalhos";
import { copiarTexto } from "@/lib/copiar";
import type { Filtros } from "@/lib/filtros";
import { data, dataHora, nomeConversa, num, RELEVANCIA } from "@/lib/format";
import { useMarcadores } from "@/lib/marcadores";
import { semBuscaDeRosto } from "@/lib/pacote";
import { usePreferencias } from "@/lib/preferencias";
import { ABAS_REL, useDetalhe, type AbaRel } from "./Item";
import { documentoDoItem, midiasDoItem } from "./Midia";
import { filtrarPelaCelula, remetenteDe } from "./Tabela";

// Menu do item na página Análise (clique direito na tabela ou na galeria; Shift+F10 ou a tecla Menu no destacado),
// como o do IPED. Vale para os selecionados se o item clicado estiver entre eles; senão, só para o clicado. Um nível
// de submenu, que abre ao passar o mouse ou com →; ↑ ↓ andam, ← volta, Esc fecha. O que grava (marcadores,
// relevância, verificado, processar) só aparece para quem tem escrita no caso. Aberto num painel de relacionamento
// (``rel``), vale só para o item clicado, que pode estar fora do resultado: em vez de "Selecionar todos" e "Limpar a
// seleção" vêm "Destacar na tabela" e "Ir para o item".

/** Lista de um painel de relacionamento de onde o menu foi aberto (a mídia aberta anda por ela). */
export type OrigemRel = { rotulo: string; lista: AudioItem[] };

/** Onde o menu abre e para quais itens. */
export type MenuAlvo = { x: number; y: number; item: AudioItem; ids: number[]; rel?: OrigemRel };

/** Itens a que o menu vale: os selecionados, se o clicado está entre eles; senão, só o clicado. */
export function alvoDoMenu(marcados: ReadonlySet<number>, id: number): number[] {
  return marcados.has(id) ? [...marcados] : [id];
}

type Estado = "todos" | "alguns" | "nenhum";

/** Quantos dos itens têm a opção. ``total`` conta também os que não estão carregados (esses contam como sem). */
export function estadoEm(alvos: readonly AudioItem[], total: number, tem: (a: AudioItem) => boolean): Estado {
  const n = alvos.filter(tem).length;
  return n === 0 ? "nenhum" : n === total ? "todos" : "alguns";
}

/** O conteúdo do item em texto puro (o mesmo da coluna conteúdo da tabela). */
export function textoDoItem(a: AudioItem): string {
  if (a.item_tipo === "ligacao") return descricaoLigacao(a.ligacao);
  const texto = ehAudio(a) ? a.transcricao : a.texto;
  if (texto) return texto;
  return anexosVisiveis(a)
    .filter((n) => n.tipo !== "link")
    .map((n) => n.nome || nomeTipo(n.tipo, 1))
    .join(", ");
}

/** Uma linha por item, colunas separadas por tabulação (cola como tabela no Excel e no Word). */
export function linhaDoItem(a: AudioItem): string {
  const limpo = (s: string) => s.replace(/\s+/g, " ").trim();
  return [`#${a.id}`, dataHora(a.ts_local), nomeTipo(a.item_tipo ?? "outro", 1), nomeConversa(a), remetenteDe(a), textoDoItem(a)].map(limpo).join("\t");
}

/** Colunas que o "Filtrar por" oferece, com o valor do item (as mesmas do Ctrl + clique direito na célula). */
export function filtrosDoItem(a: AudioItem, comFonte: boolean, nomeFonte: (id: number) => string): { coluna: string; rotulo: string }[] {
  const r = [{ coluna: "conversa", rotulo: `Conversa: ${nomeConversa(a)}` }];
  r.push({ coluna: "remetente", rotulo: a.remetente || a.de_titular === 1 ? `Remetente: ${remetenteDe(a)}` : "Sem remetente" });
  if (a.ts_local) r.push({ coluna: "data", rotulo: `Dia: ${data(a.ts_local)}` });
  r.push({ coluna: "tipo", rotulo: `Tipo: ${nomeTipo(a.item_tipo ?? "outro", 1)}` });
  if (comFonte) r.push({ coluna: "fonte", rotulo: `Fonte: ${nomeFonte(a.fonte_id)}` });
  r.push({ coluna: "etiquetas", rotulo: a.tags.length ? `Marcadores: ${a.tags.join(", ")}` : "Sem marcador" });
  return r;
}

const nomeDoCaminho = (p: string | null | undefined) => p?.split(/[\\/]/).pop() || undefined;

function baixar(url: string, nome?: string) {
  const el = document.createElement("a");
  el.href = url;
  el.download = nome ?? "";
  document.body.appendChild(el);
  el.click();
  el.remove();
}

export type Entrada =
  | "-"
  | {
      id: string;
      rotulo: ReactNode;
      icone?: LucideIcon;
      /** Quadrado na cor (marcadores, relevância). */
      cor?: string;
      tecla?: string;
      dica?: string;
      desligada?: boolean;
      /** Opção que liga e desliga: todos os itens têm (✓), alguns (−). */
      estado?: Estado;
      fazer?: () => void;
      sub?: Entrada[];
      /** Conteúdo livre no fim do submenu (ex.: o campo do novo marcador). */
      rodape?: ReactNode;
    };

export function MenuItem({
  alvo,
  itens,
  marcados,
  podeEditar,
  comFonte,
  nomeFonte,
  set,
  urlExplorador,
  urlConversa,
  onAbrir,
  onSelecionar,
  onSelecionarTodos,
  onLimparSelecao,
  onGerenciar,
  onProcessar,
  onVer,
  onIr,
  onDestacar,
  onIrItem,
  naTabela: estaNaTabela,
  onFechar,
}: {
  alvo: MenuAlvo;
  /** Itens carregados do resultado, na ordem da tabela. */
  itens: AudioItem[];
  marcados: ReadonlySet<number>;
  podeEditar: boolean;
  comFonte: boolean;
  nomeFonte: (id: number) => string;
  set: (patch: Partial<Filtros>) => void;
  urlExplorador: (id: number) => string;
  urlConversa: (a: AudioItem) => string | null;
  onAbrir: (id: number) => void;
  onSelecionar: (id: number) => void;
  onSelecionarTodos: () => void;
  onLimparSelecao: () => void;
  onGerenciar: () => void;
  onProcessar: (ids: number[]) => void;
  onVer: (aba: AbaRel, id: number) => void;
  /** Navega para outra página do app. */
  onIr: (url: string) => void;
  /** Destaca o item na tabela (menu de relacionamento, item que está no resultado). */
  onDestacar?: (id: number) => void;
  /** Tira os filtros e destaca o item (menu de relacionamento, item fora do resultado). */
  onIrItem?: (id: number) => void;
  /** O item está no resultado? null = não se sabe ainda (a tabela carrega por partes; destacar procura a posição
   * e avisa se ele estiver fora). Sem a função, vale estar entre ``itens``. */
  naTabela?: (id: number) => boolean | null;
  onFechar: () => void;
}) {
  const { item: a, ids, rel } = alvo;
  const toast = useToast();
  const marcadores = useMarcadores();
  const { aplicar } = useAplicarMarcadores();
  const revisar = useRevisarLote();
  const um = ids.length === 1;
  const detalhe = useDetalhe(um ? a.id : null).data;
  const conjunto = new Set(ids);
  const alvos = um ? [a] : itens.filter((i) => conjunto.has(i.id));
  const prefs = usePreferencias();
  const tecla = (id: string) => {
    const t = teclasDe(id, prefs).find((x) => prefs["atalhos.simples"] || !umaTecla(x));
    return t ? rotuloTecla(t) : undefined;
  };
  const tAbrir = tecla("analise.abrir");
  const tSelecionar = tecla("analise.selecionar");
  const tTodos = tecla("explorador.selecionar-todos");
  const tGerenciar = tecla("analise.marcadores");

  const feito = (f: () => void) => () => {
    onFechar();
    f();
  };
  const copiar = (texto: string, quantos = alvos.length) => {
    copiarTexto(texto).then((ok) => {
      if (!ok) toast("Não foi possível copiar.", "erro");
      else if (quantos < ids.length) toast(`Copiados ${num(quantos)} de ${num(ids.length)} itens (só os já carregados na tabela).`);
      else toast("Copiado.");
    });
  };

  const arquivos = [
    ...(ehAudio(a) && a.tem_arquivo ? [{ id: "audio", nome: nomeDoCaminho(detalhe?.path) ?? `item-${a.id}`, url: urlArquivo(a.id) }] : []),
    ...anexosVisiveis(a)
      .filter((n) => n.tem_arquivo && n.tipo !== "link")
      .map((n) => ({ id: `anexo-${n.id}`, nome: n.nome || `anexo-${n.id}`, url: urlAnexo(n.id) })),
  ];
  const temMidia = midiasDoItem(a).length > 0 || !!documentoDoItem(a);
  const conversa = urlConversa(a);
  const selecionado = marcados.has(a.id);
  const naTabela = estaNaTabela ? estaNaTabela(a.id) : itens.some((i) => i.id === a.id);

  const entradas: Entrada[] = [
    {
      id: "abrir",
      rotulo: "Abrir a mídia",
      icone: Play,
      tecla: rel ? undefined : tAbrir,
      desligada: !temMidia,
      dica: temMidia ? undefined : "O item não tem foto, vídeo, áudio nem documento",
      fazer: feito(() => onAbrir(a.id)),
    },
    { id: "conversa", rotulo: "Abrir na conversa", icone: MessageSquare, desligada: !conversa, fazer: feito(() => conversa && onIr(conversa)) },
    { id: "explorador", rotulo: "Abrir no Explorador", icone: ExternalLink, fazer: feito(() => onIr(urlExplorador(a.id))) },
    {
      id: "momento",
      rotulo: "O que aconteceu em volta",
      icone: Clock,
      desligada: !a.ts_local,
      dica: a.ts_local ? "Tudo o que aconteceu neste horário em todas as conversas e aparelhos do caso" : "O item não tem horário",
      fazer: feito(() => onVer("momento", a.id)),
    },
    "-",
    ...(rel
      ? [
          {
            id: "destacar",
            rotulo: "Destacar na tabela",
            icone: Crosshair,
            desligada: naTabela === false,
            dica:
              naTabela === false
                ? "O item está fora do resultado atual: use Ir para o item"
                : naTabela == null
                  ? "Rola a tabela até o item (se ele estiver fora do resultado, o aviso oferece tirar os filtros)"
                  : undefined,
            fazer: feito(() => onDestacar?.(a.id)),
          },
          {
            id: "ir",
            rotulo: "Ir para o item",
            icone: LocateFixed,
            dica: "Tira os filtros e a busca e destaca o item na tabela",
            fazer: feito(() => onIrItem?.(a.id)),
          },
        ]
      : []),
    {
      id: "selecionar",
      rotulo: selecionado ? "Tirar da seleção" : "Selecionar",
      icone: selecionado ? Square : SquareCheck,
      tecla: rel ? undefined : tSelecionar,
      dica: rel && naTabela === false && !selecionado ? "Entra na seleção mesmo fora do resultado atual" : undefined,
      fazer: feito(() => onSelecionar(a.id)),
    },
    ...(rel ? [] : [{ id: "todos", rotulo: "Selecionar todos do filtro", icone: ListChecks, tecla: tTodos, fazer: feito(onSelecionarTodos) }]),
    ...(marcados.size && !rel ? [{ id: "limpar", rotulo: `Limpar a seleção (${num(marcados.size)})`, icone: X, fazer: feito(onLimparSelecao) }] : []),
  ];
  if (podeEditar) {
    const rel = (n: number | null) => estadoEm(alvos, ids.length, (i) => i.relevancia === n);
    const verificados = estadoEm(alvos, ids.length, (i) => i.verificado);
    entradas.push(
      "-",
      {
        id: "marcadores",
        rotulo: "Marcadores",
        icone: Tags,
        sub: [
          ...marcadores.lista.map((m) => {
            const estado = estadoEm(alvos, ids.length, (i) => i.tags.includes(m.nome));
            return {
              id: `m-${m.nome}`,
              rotulo: m.nome,
              cor: m.cor,
              tecla: m.tecla ?? undefined,
              estado,
              dica: [m.comentario, estado === "todos" ? "Clique tira" : "Clique põe"].filter(Boolean).join(" · "),
              fazer: feito(() => aplicar(ids, [m.nome], estado === "todos")),
            };
          }),
          ...(marcadores.lista.length ? (["-"] as const) : []),
          { id: "gerenciar", rotulo: "Gerenciar marcadores…", icone: Tags, tecla: tGerenciar, fazer: feito(onGerenciar) },
        ],
        rodape: (
          <NovoMarcador
            onCriar={(nome) => {
              onFechar();
              aplicar(ids, [nome]);
            }}
          />
        ),
      },
      {
        id: "relevancia",
        rotulo: "Minha relevância",
        icone: Star,
        sub: [
          ...RELEVANCIA.map((r, n) => ({
            id: `r-${n}`,
            rotulo: `${n} · ${r}`,
            cor: `var(--rel-${n})`,
            estado: rel(n),
            fazer: feito(() => revisar.mutate({ ids, relevancia: n })),
          })),
          "-",
          { id: "r-sem", rotulo: "Sem relevância", estado: rel(null), fazer: feito(() => revisar.mutate({ ids, relevancia: null })) },
        ],
      },
      verificados === "todos"
        ? { id: "verificado", rotulo: "Tirar o verificado", icone: CircleCheck, fazer: feito(() => revisar.mutate({ ids, verificado: false })) }
        : { id: "verificado", rotulo: "Marcar como verificado", icone: CircleCheck, fazer: feito(() => revisar.mutate({ ids, verificado: true })) },
    );
  }
  entradas.push(
    "-",
    {
      id: "filtrar",
      rotulo: "Filtrar por",
      icone: Filter,
      dica: "Pelo valor deste item (o mesmo que Ctrl + clique direito na célula)",
      sub: filtrosDoItem(a, comFonte, nomeFonte).map((f) => ({
        id: `f-${f.coluna}`,
        rotulo: f.rotulo,
        fazer: feito(() => filtrarPelaCelula(f.coluna, a, set)),
      })),
    },
    {
      id: "copiar",
      rotulo: "Copiar",
      icone: Copy,
      sub: [
        { id: "c-num", rotulo: um ? "Número do item" : "Números dos itens", fazer: feito(() => copiar(ids.map((i) => `#${i}`).join(", "), ids.length)) },
        {
          id: "c-texto",
          rotulo: "Texto",
          desligada: !alvos.some((i) => textoDoItem(i)),
          fazer: feito(() => copiar(alvos.map(textoDoItem).filter(Boolean).join("\n\n"))),
        },
        {
          id: "c-linha",
          rotulo: um ? "Linha da tabela" : "Linhas da tabela",
          dica: "Nº, data, tipo, conversa, remetente e conteúdo, separados por tabulação: cola como tabela no Excel e no Word",
          fazer: feito(() => copiar(alvos.map(linhaDoItem).join("\n"))),
        },
        ...(um
          ? [
              "-" as const,
              { id: "c-caminho", rotulo: "Caminho do arquivo", desligada: !detalhe?.path, fazer: feito(() => copiar(detalhe!.path!)) },
              { id: "c-sha", rotulo: "SHA-256", desligada: !detalhe?.sha256, fazer: feito(() => copiar(detalhe!.sha256!)) },
            ]
          : []),
      ],
    },
    arquivos.length > 1 && um
      ? {
          id: "baixar",
          rotulo: "Baixar o original",
          icone: Download,
          sub: arquivos.map((f) => ({ id: `b-${f.id}`, rotulo: f.nome, fazer: feito(() => baixar(f.url, f.nome)) })),
        }
      : {
          id: "baixar",
          rotulo: "Baixar o original",
          icone: Download,
          desligada: !um || !arquivos.length,
          dica: !um ? "Um item por vez" : !arquivos.length ? "O item não tem arquivo localizado" : arquivos[0].nome,
          fazer: feito(() => baixar(arquivos[0].url, arquivos[0].nome)),
        },
  );
  if (podeEditar && !semBuscaDeRosto()) {
    const comRosto = anexosVisiveis(a).filter((n) => (n.tipo === "imagem" || n.tipo === "video") && n.tem_arquivo);
    entradas.push({
      id: "rostos",
      rotulo: "Encontrar rostos semelhantes…",
      icone: ScanFace,
      desligada: !um || !comRosto.length,
      dica: !um ? "Um item por vez" : !comRosto.length ? "O item não tem imagem nem vídeo" : "Filtra pelas mídias em que os rostos deste item aparecem",
      fazer: feito(() => abrirFiltroRosto({ anexos: comRosto })),
    });
  }
  if (podeEditar) entradas.push({ id: "processar", rotulo: "Processar…", icone: Cog, fazer: feito(() => onProcessar(ids)) });
  entradas.push("-", {
    id: "ver",
    rotulo: "Ver",
    icone: Eye,
    dica: `Relacionamentos do item #${a.id}`,
    sub: ABAS_REL.map((r) => ({ id: `v-${r.id}`, rotulo: r.rotulo, dica: r.dica, fazer: feito(() => onVer(r.id, a.id)) })),
  });

  const titulo = rel ? `Item #${a.id} · ${rel.rotulo}` : um ? `Item #${a.id}` : `${num(ids.length)} itens selecionados`;
  return <Menu x={alvo.x} y={alvo.y} titulo={titulo} entradas={entradas} onFechar={onFechar} />;
}

/** ``focar``: o menu abre com o cursor neste campo. */
export function NovoMarcador({ onCriar, focar }: { onCriar: (nome: string) => void; focar?: boolean }) {
  const [nome, setNome] = useState("");
  return (
    <form
      className="flex gap-1 border-t border-border px-1.5 pb-0.5 pt-1.5"
      onSubmit={(e) => {
        e.preventDefault();
        if (nome.trim()) onCriar(nome.trim());
      }}
    >
      <input
        className="input min-w-0 flex-1 py-0.5 text-xs"
        placeholder="Novo marcador"
        maxLength={60}
        value={nome}
        onChange={(e) => setNome(e.target.value)}
        aria-label="Novo marcador"
        data-foco-inicial={focar || undefined}
      />
      <button type="submit" className="btn btn-primary px-2 py-0.5 text-xs" disabled={!nome.trim()}>
        Pôr
      </button>
    </form>
  );
}

// ── Menu genérico de um nível de submenu ──

const opcoes = (lista: Element | null) => [...(lista?.querySelectorAll<HTMLButtonElement>(":scope > li > [role^='menuitem']:not(:disabled)") ?? [])];

export function Menu({
  x,
  y,
  titulo,
  entradas,
  onFechar,
  rodape,
}: {
  x: number;
  y: number;
  titulo: string;
  entradas: Entrada[];
  onFechar: () => void;
  /** Embaixo das opções (o campo de marcador novo). */
  rodape?: ReactNode;
}) {
  const caixa = useRef<HTMLDivElement>(null);
  const [aberto, setAberto] = useState<string | null>(null);
  // Submenu aberto pelo teclado: o foco vai para a primeira opção dele.
  const [focarSub, setFocarSub] = useState(false);
  const [pos, setPos] = useState({ left: x, top: y });

  useLayoutEffect(() => {
    const el = caixa.current;
    if (!el) return;
    const r = el.getBoundingClientRect();
    setPos({
      left: x + r.width > window.innerWidth - 4 ? Math.max(4, x - r.width) : x,
      top: y + r.height > window.innerHeight - 4 ? Math.max(4, window.innerHeight - r.height - 4) : y,
    });
  }, [x, y]);

  // Foco na primeira opção ao abrir; ao fechar, volta para onde estava (a galeria segue andando com as setas), a
  // não ser que a ação tenha posto o foco em outro lugar (ex.: o campo de uma janela que abriu).
  useEffect(() => {
    const antes = document.activeElement as HTMLElement | null;
    const inicial = caixa.current?.querySelector<HTMLElement>("[data-foco-inicial]");
    (inicial ?? opcoes(caixa.current?.querySelector("[role='menu']") ?? null)[0])?.focus();
    return () => {
      const agora = document.activeElement;
      if (!agora || agora === document.body || !agora.isConnected) antes?.focus?.();
    };
  }, []);
  // Enquanto aberto, só o Esc vale entre os atalhos (o foco fora do menu não dispara os da tabela por baixo).
  useAtalhos("menu", { "menu.fechar": onFechar });

  // Fecha ao clicar fora, ao rolar fora dele e ao mudar o tamanho da janela.
  useEffect(() => {
    const fora = (e: Event) => {
      if (!caixa.current?.contains(e.target as Node)) onFechar();
    };
    document.addEventListener("mousedown", fora);
    document.addEventListener("scroll", fora, true);
    window.addEventListener("resize", onFechar);
    window.addEventListener("blur", onFechar);
    return () => {
      document.removeEventListener("mousedown", fora);
      document.removeEventListener("scroll", fora, true);
      window.removeEventListener("resize", onFechar);
      window.removeEventListener("blur", onFechar);
    };
  }, [onFechar]);

  const teclado = (e: React.KeyboardEvent) => {
    e.stopPropagation(); // as teclas da tabela e dos marcadores não agem por baixo
    const alvo = e.target as HTMLElement;
    const lista = alvo.closest("[role='menu']");
    const noSub = !!lista?.parentElement?.closest("[role='menu']");
    const pai = () => lista?.parentElement?.querySelector<HTMLButtonElement>(":scope > [role='menuitem']");
    if (alvo.tagName === "INPUT") {
      if (e.key === "Escape") {
        e.preventDefault();
        if (!noSub) return onFechar();
        setAberto(null);
        pai()?.focus();
      }
      return;
    }
    const ops = opcoes(lista);
    const i = ops.indexOf(alvo as HTMLButtonElement);
    const ir = (k: number) => ops[(k + ops.length) % ops.length]?.focus();
    switch (e.key) {
      case "ArrowDown":
        ir(i + 1);
        break;
      case "ArrowUp":
        ir(i < 0 ? -1 : i - 1);
        break;
      case "Home":
        ir(0);
        break;
      case "End":
        ir(-1);
        break;
      case "ArrowRight":
        if (alvo.getAttribute("aria-haspopup")) {
          setAberto(alvo.dataset.id!);
          setFocarSub(true);
        }
        break;
      case "ArrowLeft":
      case "Escape":
        if (noSub) {
          setAberto(null);
          pai()?.focus();
        } else if (e.key === "Escape") onFechar();
        break;
      case "Tab":
        onFechar();
        return;
      default:
        return;
    }
    e.preventDefault();
  };

  return (
    <div
      ref={caixa}
      className={clsx(
        "k-popup fade-in fixed z-50 w-72 rounded-lg border border-border-strong bg-surface py-1 text-[0.8125rem] text-text shadow-xl",
        rodape && "max-h-[70vh] overflow-y-auto",
      )}
      style={pos}
      onKeyDown={teclado}
      onContextMenu={(e) => e.preventDefault()}
    >
      <div className="truncate px-3 pb-1 pt-0.5 text-xs font-medium text-faint">{titulo}</div>
      <Lista
        entradas={entradas}
        aberto={aberto}
        onAbrir={(id, teclado) => {
          setAberto(id);
          setFocarSub(teclado);
        }}
        focarSub={focarSub}
        rotulo={titulo}
        rodape={rodape}
      />
    </div>
  );
}

function Lista({
  entradas,
  aberto,
  onAbrir,
  focarSub,
  rotulo,
  rodape,
  sub,
}: {
  entradas: Entrada[];
  aberto?: string | null;
  onAbrir?: (id: string | null, teclado: boolean) => void;
  focarSub?: boolean;
  rotulo: string;
  rodape?: ReactNode;
  sub?: boolean;
}) {
  const ref = useRef<HTMLUListElement>(null);
  // Submenu fora da tela: abre para a esquerda e/ou sobe.
  const [ajuste, setAjuste] = useState<{ esquerda: boolean; subir: number }>({ esquerda: false, subir: 0 });
  useLayoutEffect(() => {
    if (!sub || !ref.current) return;
    const r = ref.current.getBoundingClientRect();
    setAjuste({ esquerda: r.right > window.innerWidth - 4, subir: Math.max(0, r.bottom - window.innerHeight + 4) });
  }, [sub]);
  useEffect(() => {
    if (sub && focarSub) opcoes(ref.current)[0]?.focus();
  }, [sub, focarSub]);
  return (
    <ul
      ref={ref}
      role="menu"
      aria-label={rotulo}
      className={clsx(
        sub && "fade-in absolute top-[-0.3rem] z-10 max-h-[60vh] w-64 overflow-y-auto rounded-lg border border-border-strong bg-surface py-1 shadow-xl",
        sub && (ajuste.esquerda ? "right-full mr-0.5" : "left-full ml-0.5"),
      )}
      style={sub && ajuste.subir ? { transform: `translateY(-${ajuste.subir}px)` } : undefined}
    >
      {entradas.map((en, k) =>
        en === "-" ? (
          <li key={`-${k}`} role="separator" className="my-1 border-t border-border" />
        ) : (
          <li key={en.id} className="relative">
            <button
              type="button"
              role={en.estado ? "menuitemcheckbox" : "menuitem"}
              aria-checked={en.estado ? (en.estado === "todos" ? true : en.estado === "alguns" ? "mixed" : false) : undefined}
              data-id={en.id}
              aria-haspopup={en.sub ? "menu" : undefined}
              aria-expanded={en.sub ? aberto === en.id : undefined}
              disabled={en.desligada}
              title={en.dica}
              onMouseEnter={(e) => {
                onAbrir?.(en.sub ? en.id : null, false);
                e.currentTarget.focus();
              }}
              onClick={() => (en.sub ? onAbrir?.(en.id, true) : en.fazer?.())}
              className={clsx(
                "flex w-full items-center gap-2 px-3 py-1 text-left outline-none",
                "focus:bg-accent-soft disabled:cursor-default disabled:opacity-45",
                en.sub && aberto === en.id && "bg-surface-2",
              )}
            >
              <span className="flex w-4 shrink-0 justify-center text-muted">
                {en.estado === "todos" ? (
                  <Check className="size-3.5 text-accent" />
                ) : en.estado === "alguns" ? (
                  <Minus className="size-3.5" />
                ) : en.icone && !en.cor ? (
                  <en.icone className="size-3.5" />
                ) : null}
              </span>
              {en.cor && <span className="size-3 shrink-0 rounded-[4px]" style={{ background: en.cor }} />}
              <span className="min-w-0 flex-1 truncate">{en.rotulo}</span>
              {en.tecla && <kbd className="shrink-0 text-[0.6875rem] text-faint">{en.tecla}</kbd>}
              {en.sub && <ChevronRight className="size-3.5 shrink-0 text-faint" />}
            </button>
            {en.sub && aberto === en.id && <Lista entradas={en.sub} focarSub={focarSub} rotulo={String(en.rotulo)} rodape={en.rodape} sub />}
          </li>
        ),
      )}
      {rodape && <li>{rodape}</li>}
    </ul>
  );
}
