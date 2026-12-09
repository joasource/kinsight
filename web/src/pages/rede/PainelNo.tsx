import { useQuery } from "@tanstack/react-query";
import { Crosshair, Route, Phone, ShieldCheck, UserRound } from "lucide-react";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import type { AparelhoRede, ArestaRede, IdentidadeRede, NoRede } from "@/api/types";
import { type EstadoConta, SecaoAparelho, paramContas, useEscolhaRede } from "./Aparelhos";
import { PapelIA } from "./IA";
import { Carregando } from "@/components/ui";
import { num } from "@/lib/format";
import { emPacote, pacoteTemIaDaRede } from "@/lib/pacote";
import { CAMADAS, ChipConversa, Gaveta, Kpi, LIMIAR_FRONTEIRA, NOS, PROVA, chaveAresta, corComunidade, tipoNo, traco } from "./comum";

export function PainelNo({
  no,
  aparelho,
  onJuntar,
  onConta,
  arestas,
  nome,
  onAresta,
  onCaminho,
  focado,
  onFoco,
  onComunidade,
  onPar,
  onFechar,
}: {
  no: NoRede;
  aparelho?: AparelhoRede; // o aparelho de que o titular é (ou é uma das contas)
  onJuntar: (fonte: number, junto: boolean) => void;
  onConta: (fonte: number, contaId: number, estado: EstadoConta) => void;
  arestas: ArestaRede[];
  nome: (id: string) => string;
  onAresta: (e: ArestaRede) => void;
  onCaminho: () => void;
  focado: 1 | 2 | null;
  onFoco: (saltos: 1 | 2 | null) => void;
  onComunidade: (id: number) => void;
  onPar: (a: string, b: string) => void;
  onFechar: () => void;
}) {
  const pessoa = no.tipo === "pessoa" || no.tipo === "titular";
  const contas = paramContas(useEscolhaRede().contas);
  const { data: ident } = useQuery({
    queryKey: ["rede-identidade", no.id, contas],
    queryFn: () => api.get<IdentidadeRede>("/rede/identidade", { no: no.id, contas }),
    enabled: pessoa && !emPacote(),
  });
  const ordenadas = [...arestas].sort((a, b) => (a.camada === "membro" ? 1 : 0) - (b.camada === "membro" ? 1 : 0) || b.n - a.n);
  return (
    <Gaveta onFechar={onFechar}>
      <div className="label">{NOS[tipoNo(no)].rotulo}</div>
      <div className="mt-1 pr-6 text-lg font-semibold">{no.label}</div>
      {no.tipo === "grupo" && <div className="font-mono text-[0.6875rem] text-faint">{no.id.slice(2)}</div>}
      {no.tipo === "financeiro" && <div className="font-mono text-xs text-muted">{no.documento}</div>}
      {no.tipo === "citado" && (
        <div className="mt-2 rounded-lg border border-dashed border-warn/60 p-2 text-xs text-muted">
          Nome que a IA encontrou nas mensagens, ainda sem pessoa identificada.{" "}
          <Link to="/pessoas?aba=nao" className="text-accent hover:underline">
            Identificar em Pessoas
          </Link>{" "}
          — ligado a uma pessoa, as citações passam a apontar para ela.
        </div>
      )}
      {no.entidade_id != null && (
        <Link to={`/pessoas?id=${no.entidade_id}`} className="mt-1 inline-flex items-center gap-1 text-xs text-accent hover:underline">
          <UserRound className="size-3.5" /> Ver o perfil da pessoa
        </Link>
      )}
      {no.sugestao && (
        <div className="mt-2 rounded-lg border border-dashed border-border p-2 text-xs text-muted">
          Sugestão ainda não confirmada: <b className="text-text">{no.sugestao.nome}</b>.{" "}
          <Link to={`/pessoas?id=${no.sugestao.entidade_id}`} className="text-accent hover:underline">
            Revisar
          </Link>{" "}
          — confirmada, ela passa a juntar os números dessa pessoa num nó só.
        </div>
      )}
      {aparelho && <SecaoAparelho aparelho={aparelho} onJuntar={onJuntar} onConta={onConta} />}
      {(pessoa || no.tipo === "grupo") && (
        <div className="mt-3 grid grid-cols-2 gap-2">
          <Kpi rotulo="Vínculos" valor={num(no.grau)} />
          <Kpi rotulo="Itens" valor={num(no.itens)} />
          <Kpi rotulo="Ligações" valor={num(no.ligacoes)} />
          <Kpi
            rotulo="Intermediação"
            valor={no.intermediacao.toFixed(3)}
            dica="Quanto a pessoa está no caminho entre outras: alta = ponte entre grupos que não se falam diretamente."
          />
        </div>
      )}
      {no.comunidade != null && (
        <button type="button" className="chip mt-2 hover:border-accent" onClick={() => onComunidade(no.comunidade!)}>
          <span className="size-2.5 rounded-full" style={{ background: corComunidade(no.comunidade) }} />
          Comunidade {no.comunidade}
        </button>
      )}
      {no.comunidade != null && no.estabilidade != null && no.estabilidade < LIMIAR_FRONTEIRA && (
        <span
          className="chip ml-1 mt-2 text-warn"
          title={`Em outras rodadas do método, esta pessoa ficou com os mesmos colegas da comunidade ${no.comunidade} só ${Math.round(no.estabilidade * 100)}% das vezes: a comunidade dela é uma escolha do algoritmo, não um fato.`}
        >
          Fronteira · {Math.round(no.estabilidade * 100)}%
        </span>
      )}
      {no.tipo !== "conteudo" && (
        <button type="button" className="chip ml-1 mt-2 hover:border-accent" onClick={onCaminho}>
          <Route className="size-3" /> Caminho até…
        </button>
      )}
      {no.tipo !== "conteudo" && (
        <div className="mt-2 flex items-center gap-1 text-xs text-muted" title="Mostra só esta pessoa e quem está a até 1 ou 2 passos dela">
          <Crosshair className="size-3.5" /> Rede só desta pessoa:
          {([1, 2] as const).map((n) => (
            <button
              type="button"
              key={n}
              className={`chip px-1.5 py-0 ${focado === n ? "border-accent text-accent" : "hover:border-accent"}`}
              onClick={() => onFoco(focado === n ? null : n)}
            >
              {n} {n === 1 ? "passo" : "passos"}
            </button>
          ))}
        </div>
      )}
      {(no.fontes?.length ?? 0) > 1 && <div className="mt-2 text-xs text-muted">Aparece em {no.fontes!.length} fontes do caso.</div>}
      {pessoa && emPacote() && <IdentidadePacote no={no} arestas={arestas} />}
      {pessoa && !emPacote() && (
        <>
          <div className="label mb-1.5 mt-4 flex items-center gap-1">
            <ShieldCheck className="size-3.5" /> Por que é uma pessoa só
          </div>
          {!ident ? (
            <Carregando />
          ) : (
            <div className="space-y-1">
              {ident.provas.map((p, i) => (
                <div key={i} className="rounded-lg bg-surface-2 px-2.5 py-1.5 text-sm">
                  <span className="label mr-1.5">{PROVA[p.tipo] ?? p.tipo}</span>
                  {p.texto}
                  {p.detalhe && <div className="text-[0.6875rem] text-faint">{p.detalhe}</div>}
                </div>
              ))}
              {ident.provas.length === 0 && <div className="text-xs text-faint">Só o identificador da conversa.</div>}
            </div>
          )}
        </>
      )}
      {(pessoa || no.tipo === "citado") && pacoteTemIaDaRede() && <PapelIA key={no.id} no={no.id} onPar={onPar} />}
      <div className="label mb-1.5 mt-4">Vínculos ({ordenadas.length})</div>
      <div className="space-y-0.5">
        {ordenadas.map((e) => {
          const outro = e.source === no.id ? e.target : e.source;
          return (
            <button
              type="button"
              key={chaveAresta(e)}
              className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-sm hover:bg-surface-2"
              title={CAMADAS[e.camada].rotulo}
              onClick={() => onAresta(e)}
            >
              <span className="w-3.5 shrink-0" style={traco(e.camada)} />
              <span className="flex-1 truncate">{nome(outro)}</span>
              {e.ligacoes > 0 && (
                <span className="flex items-center gap-0.5 font-mono text-[0.6875rem] text-faint">
                  <Phone className="size-3" />
                  {e.ligacoes}
                </span>
              )}
              {e.origem === "ia" && <span className="chip px-1 py-0 text-[0.625rem] text-warn">IA</span>}
              <span className="font-mono text-xs text-muted">{e.camada === "membro" ? (e.saiu ? "ex-membro" : e.admin ? "admin" : "membro") : num(e.n)}</span>
            </button>
          );
        })}
      </div>
    </Gaveta>
  );
}

