import clsx from "clsx";
import { Car, File, IdCard, KeyRound, Link2, Mail, Package, Phone, Smartphone, Users } from "lucide-react";
import type { CasoDoCruzamento, ChaveCruzada, CruzamentoEntreCasos, ForcaCruzada } from "@/api/types";
import { data } from "@/lib/format";
import { ROTULO_TIPO } from "@/lib/identificadores";
import { Miniatura } from "./Miniaturas";

export const AVISO = "Coincidência não prova relação: confira cada chave nas provas de cada caso.";

export const TIPOS = ["telefone", "cpf", "cnpj", "email", "chave_aleatoria", "placa", "imei", "grupo", "arquivo", "rastreio", "link"];
export const rotuloTipo = (t: string) => (t === "grupo" ? "Grupo do WhatsApp" : t === "arquivo" ? "Arquivo" : (ROTULO_TIPO[t] ?? t));

const ICONES: Record<string, typeof Phone> = {
  telefone: Phone,
  cpf: IdCard,
  cnpj: IdCard,
  email: Mail,
  chave_aleatoria: KeyRound,
  placa: Car,
  imei: Smartphone,
  grupo: Users,
  arquivo: File,
  rastreio: Package,
  link: Link2,
};
export function IconeTipo({ tipo, className = "size-4" }: { tipo: string; className?: string }) {
  const I = ICONES[tipo] ?? File;
  return <I className={className} aria-hidden />;
}

const PAPEIS: Record<string, string> = {
  titular: "dono do aparelho",
  aparelho: "aparelho",
  grupo: "grupo",
  conversa: "conversou com",
  pessoa: "pessoa confirmada",
  pix: "consulta PIX",
  conta_google: "conta Google",
  arquivo: "arquivo",
  citado: "citado em mensagem",
  membro: "membro de grupo",
  agenda: "na agenda",
  pessoa_sugerida: "pessoa sugerida, não confirmada",
};
export const emPalavras = (papel: string) => PAPEIS[papel] ?? papel;
/** Na ordem em que os filtros listam os papéis (a mesma do servidor). */
export const ORDEM_DOS_PAPEIS = Object.keys(PAPEIS);

export const SINAIS: Record<string, string> = {
  servico: "serviço ou banco",
  circulacao: "arquivo em circulação",
  grupo_grande: "grupo grande",
  lista: "só em lista de CNPJs",
};

/** "3 itens em 1 conversa · 14/11/2023 a 20/11/2023", no fuso do caso; vazio se o papel não conta itens (agenda, PIX…). */
export function resumoDoPapel(p: { itens: number; conversas: number; primeira: number | null; ultima: number | null }, fuso?: string | null): string {
  const dia = (s: number) => data(new Date(s * 1000).toISOString(), fuso ?? undefined);
  const partes: string[] = [];
  if (p.itens) {
    const itens = `${p.itens.toLocaleString("pt-BR")} ${p.itens === 1 ? "item" : "itens"}`;
    partes.push(p.conversas ? `${itens} em ${p.conversas.toLocaleString("pt-BR")} ${p.conversas === 1 ? "conversa" : "conversas"}` : itens);
  }
  if (p.primeira) {
    const de = dia(p.primeira);
    const ate = p.ultima ? dia(p.ultima) : de;
    partes.push(de === ate ? de : `${de} a ${ate}`);
  }
  return partes.join(" · ");
}

export const plural = (n: number, um: string, varios: string) => `${n.toLocaleString("pt-BR")} ${n === 1 ? um : varios}`;

export const FORCA: Record<ForcaCruzada, { rotulo: string; cor: string; dica: string }> = {
  forte: { rotulo: "forte", cor: "text-danger border-danger/40", dica: "Num dos casos é do próprio alvo (dono do aparelho, aparelho ou grupo)" },
  media: { rotulo: "média", cor: "text-warn border-warn/40", dica: "Há relação direta nos dois casos (conversa, arquivo, CPF citado…)" },
  fraca: { rotulo: "fraca", cor: "text-muted", dica: "Só de passagem em algum caso (agenda, membro de grupo, citação)" },
};
export function ChipForca({ forca }: { forca: ForcaCruzada }) {
  const f = FORCA[forca];
  return (
    <span className={clsx("chip", f.cor)} title={f.dica}>
      coincidência {f.rotulo}
    </span>
  );
}

