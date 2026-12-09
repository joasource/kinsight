import clsx from "clsx";
import { useMutation } from "@tanstack/react-query";
import { Archive, ArchiveRestore, Briefcase, FileArchive, FolderInput, FolderOpen, FolderSync, PackagePlus, Plus, Trash2, TriangleAlert } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "@/api/client";
import type { Caso } from "@/api/types";
import { BotaoAdmin, ConfirmarAcao, useAcaoAdmin } from "@/components/AdminAcoes";
import { CampoCaminho } from "@/components/Caminho";
import { Cabecalho } from "@/components/Layout";
import { ExportarPacote, ImportarPacote, MoverCaso } from "@/components/PacoteCaso";
import { Carregando, Modal, Segmentado, useToast } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { useCaso } from "@/lib/caso";
import { fusoInstalacao, num } from "@/lib/format";

export function fusos(): string[] {
  try {
    return (Intl as unknown as { supportedValuesOf: (k: string) => string[] }).supportedValuesOf("timeZone");
  } catch {
    return ["America/Sao_Paulo", "America/Manaus", "America/Cuiaba", "America/Rio_Branco", "America/Noronha", "UTC"];
  }
}

export function NovoCaso({ onClose }: { onClose: () => void }) {
  const { recarregar, selecionar } = useCaso();
  const nav = useNavigate();
  const toast = useToast();
  const [f, setF] = useState({ nome: "", descricao: "", timezone: fusoInstalacao() });
  const [local, setLocal] = useState<"padrao" | "outro">("padrao");
  const [mae, setMae] = useState("");
  const criar = useMutation({
    mutationFn: () => api.post<Caso>("/casos", { ...f, descricao: f.descricao || null, pasta_mae: local === "outro" ? mae : null }),
    onSuccess: async (c) => {
      await recarregar();
      selecionar(c.slug);
      toast(`Caso “${c.nome}” criado.`);
      onClose();
      nav("/fontes/importar");
    },
  });
  return (
    <Modal titulo="Novo caso" onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          criar.mutate();
        }}
      >
        <div>
          <div className="mb-1.5 text-sm font-medium">Nome</div>
          <input
            className="input w-full"
            value={f.nome}
            onChange={(e) => setF({ ...f, nome: e.target.value })}
            placeholder="Ex.: Operação Aurora — IPL 123/2026"
            autoFocus
            maxLength={120}
          />
        </div>
        <div>
          <div className="mb-1.5 text-sm font-medium">
            Descrição <span className="text-xs font-normal text-faint">opcional</span>
          </div>
          <textarea
            className="input h-20 w-full resize-none"
            value={f.descricao}
            onChange={(e) => setF({ ...f, descricao: e.target.value })}
            maxLength={2000}
          />
        </div>
        <div>
          <div className="mb-1.5 text-sm font-medium">Fuso horário do caso</div>
          <select className="input w-full" value={f.timezone} onChange={(e) => setF({ ...f, timezone: e.target.value })}>
            {fusos().map((z) => (
              <option key={z}>{z}</option>
            ))}
          </select>
          <div className="mt-1 text-xs text-muted">Os horários de origem estão em UTC; é neste fuso que eles são exibidos.</div>
        </div>
        <div>
          <div className="mb-1.5 text-sm font-medium">Onde guardar o banco do caso</div>
          <Segmentado
            valor={local}
            onChange={setLocal}
            opcoes={[
              { valor: "padrao", rotulo: "Pasta padrão (data/casos)" },
              { valor: "outro", rotulo: "Escolher pasta…" },
            ]}
          />
          {local === "outro" && (
            <div className="mt-2">
              <CampoCaminho modo="diretorio" valor={mae} onChange={setMae} titulo="Pasta onde criar o caso" />
              <div className="mt-1 text-xs text-muted">Uma subpasta com o nome do caso será criada ali (ex.: disco criptografado da investigação).</div>
            </div>
          )}
        </div>
        {criar.error && <div className="text-sm text-danger">{(criar.error as Error).message}</div>}
        <div className="flex justify-end gap-2 border-t border-border pt-4">
          <button type="button" className="btn" onClick={onClose}>
            Cancelar
          </button>
          <button className="btn btn-primary" disabled={!f.nome.trim() || (local === "outro" && !mae) || criar.isPending}>
            Criar caso
          </button>
        </div>
      </form>
    </Modal>
  );
}

