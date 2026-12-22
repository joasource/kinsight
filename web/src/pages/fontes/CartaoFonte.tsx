import { BotaoAdmin, EditarRegistro } from "@/components/AdminAcoes";
import { useModoAdmin } from "@/components/ModoAdmin";
import {
  CircleUserRound,
  Cloud,
  Eye,
  EyeOff,
  FileSpreadsheet,
  FolderOpen,
  Globe,
  PackageOpen,
  Pencil,
  Reply,
  ScanText,
  Smartphone,
  Trash2,
  Users,
} from "lucide-react";
import clsx from "clsx";
import { useState } from "react";
import { Link } from "react-router-dom";
import type { Fonte } from "@/api/types";
import { Barra } from "@/components/Tarefas";
import { useAuth } from "@/lib/auth";
import { dataHora, num } from "@/lib/format";
import { ContasBrutas } from "./contasBrutas";
import { ArquivosAparelho, FotosPerfil, MembrosGrupos, NoCaso, Remover, RespostasMensagens } from "./janelas";
import { Integridade, Rotulo } from "./comum";
import { ExtrairMidia } from "./midia";
import { DetalheApple } from "./apple";
import { AvisoNoGoogle, DetalheGoogle } from "./google";
import { DetalheUfdr } from "./ufdr";

