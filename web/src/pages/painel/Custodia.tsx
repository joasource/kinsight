import { Fingerprint, HardDrive, ShieldCheck, Smartphone } from "lucide-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import type { Hashes, PainelCustodia, Tarefa } from "@/api/types";
import { dataHora, num, pct, tamanho } from "@/lib/format";
import { cor } from "@/lib/theme";
import { Bloco, blocos, Nada } from "./comum";

const TIPO_FONTE: Record<string, string> = {
  iped_csv: "IPED (CSV)",
  ufdr: "Cellebrite UFDR",
  apple_telematico: "Retorno da Apple (iCloud)",
  google_telematico: "Retorno do Google",
  iphone: "iPhone",
};

// O Google costuma nomear os PDFs "Carta <ref>.pdf" e "Anexo <ref>.pdf": o rótulo só entra quando o nome não o traz
// (senão a linha dizia "Carta Carta <ref>.pdf").
const comRotulo = (rotulo: string, nome: string) => (nome.toLowerCase().startsWith(rotulo.toLowerCase()) ? nome : `${rotulo} ${nome}`);

function CartaoHash({ titulo, h }: { titulo: string; h: Hashes }) {
  const partes = [
    { n: h.conferem, c: cor("ok"), r: "conferem" },
    { n: h.divergem, c: cor("danger"), r: "divergem" },
    { n: h.sem_hash, c: cor("warn"), r: "sem hash na origem" },
    { n: h.sem_arquivo, c: cor("border-strong"), r: "sem cópia local" },
  ];
  return (
    <div className="card p-4">
      <div className="flex items-center justify-between">
        <div className="label">{titulo}</div>
        <Fingerprint className={h.divergem ? "size-4 text-danger" : "size-4 text-ok"} />
      </div>
      <div className="mt-1 text-2xl font-semibold tabular-nums">{pct(h.conferem, h.total)}</div>
      <div className="mt-2 flex h-2 overflow-hidden rounded-full bg-surface-2">
        {partes.map((p) => (
          <div key={p.r} style={{ flex: p.n, background: p.c }} title={`${p.r}: ${num(p.n)}`} />
        ))}
      </div>
      <div className="mt-1.5 text-[0.6875rem] text-muted">
        {partes
          .filter((p) => p.n)
          .map((p) => `${num(p.n)} ${p.r}`)
          .join(" · ") || "nada a conferir"}
      </div>
    </div>
  );
}

function Campo({ r, v, mono }: { r: string; v: React.ReactNode; mono?: boolean }) {
  if (v == null || v === "") return null;
  return (
    <div className="flex gap-2 text-xs">
      <span className="w-28 shrink-0 text-muted">{r}</span>
      <span className={mono ? "min-w-0 break-all font-mono" : "min-w-0"}>{v}</span>
    </div>
  );
}

function HashesBloco({ d }: { d: PainelCustodia }) {
  return (
    <div className="grid gap-3 md:grid-cols-3">
      <CartaoHash titulo="Itens (mídias das mensagens)" h={d.hashes.itens} />
      <CartaoHash titulo="Anexos" h={d.hashes.anexos} />
      <CartaoHash titulo="Fotos de perfil" h={d.hashes.fotos} />
    </div>
  );
}

function Divergentes({ d }: { d: PainelCustodia }) {
  return (
    <Bloco titulo="Arquivos com hash divergente" sub="A cópia no caso não confere com o hash registrado na extração">
      {d.divergentes.map((x) => (
        <Link
          key={x.tipo + x.item_id + x.nome}
          to={`/explorar?audio=${x.item_id}`}
          className="flex gap-3 rounded-lg px-2 py-1 text-sm text-danger hover:bg-surface-2"
        >
          <span className="w-14 text-xs">{x.tipo}</span>
          <span className="flex-1 truncate">{x.nome}</span>
          <span className="font-mono text-[0.6875rem]">{x.sha256?.slice(0, 16)}…</span>
        </Link>
      ))}
    </Bloco>
  );
}

