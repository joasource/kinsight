import clsx from "clsx";
import { useQuery } from "@tanstack/react-query";
import { ChevronDown, ChevronRight, ExternalLink, Paperclip } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api, urlAnexo } from "@/api/client";
import { emPacote, pacoteTemItens } from "@/lib/pacote";
import type { AnexoEmail, FioAbertoEmail, MensagemEmail, OriginalEmail } from "@/api/types";
import { MenuMarcadores } from "@/components/AcoesLote";
import { ChipsMarcadores } from "@/components/Marcadores";
import { RelBadge } from "@/components/ui";
import { dataHora, dicaUtc, num, tamanho } from "@/lib/format";
import CorpoHtml from "./CorpoHtml";
import Original, { hrefDoEml } from "./Original";
import { SeloOrigem } from "./Lista";

function Destinatarios({ rotulo, lista, aviso }: { rotulo: string; lista: string[]; aviso?: string }) {
  if (!lista.length && !aviso) return null;
  return (
    <div className="flex gap-1.5 text-xs">
      <span className="w-8 shrink-0 text-faint">{rotulo}</span>
      <span className="min-w-0 break-words text-muted">{lista.length ? lista.join(", ") : aviso}</span>
    </div>
  );
}

function Anexo({ n }: { n: AnexoEmail }) {
  const nome = n.nome || `${n.tipo} #${n.id}`;
  const corpo = (
    <>
      <Paperclip className="size-3.5 shrink-0" />
      <span className="truncate">{nome}</span>
      {n.tamanho != null && <span className="text-faint">{tamanho(n.tamanho)}</span>}
    </>
  );
  const cl = "chip max-w-64 gap-1.5 border border-border-strong";
  // No Caso portátil o arquivo é a cópia ao lado da página (o campo só existe lá); o `<a>` não passa pelo adaptador.
  const copia = emPacote() ? (n as AnexoEmail & { arquivo?: string | null }).arquivo : null;
  return n.tem_arquivo ? (
    <a
      className={clsx(cl, "hover:bg-surface-3")}
      href={copia ?? urlAnexo(n.id)}
      target="_blank"
      rel="noreferrer"
      title={n.sha256 ? `SHA-256 ${n.sha256}` : undefined}
    >
      {corpo}
    </a>
  ) : (
    <span
      className={clsx(cl, "opacity-60")}
      title={emPacote() ? "O arquivo deste anexo não foi incluído no pacote (fica o registro)" : "O arquivo não está no caso (só o registro do anexo)"}
    >
      {corpo}
    </span>
  );
}

function Origem({ m, onItem }: { m: MensagemEmail; onItem: (id: number) => void }) {
  return (
    <details className="mt-3 rounded-lg border border-border bg-surface-2 text-xs">
      <summary className="cursor-pointer select-none px-2.5 py-1.5 text-muted">Origem do e-mail</summary>
      <dl className="grid grid-cols-[7rem_1fr] gap-x-2 gap-y-1 px-2.5 pb-2 pt-1">
        <dt className="text-faint">Pasta</dt>
        <dd>{m.pasta_nome}</dd>
        {m.rotulos.length > 0 && (
          <>
            <dt className="text-faint">Rótulos</dt>
            <dd className="flex flex-wrap gap-1">
              {m.rotulos.map((r) => (
                <SeloOrigem key={r}>{r}</SeloOrigem>
              ))}
            </dd>
          </>
        )}
        {m.estado_origem && (
          <>
            <dt className="text-faint">Estado</dt>
            <dd>{m.estado_origem}</dd>
          </>
        )}
        <dt className="text-faint">Itens</dt>
        <dd className="flex flex-wrap gap-2">
          {m.copias.map((c) => {
            // No Caso portátil cada cópia (o mesmo e-mail em outra conta) tem o seu .eml; o botão de baixo é o da primeira.
            const eml = emPacote() && m.copias.length > 1 ? (c as typeof c & { eml?: string | null }).eml : null;
            return (
              <span key={c.id} className="inline-flex gap-1">
                <button
                  className={pacoteTemItens() ? "text-accent hover:underline" : undefined}
                  disabled={!pacoteTemItens()}
                  onClick={() => onItem(c.id)}
                  title={
                    pacoteTemItens() ? "Abre o item com todos os detalhes da origem (inclusive o bloco do Gmail)" : "Este pacote não leva a Análise dos itens"
                  }
                >
                  item #{c.id}
                </button>
                {eml && (
                  <a className="text-accent hover:underline" href={eml} target="_blank" rel="noreferrer" download title="O .eml desta cópia, byte a byte">
                    .eml
                  </a>
                )}
              </span>
            );
          })}
        </dd>
        {m.sha256 && (
          <>
            <dt className="text-faint">SHA-256</dt>
            <dd className="break-all font-mono">{m.sha256}</dd>
          </>
        )}
      </dl>
    </details>
  );
}

