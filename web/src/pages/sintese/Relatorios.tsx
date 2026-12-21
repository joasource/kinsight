import { useMutation, useQuery } from "@tanstack/react-query";
import { Download, FileDown } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, urlRelatorio, previaDe } from "@/api/client";
import type { RelatorioGerado, ResumoVisaoRede, Tarefa } from "@/api/types";
import { usePastaDestino } from "@/components/PastaDestino";
import { Carregando, Erro, Modal, useToast } from "@/components/ui";
import { Conclusao } from "./Conclusao";
import { useAuth } from "@/lib/auth";
import { dataHora, num, TIPO_ITEM } from "@/lib/format";
import { useMarcadores } from "@/lib/marcadores";
import { msgErro } from "./comum";

// ─── Relatório (Etapa 3d) ────────────────────────────────────────────────────

/** Acima disto no Anexo I, a prévia avisa que o relatório vai ficar grande (nada é cortado). */
const ANEXO_GRANDE = 300;

const tamanho = (b: number) => (b > 1e6 ? `${(b / 1e6).toFixed(1).replace(".", ",")} MB` : `${Math.max(1, Math.round(b / 1e3))} kB`);

export function Relatorios({ onClose }: { onClose: () => void }) {
  const nav = useNavigate();
  const toast = useToast();
  const { podeEditar } = useAuth();
  const [soRevisado, setSoRevisado] = useState(true);
  const [copiar, setCopiar] = useState(true);
  const [visoesRede, setVisoesRede] = useState<number[]>([]);
  const [marcadores, setMarcadores] = useState<string[]>([]);
  const [soMarcadoresMarcado, setSoMarcadores] = useState(false);
  const soMarcadores = soMarcadoresMarcado && marcadores.length > 0;
  const [conclusaoPendente, setConclusaoPendente] = useState(false);
  const {
    pasta: pastaDestino,
    invalido: destinoInvalido,
    bloco: blocoDestino,
  } = usePastaDestino({
    notaOutra:
      "A pasta é criada se não existir e o servidor precisa poder gravar nela (com o contêiner, ela precisa estar montada nele). O relatório vai numa pasta própria dentro dela. Fora da pasta do caso, ele não aparece em “Relatórios gerados”: o caminho completo fica no resultado da tarefa.",
  });
  const params = {
    so_revisado: soRevisado && !soMarcadores,
    copiar_audios: copiar,
    rede_visoes: visoesRede,
    marcadores,
    so_marcadores: soMarcadores,
  };
  const mk = useMarcadores();
  const visoes = useQuery({ queryKey: ["rede-visoes"], queryFn: () => api.get<ResumoVisaoRede[]>("/rede/visoes"), enabled: podeEditar });
  const previa = useQuery({
    queryKey: ["previa-relatorio", params],
    queryFn: () => previaDe("relatorio", params),
    enabled: podeEditar,
  });
  const lista = useQuery({ queryKey: ["relatorios"], queryFn: () => api.get<{ itens: RelatorioGerado[] }>("/sintese/relatorios") });
  const criar = useMutation({
    mutationFn: () => api.post<Tarefa>("/tarefas", { operacao: "relatorio", parametros: { ...params, pasta_destino: pastaDestino } }),
    onSuccess: (t) => nav(`/tarefas/${t.id}`),
    onError: (e) => toast(msgErro(e), "erro"),
  });
  const pv = previa.data;
  const msgs = !!pv?.mensagens;
  const capaIncompleta = pv && (!pv.capa.orgao || !pv.capa.procedimento || !pv.capa.responsavel);
  return (
    <Modal titulo="Relatório do caso" onClose={onClose} largura="max-w-2xl">
      {podeEditar && (
        <>
          <p className="text-sm text-muted">
            Relatório curto em DOCX (identificação, material, linhas e contas, achados com as conversas e imagens, conclusão), anexo de provas com{" "}
            {msgs ? "cada item citado e sua referência de origem" : "cada áudio citado, com hash e transcrição"}, anexo técnico (metodologia, síntese completa e
            cadeia de custódia) e planilha. Os campos do relatório ficam em Configurar caso. O pacote inclui <code>SHA256SUMS</code> e{" "}
            <code>manifesto.json</code>.
          </p>
          <div className="mt-4 space-y-2.5 text-sm">
            <label className={`flex items-start gap-2 ${soMarcadores ? "opacity-50" : ""}`}>
              <input
                type="checkbox"
                className="mt-0.5 accent-[var(--accent)]"
                checked={soRevisado && !soMarcadores}
                disabled={soMarcadores}
                onChange={(e) => setSoRevisado(e.target.checked)}
              />
              <span>
                Só o que já foi revisado{" "}
                <span className="text-faint">
                  — dossiês revisados, fatos confirmados, fios marcados para acompanhar. Sem isso, as sugestões da IA entram marcadas “(não revisado)”.
                </span>
              </span>
            </label>
            <label className="flex items-start gap-2">
              <input type="checkbox" className="mt-0.5 accent-[var(--accent)]" checked={copiar} onChange={(e) => setCopiar(e.target.checked)} />
              <span>
                {msgs ? "Copiar os arquivos dos itens citados" : "Copiar os áudios citados"}{" "}
                <span className="text-faint">— com o SHA-256 reconferido na cópia</span>
              </span>
            </label>
            {mk.lista.some((m) => m.n > 0) && (
              <div>
                <div className="mb-1">
                  Itens marcados{" "}
                  <span className="text-faint">
                    — os itens com estes marcadores (página Análise) ganham uma seção própria e entram no Anexo I junto dos citados, mesmo com “só o que já foi
                    revisado”
                  </span>
                </div>
                <div className="flex max-h-32 flex-wrap gap-1.5 overflow-y-auto pl-1">
                  {mk.lista
                    .filter((m) => m.n > 0)
                    .map((m) => {
                      const ativo = marcadores.includes(m.nome);
                      return (
                        <label
                          key={m.nome}
                          className={`flex cursor-pointer items-center gap-1.5 rounded-md border px-2 py-0.5 text-xs ${ativo ? "border-[var(--accent)]" : "border-border"}`}
                          title={m.comentario ?? undefined}
                        >
                          <input
                            type="checkbox"
                            className="accent-[var(--accent)]"
                            checked={ativo}
                            onChange={(e) => setMarcadores(e.target.checked ? [...marcadores, m.nome] : marcadores.filter((x) => x !== m.nome))}
                          />
                          <span className="inline-block size-3 rounded-sm" style={{ background: m.cor }} />
                          {m.nome}
                          <span className="text-faint">{num(m.n)}</span>
                        </label>
                      );
                    })}
                </div>
                {marcadores.length > 0 && (
                  <label className="mt-1.5 flex items-start gap-2 pl-1">
                    <input
                      type="checkbox"
                      className="mt-0.5 accent-[var(--accent)]"
                      checked={soMarcadoresMarcado}
                      onChange={(e) => setSoMarcadores(e.target.checked)}
                    />
                    <span>
                      Só os marcadores (sem a síntese da IA) <span className="text-faint">— sem dossiês, fatos, linha do tempo, fios e temas</span>
                    </span>
                  </label>
                )}
              </div>
            )}
            {!!visoes.data?.length && (
              <div>
                <div className="mb-1">
                  Anexo “Rede de vínculos”{" "}
                  <span className="text-faint">
                    — figura, comunidades e ligações mais fortes com a prova, de cada visão salva na página Rede (com os dados de agora)
                  </span>
                </div>
                <div className="max-h-32 space-y-1 overflow-y-auto pl-1">
                  {visoes.data.map((v) => (
                    <label key={v.id} className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        className="accent-[var(--accent)]"
                        checked={visoesRede.includes(v.id)}
                        onChange={(e) => setVisoesRede(e.target.checked ? [...visoesRede, v.id] : visoesRede.filter((x) => x !== v.id))}
                      />
                      <span className="truncate">{v.nome}</span>
                      <span className="text-xs text-faint">{dataHora(v.alterada_em)}</span>
                    </label>
                  ))}
                </div>
              </div>
            )}
            <div className="rounded-lg bg-surface-2 p-3">
              {previa.isLoading ? (
                "Calculando…"
              ) : pv ? (
                <>
                  {soMarcadores ? (
                    <>
                      {num(pv.itens_marcados)} {msgs ? "itens marcados" : "áudios marcados"}
                    </>
                  ) : (
                    <>
                      {num(pv.dossies)} dossiês · {num(pv.fatos)} fatos · {num(pv.eventos)} eventos na linha do tempo · {num(pv.fios)} fios ·{" "}
                      {num(pv.audios_citados)} {msgs ? "itens" : "áudios"} no Anexo I{!!marcadores.length && ` (${num(pv.itens_marcados)} marcados)`}
                    </>
                  )}
                  {msgs && (
                    <div className="mt-1 text-xs text-muted">
                      {Object.entries(pv.por_tipo)
                        .map(([t, n]) => `${num(n)} ${(TIPO_ITEM[t] ?? t).toLowerCase()}`)
                        .join(" · ")}
                      {copiar && ` · ${num(pv.arquivos)} arquivo(s) a copiar`}
                      {!!pv.apagados && <span className="text-warn"> · {num(pv.apagados)} apagado(s) e recuperado(s), destacados no relatório</span>}
                    </div>
                  )}
                  {!!pv.sem_arquivo && copiar && (
                    <div className="mt-1 text-xs text-warn">
                      {msgs
                        ? `${num(pv.sem_arquivo)} arquivo(s) de itens citados fora da extração: não serão copiados (a referência de origem fica no relatório).`
                        : `${num(pv.sem_arquivo)} áudio(s) citado(s) sem arquivo localizado: não serão copiados.`}
                    </div>
                  )}
                  {pv.audios_citados > ANEXO_GRANDE && (
                    <div className="mt-1 text-xs text-warn">
                      Relatório grande: {num(pv.audios_citados)} {msgs ? "itens" : "áudios"} no Anexo I, cada um com conteúdo integral
                      {msgs ? ", referência de origem e contexto" : " e hash"}. Pode levar alguns minutos e ficar com muitas páginas; nada é cortado.
                    </div>
                  )}
                  {capaIncompleta && (
                    <div className="mt-1 text-xs text-warn">
                      Capa incompleta (órgão, procedimento ou responsável):{" "}
                      <Link to="/caso" className="underline">
                        preencha em Configurações do caso
                      </Link>
                      .
                    </div>
                  )}
                </>
              ) : (
                previa.error && <Erro erro={previa.error} />
              )}
            </div>
          </div>
          <Conclusao marcadores={marcadores} soMarcadores={soMarcadores} onPendente={setConclusaoPendente} />
          <div className="mt-4">{blocoDestino}</div>
          <div className="mt-4 flex items-center justify-end gap-3">
            {conclusaoPendente && <span className="text-xs text-warn">Salve ou descarte a conclusão antes de gerar.</span>}
            <button className="btn btn-primary" disabled={criar.isPending || !pv || conclusaoPendente || destinoInvalido} onClick={() => criar.mutate()}>
              <FileDown className="size-4" /> Gerar relatório
            </button>
          </div>
        </>
      )}
      <div className="label mb-2 mt-5">Relatórios gerados</div>
      {lista.isLoading ? (
        <Carregando />
      ) : !lista.data?.itens.length ? (
        <div className="text-sm text-muted">Nenhum relatório gerado ainda.</div>
      ) : (
        <div className="max-h-80 space-y-2 overflow-y-auto">
          {lista.data.itens.map((r) => (
            <div key={r.nome} className="rounded-lg border border-border p-3 text-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-medium">{dataHora(r.gerado_em)}</span>
                <span className="text-xs text-muted">
                  {r.gerado_por} · {r.parametros?.so_marcadores ? "só marcadores" : r.parametros?.so_revisado ? "só revisado" : "com sugestões"}
                  {r.parametros?.marcadores?.length ? ` · ${r.parametros.marcadores.length} marcador(es)` : ""}
                  {r.parametros?.conversas.length ? ` · ${r.parametros.conversas.length} conversa(s)` : ""}
                  {r.parametros?.rede_visoes?.length ? ` · ${r.parametros.rede_visoes.length} visão(ões) da rede` : ""}
                  {r.audios_copiados ? ` · ${r.audios_copiados} ${r.mensagens ? "arquivos" : "áudios"} copiados` : ""}
                </span>
              </div>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {r.arquivos.map((a) => (
                  <a key={a.arquivo} className="btn px-2 py-0.5 text-xs" href={urlRelatorio(r.nome, a.arquivo)} title={`SHA-256 ${a.sha256}`}>
                    <Download className="size-3" /> {a.arquivo} <span className="text-faint">{tamanho(a.bytes)}</span>
                  </a>
                ))}
              </div>
              <div className="mt-1.5 break-all font-mono text-[0.625rem] text-faint" title="SHA-256 do manifesto">
                manifesto {r.manifesto_sha256}
              </div>
            </div>
          ))}
          {lista.data.itens.some((r) => r.audios_copiados) && (
            <div className="text-xs text-faint">Os arquivos copiados ficam na pasta do relatório no servidor (pasta de saída ou exports/ do caso).</div>
          )}
        </div>
      )}
    </Modal>
  );
}
