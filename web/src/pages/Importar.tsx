import clsx from "clsx";
import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, Check, Cloud, Fingerprint, Globe, MessagesSquare, Play, Smartphone, TriangleAlert, Users } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, previaDe } from "@/api/client";
import type { ConfigCaso, PreviaUfdr, Tarefa } from "@/api/types";
import { CampoCaminho } from "@/components/Caminho";
import { EmComum } from "@/components/EmComum";
import { Cabecalho } from "@/components/Layout";
import { Carregando, Kpi, useToast } from "@/components/ui";
import { useCaso } from "@/lib/caso";
import { APP, num, tamanho } from "@/lib/format";
import { ImportarApple } from "./importar/Apple";
import { ImportarGoogle } from "./importar/Google";

const PASSOS = ["Arquivos", "Pré-visualização", "Confirmar"];

function Passos({ atual }: { atual: number }) {
  return (
    <ol className="k-passos flex items-center gap-2">
      {PASSOS.map((p, i) => (
        <li key={p} className="flex items-center gap-2">
          <span
            className={clsx(
              "grid size-6 place-items-center rounded-full text-xs font-semibold",
              i < atual ? "bg-ok/15 text-ok" : i === atual ? "bg-accent text-accent-ink" : "bg-surface-3 text-faint",
            )}
          >
            {i < atual ? <Check className="size-3.5" /> : i + 1}
          </span>
          <span className={clsx("k-passo-nome text-sm", i === atual ? "font-medium" : "text-muted")} data-atual={i === atual}>
            {p}
          </span>
          {i < PASSOS.length - 1 && <span className="k-passo-linha mx-1 h-px w-8 bg-border" />}
        </li>
      ))}
    </ol>
  );
}

function Avisos({ lista }: { lista: string[] }) {
  if (!lista.length) return null;
  return (
    <div className="card space-y-1.5 border-warn/40 p-4">
      {lista.map((a) => (
        <div key={a} className="flex gap-2 text-sm text-warn">
          <TriangleAlert className="mt-0.5 size-4 shrink-0" /> {a}
        </div>
      ))}
    </div>
  );
}

const MODELOS: Record<string, string> = {
  Chat: "Conversas",
  InstantMessage: "Mensagens avulsas (SMS)",
  Call: "Ligações",
  Contact: "Contatos",
  UserAccount: "Contas de usuário",
};

