import { usePC } from "@/lib/celular";
import { Celular } from "./entreCasos/Celular";
import { Mesa } from "./entreCasos/Mesa";

export { SemOQueCruzar } from "./entreCasos/SemOQueCruzar";

/** No computador, a mesa de análise; no telefone, a tela em coluna. */
export default function EntreCasos() {
  return usePC() ? <Mesa /> : <Celular />;
}
