import { Copy } from "lucide-react";
import type { AudioDetalhe } from "@/api/types";
import { Bloco, Linha } from "@/components/BlocoDrive";
import { useToast } from "@/components/ui";

// O que a Minha Atividade do Google diz da ação (ingest/google/atividade.py).
type Atividade = {
  produto?: string;
  produto_original?: string;
  grupo?: string;
  acao?: string;
  url?: string;
  dominio?: string;
  canal?: string;
  detalhes?: string[];
  vezes?: number;
  com_e_sem_porque?: boolean;
  local?: { lat: number; lon: number };
};

/** Bloco da atividade registrada na conta Google. O endereço é só texto: abrir o site denunciaria a investigação. */
export function BlocoAtividade({ a }: { a: AudioDetalhe }) {
  const toast = useToast();
  const m = a.detalhes?.atividade as Atividade | undefined;
  if (!m) return null;
  const copiar = (v: string) => navigator.clipboard.writeText(v).then(() => toast("Endereço copiado"));
  return (
    <Bloco titulo="Minha Atividade">
      <div className="divide-y divide-border/50 rounded-lg border border-border px-3 py-1">
        <Linha rotulo="Produto">{m.produto}</Linha>
        <Linha rotulo="Ação original">{m.acao}</Linha>
        <Linha rotulo="Endereço">
          {m.url && (
            <>
              <span className="font-mono break-all">{m.url}</span>{" "}
              <button className="text-accent" aria-label="Copiar o endereço" onClick={() => copiar(m.url!)}>
                <Copy className="inline size-3" />
              </button>
            </>
          )}
        </Linha>
        <Linha rotulo="Domínio">{m.dominio}</Linha>
        <Linha rotulo="Canal">{m.canal}</Linha>
        <Linha rotulo="Detalhes do Google">{m.detalhes?.join(", ")}</Linha>
        <Linha rotulo="Registros iguais">{m.vezes ? `${m.vezes} vezes no mesmo arquivo` : null}</Linha>
        <Linha rotulo="No HTML original">
          {m.com_e_sem_porque ? "O registro aparece com e sem a explicação “Why is this here?”; conta como um só." : null}
        </Linha>
        <Linha rotulo="Lugar consultado">
          {m.local && (
            <>
              <span className="font-mono">
                {m.local.lat}, {m.local.lon}
              </span>
              <div className="text-warn">Lugar que foi consultado; não é a localização do aparelho.</div>
            </>
          )}
        </Linha>
        <Linha rotulo="Gravação">{m.grupo === "voz" ? "Voz cadastrada na conta Google (treino do Voice Match)" : null}</Linha>
      </div>
    </Bloco>
  );
}
