import type { AudioDetalhe } from "@/api/types";
import { Bloco, Linha } from "@/components/BlocoDrive";
import { dataHora } from "@/lib/format";

// O que a ficha do Google Fotos diz da mídia (ingest/google/fotos.py).
type Fotos = {
  arquivo?: string;
  descricao?: string;
  data_fonte?: string;
  fuso_do_ip?: boolean;
  envio?: { data?: string; ip?: string; fabricante?: string; modelo?: string };
  camera?: { fabricante?: string; modelo?: string };
  local?: { lat?: number; lon?: number; altitude?: number };
  ponto_sugerido?: { nome: string; pontuacao?: number | null }[];
  copia?: boolean;
  sem_ficha?: boolean;
  excluida?: { data?: string; pelo_google?: boolean };
  expurgo?: string;
  albuns?: string[];
  consertada?: boolean;
};

const ORIGEM_DATA: Record<string, string> = {
  EXIF: "gravada na mídia (EXIF)",
  EXIF_UTC: "gravada na mídia (EXIF, em UTC)",
  CLIENT: "informada pelo aparelho ao Google, não gravada na mídia",
  COMPOSITION: "da montagem feita pelo Google",
};
const quando = (v?: string) => (v ? dataHora(v, true) : null);
const juntar = (...v: (string | undefined)[]) => v.filter(Boolean).join(" ") || null;

/** Bloco Google Fotos do item: de onde vem a data, envio, câmera, local gravado e exclusão. */
export function BlocoFotos({ a }: { a: AudioDetalhe }) {
  const f = a.detalhes?.google_fotos as Fotos | undefined;
  if (!f) return null;
  return (
    <Bloco titulo="Google Fotos">
      <div className="divide-y divide-border/50 rounded-lg border border-border px-3 py-1">
        <Linha rotulo="Arquivo">{f.arquivo}</Linha>
        <Linha rotulo="Descrição">{f.descricao}</Linha>
        <Linha rotulo="Data da captura">
          {f.data_fonte && (ORIGEM_DATA[f.data_fonte] ?? f.data_fonte)}
          {f.fuso_do_ip && <div className="text-warn">O fuso foi deduzido pelo Google a partir do IP: o horário pode estar errado.</div>}
        </Linha>
        <Linha rotulo="Enviada em">{quando(f.envio?.data)}</Linha>
        <Linha rotulo="IP do envio">{f.envio?.ip && <span className="font-mono break-all">{f.envio.ip}</span>}</Linha>
        <Linha rotulo="Aparelho do envio">{juntar(f.envio?.fabricante, f.envio?.modelo)}</Linha>
        <Linha rotulo="Câmera">{juntar(f.camera?.fabricante, f.camera?.modelo)}</Linha>
        <Linha rotulo="Local (EXIF)">
          {f.local && (
            <span className="font-mono">
              {f.local.lat}, {f.local.lon}
              {f.local.altitude ? ` · ${Math.round(f.local.altitude)} m` : ""}
            </span>
          )}
        </Linha>
        <Linha rotulo="Lugar reconhecido na imagem">
          {f.ponto_sugerido?.length ? (
            <>
              {[...f.ponto_sugerido]
                .sort((x, y) => (y.pontuacao ?? 0) - (x.pontuacao ?? 0))
                .map((p, i) => (
                  <div key={`${p.nome}-${i}`}>
                    {p.nome}
                    {p.pontuacao != null && ` · pontuação ${p.pontuacao.toFixed(2).replace(".", ",")}`}
                  </div>
                ))}
              <div className="text-warn">Palpite do Google pelo conteúdo da imagem; não é a localização da mídia nem do aparelho.</div>
            </>
          ) : null}
        </Linha>
        <Linha rotulo="Álbuns">{f.albuns?.join(", ")}</Linha>
        <Linha rotulo="Origem">{f.copia ? "Cópia (a ficha a marca como copiada para a conta)" : null}</Linha>
        <Linha rotulo="Excluída">
          {f.excluida && (
            <span className="text-danger">
              {quando(f.excluida.data) ?? "sem data"}
              {f.excluida.pelo_google ? " · pelo próprio Google" : ""}
            </span>
          )}
        </Linha>
        <Linha rotulo="Expurgo previsto">{quando(f.expurgo)}</Linha>
        <Linha rotulo="Ficha">
          {f.sem_ficha ? "O retorno não trouxe a ficha desta mídia." : f.consertada ? "O arquivo da ficha veio com erro e foi consertado na leitura." : null}
        </Linha>
      </div>
    </Bloco>
  );
}
