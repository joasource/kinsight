// Rostos na Central: caixas Imagens, Vídeos e Fotos de perfil, com o que falta em cada; o botão detecta só os
// tipos marcados (e o Google Fotos, se a caixa do topo estiver marcada: a contagem já vem com ele). O agrupamento
// tem botão próprio, para refazê-lo depois de decisões do analista sem detectar de novo. Com fontes escolhidas no
// seletor, a detecção roda só nelas (o agrupamento junta sempre o caso todo).
import { ScanFace, Users } from "lucide-react";
import { useState } from "react";
import type { RitmoEtapa, SituacaoEtapas } from "@/api/types";
import { num } from "@/lib/format";
import { estimativa } from "./Andamento";
import { useOperacao } from "./comum";

type Rostos = NonNullable<SituacaoEtapas["rostos"]>;
type Tipo = keyof Rostos["por_tipo"];

const TIPOS: { tipo: Tipo; rotulo: string; parametro: "imagens" | "videos" | "perfis" }[] = [
  { tipo: "imagem", rotulo: "Imagens", parametro: "imagens" },
  { tipo: "video", rotulo: "Vídeos", parametro: "videos" },
  { tipo: "perfil", rotulo: "Fotos de perfil", parametro: "perfis" },
];

export function AcoesRostos({
  rostos,
  googleFotos,
  fontes = [],
  ritmo,
}: {
  rostos: Rostos;
  googleFotos: boolean;
  fontes?: number[];
  ritmo?: RitmoEtapa | null;
}) {
  const operacao = useOperacao();
  const [marcados, setMarcados] = useState<Record<Tipo, boolean>>({ imagem: true, video: true, perfil: true });
  const comPendente = TIPOS.filter((t) => rostos.por_tipo[t.tipo] > 0);
  const n = comPendente.reduce((soma, t) => soma + (marcados[t.tipo] ? rostos.por_tipo[t.tipo] : 0), 0);
  const est = estimativa(ritmo, n);
  const detectar = () =>
    operacao.mutate({
      operacao: "detectar_rostos",
      parametros: {
        ...Object.fromEntries(TIPOS.map((t) => [t.parametro, marcados[t.tipo]])),
        ...(googleFotos ? { incluir_google_fotos: true } : {}),
        ...(fontes.length ? { fontes } : {}),
      },
    });
  return (
    <>
      {comPendente.length > 0 && (
        <span className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted" role="group" aria-label="Tipos de arquivo para os rostos">
          {comPendente.map((t) => (
            <label key={t.tipo} className="flex items-center gap-1.5">
              <input
                type="checkbox"
                className="size-4 accent-[var(--accent)]"
                checked={marcados[t.tipo]}
                onChange={(e) => setMarcados((m) => ({ ...m, [t.tipo]: e.target.checked }))}
              />
              {t.rotulo} ({num(rostos.por_tipo[t.tipo])})
            </label>
          ))}
        </span>
      )}
      {comPendente.length > 0 && (
        <button className="btn" disabled={operacao.isPending || n === 0} onClick={detectar} title={est?.dica}>
          <ScanFace className="size-3.5" /> Rostos de {num(n)}
          {est && <span className="font-normal text-muted">· {est.texto}</span>}
        </button>
      )}
      {rostos.rostos > 0 && (
        <button
          className="btn"
          disabled={operacao.isPending}
          title="Junta os rostos parecidos em grupos e sugere identidades, sem detectar de novo; mantém as decisões do analista"
          onClick={() => operacao.mutate({ operacao: "agrupar_rostos" })}
        >
          <Users className="size-3.5" /> Agrupar rostos
        </button>
      )}
    </>
  );
}
