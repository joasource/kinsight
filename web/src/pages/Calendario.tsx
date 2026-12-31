import clsx from "clsx";
import { CalendarDays, ChevronLeft, ChevronRight, List, Search, X } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import AudioDrawer from "@/components/AudioDrawer";
import { MenuMarcadores } from "@/components/AcoesLote";
import { useAplicarMarcadores } from "@/components/Marcadores";
import { maiuscula } from "@/components/ItemConversa";
import { Carregando, Erro, Vazio } from "@/components/ui";
import { usePC } from "@/lib/celular";
import { num } from "@/lib/format";
import { emPacote } from "@/lib/pacote";
import Agenda from "./calendario/Agenda";
import { diaExtenso, mesExtenso, somarMeses } from "./calendario/dias";
import Evento from "./calendario/Evento";
import Mes from "./calendario/Mes";
import { useCalendario } from "./calendario/useCalendario";

/** Calendário do caso (Apple e Google): a agenda por dia (padrão) ou o mês em grade, com filtro por calendário, por intervalo de
 *  datas e busca. O dia é o do fuso do caso e o evento de dia inteiro nunca anda de dia. É só uma forma de ver: o evento continua
 *  sendo um item do caso (marcadores, Análise, relatório). A recorrência é descrita, não expandida. */
