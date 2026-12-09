import { useMutation } from "@tanstack/react-query";
import { FolderInput, Play } from "lucide-react";
import { useState } from "react";
import { previaDe } from "@/api/client";
import type { Fonte } from "@/api/types";
import { CampoCaminho } from "@/components/Caminho";
import { Erro, Modal } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { num, tamanho } from "@/lib/format";
import { useIniciar } from "./janelas";

type Grupo = NonNullable<Fonte["grupos"]>[number];

const ESTADOS: Record<string, string> = { depois: "não importado", importado: "importado", parcial: "parcial", sem_zips: "sem zips cadastrados" };

function ImportarGrupo({ fonte, g, onClose }: { fonte: Fonte; g: Grupo; onClose: () => void }) {
  const [pasta, setPasta] = useState(g.pasta);
  const parametros = { fonte_id: fonte.id, grupo: g.grupo, pasta };
  const operacao = fonte.tipo === "google_telematico" ? "importar_grupo_google" : "importar_grupo_apple";
  const previa = useMutation({ mutationFn: () => previaDe(operacao, parametros) });
  const iniciar = useIniciar();
  const r = previa.data;
  return (
    <Modal titulo={`Importar ${g.rotulo.toLowerCase()} — fonte #${fonte.id}`} onClose={onClose}>
      <div className="mb-3 text-sm text-muted">
        Os zips são lidos onde estão: nada é copiado. Podem estar em outra pasta ou em outro disco.
        {fonte.tipo === "google_telematico" && " Vale para todas as contas já importadas desta entrega."}
      </div>
      <CampoCaminho
        modo="diretorio"
        valor={pasta}
        onChange={(v) => {
          setPasta(v);
          previa.reset();
        }}
        titulo="Pasta com os zips"
        placeholder="/caminho/para/os/zips"
      />
      {previa.error && <Erro erro={previa.error} />}
      {r && (
        <div className="mt-3 space-y-1 text-sm">
          <div>
            {num(r.zips.filter((z) => z.situacao === "novo" || z.situacao === "cadastrado").length)} zips a ler · {tamanho(r.tamanho)}
            {r.segundos != null && ` · cerca de ${num(Math.max(1, Math.round(r.segundos / 60)))} min`}
          </div>
          {r.zips
            .filter((z) => z.situacao === "ausente" || z.situacao === "divergente" || z.situacao === "ilegivel")
            .map((z) => (
              <div key={z.nome} className="truncate text-xs text-warn">
                {z.nome}: {z.situacao}
              </div>
            ))}
          {r.avisos.map((a) => (
            <div key={a} className="text-xs text-warn">
              {a}
            </div>
          ))}
        </div>
      )}
      <div className="mt-5 flex justify-end gap-2">
        <button className="btn" onClick={onClose}>
          Cancelar
        </button>
        <button className="btn" disabled={!pasta.startsWith("/") || previa.isPending} onClick={() => previa.mutate()}>
          Conferir a pasta
        </button>
        <button className="btn btn-primary" disabled={!r?.valido || iniciar.isPending} onClick={() => iniciar.mutate({ operacao, parametros })}>
          <Play className="size-4" /> Importar
        </button>
      </div>
    </Modal>
  );
}