/** Hash e nome de grupo não se leem inteiros: o hash vai encurtado e o grupo pelo nome que os casos dão a ele. */
export function valorDaChave(c: { tipo: string; exibir: string; casos: { gravado: string[] }[] }): { titulo: string; sub?: string } {
  const nomes = [...new Set(c.casos.flatMap((x) => x.gravado))];
  if (c.tipo === "arquivo") return { titulo: nomes[0] ?? "arquivo", sub: `SHA-256 ${curto(c.exibir)}` };
  if (c.tipo === "grupo") return { titulo: nomes[0] ?? c.exibir, sub: nomes.length ? c.exibir : undefined };
  return { titulo: c.exibir };
}
export const curto = (hash: string) => (hash.length > 20 ? `${hash.slice(0, 10)}…${hash.slice(-6)}` : hash);

/** Cabeçalho fixo das tabelas da mesa, como o da tabela da Análise. */
export const CABECALHO = "sticky top-0 z-10 border-b border-r border-b-border-strong border-r-border bg-surface-2 text-left font-semibold";

/** O dado em comum como a primeira coluna das linhas da mesa o mostra. */
export function DadoDaChave({ c }: { c: ChaveCruzada }) {
  const v = valorDaChave(c);
  const com = c.casos.find((x) => x.miniatura != null);
  return (
    <div className="flex items-start gap-2">
      {com ? (
        <Miniatura id={com.miniatura!} caso={com.slug} className="size-11" />
      ) : (
        <IconeTipo tipo={c.tipo} className="mt-0.5 size-3.5 flex-none text-accent" />
      )}
      <div className="min-w-0">
        <div className="text-[0.8125rem] font-semibold [overflow-wrap:anywhere]">{v.titulo}</div>
        <div className="text-[0.6875rem] text-muted [overflow-wrap:anywhere]">
          {rotuloTipo(c.tipo)}
          {v.sub && ` · ${v.sub}`}
        </div>
      </div>
    </div>
  );
}

/** O que impede o caso de entrar no cruzamento, em palavras. */
export function pendencias(c: CasoDoCruzamento): string[] {
  if (c.situacao === "indisponivel") return ["indisponível (disco ou pasta fora do ar)"];
  const p: string[] = [];
  if (!c.autorizado) p.push("sem autorização");
  if (c.situacao === "sem_indice") p.push("sem índice");
  return p;
}

/** O que o analista precisa saber antes de ler o resultado: índice velho e casos que são a mesma extração. */
export function textosDeAviso(r: CruzamentoEntreCasos): string[] {
  const nome = (s: string) => r.casos.find((c) => c.slug === s)?.nome ?? s;
  const velhos = r.casos.filter((c) => c.desatualizado);
  return [
    ...(velhos.length ? [`Índice desatualizado em ${velhos.map((c) => c.nome).join(", ")}: pode faltar ou sobrar coisa. Use Atualizar índice.`] : []),
    ...r.pares_mesma_extracao.map(
      (p) => `Mesma extração em ${p.casos.map(nome).join(" e ")} (${p.motivos.join(", ")}): quase tudo coincide, e isso não é vínculo.`,
    ),
  ];
}

// ─── Filtros e chave aberta, na URL ──────────────────────────────────────────

export interface Escolhas {
  /** Casos desmarcados (os demais entram, inclusive os que surgirem). */
  fora: string[];
  tipos: string[];
  forca: ForcaCruzada;
  circulacao: boolean;
  sugestoes: boolean;
  pagina: number;
  chave: string | null;
  /** ``matriz``, ``ligacoes`` e ``tempo`` são só da mesa; o telefone as trata como ``chaves``. */
  ver: (typeof VISOES)[number];
  // Daqui para baixo, só a mesa do computador.
  /** Casos escolhidos no seletor (vazio: todos). */
  casos: string[];
  forcas: ForcaCruzada[];
  papeis: string[];
  decisao: Decisao | null;
  ordenar: Ordem;
  /** null: o sentido natural da coluna. */
  direcao: "asc" | "desc" | null;
}

