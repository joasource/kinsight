import { type Core } from "cytoscape";
import { Maximize2, MessagesSquare, Minimize2, Users, X } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import type { ArestaRede, CamadaRede, ItemVinculo, NoRede } from "@/api/types";
import { dataHora, dur, num } from "@/lib/format";
import { conversaDaRede } from "@/lib/pacote";
import { cor, PALETA } from "@/lib/theme";

export type TipoNo = NoRede["tipo"] | "alvo";

export const NOS: Record<TipoNo, { rotulo: string; cor: string }> = {
  alvo: { rotulo: "Investigado", cor: "danger" },
  titular: { rotulo: "Titular de aparelho", cor: "warn" },
  pessoa: { rotulo: "Pessoa", cor: "accent" },
  grupo: { rotulo: "Grupo", cor: "ok" },
  conteudo: { rotulo: "Arquivo em várias conversas", cor: "accent-2" },
  financeiro: { rotulo: "Titular Pix (CPF/CNPJ)", cor: "rel-1" },
  citado: { rotulo: "Nome citado, sem identificação", cor: "rel-0" },
  conta_google: { rotulo: "Conta Google", cor: "accent-2" },
  aparelho_android: { rotulo: "Aparelho Android (Google)", cor: "muted" },
};
// Os nós da camada Google (conta e aparelho dos retornos): não são pessoas, ficam fora do caminho e da IA.
export const TIPOS_GOOGLE = new Set<TipoNo>(["conta_google", "aparelho_android"]);

type Traco = "solid" | "dashed" | "dotted";

export const CAMADAS: Record<CamadaRede, { rotulo: string; dica: string; cor: string; traco: Traco; ia?: boolean }> = {
  direta: {
    rotulo: "Conversa direta",
    dica: "Mensagens e ligações entre o titular e o interlocutor, com o sentido.",
    cor: "border-strong",
    traco: "solid",
  },
  grupo: { rotulo: "Escreveu no grupo", dica: "A pessoa enviou mensagens no grupo.", cor: "ok", traco: "solid" },
  resposta: {
    rotulo: "Respondeu em grupo",
    dica: "Dentro de um grupo, A citou (respondeu) uma mensagem de B: mostra quem conversa com quem no grupo.",
    cor: "accent",
    traco: "solid",
  },
  mencao: {
    rotulo: "Marcou no grupo (@)",
    dica: "A marcou C no texto do grupo (@telefone).",
    cor: "accent",
    traco: "dotted",
  },
  citou: {
    rotulo: "Escreveu o telefone/documento",
    dica: "Na mensagem de A (texto, transcrição ou texto da mídia) está escrito o telefone de C, ou o CPF/CNPJ de uma pessoa cadastrada (Identificadores citados). A marcação @ do grupo fica em Marcou no grupo; identificadores descartados não entram.",
    cor: "accent",
    traco: "dashed",
  },
  repasse: {
    rotulo: "Repasse de conteúdo",
    dica: "P mandou um arquivo ou texto para A e, depois, A mandou o mesmo para D: a ligação vai de P a D, com quem fez a ponte. Figurinhas não contam.",
    cor: "danger",
    traco: "solid",
  },
  membro: {
    rotulo: "Membro sem mensagens",
    dica: "Está no grupo, mas não escreveu no recorte (o membro calado). Tracejado cinza: ex-membro (saiu ou foi removido antes da extração, segundo o banco do WhatsApp).",
    cor: "ok",
    traco: "dotted",
  },
  conteudo: {
    rotulo: "Mesmo arquivo",
    dica: "O mesmo arquivo (SHA-256) aparece em conversas de pessoas diferentes: passou pelas duas. Não indica que conversaram entre si. Só arquivos sem marca de encaminhado; figurinhas não contam.",
    cor: "accent-2",
    traco: "dashed",
  },
  circulacao: {
    rotulo: "Arquivo em circulação",
    dica: 'Como "Mesmo arquivo", mas o arquivo foi encaminhado em alguma conversa do caso (meme, corrente, vídeo viral): mostra que o conteúdo circulou, não um vínculo pessoal.',
    cor: "accent-2",
    traco: "dotted",
  },
  agenda: {
    rotulo: "Salvo na agenda",
    dica: "O titular tem a pessoa salva nos contatos (do aparelho ou do aplicativo), com o nome salvo. Só aparece quem já está na rede ou está salvo em dois aparelhos.",
    cor: "muted",
    traco: "dotted",
  },
  pix: {
    rotulo: "Chave Pix do telefone",
    dica: "O telefone tem chave Pix em nome deste titular (CPF/CNPJ), pela consulta importada ou pela escolha do analista em Pix.",
    cor: "rel-1",
    traco: "solid",
  },
  google: {
    rotulo: "Conta e aparelho do Google",
    dica: "Conta Google e aparelho Android dos retornos do Google: o aparelho da conta, o IMEI que é do aparelho extraído, o telefone ou e-mail de recuperação de quem já está na rede, a conta cuja recuperação é o e-mail de outra. Só o que se liga ao resto da rede (o resto está em Retornos do Google). É aviso: nada é juntado, e fica fora das comunidades, do caminho e da IA.",
    cor: "accent-2",
    traco: "solid",
  },
  citacao: {
    rotulo: "Fala de (citação)",
    dica: "Na mensagem de A, a IA identificou uma menção a C. Nome sem identificação vira um nó cinza — identifique em Pessoas.",
    cor: "warn",
    traco: "dashed",
    ia: true,
  },
  fato: {
    rotulo: "Fato com as duas partes",
    dica: "Um fato extraído pela IA (transação, bem, evento) envolve as duas partes, com a soma dos valores. Fatos descartados não entram.",
    cor: "warn",
    traco: "solid",
    ia: true,
  },
};