export function CartaoFonte({ f, ativas }: { f: Fonte; ativas: number }) {
  const { admin, podeEditar } = useAuth();
  const [modal, setModal] = useState<"midia" | "fotos" | "membros" | "respostas" | "arquivos" | "remover" | "editar" | "nocaso" | "contas" | null>(null);
  const modo = useModoAdmin();
  const loc = f.localizados ?? 0;
  const ufdr = f.tipo === "ufdr";
  const apple = f.tipo === "apple_telematico";
  const google = f.tipo === "google_telematico";
  const fora = !!f.fora_em;
  const membrosLidos = (f.parametros.membros_banco as { lido_em?: string } | undefined)?.lido_em;
  const respostasLidas = (f.parametros.respostas_ufdr as { lido_em?: string } | undefined)?.lido_em;
  return (
    <div className={clsx("card p-5 fade-in", fora && "border-warn/40")}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 items-start gap-3">
          <div className="rounded-xl bg-accent-soft p-2.5 text-accent">
            {apple ? (
              <Cloud className="size-5" />
            ) : google ? (
              <Globe className="size-5" />
            ) : ufdr ? (
              <Smartphone className="size-5" />
            ) : (
              <FileSpreadsheet className="size-5" />
            )}
          </div>
          <div className="min-w-0">
            {podeEditar ? <Rotulo fonte={f} /> : <div className="font-semibold">{f.rotulo || `Fonte #${f.id}`}</div>}
            <div className="truncate font-mono text-xs text-muted" title={f.caminho}>
              {f.caminho}
            </div>
            <div className="mt-1 flex flex-wrap gap-1.5">
              <span className="chip">
                #{f.id} · {apple ? "Retorno da Apple (iCloud)" : google ? "Retorno do Google" : ufdr ? "Relatório UFDR (Cellebrite)" : "CSV do IPED"}
              </span>
              {google && f.parametros.modalidade === "cadastral" && (
                <span
                  className="chip border-accent/40 text-accent"
                  title="Só os dados cadastrais da conta e dos aparelhos: sem mensagens, e-mails nem arquivos"
                >
                  Dados cadastrais
                </span>
              )}
              <span className="chip">
                importado {dataHora(f.importado_em)} {f.importado_por ? `por ${f.importado_por}` : ""}
              </span>
              {fora && (
                <span
                  className="chip border-warn/50 bg-warn/10 text-warn"
                  title={`Fora do caso desde ${dataHora(f.fora_em)}${f.fora_por ? ` por ${f.fora_por}` : ""}`}
                >
                  <EyeOff className="size-3" /> fora do caso
                </span>
              )}
              {fora && (
                <Link
                  to={`/explorar?fontes=${f.id}&duplicatas=todas`}
                  className="chip hover:brightness-125"
                  title="Os itens continuam guardados: ver no Explorador"
                >
                  <Eye className="size-3" /> ver os itens
                </Link>
              )}
            </div>
          </div>
        </div>
        {podeEditar && (
          <div className="flex flex-wrap gap-2">
            {(fora || ativas > 1) && (
              <button
                className={clsx("btn", !fora && "text-warn")}
                onClick={() => setModal("nocaso")}
                title={fora ? "Voltar a considerar esta fonte no caso" : "O caso passa a não considerar esta fonte (nada é apagado; dá para trazer de volta)"}
              >
                {fora ? <Eye className="size-4" /> : <EyeOff className="size-4" />} {fora ? "Trazer de volta ao caso" : "Deixar fora do caso"}
              </button>
            )}
            {(google || apple) && (
              <button className="btn" onClick={() => setModal("contas")} title="Um zip por conta, só com os arquivos dela, sem alterar nada">
                <PackageOpen className="size-4" /> Exportar conteúdo bruto
              </button>
            )}
            {ufdr && (
              <button className="btn" onClick={() => setModal("fotos")} title="Copiar as fotos de perfil do WhatsApp guardadas no aparelho">
                <CircleUserRound className="size-4" /> Fotos de perfil
              </button>
            )}
            {ufdr && (
              <button
                className="btn"
                onClick={() => setModal("membros")}
                title={
                  membrosLidos
                    ? `Ex-membros, entrada e criador dos grupos pelo banco do WhatsApp (lido em ${dataHora(membrosLidos)})`
                    : "Ex-membros, entrada e criador dos grupos pelo banco do WhatsApp — ainda não lido nesta fonte"
                }
              >
                <Users className="size-4" /> Membros dos grupos
                {!membrosLidos && <span className="size-1.5 rounded-full bg-warn" />}
              </button>
            )}
            {ufdr && (
              <button
                className="btn"
                onClick={() => setModal("respostas")}
                title={
                  respostasLidas
                    ? `Vínculos de resposta relidos do UFDR em ${dataHora(respostasLidas)}`
                    : "Reler os vínculos de resposta (QuotedMessageData / msgstore) sem alterar anexos nem extrações"
                }
              >
                <Reply className="size-4" /> Respostas
              </button>
            )}
            {ufdr && (
              <button className="btn" onClick={() => setModal("arquivos")} title="Importar os arquivos das pastas do usuário que não são anexo de mensagem">
                <FolderOpen className="size-4" /> Arquivos do aparelho
              </button>
            )}
            {ufdr && !!(f.por_tipo?.imagem || f.por_tipo?.video || f.por_tipo?.documento) && (
              <button className="btn" onClick={() => setModal("midia")}>
                <ScanText className="size-4" /> Extrair texto das mídias
              </button>
            )}
            {admin && (
              <>
                <BotaoAdmin onClick={() => setModal("editar")} titulo="Editar todos os campos da fonte">
                  <Pencil className="size-3.5" /> Editar registro
                </BotaoAdmin>
                <button
                  className="btn text-danger"
                  onClick={() => (modo.ativo ? setModal("remover") : modo.pedirAtivacao())}
                  title="Apagar fonte (modo administrador)"
                >
                  <Trash2 className="size-4" />
                </button>
              </>
            )}
          </div>
        )}
      </div>
      {apple ? (
        <DetalheApple f={f} />
      ) : google ? (
        <DetalheGoogle f={f} />
      ) : ufdr ? (
        <DetalheUfdr f={f} />
      ) : (
        <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <div className="label">Itens</div>
            <div className="text-xl font-semibold tabular-nums">{num(f.n)}</div>
            <div className="text-xs text-muted">
              {f.contas} contas · {num(f.conversas)} conversas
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
          </div>
          <div>
            <div className="label">Arquivos localizados</div>
            <div className="mb-1 text-sm tabular-nums">
              {num(loc)} de {num(f.n)}
            </div>
            <Barra feito={loc} total={f.n} />
            <div className="mt-1 truncate font-mono text-[0.6875rem] text-faint" title={f.pasta_audios ?? ""}>
              {f.pasta_audios ?? "pasta não informada"}
            </div>
          </div>
          <Integridade ok={f.hash_ok ?? 0} divergem={f.hash_divergente ?? 0} total={f.n} sha={f.sha256} rotulo="CSV" />
        </div>
      )}
      <AvisoNoGoogle f={f} />
      {modal === "midia" && <ExtrairMidia onClose={() => setModal(null)} />}
      {modal === "fotos" && <FotosPerfil fonte={f} onClose={() => setModal(null)} />}
      {modal === "membros" && <MembrosGrupos fonte={f} onClose={() => setModal(null)} />}
      {modal === "respostas" && <RespostasMensagens fonte={f} onClose={() => setModal(null)} />}
      {modal === "arquivos" && <ArquivosAparelho fonte={f} onClose={() => setModal(null)} />}
      {modal === "remover" && <Remover fonte={f} onClose={() => setModal(null)} />}
      {modal === "contas" && <ContasBrutas fonte={f} onClose={() => setModal(null)} />}
      {modal === "nocaso" && <NoCaso fonte={f} onClose={() => setModal(null)} />}
      {modal === "editar" && <EditarRegistro tabela="fontes" id={f.id} onClose={() => setModal(null)} />}
    </div>
  );
}
