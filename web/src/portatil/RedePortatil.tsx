import Rede from "@/pages/Rede";

// A Rede de vínculos do pacote: a mesma página da interface (cytoscape, camadas, comunidades, rede de uma pessoa), com os dados que
// o exportador gravou sobre o recorte — a rede inteira e uma por visão salva (export/portatil/rede.py). Sem filtros nem escolha de
// aparelhos, que pediriam ao servidor uma rede nova; a página esconde esses controles dentro do pacote (`emPacote`).
export default function RedePortatil() {
  return (
    <div className="-m-4 h-[calc(100dvh-1rem)] min-h-[30rem] md:-m-8 md:h-dvh">
      <Rede />
    </div>
  );
}