export type Decisao = "sem_decisao" | "confirmado";
const VISOES = ["chaves", "matriz", "ligacoes", "tempo", "mensagens"] as const;
const ORDENS = ["forca", "dado", "tipo", "itens", "casos", "primeira", "ultima"] as const;
export type Ordem = (typeof ORDENS)[number];
export const ORDENS_DESCENDENTES: Ordem[] = ["forca", "itens", "casos", "ultima"];
export const FORCAS: ForcaCruzada[] = ["forte", "media", "fraca"];
export const FORCAS_PADRAO: ForcaCruzada[] = ["forte", "media"];

/** Os casos marcados entre os que participam; vazio = todos. Link antigo, com ``fora``, vale como os que sobram. */
export function casosEscolhidos(e: Pick<Escolhas, "casos" | "fora">, participantes: string[]): string[] {
  const v = e.casos.length ? participantes.filter((s) => e.casos.includes(s)) : e.fora.length ? participantes.filter((s) => !e.fora.includes(s)) : [];
  return v.length === participantes.length ? [] : v;
}

const lista = (v: string | null) => (v ? v.split(",").filter(Boolean) : []);

export function lerEscolhas(p: URLSearchParams): Escolhas {
  const forca = p.get("forca");
  const marcadas = lista(p.get("forcas"));
  const forcas = FORCAS.filter((f) => marcadas.includes(f));
  const decisao = p.get("decisao");
  const ordenar = ORDENS.find((o) => o === p.get("ordenar")) ?? "forca";
  const direcao = p.get("direcao");
  return {
    fora: lista(p.get("fora")),
    tipos: lista(p.get("tipos")).filter((t) => TIPOS.includes(t)),
    forca: forca === "forte" || forca === "fraca" ? forca : "media",
    circulacao: p.get("circulacao") === "1",
    sugestoes: p.get("sugestoes") === "1",
    pagina: Math.max(1, Number.parseInt(p.get("pagina") ?? "1", 10) || 1),
    chave: p.get("chave"),
    ver: VISOES.find((v) => v === p.get("ver")) ?? "chaves",
    casos: lista(p.get("casos")),
    // o ``forca=`` dos links antigos (e da tela do telefone) é o mínimo
    forcas: forcas.length ? forcas : forca === "forte" ? ["forte"] : forca === "fraca" ? FORCAS : FORCAS_PADRAO,
    papeis: lista(p.get("papeis")).filter((x) => ORDEM_DOS_PAPEIS.includes(x)),
    decisao: decisao === "sem_decisao" || decisao === "confirmado" ? decisao : null,
    ordenar,
    direcao: direcao === "asc" || direcao === "desc" ? direcao : null,
  };
}

/** A URL com as mudanças; o valor padrão não aparece, e mudar o que filtra volta à primeira página. */
export function comEscolhas(atual: URLSearchParams, muda: Partial<Escolhas>): URLSearchParams {
  const e = { ...lerEscolhas(atual), ...muda };
  // Marcar a força na mesa substitui o mínimo antigo, e vice-versa.
  if ("forcas" in muda) e.forca = "media";
  const marcadas = FORCAS.filter((f) => e.forcas.includes(f)).join(",");
  const forcas = "forcas" in muda ? (marcadas && marcadas !== FORCAS_PADRAO.join(",") ? marcadas : null) : "forca" in muda ? null : atual.get("forcas");
  if (!("pagina" in muda) && Object.keys(muda).some((k) => k !== "chave" && k !== "ver")) e.pagina = 1;
  const valores: Record<string, string | null> = {
    fora: e.fora.join(",") || null,
    tipos: e.tipos.join(",") || null,
    forca: e.forca === "media" ? null : e.forca,
    circulacao: e.circulacao ? "1" : null,
    sugestoes: e.sugestoes ? "1" : null,
    pagina: e.pagina > 1 ? String(e.pagina) : null,
    chave: e.chave || null,
    ver: e.ver === "chaves" ? null : e.ver,
    casos: e.casos.join(",") || null,
    forcas,
    papeis: e.papeis.join(",") || null,
    decisao: e.decisao,
    ordenar: e.ordenar === "forca" ? null : e.ordenar,
    direcao: e.direcao,
  };
  const n = new URLSearchParams(atual);
  for (const [k, v] of Object.entries(valores)) {
    if (v === null) n.delete(k);
    else n.set(k, v);
  }
  return n;
}
