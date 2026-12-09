import { Link, useSearchParams } from "react-router-dom";
import { Filter } from "lucide-react";
import { AbaPessoas } from "@/pages/pessoas/AbaPessoas";
import { enderecoLeitor } from "./Destinos";
import { filtrosDeMascaraDoPacote } from "./mascarasItens";

// Pessoas do pacote: a mesma lista e o mesmo perfil da interface, só leitura (as ações de escrita já se escondem sem
// permissão de edição), com as citações, conversas e contagens recalculadas sobre o recorte (export/portatil/pessoas.py).
export default function PessoasPortatil() {
  const [sp, setSp] = useSearchParams();
  const sel = sp.get("id") ? Number(sp.get("id")) : null;
  const naAnalise = sel != null && filtrosDeMascaraDoPacote().pessoas.has(sel); // só com o Explorador e itens dessa pessoa no pacote
  return (
    <div className="-m-4 flex h-[calc(100vh-1px)] min-h-[32rem] flex-col md:-m-8">
      <header className="border-b border-border px-6 py-3">
        <h1 className="text-xl font-semibold tracking-tight">Pessoas</h1>
        <p className="mt-0.5 text-sm text-muted">
          Quem é quem neste pacote: telefones e documentos confirmados, conversas, contas e citações dentro do recorte.
        </p>
        {naAnalise && (
          <Link to={`/explorador?entidade=${sel}`} className="btn btn-ghost mt-2 px-2 py-1 text-xs">
            <Filter className="size-3.5" /> Ver os itens desta pessoa na Análise
          </Link>
        )}
      </header>
      <div className="flex min-h-0 flex-1 flex-col overflow-y-auto">
        <AbaPessoas
          sel={sel}
          setSel={(id) => setSp({ id: String(id) }, { replace: true })}
          onAudio={(id, conversa) => conversa && window.location.assign(enderecoLeitor(conversa, id))}
        />
      </div>
    </div>
  );
}
