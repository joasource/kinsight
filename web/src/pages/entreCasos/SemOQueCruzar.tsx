import type { CasoDoCruzamento } from "@/api/types";
import { Vazio } from "@/components/ui";

/** ``seletor``: na mesa do computador os casos se escolhem num botão, e não numa lista na própria página. */
export function SemOQueCruzar({ casos, seletor }: { casos: CasoDoCruzamento[]; seletor?: boolean }) {
  const falta =
    casos.length < 2
      ? `Você tem acesso a ${casos.length === 1 ? "um caso só" : "nenhum caso"}.`
      : casos.filter((c) => c.participa).length >= 2
        ? "Há casos prontos desmarcados: marque-os na lista acima."
        : `Para um caso participar: registre a autorização nas Configurações dele e use Atualizar índice.${seletor ? " O botão Casos diz o que falta em cada um." : ""}`;
  return (
    <Vazio titulo="Ainda não há o que cruzar">
      <p>São precisos pelo menos dois casos{seletor ? "" : " marcados"}, cada um com autorização registrada e índice, para cruzar e para baixar a planilha.</p>
      <p className="mt-2">{falta}</p>
    </Vazio>
  );
}
