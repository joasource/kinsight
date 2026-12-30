import { useMutation } from "@tanstack/react-query";
import { Cloud, Play, TriangleAlert } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, previaDe } from "@/api/client";
import type { Tarefa } from "@/api/types";
import { CampoCaminho } from "@/components/Caminho";
import { Carregando, Kpi, useToast } from "@/components/ui";
import { num, tamanho } from "@/lib/format";
import { duracao } from "./duracao";
import { Marcar } from "./Marcar";

type Quando = "agora" | "depois";
type Grupo = "fotos" | "backup" | "demais";

function detalheGrupo({ zips, bytes, segundos }: { zips: number; bytes: number; segundos: number | null }): string {
  return zips
    ? `${num(zips)} zips · ${tamanho(bytes)}${segundos != null ? ` · cerca de ${duracao(segundos)}` : ""}`
    : "nenhum zip nesta pasta; importe depois de outra pasta";
}

/**
 * Retorno telemático da Apple: pasta com os zips (`<alvo>-<CATEGORIA>-<id>.zip`). Cada alvo vira uma fonte; os zips
 * ficam onde estão e só têm o SHA-256 conferido (nada é copiado). Fluxo próprio, num painel só: pasta → inventário → iniciar.
 */
export function ImportarApple({ rotulo }: { rotulo: string }) {
  const nav = useNavigate();
  const toast = useToast();
  const [pasta, setPasta] = useState("");
  const [alvos, setAlvos] = useState<string[] | null>(null); // null: todos
  const [reconferir, setReconferir] = useState(false);
  const [quando, setQuando] = useState<Record<Grupo, Quando>>({ fotos: "agora", backup: "agora", demais: "agora" });
  const algum = Object.values(quando).includes("agora");
  const [backupDocumentos, setBackupDocumentos] = useState(true);
  const [backupMiniaturas, setBackupMiniaturas] = useState(false);
  const [calcularHashes, setCalcularHashes] = useState(true);
  const parametros = {
    pasta,
    alvos: alvos ?? [],
    rotulo: rotulo.trim() || null,
    reconferir,
    ...quando,
    backup_documentos: backupDocumentos,
    backup_miniaturas: backupMiniaturas,
    calcular_hashes: calcularHashes,
  };

  // a escolha muda o que se lê e a estimativa: a prévia é refeita
  const previa = useMutation({ mutationFn: (outros?: Partial<Record<Grupo, Quando>>) => previaDe("importar_apple", { ...parametros, ...outros }) });
  const iniciar = useMutation({
    mutationFn: () => api.post<Tarefa>("/tarefas", { operacao: "importar_apple", parametros }),
    onSuccess: (t) => {
      toast("Importação iniciada.");
      nav(`/tarefas/${t.id}`);
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  const [ultima, setUltima] = useState<typeof previa.data>(undefined);
  if (previa.data && previa.data !== ultima) setUltima(previa.data);
  const r = previa.data ?? (previa.isPending ? ultima : undefined);
  const todos = r?.alvos.map((a) => a.alvo) ?? [];
  const marcados = alvos ?? todos;
  const escolhidos = r?.alvos.filter((a) => marcados.includes(a.alvo)) ?? [];
  const soma = (grupo: string) => {
    const gs = escolhidos.flatMap((a) => a.grupos.filter((g) => g.grupo === grupo));
    return {
      zips: gs.reduce((n, g) => n + g.zips, 0),
      bytes: gs.reduce((n, g) => n + g.tamanho, 0),
      segundos: gs.some((g) => g.segundos != null) ? gs.reduce((n, g) => n + (g.segundos ?? 0), 0) : null,
    };
  };

  // o backup usa o telefone e as mídias do Drive (em Demais dados): enquanto a fonte não os tiver, vão juntos
  const exigeDemais = escolhidos.some(
    (a) => a.grupos.some((g) => g.grupo === "backup" && g.zips > 0) && a.grupos.some((g) => g.grupo === "demais" && g.pendente),
  );
  const faltaDemais = exigeDemais && quando.backup === "agora" && quando.demais === "depois";
  const marcar = (grupo: Grupo, v: boolean) => {
    const novo: Record<Grupo, Quando> = { ...quando, [grupo]: v ? "agora" : "depois" };
    if (exigeDemais && grupo === "backup" && v) novo.demais = "agora";
    if (exigeDemais && grupo === "demais" && !v) novo.backup = "depois";
    setQuando(novo);
    previa.mutate(novo);
  };

  return (
    <div className="space-y-4">
      <div>
        <div className="mb-1.5 flex items-center gap-2 text-sm font-medium">
          <Cloud className="size-4 text-accent" /> Pasta do retorno da Apple
        </div>
        <CampoCaminho
          modo="diretorio"
          valor={pasta}
          onChange={(v) => {
            setPasta(v);
            setAlvos(null);
            previa.reset();
          }}
          titulo="Escolher a pasta com os zips"
          placeholder="/caminho/para/Dados_Index"
        />
        <div className="mt-1 text-xs text-muted">
          Os zips <span className="font-mono">&lt;alvo&gt;-&lt;CATEGORIA&gt;-&lt;id&gt;.zip</span> não são copiados nem extraídos: ficam onde estão e só têm o
          SHA-256 conferido. Cada conta (alvo) vira uma fonte. A pasta precisa estar visível para o servidor (no Docker, montada no contêiner, de preferência
          somente leitura).
        </div>
        <button className="btn mt-3" disabled={!pasta.startsWith("/") || previa.isPending} onClick={() => previa.mutate({})}>
          Ler o inventário
        </button>
      </div>

      {previa.isPending && !r && <Carregando texto="Lendo o diretório de cada zip…" />}
      {previa.error && <div className="card border-danger/40 p-4 text-sm text-danger">{(previa.error as Error).message}</div>}

      {r && (
        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-3">
            <Kpi rotulo="Zips" valor={num(r.zips)} />
            <Kpi rotulo="Arquivos dentro dos zips" valor={num(r.membros)} />
            <Kpi rotulo="Tamanho" valor={tamanho(r.tamanho)} />
          </div>
          {r.avisos.map((a) => (
            <div key={a} className="flex items-start gap-2 text-sm text-warn">
              <TriangleAlert className="mt-0.5 size-4 shrink-0" /> {a}
            </div>
          ))}
          {r.alvos.map((a) => (
            <div key={a.alvo} className="rounded-xl border border-border p-3">
              <label className="flex cursor-pointer items-start gap-3">
                <input
                  type="checkbox"
                  className="mt-1 size-4 accent-[var(--accent)]"
                  checked={marcados.includes(a.alvo)}
                  onChange={(e) => setAlvos(e.target.checked ? [...marcados, a.alvo] : marcados.filter((x) => x !== a.alvo))}
                />
                <div className="min-w-0">
                  <div className="text-sm font-medium">
                    Alvo {a.alvo} · {a.conta?.apple_id ?? "Apple ID não identificado"}
                    {a.conta?.nome ? ` · ${a.conta.nome}` : ""}
                  </div>
                  <div className="text-xs text-muted">
                    {num(a.zips)} zips · {num(a.membros)} arquivos · {tamanho(a.tamanho)}
                    {a.conta?.telefones.length ? ` · ${a.conta.telefones.join(", ")}` : ""}
                    {a.fonte_existente ? ` · já é a fonte #${a.fonte_existente}: será atualizada, sem duplicar` : ""}
                  </div>
                </div>
              </label>
              <div className="mt-2 overflow-x-auto">
                <table className="w-full text-xs">
                  <thead className="text-left text-muted">
                    <tr className="[&>th]:px-2 [&>th]:py-1 [&>th]:font-medium">
                      <th>Categoria</th>
                      <th className="text-right">Zips</th>
                      <th className="text-right">Arquivos</th>
                      <th className="text-right">Tamanho</th>
                      <th>Mais comuns</th>
                    </tr>
                  </thead>
                  <tbody>
                    {a.categorias.map((c) => (
                      <tr key={c.categoria} className="border-t border-border/60 [&>td]:px-2 [&>td]:py-1">
                        <td>
                          {c.rotulo} <span className="font-mono text-faint">{c.categoria}</span>
                        </td>
                        <td className="text-right tabular-nums">{num(c.zips)}</td>
                        <td className="text-right tabular-nums">{num(c.membros)}</td>
                        <td className="text-right tabular-nums">{tamanho(c.tamanho)}</td>
                        <td className="text-muted">{c.extensoes.map((e) => `${e.extensao} ${num(e.n)}`).join(" · ")}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {a.backup && (
                <div className="mt-2 rounded-lg bg-surface-2 p-2 text-xs text-muted" data-testid="previa-backup">
                  <span className="font-medium text-text">Backup do aparelho</span> (pelo manifesto, sem ler os arquivos): {num(a.backup.fichas)} arquivos com
                  caminho e data. {num(a.backup.midias)} mídias do WhatsApp em {num(a.backup.conversas)} conversas ({num(a.backup.audios)} áudios,{" "}
                  {num(a.backup.imagens)} imagens, {num(a.backup.figurinhas)} figurinhas, {num(a.backup.videos)} vídeos, {num(a.backup.documentos_whatsapp)}{" "}
                  documentos; {tamanho(a.backup.bytes_midia)}), {num(a.backup.documentos_usuario)} documentos do usuário e {num(a.backup.miniaturas_sem_midia)}{" "}
                  miniaturas sem mídia. Fora dos itens: {num(a.backup.perfil)} fotos de perfil, {num(a.backup.status_miniaturas)} miniaturas de status e{" "}
                  {num(a.backup.apps)} aplicativos no inventário.
                  {a.backup.ja_no_drive_por_caminho != null &&
                    ` Ao menos ${num(a.backup.ja_no_drive_por_caminho)} já estão no Drive (a conta final é pelo SHA-256) e não viram segundo item.`}
                </div>
              )}
              {a.avisos.map((av) => (
                <div key={av} className="mt-1 flex items-start gap-2 text-xs text-warn">
                  <TriangleAlert className="mt-0.5 size-3.5 shrink-0" /> {av}
                </div>
              ))}
            </div>
          ))}
          {!!r.ignorados.length && (
            <div className="text-xs text-muted">
              Fora do padrão de nome, ignorados: {r.ignorados.slice(0, 8).join(", ")}
              {r.ignorados.length > 8 ? "…" : ""}
            </div>
          )}
          <div className="text-xs text-muted">
            SHA-256 a calcular: {tamanho(r.estimativa.bytes_a_ler)}
            {r.estimativa.segundos != null && r.estimativa.vazao_bps
              ? ` (cerca de ${duracao(r.estimativa.segundos)} a ${num(Math.round(r.estimativa.vazao_bps / 1e6))} MB/s)`
              : ""}
            . Espaço extra em disco: nenhum. A fonte guarda o inventário e o hash dos zips.
          </div>
          <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-border p-3">
            <input type="checkbox" className="mt-1 size-4 accent-[var(--accent)]" checked={reconferir} onChange={(e) => setReconferir(e.target.checked)} />
            <div>
              <div className="text-sm font-medium">Reconferir o SHA-256 dos zips já cadastrados</div>
              <div className="text-xs text-muted">
                Relê tudo e compara com o hash guardado. Se algum zip mudou, a tarefa avisa e não sobrescreve o cadastro.
              </div>
            </div>
          </label>
          <div className="space-y-3 rounded-xl border border-border p-3">
            <div className="text-sm font-medium">Importar agora</div>
            {r.alvos[0]?.grupos.map((g) => (
              <Marcar
                key={g.grupo}
                titulo={g.rotulo}
                detalhe={detalheGrupo(soma(g.grupo))}
                marcado={quando[g.grupo as Grupo] === "agora"}
                onChange={(v) => marcar(g.grupo as Grupo, v)}
              />
            ))}
            <div className="text-xs text-muted">
              <b>Demais dados</b>: e-mails, notas, calendário, contatos, FaceTime, iCloud Drive e mídias do WhatsApp. Convites do FaceTime não provam que a
              ligação aconteceu; as notas e os arquivos do Drive não trazem data própria (vale a do arquivo no zip). O banco de mensagens do WhatsApp no backup
              é cifrado: as conversas são reconstruídas só pelas mídias, sem remetente, direção nem data da mensagem.
            </div>
            <div className="text-xs text-muted">
              Desmarcado fica para depois: os zips ficam só cadastrados (sem SHA-256 nem itens). Importe mais tarde em Fontes, até de outra pasta. O backup traz
              as mídias do WhatsApp com a data do arquivo no aparelho; o que já está no Drive não vira segundo item.
              {exigeDemais && " O backup usa o telefone e as mídias do Drive, que estão em Demais dados: por isso os dois vão juntos."}
            </div>
            {!algum && <div className="text-xs text-danger">Marque ao menos um.</div>}
            {faltaDemais && <div className="text-xs text-danger">Marque Demais dados junto com o backup, ou deixe o backup para depois.</div>}
          </div>
          {quando.backup === "agora" && (
            <div className="space-y-2 rounded-xl border border-border p-3">
              <div className="space-y-2">
                <label className="flex cursor-pointer items-start gap-2 text-xs">
                  <input
                    type="checkbox"
                    className="mt-0.5 size-4 accent-[var(--accent)]"
                    checked={backupDocumentos}
                    onChange={(e) => setBackupDocumentos(e.target.checked)}
                  />
                  <span>Documentos do usuário (PDF, Office, vídeo) em pastas do aparelho, uma conversa “arquivos” por pasta</span>
                </label>
                <label className="flex cursor-pointer items-start gap-2 text-xs">
                  <input
                    type="checkbox"
                    className="mt-0.5 size-4 accent-[var(--accent)]"
                    checked={backupMiniaturas}
                    onChange={(e) => setBackupMiniaturas(e.target.checked)}
                  />
                  <span>Miniaturas sem mídia viram item (desligado: são dezenas de milhares de imagens de ~1,5 KB)</span>
                </label>
              </div>
            </div>
          )}
          <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-border p-3">
            <input
              type="checkbox"
              className="mt-1 size-4 accent-[var(--accent)]"
              checked={calcularHashes}
              onChange={(e) => setCalcularHashes(e.target.checked)}
            />
            <div>
              <div className="text-sm font-medium">Calcular hashes que faltam (MD5) na mesma passada</div>
              <div className="text-xs text-muted">O SHA-256 já é sempre calculado na leitura dos zips. Marcar evita reler os arquivos depois.</div>
            </div>
          </label>
          <div className="flex justify-end border-t border-border pt-4">
            <button
              className="btn btn-primary"
              onClick={() => iniciar.mutate()}
              disabled={iniciar.isPending || previa.isPending || !r.valido || !escolhidos.length || !algum || faltaDemais}
            >
              <Play className="size-4" />{" "}
              {iniciar.isPending ? "Iniciando…" : `Iniciar importação (${escolhidos.length} ${escolhidos.length === 1 ? "alvo" : "alvos"})`}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
