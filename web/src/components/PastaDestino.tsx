import { useState } from "react";
import { CampoCaminho } from "@/components/Caminho";
import { usePreferencia } from "@/lib/preferencias";

export interface OpcoesPastaDestino {
  descricaoPadrao?: string;
  notaOutra?: string;
  desabilitado?: boolean;
}

const DESCRICAO_PADRAO = "A pasta de saída do caso (Configurar caso) ou, sem ela, a pasta exports/ do caso.";
const NOTA_OUTRA =
  "A pasta é criada se não existir e o servidor precisa poder gravar nela (com o contêiner, ela precisa estar montada nele). O pacote vai numa pasta própria dentro dela. Fora da pasta do caso, o pacote não aparece em “Pacotes gerados”: o caminho completo fica no resultado da tarefa.";

/**
 * "Onde gravar": o padrão do caso (pasta de saída das configurações, ou exports/) ou outra pasta do servidor só para
 * esta geração. A última pasta escolhida fica lembrada neste aparelho; voltar ao padrão é um clique. Devolve a pasta
 * (ou null para o padrão), se está inválida (outra pasta marcada e campo vazio) e o bloco da tela.
 */
export function usePastaDestino(opcoes: OpcoesPastaDestino = {}): { pasta: string | null; invalido: boolean; bloco: JSX.Element } {
  const { descricaoPadrao = DESCRICAO_PADRAO, notaOutra = NOTA_OUTRA, desabilitado = false } = opcoes;
  const [lembrada, setLembrada] = usePreferencia("exportar.pasta");
  const [outra, setOutra] = useState(lembrada !== "");
  const pasta = outra && lembrada.trim() ? lembrada.trim() : null;
  const invalido = outra && !lembrada.trim();
  const escolher = (usar: boolean) => {
    setOutra(usar);
    if (!usar) setLembrada("");
  };
  const bloco = (
    <fieldset className="space-y-1.5 rounded-lg border border-border p-3" aria-label="Onde gravar" disabled={desabilitado}>
      <legend className="px-1 text-xs font-medium text-muted">Onde gravar</legend>
      <label className="flex items-start gap-2 text-sm">
        <input type="radio" name="pasta-destino" className="mt-0.5" checked={!outra} onChange={() => escolher(false)} />
        <span>
          Padrão do caso
          <span className="block text-xs text-faint">{descricaoPadrao}</span>
        </span>
      </label>
      <label className="flex items-start gap-2 text-sm">
        <input type="radio" name="pasta-destino" className="mt-0.5" checked={outra} onChange={() => escolher(true)} />
        <span>Outra pasta no servidor</span>
      </label>
      {outra && (
        <div className="space-y-1 pl-6">
          <CampoCaminho modo="diretorio" valor={lembrada} onChange={setLembrada} placeholder="/caminho/absoluto/da/pasta" titulo="Pasta de destino" />
          <div className="text-xs text-faint">{notaOutra}</div>
        </div>
      )}
    </fieldset>
  );
  return { pasta, invalido, bloco };
}