function Cartao({
  m,
  aberta,
  onAlternar,
  foco,
  onFoco,
  podeEditar,
  onTirar,
  onItem,
  corpoHtml,
}: {
  m: MensagemEmail;
  aberta: boolean;
  onAlternar: () => void;
  foco: boolean;
  onFoco: () => void;
  podeEditar: boolean;
  onTirar: (ids: number[], nome: string) => void;
  onItem: (id: number) => void;
  corpoHtml: boolean;
}) {
  const [cabecalhos, setCabecalhos] = useState(false);
  const [modal, setModal] = useState<"html" | "cabecalhos" | null>(null); // celular: o Original em janela, como antes
  // Leitura padrão = HTML higienizado, sempre (sem lembrar a escolha). Só as mensagens abertas buscam o original.
  const [verTexto, setVerTexto] = useState(false);
  const original = useQuery({
    queryKey: ["email-original", m.id],
    queryFn: () => api.get<OriginalEmail>(`/emails/${m.id}/original`),
    enabled: corpoHtml && aberta && m.tem_original,
    staleTime: Infinity,
    retry: false,
  });
  const html = corpoHtml && original.data?.tem_html && original.data.html ? original.data : null;
  const texto = m.texto ? (
    <div className="whitespace-pre-wrap break-words text-sm leading-relaxed">{m.texto}</div>
  ) : (
    <div className="text-sm italic text-faint">{m.so_cabecalho ? "A origem entregou só o cabeçalho deste e-mail." : "Sem texto."}</div>
  );
  const hrefEml = hrefDoEml(m);
  const quem = m.de_titular ? "eu (titular)" : m.de_nome || m.de || "(sem remetente)";
  return (
    <article className={clsx("rounded-xl border bg-surface", foco ? "border-accent" : "border-border")} data-msg={m.id} onClick={onFoco}>
      <header className="flex cursor-pointer items-start gap-2 px-3 py-2" onClick={onAlternar}>
        {aberta ? <ChevronDown className="mt-0.5 size-4 shrink-0 text-faint" /> : <ChevronRight className="mt-0.5 size-4 shrink-0 text-faint" />}
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-baseline gap-x-2">
            <span className="text-sm font-semibold">{quem}</span>
            {m.de && m.de_nome && <span className="text-xs text-faint">&lt;{m.de}&gt;</span>}
          </div>
          {!aberta && <div className="truncate text-xs text-faint">{m.texto.replace(/\s+/g, " ").slice(0, 160)}</div>}
        </div>
        <div className="flex shrink-0 flex-wrap items-center justify-end gap-1">
          {m.apagado && <SeloOrigem tom="perigo">apagado</SeloOrigem>}
          {m.so_cabecalho && !m.detalhes.so_trecho && <SeloOrigem titulo="A origem só entregou o cabeçalho: não há corpo">só cabeçalho</SeloOrigem>}
          {!!m.detalhes.so_trecho && <SeloOrigem titulo="O aplicativo só guardou o trecho da mensagem: o corpo não está no relatório">só trecho</SeloOrigem>}
          {m.relatorio_cellebrite && <SeloOrigem titulo="Corpo do relatório Cellebrite, sem o arquivo original (.eml)">relatório Cellebrite</SeloOrigem>}
          <RelBadge n={m.relevancia ?? m.relevancia_ia} compacto />
          <ChipsMarcadores
            nomes={m.marcadores}
            onTirar={
              podeEditar
                ? (n) =>
                    onTirar(
                      m.copias.map((c) => c.id),
                      n,
                    )
                : undefined
            }
          />
          <span className="font-mono text-xs tabular-nums text-faint" title={dicaUtc(m.ts_utc)}>
            {dataHora(m.ts_utc, true)}
          </span>
        </div>
      </header>
      {aberta && (
        <div className="space-y-2 border-t border-border/60 px-3 pb-3 pt-2">
          <div className="space-y-0.5">
            <Destinatarios rotulo="Para" lista={m.para} />
            <Destinatarios rotulo="Cc" lista={m.cc} />
            <Destinatarios rotulo="Cco" lista={m.cco} aviso={m.cabecalhos_lidos ? undefined : "ainda não lido (Montar fios dos e-mails)"} />
          </div>
          {m.anexos.length > 0 && (
            <div className="flex flex-wrap gap-1.5" aria-label="Anexos">
              {m.anexos.map((n) => (
                <Anexo key={n.id} n={n} />
              ))}
            </div>
          )}
          {corpoHtml && original.isError && <div className="text-sm text-danger">{(original.error as Error).message}</div>}
          {corpoHtml && original.isPending && original.fetchStatus !== "idle" && <div className="text-xs text-faint">Abrindo e conferindo o SHA-256…</div>}
          {html && !verTexto ? <CorpoHtml o={html} /> : texto}
          {(m.tem_original || hrefEml) && (
            <div className="flex flex-wrap gap-1.5">
              {m.tem_original && (
                <>
                  {!corpoHtml && (
                    <button
                      className="btn px-2 py-1 text-xs"
                      onClick={() => setModal("html")}
                      title="O HTML do e-mail em quadro isolado: sem script e sem imagem remota"
                    >
                      Original (HTML)
                    </button>
                  )}
                  {html && (
                    <button
                      className="btn px-2 py-1 text-xs"
                      onClick={() => setVerTexto((v) => !v)}
                      title={verTexto ? "Volta ao HTML do e-mail (sem script e sem imagem remota)" : "Mostra só o texto do e-mail"}
                    >
                      {verTexto ? "HTML" : "Texto"}
                    </button>
                  )}
                  <button className="btn px-2 py-1 text-xs" onClick={() => (corpoHtml ? setCabecalhos(true) : setModal("cabecalhos"))}>
                    Cabeçalhos completos
                  </button>
                </>
              )}
              {hrefEml && (
                <a
                  className="btn px-2 py-1 text-xs"
                  href={hrefEml}
                  target={emPacote() ? "_blank" : undefined} // do disco o navegador ignora o download e sairia da página
                  download
                  title="O .eml byte a byte, com o SHA-256 conferido"
                >
                  Baixar .eml
                </a>
              )}
            </div>
          )}
          <Origem m={m} onItem={onItem} />
          {cabecalhos && <Original m={m} modo="cabecalhos" onClose={() => setCabecalhos(false)} />}
          {modal && <Original m={m} modo={modal} onClose={() => setModal(null)} />}
        </div>
      )}
    </article>
  );
}

