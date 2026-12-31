import { dataHora, num, tamanho } from "@/lib/format";
import type { PainelAtividadeAparelho } from "@/api/types";
import { DIAS, nomeApp } from "./rotulos";

const dia = (d: string | null) => (d ? d.split("-").reverse().join("/") : "—");

export function Cartoes({ r }: { r: PainelAtividadeAparelho["resumo"] }) {
  const itens = [
    { rotulo: "Aberturas de app", valor: num(r.aberturas), nota: "registro de uso do aparelho" },
    {
      rotulo: "Ligou e desligou",
      valor: num(r.energia),
      nota: r.ultimo_desligamento ? `último desligamento: ${dia(r.ultimo_desligamento)}` : "sem desligamentos",
    },
    {
      rotulo: "Janelas de rede",
      valor: num(r.janelas_rede),
      nota: r.redes_wifi === 1 ? "1 rede Wi-Fi conhecida" : `${num(r.redes_wifi)} redes Wi-Fi conhecidas`,
    },
    { rotulo: "Conexões", valor: num(r.conexoes), nota: "Bluetooth e dispositivos" },
    { rotulo: "Notificações", valor: num(r.notificacoes), nota: `período: ${dia(r.inicio)} a ${dia(r.fim)}` },
  ];
  return (
    <div className="grid grid-cols-[repeat(auto-fit,minmax(11rem,1fr))] gap-3">
      {itens.map((k) => (
        <div key={k.rotulo} className="card p-3">
          <div className="text-xs text-muted">{k.rotulo}</div>
          <div className="text-2xl font-semibold tabular-nums">{k.valor}</div>
          <div className="text-xs text-muted">{k.nota}</div>
        </div>
      ))}
    </div>
  );
}

