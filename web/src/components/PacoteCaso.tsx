// Pacote do caso (.zip): exportar o caso inteiro para levar a outra instalação e importar um pacote
// recebido num caso novo; mover a pasta do caso para outro disco. Gerar, baixar, importar e mover exigem
// o modo administrador (com motivo).

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Download, FileArchive, FolderSync, PackagePlus, ShieldAlert } from "lucide-react";
import { useEffect, useState } from "react";
import { api, urlPacoteCaso } from "@/api/client";
import type { Caso, PacoteCaso, PacoteImportado, PreviaMoverCaso, PreviaPacoteCaso, Tarefa } from "@/api/types";
import { CampoCaminho } from "@/components/Caminho";
import { useModoAdmin } from "@/components/ModoAdmin";
import { usePastaDestino } from "@/components/PastaDestino";
import { ativa, Barra, EstadoChip, Log, textoProgresso } from "@/components/Tarefas";
import { Carregando, Modal } from "@/components/ui";
import { useCaso } from "@/lib/caso";
import { dataHora, num, tamanho } from "@/lib/format";

const base = (slug: string) => `/admin/instancia/casos/${encodeURIComponent(slug)}`;

/** Andamento de uma tarefa de pacote (de qualquer caso, não só do aberto). */
function useTarefaPacote(slug: string, id: number | null) {
  return useQuery({
    queryKey: ["tarefa-pacote", slug, id],
    queryFn: () => api.get<Tarefa>(`${base(slug)}/tarefas/${id}`),
    enabled: id != null,
    refetchInterval: (q) => (!q.state.data || ativa(q.state.data) ? 1000 : false),
  });
}

function Andamento({ t }: { t: Tarefa }) {
  return (
    <div className="space-y-2">
      <div className="flex items-center gap-2 text-sm">
        <EstadoChip estado={t.estado} />
        <span className="min-w-0 truncate text-muted">{textoProgresso(t)}</span>
      </div>
      {ativa(t) && <Barra feito={t.feito} total={t.total} />}
      {t.erro && <div className="text-sm text-danger">{t.erro}</div>}
      <Log eventos={t.eventos ?? []} />
    </div>
  );
}

function Motivo({ valor, onChange }: { valor: string; onChange: (v: string) => void }) {
  const { estado } = useModoAdmin();
  return (
    <label className="block space-y-1">
      <span className="label">Motivo</span>
      <input className="input w-full" value={valor} onChange={(e) => onChange(e.target.value)} placeholder={estado?.motivo ?? "Obrigatório"} />
    </label>
  );
}

function BaixarPacote({ slug, p }: { slug: string; p: PacoteCaso }) {
  const { ativo, pedirAtivacao } = useModoAdmin();
  return (
    <div className="flex items-center gap-3 rounded-xl bg-surface-2 px-3 py-2 text-sm">
      <FileArchive className="size-4 shrink-0 text-accent" />
      <div className="min-w-0 flex-1">
        <div className="truncate font-mono text-xs">{p.nome}</div>
        <div className="text-xs text-faint">
          {tamanho(p.tamanho)} · {dataHora(p.criado_em)}
          {p.sha256 && (
            <span className="ml-1 font-mono" title={`SHA-256 do arquivo .zip: ${p.sha256}`}>
              · SHA-256 {p.sha256.slice(0, 12)}…
            </span>
          )}
        </div>
      </div>
      {ativo ? (
        <a className="btn px-2 py-0.5 text-xs" href={urlPacoteCaso(slug, p.nome)} download>
          <Download className="size-3.5" /> Baixar
        </a>
      ) : (
        <button className="btn px-2 py-0.5 text-xs" onClick={pedirAtivacao} title="Baixar exige o modo administrador">
          <ShieldAlert className="size-3.5" /> Baixar
        </button>
      )}
    </div>
  );
}

