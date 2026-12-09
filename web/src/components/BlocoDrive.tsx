import type { AudioDetalhe } from "@/api/types";
import { dataHora } from "@/lib/format";

// O que a ficha ``-info.json`` do Drive diz do arquivo (ingest/google/drive.py) e o que o backup diz da mídia (backup.py).
type Pessoa = { email?: string | null; papel: string; apagada?: boolean; propria?: boolean };
type Drive = {
  dono?: string;
  criador?: string;
  criado?: string;
  modificado?: string;
  criado_servidor?: string;
  modificado_servidor?: string;
  visto?: string;
  compartilhado_comigo?: string;
  estrela?: boolean;
  nativo?: string;
  ip_envio?: string;
  compartilhamento?: { link_publico?: string; pessoas?: Pessoa[]; grupos?: Pessoa[] };
  versoes?: { data: string; fixada: boolean; igual: boolean }[];
  atividade?: { data?: string | null; acao: string; quem?: string | null; ip?: string | null }[];
  mudancas?: { data: string; tipos: string[]; ip?: string | null }[];
};
type Backup = {
  telefone?: string;
  business?: boolean;
  nome_no_backup?: string;
  ultima_atualizacao?: string;
  versao_do_backup?: string;
  md5?: string;
  md5_conferido?: boolean;
  aparelho?: string;
  pastas?: string[];
};

const quando = (v?: string | null) => (v ? dataHora(v, true) : null);

export function Linha({ rotulo, children }: { rotulo: string; children: React.ReactNode }) {
  if (children == null || children === "" || children === false) return null;
  return (
    <div className="grid grid-cols-[8.5rem_1fr] gap-2 py-1 text-xs">
      <span className="text-faint">{rotulo}</span>
      <span className="min-w-0 break-words">{children}</span>
    </div>
  );
}

export function Bloco({ titulo, children }: { titulo: string; children: React.ReactNode }) {
  return (
    <section aria-label={titulo}>
      <div className="mb-1 text-[0.6875rem] font-medium uppercase tracking-wider text-faint">{titulo}</div>
      {children}
    </section>
  );
}

function Lista({ titulo, itens }: { titulo: string; itens: React.ReactNode[] }) {
  if (!itens.length) return null;
  return (
    <div className="mt-2 rounded-lg border border-border px-3 py-1">
      <div className="py-1 text-xs text-muted">{titulo}</div>
      <ul className="divide-y divide-border/50">
        {itens.map((x, i) => (
          <li key={i} className="py-1 text-xs break-words">
            {x}
          </li>
        ))}
      </ul>
    </div>
  );
}

const pessoa = (p: Pessoa) => `${p.email ?? "grupo"} (${p.papel})${p.propria ? " · esta conta" : ""}${p.apagada ? " · conta apagada" : ""}`;

/** Bloco Drive do item: dono, datas, compartilhamento, versões e o histórico de atividade com IP. */
export function BlocoDrive({ a }: { a: AudioDetalhe }) {
  const d = a.detalhes?.drive as Drive | undefined;
  if (!d) return null;
  const c = d.compartilhamento ?? {};
  const anteriores = d.versoes?.filter((v) => !v.igual).length ?? 0;
  return (
    <Bloco titulo="Drive">
      <div className="divide-y divide-border/50 rounded-lg border border-border px-3 py-1">
        <Linha rotulo="Tipo">{d.nativo}</Linha>
        <Linha rotulo="Dono">{d.dono}</Linha>
        <Linha rotulo="Criado por">{d.criador}</Linha>
        <Linha rotulo="Criado">{quando(d.criado)}</Linha>
        <Linha rotulo="Modificado">{quando(d.modificado)}</Linha>
        <Linha rotulo="Criado no servidor">{quando(d.criado_servidor)}</Linha>
        <Linha rotulo="Modificado no servidor">{quando(d.modificado_servidor)}</Linha>
        <Linha rotulo="Visto pela conta">{quando(d.visto)}</Linha>
        <Linha rotulo="Compartilhado comigo">{quando(d.compartilhado_comigo)}</Linha>
        <Linha rotulo="Estrela">{d.estrela ? "sim" : null}</Linha>
        <Linha rotulo="Link público">{c.link_publico && `qualquer pessoa com o link (${c.link_publico})`}</Linha>
        <Linha rotulo="Pessoas">{c.pessoas?.map(pessoa).join(", ")}</Linha>
        <Linha rotulo="Grupos">{c.grupos?.map(pessoa).join(", ")}</Linha>
        <Linha rotulo="IP de envio">{d.ip_envio && <span className="font-mono break-all">{d.ip_envio}</span>}</Linha>
        <Linha rotulo="Versões anteriores">{anteriores ? `${anteriores} diferentes da atual (nos arquivos do item)` : null}</Linha>
      </div>
      <Lista
        titulo="Revisões"
        itens={(d.versoes ?? []).map((v) => [quando(v.data), v.fixada ? "fixada" : null, v.igual ? "igual à atual" : "diferente"].filter(Boolean).join(" · "))}
      />
      <Lista
        titulo="Atividade no arquivo"
        itens={(d.atividade ?? []).map((e) => (
          <>
            <span className="tabular-nums text-muted">{quando(e.data) ?? "sem data"}</span> · {e.quem} {e.acao}
            {e.ip && <span className="font-mono"> · {e.ip}</span>}
          </>
        ))}
      />
      <Lista
        titulo="Outros registros de mudança"
        itens={(d.mudancas ?? []).map((m) => (
          <>
            <span className="tabular-nums text-muted">{quando(m.data)}</span> · {m.tipos.join(", ")}
            {m.ip && <span className="font-mono"> · {m.ip}</span>}
          </>
        ))}
      />
    </Bloco>
  );
}

/** Bloco da mídia que veio de um backup de celular guardado no Google Drive. */
export function BlocoBackupGoogle({ a }: { a: AudioDetalhe }) {
  const b = a.detalhes?.backup_google as Backup | undefined;
  if (!b) return null;
  return (
    <Bloco titulo="Backup do Google">
      <div className="divide-y divide-border/50 rounded-lg border border-border px-3 py-1">
        <Linha rotulo="WhatsApp">{b.telefone && `${b.telefone}${b.business ? " (Business)" : ""}`}</Linha>
        <Linha rotulo="Aparelho (Google One)">{b.aparelho}</Linha>
        <Linha rotulo="Pasta do WhatsApp">{b.pastas?.join(" e ")}</Linha>
        <Linha rotulo="Nome no backup">{b.nome_no_backup}</Linha>
        <Linha rotulo="Última atualização">{quando(b.ultima_atualizacao)}</Linha>
        <Linha rotulo="Versão do backup">{b.versao_do_backup}</Linha>
        <Linha rotulo="MD5">
          {b.md5 && (
            <span className="font-mono break-all">
              {b.md5}
              {b.md5_conferido ? " · conferido com o do Google" : ""}
            </span>
          )}
        </Linha>
      </div>
    </Bloco>
  );
}
