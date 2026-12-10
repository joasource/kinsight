import clsx from "clsx";
import { useQuery } from "@tanstack/react-query";
import { CornerUpLeft, ExternalLink } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { api, urlAnexo } from "@/api/client";
import type { Acesso, Anexo, AudioDetalhe, AudioItem, IdentificadoresDoItem, LoginGoogle, Momento } from "@/api/types";
import AudioDrawer from "@/components/AudioDrawer";
import { ehAudio, ItemDrawer, nomeTipo } from "@/components/ItemConversa";
import { Carregando, RelBadge, Segmentado, Vazio } from "@/components/ui";
import { distancia, MINUTOS_MOMENTO } from "@/lib/analise";
import { ROTULO_TIPO } from "@/lib/identificadores";
import { dataHora, nomeConversa, num, tamanho } from "@/lib/format";
import { Conteudo, remetenteDe } from "./Tabela";
import { PainelMetadados } from "./Metadados";
import { PainelIa } from "./PainelIa";
import { PainelTexto, Trecho, type Ocorrencia } from "./Texto";

// Visualizador e relacionamentos do item destacado. Os dois usam o mesmo detalhe (["audio", id]) que as gavetas,
// então abrir um item faz uma consulta só.

export function useDetalhe(id: number | null) {
  return useQuery({ queryKey: ["audio", id], queryFn: () => api.get<AudioDetalhe>(`/audios/${id}`), enabled: id != null });
}

export type AbaVer = "previa" | "texto" | "metadados" | "ia";

/** O item em quatro abas: a gaveta de sempre (Pré-visualização), o texto inteiro, os metadados e a IA.
 * ``lateral`` = aberto por um relacionamento. */
