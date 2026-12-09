import { Crosshair, Mic, ScanFace, UserSearch } from "lucide-react";
import { useMemo } from "react";
import { Link, useNavigate } from "react-router-dom";
import { urlRosto } from "@/api/client";
import type { AlvoPainel, PainelPessoas } from "@/api/types";
import EChart from "@/components/EChart";
import { data, num } from "@/lib/format";
import { rotuloChave, TIPO_ENTIDADE } from "@/lib/llm";
import { cor } from "@/lib/theme";
import { Bloco, blocos, Linha, Nada, Sinal, useExplorar } from "./comum";

function MiniRede({ rede }: { rede: PainelPessoas["rede"] }) {
  const nav = useNavigate();
  const opcao = useMemo(() => {
    const max = Math.max(1, ...rede.arestas.map((a) => a.n));
    const cores = { alvo: cor("danger"), conta: cor("accent"), contato: cor("muted") };
    return {
      tooltip: {
        formatter: (p: { dataType: string; data: { name?: string; value?: number } }) =>
          p.dataType === "edge" ? `${num(p.data.value ?? 0)} itens` : p.data.name,
      },
      series: [
        {
          type: "graph",
          layout: "force",
          roam: true,
          draggable: true,
          force: { repulsion: 220, edgeLength: [60, 140] },
          label: { show: true, position: "right", color: cor("text"), fontSize: 11 },
          data: rede.nos.map((n) => ({
            id: n.id,
            name: n.label,
            symbolSize: n.tipo === "alvo" ? 26 : n.tipo === "conta" ? 18 : 12,
            itemStyle: { color: cores[n.tipo] },
          })),
          links: rede.arestas.map((a) => ({
            source: a.source,
            target: a.target,
            value: a.n,
            conversa_id: a.conversa_id,
            lineStyle: { width: 1 + (a.n / max) * 5, color: cor("border-strong"), opacity: 0.8 },
          })),
        },
      ],
    };
  }, [rede]);
  return (
    <EChart
      opcao={opcao as never}
      altura={340}
      eventos={{
        click: (e: { dataType: string; data: { conversa_id?: number } }) =>
          e.dataType === "edge" && e.data.conversa_id && nav(`/conversas/${e.data.conversa_id}`),
      }}
    />
  );
}