export function ExportarPacote({ c, onClose }: { c: Caso; onClose: () => void }) {
  const { executar, estado } = useModoAdmin();
  const [op, setOp] = useState({ externos: true, exports: true, backups: false, indices: true });
  const {
    pasta: pastaDestino,
    invalido: destinoInvalido,
    bloco: blocoDestino,
  } = usePastaDestino({
    descricaoPadrao: "A pasta de saída do caso (Configurar caso) ou exports/ do caso, dentro de pacotes-caso/.",
    notaOutra:
      "A pasta é criada se não existir e o servidor precisa poder gravar nela (com o contêiner, ela precisa estar montada nele). O .kinsight.zip e o .sha256 vão direto nessa pasta. Fora da pasta do caso, o pacote não aparece em “Pacotes gerados”: o caminho completo fica no resultado abaixo.",
  });
  const [motivo, setMotivo] = useState(estado?.motivo ?? "");
  const [tid, setTid] = useState<number | null>(null);
  const [erro, setErro] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const previa = useQuery({
    queryKey: ["pacote-previa", c.slug, op],
    queryFn: () => api.post<PreviaPacoteCaso>(`${base(c.slug)}/pacote/previa`, op),
    placeholderData: keepPreviousData, // a caixa dos índices depende da prévia: não pode sumir ao marcar
    enabled: tid == null,
  });
  const { data: t } = useTarefaPacote(c.slug, tid);
  const pacotes = useQuery({
    queryKey: ["pacotes-caso", c.slug, t?.estado],
    queryFn: () => api.get<{ itens: PacoteCaso[] }>(`${base(c.slug)}/pacotes`),
  });

  const gerar = async () => {
    setOcupado(true);
    setErro("");
    try {
      const r = await executar(() => api.post<Tarefa>(`${base(c.slug)}/pacote`, { ...op, motivo, destino: pastaDestino }));
      if (r) setTid(r.id);
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Erro");
    } finally {
      setOcupado(false);
    }
  };

  const opcao = (k: keyof typeof op, titulo: string, desc: string) => (
    <label className="flex items-start gap-2 text-sm">
      <input type="checkbox" className="mt-1" checked={op[k]} disabled={tid != null} onChange={(e) => setOp({ ...op, [k]: e.target.checked })} />
      <span>
        {titulo}
        <span className="block text-xs text-muted">{desc}</span>
      </span>
    </label>
  );

  return (
    <Modal titulo={`Pacote do caso — ${c.nome}`} onClose={onClose} largura="max-w-2xl">
      <div className="space-y-4">
        <div className="text-sm text-muted">
          O caso inteiro num <span className="font-mono">.zip</span> para levar a outra instalação do kinsight: banco, registro do administrador, mídias e
          áudios, com <span className="font-mono">SHA256SUMS</span> e <span className="font-mono">pacote.json</span>. O pacote é conferido depois de gravado.
          Não vão junto: usuários, senhas, chaves de API e modelos.
        </div>
        {tid == null ? (
          <>
            <div className="space-y-2">
              {opcao(
                "externos",
                "Áudios de fora da pasta do caso",
                "Áudios do IPED localizados em outras pastas. Sem eles, aparecem como não localizados no destino.",
              )}
              {opcao("exports", "Exportações, relatórios e pacotes do leitor", "A pasta exports/ do caso (pacotes do caso anteriores nunca entram).")}
              {opcao("backups", "Backups do caso", "Cópias do banco feitas antes de operações do administrador; podem ocupar bastante espaço.")}
              {!!previa.data?.indices &&
                opcao(
                  "indices",
                  `Índices de acesso aos zips do Google (${tamanho(previa.data.indices_bytes)})`,
                  "Sem eles, o destino refaz os índices lendo os zips, na importação ou na primeira abertura (demora).",
                )}
            </div>
            <div className="rounded-xl bg-surface-2 px-3 py-2 text-sm">
              {previa.isLoading ? (
                <Carregando texto="Calculando…" />
              ) : previa.data ? (
                <>
                  {num(previa.data.arquivos)} arquivos · {tamanho(previa.data.bytes)}
                  {previa.data.externos > 0 && <> · {num(previa.data.externos)} de fora da pasta do caso</>}
                  {previa.data.zips > 0 && (
                    <div className="mt-1 text-xs text-warn">
                      Este caso lê {num(previa.data.zips)} zips do retorno da Apple ou do Google ({tamanho(previa.data.zips_bytes)}) no lugar em que estão: eles{" "}
                      <b>não vão no pacote</b>. Ao importar, informe a pasta onde estarão no outro computador.
                    </div>
                  )}
                  {previa.data.ausentes > 0 && (
                    <div className="mt-1 text-xs text-warn">
                      {num(previa.data.ausentes)} arquivo(s) registrado(s) no banco não estão no disco e ficarão de fora (listados no pacote.json).
                    </div>
                  )}
                </>
              ) : (
                <span className="text-danger">{(previa.error as Error)?.message}</span>
              )}
            </div>
            {blocoDestino}
            <Motivo valor={motivo} onChange={setMotivo} />
            {erro && <div className="text-sm text-danger">{erro}</div>}
            <button className="btn btn-primary w-full justify-center" disabled={ocupado || !motivo.trim() || destinoInvalido} onClick={gerar}>
              <PackagePlus className="size-4" /> {ocupado ? "Aguarde…" : "Gerar pacote"}
            </button>
          </>
        ) : t ? (
          <>
            <Andamento t={t} />
            {t.estado === "concluida" && (
              <div className="text-sm">
                <div className="font-medium text-ok">Pacote gerado e conferido.</div>
                {t.operacao === "empacotar_caso" && t.resultado?.arquivo && (
                  <div className="mt-1 break-all font-mono text-xs text-muted">Arquivo: {t.resultado.arquivo}</div>
                )}
                <div className="mt-1 break-all font-mono text-xs text-muted">SHA-256: {t.operacao === "empacotar_caso" ? t.resultado?.sha256 : ""}</div>
              </div>
            )}
          </>
        ) : (
          <Carregando />
        )}
        {!!pacotes.data?.itens.length && (
          <div className="space-y-2 border-t border-border pt-3">
            <div className="label">Pacotes gerados</div>
            {pacotes.data.itens.map((p) => (
              <BaixarPacote key={p.nome} slug={c.slug} p={p} />
            ))}
          </div>
        )}
      </div>
    </Modal>
  );
}

