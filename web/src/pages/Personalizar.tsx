import { baixar } from "@/lib/baixar";
import clsx from "clsx";
import { Check, Download, Globe, LayoutGrid, Lock, RotateCcw, Trash2, Upload } from "lucide-react";
import { useRef, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { EditorAtalhos, Teclas } from "@/components/Atalhos";
import { EditorColunasExplorador } from "@/components/Colunas";
import { BotaoOrdemPadrao, EditorMenu } from "@/components/EditorMenu";
import { useCaso } from "@/lib/caso";
import { lerCombinadoSalvo } from "@/lib/combinado";
import { lerSalvo } from "@/lib/filtros";
import { Cabecalho } from "@/components/Layout";
import { useMenu } from "@/lib/paginas";
import { temaEfetivo } from "@/lib/theme";
import EditorAbas from "@/pages/painel/EditorAbas";
import { Segmentado, useToast } from "@/components/ui";
import {
  APARELHO,
  CANTOS,
  CHAVES_ATALHOS,
  CHAVES_LISTAS,
  CHAVES_MENU,
  CHAVES_PAINEL,
  DENSIDADES,
  DESTAQUES,
  LAYOUTS,
  COLECOES_CONVERSAS,
  MODOS_BUSCA,
  ORDENS_CONVERSAS,
  TEMAS,
  TEXTOS,
  arquivoPreferencias,
  importarPreferencias,
  lerArquivoPreferencias,
  mudadas,
  ondeGrava,
  travada,
  useEstadoGravacao,
  usePreferencias,
  definir,
  valoresProprios,
  voltarPadrao,
  type Chave,
  type Destaque,
} from "@/lib/preferencias";

export const ROTULOS: Record<string, string> = {
  escuro: "Escuro",
  auto: "Automático",
  abertas: "Abertas",
  recolhidas: "Recolhidas",
  claro: "Claro",
  sistema: "Sistema",
  contraste: "Alto contraste",
  compacta: "Compacta",
  normal: "Normal",
  confortavel: "Confortável",
  retos: "Retos",
  suaves: "Suaves",
  redondos: "Redondos",
  classico: "Clássico",
  abas: "Abas",
  itens: "Mais itens",
  recentes: "Mais recentes",
  nome: "Pelo nome",
  hibrida: "Híbrida",
  exata: "Palavras",
  semantica: "Significado",
};

// Mesmas cores de index.css ([data-destaque]): a amostra mostra o tom do tema atual.
export const CORES: Record<Destaque, { nome: string; escuro: string; claro: string }> = {
  ciano: { nome: "Ciano", escuro: "#22d3ee", claro: "#0891b2" },
  azul: { nome: "Azul", escuro: "#60a5fa", claro: "#2563eb" },
  indigo: { nome: "Índigo", escuro: "#818cf8", claro: "#4f46e5" },
  violeta: { nome: "Violeta", escuro: "#a78bfa", claro: "#7c3aed" },
  rosa: { nome: "Rosa", escuro: "#f472b6", claro: "#db2777" },
  ambar: { nome: "Âmbar", escuro: "#fbbf24", claro: "#b45309" },
  verde: { nome: "Verde", escuro: "#34d399", claro: "#047857" },
};

const ONDE = {
  usuario: "Em todos os seus aparelhos",
  aparelho: APARELHO === "pc" ? "Só no computador" : "Só no celular",
};

function Linha({ chave, titulo, sub, children }: { chave: Chave; titulo: string; sub?: string; children: ReactNode }) {
  const preso = travada(chave);
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 border-t border-border py-3.5 first:border-t-0">
      <div className="min-w-0">
        <div className="text-sm font-medium">{titulo}</div>
        <div className="text-xs text-faint">
          {sub && <>{sub} · </>}
          {preso ? (
            <span className="inline-flex items-center gap-1 text-warn">
              <Lock className="size-3" /> definido pelo administrador
            </span>
          ) : (
            ONDE[ondeGrava(chave)]
          )}
        </div>
      </div>
      <div className={clsx(preso && "pointer-events-none opacity-50")}>{children}</div>
    </div>
  );
}

