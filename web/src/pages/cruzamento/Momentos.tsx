// Momentos fora do padrão (src/kinsight/momento.py ``momentos``): picos e silêncios coordenados entre os aparelhos
// (num caso de uma fonte, entre as conversas maiores) e horas com muitas mensagens apagadas. Cada um abre a aba
// "No mesmo momento" da Análise a partir de um item do momento, ou a conversa de cada aparelho aberta no ponto
// destacado.
import { useQuery } from "@tanstack/react-query";
import { Activity, Clock, MessageSquare } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import type { MomentoForaDoPadrao, MomentosForaDoPadrao } from "@/api/types";
import { Carregando, Segmentado } from "@/components/ui";
import { dataHora, num } from "@/lib/format";
import { emPacote, pacoteTemEmVolta } from "@/lib/pacote";
import { APARELHO } from "@/lib/preferencias";

export type Tipo = "pico" | "silencio" | "apagadas";

// Começa curto (é o último bloco da página) e cresce de 10 em 10. O teto é o do servidor (momento.py ``LIMITE_MOMENTOS``),
// que ordena por força antes de cortar.
const PRIMEIRAS = 5;
const MAIS = 10;
export const LIMITE_SERVIDOR = 50;

export const EXPLICA: Record<Tipo, string> = {
  pico: "Dois ou mais aparelhos com muito mais atividade que o normal deles no mesmo intervalo de 10 minutos (normal = média daquele aparelho no mesmo dia da semana e hora).",
  silencio:
    "Dois ou mais aparelhos que vinham ativos e pararam juntos (com até 2 h de diferença) por mais tempo que o normal deles: troca de aparelho, de aplicativo ou de chip, ou todo mundo sumindo ao mesmo tempo.",
  apagadas:
    "Horas em que metade ou mais dos itens de um aparelho foram apagados. A extração não diz quando a mensagem foi apagada, só que foi: a hora é a do envio das mensagens apagadas.",
};

export const ABRE: Record<Tipo, string> = {
  pico: "Abre a conversa no primeiro item do pico",
  silencio: "Abre a conversa no último item antes da pausa",
  apagadas: "Abre a conversa no primeiro item apagado da hora",
};

/** O que cada aparelho fez no momento, em texto curto. */
export function detalheUnidade(tipo: Tipo, u: MomentoForaDoPadrao["unidades"][number]): string {
  if (tipo === "pico") return `${num(u.itens)} itens (normal ${(u.normal ?? 0).toLocaleString("pt-BR", { maximumFractionDigits: 1 })})`;
  if (tipo === "silencio") {
    const h = u.horas ?? 0;
    return h >= 48 ? `parou por ${Math.round(h / 24)} dias` : `parou por ${Math.round(h)} h`;
  }
  return `${num(u.itens)} apagados`;
}

/** A conversa daquele aparelho aberta no item do momento (pico: 1º do bloco; silêncio: último antes da pausa). */
export function urlConversaDoMomento(u: MomentoForaDoPadrao["unidades"][number]): string | null {
  return u.conversa_id == null ? null : `/conversas/${u.conversa_id}?audio=${u.item_id}`;
}

export function urlMomento(m: MomentoForaDoPadrao): string {
  // No pacote o relacionamento está na janela de Análise (PC) ou, no celular, no Explorador no dia do momento.
  if (emPacote())
    return APARELHO === "celular"
      ? `/explorador?de=${m.inicio_local.slice(0, 10)}&ate=${m.inicio_local.slice(0, 10)}`
      : `/explorador?audio=${m.item_id}&rel=momento`;
  if (APARELHO === "celular") {
    const dia = m.inicio_local.slice(0, 10);
    return `/explorar?de=${dia}&ate=${dia}`;
  }
  return `/analise?audio=${m.item_id}&rel=momento`;
}

export const CONSULTA_DOS_MOMENTOS = {
  queryKey: ["momentos-fora-do-padrao"],
  queryFn: () => api.get<MomentosForaDoPadrao>("/momento/fora-do-padrao"),
  staleTime: 5 * 60_000,
};

