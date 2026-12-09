import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { Filter, Link2 } from "lucide-react";
import { Link } from "react-router-dom";
import { useState } from "react";
import { api } from "@/api/client";
import type { ListaIdentificadores } from "@/api/types";
import { Carregando, Segmentado, Vazio } from "@/components/ui";
import { num } from "@/lib/format";
import { ROTULO_TIPO } from "@/lib/identificadores";
import { Linha } from "@/pages/Identificadores";
import type { ManifestoPacote } from "./manifesto";
import { filtrosDeMascaraDoPacote } from "./mascarasItens";

type Onde = "todos" | "conversas" | "fontes";
type Decisao = "todos" | "pendente" | "confirmado" | "descartado";
const TIPOS = Object.keys(ROTULO_TIPO);

// Identificadores citados do pacote: a mesma linha da interface, com os filtros rodando no navegador sobre a lista
// gravada (portatil/listas.ts). Só leitura; os valores já são contados só sobre o que está no pacote.
export default function IdentificadoresPortatil({ m }: { m: ManifestoPacote }) {
  const [tipos, setTipos] = useState<string[]>([]);
  const [onde, setOnde] = useState<Onde>(m.fontes.length > 1 ? "fontes" : "todos");
  const [decisao, setDecisao] = useState<Decisao>("todos");
  const [ligados, setLigados] = useState(false);
  const [servico, setServico] = useState(false);
  const [q, setQ] = useState("");
  const params = {
    tipos: tipos.join(",") || undefined,
    min_fontes: onde === "fontes" ? 2 : undefined,
    min_conversas: onde === "conversas" ? 2 : undefined,
    decisao: decisao === "todos" ? undefined : decisao,
    ligados: ligados || undefined,
    servico: servico || undefined,
    q: q.trim() || undefined,
  };
  const lista = useQuery({
    queryKey: ["identificadores", params],
    queryFn: () => api.get<ListaIdentificadores>("/identificadores", params),
    placeholderData: (antes) => antes,
  });
  const d = lista.data;
  const nomeF = (id: number) => {
    const f = m.fontes.find((x) => x.id === id);
    return f?.rotulo || f?.tipo || `Fonte #${id}`;
  };
  const naAnalise = filtrosDeMascaraDoPacote().identificadores; // só com o Explorador e as fatias de identificador no pacote
  const alternarTipo = (t: string) => setTipos((x) => (x.includes(t) ? x.filter((y) => y !== t) : [...x, t]));

  return (
    <div className="mx-auto max-w-6xl space-y-3">
      <header>
        <h1 className="text-xl font-semibold tracking-tight">Identificadores citados</h1>
        <p className="mt-1 text-sm text-muted">
          Telefones, CPF/CNPJ, chaves PIX, e-mails, placas, códigos de rastreio, links e IMEIs citados nas mensagens deste pacote, e onde mais aparecem nele.
        </p>
      </header>
      {m.identificadores && m.identificadores.total > m.identificadores.gravados && (
        <div className="card border-warn/50 p-3 text-xs text-warn" role="status">
          O pacote guarda só os {num(m.identificadores.gravados)} identificadores que aparecem em mais lugares, de {num(m.identificadores.total)} no recorte: a
          busca e as contagens por tipo valem só para eles.
        </div>
      )}
      <div className="card space-y-2 p-3">
        <div className="flex flex-wrap items-center gap-2">
          <Segmentado<Onde>
            valor={onde}
            onChange={setOnde}
            opcoes={[
              { valor: "todos", rotulo: "Todos" },
              { valor: "conversas", rotulo: "Em 2+ conversas" },
              { valor: "fontes", rotulo: "Em 2+ aparelhos" },
            ]}
          />
          <Segmentado<Decisao>
            valor={decisao}
            onChange={setDecisao}
            opcoes={[
              { valor: "todos", rotulo: "Todos" },
              { valor: "pendente", rotulo: "A decidir" },
              { valor: "confirmado", rotulo: "Confirmados" },
              { valor: "descartado", rotulo: "Descartados" },
            ]}
          />
          <label
            className="flex items-center gap-1.5 text-xs text-muted"
            title="Só os que são conta, interlocutor, membro, contato da agenda, chave PIX ou pessoa do caso"
          >
            <input type="checkbox" checked={ligados} onChange={(e) => setLigados(e.target.checked)} />
            <Link2 className="size-3.5" /> Ligados a alguém do caso
          </label>
          <input className="input ml-auto h-8 w-full py-1 text-sm sm:w-56" placeholder="Procurar valor…" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <div className="flex flex-wrap gap-1">
          {TIPOS.map((t) => (
            <button
              type="button"
              key={t}
              aria-pressed={tipos.includes(t)}
              onClick={() => alternarTipo(t)}
              className={clsx("chip", tipos.includes(t) ? "border-accent text-accent" : "hover:text-text")}
            >
              {ROTULO_TIPO[t]}
              {d?.por_tipo[t] != null && <span className="text-muted tabular-nums">{num(d.por_tipo[t])}</span>}
            </button>
          ))}
        </div>
      </div>
      {lista.isLoading ? (
        <Carregando texto="Lendo os identificadores…" />
      ) : lista.error ? (
        <div className="card border-danger/40 p-5 text-sm text-danger">{(lista.error as Error).message}</div>
      ) : !d || d.total === 0 ? (
        <Vazio titulo="Nenhum identificador">Nada com esses filtros neste pacote.</Vazio>
      ) : (
        <>
          <div className="text-xs text-muted">
            {num(d.total)} {d.total === 1 ? "identificador" : "identificadores"}
            {d.cortado && ` · mostrando os ${num(d.identificadores.length)} que aparecem em mais lugares`} · ordem: mais aparelhos, mais conversas, mais itens
            {d.ocultos_servico > 0 && (
              <>
                {" · "}
                <button type="button" className="text-accent hover:underline" onClick={() => setServico(true)}>
                  mostrar {num(d.ocultos_servico)} só de mensagens de serviço
                </button>
              </>
            )}
            {servico && (
              <>
                {" · "}
                <button type="button" className="text-accent hover:underline" onClick={() => setServico(false)}>
                  ocultar os de mensagens de serviço
                </button>
              </>
            )}
          </div>
          <div className="space-y-2">
            {d.identificadores.map((i) => (
              <div key={`${i.tipo}:${i.valor_norm}`}>
                <Linha i={i} nomeF={nomeF} podeEditar={false} onDecidir={() => undefined} />
                {naAnalise && (
                  <div className="mt-0.5 text-right">
                    <Link
                      to={`/explorador?identificador=${encodeURIComponent(`${i.tipo}:${i.valor_norm}`)}`}
                      className="inline-flex items-center gap-1 text-xs text-accent hover:underline"
                    >
                      <Filter className="size-3" /> Ver os itens na Análise
                    </Link>
                  </div>
                )}
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