export function Anexar({ onClose }: { onClose: () => void }) {
  const { recarregar, selecionar } = useCaso();
  const toast = useToast();
  const [pasta, setPasta] = useState("");
  const anexar = useMutation({
    mutationFn: () => api.post<Caso>("/casos/anexar", { pasta }),
    onSuccess: async (c) => {
      await recarregar();
      selecionar(c.slug);
      toast(`Caso “${c.nome}” anexado.`);
      onClose();
    },
  });
  return (
    <Modal titulo="Anexar caso existente" onClose={onClose}>
      <div className="mb-3 text-sm text-muted">
        Registra nesta instalação uma pasta de caso já existente (que contenha <span className="font-mono">caso.db</span>), por exemplo copiada de outra máquina
        ou restaurada de backup.
      </div>
      <CampoCaminho modo="diretorio" valor={pasta} onChange={setPasta} titulo="Pasta do caso" />
      {anexar.error && <div className="mt-2 text-sm text-danger">{(anexar.error as Error).message}</div>}
      <div className="mt-5 flex justify-end gap-2">
        <button className="btn" onClick={onClose}>
          Cancelar
        </button>
        <button className="btn btn-primary" disabled={!pasta || anexar.isPending} onClick={() => anexar.mutate()}>
          <FolderInput className="size-4" /> Anexar
        </button>
      </div>
    </Modal>
  );
}

function ApagarCaso({ c, onClose }: { c: Caso; onClose: () => void }) {
  const executar = useAcaoAdmin();
  const { recarregar } = useCaso();
  return (
    <ConfirmarAcao
      titulo={`Apagar o caso ${c.nome}`}
      texto={
        <>
          <div>
            O caso sai da lista, com o histórico de tarefas dele, e a pasta inteira (<span className="font-mono text-xs">{c.pasta}</span>: banco, backups,
            relatórios, registro do administrador) vai para a lixeira da instância. Dá para desfazer em Operações → Instância por 30 dias; depois a pasta é
            apagada de vez.
          </div>
          <div className="mt-1 text-xs text-muted">
            Os arquivos de origem (UFDR e zips) ficam fora da pasta do caso e não são tocados. <b>Sem rastro</b> apaga a pasta na hora, sem volta.
          </div>
        </>
      }
      botao="Apagar caso"
      perigo
      digitar={c.slug}
      onClose={onClose}
      onConfirmar={async (o) => {
        const r = await executar(
          (forcar) => api.post(`/admin/instancia/casos/${c.slug}/apagar`, { ...o, forcar, confirmacao: c.slug }),
          `Caso ${c.nome} apagado.`,
        );
        if (r) await recarregar();
      }}
    />
  );
}