function Escolha<T extends string>({
  chave,
  valor,
  opcoes,
  rotulo,
  numero,
}: {
  chave: Chave;
  valor: T;
  opcoes: readonly T[];
  rotulo?: (v: T) => string;
  numero?: boolean;
}) {
  return (
    <Segmentado
      valor={valor}
      opcoes={opcoes.map((o) => ({ valor: o, rotulo: rotulo ? rotulo(o) : (ROTULOS[o] ?? o) }))}
      onChange={(v) => definir(chave, (numero ? Number(v) : v) as never)}
    />
  );
}

function Gravacao() {
  const estado = useEstadoGravacao();
  if (estado === "salvando") return <span className="text-xs text-faint">Salvando…</span>;
  if (estado === "erro") return <span className="text-xs text-warn">Sem conexão com o servidor: vale só neste navegador até salvar.</span>;
  return (
    <span className="inline-flex items-center gap-1 text-xs text-faint">
      <Check className="size-3.5" /> Salvo
    </span>
  );
}

/** Filtros combinados salvos, de todos os casos. */
function CombinadosSalvos() {
  const v = usePreferencias();
  const { casos } = useCaso();
  const lista = v["filtros.combinados"];
  const preso = travada("filtros.combinados");
  const salvos = lista.map(lerCombinadoSalvo).filter((x) => !!x);
  if (!salvos.length) return <div className="text-xs text-faint">Nenhum ainda.</div>;
  return (
    <ul className={clsx("grid grid-cols-[minmax(0,1fr)] gap-0.5", preso && "pointer-events-none opacity-50")}>
      {salvos.map((s) => (
        <li key={s.texto} className="flex items-center gap-2 rounded-lg px-1 py-1 hover:bg-surface-2">
          <span className="min-w-0 flex-1 truncate text-sm">{s.nome}</span>
          <span className="shrink-0 text-xs text-faint">{casos.find((c) => c.slug === s.caso)?.nome ?? s.caso}</span>
          <button
            type="button"
            className="rounded p-1 text-faint hover:text-danger"
            onClick={() =>
              definir(
                "filtros.combinados",
                lista.filter((x) => x !== s.texto),
              )
            }
            aria-label={`Apagar ${s.nome}`}
            title="Apagar"
          >
            <Trash2 className="size-3.5" />
          </button>
        </li>
      ))}
    </ul>
  );
}

/** Filtros salvos de todos os casos (na barra de filtros só aparecem os do caso aberto e os que valem em todos). */
function FiltrosSalvos() {
  const v = usePreferencias();
  const { casos } = useCaso();
  const lista = v["filtros.salvos"];
  const preso = travada("filtros.salvos");
  const salvos = lista.map(lerSalvo).filter((x) => !!x);
  if (!salvos.length)
    return (
      <div className="text-xs text-faint">Nenhum ainda. No Explorador, no Painel ou na Rede, monte os filtros e use o botão Salvos da barra de filtros.</div>
    );
  return (
    <ul className={clsx("grid grid-cols-[minmax(0,1fr)] gap-0.5", preso && "pointer-events-none opacity-50")}>
      {salvos.map((s) => (
        <li key={s.texto} className="flex items-center gap-2 rounded-lg px-1 py-1 hover:bg-surface-2">
          <span className="min-w-0 flex-1 truncate text-sm">{s.nome}</span>
          <span className="inline-flex shrink-0 items-center gap-1 text-xs text-faint">
            {s.caso ? (
              (casos.find((c) => c.slug === s.caso)?.nome ?? s.caso)
            ) : (
              <>
                <Globe className="size-3" /> todos os casos
              </>
            )}
          </span>
          <button
            type="button"
            className="rounded p-1 text-faint hover:text-danger"
            onClick={() =>
              definir(
                "filtros.salvos",
                lista.filter((x) => x !== s.texto),
              )
            }
            aria-label={`Apagar ${s.nome}`}
            title="Apagar"
          >
            <Trash2 className="size-3.5" />
          </button>
        </li>
      ))}
    </ul>
  );
}

