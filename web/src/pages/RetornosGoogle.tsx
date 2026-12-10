import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, FileText, Info, Smartphone } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import type { ConsultaGoogle, RetornosGoogle as Retornos } from "@/api/types";
import { CertidaoGoogle } from "@/components/CertidaoGoogle";
import { Cabecalho } from "@/components/Layout";
import { Carregando, Erro, Vazio } from "@/components/ui";
import { num } from "@/lib/format";

const RESULTADO: Record<ConsultaGoogle["resultado"], string> = {
  com_registros: "com registros",
  sem_registros: "sem registros",
  nao_localizado: "não localizado",
};
const TIPO: Record<string, string> = { imei: "IMEI", email: "E-mail", android_id: "Android ID", conta: "Conta", outro: "Outro" };

const dia = (v: string | null | undefined) => (v ? v.slice(0, 10).split("-").reverse().join("/") : "—");

function Oficios({ d }: { d: Retornos }) {
  return (
    <div className="grid gap-3 lg:grid-cols-2" data-testid="oficios-google">
      {d.retornos.map((o) => (
        <div key={o.id} className="card p-4 text-sm">
          <div className="font-medium break-all">{o.rotulo}</div>
          <div className="text-xs text-muted">
            Ref. interna {o.ref_interna}
            {o.autos ? ` · autos ${o.autos}` : ""} · carta de {dia(o.data_carta)}
          </div>
          <div className="text-xs text-muted">
            Período pedido: {dia(o.inicio)} a {dia(o.fim)} (UTC)
          </div>
          <div className="mt-1 text-xs">
            {num(o.consultas)} identificadores · {num(o.arquivos)} zips internos
            {o.hashes_carta != null ? ` · ${num(o.hashes_carta)} hashes na carta` : ""}
          </div>
          {o.nao_localizados.length > 0 && (
            <div className="mt-1 text-xs break-all text-warn">Sem localização, segundo a carta: {o.nao_localizados.join(", ")}</div>
          )}
        </div>
      ))}
    </div>
  );
}

