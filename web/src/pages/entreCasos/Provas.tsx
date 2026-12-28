import { X } from "lucide-react";
import type { ChaveComProvas, OndeAparece } from "@/api/types";
import { Carregando, Erro } from "@/components/ui";
import { ChipForca, IconeTipo, rotuloTipo, valorDaChave } from "./comum";
import {
  AvisoIgnorada,
  AvisosDaConsulta,
  BlocoDoCaso,
  type ConsultaDaChave,
  DecisoesDaChave,
  IgnorarEmTodos,
  SemResultado,
  useAcoesDaChave,
  useOndeAparece,
} from "./Detalhe";

function LadoALado({ c, r, escrita, admin, onFechar }: { c: ChaveComProvas; r: OndeAparece; escrita: Set<string>; admin: boolean; onFechar: () => void }) {
  const { decidir, ignorar } = useAcoesDaChave(c);
  const v = valorDaChave(c);
  return (
    <section className="flex h-full min-h-56 flex-col" data-detalhe={c.uso}>
      <div className="flex flex-none items-center gap-2 border-b border-border px-3 py-1.5">
        <IconeTipo tipo={c.tipo} className="size-4 flex-none text-accent" />
        <strong className="min-w-0 truncate text-sm" title={v.sub ? `${v.titulo}\n${v.sub}` : v.titulo}>
          {v.titulo}
        </strong>
        <span className="flex-none text-xs text-muted">{rotuloTipo(c.tipo)} · provas lado a lado</span>
        {c.forca && <ChipForca forca={c.forca} />}
        <button type="button" className="btn btn-ghost ml-auto p-1" onClick={onFechar} aria-label="Fechar as provas" title="Fechar as provas">
          <X className="size-4" />
        </button>
      </div>
      {c.ignorado && (
        <div className="flex-none px-3 pt-2">
          <AvisoIgnorada ignorar={ignorar} admin={admin} />
        </div>
      )}
      <div className="flex min-h-0 flex-1 gap-3 overflow-x-auto p-3">
        {c.casos.map((b) => (
          <BlocoDoCaso key={b.slug} c={c} b={b} r={r} className="min-w-0 flex-[1_0_16rem] overflow-y-auto" />
        ))}
        <div className="w-64 flex-none space-y-3 overflow-y-auto">
          {c.casos.length === 1 && <div className="text-sm text-muted">Aparece em um caso só: não há coincidência entre casos.</div>}
          {!c.ignorado && c.pares.length > 0 && <DecisoesDaChave c={c} r={r} escrita={escrita} decidir={decidir} />}
          {admin && !c.ignorado && <IgnorarEmTodos ignorar={ignorar} />}
        </div>
      </div>
    </section>
  );
}

function Lidas({ consulta, escrita, admin, onFechar }: { consulta: ConsultaDaChave; escrita: Set<string>; admin: boolean; onFechar: () => void }) {
  // guardado enquanto a página viver: trocar de aba e voltar não pede (nem registra) as provas de novo
  const q = useOndeAparece(consulta, Infinity);
  if (q.isLoading) return <Carregando texto="Lendo as provas…" />;
  if (q.error)
    return (
      <div className="p-3">
        <Erro erro={q.error} />
      </div>
    );
  const r = q.data!;
  return (
    <>
      <div className="space-y-1 px-3 pt-2 empty:hidden">
        <AvisosDaConsulta r={r} />
      </div>
      {r.chaves.length === 0 ? (
        <SemResultado r={r} />
      ) : (
        r.chaves.map((c) => <LadoALado key={c.uso} c={c} r={r} escrita={escrita} admin={admin} onFechar={onFechar} />)
      )}
    </>
  );
}

/** Embaixo da tabela: as provas da chave aberta, uma coluna por caso. */
export function Provas({
  consulta,
  escrita,
  admin,
  onFechar,
}: {
  consulta: ConsultaDaChave | null;
  escrita: Set<string>;
  admin: boolean;
  onFechar: () => void;
}) {
  return (
    <section className="min-h-0 flex-[9_1_0] overflow-y-auto border-t border-border-strong" aria-label="Provas lado a lado">
      {consulta ? (
        <Lidas consulta={consulta} escrita={escrita} admin={admin} onFechar={onFechar} />
      ) : (
        <div className="grid h-full place-items-center p-4 text-center text-sm text-muted">Clique numa linha para ver as provas de cada caso</div>
      )}
    </section>
  );
}