function CartaoAlvo({ a }: { a: AlvoPainel }) {
  const explorar = useExplorar();
  return (
    <div className="card p-4 fade-in">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <Link to={`/pessoas?id=${a.id}`} className="flex items-center gap-1.5 font-semibold hover:text-accent">
            <Crosshair className="size-4 text-danger" /> <span className="truncate">{a.nome}</span>
          </Link>
          <div className="truncate text-xs text-muted">{a.telefones.join(" · ") || TIPO_ENTIDADE[a.tipo] || a.tipo}</div>
        </div>
        <button className="btn btn-ghost px-2 py-1 text-xs" onClick={() => explorar({ entidade: String(a.id) })}>
          {num(a.n)} itens
        </button>
      </div>
      <div className="mt-3 grid grid-cols-3 gap-2 text-center">
        <div>
          <div className="font-mono text-lg tabular-nums">{num(a.conversas)}</div>
          <div className="text-[0.6875rem] text-muted">conversas</div>
        </div>
        <div>
          <div className="font-mono text-lg tabular-nums" style={{ color: a.relevantes ? "var(--rel-2)" : undefined }}>
            {num(a.relevantes ?? 0)}
          </div>
          <div className="text-[0.6875rem] text-muted">relevantes</div>
        </div>
        <div>
          <div className="text-xs tabular-nums">{data(a.inicio)}</div>
          <div className="text-xs tabular-nums">{data(a.fim)}</div>
        </div>
      </div>
      {a.categorias.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-1">
          {a.categorias.map((c) => (
            <button key={c.categoria} className="chip hover:border-accent" onClick={() => explorar({ entidade: String(a.id), categoria: c.categoria })}>
              {rotuloChave(c.categoria)} · {num(c.n)}
            </button>
          ))}
        </div>
      )}
      <div className="mt-3 space-y-0.5 text-xs text-muted">
        {a.vozes.map((v) => (
          <Link key={v.id} to={`/vozes?voz=${v.id}`} className="flex items-center gap-1.5 hover:text-text">
            <Mic className="size-3" /> {v.rotulo} confirmada · {num(v.n_audios)} áudios
          </Link>
        ))}
        {(a.rostos ?? []).map((r) => (
          <Link key={r.id} to={`/rostos?grupo=${r.id}`} className="flex items-center gap-1.5 hover:text-text">
            {r.capa_id != null ? (
              <img src={urlRosto(r.capa_id)} alt="" className="size-5 rounded object-cover" loading="lazy" />
            ) : (
              <ScanFace className="size-3" />
            )}
            {r.rotulo} confirmado · {num(r.n_arquivos)} arquivos
          </Link>
        ))}
        {a.pix.map((p) => (
          <div key={p.numero + p.cpf_cnpj}>
            PIX: {p.nome ?? "—"} · <span className="font-mono">{p.cpf_cnpj}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function Alvos({ d }: { d: PainelPessoas }) {
  return d.alvos.length > 0 ? (
    <div className="grid gap-3 md:grid-cols-2 2xl:grid-cols-3">
      {d.alvos.map((a) => (
        <CartaoAlvo key={a.id} a={a} />
      ))}
    </div>
  ) : (
    <div className="card flex flex-wrap items-center gap-3 p-4 text-sm text-muted">
      <Crosshair className="size-5 text-faint" />
      <span className="flex-1">
        Nenhuma pessoa marcada como <b>alvo</b>. Marque os investigados em Pessoas (ou descreva-os no briefing do caso) para ver aqui um cartão de cada um.
      </span>
      <Link to="/pessoas" className="btn">
        Abrir Pessoas
      </Link>
    </div>
  );
}

function Fila({ d }: { d: PainelPessoas }) {
  const nav = useNavigate();
  return (
    <Bloco titulo="Fila de identificação" sub="Decisões pendentes do analista" todoCaso>
      <div className="grid grid-cols-2 gap-2 lg:grid-cols-3">
        <Sinal rotulo="Pessoas sugeridas" valor={d.fila.pessoas_sugeridas} tom="warn" onClick={() => nav("/pessoas?aba=sugestoes")} />
        <Sinal rotulo="Identificações sugeridas" valor={d.fila.resolucoes_sugeridas} tom="warn" onClick={() => nav("/pessoas?aba=sugestoes")} />
        <Sinal rotulo="Vozes sem identidade" valor={d.fila.vozes_sem_identidade} tom="muted" onClick={() => nav("/vozes")} />
        <Sinal rotulo="Sugestões de voz" valor={d.fila.sugestoes_voz} tom="warn" onClick={() => nav("/vozes")} />
        {d.fila.rostos_sem_identidade != null && (
          <Sinal rotulo="Rostos sem identidade" valor={d.fila.rostos_sem_identidade} tom="muted" onClick={() => nav("/rostos")} />
        )}
        {d.fila.sugestoes_rosto != null && <Sinal rotulo="Sugestões de rosto" valor={d.fila.sugestoes_rosto} tom="warn" onClick={() => nav("/rostos")} />}
      </div>
    </Bloco>
  );
}

function PorVolume({ d }: { d: PainelPessoas }) {
  const nav = useNavigate();
  return (
    <Bloco titulo="Interlocutores mais frequentes" sub="Conversas individuais, por volume de itens">
      {d.por_volume.length === 0 && <Nada />}
      {d.por_volume.map((c) => (
        <Linha
          key={c.id}
          rotulo={c.conversa}
          valor={c.n}
          max={d.por_volume[0]?.n ?? 1}
          detalhe={c.relevantes ? <span style={{ color: "var(--rel-2)" }}>{num(c.relevantes)} relev.</span> : c.uf}
          onClick={() => nav(`/conversas/${c.id}`)}
        />
      ))}
    </Bloco>
  );
}

function PorRelevancia({ d }: { d: PainelPessoas }) {
  const nav = useNavigate();
  return (
    <Bloco titulo="Interlocutores mais relevantes" sub="Peso maior para itens de relevância alta: quem fala pouco, mas fala coisa grave">
      {d.por_relevancia.length === 0 && <Nada texto="Nenhum item relevante (rode a classificação por IA)." />}
      {d.por_relevancia.map((c) => (
        <Linha
          key={c.id}
          rotulo={c.conversa}
          valor={c.relevantes ?? 0}
          max={d.por_relevancia[0]?.relevantes ?? 1}
          cor="color-mix(in srgb, var(--rel-3) 18%, transparent)"
          detalhe={`${num(c.graves ?? 0)} altas · ${num(c.n)} itens`}
          onClick={() => nav(`/conversas/${c.id}`)}
        />
      ))}
    </Bloco>
  );
}

function RedeAlvos({ d }: { d: PainelPessoas }) {
  return (
    <Bloco
      titulo="Rede dos alvos"
      sub="Alvos, as contas em que aparecem e seus principais interlocutores. Clique numa ligação para abrir a conversa."
      todoCaso
      acoes={
        <Link to="/rede" className="btn px-2 py-1 text-xs">
          Rede completa
        </Link>
      }
    >
      {d.rede.nos.length === 0 ? <Nada texto="Sem alvos com telefone confirmado." /> : <MiniRede rede={d.rede} />}
    </Bloco>
  );
}

function Vinculos({ d }: { d: PainelPessoas }) {
  const nav = useNavigate();
  return (
    <Bloco titulo="Pessoas do caso com mais vínculos" sub="Citações confirmadas + conversas" todoCaso>
      {d.entidades.length === 0 && <Nada texto="Nenhuma pessoa cadastrada." />}
      {d.entidades.map((e) => (
        <Linha
          key={e.id}
          rotulo={
            <span className="flex items-center gap-1.5">
              {e.alvo && <Crosshair className="size-3 text-danger" />}
              {e.nome}
            </span>
          }
          valor={e.n_citacoes + e.n_conversas}
          max={(d.entidades[0]?.n_citacoes ?? 0) + (d.entidades[0]?.n_conversas ?? 0) || 1}
          detalhe={TIPO_ENTIDADE[e.tipo] ?? e.tipo}
          onClick={() => nav(`/pessoas?id=${e.id}`)}
        />
      ))}
    </Bloco>
  );
}

function Citados({ d }: { d: PainelPessoas }) {
  return (
    <Bloco titulo="Mais citados nas conversas" sub="Menções extraídas pela IA (antes da identificação). Clique para buscar.">
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        {(["pessoa", "empresa", "veiculo", "local"] as const).map((t) => (
          <div key={t}>
            <div className="label mb-1 flex items-center gap-1.5 px-2">
              <UserSearch className="size-3" /> {TIPO_ENTIDADE[t]}
            </div>
            {!d.citados[t]?.length && <div className="px-2 text-xs text-faint">—</div>}
            {d.citados[t]?.map((c) => (
              <BuscaLinha key={c.valor} valor={c.valor} n={c.n} max={d.citados[t][0].n} />
            ))}
          </div>
        ))}
      </div>
    </Bloco>
  );
}

export const BLOCOS_PESSOAS = blocos<PainelPessoas>("pessoas", [
  { id: "pessoas-alvos", rotulo: "Cartões dos alvos", largura: 6, el: Alvos },
  { id: "pessoas-fila", rotulo: "Fila de identificação", largura: 6, el: Fila },
  { id: "pessoas-volume", rotulo: "Interlocutores mais frequentes", largura: 3, el: PorVolume },
  { id: "pessoas-relevancia", rotulo: "Interlocutores mais relevantes", largura: 3, el: PorRelevancia },
  { id: "pessoas-rede", rotulo: "Rede dos alvos", largura: 4, el: RedeAlvos },
  { id: "pessoas-vinculos", rotulo: "Pessoas do caso com mais vínculos", largura: 2, el: Vinculos },
  { id: "pessoas-citados", rotulo: "Mais citados nas conversas", largura: 6, el: Citados },
]);

function BuscaLinha({ valor, n, max }: { valor: string; n: number; max: number }) {
  const explorar = useExplorar();
  return <Linha rotulo={valor} valor={n} max={max} onClick={() => explorar({ q: `"${valor}"` })} />;
}