function PreviaDoUfdr({ r }: { r: PreviaUfdr }) {
  const ap = r.aparelho;
  const apps = Object.entries(r.apps).sort((a, b) => b[1].mensagens - a[1].mensagens);
  const msgs = apps.reduce((t, [, a]) => t + a.mensagens, 0);
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi
          rotulo="Aparelho"
          valor={<span className="text-lg">{ap.modelo ?? ap.nome ?? "—"}</span>}
          detalhe={ap.imei ? `IMEI ${ap.imei}` : (ap.fabricante ?? "")}
          icone={<Smartphone />}
        />
        <Kpi rotulo="Conversas" valor={num(r.modelos.Chat ?? 0)} detalhe={`${num(msgs)} mensagens no relatório`} icone={<MessagesSquare />} tom="accent-2" />
        <Kpi rotulo="Ligações e contatos" valor={num(r.modelos.Call ?? 0)} detalhe={`${num(r.modelos.Contact ?? 0)} contatos`} icone={<Users />} />
        <Kpi rotulo="Arquivos no UFDR" valor={num(r.arquivos)} detalhe={tamanho(r.tamanho)} icone={<Fingerprint />} tom={r.msgstore ? "ok" : "warn"} />
      </div>
      <Avisos lista={r.avisos} />
      <EmComum s={r.sobreposicao} />
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="card p-4">
          <div className="label mb-2">Mensagens por aplicativo</div>
          <div className="space-y-1.5">
            {apps.map(([k, a]) => (
              <div key={k} className="flex justify-between gap-3 text-sm">
                <span>
                  {APP[k] ?? k} <span className="text-xs text-faint">{a.nativo ? (a.genie ? "nativo + Genie" : "nativo") : "Genie"}</span>
                </span>
                <span className="tabular-nums text-muted">
                  {num(a.mensagens)} · {num(a.chats)} chats
                </span>
              </div>
            ))}
          </div>
          <div className="label mb-2 mt-4">Modelos decodificados</div>
          {Object.entries(r.modelos)
            .filter(([k]) => MODELOS[k])
            .map(([k, v]) => (
              <div key={k} className="flex justify-between text-sm">
                <span>{MODELOS[k]}</span>
                <span className="tabular-nums text-muted">{num(v)}</span>
              </div>
            ))}
        </div>
        <div className="card p-4">
          <div className="label mb-2">Dados do caso no relatório</div>
          <dl className="space-y-1 text-sm">
            {Object.entries(r.caso).map(([k, v]) => (
              <div key={k}>
                <dt className="text-xs text-muted">{k}</dt>
                <dd>{v}</dd>
              </div>
            ))}
            {!Object.keys(r.caso).length && <div className="text-muted">Não informados.</div>}
          </dl>
        </div>
        <div className="card p-4">
          <div className="label mb-2">Extração</div>
          <dl className="space-y-1 text-sm">
            <div>
              <dt className="text-xs text-muted">Tipo</dt>
              <dd>{ap.extracao_tipo ?? "—"}</dd>
            </div>
            <div>
              <dt className="text-xs text-muted">Início / fim</dt>
              <dd>
                {ap.extracao_inicio ?? "—"} {ap.extracao_fim ? `– ${ap.extracao_fim}` : ""}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-muted">Ferramenta</dt>
              <dd>{[ap.ferramenta, ap.ferramenta_versao].filter(Boolean).join(" ") || "—"}</dd>
            </div>
            <div>
              <dt className="text-xs text-muted">Arquivos nas pastas do usuário</dt>
              <dd title="Fotos, vídeos, áudios e documentos da mídia do WhatsApp, câmera, capturas de tela, downloads e documentos. Os que não forem anexo de mensagem só entram com a opção “Arquivos do aparelho sem conversa”.">
                até {num(r.arquivos_aparelho.incluidos)} <span className="text-xs text-faint">(inclui os que são anexo de mensagem)</span>
              </dd>
            </div>
            <div>
              <dt className="text-xs text-muted">Banco de mensagens do WhatsApp</dt>
              <dd>
                {r.banco_whatsapp === "chatstorage"
                  ? "ChatStorage.sqlite presente (iPhone; liga os anexos aos arquivos)"
                  : r.msgstore
                    ? "msgstore.db presente (liga os anexos aos arquivos)"
                    : "não encontrado"}
              </dd>
            </div>
            {r.estimativa && (
              <div>
                <dt className="text-xs text-muted">Cópia para a pasta do caso</dt>
                <dd title="Teto: mídias e documentos com conteúdo no UFDR, mais a cópia temporária dos .tar do backup do WhatsApp. O tempo é aproximado.">
                  até {tamanho(r.estimativa.copia_bytes)}
                  {r.estimativa.livre_bytes != null && <span className="text-muted"> · {tamanho(r.estimativa.livre_bytes)} livres</span>}
                  <span className="text-muted"> · cerca de {Math.max(1, Math.round(r.estimativa.segundos / 60))} min</span>
                </dd>
              </div>
            )}
          </dl>
        </div>
      </div>
    </div>
  );
}

