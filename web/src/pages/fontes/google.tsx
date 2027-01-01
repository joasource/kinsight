import { useMutation, useQuery } from "@tanstack/react-query";
import { KeyRound, RefreshCw, Smartphone, TriangleAlert } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "@/api/client";
import type { AparelhoGoogle, AtividadeFonte, BackupFonte, DriveFonte, Fonte, FotosFonte, NoCasoGoogle, Tarefa, ValorNoCaso } from "@/api/types";
import { Ligacoes, urlItens } from "@/components/LigacoesIdentificador";
import { useToast } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { dataHora, num, tamanho } from "@/lib/format";
import { AcessosGoogle } from "./acessos";
import { CopiarHash } from "./comum";
import { Entregas } from "./entregas";
import { GruposDaFonte } from "./grupos";

// O que a leitura dos dados cadastrais grava em ``fontes.parametros`` (ingest/google/dados.py).
type Conta = {
  nome?: string;
  nascimento?: string;
  criacao?: string;
  status?: string;
  termos_ip?: string;
  email_recuperacao?: string;
  sms_recuperacao?: string;
  emails_alternativos?: string[];
  telefones?: { numero?: string }[];
  exclusao?: string;
  ultimos_logins?: string[];
  diferencas?: Record<string, unknown[]>;
};
type Ficha = {
  android_id: string;
  android_hex?: string;
  modelo?: string;
  marca?: string;
  imeis?: string[];
  contas?: string[];
  cadastro?: string;
  primeira_conexao?: string;
  ultima_conexao?: string;
  ultimo_ip?: string;
};
type Localizacao = { ligada?: boolean; apagada_em?: string; retencao_dias?: number; aparelhos?: { nome?: string }[] };
type Waze = { email?: string; nome?: string; cadastro?: string; ultimo_login?: string };
type Periodo = { inicio?: string; fim?: string };

const quando = (v?: string) => (v ? dataHora(v) : "—");

function Campo({ rotulo, children }: { rotulo: string; children: React.ReactNode }) {
  return (
    <div className="min-w-0">
      <div className="label">{rotulo}</div>
      <div className="text-sm break-words">{children}</div>
    </div>
  );
}

const dia = (v: string) => v.slice(0, 10).split("-").reverse().join("/");

function ResumoAtividade({ fonte, d }: { fonte: number; d: AtividadeFonte }) {
  return (
    <div className="space-y-1 border-t border-border pt-3 text-sm">
      <div>
        <span className="label mr-2">Minha Atividade</span>
        <Link to={`/explorar?fontes=${fonte}&origem=google&atividade=pesquisa,navegacao,video,maps,app,voz,outra`} className="text-accent hover:underline">
          {num(d.itens)} atividades
        </Link>
        {d.grupos.pesquisa ? ` · ${num(d.grupos.pesquisa)} pesquisas e pedidos` : ""}
        {d.grupos.app ? ` · ${num(d.grupos.app)} usos de apps` : ""}
        {d.avisos ? ` · ${num(d.avisos)} avisos do Google (só contados)` : ""}
      </div>
      <div className="text-xs text-muted">{d.produtos.map((p) => `${p.produto} ${num(p.itens)}`).join(" · ")}</div>
      {d.massa.map((m) => (
        <div key={m.dia} className="flex items-start gap-1.5 text-warn">
          <TriangleAlert className="mt-0.5 size-4 shrink-0" />
          <span>
            Exclusão em massa: {num(m.quantas)} registros distintos
            {m.linhas ? ` (${num(m.linhas)} linhas no arquivo do Google)` : ""} de atividades apagadas em {dia(m.dia)}
            {m.de && m.ate ? `, de ${dia(m.de)} a ${dia(m.ate)}` : ""}.
          </span>
        </div>
      ))}
      {(d.automatica || d.periodos || d.registros > 0 || d.apagadas > 0) && (
        <div className="text-xs">
          <span className="text-muted">Exclusões: </span>
          {[
            d.automatica ? `exclusão automática (o que tem mais de ${d.automatica.meses} meses; última em ${dia(d.automatica.ultima)})` : null,
            d.periodos ? `${num(d.periodos.vezes)} de um período (${dia(d.periodos.primeira)} a ${dia(d.periodos.ultima)})` : null,
            d.registros ? `${num(d.registros)} de registros avulsos` : null,
            d.apagadas ? `${num(d.apagadas)} atividades apagadas ao todo` : null,
          ]
            .filter(Boolean)
            .join(" · ")}
          <span className="text-faint"> (o tipo é interpretação do registro do Google)</span>
        </div>
      )}
      {d.configuracoes.length > 0 && (
        <div className="text-xs text-muted">
          {d.configuracoes.map((c) => `${c.nome}: ${c.estado === "On" ? "ligada" : (c.estado ?? "—")}${c.data ? ` em ${dia(c.data)}` : ""}`).join(" · ")}
        </div>
      )}
    </div>
  );
}

