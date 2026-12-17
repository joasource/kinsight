import { FileText, Hash, MessagesSquare, Sigma } from "lucide-react";
import type { Previas } from "@/api/types";
import { Carregando, Kpi } from "@/components/ui";
import { num } from "@/lib/format";
import type { Destino } from "./tipos";

type PreviaMarkdown = Previas["exportar_markdown"];

const ROTULO_TIPO: Record<string, string> = {
  audio: "áudios",
  texto: "mensagens",
  imagem: "imagens",
  video: "vídeos",
  documento: "documentos",
  figurinha: "figurinhas",
  ligacao: "ligações",
  sistema: "avisos",
  outro: "outros",
};

/** O que a seleção traria: conversas, itens, tokens e arquivos estimados, as maiores conversas e o aviso de autorização. */
export function Previa({
  pv,
  carregando,
  destino,
  setDestino,
}: {
  pv: PreviaMarkdown | undefined;
  carregando: boolean;
  destino: Destino;
  setDestino: (d: Destino) => void;
}) {
  return (
    <div className="card space-y-3 p-4">
      <div className="text-sm font-medium">O que o pacote traria</div>
      {!pv ? (
        carregando ? (
          <Carregando />
        ) : (
          <div className="text-sm text-muted">Nada a mostrar ainda.</div>
        )
      ) : (
        <>
          <div className="grid grid-cols-2 gap-2">
            <Kpi rotulo="Conversas" valor={num(pv.conversas)} icone={<MessagesSquare className="size-4" />} />
            <Kpi rotulo="Itens" valor={num(pv.itens)} icone={<FileText className="size-4" />} />
            <Kpi
              rotulo="Tokens (estimados)"
              valor={num(pv.tokens_estimados)}
              icone={<Sigma className="size-4" />}
              tom={pv.tokens_estimados > 1_000_000 ? "warn" : "accent"}
            />
            <Kpi rotulo="Arquivos" valor={num(pv.arquivos)} icone={<Hash className="size-4" />} />
          </div>
          {pv.inicio && (
            <div className="text-xs text-muted">
              De {pv.inicio} a {pv.fim} ·{" "}
              {Object.entries(pv.itens_por_tipo)
                .map(([t, n]) => `${num(n)} ${ROTULO_TIPO[t] ?? t}`)
                .join(", ")}
            </div>
          )}
          {pv.maiores.length > 0 && (
            <details className="text-xs">
              <summary className="cursor-pointer text-muted">As conversas que mais pesam</summary>
              <ul className="mt-1 space-y-0.5">
                {pv.maiores.map((m) => (
                  <li key={m.id}>
                    #{m.id} {m.nome}{" "}
                    <span className="text-faint">
                      · {num(m.itens)} itens · ~{num(m.tokens)} tokens
                    </span>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </>
      )}
      <label className="block text-xs font-medium text-muted">
        Para onde o pacote vai
        <select className="input mt-1 block w-full text-sm" value={destino} onChange={(e) => setDestino(e.target.value as Destino)}>
          <option value="arquivo">Só guardar o arquivo</option>
          <option value="ia_local">IA local (nesta máquina ou na instituição)</option>
          <option value="ia_externa">IA externa (fora da instituição)</option>
        </select>
      </label>
      {pv?.avisos.map((a) => (
        <div key={a} className="rounded-lg border border-warn/50 p-2 text-xs text-warn" role="status">
          {a}
        </div>
      ))}
      {pv?.destino === "ia_externa" && pv.autorizacao && (
        <div className="text-xs text-muted">
          Autorização registrada no caso: <span className="text-fg">{pv.autorizacao}</span>
        </div>
      )}
      <div className="text-xs text-faint">
        O kinsight não envia nada a ninguém: você leva o pacote até a outra IA. O destino fica no manifesto e na auditoria.
      </div>
    </div>
  );
}
