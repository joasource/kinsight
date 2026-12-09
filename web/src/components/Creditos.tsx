import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { api } from "@/api/client";
import type { Sobre } from "@/api/types";

// Versão (+ commit em execução) e desenvolvedor vêm do servidor (kinsight/versao.py), fonte única também do CLI e do Word.
export function useSobre() {
  return useQuery({ queryKey: ["sobre"], queryFn: () => api.get<Sobre>("/sobre"), staleTime: Infinity });
}

export function Creditos({ compacto, className }: { compacto?: boolean; className?: string }) {
  const { data } = useSobre();
  if (!data) return null;
  if (compacto)
    return (
      <div
        className={clsx("text-[0.625rem] leading-snug text-faint", className)}
        title={`kinsight ${data.versao}${data.commit ? ` (${data.commit})` : ""} · ${data.desenvolvedor} · ${data.email}`}
      >
        kinsight {data.versao} · desenvolvido por {data.desenvolvedor}
        <a href={`mailto:${data.email}`} className="block truncate hover:text-muted">
          {data.email}
        </a>
      </div>
    );
  return (
    <div className={clsx("text-center text-[0.6875rem] leading-relaxed text-faint", className)}>
      <span title={data.commit ? `commit ${data.commit}` : undefined}>kinsight {data.versao}</span> · desenvolvido por{" "}
      <span className="text-muted">{data.desenvolvedor}</span>
      <br />
      <a href={`mailto:${data.email}`} className="hover:text-muted">
        {data.email}
      </a>
    </div>
  );
}
