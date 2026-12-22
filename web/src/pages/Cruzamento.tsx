import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { ArrowLeftRight, Copy, Files, MessagesSquare, Smartphone, Users } from "lucide-react";
import { api } from "@/api/client";
import type { Cruzamento } from "@/api/types";
import { Cabecalho } from "@/components/Layout";
import { Carregando, Kpi, Vazio } from "@/components/ui";
import { num } from "@/lib/format";
import { pacoteTemMomentosForaDoPadrao } from "@/lib/pacote";
import { Arquivos } from "./cruzamento/Arquivos";
import { AvisosGoogle, EmailsEmContas } from "./cruzamento/Avisos";
import { irPara, nomeF } from "./cruzamento/comum";
import { EntreAparelhos, Grupos, MesmoAparelho } from "./cruzamento/Dialogos";
import { Mapa, mesmoPar, type Par } from "./cruzamento/Mapa";
import { Momentos } from "./cruzamento/Momentos";
import { Numeros } from "./cruzamento/Numeros";

const CRITERIO: Record<string, string> = {
  msg_uid: "mesmo identificador da mensagem",
  sha256_horario: "mesmo arquivo em horário próximo",
  sha256_backup: "mesmo arquivo no backup do Google Drive",
  conteudo_horario: "mesmo conteúdo no mesmo segundo",
  conteudo_ordem: "mesmo conteúdo sem horário, na mesma ordem",
  analista: "decisão do analista",
};

