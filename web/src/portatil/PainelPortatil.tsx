import clsx from "clsx";
import { useSearchParams } from "react-router-dom";
import Grade from "@/pages/painel/Grade";
import { ABAS_PAINEL, type AbaPainel } from "@/pages/painel/registro";
import type { ManifestoPacote } from "./manifesto";

// O Painel do pacote: as mesmas abas e os mesmos blocos da interface (pages/painel), com os dados que o exportador gravou
// sobre o recorte. Sem filtros (não há servidor para recalcular), sem Organizar e sem os blocos que descrevem o caso
// inteiro (o exportador os deixa vazios: ver export/portatil/painel.py).
const CORTADOS = new Set(["visao-fios", "conteudo-dossies", "conteudo-temas", "dinheiro-pix-contas", "dinheiro-instituicoes"]);

export default function PainelPortatil({ m }: { m: ManifestoPacote }) {
  const presentes = m.painel_abas ?? [];
  const abas: AbaPainel[] = ABAS_PAINEL.filter((a) => presentes.includes(a.id)).map((a) => ({ ...a, blocos: a.blocos.filter((b) => !CORTADOS.has(b.id)) }));
  const [sp, setSp] = useSearchParams();
  const atual = abas.find((a) => a.id === sp.get("aba")) ?? abas[0];
  if (!atual) return <div className="card p-6 text-sm text-muted">O Painel não tem nenhuma aba neste pacote.</div>;
  return (
    <div className="space-y-4">
      <header>
        <h1 className="text-xl font-semibold tracking-tight">Painel</h1>
        <p className="mt-1 text-sm text-muted">
          Números recalculados sobre o que está neste pacote
          {m.recorte.parcial ? " (o recorte aplicado reduz o caso)" : ""}. Sem filtros: os dados já vêm calculados.
        </p>
      </header>
      <nav className="-mx-1 flex gap-1 overflow-x-auto px-1 pb-1" role="tablist" aria-label="Abas do Painel">
        {abas.map(({ id, rotulo, icone: I }) => (
          <button
            key={id}
            role="tab"
            aria-selected={atual.id === id}
            onClick={() => setSp({ aba: id }, { replace: true })}
            className={clsx(
              "flex shrink-0 items-center gap-1.5 rounded-lg border px-3 py-1.5 text-sm transition",
              atual.id === id ? "border-accent/50 bg-accent-soft font-medium text-accent" : "border-transparent text-muted hover:bg-surface-2 hover:text-text",
            )}
          >
            <I className="size-4" />
            {rotulo}
          </button>
        ))}
      </nav>
      <Grade key={atual.id} aba={atual} organizando={false} />
      <p className="pb-2 text-center text-[0.6875rem] text-faint">
        Fios, temas, dossiês e consultas PIX do caso inteiro não fazem parte do Painel do pacote. Links para páginas que o pacote não tem mostram “não
        incluído”.
        {m.recorte.camadas.includes("ia") ? " O que veio da IA é sugestão." : ""}
      </p>
    </div>
  );
}
