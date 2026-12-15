import { useState } from "react";
import { CampoCaminho } from "@/components/Caminho";
import { usePreferencia } from "@/lib/preferencias";

/**
 * "Onde gravar": o padrão do caso (pasta de saída das configurações, ou exports/) ou outra pasta do servidor só para
 * esta geração. A última pasta escolhida fica lembrada neste aparelho; voltar ao padrão é um clique. Devolve a pasta
 * (ou null para o padrão) e o bloco da tela.
 */
export function usePastaDestino(): { pasta: string | null; bloco: JSX.Element } {
  const [lembrada, setLembrada] = usePreferencia("exportar.pasta");
  const [outra, setOutra] = useState(lembrada !== "");
  const pasta = outra && lembrada.trim() ? lembrada.trim() : null;
  const escolher = (usar: boolean) => {
    setOutra(usar);
    if (!usar) setLembrada("");
  };
  const bloco = (
    <fieldset className="space-y-1.5 rounded-lg border border-border p-3" aria-label="Onde gravar">
      <legend className="px-1 text-xs font-medium text-muted">Onde gravar</legend>
      <label className="flex items-start gap-2 text-sm">
        <input type="radio" name="pasta-destino" className="mt-0.5" checked={!outra} onChange={() => escolher(false)} />
        <span>
          Padrão do caso
          <span className="block text-xs text-faint">A pasta de saída do caso (Configurar caso) ou, sem ela, a pasta exports/ do caso.</span>
        </span>
      </label>
      <label className="flex items-start gap-2 text-sm">
        <input type="radio" name="pasta-destino" className="mt-0.5" checked={outra} onChange={() => escolher(true)} />
        <span>Outra pasta no servidor</span>
      </label>
      {outra && (
        <div className="space-y-1 pl-6">
          <CampoCaminho modo="diretorio" valor={lembrada} onChange={setLembrada} placeholder="/caminho/absoluto/da/pasta" titulo="Pasta de destino" />
          <div className="text-xs text-faint">
            A pasta é criada se não existir e o servidor precisa poder gravar nela (com o contêiner, ela precisa estar montada nele). O pacote vai numa pasta
            própria dentro dela. Fora da pasta do caso, o pacote não aparece em “Pacotes gerados”: o caminho completo fica no resultado da tarefa.
          </div>
        </div>
      )}
    </fieldset>
  );
  return { pasta, bloco };
}
