import { Contact, ExternalLink, Plus, Sparkles } from "lucide-react";
import { useCallback, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import AudioDrawer from "@/components/AudioDrawer";
import { Cabecalho } from "@/components/Layout";
import { Segmentado } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { AbaNaoIdentificados } from "./pessoas/AbaNaoIdentificados";
import { AbaPessoas } from "./pessoas/AbaPessoas";
import { AbaSugestoes } from "./pessoas/AbaSugestoes";
import { Identificar, NovaEntidade } from "./pessoas/Cadastro";
import { useEntidades } from "./pessoas/comum";

type Aba = "pessoas" | "sugestoes" | "nao";

// ─── Página ──────────────────────────────────────────────────────────────────

export default function Pessoas() {
  const { podeEditar } = useAuth();
  const [sp, setSp] = useSearchParams();
  const aba = (sp.get("aba") as Aba) || "pessoas";
  const sel = sp.get("id") ? Number(sp.get("id")) : null;
  const audio = sp.get("audio") ? Number(sp.get("audio")) : null;
  const [nova, setNova] = useState(false);
  const [identificar, setIdentificar] = useState(false);
  const { data } = useEntidades();

  const setParams = useCallback(
    (patch: Record<string, string | null>) =>
      setSp(
        (p) => {
          const n = new URLSearchParams(p);
          for (const [k, v] of Object.entries(patch)) {
            if (v == null) n.delete(k);
            else n.set(k, v);
          }
          return n;
        },
        { replace: true },
      ),
    [setSp],
  );
  const abrirPerfil = (id: number) => setParams({ aba: null, id: String(id) });
  const abrirAudio = (id: number) => setParams({ audio: String(id) });

  return (
    <div className="flex h-full">
      <div className="flex min-w-0 flex-1 flex-col">
        <Cabecalho titulo="Pessoas" sub="Quem é quem: titulares, alvos do briefing e nomes citados nos áudios, com sugestões da IA para revisão.">
          {podeEditar && (
            <>
              <button className="btn" onClick={() => setIdentificar(true)}>
                <Sparkles className="size-4" /> Buscar sugestões
              </button>
              <button className="btn btn-primary" onClick={() => setNova(true)}>
                <Plus className="size-4" /> Cadastrar
              </button>
            </>
          )}
        </Cabecalho>
        <div className="flex items-center gap-3 border-b border-border px-6 py-2">
          <Segmentado
            valor={aba}
            onChange={(v) => setParams({ aba: v === "pessoas" ? null : v })}
            opcoes={[
              {
                valor: "pessoas",
                rotulo: (
                  <>
                    <Contact className="mr-1 inline size-3.5" />
                    Cadastro
                  </>
                ),
              },
              { valor: "sugestoes", rotulo: <>Sugestões{data?.pendentes ? <span className="ml-1 text-warn">({data.pendentes})</span> : null}</> },
              { valor: "nao", rotulo: "Não identificados" },
            ]}
          />
          {sel != null && aba === "pessoas" && (
            <Link to={`/explorar?entidade=${sel}`} className="ml-auto text-xs text-accent hover:underline">
              <ExternalLink className="mr-1 inline size-3" />
              Filtrar o Explorador por esta pessoa
            </Link>
          )}
        </div>
        <div className="flex min-h-0 flex-1 flex-col overflow-y-auto">
          {aba === "pessoas" && <AbaPessoas sel={sel} setSel={(id) => setParams({ id: String(id) })} onAudio={abrirAudio} />}
          {aba === "sugestoes" && <AbaSugestoes onAudio={abrirAudio} onPerfil={abrirPerfil} />}
          {aba === "nao" && <AbaNaoIdentificados onAudio={abrirAudio} onPerfil={abrirPerfil} />}
        </div>
      </div>
      {audio != null && <AudioDrawer id={audio} termos={[]} onClose={() => setParams({ audio: null })} onSelect={abrirAudio} />}
      {nova && <NovaEntidade onClose={() => setNova(false)} aoCriar={abrirPerfil} />}
      {identificar && <Identificar onClose={() => setIdentificar(false)} />}
    </div>
  );
}