const COMO_SAIU: Record<string, string> = { saiu: "Saiu do grupo", removido: "Foi removido do grupo", ex: "Saiu ou foi removido do grupo" };

/** "Saiu do grupo em 03/03/2024 10:00" (ex-membro, pelo banco do WhatsApp). */
export const saidaGrupo = (s: { como: string; em?: string | null }) => `${COMO_SAIU[s.como] ?? COMO_SAIU.ex}${s.em ? ` em ${dataHora(s.em)}` : ""}`;

export const traco = (c: CamadaRede): React.CSSProperties => ({ borderTop: `2px ${CAMADAS[c].traco} var(--${CAMADAS[c].cor})` });

const TIPO_UM: Record<string, string> = {
  audio: "áudio",
  texto: "texto",
  imagem: "imagem",
  video: "vídeo",
  documento: "documento",
  figurinha: "figurinha",
  ligacao: "ligação",
  outro: "outro",
};

export const PADRAO: CamadaRede[] = ["direta", "grupo", "resposta", "mencao", "repasse", "conteudo", "pix"];
// Camadas com sentido: a seta sai de quem enviou, marcou, citou ou de onde veio o conteúdo.
export const COM_SETA = new Set<CamadaRede>(["repasse", "mencao", "citou", "citacao", "agenda"]);
// Sem itens para listar como prova (a gaveta mostra os dados da própria ligação).
export const SEM_ITENS = new Set<CamadaRede>(["membro", "agenda", "pix", "google"]);

export const tipoNo = (n: NoRede): TipoNo => (n.alvo ? "alvo" : n.tipo);
// Ligação entre duas pessoas (não grupo, arquivo, titular Pix, conta nem aparelho do Google): tem relacionamento para a IA descrever.
export const entrePessoas = (e: ArestaRede) => e.camada !== "google" && ![e.source, e.target].some((x) => /^([ghf]|gc|ad):/.test(x));
// Cor da comunidade (a paleta se repete depois da 8ª); sem comunidade = cinza.
export function apagarForaDe(c: Core, comunidade: number, animar: boolean) {
  const membros = c.nodes(`[com = ${comunidade}]`);
  c.elements().addClass("apagado");
  membros.union(membros.edgesWith(membros)).removeClass("apagado");
  if (membros.empty()) return;
  if (animar) c.animate({ fit: { eles: membros, padding: 60 } }, { duration: 300 });
  else c.fit(membros, 60);
}