export default function Calendario() {
  const pc = usePC();
  const c = useCalendario();
  const {
    podeEditar,
    ir,
    visao,
    calendario,
    de,
    ate,
    item,
    mes,
    texto,
    setTexto,
    calendarios,
    lista,
    eventos,
    total,
    doMes,
    aberto,
    sel,
    setSel,
    alvo,
    alternar,
  } = c;
  const { aplicar } = useAplicarMarcadores();
  const [info, setInfo] = useState(false);
  const cals = calendarios.data?.calendarios ?? [];
  const vazio = calendarios.isSuccess && cals.length === 0;
  const doDia = de && de === ate;
  const mesEventos = doMes.data?.itens ?? [];
  const abrir = (id: number | null) => ir({ item: id ? String(id) : null });
  const clique = (e: { id: number }, ev: React.MouseEvent) => {
    if ((ev.ctrlKey || ev.metaKey || (!pc && sel.size > 0)) && podeEditar) alternar(e.id);
    else abrir(e.id);
  };
  const verDia = (dia: string) => ir({ visao: null, de: dia, ate: dia, item: null });

  const barra = (
    <div className="space-y-2 border-b border-border p-3">
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex rounded-lg border border-border p-0.5" role="group" aria-label="Visão">
          <button
            className={clsx("btn px-2 py-1 text-xs", visao === "lista" ? "bg-accent-soft text-accent" : "btn-ghost")}
            aria-pressed={visao === "lista"}
            onClick={() => ir({ visao: null })}
          >
            <List className="size-3.5" /> Lista
          </button>
          <button
            className={clsx("btn px-2 py-1 text-xs", visao === "mes" ? "bg-accent-soft text-accent" : "btn-ghost")}
            aria-pressed={visao === "mes"}
            onClick={() => ir({ visao: "mes", de: null, ate: null })}
          >
            <CalendarDays className="size-3.5" /> Mês
          </button>
        </div>
        <div className="relative min-w-40 flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-faint" />
          <input
            className="input w-full pl-9"
            placeholder="Buscar no título, local e descrição…"
            aria-label="Buscar eventos"
            value={texto}
            onChange={(e) => setTexto(e.target.value)}
          />
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2 text-xs">
        {cals.length > 1 && (
          <select
            className="input w-auto min-w-0"
            aria-label="Calendário"
            value={calendario}
            onChange={(e) => ir({ calendario: e.target.value || null, item: null }, true)}
          >
            <option value="">Todos os calendários</option>
            {cals.map((x) => (
              <option key={x.id} value={x.id}>
                {x.nome} — {x.conta} ({num(x.n)})
              </option>
            ))}
          </select>
        )}
        {visao === "lista" ? (
          <>
            <label className="flex items-center gap-1 text-muted">
              De
              <input type="date" className="input w-auto" aria-label="De" value={de} onChange={(e) => ir({ de: e.target.value || null, item: null }, true)} />
            </label>
            <label className="flex items-center gap-1 text-muted">
              até
              <input
                type="date"
                className="input w-auto"
                aria-label="Até"
                value={ate}
                onChange={(e) => ir({ ate: e.target.value || null, item: null }, true)}
              />
            </label>
            {(de || ate) && (
              <button className="btn btn-ghost px-2 py-1 text-xs" onClick={() => ir({ de: null, ate: null, item: null })}>
                <X className="size-3.5" /> {doDia ? `Dia ${diaExtenso(de)}` : "Limpar datas"}
              </button>
            )}
          </>
        ) : (
          <span className="flex items-center gap-1" data-testid="calendario-navegar">
            <button className="btn btn-ghost p-1" aria-label="Mês anterior" onClick={() => ir({ mes: somarMeses(mes, -1), item: null }, true)}>
              <ChevronLeft className="size-4" />
            </button>
            <span className="min-w-32 text-center text-sm font-medium">{maiuscula(mesExtenso(mes))}</span>
            <button className="btn btn-ghost p-1" aria-label="Próximo mês" onClick={() => ir({ mes: somarMeses(mes, 1), item: null }, true)}>
              <ChevronRight className="size-4" />
            </button>
          </span>
        )}
        {sel.size > 0 && (
          <span className="flex items-center gap-1.5">
            <span className="chip border-accent text-accent">
              {num(sel.size)} {sel.size === 1 ? "selecionado" : "selecionados"}
              <button className="ml-1 opacity-70 hover:opacity-100" onClick={() => setSel(new Set())} aria-label="Limpar a seleção" title="Limpar a seleção">
                <X className="size-3" />
              </button>
            </span>
            <MenuMarcadores ids={alvo} dica="Põe ou tira marcadores dos eventos selecionados" />
          </span>
        )}
        <span className="ml-auto shrink-0 text-muted" data-testid="calendario-contagem">
          {visao === "lista" ? `${num(total)} ${total === 1 ? "evento" : "eventos"}` : `${num(mesEventos.length)} no mês`}
        </span>
      </div>
    </div>
  );

  const corpo =
    visao === "lista" ? (
      lista.isLoading ? (
        <Carregando />
      ) : lista.isError && !eventos.length ? (
        <Erro erro={lista.error} />
      ) : eventos.length === 0 ? (
        <Vazio titulo="Nenhum evento com esse filtro">Tire a busca, as datas ou troque o calendário.</Vazio>
      ) : (
        <>
          <Agenda
            eventos={eventos}
            aberto={item}
            marcados={sel}
            mostrarCalendario={cals.length > 1 && !calendario}
            podeEditar={podeEditar}
            onClique={clique}
            onSegurar={(e) => setSel((x) => (x.has(e.id) ? x : new Set(x).add(e.id)))}
          />
          {lista.hasNextPage && (
            <button className="btn m-2 w-[calc(100%-1rem)]" onClick={() => void lista.fetchNextPage()} disabled={lista.isFetchingNextPage}>
              {lista.isFetchingNextPage ? "Carregando…" : "Mostrar mais eventos"}
            </button>
          )}
        </>
      )
    ) : doMes.isLoading ? (
      <Carregando />
    ) : doMes.isError && !doMes.data ? (
      <Erro erro={doMes.error} />
    ) : (
      <Mes mes={mes} eventos={mesEventos} aberto={item} pc={pc} onDia={verDia} onEvento={abrir} />
    );

  const painelEvento =
    item == null ? null : (
      <div className={clsx("flex min-w-0 flex-col", pc ? "w-[28rem] max-w-[45%] shrink-0 border-l border-border" : "flex-1")}>
        {!pc && (
          <div className="border-b border-border px-3 py-2">
            <button className="flex items-center gap-0.5 text-sm font-medium text-accent" onClick={() => abrir(null)}>
              <ChevronLeft className="size-5" /> Calendário
            </button>
          </div>
        )}
        {pc && (
          <div className="flex justify-end border-b border-border px-2 py-1">
            <button className="btn btn-ghost p-1" onClick={() => abrir(null)} aria-label="Fechar o evento" title="Fechar">
              <X className="size-4" />
            </button>
          </div>
        )}
        {aberto ? (
          <Evento e={aberto} podeEditar={podeEditar} onTirar={(nome) => aplicar([aberto.id], [nome], true)} onInfo={() => setInfo(true)} />
        ) : lista.isLoading || doMes.isLoading || c.doDia.isLoading || c.local.isLoading ? (
          <Carregando />
        ) : (
          <Vazio titulo="Evento não encontrado">
            Ele pode ter saído do recorte (fonte deixada fora do caso).{" "}
            <Link className="text-accent hover:underline" to="/calendario">
              Voltar ao calendário
            </Link>
          </Vazio>
        )}
      </div>
    );

  return (
    <div className="flex h-full" data-testid={pc ? "calendario-pc" : "calendario-celular"}>
      {calendarios.isError && !calendarios.data ? (
        <div className="flex-1 p-4">
          <Erro erro={calendarios.error} />
        </div>
      ) : vazio ? (
        <div className="flex-1">
          <Vazio titulo="Este caso não tem eventos de calendário">Entram pela importação do retorno da Apple (iCloud Calendar) e do Google (Agenda).</Vazio>
        </div>
      ) : (
        <>
          {(pc || item == null) && (
            <div className="flex min-w-0 flex-1 flex-col">
              {barra}
              <div className="min-h-0 flex-1 overflow-y-auto">{corpo}</div>
              <p className="border-t border-border px-3 py-1 text-xs text-faint">
                Teclas {emPacote() ? "4 a 9" : "1 a 0"} marcam o evento aberto ou os selecionados. A repetição é descrita, não expandida em cada data.{" "}
                <Link className="text-accent hover:underline" to="/personalizar">
                  Atalhos
                </Link>
              </p>
            </div>
          )}
          {painelEvento}
        </>
      )}
      {info && item != null && <AudioDrawer id={item} onClose={() => setInfo(false)} onSelect={() => undefined} />}
    </div>
  );
}