const RESULTADO: Record<string, string> = {
  com_registros: "com registros",
  sem_registros: "sem registros",
  nao_localizado: "não localizado",
};

/** Os pedidos dos ofícios que chegaram a esta conta, com o caminho que o Google resolveu (IMEI → Android ID → conta). */
function PedidosDaConta({ consultas }: { consultas: NonNullable<Fonte["google"]>["consultas"] }) {
  return (
    <div className="border-t border-border pt-3">
      <div className="label mb-1">Pedidos que chegaram a esta conta</div>
      <div className="space-y-1.5">
        {consultas.map((c) => (
          <div key={`${c.oficio}-${c.tipo}-${c.valor}-${c.android_id}`} className="text-xs break-all">
            <span className="font-medium">{c.tipo === "imei" ? `IMEI ${c.valor}` : c.valor}</span> · {c.oficio} · {RESULTADO[c.resultado] ?? c.resultado}
            {c.caminho.length > 0 && <div className="text-muted">{c.caminho.map(([v, t]) => `${t} ${v}`).join(" → ")}</div>}
          </div>
        ))}
      </div>
      <Link to="/fontes/retornos-google" className="mt-1 inline-block text-xs text-accent hover:underline">
        Ver todos os aparelhos e contas consultados
      </Link>
    </div>
  );
}

/** O que se achou do aparelho de uma conta Google no resto do caso (usado também em Cruzamento de fontes). */
export function LigacoesDoAparelho({ a }: { a: AparelhoGoogle }) {
  return (
    <>
      {a.mesmo_aparelho.map((m) => (
        <div key={m.fonte_id} className="text-xs text-accent">
          Mesmo aparelho (IMEI) da fonte #{m.fonte_id} {m.rotulo ?? m.modelo ?? ""}
        </div>
      ))}
      {a.citado.map((c) => (
        <Link key={c.valor} to={`/explorar?identificador=imei:${c.valor}`} className="block text-xs text-accent hover:underline">
          IMEI {c.valor} citado em {num(c.itens)} {c.itens === 1 ? "item" : "itens"}
        </Link>
      ))}
      {a.outras_contas.map((o) => (
        <div key={o.email} className="text-xs break-all text-muted">
          Também neste aparelho: {o.email}
          {o.fonte_id ? ` (fonte #${o.fonte_id})` : ""}
        </div>
      ))}
    </>
  );
}