function Fontes({ d }: { d: PainelCustodia }) {
  return (
    <Bloco titulo="Fontes e aparelhos" sub="Dados de cada extração importada no caso" todoCaso>
      <div className="grid gap-3 lg:grid-cols-2">
        {d.fontes.map((f) => (
          <div key={f.id} className="rounded-xl border border-border p-3">
            <div className="mb-2 flex items-center gap-2">
              {f.aparelho || f.modelo ? <Smartphone className="size-4 text-accent" /> : <HardDrive className="size-4 text-accent" />}
              <span className="font-medium">{f.rotulo || f.aparelho || f.arquivo}</span>
              <span className="chip">{TIPO_FONTE[f.tipo] ?? f.tipo}</span>
              <span className="ml-auto font-mono text-xs tabular-nums">{num(f.itens)} itens</span>
            </div>
            <div className="space-y-0.5">
              <Campo r="Aparelho" v={[f.fabricante, f.modelo, f.aparelho].filter(Boolean).join(" · ")} />
              <Campo r="IMEI" v={f.imei} mono />
              <Campo
                r="Extração"
                v={[f.extracao_tipo, f.extracao_inicio && `${dataHora(f.extracao_inicio)}${f.extracao_fim ? ` → ${dataHora(f.extracao_fim)}` : ""}`]
                  .filter(Boolean)
                  .join(" · ")}
              />
              <Campo
                r="Ferramenta"
                v={[f.ferramenta, f.ferramenta_versao, f.relatorio_versao && `relatório ${f.relatorio_versao}`].filter(Boolean).join(" ")}
              />
              <Campo r="Examinador" v={f.examinador} />
              <Campo r="Arquivo" v={`${f.arquivo}${f.tamanho ? ` (${tamanho(f.tamanho)})` : ""}`} />
              <Campo r="SHA-256" v={f.sha256} mono />
              <Campo
                r="Importado"
                v={`${dataHora(f.importado_em)}${f.importado_por ? ` por ${f.importado_por}` : ""}${f.atualizado_em ? ` · atualizado ${dataHora(f.atualizado_em)}` : ""}`}
              />
            </div>
          </div>
        ))}
      </div>
    </Bloco>
  );
}

function BackupDoIcloud({ b }: { b: NonNullable<PainelCustodia["zips"][number]["backup"]> }) {
  const casam = b.sem_ficha === 0 && b.ficha_sem_membro === 0 && b.nome_repetido === 0;
  return (
    <div className="mt-1 space-y-0.5 rounded-lg bg-surface-2 p-2 text-xs text-muted" data-testid="backup-icloud">
      <div className={casam ? "text-ok" : "text-danger"}>
        Backup do iCloud: {num(b.membros)} arquivos para {num(b.fichas)} fichas do manifesto
        {casam ? " (casam 100%)" : ` (${num(b.sem_ficha)} sem ficha, ${num(b.ficha_sem_membro)} fichas sem arquivo, ${num(b.nome_repetido)} nomes repetidos)`}
      </div>
      <div>
        {num(b.itens)} itens criados a partir do backup; {num(b.acrescentados)} itens do Drive ganharam a origem do backup. Caminho e data de cada arquivo vêm
        do manifesto (FileInfoList), que o backup guarda no último zip.
      </div>
      <div className="font-mono break-all">
        manifesto SHA-256 {b.manifesto_sha256 ?? "—"} · keyBag SHA-256 {b.keybag_sha256 ?? "—"}
      </div>
      {b.dispositivos.map((x) => (
        <div key={x.serie ?? x.nome}>
          Aparelho: {x.nome ?? "—"} · {x.modelo ?? "—"} · série {x.serie ?? "—"}
        </div>
      ))}
      {b.snapshots.map((x) => (
        <div key={x.id}>
          Snapshot {x.id}: {x.criado_em ? dataHora(x.criado_em) : "—"} · iOS {x.ios ?? "—"} · {num(x.arquivos)} arquivos
        </div>
      ))}
      <div>
        Inventário: {num(b.apps)} aplicativos (pelos nomes dos arquivos de preferências, a maioria do sistema) e {num(b.dominios)} domínios no keyBag. Nada de
        conteúdo de aplicativo foi lido.
      </div>
    </div>
  );
}

