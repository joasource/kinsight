import { CircleUserRound, FolderOpen } from "lucide-react";
import type { Fonte, RegistroArquivosAparelho } from "@/api/types";
import { Barra } from "@/components/Tarefas";
import { APP, dataHora, num, TIPO_ITEM } from "@/lib/format";
import { CopiarHash, Integridade } from "./comum";
import { TextoMidias } from "./midia";

/** Situação da transcrição dos áudios de uma fonte UFDR e a base do IPED usada. */
function TranscricaoUfdr({ f }: { f: Fonte }) {
  const t = f.transcricao ?? {};
  const total = Object.values(t).reduce((a, b) => a + b, 0);
  if (!total) return null;
  const pendentes = t.pendente ?? 0;
  const semArquivo = t.sem_arquivo ?? 0;
  const transcritos = total - pendentes - semArquivo;
  const regs = (f.parametros.transcricoes as { arquivo: string; sha256: string; importado_em: string }[] | undefined) ?? [];
  const ultima = regs[regs.length - 1];
  return (
    <div className="mt-4 grid gap-4 border-t border-border pt-3 sm:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
      <div>
        <div className="label">Transcrição dos áudios</div>
        <div className="mb-1 text-sm tabular-nums">
          {num(transcritos)} de {num(total - semArquivo)} com arquivo
        </div>
        <Barra feito={transcritos} total={total - semArquivo} />
        <div className="mt-1 text-[0.6875rem] text-faint">
          {[
            pendentes && `${num(pendentes)} aguardando`,
            semArquivo && `${num(semArquivo)} sem arquivo no relatório`,
            t.baixa_confianca && `${num(t.baixa_confianca)} baixa confiança`,
          ]
            .filter(Boolean)
            .join(" · ")}
        </div>
      </div>
      <div className="min-w-0 text-xs">
        <div className="label">Origem do texto</div>
        {ultima ? (
          <>
            <div className="truncate font-mono text-muted" title={ultima.arquivo}>
              {ultima.arquivo}
            </div>
            <div className="text-faint">IPED (transcriptions.db, pelo MD5) · importada {dataHora(ultima.importado_em)}</div>
            <CopiarHash sha={ultima.sha256} rotulo="Base" />
          </>
        ) : (
          <div className="text-muted">
            Nenhuma base de transcrições importada.<span className="text-faint"> A do IPED entra na Central de processamento, na transcrição.</span>
          </div>
        )}
      </div>
    </div>
  );
}