/** Salva num arquivo o que você vê (para levar a outro login ou o admin usar como padrão da equipe) e traz de volta. */
function Arquivo() {
  const toast = useToast();
  const ref = useRef<HTMLInputElement>(null);
  const exportar = () => baixar(arquivoPreferencias(valoresProprios()), "kinsight-preferencias.json");
  const importar = async (f: File | undefined) => {
    if (!f) return;
    try {
      const n = importarPreferencias(lerArquivoPreferencias(await f.text()));
      toast(n ? `${n} preferência(s) importada(s).` : "Nada importado: as escolhas do arquivo estão travadas pelo administrador.");
    } catch (e) {
      toast(e instanceof Error ? e.message : String(e), "erro");
    }
  };
  return (
    <>
      <button type="button" className="btn" onClick={exportar} title="Salva num arquivo .json o que você vê agora">
        <Download className="size-4" /> Exportar
      </button>
      <button type="button" className="btn" onClick={() => ref.current?.click()} title="Aplica as preferências de um arquivo .json">
        <Upload className="size-4" /> Importar
      </button>
      <input
        ref={ref}
        type="file"
        accept=".json,application/json"
        className="hidden"
        onChange={(e) => {
          importar(e.target.files?.[0]);
          e.target.value = "";
        }}
      />
    </>
  );
}

