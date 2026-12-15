import { useQuery } from "@tanstack/react-query";
import { Combine, History, ScanFace, Search } from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "@/api/client";
import { Cabecalho } from "@/components/Layout";
import { type GrupoOpcao } from "@/components/Rostos";
import { Carregando, Erro, Segmentado, Vazio } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { num } from "@/lib/format";
import { semBuscaDeRosto } from "@/lib/pacote";
import { type Lista, type Situacao, useAgrupar } from "./rostos/comum";
import { Grupos } from "./rostos/Grupos";
import { Busca } from "./rostos/Busca";
import { Historico } from "./rostos/Historico";

// ─── Página ──────────────────────────────────────────────────────────────────

type Aba = "grupos" | "busca" | "historico";

export default function Rostos() {
  const { podeEditar } = useAuth();
  const [sp, setSp] = useSearchParams();
  const aba = (sp.get("aba") as Aba) || "grupos";
  const sel = sp.get("grupo") ? Number(sp.get("grupo")) : null;
  const rostoBusca = sp.get("rosto") ? Number(sp.get("rosto")) : null;
  const grupoBusca = sp.get("buscar_grupo") ? Number(sp.get("buscar_grupo")) : null;
  const lista = useQuery({ queryKey: ["rostos", "grupos"], queryFn: () => api.get<Lista>("/rostos/grupos") });
  const sit = useQuery({ queryKey: ["rostos", "situacao"], queryFn: () => api.get<Situacao>("/rostos/situacao") });
  const agrupar = useAgrupar();
  const mudar = (m: Record<string, string | null>) =>
    setSp(
      (p) => {
        const n = new URLSearchParams(p);
        for (const [k, v] of Object.entries(m)) {
          if (v == null) n.delete(k);
          else n.set(k, v);
        }
        return n;
      },
      { replace: true },
    );
  const grupos: GrupoOpcao[] = (lista.data?.itens ?? []).map((g) => ({ id: g.id, rotulo: g.rotulo, entidade: g.entidade, estado: g.estado }));
  const s = sit.data;
  return (
    <div className="flex h-full min-h-0 flex-col">
      <Cabecalho
        titulo="Rostos"
        sub="Rostos das imagens e vídeos agrupados por semelhança, sugestões de quem é cada um e busca por foto: pista, não perícia facial."
      >
        {/* No Caso portátil não há motor nem registro de buscas: só os grupos. */}
        {!semBuscaDeRosto() && (
          <Segmentado
            valor={aba}
            onChange={(v) => mudar({ aba: v === "grupos" ? null : v })}
            opcoes={[
              {
                valor: "grupos",
                rotulo: (
                  <span className="inline-flex items-center gap-1">
                    <ScanFace className="size-3.5" /> Grupos
                  </span>
                ),
              },
              {
                valor: "busca",
                rotulo: (
                  <span className="inline-flex items-center gap-1">
                    <Search className="size-3.5" /> Buscar
                  </span>
                ),
              },
              {
                valor: "historico",
                rotulo: (
                  <span className="inline-flex items-center gap-1">
                    <History className="size-3.5" /> Buscas feitas
                  </span>
                ),
              },
            ]}
          />
        )}
        {podeEditar && aba === "grupos" && (
          <button
            className="btn btn-primary"
            disabled={agrupar.isPending}
            onClick={() => agrupar.mutate()}
            title="Refaz os grupos e as sugestões (rápido, na CPU), mantendo as suas decisões"
          >
            <Combine className="size-4" /> Agrupar rostos
          </button>
        )}
      </Cabecalho>
      {s && (
        <div className="border-b border-border px-6 py-1.5 text-xs text-muted">
          {num(s.examinados)} arquivos examinados
          {s.pendentes > 0 && (
            <>
              {" · "}
              <Link to="/processamento" className="text-warn hover:underline">
                {num(s.pendentes)} a examinar
              </Link>
            </>
          )}{" "}
          · rostos: {num(s.rostos.boa)} bons, {num(s.rostos.media)} médios, {num(s.rostos.ruim)} ruins (pequenos, borrados ou de lado: só na busca)
          {s.marcados > 0 && ` · ${num(s.marcados)} marcados por você`}
        </div>
      )}
      {aba === "busca" ? (
        <Busca grupos={grupos} rosto={rostoBusca} grupo={grupoBusca} limpar={() => mudar({ rosto: null, buscar_grupo: null })} />
      ) : aba === "historico" ? (
        <Historico grupos={grupos} />
      ) : lista.isLoading ? (
        <Carregando />
      ) : lista.error ? (
        <Erro erro={lista.error} />
      ) : !lista.data!.itens.length ? (
        <Vazio titulo="Nenhum grupo de rostos ainda">
          {s && s.examinados === 0 ? (
            <>
              Rode “Rostos” na{" "}
              <Link to="/processamento" className="text-accent hover:underline">
                Central de processamento
              </Link>
              : o agrupamento é feito no fim.
            </>
          ) : (
            "Use “Agrupar rostos”. A busca por foto já funciona com os rostos detectados."
          )}
        </Vazio>
      ) : (
        <Grupos
          lista={lista.data!}
          sel={sel}
          setSel={(id) => mudar({ grupo: id == null ? null : String(id) })}
          onBuscarGrupo={(id) => mudar({ aba: "busca", buscar_grupo: String(id), rosto: null, grupo: null })}
          onBuscarRosto={(id) => mudar({ aba: "busca", rosto: String(id), buscar_grupo: null, grupo: null })}
        />
      )}
    </div>
  );
}
