import { invalidarTudo } from "@/lib/invalidar";
import { AdminParticipante } from "@/components/AdminAcoes";
import { useModoAdmin } from "@/components/ModoAdmin";
import clsx from "clsx";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BookUser, Check, ClipboardCopy, FileUp, UserCheck, Info, MessagesSquare, Pencil, Search, Smartphone, X } from "lucide-react";
import { useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import type { Participante } from "@/api/types";
import { Cabecalho } from "@/components/Layout";
import { DetalhePix, EscolherTitular, ImportarPix, PixCelula, UsarPix, elegiveisUsarPix, useDesfazerTitular } from "@/components/Pix";
import { Carregando, Segmentado, useToast } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { data, horas, num, ORIGEM_NOME, semAcento } from "@/lib/format";
import { UsarNomes } from "@/components/NomesFonte";
import { Avatar } from "@/components/FotoPerfil";

const PAPEL = {
  dono: { rotulo: "Dono de backup", cor: "var(--warn)", desc: "Número dono de uma das contas apreendidas" },
  comum: { rotulo: "Em comum", cor: "var(--accent-2)", desc: "Conversa com duas ou mais contas" },
  contato: { rotulo: "Contato", cor: "var(--accent)", desc: "Conversa com uma conta" },
};

function EditarRotulo({ p }: { p: Participante }) {
  const [ed, setEd] = useState(false);
  const [v, setV] = useState(p.rotulo ?? "");
  const qc = useQueryClient();
  const toast = useToast();
  const m = useMutation({
    mutationFn: (rotulo: string | null) => api.patch(`/participantes/${p.numero}`, { rotulo }),
    onSuccess: () => {
      invalidarTudo(qc);
      setEd(false);
      toast("Rótulo salvo.");
    },
  });
  const nomePix = p.pix?.escolhido ? p.pix.escolhido.nome : p.pix?.nome;
  const nomeFonte = p.nome_fonte && p.nome_fonte !== p.rotulo && p.nome_fonte !== nomePix ? p.nome_fonte : null;
  if (!ed)
    return (
      <div className="flex flex-col items-start gap-0.5">
        <button className="group flex items-center gap-1.5 text-left" onClick={() => setEd(true)}>
          <span className={clsx("font-medium", !p.rotulo && "text-faint italic")}>{p.rotulo || "sem rótulo"}</span>
          <Pencil className="size-3 text-faint opacity-0 group-hover:opacity-100" />
        </button>
        {nomePix && nomePix !== p.rotulo && (
          <button
            className="text-[0.6875rem] text-accent hover:underline disabled:opacity-50"
            disabled={m.isPending}
            title={`Rotular este número como “${nomePix}” (titular atual da chave PIX)`}
            onClick={() => m.mutate(nomePix)}
          >
            usar nome do PIX
          </button>
        )}
        {nomeFonte && (
          <button
            className="text-left text-[0.6875rem] text-muted hover:text-accent hover:underline disabled:opacity-50"
            disabled={m.isPending}
            title={`Nome segundo ${ORIGEM_NOME[p.nome_origem ?? ""] ?? "a fonte"}${p.nome_alternativas.length ? ` · também: ${p.nome_alternativas.map((a) => a.nome).join(", ")}` : ""}. Clique para usar como rótulo.`}
            onClick={() => m.mutate(nomeFonte)}
          >
            {ORIGEM_NOME[p.nome_origem ?? ""] ?? "fonte"}: “{nomeFonte}”
          </button>
        )}
      </div>
    );
  return (
    <div className="flex items-center gap-1">
      <input
        className="input w-44 py-1 text-sm"
        value={v}
        autoFocus
        onChange={(e) => setV(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter") m.mutate(v.trim() || null);
          if (e.key === "Escape") setEd(false);
        }}
      />
      <button className="btn btn-ghost p-1" onClick={() => m.mutate(v.trim() || null)}>
        <Check className="size-4 text-ok" />
      </button>
      <button className="btn btn-ghost p-1" onClick={() => setEd(false)}>
        <X className="size-4" />
      </button>
    </div>
  );
}

/** Números da lista filtrada no formato +DDI…, separados por ";" — um clique no campo copia tudo. */
function CopiarNumeros({ numeros, onFechar }: { numeros: string[]; onFechar: () => void }) {
  const ref = useRef<HTMLTextAreaElement>(null);
  const toast = useToast();
  const texto = numeros.map((n) => `+${n}`).join(";");
  const copiar = async () => {
    const el = ref.current;
    if (!el) return;
    el.select();
    let ok = false;
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(texto);
        ok = true;
      } else ok = document.execCommand("copy"); // http sem TLS (ex.: acesso por Tailscale)
    } catch {
      ok = false;
    }
    toast(ok ? `${num(numeros.length)} números copiados.` : "Não foi possível copiar — o texto está selecionado, use Ctrl+C.", ok ? undefined : "erro");
  };
  return (
    <div className="card fade-in mb-5 p-4">
      <div className="mb-2 flex items-center justify-between gap-3">
        <div className="text-sm">
          <span className="font-medium">{num(numeros.length)} números</span>
          <span className="text-muted"> da lista filtrada · clique no campo para copiar</span>
        </div>
        <button className="btn btn-ghost p-1" onClick={onFechar} title="Fechar">
          <X className="size-4" />
        </button>
      </div>
      <textarea ref={ref} readOnly rows={3} value={texto} onClick={copiar} className="input w-full cursor-pointer resize-y font-mono text-xs" />
    </div>
  );
}

