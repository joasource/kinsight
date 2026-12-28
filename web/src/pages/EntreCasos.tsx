import clsx from "clsx";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Ban, CircleX, Download, Search, TriangleAlert } from "lucide-react";
import { api } from "@/api/client";
import type { CasoDoCruzamento, CruzamentoEntreCasos } from "@/api/types";
import { Cabecalho } from "@/components/Layout";
import { Carregando, Erro, Segmentado, Vazio } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { num } from "@/lib/format";
import { Casos } from "./entreCasos/Casos";
import { AVISO, comEscolhas, type Escolhas, lerEscolhas, plural, rotuloTipo, TIPOS } from "./entreCasos/comum";
import { Descartados } from "./entreCasos/Descartados";
import { Detalhe } from "./entreCasos/Detalhe";
import { Ignorados } from "./entreCasos/Ignorados";
import { Chave } from "./entreCasos/Lista";
import { type Comparando, Mensagens, SEM_COMPARACAO } from "./entreCasos/Mensagens";
import { Planilha } from "./entreCasos/Planilha";

const POR_PAGINA = 30;

export function SemOQueCruzar({ casos }: { casos: CasoDoCruzamento[] }) {
  const falta =
    casos.length < 2
      ? `Você tem acesso a ${casos.length === 1 ? "um caso só" : "nenhum caso"}.`
      : casos.filter((c) => c.participa).length >= 2
        ? "Há casos prontos desmarcados: marque-os na lista acima."
        : "Para um caso participar: registre a autorização nas Configurações dele e use Atualizar índice.";
  return (
    <Vazio titulo="Ainda não há o que cruzar">
      <p>São precisos pelo menos dois casos marcados, cada um com autorização registrada e índice, para cruzar e para baixar a planilha.</p>
      <p className="mt-2">{falta}</p>
    </Vazio>
  );
}

function Avisos({ r }: { r: CruzamentoEntreCasos }) {
  const nome = (s: string) => r.casos.find((c) => c.slug === s)?.nome ?? s;
  const velhos = r.casos.filter((c) => c.desatualizado);
  const textos = [
    ...(velhos.length ? [`Índice desatualizado em ${velhos.map((c) => c.nome).join(", ")}: pode faltar ou sobrar coisa. Use Atualizar índice.`] : []),
    ...r.pares_mesma_extracao.map(
      (p) => `Mesma extração em ${p.casos.map(nome).join(" e ")} (${p.motivos.join(", ")}): quase tudo coincide, e isso não é vínculo.`,
    ),
  ];
  return textos.map((t) => (
    <div key={t} role="status" className="card flex items-start gap-2 border-warn/40 p-3 text-sm">
      <TriangleAlert className="mt-0.5 size-4 flex-none text-warn" /> {t}
    </div>
  ));
}

