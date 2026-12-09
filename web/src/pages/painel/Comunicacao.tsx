import { PhoneCall, PhoneIncoming, PhoneMissed, PhoneOutgoing, Video } from "lucide-react";
import { useNavigate } from "react-router-dom";
import type { PainelComunicacao } from "@/api/types";
import EChart from "@/components/EChart";
import { Kpi } from "@/components/ui";
import { APP, data, horas, nomeConversa, num, TIPO_CONVERSA, TIPO_ITEM } from "@/lib/format";
import { cor, PALETA } from "@/lib/theme";
import { Bloco, blocos, COR_TIPO, Linha, Nada, useExplorar } from "./comum";

const rosca = (dados: { name: string; value: number }[]) => ({
  tooltip: { trigger: "item" },
  legend: { orient: "vertical", right: 0, top: "middle", type: "scroll" },
  series: [
    {
      type: "pie",
      radius: ["55%", "80%"],
      center: ["30%", "50%"],
      label: { show: false },
      itemStyle: { borderColor: cor("surface"), borderWidth: 2 },
      data: dados.map((d, i) => ({ ...d, itemStyle: { color: PALETA[i % PALETA.length] } })),
    },
  ],
});

const somaLigacoes = (d: PainelComunicacao, f: (x: PainelComunicacao["ligacoes"]["resumo"][number]) => boolean = () => true, k: "n" | "segundos" = "n") =>
  d.ligacoes.resumo.filter(f).reduce((a, x) => a + x[k], 0);

function Conversas({ d }: { d: PainelComunicacao }) {
  const nav = useNavigate();
  return (
    <Bloco titulo="Conversas mais ativas" sub="Todos os tipos de item. A cor da barra cresce com a relevância média (IA). Clique para abrir.">
      {d.conversas.length === 0 && <Nada />}
      {d.conversas.map((c) => {
        const rel = c.rel_media ?? 0;
        return (
          <button
            key={c.id}
            onClick={() => nav(`/conversas/${c.id}`)}
            className="relative flex w-full items-center gap-3 overflow-hidden rounded-lg px-2 py-1.5 text-left text-sm hover:bg-surface-2"
          >
            <div
              className="absolute inset-y-1 left-0 rounded-md"
              style={{
                width: `${(c.n / d.conversas[0].n) * 100}%`,
                background: `color-mix(in srgb, var(--rel-${Math.round(rel)}) ${12 + rel * 8}%, transparent)`,
              }}
            />
            <span className="relative w-48 truncate font-medium sm:w-60">{nomeConversa(c)}</span>
            <span className="relative hidden chip sm:inline-flex">{TIPO_CONVERSA[c.tipo] ?? c.tipo}</span>
            <span className="relative hidden min-w-0 flex-1 gap-1 md:flex">
              {(c.tipos ?? "")
                .split(",")
                .filter((t) => t && t !== "sistema")
                .map((t) => (
                  <span key={t} className="size-2 rounded-full" style={{ background: COR_TIPO[t] ?? COR_TIPO.outro }} title={TIPO_ITEM[t] ?? t} />
                ))}
            </span>
            <span className="relative flex-1 text-right text-xs text-muted md:flex-none">
              {data(c.inicio)} – {data(c.fim)}
            </span>
            {!!c.relevantes && (
              <span className="relative w-16 text-right text-[0.6875rem]" style={{ color: "var(--rel-2)" }}>
                {num(c.relevantes)} relev.
              </span>
            )}
            <span className="relative w-14 text-right font-mono text-xs tabular-nums">{num(c.n)}</span>
          </button>
        );
      })}
    </Bloco>
  );
}

