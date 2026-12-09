import { useQuery } from "@tanstack/react-query";
import { BookOpen, FileText, GitPullRequestArrow, FileDown, Sparkles } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, getCasoAtual } from "@/api/client";
import type { SintesePanorama } from "@/api/types";
import AudioDrawer from "@/components/AudioDrawer";
import ExportarLeitor, { lerSementeDoLeitor, type SementeExportacao } from "@/components/ExportarLeitor";
import { Cabecalho } from "@/components/Layout";
import { Segmentado, useToast } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { type Aba } from "./sintese/comum";
import { Gerar } from "./sintese/Gerar";
import { Relatorios } from "./sintese/Relatorios";
import { AbaDossies } from "./sintese/Dossies";
import { AbaFatos } from "./sintese/Fatos";
import { AbaLinhaDoTempo } from "./sintese/LinhaDoTempo";
import { AbaTemas } from "./sintese/Temas";
import { AbaFios } from "./sintese/Fios";

// ─── Página ──────────────────────────────────────────────────────────────────

export default function Sintese() {
  const { podeEditar } = useAuth();
  const [sp, setSp] = useSearchParams();
  const conversa = sp.get("conversa") ? Number(sp.get("conversa")) : null;
  const aba = (sp.get("aba") as Aba) || "dossies";
  const tema = sp.get("tema") ? Number(sp.get("tema")) : null;
  const audio = sp.get("audio") ? Number(sp.get("audio")) : null;
  const [gerar, setGerar] = useState<{ conversa?: number } | null>(null);
  const [relatorio, setRelatorio] = useState(false);
  const [leitor, setLeitor] = useState<SementeExportacao | null>(null);
  const toast = useToast();
  const p = useQuery({ queryKey: ["sintese"], queryFn: () => api.get<SintesePanorama>("/sintese") });
  // Vindo do botão Exportar do leitor ao vivo: abre o assistente com a seleção de lá.
  useEffect(() => {
    if (sp.get("exportar") !== "leitor") return;
    const { semente, erro } = lerSementeDoLeitor(getCasoAtual());
    if (erro) toast(erro, "erro");
    setLeitor(semente ?? {});
    setSp(
      (atual) => {
        const n = new URLSearchParams(atual);
        n.delete("exportar");
        n.delete("caso");
        return n;
      },
      { replace: true },
    );
  }, [sp, setSp, toast]);

  const setParams = useCallback(
    (patch: Record<string, string | null>) =>
      setSp(
        (atual) => {
          const n = new URLSearchParams(atual);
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
  const abrirAudio = (id: number) => setParams({ audio: String(id) });
  const fatosRevisar = p.data?.fatos.sugerido ?? 0;
  const fiosAbertos = p.data?.fios.aberto ?? 0;

  return (
    <div className="flex h-full">
      <div className="flex min-w-0 flex-1 flex-col">
        <Cabecalho
          titulo="Síntese"
          sub="Dossiê de cada conversa, fatos, linha do tempo, temas e fios abertos — redigidos pela IA a partir da triagem, para revisão."
        >
          <button className="btn" onClick={() => setLeitor({})} title="Leitor de conversas: ao vivo ou pacote para entregar">
            <BookOpen className="size-4" /> Leitor
          </button>
          <button className="btn" onClick={() => setRelatorio(true)}>
            <FileDown className="size-4" /> Relatório
          </button>
          {podeEditar && (
            <button className="btn btn-primary" onClick={() => setGerar({})}>
              <Sparkles className="size-4" /> Gerar síntese
            </button>
          )}
        </Cabecalho>
        <div className="flex items-center gap-3 border-b border-border px-6 py-2">
          <Segmentado
            valor={aba}
            onChange={(v) => setParams({ aba: v === "dossies" ? null : v, tema: null })}
            opcoes={[
              {
                valor: "dossies",
                rotulo: (
                  <>
                    <FileText className="mr-1 inline size-3.5" />
                    Dossiês{p.data ? <span className="ml-1 text-faint">({p.data.dossies})</span> : null}
                  </>
                ),
              },
              { valor: "fatos", rotulo: <>Fatos{fatosRevisar ? <span className="ml-1 text-warn">({fatosRevisar} a revisar)</span> : null}</> },
              { valor: "tempo", rotulo: "Linha do tempo" },
              { valor: "temas", rotulo: <>Temas{p.data?.temas ? <span className="ml-1 text-faint">({p.data.temas})</span> : null}</> },
              {
                valor: "fios",
                rotulo: (
                  <>
                    <GitPullRequestArrow className="mr-1 inline size-3.5" />
                    Fios abertos{fiosAbertos ? <span className="ml-1 text-warn">({fiosAbertos})</span> : null}
                  </>
                ),
              },
            ]}
          />
        </div>
        <div className="flex min-h-0 flex-1 flex-col overflow-y-auto">
          {aba === "dossies" && (
            <AbaDossies sel={conversa} setSel={(id) => setParams({ conversa: String(id) })} onAudio={abrirAudio} onGerar={(c) => setGerar({ conversa: c })} />
          )}
          {aba === "fatos" && <AbaFatos onAudio={abrirAudio} />}
          {aba === "tempo" && <AbaLinhaDoTempo onAudio={abrirAudio} />}
          {aba === "temas" && <AbaTemas sel={tema} setSel={(id) => setParams({ tema: String(id) })} onAudio={abrirAudio} />}
          {aba === "fios" && <AbaFios onAudio={abrirAudio} />}
        </div>
      </div>
      {audio != null && <AudioDrawer id={audio} termos={[]} onClose={() => setParams({ audio: null })} onSelect={abrirAudio} />}
      {gerar && <Gerar conversa={gerar.conversa} onClose={() => setGerar(null)} />}
      {relatorio && <Relatorios onClose={() => setRelatorio(false)} />}
      {leitor && <ExportarLeitor semente={leitor} onClose={() => setLeitor(null)} />}
    </div>
  );
}
