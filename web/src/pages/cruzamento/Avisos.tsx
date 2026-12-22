// Avisos que não são junção de fontes: dados e aparelhos das contas Google e o mesmo e-mail em contas diferentes.
import { KeyRound, Smartphone } from "lucide-react";
import { Link } from "react-router-dom";
import type { Cruzamento, DadosGoogle } from "@/api/types";
import { data } from "@/lib/format";
import { LigacoesDoAparelho } from "../fontes/google";

const RESULTADO: Record<string, string> = { com_registros: "com registros", sem_registros: "sem registros", nao_localizado: "não localizado" };

/** IMEI consultado num ofício que é de aparelho extraído; telefone ou e-mail de recuperação em comum entre contas. */
function DadosDoGoogle({ d }: { d: DadosGoogle }) {
  return (
    <section className="card space-y-2 p-4" data-testid="dados-google">
      <div className="flex items-center gap-2 text-base font-semibold">
        <KeyRound className="size-4 text-accent" /> Dados do Google
      </div>
      <div className="text-xs text-muted">
        Aviso, não junção: IMEI consultado num ofício que é de aparelho extraído no caso (14 primeiros dígitos) e telefone ou e-mail de recuperação em comum
        entre contas Google.
      </div>
      {d.imeis_ufdr.map((i) => (
        <div key={i.imei} className="border-t border-border pt-2 text-sm">
          <div className="font-medium break-all">
            IMEI {i.imei} é do aparelho extraído em {i.ufdr.map((u) => `${u.rotulo ?? `fonte #${u.fonte_id}`}${u.modelo ? ` (${u.modelo})` : ""}`).join(", ")}
          </div>
          <div className="text-xs break-words text-muted">
            Consultado{" "}
            {i.consultas
              .map((q) => `no ofício ${q.oficio} (${RESULTADO[q.resultado] ?? q.resultado})${q.email ? `, aparelho da conta ${q.email}` : ""}`)
              .join("; ")}
            {" · "}
            <Link to="/fontes/retornos-google" className="text-accent hover:underline">
              Retornos do Google
            </Link>
          </div>
        </div>
      ))}
      {d.recuperacao.map((r) => (
        <div key={`${r.tipo}:${r.chave}`} className="border-t border-border pt-2 text-sm">
          <div className="font-medium break-all">
            {r.e_conta ? "E-mail de recuperação que é outra conta do caso" : `Mesmo ${r.tipo === "telefone" ? "telefone" : "e-mail"} em contas diferentes`}:{" "}
            {r.valor}
          </div>
          <ul className="text-xs break-words text-muted">
            {r.contas.map((x) => (
              <li key={`${x.fonte_id}-${x.papel}`}>
                {x.rotulo} (#{x.fonte_id})
              </li>
            ))}
          </ul>
        </div>
      ))}
    </section>
  );
}

/** Os avisos do Google valem também com uma fonte de aparelho só (o ofício só de IMEI não cria fonte). */
export function AvisosGoogle({ c }: { c: Cruzamento }) {
  return (
    <>
      {c.dados_google && <DadosDoGoogle d={c.dados_google} />}
      {!!c.aparelhos_google?.length && (
        <section className="card space-y-2 p-4">
          <div className="flex items-center gap-2 text-base font-semibold">
            <Smartphone className="size-4 text-accent" /> Aparelhos das contas Google
          </div>
          <div className="text-xs text-muted">Aviso, não junção: o mesmo IMEI (14 primeiros dígitos) ou outra conta no mesmo aparelho.</div>
          {c.aparelhos_google.map((a) => (
            <div key={`${a.fonte_id}-${a.android_id}`} className="border-t border-border pt-2 text-sm">
              <div className="font-medium break-all">
                {a.modelo ?? "Aparelho Android"} · {a.email} (#{a.fonte_id})
              </div>
              <LigacoesDoAparelho a={a} />
            </div>
          ))}
        </section>
      )}
    </>
  );
}

export function EmailsEmContas({ lista }: { lista: NonNullable<Cruzamento["emails_em_contas"]> }) {
  return (
    <section className="card space-y-2 p-4">
      <div className="text-base font-semibold">Mesmo e-mail em contas diferentes</div>
      <div className="text-xs text-muted">O mesmo identificador de mensagem (Message-ID): um item em cada conta, sem juntar.</div>
      {lista.map((e, i) => (
        <div key={i} className="text-xs break-words">
          {e.ts_local ? `${data(e.ts_local)} · ` : ""}
          {e.assunto ?? "(sem assunto)"}
          {e.contas.map((x) => (
            <Link key={x.item_id} to={`/explorar?audio=${x.item_id}`} className="ml-2 text-accent hover:underline">
              {x.conta ?? `fonte #${x.fonte_id}`}
            </Link>
          ))}
        </div>
      ))}
    </section>
  );
}
