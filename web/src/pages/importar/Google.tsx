import { useMutation } from "@tanstack/react-query";
import { Globe, Play, TriangleAlert } from "lucide-react";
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

/**
 * Retorno telemático do Google: zips dentro de zips, lidos no lugar. Cada conta vira uma fonte; os zips só têm os
 * hashes conferidos (com o PDF do Google) e um índice de acesso é gravado no caso. Pasta → inventário → iniciar.
 */
export function ImportarGoogle({ rotulo }: { rotulo: string }) {
  const nav = useNavigate();
  const toast = useToast();
  const [pasta, setPasta] = useState("");
  const [contas, setContas] = useState<string[] | null>(null); // null: todas
  const [quando, setQuando] = useState<Record<Grupo, Quando>>({ fotos: "agora", backup: "agora", demais: "agora" });
  const [reconferir, setReconferir] = useState(false);
  const parametros = { pasta, contas: contas ?? [], rotulo: rotulo.trim() || null, ...quando, reconferir };
  const algum = Object.values(quando).includes("agora");

  const previa = useMutation({
    mutationFn: (outros?: Partial<Record<Grupo, Quando>>) => previaDe("importar_google", { ...parametros, contas: [], ...outros }),
  });
  const iniciar = useMutation({
    mutationFn: () => api.post<Tarefa>("/tarefas", { operacao: "importar_google", parametros }),
    onSuccess: (t) => {
      toast("Importação iniciada.");
      nav(`/tarefas/${t.id}`);
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  const [ultima, setUltima] = useState<typeof previa.data>(undefined);
  if (previa.data && previa.data !== ultima) setUltima(previa.data);
  const r = previa.data ?? (previa.isPending ? ultima : undefined);
  const todas = r?.contas.map((c) => c.chave) ?? [];
  const marcadas = contas ?? todas;

  return (
    <div className="space-y-4">
      <div>
        <div className="mb-1.5 flex items-center gap-2 text-sm font-medium">
          <Globe className="size-4 text-accent" /> Pasta do retorno do Google
        </div>
        <CampoCaminho
          modo="diretorio"
          valor={pasta}
          onChange={(v) => {
            setPasta(v);
            setContas(null);
            previa.reset();
          }}
          titulo="Escolher a pasta com os zips"
          placeholder="/caminho/para/retorno-google"
        />
        <div className="mt-1 text-xs text-muted">
          Os zips <span className="font-mono">&lt;protocolo&gt;-&lt;data&gt;-&lt;N&gt;.zip</span> e o PDF “Valores de Hash” ficam onde estão: nada é extraído.
          Cada conta vira uma fonte. A pasta precisa estar visível para o servidor (no Docker, montada no contêiner, de preferência somente leitura).
        </div>
        <button className="btn mt-3" disabled={!pasta.startsWith("/") || previa.isPending} onClick={() => previa.mutate({})}>
          Ler o inventário
        </button>
      </div>

      {previa.isPending && !r && <Carregando texto="Lendo o diretório de cada zip e o PDF de hashes…" />}
      {previa.error && <div className="card border-danger/40 p-4 text-sm text-danger">{(previa.error as Error).message}</div>}

      {r && (
        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-3">
            <Kpi rotulo="Zips da entrega" valor={num(r.externos)} />
            <Kpi rotulo="Contas" valor={num(r.contas.length)} />
            <Kpi rotulo="Tamanho" valor={tamanho(r.tamanho)} />
          </div>
          <div className="text-xs text-muted">
            {r.pdf
              ? `PDF de hashes: ${num(r.pdf.total)} SHA-512 (${r.pdf.nome})` +
                (r.pdf.sem_hash ? ` · ${num(r.pdf.sem_hash)} arquivos fora do PDF` : "") +
                (r.pdf.nao_entregues.length ? ` · ${num(r.pdf.nao_entregues.length)} listados e não entregues` : "")
              : "Sem PDF de hashes na pasta."}
          </div>
          {r.avisos.map((a) => (
            <div key={a} className="flex items-start gap-2 text-sm text-warn">
              <TriangleAlert className="mt-0.5 size-4 shrink-0" /> {a}
            </div>
          ))}
          {r.contas.map((c) => (
            <div key={c.chave} className="rounded-xl border border-border p-3">
              <label className="flex cursor-pointer items-start gap-3">
                <input
                  type="checkbox"
                  className="mt-1 size-4 accent-[var(--accent)]"
                  checked={marcadas.includes(c.chave)}
                  onChange={(e) => setContas(e.target.checked ? [...marcadas, c.chave] : marcadas.filter((x) => x !== c.chave))}
                />
                <div className="min-w-0">
                  <div className="truncate text-sm font-medium">{c.email}</div>
                  <div className="text-xs text-muted">
                    {c.gaia ? `ID ${c.gaia} · ` : ""}
                    {num(c.arquivos)} arquivos · {tamanho(c.tamanho)}
                    {c.android_ids.length ? ` · ${num(c.android_ids.length)} aparelhos Android` : ""}
                    {c.fonte_existente ? ` · já é a fonte #${c.fonte_existente}: será atualizada, sem duplicar` : ""}
                  </div>
                </div>
              </label>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {c.produtos.map((p) => (
                  <span key={p.produto} className={p.vazios === p.arquivos ? "chip text-faint" : "chip"}>
                    {p.rotulo} · {p.vazios === p.arquivos ? "sem registros" : tamanho(p.tamanho)}
                  </span>
                ))}
              </div>
            </div>
          ))}
          <div className="space-y-3 rounded-xl border border-border p-3">
            <div className="text-sm font-medium">Importar agora</div>
            <div className="text-xs text-muted">Dados cadastrais (conta, aparelhos, acessos): sempre. A agenda acompanha “Demais dados”.</div>
            {r.grupos.map((g) => (
              <Marcar
                key={g.grupo}
                titulo={g.rotulo}
                detalhe={g.arquivos ? `${num(g.arquivos)} arquivos · ${tamanho(g.tamanho)}` : "nada nesta entrega"}
                marcado={quando[g.grupo as Grupo] === "agora"}
                onChange={(v) => {
                  const novo = { ...quando, [g.grupo]: v ? "agora" : "depois" } as Record<Grupo, Quando>;
                  setQuando(novo);
                  if (Object.values(novo).includes("agora")) previa.mutate(novo);
                }}
              />
            ))}
            {r.gmail && (
              <div className="text-xs text-muted">
                Gmail (dentro de “Demais dados”): {num(r.gmail.contas)} {r.gmail.contas === 1 ? "conta" : "contas"}, {tamanho(r.gmail.tamanho)} de e-mail, cerca
                de {duracao(r.gmail.segundos)}.
              </div>
            )}
            {r.drive && (
              <div className="text-xs text-muted">
                Google Drive (dentro de “Demais dados”): {num(r.drive.contas)} {r.drive.contas === 1 ? "conta" : "contas"}, {tamanho(r.drive.tamanho)}.
              </div>
            )}
            {r.atividade && (
              <div className="text-xs text-muted">
                Minha Atividade (dentro de “Demais dados”): {num(r.atividade.contas)} {r.atividade.contas === 1 ? "conta" : "contas"},{" "}
                {tamanho(r.atividade.tamanho)}; pesquisas, navegação, vídeos, Maps, apps e as marcas do que foi apagado.
              </div>
            )}
            {r.backup && (
              <div className="text-xs text-muted">
                Backups de celular (dentro de “Backup”): {num(r.backup.contas)} {r.backup.contas === 1 ? "conta" : "contas"}, {tamanho(r.backup.tamanho)}.
                Mídias do WhatsApp viram itens; os aplicativos vêm cifrados (só a lista).
              </div>
            )}
            <div className="text-xs text-muted">
              Desmarcado fica para depois: os arquivos são só cadastrados, com o hash informado pelo Google. Para completar, use o botão Importar no cartão da
              fonte (Grupos de arquivos) ou importe a mesma pasta de novo marcando o que falta.
            </div>
            {!algum && <div className="text-xs text-danger">Marque ao menos um.</div>}
          </div>
          <div className="text-xs text-muted">
            A ler: {num(r.estimativa_zips)} zips, {tamanho(r.estimativa.bytes_a_ler)}
            {r.estimativa.segundos != null ? ` (cerca de ${duracao(r.estimativa.segundos)})` : ""}. O índice de acesso ocupa cerca de{" "}
            {tamanho(r.estimativa.espaco_extra_bytes)} na pasta do caso. Dá para cancelar e continuar depois.
          </div>
          <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-border p-3">
            <input type="checkbox" className="mt-1 size-4 accent-[var(--accent)]" checked={reconferir} onChange={(e) => setReconferir(e.target.checked)} />
            <div>
              <div className="text-sm font-medium">Reconferir os hashes do que já foi conferido</div>
              <div className="text-xs text-muted">Relê tudo e compara. Divergência não sobrescreve o cadastro.</div>
            </div>
          </label>
          <div className="flex justify-end border-t border-border pt-4">
            <button
              className="btn btn-primary"
              onClick={() => iniciar.mutate()}
              disabled={iniciar.isPending || previa.isPending || !r.valido || !marcadas.length || !algum}
            >
              <Play className="size-4" />{" "}
              {iniciar.isPending ? "Iniciando…" : `Iniciar importação (${marcadas.length} ${marcadas.length === 1 ? "conta" : "contas"})`}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
