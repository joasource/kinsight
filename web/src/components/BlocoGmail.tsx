import { TriangleAlert } from "lucide-react";
import type { AudioDetalhe } from "@/api/types";
import { dataHora } from "@/lib/format";

// O que o MessageInformation do retorno do Google diz do e-mail (ingest/google/mensagens.py). ``read_ts`` não aparece:
// não é "lido em" (existe também nas não lidas).
type Entrega = {
  ip_conexao?: string;
  ehlo?: string;
  host?: string;
  spf?: string;
  spf_resultado?: string | number;
  spf_alinhado?: boolean;
  dmarc_resultado?: string | number;
  tls_certificado_valido?: boolean;
};
type Acao = { data?: string | null; acao: string; cliente?: string | null; ip?: string | null };
export type Gmail = {
  categoria?: string;
  rotulos?: string[];
  thread?: string;
  datas?: Partial<Record<"aberto" | "arquivado" | "respondido" | "estrela" | "lixeira" | "apagado", string>>;
  entrega?: Entrega;
  historico?: Acao[];
  apagado_em?: string;
  sem_informacao?: boolean;
};

const DATAS = {
  aberto: "Aberto",
  arquivado: "Arquivado",
  respondido: "Respondido",
  estrela: "Estrela",
  lixeira: "Lixeira",
  apagado: "Apagado",
} as const;

function Linha({ rotulo, children }: { rotulo: string; children: React.ReactNode }) {
  if (children == null || children === "" || children === false) return null;
  return (
    <div className="grid grid-cols-[8.5rem_1fr] gap-2 py-1 text-xs">
      <span className="text-faint">{rotulo}</span>
      <span className="min-w-0 break-words">{children}</span>
    </div>
  );
}

/** Bloco Gmail do item: rótulos, categoria, datas, servidor de entrega e o histórico de ações com IP. */
export function BlocoGmail({ a }: { a: AudioDetalhe }) {
  const g = a.detalhes?.gmail as Gmail | undefined;
  if (!g) return null;
  const outras = (a.detalhes?.tambem_nas_contas as string[] | undefined) ?? [];
  const e = g.entrega;
  const quando = (v?: string | null) => (v ? dataHora(v, true) : null);
  return (
    <section aria-label="Gmail">
      <div className="mb-1 text-[0.6875rem] font-medium uppercase tracking-wider text-faint">Gmail</div>
      <div className="divide-y divide-border/50 rounded-lg border border-border px-3 py-1">
        <Linha rotulo="Categoria">{g.categoria}</Linha>
        <Linha rotulo="Rótulos">{g.rotulos?.join(", ")}</Linha>
        <Linha rotulo="Conversa (thread)">{g.thread && <span className="font-mono">{g.thread}</span>}</Linha>
        {(Object.keys(DATAS) as (keyof typeof DATAS)[]).map((k) => (
          <Linha key={k} rotulo={DATAS[k]}>
            {quando(g.datas?.[k])}
          </Linha>
        ))}
        <Linha rotulo="Apagado definitivamente">{quando(g.apagado_em)}</Linha>
        <Linha rotulo="Também na conta">{outras.join(", ")}</Linha>
        {g.sem_informacao && <div className="py-1 text-xs text-muted">O retorno não trouxe o MessageInformation deste e-mail.</div>}
      </div>
      {e?.ip_conexao && (
        <div className="mt-2 rounded-lg border border-border px-3 py-1">
          <Linha rotulo="IP de conexão">
            <span className="font-mono break-all">{e.ip_conexao}</span>
          </Linha>
          <Linha rotulo="Servidor">{[e.host, e.ehlo && `EHLO ${e.ehlo}`].filter(Boolean).join(" · ")}</Linha>
          <Linha rotulo="SPF">
            {[e.spf, e.spf_resultado != null && `resultado ${e.spf_resultado}`, e.spf_alinhado === false && "domínio não alinhado"].filter(Boolean).join(" · ")}
          </Linha>
          <Linha rotulo="DMARC">{e.dmarc_resultado != null ? `resultado ${e.dmarc_resultado}` : null}</Linha>
          <Linha rotulo="Certificado TLS">{e.tls_certificado_valido == null ? null : e.tls_certificado_valido ? "válido" : "não válido"}</Linha>
          <div className="flex items-start gap-1.5 py-1 text-xs text-warn">
            <TriangleAlert className="size-3.5 shrink-0" /> É o IP do servidor que entregou ao Gmail, não o do remetente.
          </div>
        </div>
      )}
      {!!g.historico?.length && (
        <div className="mt-2 rounded-lg border border-border px-3 py-1">
          <div className="py-1 text-xs text-muted">Histórico de ações na conta</div>
          <ul className="divide-y divide-border/50">
            {g.historico.map((h, i) => (
              <li key={i} className="py-1 text-xs break-words">
                <span className="tabular-nums text-muted">{quando(h.data) ?? "sem data"}</span> · {h.acao}
                {h.cliente && <span className="text-muted"> · {h.cliente}</span>}
                {h.ip && <span className="font-mono"> · {h.ip}</span>}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