function ZipsDaApple({ d }: { d: PainelCustodia }) {
  const qc = useQueryClient();
  const reconferir = useMutation({
    mutationFn: (z: PainelCustodia["zips"][number]) =>
      api.post<Tarefa>("/tarefas", {
        operacao: "importar_apple",
        parametros: { pasta: z.pasta, alvos: z.alvo ? [z.alvo] : [], reconferir: true, itens: false },
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["tarefas"] }),
  });
  return (
    <Bloco
      titulo="Zips do retorno da Apple"
      sub="Os zips ficam onde estão; o caso os lê no lugar. Aqui só se confere se continuam lá com o mesmo tamanho"
      todoCaso
    >
      {d.zips.map((z) => {
        const ok = z.ausentes === 0 && z.tamanho_alterado === 0;
        return (
          <div key={z.fonte_id} className="space-y-1 rounded-xl border border-border p-3 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <ShieldCheck className={ok ? "size-4 text-ok" : "size-4 text-danger"} />
              <span className="font-medium">{z.rotulo ?? z.pasta}</span>
              <span className={ok ? "text-xs text-muted" : "text-xs text-danger"}>
                {num(z.presentes)} de {num(z.total)} zips presentes
                {z.ausentes > 0 && ` · ${num(z.ausentes)} ausentes`}
                {z.tamanho_alterado > 0 && ` · ${num(z.tamanho_alterado)} com tamanho diferente`}
              </span>
              <button
                className="btn ml-auto px-2 py-1 text-xs"
                disabled={reconferir.isPending}
                title="Recalcula o SHA-256 de todos os zips e compara com o cadastrado (pode levar de minutos a horas)"
                onClick={() => {
                  if (window.confirm("Recalcular o SHA-256 de todos os zips desta fonte? Pode levar muito tempo; a tarefa roda em segundo plano."))
                    reconferir.mutate(z);
                }}
              >
                Reconferir SHA-256
              </button>
            </div>
            <div className="text-xs text-muted">
              SHA-256 calculado pela última vez em {z.conferido_em ? dataHora(z.conferido_em) : "—"} · pasta <span className="font-mono">{z.pasta}</span>
            </div>
            {z.nao_importados.map((g) => (
              <div key={g.rotulo} className="text-xs text-muted">
                {g.rotulo}: não importado ({num(g.zips)} zips, {tamanho(g.tamanho)}), cadastrado e ainda sem SHA-256.
              </div>
            ))}
            {z.whatsapp_cifrados > 0 && (
              <div className="text-xs text-warn">
                WhatsApp: {num(z.whatsapp_cifrados)} arquivos cifrados (.enc), sem chave; {num(z.whatsapp_reconstruidas)} conversas reconstruídas só pelas
                mídias do backup (sem remetente, direção, texto nem data da mensagem).
              </div>
            )}
            {z.backup && <BackupDoIcloud b={z.backup} />}
            {z.problemas.map((p) => (
              <div key={p} className="truncate text-xs text-danger">
                {p}
              </div>
            ))}
          </div>
        );
      })}
      {reconferir.isSuccess && (
        <div className="text-xs text-muted">
          Tarefa criada: acompanhe em{" "}
          <Link className="underline" to="/tarefas">
            Tarefas
          </Link>
          .
        </div>
      )}
      {reconferir.isError && <div className="text-xs text-danger">{(reconferir.error as Error).message}</div>}
    </Bloco>
  );
}

function Relatorios({ d }: { d: PainelCustodia }) {
  return (
    <Bloco
      titulo="Relatórios gerados"
      sub="Pacotes com manifesto e SHA256SUMS"
      todoCaso
      acoes={
        <Link to="/sintese" className="btn px-2 py-1 text-xs">
          Síntese
        </Link>
      }
    >
      {d.relatorios.length === 0 && <Nada texto="Nenhum relatório gerado ainda." />}
      {d.relatorios.map((r) => (
        <div key={r.nome} className="flex flex-wrap items-center gap-x-3 gap-y-0.5 rounded-lg px-2 py-1.5 text-sm">
          <ShieldCheck className="size-4 text-ok" />
          <span className="font-medium">{dataHora(r.gerado_em)}</span>
          <span className="text-xs text-muted">{r.gerado_por}</span>
          <span className="text-xs text-muted">{num(r.copias ?? 0)} arquivos copiados</span>
          <span className="ml-auto font-mono text-[0.6875rem] text-faint" title="SHA-256 do manifesto">
            {r.manifesto_sha256?.slice(0, 16)}…
          </span>
        </div>
      ))}
    </Bloco>
  );
}