export default function EntreCasos() {
  const { admin } = useAuth();
  const [sp, setSp] = useSearchParams();
  const e = lerEscolhas(sp);
  const mudar = (m: Partial<Escolhas>) => setSp((p) => comEscolhas(p, m), { replace: true });
  const [texto, setTexto] = useState("");
  const [verIgnorados, setVerIgnorados] = useState(false);
  const [verDescartados, setVerDescartados] = useState(false);
  const [verPlanilha, setVerPlanilha] = useState(false);
  const [comparando, setComparando] = useState<Comparando>(SEM_COMPARACAO);

  const casosQ = useQuery({ queryKey: ["entre-casos-casos"], queryFn: () => api.get<CasoDoCruzamento[]>("/entre-casos/casos") });
  const casos = casosQ.data ?? [];
  const marcados = casos.filter((c) => !e.fora.includes(c.slug));
  const participantes = marcados.filter((c) => c.participa);
  const escolha = marcados.length < casos.length ? marcados.map((c) => c.slug).join(",") : undefined;
  // Índice refeito (ou que envelheceu) muda a chave das consultas: o resultado se atualiza sem repetir auditoria à toa.
  const versao = participantes.map((c) => `${c.slug} ${c.atualizado_em} ${c.situacao}`).join("|");
  const cruzar = participantes.length >= 2;
  const params = {
    casos: escolha,
    tipos: e.tipos.join(",") || undefined,
    forca_min: e.forca,
    incluir_circulacao: e.circulacao || undefined,
    incluir_sugestoes: e.sugestoes || undefined,
    limite: POR_PAGINA,
    offset: (e.pagina - 1) * POR_PAGINA,
  };
  const q = useQuery({
    queryKey: ["entre-casos-cruzar", versao, params],
    queryFn: () => api.get<CruzamentoEntreCasos>("/entre-casos", params),
    enabled: cruzar && e.ver === "chaves",
    staleTime: Infinity,
    retry: false,
    placeholderData: keepPreviousData,
  });
  const r = cruzar ? q.data : undefined;
  const ocultos = r ? r.ocultos.servico + r.ocultos.circulacao : 0;
  // Descartar ou ignorar encurta a lista: a página que ficou além do fim volta para a última.
  const alem = !!r && r.offset > 0 && r.offset >= r.total;
  const ultima = r ? Math.max(1, Math.ceil(r.total / POR_PAGINA)) : 1;
  useEffect(() => {
    if (alem) setSp((p) => comEscolhas(p, { pagina: ultima }), { replace: true });
  }, [alem, ultima, setSp]);
  const alternarTipo = (t: string) => mudar({ tipos: e.tipos.includes(t) ? e.tipos.filter((x) => x !== t) : [...e.tipos, t] });

  return (
    <div className="flex h-full flex-col">
      <Cabecalho titulo="Cruzamento entre casos" sub="O que os seus casos têm em comum: números, CPF, grupos, arquivos… com as provas de cada um.">
        <button
          type="button"
          className="btn text-xs"
          disabled={!cruzar}
          title={cruzar ? "Baixa em XLSX o que você confirmou, com as provas" : "São precisos pelo menos dois casos participando"}
          onClick={() => setVerPlanilha(true)}
        >
          <Download className="size-3.5" /> Baixar planilha
        </button>
        <button type="button" className="btn text-xs" onClick={() => setVerDescartados(true)}>
          <CircleX className="size-3.5" /> Descartados
        </button>
        {admin && (
          <button type="button" className="btn text-xs" onClick={() => setVerIgnorados(true)}>
            <Ban className="size-3.5" /> Chaves ignoradas
          </button>
        )}
      </Cabecalho>
      <div className="min-h-0 flex-1 overflow-y-auto p-4 md:p-6">
        <div className="mx-auto max-w-6xl space-y-3">
          <div className="flex items-start gap-2 text-sm text-muted">
            <TriangleAlert className="mt-0.5 size-4 flex-none text-warn" /> {AVISO}
          </div>
          {casosQ.isLoading ? (
            <Carregando />
          ) : casosQ.error ? (
            <Erro erro={casosQ.error} />
          ) : (
            <>
              <Casos casos={casos} fora={e.fora} onFora={(fora) => mudar({ fora })} />
              {!cruzar ? (
                <SemOQueCruzar casos={casos} />
              ) : (
                <>
                  <Segmentado
                    valor={e.ver}
                    onChange={(ver) => mudar({ ver })}
                    opcoes={[
                      { valor: "chaves", rotulo: "Chaves em comum" },
                      { valor: "mensagens", rotulo: "Mensagens em comum" },
                    ]}
                  />
                  {e.ver === "mensagens" ? (
                    <Mensagens casos={participantes} estado={comparando} onEstado={setComparando} />
                  ) : (
                    <>
                      <div className="card space-y-3 p-3">
                        <form
                          className="flex flex-wrap gap-2"
                          onSubmit={(ev) => {
                            ev.preventDefault();
                            if (texto.trim()) mudar({ chave: texto.trim() });
                          }}
                        >
                          <label className="min-w-0 flex-1 basis-64">
                            <span className="label mb-1 block">Onde aparece</span>
                            <input
                              className="input w-full text-sm"
                              placeholder="Número, CPF, e-mail, placa, IMEI, grupo ou arquivo"
                              title="Para arquivo, o SHA-256; para grupo, o identificador que termina em @g.us. Valor ambíguo: escreva tipo:valor, como cpf:000…"
                              maxLength={600}
                              value={texto}
                              onChange={(ev) => setTexto(ev.target.value)}
                            />
                          </label>
                          <button className="btn btn-primary self-end" disabled={!texto.trim()}>
                            <Search className="size-4" /> Procurar
                          </button>
                        </form>
                        <div>
                          <div className="label mb-1">Tipo (nenhum marcado = todos)</div>
                          <div className="flex flex-wrap gap-1">
                            {TIPOS.map((t) => (
                              <button
                                type="button"
                                key={t}
                                aria-pressed={e.tipos.includes(t)}
                                onClick={() => alternarTipo(t)}
                                className={clsx("chip", e.tipos.includes(t) ? "border-accent text-accent" : "hover:text-text")}
                              >
                                {rotuloTipo(t)}
                              </button>
                            ))}
                          </div>
                        </div>
                        <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
                          <div className="flex items-center gap-2">
                            <span className="label">Mostrar</span>
                            <Segmentado
                              valor={e.forca}
                              onChange={(forca) => mudar({ forca })}
                              opcoes={[
                                { valor: "forte", rotulo: "Só fortes" },
                                { valor: "media", rotulo: "Fortes e médias" },
                                { valor: "fraca", rotulo: "Todas" },
                              ]}
                            />
                          </div>
                          <label className="flex items-center gap-1.5 text-xs text-muted">
                            <input type="checkbox" checked={e.circulacao} onChange={(ev) => mudar({ circulacao: ev.target.checked })} />
                            Mostrar serviço e arquivos em circulação{!e.circulacao && ocultos > 0 && ` (${plural(ocultos, "oculto", "ocultos")})`}
                          </label>
                          <label className="flex items-center gap-1.5 text-xs text-muted">
                            <input type="checkbox" checked={e.sugestoes} onChange={(ev) => mudar({ sugestoes: ev.target.checked })} />
                            Mostrar sugestões não confirmadas
                          </label>
                        </div>
                      </div>
                      {r && <Avisos r={r} />}
                      {q.isLoading ? (
                        <Carregando texto="Cruzando os casos…" />
                      ) : q.error ? (
                        <Erro erro={q.error} />
                      ) : (
                        r && (
                          <>
                            <div className="text-xs text-muted">
                              {plural(r.total, "chave em comum", "chaves em comum")} · ao todo: {plural(r.totais.forte, "forte", "fortes")},{" "}
                              {plural(r.totais.media, "média", "médias")}, {plural(r.totais.fraca, "fraca", "fracas")}
                            </div>
                            {r.chaves.length === 0 ? (
                              <Vazio titulo="Nada em comum com esses filtros">
                                {e.forca !== "fraca" && r.totais.fraca > 0 && "Há coincidências fracas: escolha Todas para vê-las."}
                              </Vazio>
                            ) : (
                              r.chaves.map((c) => <Chave key={c.uso} c={c} casos={r.casos} onAbrir={(chave) => mudar({ chave })} />)
                            )}
                            {r.total > POR_PAGINA && (
                              <nav className="flex items-center justify-center gap-3 text-xs" aria-label="Páginas">
                                <button type="button" className="btn text-xs" disabled={e.pagina <= 1} onClick={() => mudar({ pagina: e.pagina - 1 })}>
                                  Anterior
                                </button>
                                <span className="tabular-nums text-muted">
                                  {num(r.offset + 1)}–{num(Math.min(r.offset + POR_PAGINA, r.total))} de {num(r.total)}
                                </span>
                                <button
                                  type="button"
                                  className="btn text-xs"
                                  disabled={r.offset + POR_PAGINA >= r.total}
                                  onClick={() => mudar({ pagina: e.pagina + 1 })}
                                >
                                  Próxima
                                </button>
                              </nav>
                            )}
                          </>
                        )
                      )}
                    </>
                  )}
                </>
              )}
            </>
          )}
        </div>
      </div>
      {e.chave && casosQ.data && participantes.length > 0 && (
        <Detalhe
          chave={e.chave}
          casos={escolha}
          sugestoes={e.sugestoes}
          versao={versao}
          escrita={new Set(casos.filter((c) => c.nivel === "escrita").map((c) => c.slug))}
          admin={admin}
          onClose={() => mudar({ chave: null })}
        />
      )}
      {verDescartados && (
        <Descartados
          onAbrir={
            participantes.length > 0
              ? (chave) => {
                  setVerDescartados(false);
                  mudar({ chave });
                }
              : undefined
          }
          onClose={() => setVerDescartados(false)}
        />
      )}
      {verIgnorados && <Ignorados onClose={() => setVerIgnorados(false)} />}
      {verPlanilha && cruzar && <Planilha casos={escolha} nomes={participantes.map((c) => c.nome)} onClose={() => setVerPlanilha(false)} />}
    </div>
  );
}