export function Visualizador({
  id,
  aba,
  lateral,
  termos,
  ocorrencia,
  nomeFonte,
  onOcorrencia,
  onFiltrarIdentificador,
  onFechar,
  onVoltar,
  onSelect,
  onPrev,
  onNext,
}: {
  id: number | null;
  aba: AbaVer;
  lateral: boolean;
  termos: string[];
  ocorrencia: number;
  nomeFonte: (id: number) => string;
  onOcorrencia: (n: number) => void;
  /** Clique num identificador sublinhado na aba Texto: filtra a tabela (tipo:valor). */
  onFiltrarIdentificador?: (filtro: string) => void;
  onFechar: () => void;
  onVoltar: () => void;
  onSelect: (id: number) => void;
  onPrev?: () => void;
  onNext?: () => void;
}) {
  const q = useDetalhe(id);
  // A mesma consulta da aba "Mesmo identificador" (mesma chave): abrir as duas faz uma só.
  const ids = useQuery({
    queryKey: ["identificadores", "item", id],
    queryFn: () => api.get<IdentificadoresDoItem>(`/identificadores/item/${id}`),
    enabled: id != null && aba === "texto",
    staleTime: 60_000,
  }).data;
  if (id == null) return <Vazio titulo="Nenhum item destacado">Clique numa linha da tabela ou use ↓ para começar.</Vazio>;
  if (!q.data) return <Carregando />;
  const d = q.data;
  return (
    <div className="absolute inset-0 flex flex-col">
      {lateral && (
        <div className="flex shrink-0 items-center gap-2 bg-accent-soft px-3 py-1.5 text-xs text-accent">
          Aberto a partir de um relacionamento (item #{id}). A seleção da tabela não mudou.
          <button className="ml-auto flex items-center gap-1 underline" onClick={onVoltar}>
            <CornerUpLeft className="size-3.5" /> Voltar ao destacado
          </button>
        </div>
      )}
      {aba === "previa" ? (
        <div className="flex min-h-0 flex-1">
          {ehAudio(d) ? (
            <AudioDrawer key={id} id={id} embutido termos={termos} onClose={onFechar} onSelect={onSelect} onPrev={onPrev} onNext={onNext} />
          ) : (
            <ItemDrawer key={id} id={id} embutido comLinkConversa remetente={remetenteDe} onClose={onFechar} onPrev={onPrev} onNext={onNext} />
          )}
        </div>
      ) : aba === "texto" ? (
        <div className="relative min-h-0 flex-1">
          <PainelTexto
            detalhe={d}
            termos={termos}
            atual={ocorrencia}
            onAtual={onOcorrencia}
            identificadores={ids?.identificadores}
            onIdentificador={onFiltrarIdentificador}
          />
        </div>
      ) : aba === "metadados" ? (
        <div className="relative min-h-0 flex-1">
          <PainelMetadados detalhe={d} nomeFonte={nomeFonte} />
        </div>
      ) : (
        <div className="min-h-0 flex-1 overflow-auto">
          <PainelIa detalhe={d} />
        </div>
      )}
    </div>
  );
}

export type AbaRel = "contexto" | "momento" | "ocorrencias" | "duplicatas" | "anexos" | "respostas" | "fontes" | "identificadores" | "parecidos";
export type Parecido = { indice: boolean; mensagem?: string | null; itens: AudioItem[] };

export const ABAS_REL: { id: AbaRel; rotulo: string; dica: string }[] = [
  { id: "contexto", rotulo: "Contexto", dica: "Itens antes e depois na mesma conversa" },
  {
    id: "momento",
    rotulo: "No mesmo momento",
    dica: "Tudo o que aconteceu em volta deste horário em todas as conversas e aparelhos do caso: mensagens, ligações, mídias e apagados",
  },
  { id: "ocorrencias", rotulo: "Ocorrências", dica: "Onde os termos da busca aparecem no texto do item; clique leva à aba Texto" },
  { id: "duplicatas", rotulo: "Duplicatas", dica: "O mesmo arquivo (SHA-256) em outros lugares do caso: espelho entre aparelhos ou encaminhamento" },
  { id: "anexos", rotulo: "Anexos", dica: "Arquivos e links da mensagem" },
  { id: "respostas", rotulo: "Respostas", dica: "A mensagem que este item responde e as que respondem a ele" },
  { id: "fontes", rotulo: "Outras fontes", dica: "A mesma mensagem registrada por outro aparelho do caso" },
  {
    id: "identificadores",
    rotulo: "Mesmo identificador",
    dica: "Outros itens que citam o mesmo telefone, CPF/CNPJ, chave PIX, placa, e-mail, link… deste item, em qualquer conversa ou aparelho",
  },
  { id: "parecidos", rotulo: "Parecidos", dica: "Conteúdo de sentido próximo (busca por significado), em qualquer conversa" },
];

type Rel = { item: AudioItem; marca?: string };

export type OpcoesMomento = {
  dados: Momento | undefined;
  minutos: number;
  aproximados: boolean;
  onMinutos: (n: number) => void;
  onAproximados: (v: boolean) => void;
  /** Põe um marcador em todos os itens da lista (ausente sem permissão de escrita). */
  onMarcar?: (nome: string, ids: number[]) => void;
};

/** Acessos às contas Google no intervalo: à parte dos itens (não são mensagens nem entram nas contagens). */
function AcessosNoMomento({ lista, total }: { lista: Acesso[]; total: number }) {
  return (
    <div className="border-t border-border px-2 py-2 text-xs">
      <div className="mb-1 font-medium">
        Acessos às contas Google ({num(total)}
        {total > lista.length ? `; os primeiros ${num(lista.length)}` : ""})
      </div>
      {lista.map((a) => (
        <div key={a.id} className="flex flex-wrap gap-x-3 border-b border-border/50 py-1">
          <span className="tabular-nums">{dataHora(a.ts_local)}</span>
          <span className={a.tipo === "falha" ? "text-danger" : ""}>{a.tipo_original ?? a.tipo}</span>
          <span className="font-mono break-all">{a.ip}</span>
          <span className="text-muted">{[a.conta, a.aparelho, a.agente].filter(Boolean).join(" · ")}</span>
        </div>
      ))}
    </div>
  );
}

/** Últimos acessos que o cadastro da conta Google informa (só o instante, sem IP nem aparelho): à parte dos acessos. */
function LoginsNoMomento({ lista }: { lista: LoginGoogle[] }) {
  return (
    <div className="border-t border-border px-2 py-2 text-xs" data-testid="logins-google">
      <div className="mb-1 font-medium" title="O retorno de dados cadastrais traz só a data e a hora dos últimos acessos: sem IP nem aparelho">
        Acessos às contas Google informados no cadastro ({num(lista.length)})
      </div>
      {lista.map((a) => (
        <div key={`${a.fonte_id}-${a.ts_utc}`} className="flex flex-wrap gap-x-3 border-b border-border/50 py-1">
          <span className="tabular-nums">{dataHora(a.ts_local)}</span>
          <span>acesso à conta</span>
          <span className="text-muted">{a.conta} · sem IP</span>
        </div>
      ))}
    </div>
  );
}

/** Nome sugerido para o marcador do intervalo: "momento 12/03/2024 14h02". */
export function nomeDoMomento(local: string | null | undefined): string {
  const m = /^(\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2})/.exec(local ?? "");
  return m ? `momento ${m[3]}/${m[2]}/${m[1]} ${m[4]}h${m[5]}` : "momento";
}

