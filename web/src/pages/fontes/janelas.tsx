import { invalidarTudo } from "@/lib/invalidar";
import { ConfirmarAcao, useAcaoAdmin } from "@/components/AdminAcoes";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, CircleUserRound, Eye, EyeOff, FolderOpen, Reply, Users } from "lucide-react";
import clsx from "clsx";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, previaDe } from "@/api/client";
import type { Fonte, Operacao, ResultadoNoCaso, Tarefa } from "@/api/types";
import { Erro, Modal, useToast } from "@/components/ui";
import { dataHora, num } from "@/lib/format";

export function useOperacoes() {
  return useQuery({ queryKey: ["operacoes"], queryFn: () => api.get<Operacao[]>("/operacoes"), staleTime: Infinity });
}

export function useIniciar() {
  const nav = useNavigate();
  const toast = useToast();
  return useMutation({
    mutationFn: (body: { operacao: string; parametros: Record<string, unknown> }) => api.post<Tarefa>("/tarefas", body),
    onSuccess: (t) => nav(`/tarefas/${t.id}`),
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
}

/** Arquivos do aparelho sem vínculo com mensagem, de uma fonte UFDR já importada (relê o relatório). */
export function ArquivosAparelho({ fonte, onClose }: { fonte: Fonte; onClose: () => void }) {
  const iniciar = useIniciar();
  const parametros = { fonte_id: fonte.id };
  const previa = useQuery({
    queryKey: ["previa-arquivos-aparelho", fonte.id],
    queryFn: () => previaDe("importar_arquivos_aparelho", parametros),
    retry: false,
  });
  const r = previa.data;
  const pastas = Object.entries(r?.por_pasta ?? {}).sort((a, b) => b[1] - a[1]);
  return (
    <Modal titulo={`Arquivos do aparelho sem conversa — fonte #${fonte.id}`} onClose={onClose}>
      <div className="text-sm text-muted">
        Além das mensagens, o UFDR traz os arquivos da memória do aparelho. Os que são anexo de mensagem já estão no caso; aqui entram as fotos, vídeos, áudios
        e documentos das <b>pastas do usuário</b> (mídia do WhatsApp, câmera, capturas de tela, downloads, documentos) que não estão ligados a nenhuma mensagem
        — por exemplo, mídia de mensagens apagadas. Ficam separados das conversas, um grupo por pasta, com a data do arquivo no aparelho. O kinsight confere o
        SHA-256 do UFDR, copia cada arquivo para a pasta do caso e confere o hash do relatório. Cache e recursos de aplicativos ficam de fora e só são contados.
      </div>
      <div className="mt-4 rounded-xl border border-border p-3 text-sm">
        {previa.isLoading ? (
          "Lendo o relatório…"
        ) : r ? (
          <>
            <div className="font-medium">
              {num(r.incluidos)} arquivos entram{r.ja_importados ? ` (${num(r.ja_importados)} já importados serão atualizados)` : ""}
            </div>
            {pastas.length > 0 && (
              <dl className="mt-2 space-y-0.5">
                {pastas.map(([k, n]) => (
                  <div key={k} className="flex justify-between gap-3">
                    <dt className="text-muted">{k}</dt>
                    <dd className="tabular-nums">{num(n)}</dd>
                  </div>
                ))}
              </dl>
            )}
            <div className="mt-2 border-t border-border pt-2 text-xs text-muted">
              {num(r.no_relatorio)} arquivos no relatório · {num(r.em_mensagens)} já são anexo de mensagem
              {Object.entries(r.fora).map(([k, n]) => ` · ${num(n)} ${k}`)}
            </div>
          </>
        ) : (
          previa.error && <Erro erro={previa.error} />
        )}
      </div>
      <div className="mt-5 flex justify-end gap-2">
        <button className="btn" onClick={onClose}>
          Cancelar
        </button>
        <button
          className="btn btn-primary"
          disabled={!r || !r.incluidos || iniciar.isPending}
          onClick={() => iniciar.mutate({ operacao: "importar_arquivos_aparelho", parametros })}
        >
          <FolderOpen className="size-4" /> Importar arquivos
        </button>
      </div>
    </Modal>
  );
}

/** Fotos de perfil de uma fonte UFDR já importada (relê o relatório). */
export function FotosPerfil({ fonte, onClose }: { fonte: Fonte; onClose: () => void }) {
  const iniciar = useIniciar();
  const parametros = { fonte_id: fonte.id };
  const previa = useQuery({
    queryKey: ["previa-fotos", fonte.id],
    queryFn: () => previaDe("importar_fotos", parametros),
    retry: false,
  });
  const r = previa.data;
  return (
    <Modal titulo={`Fotos de perfil — fonte #${fonte.id}`} onClose={onClose}>
      <div className="text-sm text-muted">
        O WhatsApp guarda no aparelho uma miniatura da foto de cada contato e grupo (e a foto do titular). O kinsight relê o UFDR (confere antes o SHA-256 do
        arquivo), copia as fotos para a pasta do caso e confere cada uma pelo hash do relatório. É a foto <b>em cache no momento da extração</b>, não
        necessariamente a atual. As mensagens não são alteradas.
      </div>
      <div className="mt-4 rounded-xl border border-border p-3 text-sm">
        {previa.isLoading ? (
          "Lendo o relatório…"
        ) : r ? (
          <>
            {num(r.no_relatorio)} fotos de contatos e grupos no relatório{r.titular ? " + a do titular" : ""}.
            {r.atuais.fotos > 0 && <div className="mt-1 text-xs text-muted">Já gravadas: {num(r.atuais.com_arquivo)} (serão substituídas).</div>}
          </>
        ) : (
          previa.error && <Erro erro={previa.error} />
        )}
      </div>
      <div className="mt-5 flex justify-end gap-2">
        <button className="btn" onClick={onClose}>
          Cancelar
        </button>
        <button className="btn btn-primary" disabled={!r || iniciar.isPending} onClick={() => iniciar.mutate({ operacao: "importar_fotos", parametros })}>
          <CircleUserRound className="size-4" /> Importar fotos
        </button>
      </div>
    </Modal>
  );
}

/** Membros dos grupos pelo banco do WhatsApp de uma fonte UFDR já importada: ex-membros, entrada e criador. */
export function MembrosGrupos({ fonte, onClose }: { fonte: Fonte; onClose: () => void }) {
  const iniciar = useIniciar();
  const parametros = { fonte_id: fonte.id };
  const previa = useQuery({
    queryKey: ["previa-membros", fonte.id],
    queryFn: () => previaDe("completar_membros", parametros),
    retry: false,
  });
  const r = previa.data;
  return (
    <Modal titulo={`Membros dos grupos — fonte #${fonte.id}`} onClose={onClose}>
      <div className="text-sm text-muted">
        O relatório da extração lista os participantes de cada grupo, mas mistura quem já tinha saído. O kinsight relê o banco do WhatsApp dentro do UFDR
        (confere antes o SHA-256 do arquivo) e completa: <b>quem saiu ou foi removido</b> (com a data, no Android), quando cada um entrou (Android recente), o{" "}
        <b>criador</b> do grupo e membros que o relatório não listava. O UFDR e as mensagens não são alterados; ler de novo substitui a leitura anterior.
      </div>
      <div className="mt-4 rounded-xl border border-border p-3 text-sm">
        {previa.isLoading ? (
          "Lendo o relatório e o banco do WhatsApp…"
        ) : r ? (
          r.bancos.length ? (
            <>
              {num(r.grupos)} grupos do caso com dados no banco · {num(r.ex_membros)} ex-membros.
              <div className="mt-1 break-all font-mono text-[0.6875rem] text-faint">{r.bancos.join(" · ")}</div>
              {r.lido_em && <div className="mt-1 text-xs text-muted">Já lido em {dataHora(r.lido_em)} (será substituído).</div>}
            </>
          ) : (
            "Nenhum banco do WhatsApp legível neste UFDR: ficam só os membros do relatório."
          )
        ) : (
          previa.error && <Erro erro={previa.error} />
        )}
      </div>
      <div className="mt-5 flex justify-end gap-2">
        <button className="btn" onClick={onClose}>
          Cancelar
        </button>
        <button
          className="btn btn-primary"
          disabled={!r?.bancos.length || iniciar.isPending}
          onClick={() => iniciar.mutate({ operacao: "completar_membros", parametros })}
        >
          <Users className="size-4" /> Completar membros
        </button>
      </div>
    </Modal>
  );
}

/** Completa os vínculos de resposta das mensagens de uma fonte UFDR já importada, sem mexer em anexos. */
export function RespostasMensagens({ fonte, onClose }: { fonte: Fonte; onClose: () => void }) {
  const iniciar = useIniciar();
  const parametros = { fonte_id: fonte.id };
  const previa = useQuery({
    queryKey: ["previa-respostas", fonte.id],
    queryFn: () => previaDe("completar_respostas", parametros),
    retry: false,
  });
  const r = previa.data;
  return (
    <Modal titulo={`Respostas das mensagens — fonte #${fonte.id}`} onClose={onClose}>
      <div className="text-sm text-muted">
        Relê apenas os vínculos de resposta (<code>QuotedMessageData</code> / <code>ReplyMessageData</code>) no <code>report.xml</code> do UFDR e, se faltar
        identificação no WhatsApp, no banco do aplicativo. Atualiza somente os campos de resposta das mensagens — <b>anexos e extrações</b> (OCR, visão, PDF,
        rostos) não são alterados.
      </div>
      <div className="mt-4 rounded-xl border border-border p-3 text-sm">
        {previa.isLoading ? (
          "Lendo o relatório…"
        ) : r ? (
          <>
            <div>
              <b>{num(r.no_relatorio)}</b> respostas identificadas no relatório
              {r.do_banco > 0 ? ` · ${num(r.do_banco)} no banco do WhatsApp${r.banco ? ` (${r.banco})` : ""}` : ""}.
            </div>
            <div className="mt-1 text-xs text-muted">
              Hoje na fonte: {num(r.atuais_resolvidas)} resolvidas · {num(r.atuais_sem_alvo)} sem mensagem citada identificada.
            </div>
            {r.lido_em && <div className="mt-1 text-xs text-muted">Última releitura em {dataHora(r.lido_em)}.</div>}
          </>
        ) : (
          previa.error && <Erro erro={previa.error} />
        )}
      </div>
      <div className="mt-5 flex justify-end gap-2">
        <button className="btn" onClick={onClose}>
          Cancelar
        </button>
        <button
          className="btn btn-primary"
          disabled={!r || (!r.no_relatorio && !r.do_banco) || iniciar.isPending}
          onClick={() => iniciar.mutate({ operacao: "completar_respostas", parametros })}
        >
          <Reply className="size-4" /> Completar respostas
        </button>
      </div>
    </Modal>
  );
}

/** Deixa a fonte fora do caso (ou a traz de volta): nada é apagado; o resto do caso é recalculado. */
export function NoCaso({ fonte, onClose }: { fonte: Fonte; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  // fixado ao abrir: depois de salvar, a lista recarrega e a fonte já vem no estado novo
  const [voltar] = useState(() => !!fonte.fora_em);
  const [feito, setFeito] = useState<ResultadoNoCaso | null>(null);
  const salvar = useMutation({
    mutationFn: () => api.put<ResultadoNoCaso>(`/fontes/${fonte.id}/no-caso`, { ativa: voltar }),
    onSuccess: (r) => {
      setFeito(r);
      invalidarTudo(qc); // contagens, conversas, painel, filtros: tudo muda
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  const nome = fonte.rotulo || `Fonte #${fonte.id}`;
  return (
    <Modal titulo={voltar ? `Trazer de volta ao caso — ${nome}` : `Deixar fora do caso — ${nome}`} onClose={onClose}>
      {feito ? (
        <div className="space-y-2 text-sm">
          <div className="flex items-center gap-2 font-medium text-ok">
            <Check className="size-4" /> {voltar ? "A fonte voltou ao caso." : "A fonte está fora do caso."}
          </div>
          <div className="text-muted">
            Recalculado: {num(feito.duplicatas)} mensagens repetidas entre fontes, {num(feito.conversas_ligadas)} conversas ligadas e os nomes do aparelho.
          </div>
          {feito.dossies_afetados > 0 && (
            <div className="rounded-xl border border-warn/40 bg-warn/10 p-3 text-warn">
              {num(feito.dossies_afetados)} dossiê(s) foram gerados com itens desta fonte e ficaram desatualizados. Refaça-os pela{" "}
              <Link to="/processamento" className="underline">
                central de processamento
              </Link>
              .
            </div>
          )}
          <div className="flex justify-end pt-2">
            <button className="btn btn-primary" onClick={onClose}>
              Fechar
            </button>
          </div>
        </div>
      ) : (
        <>
          <div className="space-y-2 text-sm text-muted">
            {voltar ? (
              <p>
                Os <b>{num(fonte.n)} itens</b> desta fonte voltam a entrar nas telas, contagens, painel, cruzamento e relatórios, como antes. As mensagens
                repetidas entre fontes e as conversas ligadas são recalculadas.
              </p>
            ) : (
              <>
                <p>
                  Os <b>{num(fonte.n)} itens</b> desta fonte deixam de entrar nas telas, contagens, painel, coleções, cruzamento e relatórios (que saem só com
                  as fontes ativas). <b>Nada é apagado</b>: itens, mídias, análises e decisões ficam guardados, e a fonte pode voltar ao caso a qualquer
                  momento.
                </p>
                <p>
                  Na hora são recalculados as mensagens repetidas entre fontes (a cópia de outra fonte passa a contar), as conversas ligadas e os nomes do
                  aparelho. O que a IA já gerou não é refeito: dossiês que usaram itens desta fonte ficam desatualizados, e os fatos tirados deles deixam de
                  aparecer.
                </p>
              </>
            )}
          </div>
          <div className="mt-5 flex justify-end gap-2">
            <button className="btn" onClick={onClose}>
              Cancelar
            </button>
            <button className={clsx("btn", voltar ? "btn-primary" : "text-warn")} disabled={salvar.isPending} onClick={() => salvar.mutate()}>
              {voltar ? <Eye className="size-4" /> : <EyeOff className="size-4" />}{" "}
              {salvar.isPending ? "Recalculando…" : voltar ? "Trazer de volta" : "Deixar fora do caso"}
            </button>
          </div>
        </>
      )}
    </Modal>
  );
}

export function Remover({ fonte, onClose }: { fonte: Fonte; onClose: () => void }) {
  const acao = useAcaoAdmin();
  return (
    <ConfirmarAcao
      titulo={`Apagar a fonte #${fonte.id}`}
      texto={
        <>
          <p>
            Os <b>{num(fonte.n)} itens</b> desta fonte saem do caso com tudo o que depende deles (revisões, marcadores, transcrições, análise, vozes). Contas e
            conversas que ficarem vazias também saem.
          </p>
          <p className="mt-2 text-muted">
            Antes é feito um backup automático do caso, e a operação pode ser desfeita em Administração → Operações. Os arquivos de evidência (CSV e áudios) não
            são tocados.
          </p>
        </>
      }
      botao="Apagar fonte"
      perigo
      digitar={String(fonte.id)}
      onClose={onClose}
      onConfirmar={async (o) => {
        await acao((forcar) => api.post(`/admin/acervo/fontes/${fonte.id}/apagar`, { ...o, forcar }), `Fonte #${fonte.id} apagada.`);
      }}
    />
  );
}