function Vinculo({ c }: { c: ConsultaGoogle }) {
  if (c.resultado === "nao_localizado") return <span className="text-faint">sem aparelho</span>;
  if (!c.fonte_id) return <span className="text-faint">sem conta no caso</span>;
  return (
    <Link to="/fontes" className="text-accent hover:underline" title={c.fonte_rotulo ?? undefined}>
      {c.email ?? `fonte #${c.fonte_id}`} (fonte #{c.fonte_id})
    </Link>
  );
}

function Tabela({ itens }: { itens: ConsultaGoogle[] }) {
  return (
    <div className="card overflow-x-auto">
      <table className="w-full min-w-[720px] text-left text-sm" data-testid="consultas-google">
        <thead className="text-xs text-muted">
          <tr>
            <th className="p-2">Identificador</th>
            <th className="p-2">Android ID</th>
            <th className="p-2">Ofício</th>
            <th className="p-2">Resultado</th>
            <th className="p-2">Vínculo</th>
            <th className="p-2">No caso</th>
          </tr>
        </thead>
        <tbody>
          {itens.map((c) => (
            <tr key={c.id} className="border-t border-border align-top">
              <td className="p-2 break-all">
                <span className="chip mr-1.5">{TIPO[c.tipo] ?? c.tipo}</span>
                <span className="font-mono text-xs">{c.valor}</span>
                {c.preservado != null && <span className="ml-1.5 inline-block text-xs whitespace-nowrap text-muted">preservado {c.preservado}</span>}
              </td>
              <td className="p-2 font-mono text-xs break-all">{c.android_id ?? "—"}</td>
              <td className="p-2 text-xs break-words">{c.oficio}</td>
              <td className="p-2">
                <span className={c.resultado === "com_registros" ? "chip text-ok" : c.resultado === "nao_localizado" ? "chip text-warn" : "chip text-faint"}>
                  {RESULTADO[c.resultado]}
                </span>
              </td>
              <td className="p-2 text-xs">
                <Vinculo c={c} />
                {c.caminho.length > 1 && <div className="text-muted">{c.caminho.map(([v, t]) => `${t} ${v}`).join(" → ")}</div>}
              </td>
              <td className="p-2 text-xs">
                {c.ufdr.map((u) => (
                  <div key={u.fonte_id} className="font-medium text-warn" title="O mesmo IMEI (14 primeiros dígitos) do aparelho extraído: aviso, não junção">
                    aparelho extraído em {u.rotulo ?? `fonte #${u.fonte_id}`}
                    {u.modelo ? ` (${u.modelo})` : ""}
                  </div>
                ))}
                {c.citado ? (
                  <Link to={`/explorar?identificador=imei:${c.citado.valor}`} className="text-accent hover:underline">
                    citado em {num(c.citado.itens)} {c.citado.itens === 1 ? "item" : "itens"}
                  </Link>
                ) : (
                  !c.ufdr.length && <span className="text-faint">{c.tipo === "imei" ? "não citado" : "—"}</span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Retornos de dados cadastrais do Google: os ofícios e o que foi consultado (aparelhos por IMEI, contas por e-mail). */
export default function RetornosGoogle() {
  const { data, isLoading, error } = useQuery({ queryKey: ["google-retornos"], queryFn: () => api.get<Retornos>("/google/retornos") });
  const [tipo, setTipo] = useState("");
  const [resultado, setResultado] = useState("");
  const [oficio, setOficio] = useState("");
  const [texto, setTexto] = useState("");
  const [certidao, setCertidao] = useState(false);
  const itens = useMemo(() => {
    const t = texto.trim().toLowerCase();
    return (data?.consultas ?? []).filter(
      (c) =>
        (!tipo || c.tipo === tipo) &&
        (!resultado || c.resultado === resultado) &&
        (!oficio || c.oficio === oficio) &&
        (!t || [c.valor, c.android_id, c.email, c.gaia].some((x) => x?.toLowerCase().includes(t))),
    );
  }, [data, tipo, resultado, oficio, texto]);
  return (
    <div className="flex h-full flex-col">
      <Cabecalho titulo="Retornos do Google" sub="Ofícios de dados cadastrais e os aparelhos e contas que foram consultados.">
        {!!data?.retornos.length && (
          <button type="button" className="btn btn-primary" onClick={() => setCertidao(true)}>
            <FileText className="size-4" /> Certidão de recebimento
          </button>
        )}
        <Link to="/fontes" className="btn">
          <ArrowLeft className="size-4" /> Fontes
        </Link>
      </Cabecalho>
      {certidao && <CertidaoGoogle onClose={() => setCertidao(false)} />}
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-6">
        {error ? (
          <Erro erro={error} />
        ) : isLoading || !data ? (
          <Carregando />
        ) : !data.retornos.length ? (
          <Vazio titulo="Nenhum retorno de dados cadastrais">Importe a pasta do retorno do Google (uma subpasta por ofício) em Importar dados › Google.</Vazio>
        ) : (
          <>
            {data.indicios.length > 0 && (
              <div className="space-y-1 rounded-xl border border-accent/30 bg-accent-soft p-3">
                <div className="text-sm font-medium">Indícios nos pedidos</div>
                {data.indicios.map((i) => (
                  <div key={i} className="flex items-start gap-2 text-xs break-all">
                    <Info className="mt-0.5 size-3.5 shrink-0 text-accent" /> {i}
                  </div>
                ))}
              </div>
            )}
            <Oficios d={data} />
            <div className="flex items-center gap-2 text-sm font-medium">
              <Smartphone className="size-4 text-accent" /> Aparelhos e contas consultados ({num(itens.length)})
            </div>
            <div className="flex flex-wrap gap-2">
              <select className="input" value={tipo} onChange={(e) => setTipo(e.target.value)} aria-label="Tipo">
                <option value="">Todos os tipos</option>
                {[...new Set(data.consultas.map((c) => c.tipo))].sort().map((t) => (
                  <option key={t} value={t}>
                    {TIPO[t] ?? t}
                  </option>
                ))}
              </select>
              <select className="input" value={resultado} onChange={(e) => setResultado(e.target.value)} aria-label="Resultado">
                <option value="">Todos os resultados</option>
                {Object.entries(RESULTADO).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </select>
              <select className="input max-w-full" value={oficio} onChange={(e) => setOficio(e.target.value)} aria-label="Ofício">
                <option value="">Todos os ofícios</option>
                {data.retornos.map((o) => (
                  <option key={o.id} value={o.rotulo}>
                    {o.rotulo}
                  </option>
                ))}
              </select>
              <input
                className="input min-w-0 flex-1 basis-48"
                placeholder="IMEI, Android ID ou e-mail"
                value={texto}
                onChange={(e) => setTexto(e.target.value)}
              />
            </div>
            {itens.length ? <Tabela itens={itens} /> : <div className="text-sm text-muted">Nenhum identificador com este filtro.</div>}
          </>
        )}
      </div>
    </div>
  );
}
