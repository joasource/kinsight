import { usePC } from "@/lib/celular";
import { Coluna } from "./cruzamento/Coluna";
import { Mesa } from "./cruzamento/Mesa";

/** No computador, a mesa de análise (como a da Análise); no telefone, a tela em coluna. */
export default function Cruzamento() {
  return usePC() ? <Mesa /> : <Coluna />;
}