function MarcarMomento({ sugestao, ids, onMarcar }: { sugestao: string; ids: number[]; onMarcar: (nome: string, ids: number[]) => void }) {
  const [nome, setNome] = useState<string | null>(null);
  if (nome == null)
    return (
      <button
        type="button"
        className="ml-auto rounded-md border border-border px-2 py-0.5 text-muted hover:text-text"
        title="Põe um marcador em todos os itens do intervalo (o relatório e o leitor saem por marcador)"
        onClick={() => setNome(sugestao)}
      >
        Marcar o intervalo…
      </button>
    );
  const enviar = () => {
    if (nome.trim()) onMarcar(nome.trim(), ids);
    setNome(null);
  };
  return (
    <form
      className="ml-auto flex items-center gap-1"
      onSubmit={(e) => {
        e.preventDefault();
        enviar();
      }}
    >
      <input
        autoFocus
        value={nome}
        maxLength={60}
        onChange={(e) => setNome(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            e.stopPropagation();
            setNome(null);
          }
        }}
        aria-label="Nome do marcador"
        className="w-52 rounded-md border border-border bg-surface-2 px-1.5 py-0.5"
      />
      <button type="submit" className="rounded-md bg-accent px-2 py-0.5 font-medium text-accent-ink">
        Pôr em {num(ids.length)}
      </button>
    </form>
  );
}

/** Itens ligados ao destacado, por aba (as que são listas de itens). */
export function relacionados(
  d: AudioDetalhe | undefined,
  parecidos?: AudioItem[],
  identificados?: IdentificadoresDoItem,
): Record<"contexto" | "duplicatas" | "respostas" | "fontes" | "identificadores" | "parecidos", Rel[]> {
  if (!d) return { contexto: [], duplicatas: [], respostas: [], fontes: [], identificadores: [], parecidos: [] };
  return {
    identificadores: (identificados?.itens ?? []).map(({ marca, ...item }) => ({ item, marca })),
    contexto: [...d.contexto_antes, d, ...d.contexto_depois].map((item) => ({ item })),
    duplicatas: d.ocorrencias.map((item) => ({ item, marca: nomeConversa(item) })),
    respostas: [
      ...(d.resposta_a ? [{ item: d.resposta_a, marca: "este item responde a ela" }] : []),
      ...d.respondido_por.map((item) => ({ item, marca: "responde a este item" })),
    ],
    fontes: d.outras_fontes.map((item) => ({ item, marca: item.duplicata_de == null ? "registro principal" : "cópia" })),
    parecidos: (parecidos ?? []).map((item) => ({
      item,
      marca: item.busca?.similaridade != null ? `semelhança ${Math.round(item.busca.similaridade * 100)}` : undefined,
    })),
  };
}