/** Aberturas de app por dia da semana e hora (no fuso do caso). A cor é a contagem em relação ao máximo da grade. */
export function MapaDeCalor({ mapa }: { mapa: number[][] }) {
  const max = Math.max(1, ...mapa.flat());
  return (
    <div className="overflow-x-auto">
      <div className="min-w-[36rem] space-y-0.5" role="img" aria-label="Aberturas de app por dia da semana e hora do dia">
        <div className="grid grid-cols-[2.5rem_repeat(24,minmax(0,1fr))] gap-0.5 text-[0.6875rem] text-muted">
          <span />
          {Array.from({ length: 24 }, (_, h) => (
            <span key={h} className="text-center">
              {h % 3 === 0 ? h : ""}
            </span>
          ))}
        </div>
        {mapa.map((linha, i) => (
          <div key={DIAS[i]} className="grid grid-cols-[2.5rem_repeat(24,minmax(0,1fr))] gap-0.5">
            <span className="self-center text-xs text-muted">{DIAS[i]}</span>
            {linha.map((n, h) => (
              <span
                key={h}
                title={`${DIAS[i]} ${h}h: ${n} aberturas`}
                className="h-5 rounded-sm bg-surface-3"
                style={n ? { backgroundColor: `color-mix(in srgb, var(--accent) ${Math.round(18 + (n / max) * 82)}%, transparent)` } : undefined}
              />
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}

export function Apps({ apps, onApp, ativo }: { apps: PainelAtividadeAparelho["apps"]; onApp: (a: string) => void; ativo: string }) {
  const max = Math.max(1, ...apps.map((a) => a.aberturas));
  if (!apps.length) return <div className="text-sm text-muted">Nenhum app com registro.</div>;
  return (
    <ul className="space-y-2">
      {apps.map((a) => (
        <li key={a.app}>
          <button type="button" onClick={() => onApp(ativo === a.app ? "" : a.app)} className="block w-full text-left" aria-pressed={ativo === a.app}>
            <div className="flex justify-between gap-2 text-sm">
              <span className={ativo === a.app ? "font-semibold text-accent" : ""}>{nomeApp(a.app)}</span>
              <span className="text-muted tabular-nums">
                {num(a.aberturas)} {a.aberturas === 1 ? "abertura" : "aberturas"} ·{" "}
                {tamanho(a.bytes_rx === null && a.bytes_tx === null ? null : (a.bytes_rx ?? 0) + (a.bytes_tx ?? 0))}
              </span>
            </div>
            <div className="mt-1 h-2 rounded bg-surface-3">
              <div className="h-2 rounded bg-accent" style={{ width: `${(a.aberturas / max) * 100}%` }} />
            </div>
          </button>
        </li>
      ))}
    </ul>
  );
}

export function Rede({ rede }: { rede: PainelAtividadeAparelho["rede"] }) {
  if (!rede.length) return <div className="text-sm text-muted">Sem janelas de tráfego.</div>;
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[30rem] text-sm">
        <thead className="text-left text-xs text-muted">
          <tr>
            <th className="py-1 pr-2 font-medium">App</th>
            <th className="px-2 font-medium">Rede</th>
            <th className="px-2 text-right font-medium">Recebido</th>
            <th className="px-2 text-right font-medium">Enviado</th>
            <th className="pl-2 font-medium">Modo</th>
          </tr>
        </thead>
        <tbody>
          {rede.map((r, i) => (
            <tr key={i} className="border-t border-border/60">
              <td className="py-1.5 pr-2">{nomeApp(r.app)}</td>
              <td className="px-2">
                {r.rede ?? "—"}
                {r.roaming && <span className="chip ml-1.5 text-[0.6875rem]">roaming</span>}
              </td>
              <td className="px-2 text-right tabular-nums">{tamanho(r.bytes_rx)}</td>
              <td className="px-2 text-right tabular-nums">{tamanho(r.bytes_tx)}</td>
              <td className="pl-2 text-muted">{r.modo ?? "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Lacunas({
  lacunas,
  fontes,
  minimo,
  onMinimo,
}: {
  lacunas: PainelAtividadeAparelho["lacunas"];
  fontes: PainelAtividadeAparelho["fontes"];
  minimo: string;
  onMinimo: (h: string) => void;
}) {
  const horas = (h: number) => (h >= 48 ? `${Math.floor(h / 24)} dias ${Math.round(h % 24)} h` : `${h.toLocaleString("pt-BR")} h`);
  return (
    <div>
      <label className="flex items-center gap-2 text-xs text-muted">
        Intervalos sem registro de uso de
        <select className="input w-auto py-1" value={minimo || "6"} onChange={(e) => onMinimo(e.target.value === "6" ? "" : e.target.value)}>
          {[3, 6, 12, 24, 48].map((h) => (
            <option key={h} value={h}>
              {h} h
            </option>
          ))}
        </select>
        ou mais
      </label>
      {!lacunas.length ? (
        <div className="mt-3 text-sm text-muted">Nenhum intervalo desse tamanho.</div>
      ) : (
        <ul className="mt-3 space-y-2">
          {lacunas.slice(0, 12).map((g) => (
            <li key={`${g.fonte_id}:${g.inicio}`} className="rounded-lg border border-border p-2.5 text-sm">
              <div className="font-medium">
                {horas(g.horas)}
                {g.fonte_id != null && (
                  <span className="ml-2 text-xs font-normal text-muted">
                    #{g.fonte_id} {fontes.find((f) => f.id === g.fonte_id)?.nome}
                  </span>
                )}
              </div>
              <div className="text-muted">
                {dataHora(g.inicio)} → {dataHora(g.fim)}
              </div>
              <div className="mt-1 text-xs text-muted">
                {g.apos_desligamento ? "Começa num desligamento: o aparelho pode ter ficado desligado. " : ""}
                {g.janelas_rede
                  ? `${num(g.janelas_rede)} janelas de rede cruzam o intervalo (aparelho ligado e conectado).`
                  : "Sem tráfego de rede no intervalo."}
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