export default function Participantes() {
  const { data: ps, isLoading } = useQuery({ queryKey: ["participantes"], queryFn: () => api.get<Participante[]>("/participantes") });
  const { podeEditar } = useAuth();
  const modo = useModoAdmin();
  const [papel, setPapel] = useState<"todos" | keyof typeof PAPEL>("todos");
  const [busca, setBusca] = useState("");
  const [copiar, setCopiar] = useState(false);
  const [importar, setImportar] = useState(false);
  const [detalhePix, setDetalhePix] = useState<Participante | null>(null);
  const [escolher, setEscolher] = useState<{ p: Participante; cpf?: string } | null>(null);
  const desfazer = useDesfazerTitular();
  const [usarPix, setUsarPix] = useState(false);
  const nUsarPix = useMemo(() => elegiveisUsarPix(ps ?? []).length, [ps]);
  const [usarNomes, setUsarNomes] = useState(false);
  const nUsarNomes = useMemo(() => (ps ?? []).filter((p) => p.nome_fonte && p.nome_fonte !== p.rotulo).length, [ps]);

  const lista = useMemo(() => {
    const t = semAcento(busca);
    return (ps ?? []).filter(
      (p) =>
        (papel === "todos" || p.papel === papel) &&
        (!t ||
          semAcento(
            `${p.numero} ${p.telefone} ${p.rotulo ?? ""} ${p.nome_fonte ?? ""} ${p.uf ?? ""} ${p.pix?.nome ?? ""} ${p.pix?.nome_fantasia ?? ""} ${p.pix?.cpf_cnpj ?? ""} ${p.pix?.escolhido?.nome ?? ""} ${p.pix?.escolhido?.cpf_cnpj ?? ""}`,
          ).includes(t)),
    );
  }, [ps, papel, busca]);

  const numeros = useMemo(() => [...new Set(lista.map((p) => p.numero))], [lista]);
  const cont = (k: keyof typeof PAPEL) => ps?.filter((p) => p.papel === k).length ?? 0;
  const donos = ps?.filter((p) => p.papel === "dono") ?? [];

  return (
    <div className="flex h-full flex-col">
      <Cabecalho
        titulo="Participantes"
        sub="Pessoas identificadas pelo caminho dos arquivos (conta do backup × conversa). Menções no conteúdo virão na análise por LLM."
      >
        <div className="relative">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-faint" />
          <input
            className="input w-64 pl-9"
            placeholder="Número, rótulo, nome, UF, nome/CPF do PIX…"
            value={busca}
            onChange={(e) => setBusca(e.target.value)}
          />
        </div>
        <Segmentado
          valor={papel}
          onChange={setPapel}
          opcoes={[
            { valor: "todos", rotulo: `Todos ${ps ? `(${ps.length})` : ""}` },
            { valor: "dono", rotulo: `Donos (${cont("dono")})` },
            { valor: "comum", rotulo: `Em comum (${cont("comum")})` },
            { valor: "contato", rotulo: `Contatos (${cont("contato")})` },
          ]}
        />
        <button
          className="btn btn-ghost"
          onClick={() => setCopiar((v) => !v)}
          disabled={!numeros.length}
          title="Números da lista filtrada, no formato +DDI, separados por ponto e vírgula"
        >
          <ClipboardCopy className="size-4" /> Copiar números
        </button>
        {podeEditar && (
          <button
            className="btn btn-ghost"
            onClick={() => setImportar((v) => !v)}
            title="Importar o CSV de uma consulta de chaves PIX (complementa as anteriores)"
          >
            <FileUp className="size-4" /> Importar PIX
          </button>
        )}
        {podeEditar && nUsarNomes > 0 && (
          <button
            className="btn btn-ghost"
            onClick={() => setUsarNomes(true)}
            title="Rótulo = nome da agenda/contatos do aparelho (UFDR), nos números que você escolher"
          >
            <BookUser className="size-4" /> Usar nomes do aparelho ({nUsarNomes})
          </button>
        )}
        {podeEditar && nUsarPix > 0 && (
          <button
            className="btn btn-ghost"
            onClick={() => setUsarPix(true)}
            title="Rótulo = nome do titular e titular confirmado, nos números sem advertência (escolha quais)"
          >
            <UserCheck className="size-4" /> Usar PIX ({nUsarPix})
          </button>
        )}
      </Cabecalho>
      <div className="min-h-0 flex-1 overflow-y-auto p-6">
        {isLoading ? (
          <Carregando />
        ) : (
          <>
            {copiar && <CopiarNumeros numeros={numeros} onFechar={() => setCopiar(false)} />}
            {importar && <ImportarPix onFechar={() => setImportar(false)} />}
            {usarPix && <UsarPix ps={ps ?? []} onFechar={() => setUsarPix(false)} />}
            {usarNomes && <UsarNomes ps={ps ?? []} onFechar={() => setUsarNomes(false)} />}
            {detalhePix && <DetalhePix p={detalhePix} onFechar={() => setDetalhePix(null)} onEscolher={(cpf) => setEscolher({ p: detalhePix, cpf })} />}
            {escolher && (
              <EscolherTitular key={`${escolher.p.numero}-${escolher.cpf ?? ""}`} p={escolher.p} cpfInicial={escolher.cpf} onFechar={() => setEscolher(null)} />
            )}
            {papel === "todos" && !busca && (
              <div className="mb-5 grid gap-3 md:grid-cols-2">
                {donos.map((d) => (
                  <div key={d.numero} className="card fade-in p-4" style={{ borderColor: "color-mix(in srgb, var(--warn) 35%, var(--border))" }}>
                    <div className="k-quebra flex items-start gap-3">
                      <div className="grid size-10 place-items-center rounded-xl bg-warn/10 text-warn">
                        <Smartphone className="size-5" />
                      </div>
                      <div className="min-w-0 flex-1">
                        <div className="label">Dono de backup</div>
                        <div className="text-lg font-semibold">{d.telefone}</div>
                        <div className="text-sm">{podeEditar ? <EditarRotulo p={d} /> : d.rotulo}</div>
                        {d.email && <div className="mt-1 font-mono text-xs text-muted">{d.email}</div>}
                      </div>
                      <div className="text-right text-xs text-muted">
                        <div>aparece em {d.contas_em_contato.length ? `conversas da conta ${d.contas_em_contato.join(", ")}` : "nenhuma outra conta"}</div>
                        <div className="mt-1 font-mono text-text">{num(d.n)} áudios</div>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
            <div className="card overflow-hidden">
              <table className="w-full text-sm">
                <thead className="bg-surface-2/60 text-left">
                  <tr className="[&>th]:px-4 [&>th]:py-2.5 [&>th]:label">
                    <th>Papel</th>
                    <th>Telefone</th>
                    <th>Rótulo</th>
                    <th>PIX</th>
                    <th>UF</th>
                    <th className="text-right">Áudios</th>
                    <th className="text-right">Tempo</th>
                    <th>Período</th>
                    <th>Conversas</th>
                    {modo.ativo && <th />}
                  </tr>
                </thead>
                <tbody>
                  {lista.map((p) => (
                    <tr key={p.numero} className="border-t border-border/60 hover:bg-surface-2/40 [&>td]:px-4 [&>td]:py-2.5">
                      <td>
                        <span
                          className="chip"
                          style={{ color: PAPEL[p.papel].cor, borderColor: `color-mix(in srgb, ${PAPEL[p.papel].cor} 40%, transparent)` }}
                          title={PAPEL[p.papel].desc}
                        >
                          {PAPEL[p.papel].rotulo}
                        </span>
                      </td>
                      <td className="font-mono text-xs">
                        <span className="flex items-center gap-2">
                          <Avatar chaves={[p.numero]} nome={p.rotulo || p.nome_fonte || p.telefone} className="size-7 text-[0.625rem]" />
                          {p.telefone}
                        </span>
                      </td>
                      <td>{podeEditar ? <EditarRotulo p={p} /> : p.rotulo}</td>
                      <td className="max-w-64">
                        <PixCelula
                          pix={p.pix}
                          onAbrir={() => setDetalhePix(p)}
                          onEscolher={() => setEscolher({ p })}
                          onDesfazer={() =>
                            confirm(`Desfazer a escolha do titular de ${p.telefone}? Pessoas volta ao estado anterior.`) && desfazer.mutate(p.numero)
                          }
                        />
                      </td>
                      <td className="text-muted">{p.uf ?? "—"}</td>
                      <td className="text-right font-mono tabular-nums">{num(p.n)}</td>
                      <td className="text-right text-muted">{horas(p.seg)}</td>
                      <td className="text-xs text-muted">
                        {data(p.inicio)} – {data(p.fim)}
                      </td>
                      <td>
                        <div className="flex flex-wrap gap-1">
                          {p.conversas
                            .filter((c) => c.tipo !== "proprio")
                            .map((c) => (
                              <Link key={c.conversa_id} to={`/conversas/${c.conversa_id}`} className="chip hover:border-accent hover:text-accent">
                                <MessagesSquare className="size-3" /> conta …{c.conta.slice(-4)} · {num(c.n)}
                              </Link>
                            ))}
                        </div>
                      </td>
                      {modo.ativo && (
                        <td>
                          <AdminParticipante numero={p.numero} telefone={p.telefone} n={p.n} conversas={p.conversas.length} />
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="mt-3 flex items-start gap-2 text-xs text-faint">
              <Info className="mt-0.5 size-3.5 shrink-0" />
              Conversas com identificador oculto (LID) e grupos não revelam telefone e aparecem na tela Conversas e na Rede. Rótulos são aplicados ao número em
              todas as contas.
            </div>
          </>
        )}
      </div>
    </div>
  );
}
