// Força bruta (datas/números): gera as senhas candidatas na hora (não uma lista pronta) e testa nos arquivos
// protegidos do caso ainda sem senha conhecida. Mais direcionado que o dicionário para senha numérica, mas
// números de muitos dígitos crescem rápido demais para terminar dentro do prazo.
import { useState } from "react";
import { Dices } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { previaDe } from "@/api/client";
import { Carregando, Erro, Modal } from "@/components/ui";
import { num } from "@/lib/format";
import { useOperacao } from "./comum";

const ANO_ATUAL = new Date().getFullYear();

export function TentarForcaBruta({ onClose }: { onClose: () => void }) {
  const [datas, setDatas] = useState(true);
  const [anoInicio, setAnoInicio] = useState(1940);
  const [anoFim, setAnoFim] = useState(ANO_ATUAL);
  const [numeros, setNumeros] = useState(false);
  const [digitosMin, setDigitosMin] = useState(4);
  const [digitosMax, setDigitosMax] = useState(6);
  const [minutos, setMinutos] = useState(10);
  const previa = useQuery({
    queryKey: ["previa", "forcar_senha", "caso"],
    queryFn: () => previaDe("forcar_senha", {}),
    gcTime: 0,
  });
  const operacao = useOperacao();
  const r = previa.data;
  const valido = (datas || numeros) && anoInicio <= anoFim && digitosMin <= digitosMax;

  return (
    <Modal titulo="Força bruta (datas/números)" onClose={onClose}>
      <p className="text-sm text-muted">
        Gera as senhas na hora — datas (ddmmaaaa, ddmmaa, aaaammdd) e/ou números de um tamanho — e testa em cada arquivo protegido do caso ainda sem senha
        conhecida, até um prazo por arquivo. Mais direcionado que o dicionário para senha numérica (aniversário, PIN), mas números de muitos dígitos podem não
        terminar dentro do prazo.
      </p>
      {previa.isLoading && <Carregando texto="Contando os arquivos protegidos…" />}
      {previa.error && <Erro erro={previa.error} />}
      {r && (
        <div className="mt-3 rounded-lg bg-surface-2 p-3 text-sm">
          {r.protegidos ? (
            <>
              <b>{num(r.protegidos)}</b> arquivo(s) protegido(s) por senha, ainda sem senha conhecida
            </>
          ) : (
            "Nenhum arquivo do caso está protegido por senha sem uma já conhecida."
          )}
        </div>
      )}
      <div className="mt-3 flex flex-col gap-2 text-sm">
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={datas} onChange={(e) => setDatas(e.target.checked)} />
          Datas, de
          <input
            type="number"
            className="input w-20"
            min={1900}
            max={2100}
            value={anoInicio}
            disabled={!datas}
            onChange={(e) => setAnoInicio(Number(e.target.value) || anoInicio)}
          />
          até
          <input
            type="number"
            className="input w-20"
            min={1900}
            max={2100}
            value={anoFim}
            disabled={!datas}
            onChange={(e) => setAnoFim(Number(e.target.value) || anoFim)}
          />
        </label>
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={numeros} onChange={(e) => setNumeros(e.target.checked)} />
          Números, de
          <input
            type="number"
            className="input w-16"
            min={1}
            max={8}
            value={digitosMin}
            disabled={!numeros}
            onChange={(e) => setDigitosMin(Number(e.target.value) || digitosMin)}
          />
          a
          <input
            type="number"
            className="input w-16"
            min={1}
            max={8}
            value={digitosMax}
            disabled={!numeros}
            onChange={(e) => setDigitosMax(Number(e.target.value) || digitosMax)}
          />
          dígitos
        </label>
        <label className="flex items-center gap-2">
          Prazo por arquivo (minutos)
          <input
            type="number"
            className="input w-20"
            min={1}
            max={1440}
            value={minutos}
            onChange={(e) => setMinutos(Math.max(1, Math.min(1440, Number(e.target.value) || 1)))}
          />
        </label>
      </div>
      <div className="mt-4 flex justify-end gap-2">
        <button className="btn" onClick={onClose}>
          Cancelar
        </button>
        <button
          className="btn btn-primary"
          disabled={!r?.protegidos || !valido || operacao.isPending}
          onClick={() =>
            operacao.mutate(
              {
                operacao: "forcar_senha",
                parametros: { datas, ano_inicio: anoInicio, ano_fim: anoFim, numeros, digitos_min: digitosMin, digitos_max: digitosMax, minutos },
              },
              { onSuccess: onClose },
            )
          }
        >
          <Dices className="size-4" /> Tentar
        </button>
      </div>
    </Modal>
  );
}
