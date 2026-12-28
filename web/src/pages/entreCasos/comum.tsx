import clsx from "clsx";
import { Car, File, IdCard, KeyRound, Link2, Mail, Package, Phone, Smartphone, Users } from "lucide-react";
import type { CasoDoCruzamento, ForcaCruzada } from "@/api/types";
import { data } from "@/lib/format";
import { ROTULO_TIPO } from "@/lib/identificadores";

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

export const SINAIS: Record<string, string> = { servico: "número de serviço", circulacao: "arquivo em circulação", grupo_grande: "grupo grande" };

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

/** O que impede o caso de entrar no cruzamento, em palavras. */
export function pendencias(c: CasoDoCruzamento): string[] {
  if (c.situacao === "indisponivel") return ["indisponível (disco ou pasta fora do ar)"];
  const p: string[] = [];
  if (!c.autorizado) p.push("sem autorização");
  if (c.situacao === "sem_indice") p.push("sem índice");
  return p;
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
  ver: "chaves" | "mensagens";
}

const lista = (v: string | null) => (v ? v.split(",").filter(Boolean) : []);

export function lerEscolhas(p: URLSearchParams): Escolhas {
  const forca = p.get("forca");
  return {
    fora: lista(p.get("fora")),
    tipos: lista(p.get("tipos")).filter((t) => TIPOS.includes(t)),
    forca: forca === "forte" || forca === "fraca" ? forca : "media",
    circulacao: p.get("circulacao") === "1",
    sugestoes: p.get("sugestoes") === "1",
    pagina: Math.max(1, Number.parseInt(p.get("pagina") ?? "1", 10) || 1),
    chave: p.get("chave"),
    ver: p.get("ver") === "mensagens" ? "mensagens" : "chaves",
  };
}

/** A URL com as mudanças; o valor padrão não aparece, e mudar o que filtra volta à primeira página. */
export function comEscolhas(atual: URLSearchParams, muda: Partial<Escolhas>): URLSearchParams {
  const e = { ...lerEscolhas(atual), ...muda };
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
  };
  const n = new URLSearchParams(atual);
  for (const [k, v] of Object.entries(valores)) {
    if (v === null) n.delete(k);
    else n.set(k, v);
  }
  return n;
}
