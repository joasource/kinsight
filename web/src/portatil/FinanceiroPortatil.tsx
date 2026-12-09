import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import type { PainelDinheiro } from "@/api/types";
import { Carregando, Vazio } from "@/components/ui";
import { num } from "@/lib/format";
import { BLOCOS_DINHEIRO } from "@/pages/painel/Dinheiro";

type Pix = PainelDinheiro["pix"];

// Financeiro e PIX do pacote: as chaves PIX consultadas, nos mesmos blocos do Painel (Contas ligadas às chaves PIX e
// Instituições), com a lista inteira (o Painel mostra só as 15 mais recentes). É cadastro do caso, sem recorte.
const BLOCOS = ["dinheiro-pix-contas", "dinheiro-instituicoes"].map((id) => BLOCOS_DINHEIRO.find((b) => b.id === id)!);

export default function FinanceiroPortatil() {
  const { data: pix, isLoading, error } = useQuery({ queryKey: ["portatil-pix"], queryFn: () => api.get<Pix>("/portatil/pix") });
  if (isLoading) return <Carregando />;
  if (error || !pix) return <Vazio titulo="Sem dados financeiros neste pacote" />;
  const d = { pix } as unknown as PainelDinheiro;
  return (
    <div className="mx-auto max-w-6xl space-y-4">
      <header>
        <h1 className="text-xl font-semibold tracking-tight">Financeiro e PIX</h1>
        <p className="mt-1 text-sm text-muted">
          Chaves PIX consultadas ao BACEN. É cadastro do caso: aparece inteiro, mesmo com recorte nas mensagens. Valores e transações citados nas conversas
          estão na aba Dinheiro do Painel.
        </p>
      </header>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {(
          [
            ["Chaves PIX consultadas", pix.chaves],
            ["Titulares (CPF/CNPJ)", pix.titulares],
            ["Consultas importadas", pix.consultas],
            ["Instituições", pix.instituicoes.length],
          ] as const
        ).map(([r, v]) => (
          <div key={r} className="card p-4">
            <div className="label">{r}</div>
            <div className="mt-1 text-2xl font-semibold">{num(v)}</div>
          </div>
        ))}
      </div>
      {pix.contas.length === 0 ? (
        <Vazio titulo="Nenhuma chave PIX neste caso" />
      ) : (
        BLOCOS.map((b) => (
          <div key={b.id}>
            <b.el d={d as never} />
          </div>
        ))
      )}
    </div>
  );
}
