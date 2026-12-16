import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { Users } from "lucide-react";
import { useState } from "react";
import { api, getCasoAtual, urlFoto } from "@/api/client";
import type { FotosPerfil } from "@/api/types";
import { emPacote } from "@/lib/pacote";

/** Fotos de perfil do WhatsApp em cache no aparelho (UFDR), uma consulta por caso. */
export function useFotos() {
  return useQuery({
    queryKey: ["fotos", getCasoAtual()],
    queryFn: () => api.get<FotosPerfil>("/fotos"),
    staleTime: 300_000,
    enabled: !emPacote(), // o pacote não leva as fotos de perfil: ficam as iniciais
  });
}

const CORES = ["#e17076", "#7bc862", "#65aadd", "#a695e7", "#ee7aae", "#6ec9cb", "#faa774", "#d4a15a", "#4fae4e", "#c47ee0"];
const cor = (s: string) => {
  let h = 0;
  for (const ch of s) h = (h * 31 + (ch.codePointAt(0) ?? 0)) >>> 0;
  return CORES[h % CORES.length];
};
const iniciais = (n: string) => {
  const p = n
    .replace(/[^\p{L}\p{N} ]/gu, " ")
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  return p.length ? (p[0][0] + (p[1]?.[0] ?? "")).toUpperCase() : "#";
};

/** Avatar com a foto de perfil (quando o aparelho tinha) ou as iniciais. ``chaves``: jid, telefone… (a primeira que tiver foto). */
export function Avatar({
  chaves,
  nome,
  grupo,
  className = "size-9 text-sm",
}: {
  chaves: (string | null | undefined)[];
  nome: string;
  grupo?: boolean;
  className?: string;
}) {
  const f = useFotos().data;
  const [falhou, setFalhou] = useState(false);
  const id = chaves.map((k) => (k ? f?.por_chave[k] : undefined)).find((x) => x != null);
  const info = id != null ? f?.fotos[String(id)] : undefined;
  const titulo =
    id != null
      ? `Foto de perfil em cache no aparelho${info?.modificado_em ? ` (modificada em ${info.modificado_em.slice(0, 10).split("-").reverse().join("/")})` : ""} — não necessariamente a atual`
      : undefined;
  return (
    <span
      className={clsx("grid shrink-0 place-items-center overflow-hidden rounded-full font-semibold text-white", className)}
      style={{ background: cor(nome) }}
      title={titulo}
    >
      {id != null && !falhou ? (
        <img src={urlFoto(id)} alt="" loading="lazy" className="size-full object-cover" onError={() => setFalhou(true)} />
      ) : grupo ? (
        <Users className="size-1/2" />
      ) : (
        iniciais(nome)
      )}
    </span>
  );
}
