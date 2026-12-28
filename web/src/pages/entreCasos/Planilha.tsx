import { useState } from "react";
import { Download } from "lucide-react";
import { api } from "@/api/client";
import type { ForcaCruzada } from "@/api/types";
import { Erro, Modal } from "@/components/ui";
import { baixar } from "@/lib/baixar";

export const NOME_PLANILHA = "cruzamento-entre-casos.xlsx";

export function Planilha({ casos, nomes, onClose }: { casos: string | undefined; nomes: string[]; onClose: () => void }) {
  const [naoDecididas, setNaoDecididas] = useState(false);
  const [mensagens, setMensagens] = useState(false);
  const [forca, setForca] = useState<ForcaCruzada>("media");
  const [gerando, setGerando] = useState(false);
  const [erro, setErro] = useState<unknown>(null);
  const [pronta, setPronta] = useState(false);

  async function gerar() {
    setGerando(true);
    setErro(null);
    setPronta(false);
    try {
      const blob = await api.arquivo("/entre-casos/planilha", {
        casos,
        incluir_nao_decididas: naoDecididas,
        incluir_mensagens: mensagens,
        forca_min: forca,
      });
      baixar(blob, NOME_PLANILHA);
      setPronta(true);
    } catch (e) {
      setErro(e);
    } finally {
      setGerando(false);
    }
  }

  return (
    <Modal titulo="Planilha do cruzamento" onClose={onClose}>
      <div className="space-y-3 text-sm">
        <p>
          Casos: <b>{nomes.join(", ")}</b>. Leva o que você confirmou, com as provas.
        </p>
        <label className="flex items-start gap-2">
          <input type="checkbox" className="mt-1" checked={naoDecididas} onChange={(e) => setNaoDecididas(e.target.checked)} />
          <span>Incluir também o que ainda não foi conferido (vai marcado como não conferido)</span>
        </label>
        {naoDecididas && (
          <label className="ml-6 block">
            <span className="label mb-1 block">Força mínima do não conferido</span>
            <select className="input text-sm" value={forca} onChange={(e) => setForca(e.target.value as ForcaCruzada)}>
              <option value="forte">Só fortes</option>
              <option value="media">Fortes e médias</option>
              <option value="fraca">Todas</option>
            </select>
          </label>
        )}
        <label className="flex items-start gap-2">
          <input type="checkbox" className="mt-1" checked={mensagens} onChange={(e) => setMensagens(e.target.checked)} />
          <span>Incluir as mensagens em comum</span>
        </label>
        <p className="text-xs text-muted">
          A planilha nunca entra no relatório de um caso nem é guardada dentro dele. O download fica registrado na auditoria de cada caso.
        </p>
        {erro != null && <Erro erro={erro} />}
        {pronta && (
          <p role="status" className="text-ok">
            Planilha baixada.
          </p>
        )}
        <button type="button" className="btn btn-primary w-full justify-center" disabled={gerando} onClick={() => void gerar()}>
          <Download className="size-4" /> {gerando ? "Gerando…" : "Baixar planilha"}
        </button>
      </div>
    </Modal>
  );
}
