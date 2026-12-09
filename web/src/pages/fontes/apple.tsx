import type { Fonte } from "@/api/types";
import { num, tamanho } from "@/lib/format";
import { CopiarHash } from "./comum";
import { GruposDaFonte } from "./grupos";

type Conta = { apple_id?: string | null; nome?: string | null; telefones?: string[]; situacao?: string | null; tipo?: string | null };

/** Fonte do retorno da Apple: um alvo (conta iCloud) com os zips cadastrados; e-mails, notas, fotos, Drive e mídias do WhatsApp lidos dos zips. */
export function DetalheApple({ f }: { f: Fonte }) {
  const conta = (f.parametros.conta ?? {}) as Conta;
  return (
    <>
      <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div>
          <div className="label">Conta iCloud</div>
          <div className="text-sm font-medium">{conta.apple_id ?? "Apple ID não identificado"}</div>
          <div className="text-xs text-muted">
            alvo {String(f.parametros.alvo ?? "—")}
            {conta.nome ? ` · ${conta.nome}` : ""}
            {conta.situacao ? ` · ${conta.situacao}` : ""}
          </div>
          {!!conta.telefones?.length && <div className="text-xs text-muted">{conta.telefones.join(", ")}</div>}
        </div>
        <div>
          <div className="label">Zips cadastrados</div>
          <div className="text-xl font-semibold tabular-nums">{tamanho(f.tamanho)}</div>
          <div className="text-xs text-muted">lidos no lugar, sem cópia no caso</div>
        </div>
        <div>
          <div className="label">Itens</div>
          <div className="text-xl font-semibold tabular-nums">{num(f.n)}</div>
          <div className="text-xs text-muted">e-mails, notas, fotos, arquivos do Drive e mídias do WhatsApp</div>
        </div>
        <div>
          <div className="label">Integridade (SHA-256)</div>
          {f.sha256 ? (
            <CopiarHash sha={f.sha256} rotulo="manifesto dos zips" />
          ) : (
            <div className="text-sm text-warn">cadastro incompleto: rode a importação de novo</div>
          )}
        </div>
      </div>
      <GruposDaFonte f={f} />
    </>
  );
}