export default function Personalizar() {
  const v = usePreferencias();
  const tom = temaEfetivo(v["aparencia.tema"]);
  const layout = v["navegacao.layout"];
  const { todas, inicio } = useMenu(layout);
  const travadaAlguma = CHAVES_MENU.some(travada);
  return (
    <div className="flex h-full flex-col">
      <Cabecalho titulo="Personalizar" sub="Muda só a exibição para você. Dados, provas, hashes e relatórios saem iguais para todos.">
        <Gravacao />
        <Arquivo />
        <button className="btn" disabled={!mudadas().length} onClick={() => voltarPadrao()}>
          <RotateCcw className="size-4" /> Voltar ao padrão
        </button>
      </Cabecalho>
      <div className="min-h-0 flex-1 overflow-y-auto p-6">
        <div className="mx-auto grid max-w-3xl gap-5">
          <section className="card px-5 py-2">
            <h2 className="label pb-1 pt-3">Aparência</h2>
            <Linha chave="aparencia.tema" titulo="Tema">
              <Escolha chave="aparencia.tema" valor={v["aparencia.tema"]} opcoes={TEMAS} />
            </Linha>
            <Linha chave="aparencia.destaque" titulo="Cor de destaque" sub="botões, seleção, abas e gráficos">
              <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Cor de destaque">
                {DESTAQUES.map((d) => (
                  <button
                    key={d}
                    type="button"
                    role="radio"
                    aria-checked={v["aparencia.destaque"] === d}
                    title={CORES[d].nome}
                    aria-label={CORES[d].nome}
                    onClick={() => definir("aparencia.destaque", d)}
                    className={clsx(
                      "grid size-7 place-items-center rounded-full ring-offset-2 ring-offset-surface transition",
                      v["aparencia.destaque"] === d ? "ring-2 ring-text" : "hover:ring-2 hover:ring-border-strong",
                    )}
                    style={{ background: CORES[d][tom] }}
                  >
                    {v["aparencia.destaque"] === d && <Check className="size-4 text-accent-ink" />}
                  </button>
                ))}
              </div>
            </Linha>
            <Linha chave="aparencia.texto" titulo="Tamanho do texto" sub="acompanha os espaços, como um zoom">
              <Escolha chave="aparencia.texto" valor={String(v["aparencia.texto"])} opcoes={TEXTOS.map(String)} rotulo={(t) => `${t}%`} numero />
            </Linha>
            <Linha chave="aparencia.densidade" titulo="Densidade" sub="espaço entre linhas, botões e cartões">
              <Escolha chave="aparencia.densidade" valor={v["aparencia.densidade"]} opcoes={DENSIDADES} />
            </Linha>
            <Linha chave="aparencia.cantos" titulo="Cantos">
              <Escolha chave="aparencia.cantos" valor={v["aparencia.cantos"]} opcoes={CANTOS} />
            </Linha>
          </section>

          <section className="card px-5 py-2" id="menu">
            <div className="flex items-center justify-between gap-3 pb-1 pt-3">
              <h2 className="label">Navegação</h2>
              <div className="flex flex-wrap justify-end gap-1">
                <BotaoOrdemPadrao />
                <button
                  type="button"
                  className="btn btn-ghost px-2 py-1 text-xs"
                  disabled={!mudadas().some((k) => CHAVES_MENU.includes(k))}
                  onClick={() => voltarPadrao(CHAVES_MENU)}
                >
                  <RotateCcw className="size-3.5" /> Menu padrão
                </button>
              </div>
            </div>
            <Linha chave="navegacao.layout" titulo="Layout" sub="Clássico: barra lateral com tudo; Abas: grupos no topo, menos informação na tela">
              <Escolha chave="navegacao.layout" valor={v["navegacao.layout"]} opcoes={LAYOUTS} />
            </Linha>
            <Linha chave="navegacao.inicio" titulo="Página inicial" sub="a que abre ao entrar e ao trocar de caso">
              <select
                className="input h-8 py-0 text-sm"
                value={inicio.id}
                onChange={(e) => definir("navegacao.inicio", e.target.value)}
                aria-label="Página inicial"
              >
                {todas
                  .filter((p) => !p.externo)
                  .map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.nome}
                    </option>
                  ))}
              </select>
            </Linha>
            <div className="border-t border-border py-3.5">
              <div className="text-sm font-medium">Itens do menu</div>
              <div className="mb-3 text-xs text-faint">
                Arraste (ou use as setas) para mudar a ordem dentro de cada {layout === "abas" ? "grupo" : "seção"}, ★ para favoritar e o olho para esconder.
                Página escondida continua abrindo por links e pelo endereço. Nome vazio usa o padrão. Vale em todos os seus aparelhos.
              </div>
              <div className={clsx(travadaAlguma && "pointer-events-none opacity-50")}>
                <EditorMenu layout={layout} />
              </div>
            </div>
          </section>

          <section className="card px-5 py-2" id="listas">
            <div className="flex items-center justify-between gap-3 pb-1 pt-3">
              <h2 className="label">Listas e filtros</h2>
              <button
                type="button"
                className="btn btn-ghost px-2 py-1 text-xs"
                disabled={!mudadas().some((k) => CHAVES_LISTAS.includes(k))}
                onClick={() => voltarPadrao(CHAVES_LISTAS)}
              >
                <RotateCcw className="size-3.5" /> Listas padrão
              </button>
            </div>
            <div className="border-t border-border py-3.5 first:border-t-0">
              <div className="text-sm font-medium">Explorador</div>
              <div className="mb-3 text-xs text-faint">
                Colunas, o que aparece junto do conteúdo e a ordenação com que a lista abre. Também pelo botão Colunas, no próprio Explorador. Vale em todos os
                seus aparelhos; no celular a ordem das colunas não se aplica.
              </div>
              <div className="max-w-sm">
                <EditorColunasExplorador />
              </div>
            </div>
            <Linha chave="listas.conversas.ordenacao" titulo="Lista de Conversas" sub="ordem em que as conversas aparecem">
              <Escolha chave="listas.conversas.ordenacao" valor={v["listas.conversas.ordenacao"]} opcoes={ORDENS_CONVERSAS} />
            </Linha>
            <Linha
              chave="listas.conversas.colecoes"
              titulo="Coleções do aparelho"
              sub="no topo da lista de Conversas; automático recolhe quando o caso tem mais de uma fonte"
            >
              <Escolha chave="listas.conversas.colecoes" valor={v["listas.conversas.colecoes"]} opcoes={COLECOES_CONVERSAS} />
            </Linha>
            <Linha
              chave="listas.busca.modo"
              titulo="Modo inicial da busca"
              sub="no Explorador e na Análise; Híbrida e Significado só nos casos com a busca por significado preparada (nos demais, Palavras)"
            >
              <Escolha chave="listas.busca.modo" valor={v["listas.busca.modo"]} opcoes={MODOS_BUSCA} />
            </Linha>
            <div className="border-t border-border py-3.5">
              <div className="text-sm font-medium">Filtros salvos</div>
              <div className="mb-3 text-xs text-faint">
                Os que usam conta, conversa, pessoa, fonte ou marcador ficam no caso em que foram salvos; os demais valem em todos. Vale em todos os seus
                aparelhos.
              </div>
              <FiltrosSalvos />
            </div>
            <div className="border-t border-border py-3.5">
              <div className="text-sm font-medium">Filtros combinados</div>
              <div className="mb-3 text-xs text-faint">Os salvos no botão Combinar da barra de filtros (E/OU/NÃO), cada um no caso em que foi salvo.</div>
              <CombinadosSalvos />
            </div>
          </section>

          <section className="card px-5 py-2" id="painel">
            <div className="flex items-center justify-between gap-3 pb-1 pt-3">
              <h2 className="label">Painel</h2>
              <button
                type="button"
                className="btn btn-ghost px-2 py-1 text-xs"
                disabled={!mudadas().some((k) => CHAVES_PAINEL.includes(k))}
                onClick={() => voltarPadrao(CHAVES_PAINEL)}
              >
                <RotateCcw className="size-3.5" /> Painel padrão
              </button>
            </div>
            <div className="border-t border-border py-3.5 first:border-t-0">
              <div className="text-sm font-medium">Abas</div>
              <div className="mb-3 text-xs text-faint">
                Ordem, as que aparecem e a que abre primeiro (casinha). Aba escondida continua abrindo por links. Vale em todos os seus aparelhos.
              </div>
              <div className="max-w-sm">
                <EditorAbas />
              </div>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 border-t border-border py-3.5">
              <div className="min-w-0">
                <div className="text-sm font-medium">Blocos</div>
                <div className="text-xs text-faint">Quais aparecem em cada aba, a ordem e a largura: no próprio Painel, pelo botão Organizar.</div>
              </div>
              <Link to="/?organizar=1" className="btn">
                <LayoutGrid className="size-4" /> Organizar o Painel
              </Link>
            </div>
          </section>

          {APARELHO === "pc" && (
            <section className="card px-5 py-2" id="atalhos">
              <div className="flex items-center justify-between gap-3 pb-1 pt-3">
                <h2 className="label">Atalhos de teclado</h2>
                <button
                  type="button"
                  className="btn btn-ghost px-2 py-1 text-xs"
                  disabled={!mudadas().some((k) => CHAVES_ATALHOS.includes(k))}
                  onClick={() => voltarPadrao(CHAVES_ATALHOS)}
                >
                  <RotateCcw className="size-3.5" /> Atalhos padrão
                </button>
              </div>
              <Linha
                chave="atalhos.simples"
                titulo="Atalhos de uma tecla só"
                sub="letras, números, / e sequências como g e; desligados, valem só Esc e os com Ctrl"
              >
                <Segmentado
                  valor={v["atalhos.simples"] ? "sim" : "nao"}
                  opcoes={[
                    { valor: "sim", rotulo: "Ligados" },
                    { valor: "nao", rotulo: "Desligados" },
                  ]}
                  onChange={(x) => definir("atalhos.simples", x === "sim")}
                />
              </Linha>
              <div className="border-t border-border py-3.5">
                <div className="text-sm font-medium">Teclas</div>
                <div className="mb-3 text-xs text-faint">
                  Clique em Trocar e aperte a tecla nova (duas seguidas formam uma sequência, como g e). Tecla já usada onde o atalho também vale é recusada.
                  Num campo de texto só valem os com Ctrl ou Alt. <Teclas id="global.ajuda" /> mostra todos em qualquer página. Vale em todos os seus aparelhos.
                </div>
                <div className={clsx(travada("atalhos.teclas") && "pointer-events-none opacity-50")}>
                  <EditorAtalhos />
                </div>
              </div>
            </section>
          )}

          <section className="card p-5">
            <h2 className="label mb-3">Prévia</h2>
            <div className="flex flex-wrap items-center gap-2">
              <button type="button" className="btn btn-primary">
                Botão principal
              </button>
              <button type="button" className="btn">
                Botão
              </button>
              <span className="chip">Áudio</span>
              <span className="chip border-accent/40 text-accent">Relevante</span>
              <input className="input w-48" placeholder="Buscar nas conversas" aria-label="Exemplo de campo" />
            </div>
            <p className="mt-3 text-sm text-muted">
              Texto de exemplo com um <mark>termo encontrado</mark> na busca, uma <span className="text-accent">ligação</span> e uma data{" "}
              <span className="font-mono text-xs">11/03/2026 14:32</span>.
            </p>
          </section>
        </div>
      </div>
    </div>
  );
}
