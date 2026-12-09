import { useQuery } from "@tanstack/react-query";
import { Mic, ScanFace } from "lucide-react";
import { useMemo, useState } from "react";
import { api } from "@/api/client";
import { Carregando, Vazio } from "@/components/ui";
import { num } from "@/lib/format";
import { enderecoLeitor } from "./Destinos";
import { dataLocal } from "./listas";

// Vozes e rostos do pacote: só as pessoas que o analista confirmou (as mesmas que o relatório e o leitor mostram), com os itens do
// pacote em que aparecem e, quando o pacote leva os arquivos, até três recortes de rosto (export/portatil/biometria.py). Só leitura.

interface ItemBio {
  id: number;
  conversa_id: number | null;
  ts: string | null;
}
interface PessoaBio {
  nome: string;
  alvo: boolean;
  rostos: {
    n_rostos: number;
    n_arquivos: number;
    n_itens: number;
    itens: ItemBio[];
    cortado: boolean;
    amostras: { arquivo: string; sha256: string; item_id: number; conversa_id: number | null; qualidade: string }[];
  } | null;
  voz: { n_audios: number; n_vozes: number; itens: ItemBio[]; cortado: boolean } | null;
}
interface DadosBio {
  aviso: string;
  pessoas: PessoaBio[];
  conversas: Record<string, string>;
}

const abrir = (conversa: number | null, item: number) => conversa && window.location.assign(enderecoLeitor(conversa, item));

function Itens({ itens, cortado, nomes }: { itens: ItemBio[]; cortado: boolean; nomes: Record<string, string> }) {
  const [tudo, setTudo] = useState(false);
  const visiveis = tudo ? itens : itens.slice(0, 8);
  return (
    <div className="mt-2">
      <ul className="divide-y divide-border rounded-lg border border-border text-xs">
        {visiveis.map((i) => (
          <li key={i.id}>
            <button className="flex w-full items-baseline gap-3 px-3 py-1.5 text-left hover:bg-surface-2" onClick={() => abrir(i.conversa_id, i.id)}>
              <span className="w-28 shrink-0 tabular-nums text-muted">{dataLocal(i.ts)}</span>
              <span className="min-w-0 flex-1 truncate">{i.conversa_id != null ? (nomes[String(i.conversa_id)] ?? `Conversa ${i.conversa_id}`) : "—"}</span>
              <span className="shrink-0 text-faint">item #{i.id}</span>
            </button>
          </li>
        ))}
      </ul>
      {itens.length > 8 && (
        <button className="btn btn-ghost mt-1 px-2 text-xs" onClick={() => setTudo((v) => !v)}>
          {tudo ? "Mostrar menos" : `Mostrar os ${num(itens.length)} itens`}
        </button>
      )}
      {cortado && <p className="mt-1 text-xs text-warn">O pacote lista só os {num(itens.length)} primeiros itens.</p>}
    </div>
  );
}

export default function BiometriaPortatil() {
  const { data, isLoading } = useQuery({ queryKey: ["portatil-biometria"], queryFn: () => api.get<DadosBio>("/portatil/biometria") });
  const [q, setQ] = useState("");
  const pessoas = useMemo(() => (data?.pessoas ?? []).filter((p) => !q.trim() || p.nome.toLowerCase().includes(q.trim().toLowerCase())), [data, q]);
  if (isLoading || !data) return <Carregando />;
  return (
    <div className="mx-auto max-w-4xl space-y-4">
      <header>
        <h1 className="text-xl font-semibold tracking-tight">Vozes e rostos</h1>
        <p className="mt-1 text-sm text-muted">Pessoas que o analista confirmou pela voz e pelo rosto, nos itens deste pacote.</p>
      </header>
      <p className="card border-warn/40 p-3 text-xs text-warn" role="note">
        {data.aviso} Vozes são agrupadas automaticamente: pista para orientar a análise, não perícia de comparação de locutor. Só entra aqui o que o analista
        confirmou; grupos sem identidade e sugestões não vão no pacote.
      </p>
      {data.pessoas.length === 0 ? (
        <Vazio titulo="Nenhuma pessoa confirmada neste pacote">O analista não confirmou voz nem rosto de ninguém nos itens levados.</Vazio>
      ) : (
        <>
          <input className="input h-8 w-full py-1 text-sm sm:w-72" placeholder="Procurar pessoa…" value={q} onChange={(e) => setQ(e.target.value)} />
          {pessoas.map((p) => (
            <section key={p.nome} className="card space-y-3 p-4">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-base font-semibold">{p.nome}</h2>
                {p.alvo && <span className="chip border-accent/50 py-0 text-[0.625rem] text-accent">alvo</span>}
              </div>
              {p.rostos && (
                <div>
                  <div className="flex items-center gap-2 text-sm font-medium">
                    <ScanFace className="size-4 text-accent" /> Pelo rosto
                    <span className="text-xs font-normal text-muted">
                      {num(p.rostos.n_rostos)} {p.rostos.n_rostos === 1 ? "rosto" : "rostos"} em {num(p.rostos.n_arquivos)}{" "}
                      {p.rostos.n_arquivos === 1 ? "arquivo" : "arquivos"} · {num(p.rostos.n_itens)} {p.rostos.n_itens === 1 ? "item" : "itens"}
                    </span>
                  </div>
                  {p.rostos.amostras.length > 0 && (
                    <div className="mt-2 flex flex-wrap gap-2">
                      {p.rostos.amostras.map((a) => (
                        <button
                          key={a.arquivo}
                          className="overflow-hidden rounded-lg border border-border"
                          title={`Abrir o item #${a.item_id} no leitor (recorte de qualidade ${a.qualidade})`}
                          onClick={() => abrir(a.conversa_id, a.item_id)}
                        >
                          <img src={a.arquivo} alt={`Recorte do rosto de ${p.nome}`} className="size-24 object-cover" />
                        </button>
                      ))}
                    </div>
                  )}
                  <Itens itens={p.rostos.itens} cortado={p.rostos.cortado} nomes={data.conversas} />
                </div>
              )}
              {p.voz && (
                <div>
                  <div className="flex items-center gap-2 text-sm font-medium">
                    <Mic className="size-4 text-accent" /> Pela voz
                    <span className="text-xs font-normal text-muted">
                      {num(p.voz.n_audios)} {p.voz.n_audios === 1 ? "áudio" : "áudios"}
                    </span>
                  </div>
                  <Itens itens={p.voz.itens} cortado={p.voz.cortado} nomes={data.conversas} />
                </div>
              )}
            </section>
          ))}
        </>
      )}
    </div>
  );
}
