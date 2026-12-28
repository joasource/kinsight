// "Como ligar no Claude e no agy" e a janela da chave recém-criada, com os comandos prontos.

import { useState } from "react";
import { Modal, Segmentado, useToast } from "@/components/ui";
import { copiarTexto } from "@/lib/copiar";
import { FIM, passosLigar, PROGRAMAS, todosOsComandos, type Programa } from "./ligarMcp";

const CAIXA = "m-0 whitespace-pre-wrap rounded-lg border border-border-strong bg-surface-2 p-3 font-mono text-xs leading-relaxed [overflow-wrap:anywhere]";

/** Copia e lembra qual botão copiou, para ele mesmo dizer "Copiado". */
function useCopiar() {
  const toast = useToast();
  const [copiado, setCopiado] = useState("");
  const copiar = async (texto: string, qual: string) => {
    if (await copiarTexto(texto)) setCopiado(qual);
    else toast("Não foi possível copiar: selecione o texto.", "erro");
  };
  return { copiado, copiar, limpar: () => setCopiado("") };
}

export function GuiaLigar({ onClose }: { onClose: () => void }) {
  const [programa, setPrograma] = useState<Programa>("code");
  const { copiado, copiar, limpar } = useCopiar();
  const passos = passosLigar(programa, window.location.origin);
  return (
    <Modal titulo="Como ligar no Claude e no agy" onClose={onClose} largura="max-w-xl">
      <div className="space-y-4">
        <Segmentado
          valor={programa}
          onChange={(p) => {
            setPrograma(p);
            limpar();
          }}
          opcoes={PROGRAMAS}
        />
        {passos.map((p) => (
          <div key={p.titulo} className="space-y-1.5">
            <div className="text-sm">
              <b>{p.titulo}</b> <span className="text-muted">{p.nota}</span>
            </div>
            <div className="flex flex-wrap items-start gap-2">
              <pre className={`${CAIXA} flex-[1_1_300px]`}>{p.cmd}</pre>
              <button type="button" className="btn" aria-label={`Copiar: ${p.titulo}`} onClick={() => copiar(p.cmd, p.titulo)}>
                {copiado === p.titulo ? "Copiado" : "Copiar"}
              </button>
            </div>
          </div>
        ))}
        <div className="text-sm text-muted">{FIM[programa]} Se só mudou casos ou permissões, não precisa fazer nada disto.</div>
        <div className="flex justify-end">
          <button type="button" className="btn" onClick={onClose}>
            Fechar
          </button>
        </div>
      </div>
    </Modal>
  );
}

/** A chave aparece só aqui, uma vez: fica no estado da janela, nunca no cache de consultas. */
export function ChaveNova({ chave, onClose }: { chave: string; onClose: () => void }) {
  const [programa, setPrograma] = useState<Programa>("code");
  const { copiado, copiar, limpar } = useCopiar();
  const tudo = todosOsComandos(passosLigar(programa, window.location.origin, chave));
  const desktop = programa === "desktop";
  return (
    <Modal titulo="Chave do token" onClose={onClose} largura="max-w-xl">
      <div className="space-y-4">
        <div className="text-sm">Copie agora. Por segurança, a chave não aparece de novo.</div>
        <div className="flex flex-wrap items-start gap-2">
          <div data-chave className={`${CAIXA} flex-[1_1_300px] select-all`}>
            {chave}
          </div>
          <button type="button" className="btn" onClick={() => copiar(chave, "chave")}>
            {copiado === "chave" ? "Copiada" : "Copiar chave"}
          </button>
        </div>
        <div className="space-y-2.5 border-t border-border pt-4">
          <div className="font-semibold">Ligar agora, com a chave já no comando</div>
          <Segmentado
            valor={programa}
            onChange={(p) => {
              setPrograma(p);
              limpar();
            }}
            opcoes={PROGRAMAS}
          />
          <pre data-comandos className={CAIXA}>
            {tudo}
          </pre>
          <div className="text-sm text-muted">
            {desktop
              ? "Cole em Configurações › Desenvolvedor › Editar configuração. Depois, feche e abra o Claude Desktop."
              : "Cole no terminal, no CMD ou no PowerShell: serve igual nos três. Se avisar que não achou o kinsight para remover, siga em frente: é a primeira ligação."}
          </div>
        </div>
        <div className="flex justify-end gap-2">
          <button type="button" className="btn" onClick={onClose}>
            Já copiei
          </button>
          <button type="button" className="btn btn-primary" onClick={() => copiar(tudo, "tudo")}>
            {copiado === "tudo" ? "Copiado" : desktop ? "Copiar trecho" : "Copiar comandos"}
          </button>
        </div>
      </div>
    </Modal>
  );
}