const VAZIO: Record<AbaRel, [string, string]> = {
  contexto: ["Sem contexto", "Não há itens próximos nesta conversa."],
  momento: ["Nada em volta", "Nenhum outro item do caso neste intervalo."],
  ocorrencias: ["Sem ocorrências", "Os termos da busca não aparecem no texto deste item."],
  duplicatas: ["Sem duplicatas", "Este arquivo não aparece em outro lugar do caso."],
  anexos: ["Sem anexos", "Esta mensagem não tem arquivos nem links."],
  respostas: ["Sem respostas", "Este item não responde a outro e ninguém respondeu a ele."],
  fontes: ["Só nesta fonte", "Nenhum outro aparelho do caso registrou esta mensagem."],
  identificadores: ["Nenhum outro item", "Nenhum outro item do caso cita os identificadores deste."],
  parecidos: ["Nada parecido", "Nenhum item de sentido próximo (ou este item não entrou no índice da busca por significado)."],
};

export function Relacionamentos({
  detalhe,
  aba,
  vendo,
  termos,
  ocorrencias,
  ocorrenciaAtual,
  parecidos,
  momento,
  identificados,
  onFiltrarIdentificador,
  nomeFonte,
  onAbrir,
  onOcorrencia,
  onAnexo,
  onMenu,
  onMenuAnexo,
  onMenuOcorrencia,
}: {
  detalhe: AudioDetalhe | undefined;
  aba: AbaRel;
  vendo: number | null;
  termos: string[];
  ocorrencias: Ocorrencia[];
  ocorrenciaAtual: number;
  parecidos: Parecido | undefined;
  /** Aba "No mesmo momento": a resposta e o intervalo escolhido. */
  momento?: OpcoesMomento;
  /** Aba "Mesmo identificador": os identificadores do item e os outros itens que citam algum deles. */
  identificados?: IdentificadoresDoItem;
  /** Filtra a tabela pelos itens que citam o identificador (tipo:valor). */
  onFiltrarIdentificador?: (filtro: string) => void;
  nomeFonte: (id: number) => string;
  onAbrir: (id: number) => void;
  onOcorrencia: (n: number) => void;
  onAnexo: () => void;
  /** Clique direito numa linha de item (Contexto, Duplicatas, Respostas, Outras fontes, Parecidos), com a lista da aba. */
  onMenu: (e: React.MouseEvent, item: AudioItem, lista: AudioItem[]) => void;
  onMenuAnexo: (e: React.MouseEvent, anexo: Anexo, k: number) => void;
  onMenuOcorrencia: (e: React.MouseEvent, o: Ocorrencia) => void;
}) {
  // Linha do cursor do teclado (volta ao começo quando o destacado muda).
  const [cursor, setCursor] = useState(-1);
  const [foco, setFoco] = useState(false);
  useEffect(() => setCursor(-1), [detalhe?.id]);
  if (!detalhe) return <Vazio titulo="Nada destacado">Destaque um item para ver o que se liga a ele.</Vazio>;
  const teclado = { aba, cursor, setCursor, foco, setFoco };
  /** Contorno da linha do cursor, só com a lista em foco. */
  const noCursor = (k: number) => foco && k === cursor && "outline outline-1 -outline-offset-1 outline-accent";
  // Shift + clique direito deixa o menu do navegador.
  const direito =
    <T,>(f: (e: React.MouseEvent, v: T) => void, v: T) =>
    (e: React.MouseEvent) => {
      if (e.shiftKey) return;
      e.preventDefault();
      f(e, v);
    };
  const vazio = (titulo = VAZIO[aba][0], texto = VAZIO[aba][1]) => <Vazio titulo={titulo}>{texto}</Vazio>;

  if (aba === "ocorrencias") {
    if (!termos.length) return vazio("Sem busca", "Busque por palavras na barra de cima para ver onde aparecem no item.");
    if (!ocorrencias.length) return vazio();
    return (
      <Navegavel {...teclado} n={ocorrencias.length} onAtivar={(k) => onOcorrencia(ocorrencias[k].n)} onMenu={(k, e) => onMenuOcorrencia(e, ocorrencias[k])}>
        <tbody>
          {ocorrencias.map((o, k) => (
            <tr
              key={o.n}
              data-k={k}
              onClick={() => {
                setCursor(k);
                onOcorrencia(o.n);
              }}
              onContextMenu={direito(onMenuOcorrencia, o)}
              className={clsx("cursor-default border-b border-border/50", o.n === ocorrenciaAtual ? "bg-surface-3" : "hover:bg-surface-2/70", noCursor(k))}
              title="Mostrar na aba Texto"
            >
              <td className="w-8 px-2 py-1 text-right text-xs text-faint tabular-nums">{o.n + 1}</td>
              <td className="w-36 truncate px-2 text-xs text-muted">{o.secao.titulo}</td>
              <td className="truncate px-2">
                <Trecho o={o} />
              </td>
            </tr>
          ))}
        </tbody>
      </Navegavel>
    );
  }

  if (aba === "anexos") {
    const anexos = detalhe.anexos ?? [];
    if (!anexos.length) return vazio();
    return (
      <Navegavel {...teclado} n={anexos.length} onAtivar={onAnexo} onMenu={(k, e) => onMenuAnexo(e, anexos[k], k)}>
        <tbody>
          {anexos.map((n, k) => {
            const lidos = (n.extracoes ?? []).filter((e) => e.em_uso && e.texto?.trim()).length;
            return (
              <tr
                key={n.id}
                data-k={k}
                onClick={() => {
                  setCursor(k);
                  onAnexo();
                }}
                onContextMenu={direito((e, a: Anexo) => onMenuAnexo(e, a, k), n)}
                className={clsx("cursor-default border-b border-border/50 hover:bg-surface-2/70", noCursor(k))}
                title="Ver na pré-visualização"
              >
                <td className="w-8 px-2 py-1 text-right text-xs text-faint tabular-nums">{k + 1}</td>
                <td className="w-20 truncate px-2 text-muted">{n.tipo}</td>
                <td className="truncate px-2">{n.nome || n.url || <i className="text-faint">sem nome</i>}</td>
                <td className="w-20 truncate px-2 text-xs text-muted">{n.tamanho != null ? tamanho(n.tamanho) : ""}</td>
                <td className="w-28 truncate px-2 text-xs text-muted">
                  {n.tipo === "link" ? (
                    ""
                  ) : !n.tem_arquivo ? (
                    "não localizado"
                  ) : n.hash_ok === 0 ? (
                    <span className="text-danger">hash DIVERGE</span>
                  ) : lidos ? (
                    "com texto lido"
                  ) : (
                    "localizado"
                  )}
                </td>
                <td className="w-8 px-2" onClick={(e) => e.stopPropagation()}>
                  {n.tem_arquivo && (
                    <a href={urlAnexo(n.id)} target="_blank" rel="noreferrer" className="text-faint hover:text-accent" title="Abrir o arquivo numa aba nova">
                      <ExternalLink className="size-3.5" />
                    </a>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </Navegavel>
    );
  }

  if (aba === "momento") {
    if (!momento) return vazio();
    const m = momento.dados;
    const centro = m?.itens.find((x) => x.id === m.centro_id);
    const lista = m?.centro_id === detalhe.id ? m.itens : [];
    return (
      <div className="flex min-h-full flex-col">
        <div className="sticky top-0 z-10 flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-border bg-surface px-2 py-1.5 text-xs">
          <Segmentado
            valor={String(momento.minutos)}
            opcoes={MINUTOS_MOMENTO.map((n) => ({ valor: String(n), rotulo: `±${n} min` }))}
            onChange={(v) => momento.onMinutos(Number(v))}
          />
          <label
            className="flex items-center gap-1.5 text-muted"
            title="Itens cuja data é a do arquivo (backup do IPED, arquivos do aparelho), não a da mensagem"
          >
            <input type="checkbox" checked={momento.aproximados} onChange={(e) => momento.onAproximados(e.target.checked)} />
            Horário aproximado
          </label>
          {m && m.centro_id === detalhe.id && m.centro_ts != null && (
            <span className="text-muted">
              {num(m.resumo.itens - 1)} em volta · {num(m.resumo.fontes)} {m.resumo.fontes === 1 ? "fonte" : "fontes"} · {num(m.resumo.conversas)}{" "}
              {m.resumo.conversas === 1 ? "conversa" : "conversas"}
              {m.resumo.ligacoes > 0 && ` · ${num(m.resumo.ligacoes)} ${m.resumo.ligacoes === 1 ? "ligação" : "ligações"}`}
              {m.resumo.apagados > 0 && ` · ${num(m.resumo.apagados)} ${m.resumo.apagados === 1 ? "apagado" : "apagados"}`}
              {m.de_local && m.ate_local && ` · de ${dataHora(m.de_local)} a ${dataHora(m.ate_local)}`}
              {m.cortado && ` · os ${num(m.itens.length)} mais próximos de ${num(m.total)}`}
            </span>
          )}
          {momento.onMarcar && m && m.centro_id === detalhe.id && lista.length > 1 && (
            <MarcarMomento key={m.centro_id} sugestao={nomeDoMomento(m.centro_local)} ids={lista.map((x) => x.id)} onMarcar={momento.onMarcar} />
          )}
        </div>
        {m?.centro_aproximado && (
          <p className="border-b border-border bg-warn/10 px-2 py-1 text-xs text-warn">
            O horário deste item é o do arquivo, não o da mensagem: o que está em volta pode não ter acontecido junto.
          </p>
        )}
        {!m || m.centro_id !== detalhe.id ? (
          <Carregando />
        ) : m.centro_ts == null ? (
          vazio("Item sem horário", "Sem a data e hora da mensagem, não há como saber o que aconteceu em volta.")
        ) : lista.length <= 1 ? (
          !m.total_acessos && !m.logins_google?.length && vazio()
        ) : (
          <Navegavel {...teclado} n={lista.length} onAtivar={(k) => onAbrir(lista[k].id)} onMenu={(k, e) => onMenu(e, lista[k], lista)}>
            <tbody>
              {lista.map((o, k) => {
                const outra = centro != null && o.conversa_id !== centro.conversa_id;
                return (
                  <tr
                    key={o.id}
                    data-k={k}
                    onClick={() => {
                      setCursor(k);
                      onAbrir(o.id);
                    }}
                    onContextMenu={direito((e, a: AudioItem) => onMenu(e, a, lista), o)}
                    className={clsx(
                      "cursor-default border-b border-border/50",
                      o.id === detalhe.id ? "bg-accent-soft font-medium" : o.id === vendo ? "bg-surface-3" : "hover:bg-surface-2/70",
                      !outra && o.id !== detalhe.id && "text-muted",
                      noCursor(k),
                    )}
                    title={o.id === detalhe.id ? "Item destacado" : outra ? "Em outra conversa" : "Na mesma conversa do item destacado"}
                  >
                    <td className="w-8 px-2 py-1 text-right text-xs text-faint tabular-nums">{k + 1}</td>
                    <td className="w-16 truncate px-2 text-right text-xs tabular-nums">{o.id === detalhe.id ? "●" : distancia(o.delta)}</td>
                    <td data-col="data" className="w-36 truncate px-2 tabular-nums">
                      {o.horario_aproximado && (
                        <span className="text-warn" title="Horário do arquivo, não da mensagem">
                          ≈{" "}
                        </span>
                      )}
                      {dataHora(o.ts_local)}
                    </td>
                    <td data-col="fonte" className="w-32 truncate px-2 text-xs">
                      {nomeFonte(o.fonte_id)}
                    </td>
                    <td data-col="conversa" className="w-40 truncate px-2 text-xs">
                      {nomeConversa(o)}
                    </td>
                    <td data-col="tipo" className="w-20 truncate px-2 text-muted">
                      {nomeTipo(o.item_tipo ?? "outro", 1)}
                      {o.deleted && <span className="ml-1 text-danger">apagado</span>}
                    </td>
                    <td data-col="remetente" className="w-32 truncate px-2">
                      {remetenteDe(o)}
                    </td>
                    <td className="truncate px-2">
                      <Conteudo a={o} termos={termos} />
                    </td>
                    <td data-col="minha" className="w-10 px-2">
                      <RelBadge n={o.relevancia} compacto />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </Navegavel>
        )}
        {m && m.centro_id === detalhe.id && m.total_acessos > 0 && <AcessosNoMomento lista={m.acessos} total={m.total_acessos} />}
        {m && m.centro_id === detalhe.id && !!m.logins_google?.length && <LoginsNoMomento lista={m.logins_google} />}
      </div>
    );
  }

  if (aba === "parecidos") {
    if (!parecidos) return <Carregando />;
    if (!parecidos.indice) return vazio("Busca por significado não preparada", parecidos.mensagem ?? "Prepare-a pelo Explorador.");
  }
  let cabecalho: ReactNode = null;
  if (aba === "identificadores") {
    if (!identificados || identificados.identificadores === undefined) return <Carregando />;
    if (!identificados.identificadores.length)
      return identificados.lido
        ? vazio("Sem identificadores", "O texto deste item não cita telefone, CPF/CNPJ, chave PIX, placa, e-mail, link, rastreio nem IMEI.")
        : vazio("Ainda não lido", "Os identificadores deste item ainda não foram lidos: veja a página Identificadores citados.");
    const vistos = new Set<string>();
    const unicos = identificados.identificadores.filter((x) => {
      const k = `${x.tipo}:${x.valor_norm}`;
      return !vistos.has(k) && vistos.add(k);
    });
    cabecalho = (
      <div className="sticky top-0 z-10 flex flex-wrap gap-1 border-b border-border bg-surface px-2 py-1.5 text-xs">
        {unicos.map((x) => (
          <button
            type="button"
            key={`${x.tipo}:${x.valor_norm}`}
            className={clsx("chip", x.fontes > 1 && "border-warn/60", x.decisao === "descartado" && "opacity-55")}
            onClick={() => onFiltrarIdentificador?.(`${x.tipo}:${x.valor_norm}`)}
            title={`Filtrar a tabela pelos itens que citam ${x.exibir}${x.ligacoes.length ? ` · ligado a: ${x.ligacoes.map((l) => l.rotulo).join("; ")}` : ""}`}
          >
            <span className="text-muted">{ROTULO_TIPO[x.tipo] ?? x.tipo}</span> {x.exibir}
            <span className="text-muted tabular-nums">
              · {num(x.itens)} {x.itens === 1 ? "item" : "itens"}
              {x.fontes > 1 && ` · ${num(x.fontes)} aparelhos`}
            </span>
          </button>
        ))}
        {identificados.cortado && <span className="text-muted">mostrando os 100 primeiros itens</span>}
      </div>
    );
  }
  const lista = relacionados(detalhe, parecidos?.itens, identificados)[aba];
  if (!lista.length)
    return cabecalho ? (
      <div>
        {cabecalho}
        {vazio()}
      </div>
    ) : (
      vazio()
    );
  const comMarca = aba !== "contexto";
  const comFonte = aba === "fontes" || aba === "identificadores";
  const itens = lista.map((r) => r.item);
  const tabela = (
    <Navegavel {...teclado} n={lista.length} onAtivar={(k) => onAbrir(itens[k].id)} onMenu={(k, e) => onMenu(e, itens[k], itens)}>
      <tbody>
        {lista.map(({ item: o, marca }, k) => (
          <tr
            key={o.id}
            data-k={k}
            onClick={() => {
              setCursor(k);
              onAbrir(o.id);
            }}
            onContextMenu={direito((e, a: AudioItem) => onMenu(e, a, itens), o)}
            className={clsx(
              "cursor-default border-b border-border/50",
              o.id === detalhe.id ? "bg-accent-soft font-medium" : o.id === vendo ? "bg-surface-3" : "hover:bg-surface-2/70",
              noCursor(k),
            )}
            title={
              o.id === detalhe.id
                ? "Item destacado"
                : "Abrir no visualizador sem mudar a seleção da tabela · clique direito abre o menu · Ctrl + clique direito filtra pela célula"
            }
          >
            <td className="w-8 px-2 py-1 text-right text-xs text-faint tabular-nums">{k + 1}</td>
            <td data-col="data" className="w-36 truncate px-2 tabular-nums">
              {dataHora(o.ts_local)}
            </td>
            <td data-col="tipo" className="w-20 truncate px-2 text-muted">
              {nomeTipo(o.item_tipo ?? "outro", 1)}
            </td>
            <td data-col="remetente" className="w-32 truncate px-2">
              {remetenteDe(o)}
            </td>
            <td className="truncate px-2">
              <Conteudo a={o} termos={termos} />
            </td>
            {comFonte && (
              <td data-col="fonte" className="w-36 truncate px-2 text-xs">
                {nomeFonte(o.fonte_id)}
              </td>
            )}
            {comMarca && marca && <td className="w-40 truncate px-2 text-xs text-muted">{marca}</td>}
            <td data-col="minha" className="w-10 px-2">
              <RelBadge n={o.relevancia} compacto />
            </td>
          </tr>
        ))}
      </tbody>
    </Navegavel>
  );
  return cabecalho ? (
    <div>
      {cabecalho}
      {tabela}
    </div>
  ) : (
    tabela
  );
}

/** Tabela de um painel de relacionamentos com teclado: ganha o foco ao clicar (ou pela tecla do atalho
 * analise.relacionamentos); ↑ ↓ (ou j k), Home e End andam pelas linhas; Enter faz o mesmo que o clique; Shift+F10
 * ou a tecla Menu abrem o menu da linha; Esc devolve as teclas à tabela. */
function Navegavel({
  aba,
  n,
  cursor,
  setCursor,
  foco,
  setFoco,
  onAtivar,
  onMenu,
  children,
}: {
  aba: AbaRel;
  n: number;
  cursor: number;
  setCursor: (k: number) => void;
  foco: boolean;
  setFoco: (f: boolean) => void;
  onAtivar: (k: number) => void;
  /** Menu da linha, aberto embaixo dela (o evento imita um clique direito ali). */
  onMenu: (k: number, e: React.MouseEvent) => void;
  children: ReactNode;
}) {
  const caixa = useRef<HTMLTableElement>(null);
  const menuPeloTeclado = useRef(0);
  const linha = (k: number) => caixa.current?.querySelector<HTMLElement>(`[data-k="${k}"]`) ?? null;
  useEffect(() => {
    if (foco && cursor >= 0) linha(cursor)?.scrollIntoView?.({ block: "nearest" });
  }, [foco, cursor]);
  const teclado = (e: React.KeyboardEvent) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const atual = Math.min(Math.max(cursor, 0), n - 1);
    const ir = (k: number) => setCursor(Math.min(Math.max(k, 0), n - 1));
    const k = e.key.toLowerCase();
    if (k === "arrowdown" || (k === "j" && !e.shiftKey)) ir(cursor < 0 ? 0 : cursor + 1);
    else if (k === "arrowup" || (k === "k" && !e.shiftKey)) ir(cursor < 0 ? 0 : cursor - 1);
    else if (k === "home") ir(0);
    else if (k === "end") ir(n - 1);
    else if (k === "enter" && cursor >= 0) onAtivar(atual);
    else if ((k === "f10" && e.shiftKey) || k === "contextmenu") {
      const el = linha(atual);
      if (!el) return;
      setCursor(atual);
      menuPeloTeclado.current = Date.now();
      const r = el.getBoundingClientRect();
      // o menu só usa a posição, o alvo e as teclas de um clique direito
      onMenu(atual, { clientX: r.left + 48, clientY: r.bottom, target: el, ctrlKey: false, metaKey: false, shiftKey: false } as unknown as React.MouseEvent);
    } else if (k === "escape") caixa.current?.blur();
    else return;
    // a tecla é desta lista: os atalhos da página (↓ da tabela, Enter que abre a mídia, Esc da gaveta) não agem
    e.preventDefault();
    e.stopPropagation();
  };
  return (
    <table
      ref={caixa}
      data-rel={aba}
      tabIndex={0}
      onKeyDown={teclado}
      onFocus={() => setFoco(true)}
      onBlur={() => setFoco(false)}
      onContextMenu={(e) => {
        // a tecla Menu ainda manda o menu do navegador depois do nosso
        if (Date.now() - menuPeloTeclado.current < 1000) e.preventDefault();
      }}
      aria-label="Relacionamentos (↑ ↓ andam, Enter abre, Shift+F10 abre o menu, Esc volta à tabela)"
      className="w-full table-fixed text-[0.8125rem] outline-none"
    >
      {children}
    </table>
  );
}