export default function Casos() {
  const { casos, caso, carregando, selecionar, recarregar } = useCaso();
  const { admin } = useAuth();
  const nav = useNavigate();
  const toast = useToast();
  const [modal, setModal] = useState<"novo" | "anexar" | "importar" | null>(null);
  const [arquivados, setArquivados] = useState(false);
  const [apagar, setApagar] = useState<Caso | null>(null);
  const [pacote, setPacote] = useState<Caso | null>(null);
  const [mover, setMover] = useState<Caso | null>(null);
  const arquivar = useMutation({
    mutationFn: ({ slug, arquivado }: { slug: string; arquivado: boolean }) => api.post(`/casos/${slug}/arquivar`, { arquivado }),
    onSuccess: () => recarregar(),
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  const lista = casos.filter((c) => arquivados || !c.arquivado);
  return (
    <div className="flex h-full flex-col">
      <Cabecalho titulo="Casos" sub="Cada caso tem banco, fontes, revisões e auditoria próprios.">
        {casos.some((c) => c.arquivado) && (
          <label className="flex items-center gap-2 text-sm text-muted">
            <input type="checkbox" checked={arquivados} onChange={(e) => setArquivados(e.target.checked)} /> Mostrar arquivados
          </label>
        )}
        {admin && (
          <>
            <button className="btn" onClick={() => setModal("importar")} title="Criar um caso a partir de um pacote .zip de outra instalação">
              <FileArchive className="size-4" /> Importar pacote
            </button>
            <button className="btn" onClick={() => setModal("anexar")}>
              <FolderInput className="size-4" /> Anexar existente
            </button>
            <button className="btn btn-primary" onClick={() => setModal("novo")}>
              <Plus className="size-4" /> Novo caso
            </button>
          </>
        )}
      </Cabecalho>
      <div className="min-h-0 flex-1 overflow-y-auto p-6">
        {carregando ? (
          <Carregando />
        ) : (
          <div className="grid gap-4 md:grid-cols-2 2xl:grid-cols-3">
            {lista.map((c) => (
              <div key={c.slug} className={clsx("card flex flex-col p-5 fade-in", c.slug === caso?.slug && "border-accent/60", c.arquivado && "opacity-60")}>
                <div className="flex items-start gap-3">
                  <div className="rounded-xl bg-accent-soft p-2.5 text-accent">
                    <Briefcase className="size-5" />
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <div className="truncate font-semibold">{c.nome}</div>
                      {c.slug === caso?.slug && <span className="chip text-accent">aberto</span>}
                      {c.arquivado && <span className="chip">arquivado</span>}
                      {c.acesso === "leitura" && (
                        <span className="chip text-warn" title="Você pode consultar este caso, mas não alterar nada nele">
                          somente leitura
                        </span>
                      )}
                    </div>
                    <div className="font-mono text-xs text-faint">{c.slug}</div>
                  </div>
                </div>
                {c.descricao && <div className="mt-3 line-clamp-3 text-sm text-muted">{c.descricao}</div>}
                <div className="mt-4 grid grid-cols-3 gap-2 text-sm">
                  <div>
                    <div className="label">Áudios</div>
                    <div className="font-semibold tabular-nums">{num(c.itens)}</div>
                  </div>
                  <div>
                    <div className="label">Fontes</div>
                    <div className="font-semibold tabular-nums">{num(c.fontes)}</div>
                  </div>
                  <div>
                    <div className="label">Fuso</div>
                    <div className="truncate text-xs">{c.config?.timezone ?? "—"}</div>
                  </div>
                </div>
                <div className="mt-3 truncate font-mono text-[0.6875rem] text-faint" title={c.pasta}>
                  {c.pasta}
                </div>
                {!c.disponivel && (
                  <div className="mt-2 flex items-center gap-1.5 text-xs text-danger">
                    <TriangleAlert className="size-3.5" /> Pasta do caso inacessível (disco desconectado?)
                  </div>
                )}
                <div className="mt-4 flex gap-2 border-t border-border pt-3">
                  <button
                    className="btn btn-primary"
                    disabled={!c.disponivel}
                    onClick={() => {
                      selecionar(c.slug);
                      nav(c.itens ? "/" : "/fontes");
                    }}
                  >
                    <FolderOpen className="size-4" /> Abrir
                  </button>
                  {admin && (
                    <button
                      className="btn ml-auto"
                      disabled={!c.disponivel}
                      onClick={() => setPacote(c)}
                      title="Exportar o caso inteiro num .zip para levar a outra instalação (exige o modo administrador)"
                    >
                      <PackagePlus className="size-4" /> Pacote
                    </button>
                  )}
                  {admin && (
                    <button
                      className="btn"
                      disabled={!c.disponivel}
                      onClick={() => setMover(c)}
                      title="Mover a pasta do caso para outro disco (ex.: para o SSD), conferindo cada arquivo (exige o modo administrador)"
                    >
                      <FolderSync className="size-4" /> Mover
                    </button>
                  )}
                  {admin && (
                    <button
                      className="btn"
                      onClick={() => arquivar.mutate({ slug: c.slug, arquivado: !c.arquivado })}
                      title={c.arquivado ? "Reativar" : "Arquivar (oculta da lista; nada é apagado)"}
                    >
                      {c.arquivado ? <ArchiveRestore className="size-4" /> : <Archive className="size-4" />}
                      {c.arquivado ? "Reativar" : "Arquivar"}
                    </button>
                  )}
                  <BotaoAdmin perigo titulo="Apagar o caso (vai para a lixeira da instância)" className={admin ? "" : "ml-auto"} onClick={() => setApagar(c)}>
                    <Trash2 className="size-3.5" /> Apagar
                  </BotaoAdmin>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
      {modal === "novo" && <NovoCaso onClose={() => setModal(null)} />}
      {modal === "anexar" && <Anexar onClose={() => setModal(null)} />}
      {apagar && <ApagarCaso c={apagar} onClose={() => setApagar(null)} />}
      {pacote && <ExportarPacote c={pacote} onClose={() => setPacote(null)} />}
      {mover && <MoverCaso c={mover} onClose={() => setMover(null)} />}
      {modal === "importar" && <ImportarPacote onClose={() => setModal(null)} />}
    </div>
  );
}