/** `semCaso`: aberto na tela sem nenhum caso. Lá a lista só é recarregada ao abrir/fechar, senão o caso vazio criado
 * para a importação já viraria o caso aberto, a tela trocaria pelo Painel e o andamento sumiria no meio. */
export function ImportarPacote({ onClose, semCaso = false }: { onClose: () => void; semCaso?: boolean }) {
  const { executar, estado } = useModoAdmin();
  const { recarregar, selecionar } = useCaso();
  const [arquivo, setArquivo] = useState("");
  const [local, setLocal] = useState<"padrao" | "outro">("padrao");
  const [mae, setMae] = useState("");
  const [zips, setZips] = useState("");
  const [motivo, setMotivo] = useState(estado?.motivo ?? "");
  const [alvo, setAlvo] = useState<{ slug: string; id: number } | null>(null);
  const [erro, setErro] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const { data: t } = useTarefaPacote(alvo?.slug ?? "", alvo?.id ?? null);

  const importar = async () => {
    setOcupado(true);
    setErro("");
    try {
      const r = await executar(() =>
        api.post<PacoteImportado>("/admin/instancia/casos/importar-pacote", {
          arquivo,
          motivo,
          pasta_mae: local === "outro" ? mae : null,
          pasta_zips: zips || null,
        }),
      );
      if (r) {
        setAlvo({ slug: r.caso.slug, id: r.tarefa.id });
        if (!semCaso) await recarregar();
      }
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Erro");
    } finally {
      setOcupado(false);
    }
  };

  return (
    <Modal titulo="Importar pacote do caso" onClose={onClose} largura="max-w-2xl">
      <div className="space-y-4">
        {!alvo ? (
          <>
            <div className="text-sm text-muted">
              Cria um caso novo a partir de um pacote (<span className="font-mono">.kinsight.zip</span>) gerado em outra instalação. O SHA-256 de cada arquivo é
              conferido antes de qualquer coisa ir para a pasta do caso, e os caminhos das mídias são ajustados para o novo local.
            </div>
            <CampoCaminho modo="arquivo" valor={arquivo} onChange={setArquivo} extensoes={[".zip"]} titulo="Pacote do caso" />
            <div className="space-y-2">
              <label className="flex items-center gap-2 text-sm">
                <input type="radio" checked={local === "padrao"} onChange={() => setLocal("padrao")} /> Pasta padrão dos casos
              </label>
              <label className="flex items-center gap-2 text-sm">
                <input type="radio" checked={local === "outro"} onChange={() => setLocal("outro")} /> Outra pasta
              </label>
              {local === "outro" && <CampoCaminho modo="diretorio" valor={mae} onChange={setMae} titulo="Pasta onde criar a pasta do caso" />}
            </div>
            <div className="space-y-1">
              <div className="text-xs text-muted">
                Só se o caso tiver retorno da Apple ou do Google: os zips não vão no pacote. Informe a pasta onde estão neste computador (achados por nome e
                tamanho).
              </div>
              <CampoCaminho modo="diretorio" valor={zips} onChange={setZips} titulo="Pasta dos zips da Apple ou do Google (opcional)" />
            </div>
            <Motivo valor={motivo} onChange={setMotivo} />
            {erro && <div className="text-sm text-danger">{erro}</div>}
            <button
              className="btn btn-primary w-full justify-center"
              disabled={ocupado || !arquivo || !motivo.trim() || (local === "outro" && !mae)}
              onClick={importar}
            >
              <FileArchive className="size-4" /> {ocupado ? "Aguarde…" : "Importar"}
            </button>
          </>
        ) : t ? (
          <>
            <Andamento t={t} />
            {t.estado === "concluida" && (
              <div className="flex items-center gap-3">
                <div className="flex-1 text-sm">
                  <div className="font-medium text-ok">Caso importado.</div>
                  <div className="text-xs text-muted">
                    {t.operacao === "importar_pacote_caso" &&
                      `${num(t.resultado?.localizados ?? 0)} arquivos localizados · ${num(t.resultado?.nao_localizados ?? 0)} não localizados` +
                        (t.resultado?.zips ? ` · ${num(t.resultado.zips_localizados)} de ${num(t.resultado.zips)} zips da Apple ou do Google acessíveis` : "") +
                        (t.resultado?.zips_internos
                          ? ` · ${num(t.resultado.zips_internos_localizados)} de ${num(t.resultado.zips_internos)} zips internos`
                          : "")}
                  </div>
                </div>
                <button
                  className="btn btn-primary"
                  onClick={async () => {
                    await recarregar();
                    selecionar(alvo.slug);
                    onClose();
                  }}
                >
                  Abrir o caso
                </button>
              </div>
            )}
            {t.estado !== "concluida" && !ativa(t) && (
              <div className="text-xs text-muted">
                Nada do pacote foi colocado no caso. O caso vazio criado para a importação pode ser apagado na lista de casos.
              </div>
            )}
          </>
        ) : (
          <Carregando />
        )}
      </div>
    </Modal>
  );
}