/** No cartão do UFDR: a conta Google em cuja ficha de aparelho está o IMEI dele. */
export function AvisoNoGoogle({ f }: { f: Fonte }) {
  return (
    <>
      {f.no_google?.map((g) => (
        <div key={`${g.fonte_id}-${g.modelo}`} className="mt-3 text-xs break-all text-accent">
          Mesmo aparelho (IMEI) da conta Google {g.email} (fonte #{g.fonte_id})
        </div>
      ))}
    </>
  );
}

function ResumoDrive({ fonte, d }: { fonte: number; d: DriveFonte }) {
  return (
    <div className="border-t border-border pt-3">
      <div className="label">Google Drive</div>
      <div className="text-sm break-words">
        <Link to={`/explorar?fontes=${fonte}`} className="text-accent hover:underline">
          {num(d.arquivos)} arquivos
        </Link>{" "}
        · {num(d.pastas)} pastas ·{" "}
        <Link to={`/explorar?fontes=${fonte}&compartilhado=true`} className="text-accent hover:underline">
          {num(d.compartilhados)} compartilhados
        </Link>{" "}
        ({num(d.link_publico)} com link público) · {num(d.lixeira)} na lixeira
      </div>
      <div className="text-xs text-muted">
        {quando(d.inicio ?? undefined).slice(0, 10)} – {quando(d.fim ?? undefined).slice(0, 10)} · {num(d.versoes_anexo)} versões anteriores diferentes (
        {num(d.versoes_iguais)} iguais à atual) · {num(d.acoes_ip)} ações com IP · {num(d.miniaturas_ignoradas)} miniaturas ignoradas
        {d.repetidos ? ` · ${num(d.repetidos)} repetidos na entrega` : ""}
      </div>
    </div>
  );
}

const intervalo = (a?: string | null, b?: string | null) => `${quando(a ?? undefined).slice(0, 10)} – ${quando(b ?? undefined).slice(0, 10)}`;

function ResumoFotos({ fonte, d }: { fonte: number; d: FotosFonte }) {
  const x = d.exclusoes;
  const informado = [d.cadastro.fotos != null ? `${num(d.cadastro.fotos)} fotos` : null, d.cadastro.videos != null ? `${num(d.cadastro.videos)} vídeos` : null]
    .filter(Boolean)
    .join(" e ");
  return (
    <div className="space-y-1 border-t border-border pt-3 text-sm">
      <div className="break-words">
        <span className="label mr-2">Google Fotos</span>
        <Link to={d.conversa_id ? `/conversas/${d.conversa_id}` : `/explorar?fontes=${fonte}`} className="text-accent hover:underline">
          {num(d.midias)} mídias
        </Link>{" "}
        · {num(d.fotos)} fotos · {num(d.videos)} vídeos · {num(d.videos_live)} com Live Photo · {num(d.excluidas)} excluídas com arquivo
        {d.sem_ficha ? ` · ${num(d.sem_ficha)} sem ficha` : ""}
      </div>
      <div className="text-xs text-muted">
        Capturas de {intervalo(d.captura_inicio, d.captura_fim)} · enviadas de {intervalo(d.envio_inicio, d.envio_fim)} · {num(d.com_ip_envio)} com IP do envio
        · {num(d.com_local)} com local gravado
        {d.com_lugar_reconhecido ? ` · ${num(d.com_lugar_reconhecido)} com lugar reconhecido na imagem (palpite do Google)` : ""}
      </div>
      <div className="text-xs text-muted">
        O recorte da entrega é pela data de envio ao Google, não pela de captura.{informado ? ` O cadastro da conta informa ${informado}.` : ""}
      </div>
      {x.massa.map((m) => (
        <div key={m.dia} className="flex items-start gap-1.5 text-warn">
          <TriangleAlert className="mt-0.5 size-4 shrink-0" />
          <span>
            Exclusão em massa: {num(m.quantas)} mídias com expurgo em {dia(m.dia)}.
          </span>
        </div>
      ))}
      {x.registros > 0 && (
        <div className="text-xs">
          {num(x.registros)} registros de exclusão de mídias que não vieram (o Google não diz o que eram){x.sem_data ? `; ${num(x.sem_data)} sem data` : ""}.
        </div>
      )}
      {d.incompleto && <div className="text-xs text-warn">Lidas sem alguma das partes: ficha ou vídeo podem faltar. Importe as partes que faltam.</div>}
    </div>
  );
}

function ResumoBackup({ b }: { b: BackupFonte }) {
  const cifrados = Object.entries(b.cifrados);
  return (
    <div className="border-t border-border pt-3">
      <div className="label">Backups de celular</div>
      {b.numeros.map((n) => (
        <div key={n.telefone} className="text-sm break-words">
          WhatsApp {n.telefone}: {num(n.midias)} mídias (
          {Object.entries(n.por_tipo)
            .map(([t, q]) => `${t} ${num(q)}`)
            .join(", ")}
          )
        </div>
      ))}
      <div className="text-xs text-muted">
        {num(b.md5_conferidos)} conferidas pelo MD5 do Google
        {b.repetidos ? ` · ${num(b.repetidos)} repetidas, sem item novo` : ""}
        {b.avulsos ? ` · ${num(b.avulsos)} arquivos do Google One` : ""}
      </div>
      {!!b.md5_diferente && <div className="text-xs text-danger">{num(b.md5_diferente)} não conferem com o MD5 do Google: não importadas.</div>}
      {cifrados.length > 0 && (
        <div className="text-xs text-muted">
          Cifrados, só contados: {cifrados.map(([t, q]) => `${t} ${num(q)}`).join(", ")}. O retorno não traz o banco de mensagens.
        </div>
      )}
      {b.aparelhos.map((a) => (
        <details key={a.android_id} className="text-xs">
          <summary className="cursor-pointer text-muted">
            Backup de {num(a.apps)} {a.apps === 1 ? "aplicativo" : "aplicativos"} do aparelho {a.modelo ?? a.android_id}, último em{" "}
            {quando(a.ultimo ?? undefined).slice(0, 10)} (cifrado)
          </summary>
          {b.apps
            .filter((x) => x.android_id === a.android_id)
            .map((x) => (
              <div key={x.pacote} className="break-all">
                {x.pacote} · {quando(x.ultima_atualizacao ?? undefined).slice(0, 10)}
                {x.tamanho != null ? ` · ${tamanho(x.tamanho)}` : ""}
              </div>
            ))}
        </details>
      ))}
    </div>
  );
}

const PAPEL: Record<ValorNoCaso["papel"], string> = {
  email_conta: "e-mail da conta",
  email_recuperacao: "e-mail de recuperação",
  email_contato: "e-mail de contato",
  email_alternativo: "e-mail alternativo",
  sms_recuperacao: "telefone de recuperação",
  telefone: "telefone da conta",
};

/** O que bate no caso: telefone e e-mail da conta (o dela, os de recuperação) que aparecem no resto do caso. Uma
 * consulta para todas as contas (a página Fontes mostra todas de uma vez); sem nada que bata, nada aparece. */
function NoCaso({ fonte }: { fonte: number }) {
  const { data } = useQuery({ queryKey: ["google-no-caso"], queryFn: () => api.get<NoCasoGoogle>("/google/no-caso"), staleTime: 60_000 });
  const itens = data?.contas?.find((c) => c.fonte_id === fonte)?.itens ?? [];
  if (!itens.length) return null;
  return (
    <div className="border-t border-border pt-3">
      <div className="label mb-1" title="Telefones e e-mails desta conta que aparecem no resto do caso. Só aviso: nada é juntado.">
        No caso
      </div>
      <div className="space-y-2">
        {itens.map((v) => (
          <div key={`${v.tipo}:${v.valor_norm}`} className="grid gap-x-4 gap-y-0.5 text-sm sm:grid-cols-[minmax(0,18rem)_minmax(0,1fr)]">
            <div className="min-w-0">
              <div className="break-all">{v.valor}</div>
              <div className="text-xs text-muted">
                {PAPEL[v.papel]}
                {v.itens > 0 && (
                  <>
                    {" · "}
                    <Link className="text-accent hover:underline" to={urlItens(v)} title="Abre os itens que citam este valor">
                      citado em {num(v.itens)} {v.itens === 1 ? "item" : "itens"}
                    </Link>
                  </>
                )}
              </div>
            </div>
            <Ligacoes lista={v.ligacoes} total={v.ligacoes_total} tipo={v.tipo} />
          </div>
        ))}
      </div>
    </div>
  );
}

/** Fonte do retorno do Google: uma conta, com os zips conferidos com o PDF de hashes e os dados cadastrais. */
export function DetalheGoogle({ f }: { f: Fonte }) {
  const { podeEditar } = useAuth();
  const nav = useNavigate();
  const toast = useToast();
  const [acessos, setAcessos] = useState(false);
  const ler = useMutation({
    mutationFn: () => api.post<Tarefa>("/tarefas", { operacao: "ler_dados_google", parametros: { fonte_id: f.id } }),
    onSuccess: (t) => nav(`/tarefas/${t.id}`),
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  const g = f.google;
  const p = f.parametros as {
    conta?: Conta;
    aparelhos?: Ficha[];
    localizacao?: Localizacao;
    waze?: Waze;
    periodos?: Record<string, Periodo>;
    entrega?: { n: number };
    dados_lidos?: { recusados?: string[] };
    gmail?: { recusados?: string[] };
    drive?: { recusados?: string[] };
    backup_google?: { recusados?: string[] };
    atividade?: { recusados?: string[] };
    google_fotos?: { recusados?: string[] };
  };
  const c = p.conta;
  const cadastral = f.parametros.modalidade === "cadastral"; // só conta e aparelhos: sem Gmail para ler
  const loc = p.localizacao;
  const ligacoes = new Map((g?.aparelhos ?? []).map((a) => [a.android_id, a]));
  const periodos = Object.entries(p.periodos ?? {}).filter(([, v]) => v.inicio || v.fim);
  return (
    <div className="mt-4 space-y-4">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div>
          <div className="label">Conta Google</div>
          <div className="truncate text-sm font-medium">{String(f.parametros.email ?? "—")}</div>
          <div className="text-xs text-muted">
            ID {String(f.parametros.gaia ?? "—")} · protocolo {String(f.parametros.protocolo ?? "—")}
          </div>
        </div>
        <div>
          <div className="label">Zips da entrega</div>
          <div className="text-xl font-semibold tabular-nums">{tamanho(f.tamanho)}</div>
          <div className="text-xs text-muted">
            {num(g?.externos ?? 0)} zips externos{g?.compartilhados ? ", compartilhados com outras contas do caso" : ", lidos no lugar, sem cópia no caso"}
          </div>
          <div className="text-xs font-medium">desta conta: {tamanho(g?.tamanho_conta ?? 0)}</div>
        </div>
        <div>
          <div className="label">Conferidos com o Google (SHA-512)</div>
          <div className="text-xl font-semibold tabular-nums">
            {num(g?.iguais_pdf ?? 0)} de {num(g?.arquivos ?? 0)}
          </div>
          {!!g?.cadastro && <div className="text-xs text-muted">inclui {num(g.cadastro)} de cadastro, fora dos grupos</div>}
          {!!g?.divergentes && <div className="text-xs text-danger">{num(g.divergentes)} divergentes do PDF: nada é lido deles</div>}
          {!!g?.pendentes && <div className="text-xs text-warn">{num(g.pendentes)} ainda não conferidos</div>}
        </div>
        <div>
          <div className="label">Integridade (SHA-256)</div>
          {f.sha256 ? (
            <CopiarHash sha={f.sha256} rotulo="manifesto dos zips" />
          ) : (
            <div className="text-sm text-warn">incompleto: rode a importação de novo</div>
          )}
        </div>
      </div>

      <div className="flex flex-wrap gap-2">
        {!!(g?.acessos || g?.acoes_email || g?.acoes_drive || g?.fotos?.com_ip_envio) && (
          <button className="btn" onClick={() => setAcessos(true)}>
            <KeyRound className="size-4" /> Acessos ({num(g.acessos)}
            {g.acoes_email ? ` + ${num(g.acoes_email)} no Gmail` : ""}
            {g.acoes_drive ? ` + ${num(g.acoes_drive)} no Drive` : ""})
          </button>
        )}
        {podeEditar &&
          (!p.dados_lidos ||
            (!cadastral && !p.gmail) ||
            g?.a_ler ||
            [p.dados_lidos, p.gmail, p.drive, p.backup_google, p.atividade, p.google_fotos].some((x) => x?.recusados?.length)) && (
            <button
              className="btn"
              onClick={() => ler.mutate()}
              disabled={ler.isPending}
              title="Conta, aparelhos, acessos, agenda, Gmail, Drive, Fotos, backups e Minha Atividade"
            >
              <RefreshCw className="size-4" /> Ler dados
            </button>
          )}
      </div>
      {!!p.dados_lidos?.recusados?.length && (
        <div className="flex items-start gap-2 text-xs text-warn">
          <TriangleAlert className="size-4 shrink-0" /> {num(p.dados_lidos.recusados.length)} arquivos não puderam ser lidos (ver a tarefa).
        </div>
      )}

      {p.entrega && <Entregas fonte={f.id} n={p.entrega.n} />}

      <GruposDaFonte f={f} />

      {g?.gmail && (
        <div className="border-t border-border pt-3">
          <div className="label">Gmail</div>
          <div className="text-sm break-words">
            <Link to={`/explorar?fontes=${f.id}&itens=texto`} className="text-accent hover:underline">
              {num(g.gmail.emails)} e-mails
            </Link>{" "}
            · {num(g.gmail.enviados)} enviados · {num(g.gmail.lixeira)} na lixeira · {num(g.gmail.apagados)} apagados definitivamente · {num(g.gmail.anexos)}{" "}
            anexos
          </div>
          <div className="text-xs text-muted">
            {quando(g.gmail.inicio ?? undefined).slice(0, 10)} – {quando(g.gmail.fim ?? undefined).slice(0, 10)} · {num(g.gmail.acoes_ip)} ações com IP
            {g.gmail.repetidos ? ` · ${num(g.gmail.repetidos)} repetidos na entrega, conferidos` : ""}
          </div>
          {g.gmail.sem_informacao && (
            <div className="text-xs text-warn">Sem MessageInformation: o retorno não trouxe rótulos, datas nem ações desta conta.</div>
          )}
          {!!g.gmail.alterados && <div className="text-xs text-warn">{num(g.gmail.alterados)} e-mails com conteúdo diferente entre as partes.</div>}
        </div>
      )}

      {g?.fotos && <ResumoFotos fonte={f.id} d={g.fotos} />}
      {g?.drive && <ResumoDrive fonte={f.id} d={g.drive} />}
      {g?.backup && <ResumoBackup b={g.backup} />}
      {g?.atividade && <ResumoAtividade fonte={f.id} d={g.atividade} />}

      {c && (
        <div className="grid gap-4 border-t border-border pt-3 sm:grid-cols-2 lg:grid-cols-4">
          <Campo rotulo="Nome">
            {c.nome ?? "—"}
            {c.nascimento ? <div className="text-xs text-muted">nascimento {c.nascimento.split("-").reverse().join("/")}</div> : null}
          </Campo>
          <Campo rotulo="Telefones">
            {[...new Set([...(c.telefones ?? []).map((t) => t.numero), c.sms_recuperacao?.replace(/\s*\[.*\]$/, "")].filter(Boolean))].join(", ") || "—"}
          </Campo>
          <Campo rotulo="Conta criada">
            {quando(c.criacao)}
            <div className="text-xs text-muted">
              {c.status ?? ""}
              {c.termos_ip ? ` · termos aceitos do IP ${c.termos_ip}` : ""}
            </div>
            {c.exclusao ? <div className="text-xs text-danger">excluída em {quando(c.exclusao)}</div> : null}
          </Campo>
          <Campo rotulo="E-mails de recuperação">{[c.email_recuperacao, ...(c.emails_alternativos ?? [])].filter(Boolean).join(", ") || "—"}</Campo>
          {!!c.ultimos_logins?.length && (
            <Campo rotulo="Últimos acessos">
              {c.ultimos_logins.map((d) => quando(d)).join(" · ")}
              <div className="text-xs text-muted">só as datas: o retorno cadastral não traz o IP</div>
            </Campo>
          )}
          {c.diferencas && (
            <div className="text-xs text-warn sm:col-span-2 lg:col-span-4">
              A conta veio em mais de uma exportação; vale a mais recente. Mudou: {Object.keys(c.diferencas).join(", ")}.
            </div>
          )}
        </div>
      )}

      {c && <NoCaso fonte={f.id} />}

      {!!g?.consultas.length && <PedidosDaConta consultas={g.consultas} />}

      {!!p.aparelhos?.length && (
        <div className="border-t border-border pt-3">
          <div className="label mb-1">Aparelhos Android</div>
          <div className="grid gap-2 lg:grid-cols-2">
            {p.aparelhos.map((a) => (
              <div key={a.android_id} className="rounded-lg border border-border p-3">
                <div className="flex items-center gap-2 text-sm font-medium">
                  <Smartphone className="size-4 shrink-0 text-accent" /> {[a.marca, a.modelo].filter(Boolean).join(" ") || "Aparelho"}
                </div>
                <div className="text-xs break-all text-muted">
                  {a.imeis?.length ? `IMEI ${a.imeis.join(", ")} · ` : ""}Android ID <span title={`hexadecimal: ${a.android_hex}`}>{a.android_id}</span>
                </div>
                <div className="text-xs text-muted">
                  Primeira conexão {quando(a.primeira_conexao)} · última {quando(a.ultima_conexao)}
                  {a.ultimo_ip ? ` (IP ${a.ultimo_ip})` : ""}
                </div>
                {!!a.contas?.length && <div className="text-xs break-all text-muted">Contas: {a.contas.join(", ")}</div>}
                {ligacoes.has(a.android_id) && <LigacoesDoAparelho a={ligacoes.get(a.android_id)!} />}
              </div>
            ))}
          </div>
        </div>
      )}

      {(loc || p.waze || periodos.length > 0) && (
        <div className="grid gap-4 border-t border-border pt-3 sm:grid-cols-2 lg:grid-cols-3">
          {loc && (
            <Campo rotulo="Linha do tempo de localização">
              {loc.ligada ? "Ligada" : "Desligada"}
              {loc.apagada_em ? <div className="text-xs text-warn">apagada em {quando(loc.apagada_em)}</div> : null}
              {loc.retencao_dias ? <div className="text-xs text-muted">retenção de {num(loc.retencao_dias)} dias</div> : null}
            </Campo>
          )}
          {p.waze && (
            <Campo rotulo="Waze">
              {p.waze.nome ?? p.waze.email ?? "—"}
              <div className="text-xs text-muted">
                cadastro {quando(p.waze.cadastro)} · último login {quando(p.waze.ultimo_login)}
              </div>
            </Campo>
          )}
          {periodos.length > 0 && (
            <Campo rotulo="Período da quebra">
              <details>
                <summary className="cursor-pointer text-xs text-muted">
                  {num(periodos.length)} {periodos.length === 1 ? "produto" : "produtos"} com período
                </summary>
                {periodos.map(([k, v]) => (
                  <div key={k} className="text-xs break-all">
                    {k}: {quando(v.inicio).slice(0, 10)} – {quando(v.fim).slice(0, 10)}
                  </div>
                ))}
              </details>
            </Campo>
          )}
        </div>
      )}
      {acessos && <AcessosGoogle fonte={f.id} onClose={() => setAcessos(false)} />}
    </div>
  );
}
