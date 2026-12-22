import { keepPreviousData, useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { X } from "lucide-react";
import { useMemo, useRef, useState } from "react";
import { api } from "@/api/client";
import type { Rotina as Dados } from "@/api/types";
import { Erro } from "@/components/ui";
import type { Filtros } from "@/lib/filtros";
import { DIAS_CURTOS, num, pct } from "@/lib/format";
import { celulaNaRotina, escreverRotina, lerRotina, mesmoRetangulo, retanguloDoRecorte, rotuloRetangulo, type RetanguloRotina } from "@/lib/rotina";

// Rotina da página Análise: mapa de calor dia da semana × hora (no fuso do caso, a mesma hora dos filtros) sobre o
// resultado atual, sem os filtros de dia e hora (o mapa mostra o recorte e deixa mudá-lo). Clicar numa célula, num dia
// ou numa hora filtra; arrastar filtra o retângulo; clicar de novo no mesmo recorte tira o filtro. Com Ctrl (ou Shift)
// o retângulo se soma aos que já filtram (o filtro é a união deles); Ctrl de novo num retângulo já somado o tira.

/** Dias na ordem das linhas (segunda primeiro: sábado e domingo ficam juntos), em valores de dia_semana (0 = domingo). */
export const ORDEM_DIAS = [1, 2, 3, 4, 5, 6, 0];
const HORAS = [...Array(24).keys()];

/** Ponto do mapa: linha (posição em ORDEM_DIAS) e hora; null = a linha ou coluna inteira (cabeçalho). */
export type Ponto = { r: number | null; h: number | null };

export type Recorte = Pick<Filtros, "dia_semana" | "hora_de" | "hora_ate" | "rotina">;

const SEM_RECORTE: Recorte = { dia_semana: undefined, hora_de: undefined, hora_ate: undefined, rotina: undefined };

const entre = (a: number, b: number) => {
  const [i, j] = a <= b ? [a, b] : [b, a];
  return [...Array(j - i + 1).keys()].map((k) => i + k);
};

/** Filtro de dia/hora do arraste de ``a`` a ``b`` (ou do clique, com a = b). Todos os dias ou todas as horas = sem
 * esse filtro. */
export function recorteDe(a: Ponto, b: Ponto): Recorte {
  const linhas = a.r == null || b.r == null ? [] : entre(a.r, b.r);
  const horas = a.h == null || b.h == null ? [] : entre(a.h, b.h);
  const dias = linhas.length === 7 ? [] : linhas.map((r) => ORDEM_DIAS[r]).sort((x, y) => x - y);
  const comHora = horas.length > 0 && horas.length < 24;
  return {
    dia_semana: dias.length ? dias.join(",") : undefined,
    hora_de: comHora ? String(horas[0]) : undefined,
    hora_ate: comHora ? String(horas[horas.length - 1]) : undefined,
  };
}

/** Os retângulos que filtram hoje: os somados em `rotina` e, se há, o dos filtros simples de dia e hora. */
export function retangulosDe(f: Recorte): RetanguloRotina[] {
  const simples = retanguloDoRecorte(f);
  return [...lerRotina(f.rotina), ...(simples ? [simples] : [])];
}

/** Soma (ou, se já está, tira) o retângulo ``novo`` aos que filtram: tudo passa a viver em `rotina`. */
export function somarRecorte(filtros: Recorte, novo: Recorte): Recorte {
  const r = retanguloDoRecorte(novo);
  const atuais = retangulosDe(filtros);
  if (!r) return { ...SEM_RECORTE, rotina: escreverRotina(atuais) };
  const jaEsta = atuais.some((a) => mesmoRetangulo(a, r));
  return { ...SEM_RECORTE, rotina: escreverRotina(jaEsta ? atuais.filter((a) => !mesmoRetangulo(a, r)) : [...atuais, r]) };
}

const igual = (a: Recorte, b: Recorte) =>
  (a.dia_semana || "") === (b.dia_semana || "") &&
  (a.hora_de || "") === (b.hora_de || "") &&
  (a.hora_ate || "") === (b.hora_ate || "") &&
  (a.rotina || "") === (b.rotina || "");

/** O que aplicar ao soltar: o recorte novo no lugar de tudo, ou tirar o filtro de dia e hora se ele já é o único que filtra. */
export function aplicarRecorte<F extends Recorte>(filtros: F, novo: Recorte): Recorte {
  return igual({ ...novo, rotina: undefined }, { ...filtros, rotina: undefined }) && !filtros.rotina ? SEM_RECORTE : { ...novo, rotina: undefined };
}

/** A hora ``h`` passa no filtro hora_de/hora_ate? De 22 a 5 vira a meia-noite, como no servidor. */
export function horaNoFiltro(h: number, de?: string, ate?: string): boolean {
  const d = de ? Number(de) : null;
  const a = ate ? Number(ate) : null;
  if (d != null && a != null && d > a) return h >= d || h <= a;
  return (d == null || h >= d) && (a == null || h <= a);
}

/** A célula (dia_semana ``d``, hora ``h``) está no recorte filtrado? null = não há filtro de dia nem de hora. */
export function celulaNoFiltro(d: number, h: number, f: Recorte): boolean | null {
  const rotina = lerRotina(f.rotina);
  if (!f.dia_semana && !f.hora_de && !f.hora_ate && !rotina.length) return null;
  const dias = f.dia_semana ? f.dia_semana.split(",").map(Number) : null;
  return (!dias || dias.includes(d)) && horaNoFiltro(h, f.hora_de, f.hora_ate) && celulaNaRotina(d, h, rotina);
}

/** Dia da semana (0 = domingo) e hora de um ts_local ("AAAA-MM-DD HH:MM…"), ou null. */
export function diaHoraDe(ts?: string | null): { d: number; h: number } | null {
  const m = ts?.match(/^(\d{4})-(\d{2})-(\d{2})[T ](\d{2})/);
  if (!m) return null;
  return { d: new Date(Date.UTC(+m[1], +m[2] - 1, +m[3])).getUTCDay(), h: +m[4] };
}

/** Rótulo curto do recorte de dia/hora ("Seg, Ter · 22h a 5h"; vários retângulos: "… + …"), para o botão de limpar. */
export function rotuloRecorte(f: Recorte): string {
  const somados = lerRotina(f.rotina);
  if (somados.length) return retangulosDe(f).map(rotuloRetangulo).join(" + ");
  const partes: string[] = [];
  if (f.dia_semana)
    partes.push(
      f.dia_semana
        .split(",")
        .map((d) => DIAS_CURTOS[Number(d)])
        .join(", "),
    );
  if (f.hora_de || f.hora_ate) {
    const de = f.hora_de ?? "0";
    const ate = f.hora_ate ?? "23";
    partes.push(de === ate ? `${de}h` : `${de}h a ${ate}h`);
  }
  return partes.join(" · ");
}

// Escala de cor pela raiz quadrada: as horas fracas não somem ao lado de um pico.
const intensidade = (n: number, max: number) => (n && max ? Math.sqrt(n) / Math.sqrt(max) : 0);
const fundo = (v: number) => (v ? `color-mix(in srgb, var(--accent) ${Math.round(12 + v * 88)}%, var(--surface-2))` : "var(--surface-2)");

export function Rotina({
  filtros,
  set,
  ts,
  nomeFonte,
}: {
  filtros: Filtros;
  set: (f: Partial<Filtros>) => void;
  /** ts_local do item destacado (ponto na célula dele). */
  ts?: string | null;
  nomeFonte: (id: number) => string;
}) {
  const semDiaHora = useMemo(() => ({ ...filtros, ...SEM_RECORTE }), [filtros]);
  const q = useQuery({
    queryKey: ["audios", "rotina", semDiaHora],
    queryFn: () => api.get<Dados>("/audios/rotina", semDiaHora),
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  });
  if (q.error)
    return (
      <div className="p-4">
        <Erro erro={q.error} />
      </div>
    );
  if (!q.data) return <div className="p-4 text-sm text-muted">Carregando…</div>;
  return <MapaRotina d={q.data} filtros={filtros} set={set} ts={ts} nomeFonte={nomeFonte} />;
}

/** O mapa de calor em si, sobre uma grade já calculada (a interface a pede ao servidor; o Caso portátil a calcula no navegador).
 * `filtros` só precisa dos filtros de dia e hora. */
export function MapaRotina({
  d,
  filtros,
  set,
  ts,
  nomeFonte,
}: {
  d: Dados;
  filtros: Recorte;
  set: (f: Partial<Recorte>) => void;
  ts?: string | null;
  nomeFonte: (id: number) => string;
}) {
  const [fonte, setFonte] = useState<number | null>(null);
  const grade = useMemo(() => (fonte != null ? d.fontes.find((f) => f.fonte === fonte)?.grade : null) ?? d.grade, [d, fonte]);
  const [arraste, setArraste] = useState<{ a: Ponto; b: Ponto } | null>(null);
  const soltou = useRef(false);

  const linhas = ORDEM_DIAS.map((dia) => grade[dia]);
  const totDia = linhas.map((l) => l.reduce((s, n) => s + n, 0));
  const totHora = HORAS.map((h) => linhas.reduce((s, l) => s + l[h], 0));
  const total = totDia.reduce((s, n) => s + n, 0);
  const max = Math.max(0, ...linhas.flat());
  const maxDia = Math.max(0, ...totDia);
  const maxHora = Math.max(0, ...totHora);
  const destacado = diaHoraDe(ts);
  const recorte = { dia_semana: filtros.dia_semana, hora_de: filtros.hora_de, hora_ate: filtros.hora_ate, rotina: filtros.rotina };

  // O retângulo do arraste em andamento (linhas e horas que ele cobre).
  const noArraste = (r: number | null, h: number | null) => {
    if (!arraste) return false;
    const { a, b } = arraste;
    const okR = a.r == null || b.r == null || (r != null && r >= Math.min(a.r, b.r) && r <= Math.max(a.r, b.r));
    const okH = a.h == null || b.h == null || (h != null && h >= Math.min(a.h, b.h) && h <= Math.max(a.h, b.h));
    return okR && okH;
  };
  const somar = useRef(false);
  const comecar = (p: Ponto) => (e: React.PointerEvent) => {
    if (e.button !== 0) return;
    e.preventDefault();
    soltou.current = false;
    somar.current = e.ctrlKey || e.metaKey || e.shiftKey;
    setArraste({ a: p, b: p });
  };
  const estender = (p: Ponto) => () => {
    if (!arraste) return;
    // Arraste começado num cabeçalho anda só na direção dele.
    setArraste({ a: arraste.a, b: { r: arraste.a.r == null ? null : (p.r ?? arraste.b.r), h: arraste.a.h == null ? null : (p.h ?? arraste.b.h) } });
  };
  const soltar = () => {
    if (!arraste || soltou.current) return;
    soltou.current = true;
    const novo = recorteDe(arraste.a, arraste.b);
    set(somar.current ? somarRecorte(filtros, novo) : aplicarRecorte(filtros, novo));
    setArraste(null);
  };
  const dica = (rotulo: string, n: number) => `${rotulo}: ${num(n)} ${n === 1 ? "item" : "itens"} (${pct(n, total)} do total)`;
  const hh = (h: number) => `${String(h).padStart(2, "0")}h`;

  return (
    <div className="absolute inset-0 flex flex-col">
      {d.total === 0 ? (
        <div className="flex flex-1 items-center justify-center text-sm text-muted">Nenhum item com data no resultado.</div>
      ) : (
        <div className="min-h-0 flex-1 overflow-auto p-2" onPointerUp={soltar} onPointerLeave={() => arraste && soltar()}>
          <div
            className="grid min-h-full min-w-[640px] select-none gap-px text-[10px] tabular-nums"
            style={{ gridTemplateColumns: "2.5rem repeat(24, minmax(0, 1fr)) 3.5rem", gridTemplateRows: "1.25rem repeat(7, minmax(1.5rem, 1fr)) 1.75rem" }}
          >
            <button className="text-faint hover:text-fg" onClick={() => set(SEM_RECORTE)} title="Tirar os filtros de dia e hora">
              {celulaNoFiltro(0, 0, recorte) != null && <X className="mx-auto size-3" />}
            </button>
            {HORAS.map((h) => (
              <div
                key={h}
                className={clsx(
                  "flex cursor-pointer items-end justify-center text-muted hover:text-fg",
                  noArraste(null, h) && arraste?.a.r == null && "text-danger",
                )}
                onPointerDown={comecar({ r: null, h })}
                onPointerEnter={estender({ r: null, h })}
                title={`${dica(hh(h), totHora[h])} · clique filtra a hora, arraste filtra a faixa (Ctrl soma ao filtro)`}
              >
                {h}
              </div>
            ))}
            <div className="flex items-end justify-end pr-1 text-faint">total</div>
            {linhas.map((l, r) => {
              const dia = ORDEM_DIAS[r];
              return [
                <div
                  key={`d${r}`}
                  className={clsx(
                    "flex cursor-pointer items-center pr-1 text-xs text-muted hover:text-fg",
                    noArraste(r, null) && arraste?.a.h == null && "text-danger",
                  )}
                  onPointerDown={comecar({ r, h: null })}
                  onPointerEnter={estender({ r, h: null })}
                  title={`${dica(DIAS_CURTOS[dia], totDia[r])} · clique filtra o dia, arraste filtra vários`}
                >
                  {DIAS_CURTOS[dia]}
                </div>,
                ...l.map((n, h) => {
                  const v = intensidade(n, max);
                  const fora = celulaNoFiltro(dia, h, recorte) === false;
                  const dentro = celulaNoFiltro(dia, h, recorte) === true;
                  return (
                    <div
                      key={`${r}-${h}`}
                      className={clsx(
                        "relative flex cursor-pointer items-center justify-center rounded-sm",
                        fora && "opacity-35",
                        (dentro || noArraste(r, h)) && "outline outline-1 -outline-offset-1 outline-danger",
                      )}
                      style={{ background: fundo(v), color: v > 0.6 ? "var(--accent-ink)" : undefined }}
                      onPointerDown={comecar({ r, h })}
                      onPointerEnter={estender({ r, h })}
                      title={dica(`${DIAS_CURTOS[dia]} ${hh(h)}`, n)}
                    >
                      {n > 0 && <span className="truncate">{num(n)}</span>}
                      {destacado?.d === dia && destacado.h === h && (
                        <span className="absolute right-0.5 top-0.5 size-1.5 rounded-full bg-danger" title="Item destacado" />
                      )}
                    </div>
                  );
                }),
                <div
                  key={`t${r}`}
                  className="relative flex items-center justify-end overflow-hidden rounded-sm pr-1 text-muted"
                  title={dica(DIAS_CURTOS[dia], totDia[r])}
                >
                  <span className="absolute inset-y-0 left-0 bg-accent/15" style={{ width: `${maxDia ? (totDia[r] / maxDia) * 100 : 0}%` }} />
                  <span className="relative">{num(totDia[r])}</span>
                </div>,
              ];
            })}
            <div className="flex items-center pr-1 text-faint">total</div>
            {HORAS.map((h) => (
              <div key={`th${h}`} className="relative flex items-center justify-center overflow-hidden rounded-sm text-muted" title={dica(hh(h), totHora[h])}>
                <span className="absolute inset-x-0 bottom-0 bg-accent/15" style={{ height: `${maxHora ? (totHora[h] / maxHora) * 100 : 0}%` }} />
                <span className="relative truncate">{num(totHora[h])}</span>
              </div>
            ))}
            <div className="flex items-center justify-end pr-1 font-medium text-muted">{num(total)}</div>
          </div>
        </div>
      )}
      <div className="flex shrink-0 flex-wrap items-center gap-x-3 border-t border-border px-3 py-1 text-xs text-muted">
        <span>
          {num(d.total)} itens com data, por dia da semana e hora (fuso do caso)
          {d.sem_data > 0 && ` · ${num(d.sem_data)} sem data`}
          {d.sem_busca && " · sem a busca por significado"}
        </span>
        {d.fontes.length > 1 && (
          <select
            className="input w-auto max-w-64 py-0.5 text-xs"
            value={fonte ?? ""}
            onChange={(e) => setFonte(e.target.value ? Number(e.target.value) : null)}
            aria-label="Fonte no mapa"
            title="Ver a rotina de uma fonte só (não filtra o resultado)"
          >
            <option value="">Todas as fontes</option>
            {d.fontes.map((f) => (
              <option key={f.fonte} value={f.fonte}>
                {nomeFonte(f.fonte)}
              </option>
            ))}
          </select>
        )}
        <span className="text-faint">Clique numa célula, dia ou hora para filtrar · arraste para um retângulo · de novo tira · Ctrl soma outro retângulo</span>
      </div>
    </div>
  );
}

/** Botão no cabeçalho do painel com o recorte de dia/hora filtrado (clicar tira). */
export function ControlesRotina({ filtros, set }: { filtros: Recorte; set: (f: Partial<Recorte>) => void }) {
  const recorte = { dia_semana: filtros.dia_semana, hora_de: filtros.hora_de, hora_ate: filtros.hora_ate, rotina: filtros.rotina };
  if (celulaNoFiltro(0, 0, recorte) == null) return null;
  return (
    <button className="btn mr-1 px-2 py-0.5 text-xs bg-danger/15 text-danger" onClick={() => set(SEM_RECORTE)} title="Tirar os filtros de dia da semana e hora">
      {rotuloRecorte(recorte)} <X className="size-3" />
    </button>
  );
}