export function MoverCaso({ c, onClose }: { c: Caso; onClose: () => void }) {
  const { executar, estado } = useModoAdmin();
  const { recarregar } = useCaso();
  const [local, setLocal] = useState<"padrao" | "outro">("padrao");
  const [mae, setMae] = useState("");
  const [apagar, setApagar] = useState(false);
  const [motivo, setMotivo] = useState(estado?.motivo ?? "");
  const [tid, setTid] = useState<number | null>(null);
  const [erro, setErro] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const pastaMae = local === "outro" ? mae : null;
  const previa = useQuery({
    queryKey: ["mover-previa", c.slug, pastaMae],
    queryFn: () => api.post<PreviaMoverCaso>(`${base(c.slug)}/mover/previa`, { pasta_mae: pastaMae }),
    enabled: tid == null && (local === "padrao" || !!mae),
  });
  const { data: t } = useTarefaPacote(c.slug, tid);
  const fim = t?.estado === "concluida";
  useEffect(() => {
    if (fim) void recarregar();
  }, [fim, recarregar]);

  const mover = async () => {
    setOcupado(true);
    setErro("");
    try {
      const r = await executar(() => api.post<Tarefa>(`${base(c.slug)}/mover`, { pasta_mae: pastaMae, apagar_antiga: apagar, motivo }));
      if (r) setTid(r.id);
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Erro");
    } finally {
      setOcupado(false);
    }
  };

  const p = previa.data;
  return (
    <Modal titulo={`Mover o caso — ${c.nome}`} onClose={onClose} largura="max-w-2xl">
      <div className="space-y-4">
        {tid == null ? (
          <>
            <div className="text-sm text-muted">
              Copia a pasta do caso para outro disco (ex.: do HD externo para o SSD, para as páginas abrirem mais rápido). Cada arquivo é conferido por SHA-256
              depois de copiado, os caminhos gravados no banco são ajustados e o caso passa a usar a pasta nova. Acessos, histórico e auditoria continuam os
              mesmos. <b>O caso fica indisponível durante a cópia.</b>
            </div>
            <div className="truncate font-mono text-xs text-faint" title={c.pasta}>
              Pasta atual: {c.pasta}
            </div>
            <div className="space-y-2">
              <label className="flex items-center gap-2 text-sm">
                <input type="radio" checked={local === "padrao"} onChange={() => setLocal("padrao")} /> Pasta padrão dos casos (data/casos)
              </label>
              <label className="flex items-center gap-2 text-sm">
                <input type="radio" checked={local === "outro"} onChange={() => setLocal("outro")} /> Outra pasta
              </label>
              {local === "outro" && <CampoCaminho modo="diretorio" valor={mae} onChange={setMae} titulo="Pasta onde recriar a pasta do caso" />}
            </div>
            {(local === "padrao" || mae) && (
              <div className="rounded-xl bg-surface-2 px-3 py-2 text-sm">
                {previa.isLoading ? (
                  <Carregando texto="Calculando…" />
                ) : p ? (
                  <>
                    <div className="break-all font-mono text-xs">→ {p.destino}</div>
                    <div className="mt-1">
                      {num(p.arquivos)} arquivos · {tamanho(p.bytes)} · {tamanho(p.livre)} livres no destino
                    </div>
                    {p.problemas.map((x) => (
                      <div key={x} className="mt-1 text-xs text-danger">
                        {x}
                      </div>
                    ))}
                  </>
                ) : (
                  <span className="text-danger">{(previa.error as Error)?.message}</span>
                )}
              </div>
            )}
            <label className="flex items-start gap-2 text-sm">
              <input type="checkbox" className="mt-1" checked={apagar} onChange={(e) => setApagar(e.target.checked)} />
              <span>
                Apagar a pasta antiga no fim
                <span className="block text-xs text-muted">Só depois de tudo copiado e conferido. Sem isso, a pasta antiga fica como cópia de segurança.</span>
              </span>
            </label>
            <Motivo valor={motivo} onChange={setMotivo} />
            {erro && <div className="text-sm text-danger">{erro}</div>}
            <button className="btn btn-primary w-full justify-center" disabled={ocupado || !motivo.trim() || !p || p.problemas.length > 0} onClick={mover}>
              <FolderSync className="size-4" /> {ocupado ? "Aguarde…" : "Mover o caso"}
            </button>
          </>
        ) : t ? (
          <>
            <Andamento t={t} />
            {fim && <div className="text-sm font-medium text-ok">Caso movido. Já está usando a pasta nova.</div>}
          </>
        ) : (
          <Carregando />
        )}
      </div>
    </Modal>
  );
}