function MoverGrupo({ fonte, g, onClose }: { fonte: Fonte; g: Grupo; onClose: () => void }) {
  const [destino, setDestino] = useState("");
  const [apagar, setApagar] = useState(false);
  const parametros = { fonte_id: fonte.id, grupo: g.grupo, destino, apagar_origem: apagar };
  const previa = useMutation({ mutationFn: () => previaDe("mover_grupo", parametros) });
  const iniciar = useIniciar();
  const r = previa.data;
  return (
    <Modal titulo={`Mover ${g.rotulo.toLowerCase()} — fonte #${fonte.id}`} onClose={onClose}>
      <div className="mb-3 text-sm text-muted">
        Copia os zips para outra pasta, confere cada um por SHA-256 e passa o caso a lê-los de lá. Hoje: <span className="font-mono break-all">{g.pasta}</span>
        {fonte.tipo === "google_telematico" && " Só mudam de lugar os zips que têm apenas Fotos, para todas as contas; os que misturam outros produtos ficam."}
      </div>
      <CampoCaminho
        modo="diretorio"
        valor={destino}
        onChange={(v) => {
          setDestino(v);
          previa.reset();
        }}
        titulo="Pasta de destino"
        placeholder="/caminho/de/destino"
      />
      <label className="mt-3 flex cursor-pointer items-start gap-2 text-sm">
        <input type="checkbox" className="mt-0.5 size-4 accent-[var(--accent)]" checked={apagar} onChange={(e) => setApagar(e.target.checked)} />
        <span>Apagar os zips da origem depois de conferidos</span>
      </label>
      {previa.error && <Erro erro={previa.error} />}
      {r && (
        <div className="mt-3 space-y-1 text-sm">
          <div>
            {num(r.zips.length)} zips · {tamanho(r.tamanho)} · livre no destino: {tamanho(r.livre)}
          </div>
          {r.zips.some((z) => z.ja_no_destino) && (
            <div className="text-xs text-muted">
              {num(r.zips.filter((z) => z.ja_no_destino).length)} já estão no destino: não são copiados, só conferidos por SHA-256.
            </div>
          )}
          {r.problemas.map((p) => (
            <div key={p} className="text-xs text-danger">
              {p}
            </div>
          ))}
        </div>
      )}
      <div className="mt-5 flex justify-end gap-2">
        <button className="btn" onClick={onClose}>
          Cancelar
        </button>
        <button className="btn" disabled={!destino.startsWith("/") || previa.isPending} onClick={() => previa.mutate()}>
          Conferir o destino
        </button>
        <button
          className="btn btn-primary"
          disabled={!r?.valido || iniciar.isPending}
          onClick={() => {
            if (
              apagar &&
              !window.confirm("Apagar os zips da origem? São os arquivos da entrega; só serão apagados depois de a cópia ser conferida por SHA-256.")
            )
              return;
            iniciar.mutate({ operacao: "mover_grupo", parametros });
          }}
        >
          <FolderInput className="size-4" /> Mover
        </button>
      </div>
    </Modal>
  );
}

/** Grupos de arquivos de um retorno: estado, local dos zips, importar depois e (fotos e backup) mover. */
export function GruposDaFonte({ f }: { f: Fonte }) {
  const { podeEditar } = useAuth();
  const [modal, setModal] = useState<{ acao: "importar" | "mover"; g: Grupo } | null>(null);
  if (!f.grupos?.length) return null;
  return (
    <div className="mt-4 space-y-2 border-t border-border pt-3" data-testid="grupos-fonte">
      <div className="label">Grupos de arquivos</div>
      {f.grupos.map((g) => (
        <div key={g.grupo} className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
          <div className="min-w-0 flex-1 basis-64">
            <span className="font-medium">{g.rotulo}</span> <span className="chip">{ESTADOS[g.estado] ?? g.estado}</span>
            {g.zips > 0 && (
              <div className="text-xs text-muted">
                {num(g.zips)} zips · {tamanho(g.tamanho)} · <span className="font-mono break-all">{g.pasta}</span>
                {g.livre != null && ` · ${tamanho(g.livre)} livres no disco`}
              </div>
            )}
            {g.indisponiveis > 0 && <div className="text-xs text-warn">{num(g.indisponiveis)} zips não abrem neste computador</div>}
          </div>
          {podeEditar && g.estado !== "importado" && (
            <button className="btn px-2 py-1 text-xs" onClick={() => setModal({ acao: "importar", g })}>
              <Play className="size-3.5" /> Importar
            </button>
          )}
          {podeEditar && g.estado === "importado" && (f.tipo === "google_telematico" ? g.grupo === "fotos" : g.grupo !== "demais") && (
            <button className="btn px-2 py-1 text-xs" onClick={() => setModal({ acao: "mover", g })}>
              <FolderInput className="size-3.5" /> Mover
            </button>
          )}
        </div>
      ))}
      {modal?.acao === "importar" && <ImportarGrupo fonte={f} g={modal.g} onClose={() => setModal(null)} />}
      {modal?.acao === "mover" && <MoverGrupo fonte={f} g={modal.g} onClose={() => setModal(null)} />}
    </div>
  );
}