/** O que o pacote diz sobre quem é o nó: os telefones e as conversas em que aparece, com link para o leitor. A identidade completa (contas,
 * voz, rosto, Pix, nomes de agenda) descreve o caso, não o recorte: fica no servidor. */
function IdentidadePacote({ no, arestas }: { no: NoRede; arestas: ArestaRede[] }) {
  const conversas = [...new Set(arestas.flatMap((e) => e.conversas))].sort((a, b) => a - b);
  return (
    <>
      {(no.telefones?.length ?? 0) > 0 && (
        <>
          <div className="label mb-1.5 mt-4 flex items-center gap-1">
            <ShieldCheck className="size-3.5" /> Telefones
          </div>
          <div className="flex flex-wrap gap-1">
            {no.telefones!.map((t) => (
              <span key={t} className="chip font-mono text-xs">
                {t}
              </span>
            ))}
          </div>
        </>
      )}
      {conversas.length > 0 && (
        <>
          <div className="label mb-1.5 mt-4">Conversas em que aparece ({conversas.length})</div>
          <div className="flex flex-wrap gap-1">
            {conversas.slice(0, 40).map((c) => (
              <ChipConversa key={c} id={c} />
            ))}
            {conversas.length > 40 && <span className="text-xs text-faint">e mais {conversas.length - 40}</span>}
          </div>
        </>
      )}
    </>
  );
}