function NumerosLigacoes({ d }: { d: PainelComunicacao }) {
  const soma = (f?: Parameters<typeof somaLigacoes>[1], k?: "n" | "segundos") => somaLigacoes(d, f, k);
  const total = soma();
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
      <Kpi rotulo="Ligações" valor={num(total)} detalhe={`${horas(soma(() => true, "segundos"))} no total`} icone={<PhoneCall />} />
      <Kpi
        rotulo="Feitas"
        valor={num(soma((x) => x.direcao === "feita"))}
        detalhe={`${num(soma((x) => x.direcao === "feita" && x.resultado === "atendida"))} completadas`}
        icone={<PhoneOutgoing />}
        tom="accent-2"
      />
      <Kpi
        rotulo="Recebidas"
        valor={num(soma((x) => x.direcao === "recebida"))}
        detalhe={`${num(soma((x) => x.direcao === "recebida" && x.resultado === "atendida"))} atendidas`}
        icone={<PhoneIncoming />}
        tom="accent-2"
      />
      <Kpi rotulo="Perdidas / recusadas" valor={num(soma((x) => x.resultado === "perdida" || x.resultado === "recusada"))} icone={<PhoneMissed />} tom="warn" />
      <Kpi rotulo="Chamadas de vídeo" valor={num(d.ligacoes.video)} icone={<Video />} />
    </div>
  );
}

function ContatosLigacoes({ d }: { d: PainelComunicacao }) {
  const explorar = useExplorar();
  const nav = useNavigate();
  return (
    <Bloco
      titulo="Com quem mais fala por telefone"
      sub="Ordenado pelo tempo de conversa. Clique para abrir."
      acoes={
        <button className="btn px-2 py-1 text-xs" onClick={() => explorar({ itens: "ligacao" })}>
          Ver todas as ligações
        </button>
      }
    >
      <div className="grid gap-x-6 lg:grid-cols-2">
        {d.ligacoes.contatos.map((c) => (
          <Linha
            key={c.conversa_id}
            rotulo={c.conversa}
            valor={c.n}
            max={Math.max(...d.ligacoes.contatos.map((x) => x.n))}
            detalhe={`${horas(c.segundos)} · ${c.feitas}↗ ${c.recebidas}↙`}
            cor="color-mix(in srgb, #34d399 18%, transparent)"
            onClick={() => nav(`/conversas/${c.conversa_id}`)}
          />
        ))}
      </div>
    </Bloco>
  );
}

function Estados({ d }: { d: PainelComunicacao }) {
  const ufMax = d.uf[0]?.n ?? 1;
  return (
    <Bloco titulo="Estados (DDD)" sub="Itens de conversas com telefone brasileiro">
      {d.uf.length === 0 && <Nada />}
      <div className="max-h-[260px] overflow-y-auto">
        {d.uf.map((u) => (
          <Linha key={u.uf} rotulo={u.uf} valor={u.n} max={ufMax} detalhe={`${num(u.conversas)} conv.`} />
        ))}
      </div>
    </Bloco>
  );
}

function TiposConversa({ d }: { d: PainelComunicacao }) {
  return (
    <Bloco titulo="Tipos de conversa">
      <EChart opcao={rosca(d.tipos_conversa.map((t) => ({ name: TIPO_CONVERSA[t.tipo] ?? t.tipo, value: t.n }))) as never} altura={200} />
    </Bloco>
  );
}

function Aplicativos({ d }: { d: PainelComunicacao }) {
  return (
    <Bloco titulo="Aplicativos">
      <EChart opcao={rosca(d.apps.map((a) => ({ name: APP[a.app] ?? a.app, value: a.n }))) as never} altura={200} />
    </Bloco>
  );
}

const comLigacoes = (d: PainelComunicacao) => somaLigacoes(d) > 0;

export const BLOCOS_COMUNICACAO = blocos<PainelComunicacao>("comunicacao", [
  { id: "comunicacao-conversas", rotulo: "Conversas mais ativas", largura: 6, el: Conversas },
  { id: "comunicacao-ligacoes", rotulo: "Números das ligações", largura: 6, mostrar: comLigacoes, el: NumerosLigacoes },
  { id: "comunicacao-telefone", rotulo: "Com quem mais fala por telefone", largura: 6, mostrar: comLigacoes, el: ContatosLigacoes },
  { id: "comunicacao-uf", rotulo: "Estados (DDD)", largura: 2, el: Estados },
  { id: "comunicacao-tipos", rotulo: "Tipos de conversa", largura: 2, el: TiposConversa },
  { id: "comunicacao-apps", rotulo: "Aplicativos", largura: 2, el: Aplicativos },
]);