/** O fio aberto: mensagens em ordem (só a mais recente aberta), anexos, destinatários e a origem de cada uma. */
export default function Fio({
  fio,
  foco,
  onFoco,
  podeEditar,
  onTirar,
  onItem,
  corpoHtml = false,
}: {
  fio: FioAbertoEmail;
  foco: number | null;
  onFoco: (id: number) => void;
  podeEditar: boolean;
  onTirar: (ids: number[], nome: string) => void;
  onItem: (id: number) => void;
  /** PC: o HTML higienizado é a leitura padrão do corpo. Celular (sem a prop): texto e o Original em janela, como antes. */
  corpoHtml?: boolean;
}) {
  const ultima = fio.mensagens.at(-1)!;
  const [abertas, setAbertas] = useState<Set<number>>(new Set([ultima.id]));
  const alternar = (id: number) =>
    setAbertas((s) => {
      const n = new Set(s);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });
  const todos = fio.mensagens.flatMap((m) => m.copias.map((c) => c.id));
  const doFoco = fio.mensagens.find((m) => m.id === foco) ?? ultima;
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="space-y-2 border-b border-border p-3">
        <h2 className="text-lg font-semibold leading-snug">{fio.assunto || "(sem assunto)"}</h2>
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
          <span>{fio.mensagens.length === 1 ? "1 mensagem" : `${num(fio.mensagens.length)} mensagens`}</span>
          {fio.por_assunto && <SeloOrigem titulo="Fio montado pelo assunto e pelos participantes, não pelos cabeçalhos">fio pelo assunto</SeloOrigem>}
          <span className="flex-1" />
          {fio.mensagens.length > 1 && (
            <button
              className="btn px-2 py-1 text-xs"
              onClick={() => setAbertas(abertas.size >= fio.mensagens.length ? new Set([ultima.id]) : new Set(fio.mensagens.map((m) => m.id)))}
            >
              {abertas.size >= fio.mensagens.length ? "Recolher antigas" : "Abrir todas"}
            </button>
          )}
          {podeEditar && (
            <>
              <MenuMarcadores
                ids={doFoco.copias.map((c) => c.id)}
                dica={`Põe ou tira marcadores da mensagem em foco (teclas ${emPacote() ? "4 a 9" : "1 a 0"}; Alt ou Shift tira)`}
              />
              {fio.mensagens.length > 1 && (
                <span className="flex items-center gap-1">
                  <span className="text-faint">o fio todo:</span>
                  <MenuMarcadores ids={todos} dica="Põe ou tira marcadores de todas as mensagens do fio" />
                </span>
              )}
            </>
          )}
          <Link className="btn px-2 py-1 text-xs" to={`/analise?audio=${doFoco.id}`} title="Abre o item da mensagem em foco na Análise">
            <ExternalLink className="size-3.5" /> Abrir na Análise
          </Link>
        </div>
      </div>
      <div className="min-h-0 flex-1 space-y-2 overflow-y-auto p-3">
        {fio.mensagens.map((m) => (
          <Cartao
            key={m.id}
            m={m}
            aberta={abertas.has(m.id)}
            onAlternar={() => alternar(m.id)}
            foco={m.id === doFoco.id}
            onFoco={() => onFoco(m.id)}
            podeEditar={podeEditar}
            onTirar={onTirar}
            onItem={onItem}
            corpoHtml={corpoHtml}
          />
        ))}
      </div>
    </div>
  );
}
