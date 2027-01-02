// Administração → Operações (registro do modo administrador, desfazer, lixeira, pendências) e Backups.

import { invalidarTudo } from "@/lib/invalidar";
import clsx from "clsx";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArchiveRestore, ChevronDown, ChevronRight, FolderInput, Plus, RotateCcw, Trash2 } from "lucide-react";
import { useState } from "react";
import { api } from "@/api/client";
import type { Backup, LinhaOperacao as Linha, OperacaoAdmin as Operacao, Pendencia, PreviaBackup } from "@/api/types";
import { ConfirmarAcao, textoResumo } from "@/components/AdminAcoes";
import { SeletorCaminho } from "@/components/Caminho";
import { useModoAdmin, type OpcoesAcao } from "@/components/ModoAdmin";
import { Carregando, Segmentado, Vazio, useToast } from "@/components/ui";
import { num } from "@/lib/format";

const quando = (iso: string | null) => (iso ? new Date(iso).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" }) : "—");
const mb = (b: number | null) => (b == null ? "—" : `${(b / 1e6).toLocaleString("pt-BR", { maximumFractionDigits: 0 })} MB`);

const ACAO_LINHA: Record<string, string> = { apagada: "apagadas", alterada: "alteradas", inserida: "inseridas" };

// ─── Operações ───────────────────────────────────────────────────────────────

function Diferenca({ l }: { l: Linha }) {
  if (l.acao === "alterada" && l.antes && l.depois) {
    const campos = Object.keys(l.depois).filter((k) => JSON.stringify(l.antes?.[k]) !== JSON.stringify(l.depois?.[k]));
    return (
      <span>
        {campos.map((k) => (
          <span key={k} className="mr-3">
            {k}: <s className="text-danger/80">{String(JSON.stringify(l.antes?.[k])).slice(0, 80)}</s> → {String(JSON.stringify(l.depois?.[k])).slice(0, 80)}
          </span>
        ))}
      </span>
    );
  }
  const dados = l.antes ?? l.depois;
  return <span className="text-faint">{dados ? JSON.stringify(dados).slice(0, 220) : ""}</span>;
}

function DetalheOperacao({ id, base }: { id: number; base: string }) {
  const { data, isLoading } = useQuery({
    queryKey: ["operacao", base, id],
    queryFn: () => api.get<Operacao & { linhas: Linha[] }>(`${base}/operacoes/${id}`, { limit: 300 }),
  });
  if (isLoading || !data) return <Carregando />;
  return (
    <div className="space-y-2 bg-surface-2/40 px-4 py-3 text-xs">
      <div className="flex flex-wrap gap-2">
        {Object.entries(data.resumo).map(([t, a]) => (
          <span key={t} className="chip">
            {t}:{" "}
            {Object.entries(a)
              .map(([k, n]) => `${num(n)} ${ACAO_LINHA[k] ?? k}`)
              .join(", ")}
          </span>
        ))}
      </div>
      {data.backup && (
        <div className="text-muted">
          Backup do caso feito antes: <span className="font-mono">{data.backup}</span>
        </div>
      )}
      {data.expurgada_em && <div className="text-muted">Instantâneo descartado em {quando(data.expurgada_em)} — não pode mais ser desfeita.</div>}
      {data.linhas.length > 0 && (
        <div className="max-h-80 overflow-y-auto rounded-lg bg-surface-2 p-2 font-mono text-[0.6875rem] leading-relaxed">
          {data.linhas.map((l, i) => (
            <div key={i} className="truncate">
              <span className={clsx(l.acao === "apagada" ? "text-danger" : l.acao === "inserida" ? "text-ok" : "text-warn")}>{l.acao.padEnd(9)}</span>{" "}
              {l.tabela} {JSON.stringify(l.chave)} <Diferenca l={l} />
            </div>
          ))}
          {data.n_linhas > data.linhas.length && (
            <div className="text-faint">
              … mostrando {data.linhas.length} de {num(data.n_linhas)} linhas
            </div>
          )}
        </div>
      )}
    </div>
  );
}

const DICA: Record<string, string> = {
  busca: "rode “Indexar busca” em Tarefas (só o que mudou é refeito)",
  analise: "rode a análise por IA da conversa (blocos inalterados vêm do cache)",
  sintese: "rode a síntese de novo depois da análise",
  vozes: "rode “Agrupar vozes” em Tarefas",
  identificadores: "rode “Extrair identificadores” na Central de processamento",
  identificacao: "rode “Identificar pessoas”",
  rostos: "rode os rostos na Central de processamento",
};

function Pendencias() {
  const qc = useQueryClient();
  const { executar } = useModoAdmin();
  const { data } = useQuery({ queryKey: ["pendencias"], queryFn: () => api.get<Pendencia[]>("/admin/pendencias") });
  if (!data?.length) return null;
  return (
    <div className="card mb-4 border-warn/40 p-3">
      <div className="mb-2 text-sm font-medium text-warn">Dados derivados desatualizados por alterações do administrador</div>
      <div className="space-y-1 text-sm">
        {data.map((p) => (
          <div key={p.id} className="flex items-center gap-2">
            <span className="chip">{p.tipo}</span>
            <span className="font-mono text-xs text-muted">{p.escopo}</span>
            <span className="min-w-0 flex-1 truncate" title={DICA[p.tipo]}>
              {p.descricao} <span className="text-xs text-faint">— {DICA[p.tipo] ?? ""}</span>
            </span>
            {p.op_id && <span className="text-xs text-faint">op. #{p.op_id}</span>}
            <button
              className="btn btn-ghost text-xs"
              onClick={async () => {
                await executar(() => api.post(`/admin/pendencias/${p.id}/resolver`));
                qc.invalidateQueries({ queryKey: ["pendencias"] });
              }}
            >
              Marcar como resolvida
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}

export function OperacoesTab() {
  const [escopo, setEscopo] = useState<"caso" | "instancia">("caso");
  const base = escopo === "caso" ? "/admin" : "/admin/instancia";
  const [filtro, setFiltro] = useState<"todas" | "lixeira">("todas");
  const [aberta, setAberta] = useState<number | null>(null);
  const [acao, setAcao] = useState<{ tipo: "desfazer" | "apagar" | "esvaziar"; op?: Operacao } | null>(null);
  const qc = useQueryClient();
  const toast = useToast();
  const { executar, ativo, pedirAtivacao } = useModoAdmin();
  const { data, isLoading } = useQuery({
    queryKey: ["operacoes", escopo, filtro],
    queryFn: () => api.get<Operacao[]>(`${base}/operacoes`, { lixeira: filtro === "lixeira" }),
  });
  const atualizar = () => invalidarTudo(qc); // desfazer pode ter mudado qualquer dado do caso
  const pedir = (a: typeof acao) => (ativo ? setAcao(a) : pedirAtivacao());

  return (
    <>
      {escopo === "caso" && <Pendencias />}
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Segmentado
          valor={escopo}
          onChange={(v) => {
            setEscopo(v);
            setAberta(null);
          }}
          opcoes={[
            { valor: "caso", rotulo: "Este caso" },
            { valor: "instancia", rotulo: "Instância (casos, tarefas, auditoria da instância)" },
          ]}
        />
        <Segmentado
          valor={filtro}
          onChange={setFiltro}
          opcoes={[
            { valor: "todas", rotulo: "Todas as operações" },
            { valor: "lixeira", rotulo: "Lixeira (apagados que ainda voltam)" },
          ]}
        />
        <div className="flex-1 text-xs text-muted">
          Tudo o que o administrador altera fica aqui e pode ser desfeito por 30 dias; depois o instantâneo é descartado.
        </div>
        {filtro === "lixeira" && !!data?.length && (
          <button className="btn text-danger" onClick={() => pedir({ tipo: "esvaziar" })}>
            <Trash2 className="size-4" /> Esvaziar lixeira
          </button>
        )}
      </div>
      {isLoading ? (
        <Carregando />
      ) : !data?.length ? (
        <Vazio
          titulo={
            filtro === "lixeira"
              ? "Lixeira vazia"
              : escopo === "caso"
                ? "Nenhuma operação do administrador neste caso"
                : "Nenhuma operação do administrador na instância"
          }
        />
      ) : (
        <div className="card overflow-hidden">
          <table className="w-full text-sm">
            <thead className="bg-surface-2/60 text-left">
              <tr className="[&>th]:label [&>th]:px-3 [&>th]:py-2.5">
                <th />
                <th>#</th>
                <th>Quando</th>
                <th>Usuário</th>
                <th>O que foi feito</th>
                <th>Motivo</th>
                <th>Situação</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {data.map((o) => (
                <FragmentoOperacao
                  key={o.id}
                  o={o}
                  base={base}
                  aberta={aberta === o.id}
                  alternar={() => setAberta(aberta === o.id ? null : o.id)}
                  pedir={pedir}
                />
              ))}
            </tbody>
          </table>
        </div>
      )}
      {acao?.tipo === "desfazer" && acao.op && (
        <ConfirmarAcao
          titulo={`Desfazer a operação #${acao.op.id}`}
          texto={
            <>
              <div>{acao.op.descricao}</div>
              <div className="mt-1 text-xs text-muted">
                {acao.op.tipo === "restaurar_backup"
                  ? "O caso volta ao estado de antes da restauração (o backup guardado naquele momento)."
                  : `Volta ao estado anterior: ${textoResumo(acao.op.resumo)}. O desfazer também fica registrado e pode ser desfeito.`}
              </div>
            </>
          }
          botao="Desfazer"
          onClose={() => setAcao(null)}
          onConfirmar={async (o) => {
            const id = acao.op!.id;
            const r = await executar((forcar) => api.post(`${base}/operacoes/${id}/desfazer`, { ...o, forcar }));
            if (r) {
              toast(`Operação #${id} desfeita.`);
              atualizar();
            }
          }}
        />
      )}
      {acao?.tipo === "apagar" && acao.op && (
        <ConfirmarAcao
          titulo={`Apagar o registro da operação #${acao.op.id}`}
          texto={
            <>
              Remove a operação desta lista, com o instantâneo dela: <b>não poderá mais ser desfeita</b>. Os dados do caso não mudam.
            </>
          }
          botao="Apagar registro"
          perigo
          onClose={() => setAcao(null)}
          onConfirmar={async (o) => {
            const id = acao.op!.id;
            const r = await executar(() => api.post(`${base}/operacoes/${id}/apagar-registro`, o));
            if (r) {
              toast("Registro apagado.");
              atualizar();
            }
          }}
        />
      )}
      {acao?.tipo === "esvaziar" && (
        <ConfirmarAcao
          titulo="Esvaziar a lixeira"
          texto={
            <>
              Descarta os instantâneos de {data?.length} operação(ões): elas continuam listadas, mas o que apagaram não poderá mais voltar.
              {escopo === "instancia" && " Pastas de casos apagados que estão na lixeira são apagadas do disco."}
            </>
          }
          botao="Esvaziar"
          perigo
          onClose={() => setAcao(null)}
          onConfirmar={async (o) => {
            const r = await executar(() => api.post<{ descartadas: number }>(`${base}/lixeira/esvaziar`, o));
            if (r) {
              toast(`${r.descartadas} instantâneo(s) descartado(s).`);
              atualizar();
            }
          }}
        />
      )}
    </>
  );
}

function FragmentoOperacao({
  o,
  base,
  aberta,
  alternar,
  pedir,
}: {
  o: Operacao;
  base: string;
  aberta: boolean;
  alternar: () => void;
  pedir: (a: { tipo: "desfazer" | "apagar"; op: Operacao }) => void;
}) {
  const situacao = o.desfeita_em
    ? { t: `desfeita (#${o.desfeita_op ?? "?"})`, c: "text-muted" }
    : o.expurgada_em
      ? { t: "instantâneo descartado", c: "text-faint" }
      : o.pode_desfazer
        ? { t: "pode desfazer", c: "text-ok" }
        : { t: "—", c: "text-faint" };
  return (
    <>
      <tr className="border-t border-border/60 align-top [&>td]:px-3 [&>td]:py-2">
        <td>
          <button className="text-faint hover:text-text" onClick={alternar} title="Detalhes">
            {aberta ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}
          </button>
        </td>
        <td className="font-mono text-xs text-muted">{o.id}</td>
        <td className="whitespace-nowrap text-xs">{quando(o.ts)}</td>
        <td className="font-mono text-xs">{o.usuario}</td>
        <td>
          <div>{o.descricao}</div>
          <div className="text-xs text-faint">
            {textoResumo(o.resumo)}
            {o.forcada ? " · forçada" : ""}
          </div>
        </td>
        <td className="max-w-56 truncate text-xs text-muted" title={o.motivo}>
          {o.motivo}
        </td>
        <td className={clsx("whitespace-nowrap text-xs", situacao.c)}>{situacao.t}</td>
        <td className="whitespace-nowrap text-right">
          {o.pode_desfazer && (
            <button className="btn btn-ghost text-xs" onClick={() => pedir({ tipo: "desfazer", op: o })}>
              <RotateCcw className="size-3.5" /> Desfazer
            </button>
          )}
          <button className="btn btn-ghost text-xs text-danger" title="Apagar o registro desta operação" onClick={() => pedir({ tipo: "apagar", op: o })}>
            <Trash2 className="size-3.5" />
          </button>
        </td>
      </tr>
      {aberta && (
        <tr>
          <td colSpan={8} className="p-0">
            <DetalheOperacao id={o.id} base={base} />
          </td>
        </tr>
      )}
    </>
  );
}

// ─── Backups ─────────────────────────────────────────────────────────────────

const TIPO_BACKUP: Record<Backup["tipo"], string> = {
  auto: "automático",
  manual: "manual",
  pre_restauracao: "antes de restaurar",
  migracao: "antes de migração",
  importado: "importado",
};

export function BackupsTab() {
  const qc = useQueryClient();
  const toast = useToast();
  const { executar, ativo, pedirAtivacao } = useModoAdmin();
  const [acao, setAcao] = useState<{ tipo: "criar" | "restaurar" | "apagar" | "escolher" | "importar"; b?: Backup; previa?: PreviaBackup } | null>(null);
  const [erroPrevia, setErroPrevia] = useState("");
  const { data, isLoading } = useQuery({ queryKey: ["backups"], queryFn: () => api.get<Backup[]>("/admin/backups") });
  const pedir = (a: typeof acao) => (ativo ? setAcao(a) : pedirAtivacao());
  const criar = useMutation({ mutationFn: (o: OpcoesAcao) => executar(() => api.post<Backup>("/admin/backups", o)) });

  return (
    <>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div className="flex-1 text-xs text-muted">
          Cópias completas do banco do caso. As automáticas são feitas antes das operações em massa do administrador (ficam as 10 mais recentes); as manuais só
          saem se você apagar. Restaurar guarda antes o estado atual, então a restauração também pode ser desfeita.
        </div>
        <button className="btn" onClick={() => pedir({ tipo: "escolher" })}>
          <FolderInput className="size-4" /> Importar backup
        </button>
        <button className="btn btn-primary" onClick={() => pedir({ tipo: "criar" })}>
          <Plus className="size-4" /> Criar backup agora
        </button>
      </div>
      {isLoading ? (
        <Carregando />
      ) : !data?.length ? (
        <Vazio titulo="Nenhum backup deste caso" />
      ) : (
        <div className="card overflow-hidden">
          <table className="w-full text-sm">
            <thead className="bg-surface-2/60 text-left">
              <tr className="[&>th]:label [&>th]:px-3 [&>th]:py-2.5">
                <th>Criado em</th>
                <th>Tipo</th>
                <th>Motivo</th>
                <th>Tamanho</th>
                <th>Arquivo</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {data.map((b) => (
                <tr key={b.arquivo} className="border-t border-border/60 [&>td]:px-3 [&>td]:py-2">
                  <td className="whitespace-nowrap text-xs">{quando(b.criado_em)}</td>
                  <td>
                    <span className="chip">{TIPO_BACKUP[b.tipo]}</span>
                  </td>
                  <td className="max-w-72 truncate text-xs text-muted" title={b.motivo ?? ""}>
                    {b.motivo}
                    {b.usuario && <span className="text-faint"> · {b.usuario}</span>}
                  </td>
                  <td className="whitespace-nowrap text-xs">{mb(b.tamanho)}</td>
                  <td className="max-w-64 truncate font-mono text-[0.6875rem] text-faint">{b.existe ? b.arquivo : `${b.arquivo} (arquivo sumiu)`}</td>
                  <td className="whitespace-nowrap text-right">
                    <button className="btn btn-ghost text-xs" disabled={!b.existe} onClick={() => pedir({ tipo: "restaurar", b })}>
                      <ArchiveRestore className="size-3.5" /> Restaurar
                    </button>
                    <button
                      className="btn btn-ghost text-xs text-danger"
                      title={b.existe ? "Apagar este backup" : "Remover da lista"}
                      onClick={() => pedir({ tipo: "apagar", b })}
                    >
                      <Trash2 className="size-3.5" />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {erroPrevia && (
        <div className="mb-3 rounded-lg border border-danger/40 p-2 text-xs text-danger" role="alert">
          {erroPrevia}
        </div>
      )}
      {acao?.tipo === "escolher" && (
        <SeletorCaminho
          modo="arquivo"
          extensoes={[".db", ".bak"]}
          titulo="Escolher o backup (caso.db) no servidor"
          onClose={() => setAcao(null)}
          onEscolher={async (caminho) => {
            setErroPrevia("");
            try {
              const previa = await api.post<PreviaBackup>("/admin/backups/inspecionar", { caminho });
              setAcao({ tipo: "importar", previa });
            } catch (e) {
              setErroPrevia(e instanceof Error ? e.message : "Não foi possível ler o arquivo.");
              setAcao(null);
            }
          }}
        />
      )}
      {acao?.tipo === "importar" && acao.previa && (
        <ConfirmarAcao
          titulo="Importar backup"
          texto={
            <>
              <div className="break-all font-mono text-xs">{acao.previa.caminho}</div>
              <div className="mt-2 text-sm">
                {num(acao.previa.itens)} itens · {num(acao.previa.fontes)} fonte(s) · {mb(acao.previa.tamanho)} · modificado em{" "}
                {quando(acao.previa.modificado_em)} · esquema v{acao.previa.versao}
                {acao.previa.versao < acao.previa.versao_atual && " (será atualizado ao restaurar)"}
              </div>
              {acao.previa.aviso && <div className="mt-2 text-sm text-danger">{acao.previa.aviso}</div>}
              <div className="mt-1 text-xs text-muted">
                Importar só traz uma cópia para a lista de backups deste caso; o caso não muda até você clicar em Restaurar.
              </div>
            </>
          }
          botao="Importar"
          pronto={acao.previa.compativel}
          onClose={() => setAcao(null)}
          onConfirmar={async (o) => {
            const r = await executar(() => api.post<Backup>("/admin/backups/importar", { ...o, caminho: acao.previa!.caminho }));
            if (r) {
              toast("Backup importado. Agora é só restaurá-lo na lista.");
              qc.invalidateQueries({ queryKey: ["backups"] });
            }
          }}
        />
      )}
      {acao?.tipo === "criar" && (
        <ConfirmarAcao
          titulo="Criar backup do caso"
          texto="Cópia completa e consistente do banco do caso, mesmo com tarefas em andamento."
          botao="Criar backup"
          semRastro={false}
          onClose={() => setAcao(null)}
          onConfirmar={async (o) => {
            const r = await criar.mutateAsync(o);
            if (r) {
              toast(`Backup criado (${mb(r.tamanho)}).`);
              qc.invalidateQueries({ queryKey: ["backups"] });
            }
          }}
        />
      )}
      {acao?.tipo === "restaurar" && acao.b && (
        <ConfirmarAcao
          titulo="Restaurar backup"
          texto={
            <>
              <div>
                O conteúdo do caso volta a ser o de <b>{quando(acao.b.criado_em)}</b> ({TIPO_BACKUP[acao.b.tipo]}). Tudo o que mudou depois disso — revisões,
                análises, identificações — deixa de valer.
              </div>
              <div className="mt-1 text-xs text-muted">
                O estado atual é guardado antes; dá para desfazer em Operações. O registro de operações não é afetado.
              </div>
            </>
          }
          botao="Restaurar"
          perigo
          onClose={() => setAcao(null)}
          onConfirmar={async (o) => {
            const arq = acao.b!.arquivo;
            const r = await executar((forcar) => api.post(`/admin/backups/${encodeURIComponent(arq)}/restaurar`, { ...o, forcar }));
            if (r) {
              toast("Backup restaurado.");
              invalidarTudo(qc);
            }
          }}
        />
      )}
      {acao?.tipo === "apagar" && acao.b && (
        <ConfirmarAcao
          titulo={acao.b.existe ? "Apagar backup" : "Remover da lista"}
          texto={
            acao.b.existe ? (
              <>
                Apaga o arquivo <span className="font-mono">{acao.b.arquivo}</span> ({mb(acao.b.tamanho)}). Não há como recuperá-lo.
              </>
            ) : (
              <>
                O arquivo <span className="font-mono">{acao.b.arquivo}</span> já não está no disco. Só a linha dele sai da lista.
              </>
            )
          }
          botao={acao.b.existe ? "Apagar backup" : "Remover da lista"}
          perigo
          onClose={() => setAcao(null)}
          onConfirmar={async (o) => {
            const { arquivo: arq, existe } = acao.b!;
            const r = await executar(() => api.post(`/admin/backups/${encodeURIComponent(arq)}/apagar`, o));
            if (r) {
              toast(existe ? "Backup apagado." : "Linha removida da lista.");
              qc.invalidateQueries({ queryKey: ["backups"] });
            }
          }}
        />
      )}
    </>
  );
}