function Auditoria({ d }: { d: PainelCustodia }) {
  return (
    <Bloco
      titulo="Auditoria: ações mais recentes"
      sub="Visível só para administradores"
      todoCaso
      acoes={
        <Link to="/admin" className="btn px-2 py-1 text-xs">
          Auditoria completa
        </Link>
      }
    >
      <div className="max-h-[360px] overflow-y-auto">
        <table className="w-full text-xs">
          <tbody>
            {(d.auditoria ?? []).map((a, i) => (
              <tr key={i} className="border-t border-border first:border-0">
                <td className="py-1 pr-2 tabular-nums text-muted">{dataHora(a.ts)}</td>
                <td className="py-1 pr-2">{a.usuario}</td>
                <td className="py-1 pr-2 font-medium">{a.acao}</td>
                <td className="max-w-[240px] truncate py-1 text-muted" title={a.alvo ?? undefined}>
                  {a.alvo}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Bloco>
  );
}

function Acoes({ d }: { d: PainelCustodia }) {
  return (
    <Bloco titulo="Ações mais frequentes" todoCaso>
      {d.acoes?.map((a) => (
        <div key={a.acao} className="flex justify-between px-2 py-1 text-sm">
          <span>{a.acao}</span>
          <span className="font-mono text-xs tabular-nums">{num(a.n)}</span>
        </div>
      ))}
    </Bloco>
  );
}

function ZipsEntregues({ z }: { z: PainelCustodia["google"][number]["zips"] }) {
  const resto = [
    z.divergentes ? `${num(z.divergentes)} divergentes` : "",
    z.pendentes ? `${num(z.pendentes)} ainda sem SHA-512` : "",
    z.sem_hash_pdf ? `${num(z.sem_hash_pdf)} que o PDF não traz` : "",
  ].filter(Boolean);
  return (
    <div className="space-y-0.5 text-xs text-muted">
      <div className={z.ausentes || z.tamanho_alterado ? "text-danger" : undefined}>
        {num(z.presentes)} de {num(z.total)} zips entregues presentes
        {z.ausentes ? ` · ${num(z.ausentes)} ausentes` : ""}
        {z.tamanho_alterado ? ` · ${num(z.tamanho_alterado)} com tamanho diferente` : ""}
      </div>
      <div>
        {num(z.iguais_pdf)} de {num(z.internos)} zips internos iguais ao PDF do Google
        {resto.length ? ` · ${resto.join(" · ")}` : ""}
      </div>
      {z.pdf && (
        <div className="break-all">
          PDF {z.pdf.nome} ({num(z.pdf.hashes)} hashes) · SHA-256 <span className="font-mono">{z.pdf.sha256}</span>
        </div>
      )}
      <div>Última importação que conferiu zips: {z.conferido_em ? dataHora(z.conferido_em) : "—"}</div>
      {z.nao_importados.map((g) => (
        <div key={g.rotulo}>
          {g.rotulo}: não importado ({num(g.zips)} zips, {tamanho(g.tamanho)})
        </div>
      ))}
    </div>
  );
}

function RetornoDoGoogle({ d }: { d: PainelCustodia }) {
  return (
    <Bloco titulo="Retorno do Google" sub="Zips conferidos com o PDF do Google e leitura dos dados cadastrais" todoCaso>
      {d.google.map((g) => {
        const problemas = [
          ...g.zips.problemas,
          ...g.divergentes.map((n) => `${n}: SHA-512 diferente do PDF`),
          ...g.recusados,
          ...g.emails_recusados,
          ...g.outros_recusados,
          ...(g.backup?.md5_diferente ? [`Backup: ${num(g.backup.md5_diferente)} mídias não conferem com o MD5 do Google (não importadas)`] : []),
          ...g.mboxes.flatMap((m) => m.avisos.map((a) => `${m.nome}: ${a}`)),
          ...g.mboxes.filter((m) => m.alterados).map((m) => `${m.nome}: ${num(m.alterados)} e-mails com conteúdo diferente entre as partes`),
        ];
        return (
          <div key={g.fonte_id} className="space-y-1 rounded-xl border border-border p-3 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <ShieldCheck className={problemas.length ? "size-4 text-danger" : "size-4 text-ok"} />
              <span className="font-medium break-all">{g.rotulo ?? `Fonte #${g.fonte_id}`}</span>
              <span className="text-xs text-muted">
                {g.lidos_em ? `dados cadastrais lidos em ${dataHora(g.lidos_em)} · ${num(g.acessos)} acessos` : "dados cadastrais ainda não lidos"}
              </span>
            </div>
            <ZipsEntregues z={g.zips} />
            {!!g.acoes_email && <div className="text-xs text-muted">{num(g.acoes_email)} ações no Gmail com IP</div>}
            {g.drive && (
              <div className="text-xs text-muted">
                Drive: {num(g.zips_drive)} zips lidos · {num(g.drive.arquivos)} arquivos · {num(g.acoes_drive)} ações com IP ·{" "}
                {num(g.drive.miniaturas_ignoradas)} miniaturas ignoradas
                {g.drive.repetidos ? ` · ${num(g.drive.repetidos)} repetidos conferidos` : ""}
              </div>
            )}
            {g.backup && (
              <div className="text-xs text-muted">
                Backups: {num(g.zips_backup)} zips lidos · {num(g.backup.md5_conferidos)} mídias conferidas pelo MD5 · {num(g.backup.repetidos)} repetidas sem
                item · {num(Object.values(g.backup.cifrados).reduce((a, b) => a + b, 0))} arquivos cifrados só contados
              </div>
            )}
            {g.atividade && (
              <div className="text-xs text-muted">
                Minha Atividade: {num(g.zips_atividade)} zips lidos · {num(g.atividade.itens)} atividades · {num(g.atividade.avisos)} avisos só contados ·{" "}
                {num(g.atividade.apagadas)} atividades apagadas
                {g.atividade.massa.length ? ` · ${num(g.atividade.massa.length)} dia(s) de exclusão em massa` : ""}
              </div>
            )}
            {g.fotos && (
              <div className="text-xs text-muted">
                Google Fotos: {num(g.zips_fotos)} zips lidos · {num(g.fotos.midias)} mídias · {num(g.fotos.excluidas)} excluídas com arquivo ·{" "}
                {num(g.fotos.exclusoes.registros)} registros de exclusão
                {g.fotos.exclusoes.massa.length ? ` · ${num(g.fotos.exclusoes.massa.length)} dia(s) de exclusão em massa` : ""}
                {g.fotos.incompleto ? " · partes faltando" : ""} · o recorte é pela data de envio
                {g.fotos.cadastro.fotos != null ? ` · o cadastro da conta informa ${num(g.fotos.cadastro.fotos)} fotos` : ""}
                {g.fotos.cadastro.videos != null ? ` e ${num(g.fotos.cadastro.videos)} vídeos` : ""}
              </div>
            )}
            {g.sem_informacao && <div className="text-xs text-warn">Gmail sem MessageInformation no retorno.</div>}
            {!!g.mboxes.length && (
              <details className="text-xs">
                <summary className="cursor-pointer text-muted">{num(g.mboxes.length)} mbox do Gmail (hashes)</summary>
                {g.mboxes.map((m) => (
                  <div key={m.nome} className="mt-1 break-all">
                    <div>
                      {m.nome} · {num(m.emails)} e-mails{m.repetidos ? ` · ${num(m.repetidos)} repetidos conferidos` : ""}
                    </div>
                    <div className="font-mono text-faint">SHA-256 {m.sha256 ?? "—"}</div>
                    <div className="font-mono text-faint">SHA-512 {m.sha512 ?? "—"}</div>
                  </div>
                ))}
              </details>
            )}
            {problemas.map((p) => (
              <div key={p} className="text-xs break-all text-danger">
                {p}
              </div>
            ))}
          </div>
        );
      })}
    </Bloco>
  );
}

const NO_DISCO = { ausente: "ausente do disco", tamanho_diferente: "tamanho diferente do gravado" } as const;

/** Retorno de dados cadastrais do Google: por ofício, a carta, o anexo e o zip externo (SHA-256) e a conferência dos internos. */
function OficiosDoGoogle({ d }: { d: PainelCustodia }) {
  return (
    <Bloco titulo="Retorno de dados cadastrais do Google" sub="Por ofício: carta, anexo e zip externo, e os zips internos conferidos com a carta" todoCaso>
      {d.retornos_google.map((o) => {
        const problemas = [
          ...o.externos.filter((e) => e.no_disco !== "presente").map((e) => `${e.nome}: ${NO_DISCO[e.no_disco as keyof typeof NO_DISCO]}`),
          ...o.divergentes.map((n) => `${n}: SHA-512 diferente da carta`),
          ...(o.carta ? [] : ["sem a carta do Google: nada foi conferido"]),
          ...(o.pendentes ? [`${num(o.pendentes)} zips internos ainda sem SHA-512 (importação interrompida)`] : []),
        ];
        return (
          <div key={o.id} className="space-y-1 rounded-xl border border-border p-3 text-sm" data-testid="custodia-oficio">
            <div className="flex flex-wrap items-center gap-2">
              <ShieldCheck className={problemas.length ? "size-4 text-danger" : "size-4 text-ok"} />
              <span className="font-medium break-all">{o.rotulo}</span>
              <span className="text-xs text-muted">
                ref. {o.ref_interna}
                {o.data_carta ? ` · carta de ${o.data_carta.split("-").reverse().join("/")}` : ""}
              </span>
            </div>
            <div className="text-xs">
              {num(o.iguais)} de {num(o.internos)} zips internos iguais à carta (SHA-512)
              {o.hashes_carta != null ? ` · ${num(o.hashes_carta)} hashes na carta` : ""}
              {o.sem_hash_carta ? ` · ${num(o.sem_hash_carta)} fora da carta` : ""}
            </div>
            {o.carta && (
              <div className="text-xs break-all">
                {comRotulo("Carta", o.carta.nome)} · SHA-256 <span className="font-mono">{o.carta.sha256 ?? "—"}</span>
              </div>
            )}
            {o.anexo && (
              <div className="text-xs break-all">
                {comRotulo("Anexo", o.anexo.nome)} · SHA-256 <span className="font-mono">{o.anexo.sha256 ?? "—"}</span>
              </div>
            )}
            {o.externos.map((e) => (
              <div key={e.nome} className="text-xs break-all">
                Zip {e.nome} · SHA-256 <span className="font-mono">{e.sha256 ?? "—"}</span>
              </div>
            ))}
            {problemas.map((p) => (
              <div key={p} className="text-xs break-all text-danger">
                {p}
              </div>
            ))}
          </div>
        );
      })}
    </Bloco>
  );
}

export const BLOCOS_CUSTODIA = blocos<PainelCustodia>("custodia", [
  { id: "custodia-hashes", rotulo: "Conferência de hashes", largura: 6, el: HashesBloco },
  { id: "custodia-divergentes", rotulo: "Arquivos com hash divergente", largura: 6, mostrar: (d) => d.divergentes.length > 0, el: Divergentes },
  { id: "custodia-fontes", rotulo: "Fontes e aparelhos", largura: 6, el: Fontes },
  { id: "custodia-zips", rotulo: "Zips do retorno da Apple", largura: 6, mostrar: (d) => d.zips.length > 0, el: ZipsDaApple },
  { id: "custodia-google", rotulo: "Retorno do Google", largura: 6, mostrar: (d) => d.google.length > 0, el: RetornoDoGoogle },
  {
    id: "custodia-oficios-google",
    rotulo: "Retorno de dados cadastrais do Google",
    largura: 6,
    mostrar: (d) => d.retornos_google.length > 0,
    el: OficiosDoGoogle,
  },
  { id: "custodia-relatorios", rotulo: "Relatórios gerados", largura: 6, el: Relatorios },
  { id: "custodia-auditoria", rotulo: "Auditoria: ações mais recentes (só administradores)", largura: 4, mostrar: (d) => !!d.auditoria, el: Auditoria },
  { id: "custodia-acoes", rotulo: "Ações mais frequentes (só administradores)", largura: 2, mostrar: (d) => !!d.auditoria, el: Acoes },
]);