export default function Cruzamento() {
  const q = useQuery({ queryKey: ["cruzamento"], queryFn: () => api.get<Cruzamento>("/cruzamento") });
  const c = q.data;
  const fontes = new Map((c?.fontes ?? []).map((f) => [f.id, f]));
  const [escolhido, setPar] = useState<Par | null>(null);
  // o par escolhido no mapa filtra as listas; um par que sumiu dos dados (fonte tirada do caso) deixa de valer
  const doPar = c?.pares?.find((p) => mesmoPar(escolhido, p));
  const par: Par | null = doPar ? [doPar.a, doPar.b] : null;
  const noPar = (ids: number[]) => !par || par.every((f) => ids.includes(f));
  return (
    <div className="flex h-full flex-col">
      <Cabecalho titulo="Cruzamento de fontes" sub="O que os aparelhos e backups do caso têm em comum: conversas entre eles, grupos, números e arquivos." />
      <div className="min-h-0 flex-1 overflow-y-auto p-6">
        <div className="mx-auto max-w-6xl space-y-4">
          {q.isLoading ? (
            <Carregando texto="Cruzando as fontes…" />
          ) : q.error ? (
            <div className="card border-danger/40 p-5 text-sm text-danger">{(q.error as Error).message}</div>
          ) : !c?.varias ? (
            <>
              <Vazio titulo="Uma fonte só">O caso tem uma fonte. Importe outra em Fontes de dados → Importar para cruzar os aparelhos.</Vazio>
              {c && <AvisosGoogle c={c} />}
              {pacoteTemMomentosForaDoPadrao() && <Momentos />}
            </>
          ) : (
            <>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {c.fontes.map((f) => (
                  <div key={f.id} className="card p-3">
                    <div className="flex items-center gap-2 font-medium">
                      <Smartphone className="size-4 text-accent" /> {nomeF(f, f.id)}
                    </div>
                    <div className="text-xs text-muted">
                      #{f.id} · {f.tipo === "ufdr" ? "UFDR" : f.tipo === "apple_telematico" ? "Apple" : f.tipo === "google_telematico" ? "Google" : "IPED"} ·{" "}
                      {num(f.itens)} itens
                      {f.imei ? ` · IMEI ${f.imei}` : ""}
                    </div>
                    <div className="mt-1 text-xs">
                      Titular: {f.titulares.map((t) => `${t.nome ? `${t.nome} ` : ""}${t.telefone ?? t.numero}`).join("; ") || "—"}
                    </div>
                  </div>
                ))}
              </div>
              <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
                <Kpi
                  rotulo="Entre os aparelhos"
                  valor={num(c.entre_aparelhos?.length ?? 0)}
                  detalhe="conversas de um titular com o outro"
                  icone={<ArrowLeftRight />}
                  onClick={() => irPara("s-entre")}
                />
                <Kpi
                  rotulo="Grupos em comum"
                  valor={num(c.grupos?.length ?? 0)}
                  detalhe="o mesmo grupo em mais de um aparelho"
                  icone={<MessagesSquare />}
                  tom="accent-2"
                  onClick={() => irPara("s-grupos")}
                />
                <Kpi
                  rotulo="Números em comum"
                  valor={num(c.numeros_total ?? 0)}
                  detalhe="terceiros vistos em mais de uma fonte"
                  icone={<Users />}
                  onClick={() => irPara("s-numeros")}
                />
                <Kpi
                  rotulo="Arquivos iguais"
                  valor={num(c.arquivos_total ?? 0)}
                  detalhe="o mesmo arquivo em fontes diferentes"
                  icone={<Files />}
                  onClick={() => irPara("s-arquivos")}
                />
                <Kpi
                  rotulo="Mensagens repetidas"
                  valor={num(Object.values(c.duplicatas ?? {}).reduce((a, b) => a + b, 0))}
                  detalhe="registradas por mais de uma fonte (contam uma vez)"
                  icone={<Copy />}
                  onClick={Object.keys(c.duplicatas ?? {}).length ? () => irPara("s-repetidas") : undefined}
                />
              </div>
              {c.pares && <Mapa pares={c.pares} fontes={fontes} par={par} onPar={setPar} />}
              {par && (
                <div role="status" className="card flex flex-wrap items-center gap-x-3 gap-y-1 border-accent/50 bg-accent-soft px-4 py-2 text-sm">
                  <span>
                    Mostrando só o que há em comum entre <b>{nomeF(fontes.get(par[0]), par[0])}</b> e <b>{nomeF(fontes.get(par[1]), par[1])}</b>; os Momentos
                    não são filtrados.
                  </span>
                  <button type="button" className="btn text-xs" onClick={() => setPar(null)}>
                    Mostrar todas as fontes
                  </button>
                </div>
              )}
              {!!c.emails_em_contas?.length && <EmailsEmContas lista={c.emails_em_contas} />}
              <AvisosGoogle c={c} />
              <EntreAparelhos lista={(c.entre_aparelhos ?? []).filter((d) => noPar(d.fontes))} fontes={fontes} par={par} />
              <Grupos lista={(c.grupos ?? []).filter((d) => noPar(d.fontes))} fontes={fontes} par={par} />
              <Numeros
                lista={(c.numeros ?? []).filter((n) => noPar(Object.keys(n.por_fonte).map(Number)))}
                total={doPar?.numeros ?? c.numeros_total ?? 0}
                comConversa={doPar?.numeros_com_conversa}
                fontes={fontes}
                par={par}
              />
              <Arquivos
                lista={(c.arquivos ?? []).filter((a) => noPar(a.itens.map((i) => i.fonte_id)))}
                total={doPar?.arquivos ?? c.arquivos_total ?? 0}
                fontes={fontes}
                par={par}
              />
              {!!c.mesmo_aparelho?.length && <MesmoAparelho lista={c.mesmo_aparelho} fontes={fontes} />}
              {!!Object.keys(c.duplicatas ?? {}).length && (
                <div id="s-repetidas" className="text-xs text-muted">
                  Mensagens repetidas entre as fontes (ficam no caso, cada uma com a sua origem, e contam uma vez):{" "}
                  {Object.entries(c.duplicatas ?? {})
                    .map(([k, v]) => `${num(v)} pelo ${CRITERIO[k] ?? k}`)
                    .join("; ")}
                  .
                </div>
              )}
              {pacoteTemMomentosForaDoPadrao() && <Momentos />}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
