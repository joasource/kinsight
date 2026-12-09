import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useVirtualizer } from "@tanstack/react-virtual";
import clsx from "clsx";
import { Download } from "lucide-react";
import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, urlAcessosXlsx } from "@/api/client";
import type { Acesso, Acessos, IpsComuns } from "@/api/types";
import { Carregando, Modal } from "@/components/ui";
import { dataHora, num } from "@/lib/format";

const TIPOS: Record<Acesso["tipo"], string> = {
  login: "Login",
  logout: "Logout",
  falha: "Falha de login",
  outro: "Outro",
  email: "Ação no Gmail",
  drive: "Ação no Drive",
  fotos: "Envio ao Google Fotos",
};
const LIMITE = 5000;
const COLUNAS = "sm:grid sm:grid-cols-[10rem_7rem_minmax(0,1.4fr)_minmax(0,1fr)_minmax(0,1fr)] sm:gap-3";

type Filtros = { fonte: string; tipo: string; ip: string; aparelho: string; de: string; ate: string };

function Linhas({ itens }: { itens: Acesso[] }) {
  const caixa = useRef<HTMLDivElement>(null);
  const virt = useVirtualizer({
    count: itens.length,
    getScrollElement: () => caixa.current,
    estimateSize: () => 52,
    overscan: 12,
    initialRect: { width: 800, height: 600 },
  });
  return (
    <div ref={caixa} className="h-[50dvh] overflow-auto rounded-lg border border-border text-xs">
      <div className={clsx("sticky top-0 z-10 hidden bg-surface-2 px-2 py-1.5 text-muted", COLUNAS)}>
        <span>Data e hora</span>
        <span>Tipo</span>
        <span>IP</span>
        <span>Aparelho / programa</span>
        <span>Conta</span>
      </div>
      <div className="relative" style={{ height: virt.getTotalSize() }}>
        {virt.getVirtualItems().map((v) => {
          const a = itens[v.index];
          return (
            <div
              key={a.id}
              ref={virt.measureElement}
              data-index={v.index}
              className={clsx("absolute left-0 w-full border-b border-border/50 px-2 py-1.5", COLUNAS)}
              style={{ transform: `translateY(${v.start}px)` }}
            >
              <div className="tabular-nums" title={`UTC: ${a.ts_utc}`}>
                {dataHora(a.ts_local)}
              </div>
              <div className={a.tipo === "falha" ? "text-danger" : ""} title={a.tipo_original ?? ""}>
                {a.item_id ? (
                  <Link
                    to={`/explorar?audio=${a.item_id}`}
                    className="text-accent hover:underline"
                    title={`${a.tipo_original ?? ""} · abrir ${a.tipo === "drive" ? "o arquivo" : a.tipo === "fotos" ? "a primeira mídia" : "o e-mail"}`}
                  >
                    {a.tipo_original?.replace(/^(Gmail|Drive|Fotos): /, "") || TIPOS[a.tipo]} (
                    {a.tipo === "drive" ? "arquivo" : a.tipo === "fotos" ? "mídia" : "e-mail"})
                  </Link>
                ) : (
                  TIPOS[a.tipo]
                )}
              </div>
              <div className="font-mono break-all">{a.ip}</div>
              <div className="break-words" title={[a.android_hex, a.imeis.join(", "), a.user_agent].filter(Boolean).join("\n")}>
                {[a.aparelho ?? a.android_id, a.agente].filter(Boolean).join(" · ") || "—"}
              </div>
              <div className="break-all text-muted">{a.conta}</div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function Comuns() {
  const q = useQuery({ queryKey: ["google", "ips-comuns"], queryFn: () => api.get<IpsComuns>("/google/acessos/ips-comuns") });
  if (!q.data) return <Carregando />;
  if (!q.data.itens.length) return <div className="text-sm text-muted">Nenhum IP usado por mais de uma conta do caso.</div>;
  return (
    <div className="space-y-2">
      {q.data.itens.map((x) => (
        <div key={x.ip} className="rounded-lg border border-border p-3 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-sm break-all">{x.ip}</span>
            <span className="chip">{x.tipo === "ip" ? "mesmo IP" : "mesma rede (/64)"}</span>
            <span className="text-muted">{num(x.acessos)} acessos</span>
          </div>
          {x.tipo === "rede" && <div className="font-mono break-all text-muted">{x.ips.join(" · ")}</div>}
          {x.fontes.map((f) => (
            <div key={f.fonte_id} className="break-all">
              #{f.fonte_id} {f.email}: {num(f.acessos)} · de {dataHora(f.primeiro)} a {dataHora(f.ultimo)}
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}

/** Janela Acessos: logins, logouts, falhas e ações no Gmail das contas Google, com IP e aparelho. */
export function AcessosGoogle({ fonte, onClose }: { fonte: number; onClose: () => void }) {
  const [aba, setAba] = useState<"acessos" | "ips">("acessos");
  const [f, setF] = useState<Filtros>({ fonte: String(fonte), tipo: "", ip: "", aparelho: "", de: "", ate: "" });
  const parametros = Object.fromEntries(Object.entries(f).filter(([, v]) => v));
  const q = useQuery({
    queryKey: ["google", "acessos", parametros],
    queryFn: () => api.get<Acessos>("/google/acessos", { ...parametros, limite: LIMITE }),
    placeholderData: keepPreviousData,
  });
  const d = q.data;
  const campo = (k: keyof Filtros) => ({
    value: f[k],
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value }),
  });
  return (
    <Modal titulo="Acessos às contas Google" onClose={onClose} largura="max-w-6xl max-sm:h-full">
      <div className="space-y-3">
        <div className="flex gap-1">
          {(
            [
              ["acessos", "Acessos"],
              ["ips", "IPs em comum"],
            ] as const
          ).map(([id, rotulo]) => (
            <button key={id} className={clsx("btn", aba === id && "btn-primary")} onClick={() => setAba(id)}>
              {rotulo}
            </button>
          ))}
        </div>
        {d && <div className="text-xs text-warn">{d.aviso}</div>}
        {aba === "ips" ? (
          <Comuns />
        ) : (
          <>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
              <select className="input" aria-label="Conta" {...campo("fonte")}>
                <option value="">Todas as contas</option>
                {d?.fontes.map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.email}
                  </option>
                ))}
              </select>
              <select className="input" aria-label="Tipo" {...campo("tipo")}>
                <option value="">Todos os tipos</option>
                {Object.entries(TIPOS).map(([v, r]) => (
                  <option key={v} value={v}>
                    {r}
                  </option>
                ))}
              </select>
              <input className="input" aria-label="IP" placeholder="IP (termine em * para o começo)" {...campo("ip")} />
              <select className="input" aria-label="Aparelho" {...campo("aparelho")}>
                <option value="">Todos os aparelhos</option>
                {d?.aparelhos.map((x) => (
                  <option key={x.android_id} value={x.android_id}>
                    {x.modelo ?? x.android_id}
                  </option>
                ))}
              </select>
              <input type="date" className="input" aria-label="De" {...campo("de")} />
              <input type="date" className="input" aria-label="Até" {...campo("ate")} />
            </div>
            {q.error ? (
              <div className="text-sm text-danger">{(q.error as Error).message}</div>
            ) : !d ? (
              <Carregando />
            ) : (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs text-muted">
                    {num(d.total)} acessos{d.total > d.itens.length ? ` · na tela os ${num(d.itens.length)} primeiros; a planilha leva todos` : ""}
                  </span>
                  <a className="btn" href={urlAcessosXlsx(parametros)} download>
                    <Download className="size-4" /> Exportar planilha
                  </a>
                </div>
                <Linhas itens={d.itens} />
              </>
            )}
          </>
        )}
      </div>
    </Modal>
  );
}