export function Momentos() {
  const q = useQuery(CONSULTA_DOS_MOMENTOS);
  const [tipo, setTipo] = useState<Tipo>("pico");
  const [visiveis, setVisiveis] = useState(PRIMEIRAS);
  const d = q.data;
  const lista = d ? d[tipo] : [];
  const faltam = Math.max(0, lista.length - visiveis);
  return (
    <section className="card space-y-3 p-4">
      <div className="flex flex-wrap items-center gap-2 text-base font-semibold">
        <Activity className="size-4 text-accent" /> Momentos fora do padrão
        {d && (
          <span className="text-sm font-normal text-muted">
            entre {num(d.unidades)} {d.unidade === "fonte" ? "aparelhos" : "conversas maiores (o caso tem uma fonte só)"}
          </span>
        )}
      </div>
      {q.isLoading ? (
        <Carregando texto="Procurando picos e silêncios…" />
      ) : q.error ? (
        <div className="text-sm text-danger">{(q.error as Error).message}</div>
      ) : d ? (
        <>
          {/* no celular as três abas não cabem: rola de lado em vez de cortar a última */}
          <div className="max-w-full overflow-x-auto">
            <Segmentado<Tipo>
              valor={tipo}
              onChange={(t) => {
                setTipo(t);
                setVisiveis(PRIMEIRAS);
              }}
              opcoes={[
                { valor: "pico", rotulo: `Picos juntos (${num(d.pico.length)})` },
                { valor: "silencio", rotulo: `Silêncios juntos (${num(d.silencio.length)})` },
                { valor: "apagadas", rotulo: `Muitas apagadas (${num(d.apagadas.length)})` },
              ]}
            />
          </div>
          <div className="text-xs text-muted">
            {EXPLICA[tipo]}
            {lista.length >= LIMITE_SERVIDOR && ` A lista para nos ${LIMITE_SERVIDOR} mais fortes.`}
          </div>
          {lista.length === 0 ? (
            <div className="text-sm text-muted">Nada fora do padrão deste tipo.</div>
          ) : (
            <ul className="divide-y divide-border rounded-lg border border-border">
              {lista.slice(0, visiveis).map((m) => (
                <li
                  key={`${m.tipo}-${m.inicio_ts}-${m.unidades.map((u) => u.id).join(",")}`}
                  className="flex flex-wrap items-start gap-x-4 gap-y-1 px-3 py-2 text-sm"
                >
                  <div className="w-44 shrink-0 tabular-nums">
                    {dataHora(m.inicio_local)}
                    {m.tipo === "pico" && <span className="text-muted"> – {m.fim_local.slice(11, 16)}</span>}
                  </div>
                  <ul className="min-w-0 flex-1 space-y-0.5">
                    {m.unidades.map((u) => {
                      const conversa = urlConversaDoMomento(u);
                      return (
                        <li key={u.id} className="flex items-center gap-2">
                          <span className="min-w-0 flex-1 truncate">
                            <span className="font-medium">{u.rotulo}</span> <span className="text-muted">· {detalheUnidade(m.tipo, u)}</span>
                          </span>
                          {conversa && (
                            <Link className="btn btn-ghost shrink-0 px-2 text-xs text-accent" to={conversa} title={ABRE[m.tipo]}>
                              <MessageSquare className="size-3.5" /> abrir conversa
                            </Link>
                          )}
                        </li>
                      );
                    })}
                  </ul>
                  {(!emPacote() || pacoteTemEmVolta()) && (
                    <Link
                      className="btn btn-ghost px-2 text-xs text-accent"
                      to={urlMomento(m)}
                      title="Tudo o que aconteceu em volta deste momento, em todas as conversas e aparelhos"
                    >
                      <Clock className="size-3.5" /> o que aconteceu em volta
                    </Link>
                  )}
                </li>
              ))}
            </ul>
          )}
          {faltam > 0 && (
            <button type="button" className="btn btn-ghost text-xs text-accent" onClick={() => setVisiveis(visiveis + MAIS)}>
              Ver mais ({num(faltam)} {faltam === 1 ? "falta" : "faltam"})
            </button>
          )}
        </>
      ) : null}
    </section>
  );
}
