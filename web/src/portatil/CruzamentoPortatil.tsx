import Cruzamento from "@/pages/Cruzamento";

// O Cruzamento do pacote: a mesma página da interface, com o que o exportador gravou sobre os itens do pacote (export/portatil/cruzamento.py).
// Os momentos fora do padrão só aparecem no pacote do caso inteiro (`pacoteTemMomentosForaDoPadrao`); os links que pediriam o servidor somem.
export default function CruzamentoPortatil() {
  return (
    <div className="-m-4 h-[calc(100dvh-1rem)] min-h-[30rem] md:-m-8 md:h-dvh">
      <Cruzamento />
    </div>
  );
}