/** Igual a LIMIAR_FRONTEIRA em rede/base.py: abaixo disso a comunidade do nó é incerta. */
export const LIMIAR_FRONTEIRA = 0.7;

export const corComunidade = (c: number | null | undefined) => (c ? PALETA[(c - 1) % PALETA.length] : cor("rel-0"));
export const chaveAresta = (e: Pick<ArestaRede, "source" | "target" | "camada">) => `${e.source}|${e.target}|${e.camada}`;

export function Gaveta({ children, onFechar }: { children: React.ReactNode; onFechar: () => void }) {
  // No celular a gaveta ocupa a metade de baixo (o gráfico fica em cima); "cheia" a abre na tela toda.
  const [cheia, setCheia] = useState(false);
  return (
    <aside className="k-gaveta slide-in relative w-96 shrink-0 overflow-y-auto border-l border-border bg-surface p-5" data-cheia={cheia}>
      <button
        type="button"
        className="k-so-cel absolute right-11 top-3 rounded p-1 text-faint hover:bg-surface-2 hover:text-text"
        onClick={() => setCheia(!cheia)}
        title={cheia ? "Mostrar o gráfico" : "Tela cheia"}
      >
        {cheia ? <Minimize2 className="size-4" /> : <Maximize2 className="size-4" />}
      </button>
      <button type="button" className="absolute right-3 top-3 rounded p-1 text-faint hover:bg-surface-2 hover:text-text" onClick={onFechar} title="Fechar">
        <X className="size-4" />
      </button>
      {children}
    </aside>
  );
}

export function Kpi({ rotulo, valor, dica }: { rotulo: string; valor: React.ReactNode; dica?: string }) {
  return (
    <div className="rounded-lg bg-surface-2 p-2.5" title={dica}>
      <div className="label">{rotulo}</div>
      <div className="text-lg font-semibold">{valor}</div>
    </div>
  );
}

export const SENTIDO: Partial<Record<CamadaRede, string>> = {
  resposta: "respondeu",
  mencao: "marcou",
  citou: "escreveu",
  citacao: "citou",
  repasse: "originou o conteúdo",
};
export const ROTULO_N: Partial<Record<CamadaRede, string>> = {
  conteudo: "Arquivos",
  circulacao: "Arquivos",
  repasse: "Repasses",
  agenda: "Agendas",
  pix: "Chaves",
  google: "Motivos",
  fato: "Fatos",
  mencao: "Marcações",
  citou: "Mensagens",
  citacao: "Mensagens",
};
export const APP_AGENDA: Record<string, string> = {
  telefone: "agenda do aparelho",
  whatsapp: "contatos do WhatsApp",
  messenger: "Messenger",
  instagram: "Instagram",
  threads: "Threads",
  telegram: "Telegram",
};
export const TIPO_FATO: Record<string, string> = { transacao: "Transação", bem: "Bem", evento: "Evento", vinculo: "Vínculo" };
export const brl = (v: number) => v.toLocaleString("pt-BR", { style: "currency", currency: "BRL", maximumFractionDigits: 0 });

export const PROVA: Record<string, string> = {
  conta: "Conta",
  telefone: "Telefone",
  nome: "Nome",
  entidade: "Pessoa",
  apelido: "Apelido",
  documento: "Documento",
  email: "E-mail",
  voz: "Voz",
  rosto: "Rosto",
  pix: "Pix",
  placa: "Placa",
};

/** A conversa que sustenta uma ligação: no pacote, com o nome gravado (a prova mora no leitor, que abre na conversa). */
export function ChipConversa({ id, grupo }: { id: number; grupo?: boolean }) {
  const c = conversaDaRede(id);
  return (
    <Link to={`/conversas/${id}`} className="chip hover:border-accent" title={c ? `Conversa #${id}` : undefined}>
      {(c?.grupo ?? grupo) ? <Users className="size-3" /> : <MessagesSquare className="size-3" />}
      {c ? <span className="max-w-48 truncate">{c.nome}</span> : `#${id}`}
    </Link>
  );
}