export default function Importar() {
  const { caso } = useCaso();
  const nav = useNavigate();
  const toast = useToast();
  const [passo, setPasso] = useState(0);
  const [tipo, setTipo] = useState<"ufdr" | "apple" | "google">("ufdr");
  const [ufdr, setUfdr] = useState("");
  const [capa, setCapa] = useState(true);
  const [arquivosAparelho, setArquivosAparelho] = useState(false);
  const [calcularHashes, setCalcularHashes] = useState(true);
  const [rotulo, setRotulo] = useState("");
  const { data: fontes } = useQuery({ queryKey: ["fontes"], queryFn: () => api.get<{ id: number }[]>("/fontes") });
  const temFontes = (fontes?.length ?? 0) > 0;
  const { data: cfgCaso } = useQuery({ queryKey: ["caso-config"], queryFn: () => api.get<{ config: ConfigCaso }>("/caso") });

  const parametros = {
    ufdr,
    rotulo: rotulo || null,
    preencher_capa: capa,
    arquivos_aparelho: arquivosAparelho,
    calcular_hashes: calcularHashes,
  };

  const previa = useMutation({
    mutationFn: () => previaDe("importar_ufdr", parametros),
  });
  const iniciar = useMutation({
    mutationFn: () => api.post<Tarefa>("/tarefas", { operacao: "importar_ufdr", parametros }),
    onSuccess: (t) => {
      toast("Importação iniciada.");
      nav(`/tarefas/${t.id}`);
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });

  const ru = tipo === "ufdr" ? (previa.data as PreviaUfdr | undefined) : undefined;
  const cc = cfgCaso?.config;
  const faltaRotulo = !!ru?.rotulo_obrigatorio && !rotulo.trim();

  return (
    <div className="flex h-full flex-col">
      <Cabecalho titulo="Importar dados" sub={`Nova fonte para o caso ${caso?.nome ?? ""}. Nada é gravado até você confirmar.`}>
        <Passos atual={passo} />
      </Cabecalho>
      <div className="min-h-0 flex-1 overflow-y-auto p-6">
        <div className="mx-auto max-w-5xl">
          {passo === 0 && (
            <div className="card space-y-5 p-6 fade-in">
              <div className="grid gap-2 sm:grid-cols-3">
                {(
                  [
                    [
                      "ufdr",
                      Smartphone,
                      "Relatório UFDR (Cellebrite)",
                      "Conversas completas: textos, áudios, imagens, vídeos, documentos, ligações e contatos.",
                    ],
                    [
                      "apple",
                      Cloud,
                      "Retorno da Apple (iCloud)",
                      "Zips entregues pela Apple, lidos no lugar: um por conta, com o SHA-256 de cada zip conferido.",
                    ],
                    ["google", Globe, "Retorno do Google", "Zips entregues pelo Google, lidos no lugar: uma fonte por conta, conferida com o PDF de hashes."],
                  ] as const
                ).map(([k, Icone, titulo, desc]) => (
                  <button
                    key={k}
                    type="button"
                    className={clsx(
                      "flex items-start gap-3 rounded-xl border p-3 text-left transition",
                      tipo === k ? "border-accent bg-accent-soft" : "border-border hover:border-accent/50",
                    )}
                    onClick={() => {
                      setTipo(k);
                      previa.reset();
                    }}
                  >
                    <Icone className="mt-0.5 size-5 shrink-0 text-accent" />
                    <div>
                      <div className="text-sm font-medium">{titulo}</div>
                      <div className="text-xs text-muted">{desc}</div>
                    </div>
                  </button>
                ))}
              </div>
              {tipo === "apple" || tipo === "google" ? (
                <>
                  <div>
                    <div className="mb-1.5 text-sm font-medium">
                      Prefixo do rótulo <span className="text-xs font-normal text-faint">opcional</span>
                    </div>
                    <input className="input w-full" value={rotulo} onChange={(e) => setRotulo(e.target.value)} placeholder="Ex.: Apreensão 1" maxLength={120} />
                    <div className="mt-1 text-xs text-muted">
                      Cada fonte se chama {tipo === "apple" ? "“Apple <alvo> — <Apple ID>”" : "“Google — <e-mail>”"}, com este prefixo na frente.
                    </div>
                  </div>
                  {tipo === "apple" ? <ImportarApple rotulo={rotulo} /> : <ImportarGoogle rotulo={rotulo} />}
                  <div className="flex justify-end border-t border-border pt-4">
                    <Link to="/fontes" className="btn">
                      Cancelar
                    </Link>
                  </div>
                </>
              ) : (
                <>
                  <div>
                    <div className="mb-1.5 flex items-center gap-2 text-sm font-medium">
                      <Smartphone className="size-4 text-accent" /> Relatório UFDR
                    </div>
                    <CampoCaminho
                      modo="arquivo"
                      valor={ufdr}
                      onChange={setUfdr}
                      extensoes={[".ufdr", ".zip"]}
                      titulo="Escolher o relatório .ufdr"
                      placeholder="/caminho/para/relatorio.ufdr"
                    />
                    <div className="mt-1 text-xs text-muted">
                      O arquivo é lido sem ser alterado. Os arquivos das mensagens são copiados para a pasta do caso e conferidos pelo SHA-256 do relatório.
                    </div>
                  </div>
                  <div>
                    <div className="mb-1.5 text-sm font-medium">
                      Rótulo da fonte{" "}
                      {temFontes ? (
                        <span className="text-xs font-normal text-warn">
                          obrigatório: o caso já tem {fontes!.length === 1 ? "uma fonte" : `${fontes!.length} fontes`}
                        </span>
                      ) : (
                        <span className="text-xs font-normal text-faint">opcional</span>
                      )}
                    </div>
                    <input
                      className="input w-full"
                      value={rotulo}
                      onChange={(e) => setRotulo(e.target.value)}
                      placeholder="Ex.: Celular 1 — Moto G53"
                      maxLength={120}
                    />
                  </div>
                  <div className="flex justify-end gap-2 border-t border-border pt-4">
                    <Link to="/fontes" className="btn">
                      Cancelar
                    </Link>
                    <button
                      className="btn btn-primary"
                      disabled={!ufdr.startsWith("/") || (temFontes && !rotulo.trim())}
                      title={temFontes && !rotulo.trim() ? "Dê um rótulo à fonte: o caso já tem outra(s)" : undefined}
                      onClick={() => {
                        setPasso(1);
                        previa.mutate();
                      }}
                    >
                      Pré-visualizar <ArrowRight className="size-4" />
                    </button>
                  </div>
                </>
              )}
            </div>
          )}

          {passo === 1 && (
            <div className="space-y-4 fade-in">
              {previa.isPending ? (
                <div className="card p-10">
                  <Carregando texto="Lendo o relatório do Cellebrite…" />
                </div>
              ) : previa.error ? (
                <div className="card border-danger/40 p-5 text-sm text-danger">{(previa.error as Error).message}</div>
              ) : ru ? (
                <PreviaDoUfdr r={ru} />
              ) : null}
              <div className="flex justify-between">
                <button className="btn" onClick={() => setPasso(0)}>
                  <ArrowLeft className="size-4" /> Voltar
                </button>
                <button className="btn btn-primary" disabled={!ru?.valido} onClick={() => setPasso(2)}>
                  Continuar <ArrowRight className="size-4" />
                </button>
              </div>
            </div>
          )}

          {passo === 2 && ru && (
            <div className="card space-y-5 p-6 fade-in">
              <div>
                <div className="text-base font-semibold">Confirmar importação</div>
                <div className="mt-0.5 text-sm text-muted">
                  {ru.fonte_existente
                    ? `Mesmo arquivo da fonte #${ru.fonte_existente.id}: os itens serão atualizados, sem duplicar, e as revisões são mantidas.`
                    : "O relatório entrará no caso como uma nova fonte. O SHA-256 do UFDR é calculado no início da importação."}
                </div>
              </div>
              <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-[180px_1fr]">
                <dt className="text-muted">UFDR</dt>
                <dd className="break-all font-mono text-xs">{ufdr}</dd>
                <dt className="text-muted">Aparelho</dt>
                <dd>{ru.aparelho.modelo ?? ru.aparelho.nome ?? "—"}</dd>
                <dt className="text-muted">Rótulo</dt>
                <dd>
                  <input
                    className="input w-full max-w-md"
                    value={rotulo}
                    onChange={(e) => setRotulo(e.target.value)}
                    maxLength={120}
                    placeholder={faltaRotulo ? "obrigatório: o caso já tem outra(s) fonte(s)" : "—"}
                  />
                </dd>
                <dt className="text-muted">Fuso horário do caso</dt>
                <dd>{cc?.timezone}</dd>
                <dt className="text-muted">Nova sessão após</dt>
                <dd>{cc?.sessao_gap_minutos} min sem mensagens</dd>
              </dl>
              <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-border p-3">
                <input
                  type="checkbox"
                  className="mt-1 size-4 accent-[var(--accent)]"
                  checked={arquivosAparelho}
                  onChange={(e) => setArquivosAparelho(e.target.checked)}
                />
                <div>
                  <div className="text-sm font-medium">Importar também os arquivos do aparelho sem conversa</div>
                  <div className="text-xs text-muted">
                    Fotos, vídeos, áudios e documentos das pastas do usuário (mídia do WhatsApp, câmera, capturas de tela, downloads, documentos) que não são
                    anexo de nenhuma mensagem. Entram separados das conversas, um grupo por pasta; cache e recursos de aplicativos ficam de fora e só são
                    contados. Dá para importar depois em Fontes.
                  </div>
                </div>
              </label>
              <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-border p-3">
                <input
                  type="checkbox"
                  className="mt-1 size-4 accent-[var(--accent)]"
                  checked={calcularHashes}
                  onChange={(e) => setCalcularHashes(e.target.checked)}
                />
                <div>
                  <div className="text-sm font-medium">Calcular hashes que faltam (SHA-256 e MD5) na importação</div>
                  <div className="text-xs text-muted">
                    O SHA-256 ausente já é guardado na cópia do arquivo. Marcar calcula também o MD5 na mesma passada, evitando reler os arquivos depois.
                  </div>
                </div>
              </label>
              {!!Object.keys(ru.capa).length && (
                <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-border p-3">
                  <input type="checkbox" className="mt-1 size-4 accent-[var(--accent)]" checked={capa} onChange={(e) => setCapa(e.target.checked)} />
                  <div>
                    <div className="text-sm font-medium">Preencher a capa do relatório com os dados do UFDR</div>
                    <div className="text-xs text-muted">
                      {[ru.capa.orgao && `Órgão: ${ru.capa.orgao}`, ru.capa.procedimento && `Procedimento: ${ru.capa.procedimento}`]
                        .filter(Boolean)
                        .join(" · ")}
                      . Só os campos vazios são preenchidos.
                    </div>
                  </div>
                </label>
              )}
              <div className="flex justify-between border-t border-border pt-4">
                <button className="btn" onClick={() => setPasso(1)}>
                  <ArrowLeft className="size-4" /> Voltar
                </button>
                <button className="btn btn-primary" onClick={() => iniciar.mutate()} disabled={iniciar.isPending || faltaRotulo}>
                  <Play className="size-4" /> {iniciar.isPending ? "Iniciando…" : "Iniciar importação"}
                </button>
              </div>
              <div className="flex items-center gap-2 text-xs text-faint">
                <MessagesSquare className="size-3.5" /> A importação roda no servidor: você pode fechar esta página e acompanhar em Tarefas.
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