/** Fonte UFDR: aparelho, itens por tipo e arquivos das mensagens. */
export function DetalheUfdr({ f }: { f: Fonte }) {
  const regArquivos = f.parametros?.arquivos_aparelho as RegistroArquivosAparelho | undefined;
  const ap = f.aparelho;
  const arq = f.arquivos ?? { anexos: 0, localizados: 0, hash_ok: 0, hash_divergente: 0, links: 0 };
  const comArquivo = arq.anexos - arq.links;
  return (
    <>
      <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div>
          <div className="label">Itens</div>
          <div className="text-xl font-semibold tabular-nums">{num(f.n)}</div>
          <div className="text-xs text-muted">
            {f.contas} contas · {num(f.conversas)} conversas · {num(f.contatos)} contatos
          </div>
          {(f.duplicatas ?? 0) > 0 && (
            <div className="text-xs text-accent-2" title="Mensagens que outra fonte do caso já registrou: ficam aqui com a sua origem, mas contam uma vez">
              {num(f.duplicatas ?? 0)} repetidas de outra fonte
            </div>
          )}
          {(f.conversas_ligadas ?? 0) > 0 && (
            <div className="text-xs text-accent" title="Conversas que também foram extraídas de outro aparelho do caso (dá para ver os dois lados juntos)">
              {num(f.conversas_ligadas ?? 0)} conversas com o outro lado no caso
            </div>
          )}
        </div>
        <div>
          <div className="label">Período (local)</div>
          <div className="text-sm">
            {dataHora(f.inicio).slice(0, 10)} – {dataHora(f.fim).slice(0, 10)}
          </div>
          <div className="mt-1 text-xs text-muted">
            {Object.entries(f.por_app ?? {})
              .map(([k, v]) => `${APP[k] ?? k} ${num(v)}`)
              .join(" · ")}
          </div>
        </div>
        <div>
          <div className="label">Arquivos das mensagens</div>
          <div className="mb-1 text-sm tabular-nums">
            {num(arq.localizados)} de {num(comArquivo)} no relatório
          </div>
          <Barra feito={arq.localizados} total={comArquivo} />
          <div className="mt-1 text-[0.6875rem] text-faint">
            {comArquivo - arq.localizados > 0 ? `${num(comArquivo - arq.localizados)} não vieram no UFDR (mídia não baixada) · ` : ""}
            {num(arq.links)} só link
          </div>
        </div>
        <Integridade ok={arq.hash_ok} divergem={arq.hash_divergente} total={arq.localizados} sha={f.sha256} rotulo="UFDR" />
      </div>
      <TranscricaoUfdr f={f} />
      <div className="mt-4 flex items-center gap-2 border-t border-border pt-3 text-sm">
        <CircleUserRound className="size-4 text-muted" />
        <span className="label">Fotos de perfil</span>
        {f.fotos?.fotos ? (
          <span className="text-muted">
            {num(f.fotos.com_arquivo)} do WhatsApp em cache no aparelho{f.fotos.titular ? " (com a do titular)" : ""}
            {f.fotos.hash_divergente > 0 && <span className="text-warn"> · {num(f.fotos.hash_divergente)} com SHA-256 divergente</span>}
          </span>
        ) : (
          <span className="text-faint">nenhuma importada (fontes importadas antes desta versão: botão “Fotos de perfil”)</span>
        )}
      </div>
      <div className="mt-2 flex items-center gap-2 text-sm">
        <FolderOpen className="size-4 text-muted" />
        <span className="label">Arquivos do aparelho</span>
        {f.arquivos_aparelho ? (
          <span className="text-muted">
            {num(f.arquivos_aparelho)} sem conversa (pastas do usuário)
            {regArquivos?.importado_em ? ` · importados em ${dataHora(regArquivos.importado_em)}` : ""}
          </span>
        ) : (
          <span className="text-faint">só os anexos de mensagens (botão “Arquivos do aparelho” para importar os demais)</span>
        )}
      </div>
      <TextoMidias />
      <div className="mt-4 flex flex-wrap gap-1.5">
        {Object.entries(f.por_tipo ?? {}).map(([k, v]) => (
          <span key={k} className="chip">
            {TIPO_ITEM[k] ?? k} <span className="tabular-nums text-muted">{num(v)}</span>
          </span>
        ))}
      </div>
      {ap && (
        <dl className="mt-4 grid gap-x-6 gap-y-1 border-t border-border pt-3 text-xs sm:grid-cols-[110px_1fr_110px_1fr]">
          <dt className="text-muted">Aparelho</dt>
          <dd>{[ap.fabricante, ap.modelo].filter(Boolean).join(" ") || ap.nome || "—"}</dd>
          <dt className="text-muted">IMEI</dt>
          <dd className="font-mono">{ap.imei ?? "—"}</dd>
          <dt className="text-muted">Extração</dt>
          <dd>
            {ap.extracao_tipo ?? "—"} {ap.extracao_inicio ? `· ${ap.extracao_inicio}` : ""}
          </dd>
          <dt className="text-muted">Ferramenta</dt>
          <dd>
            {[ap.ferramenta, ap.ferramenta_versao].filter(Boolean).join(" ") || "—"}
            {ap.examinador ? ` · examinador: ${ap.examinador}` : ""}
          </dd>
        </dl>
      )}
    </>
  );
}