export function ItemProva({ it, nota = true }: { it: ItemVinculo; nota?: boolean }) {
  return (
    <Link to={`/conversas/${it.conversa_id}?audio=${it.id}`} className="block rounded-lg px-2 py-1.5 text-sm hover:bg-surface-2">
      <div className="flex items-center gap-1.5 text-[0.6875rem] text-faint">
        <span>{dataHora(it.ts_local)}</span>·<span>{TIPO_UM[it.tipo] ?? it.tipo}</span>
        {it.grupo && <span className="truncate">· {it.conversa}</span>}
        {nota && it.nota && <span className="chip ml-auto shrink-0 px-1 py-0 text-[0.625rem]">{it.nota}</span>}
      </div>
      <div className="truncate">
        <span className="font-medium">{it.de_nome ?? "?"}:</span>{" "}
        <span className="text-muted">
          {it.ligacao
            ? `${it.ligacao.video ? "vídeo-chamada" : "ligação"} ${it.ligacao.segundos ? dur(it.ligacao.segundos) : "não atendida"}`
            : (it.texto ?? "")}
        </span>
      </div>
    </Link>
  );
}

/** Busca um nó da rede por nome ou telefone. */
export function EscolherNo({
  nos,
  valor,
  onEscolher,
  rotulo,
}: {
  nos: NoRede[];
  valor: string | null;
  onEscolher: (id: string | null) => void;
  rotulo: string;
}) {
  const atual = nos.find((n) => n.id === valor);
  const [texto, setTexto] = useState("");
  const [aberto, setAberto] = useState(false);
  const t = texto.trim().toLowerCase();
  const digitos = t.replace(/\D/g, "");
  const achados = t
    ? nos
        .filter((n) => n.tipo !== "conteudo" && !TIPOS_GOOGLE.has(n.tipo))
        .filter((n) => n.label.toLowerCase().includes(t) || (digitos.length >= 4 && (n.telefones ?? []).some((x) => x.replace(/\D/g, "").includes(digitos))))
        .sort((a, b) => b.itens - a.itens)
        .slice(0, 8)
    : [];
  return (
    <div className="relative">
      <div className="label mb-1">{rotulo}</div>
      {atual ? (
        <div className="flex items-center gap-2 rounded-lg bg-surface-2 px-2.5 py-1.5 text-sm">
          <span className="size-2.5 shrink-0 rounded-full" style={{ background: `var(--${NOS[tipoNo(atual)].cor})` }} />
          <span className="flex-1 truncate">{atual.label}</span>
          <button type="button" className="text-faint hover:text-text" onClick={() => onEscolher(null)} title="Trocar">
            <X className="size-3.5" />
          </button>
        </div>
      ) : (
        <input
          className="input w-full"
          placeholder="Nome ou telefone"
          value={texto}
          onChange={(e) => {
            setTexto(e.target.value);
            setAberto(true);
          }}
          onFocus={() => setAberto(true)}
          onBlur={() => setTimeout(() => setAberto(false), 150)}
        />
      )}
      {!atual && aberto && achados.length > 0 && (
        <div className="card absolute z-10 mt-1 w-full p-1 shadow-lg">
          {achados.map((n) => (
            <button
              type="button"
              key={n.id}
              className="flex w-full items-center gap-2 rounded px-2 py-1 text-left text-sm hover:bg-surface-2"
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => {
                onEscolher(n.id);
                setTexto("");
              }}
            >
              <span className="size-2.5 shrink-0 rounded-full" style={{ background: `var(--${NOS[tipoNo(n)].cor})` }} />
              <span className="flex-1 truncate">{n.label}</span>
              <span className="font-mono text-[0.625rem] text-faint">{num(n.itens)}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
