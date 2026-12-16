import clsx from "clsx";
import { useMutation } from "@tanstack/react-query";
import { ScanFace, Search, Upload, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { emPacote, fotoAoVivo, rostoAoVivo } from "@/lib/pacote";
import { api, urlBuscaRosto, urlRosto, urlRostoEnviado } from "@/api/client";
import { BotaoColarImagem, useColarImagem } from "@/components/ColarImagem";
import { FAIXA, type Faixa, type GrupoOpcao, Miniatura, msgErro, type Rosto, RostoModal, sim2, useInvalidarRostos } from "@/components/Rostos";
import { useToast } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { usePC } from "@/lib/celular";
import { dataHora, num } from "@/lib/format";
import { Aviso, type BuscaDetalhe, type FotoEnviada, nomeGrupo } from "./comum";

// ─── Resultado de uma busca ──────────────────────────────────────────────────

export function Resultado({ b, grupos }: { b: BuscaDetalhe; grupos: GrupoOpcao[] }) {
  const { podeEditar: editar } = useAuth();
  const podeEditar = editar || rostoAoVivo(); // no pacote a busca é só leitura, mas roda no servidor local
  const toast = useToast();
  const invalidar = useInvalidarRostos();
  const pc = usePC();
  const [aberto, setAberto] = useState<Rosto | null>(null);
  const [sel, setSel] = useState<Set<number>>(new Set());
  const [destino, setDestino] = useState<string>(b.origem === "grupo" && b.grupo_id ? String(b.grupo_id) : "");
  const por = (f: Faixa) => b.resultados.filter((x) => x.faixa === f && !x.apagado);
  const porNoGrupo = useMutation({
    mutationFn: async () => {
      for (const id of sel) await api.post(`/rostos/${id}/grupo`, { grupo_id: Number(destino) });
    },
    onSuccess: () => {
      invalidar();
      toast(`${num(sel.size)} rostos postos no grupo (ficam nele nos próximos agrupamentos)`);
      setSel(new Set());
    },
    onError: (e) => toast(msgErro(e), "erro"),
  });
  const alternar = (id: number) =>
    setSel((s) => {
      const n = new Set(s);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });
  const alvo = b.origem === "foto" ? (b.nome_arquivo ?? "foto enviada") : b.descricao;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start gap-3">
        {b.origem === "foto" ? (
          <img src={urlBuscaRosto(b.id, "recorte")} alt="" className="size-20 rounded-lg object-cover" />
        ) : b.origem === "rosto" && b.rosto_id ? (
          <img src={urlRosto(b.rosto_id)} alt="" className="size-20 rounded-lg object-cover" />
        ) : null}
        <div className="min-w-0 flex-1 text-sm">
          <div className="font-semibold">
            Busca #{b.id} · {alvo}
          </div>
          <div className="text-xs text-muted">
            {dataHora(b.criado_em)} · {b.usuario ?? "—"}
            {b.motivo && <> · motivo: {b.motivo}</>}
            {b.sha256 && (
              <>
                {" "}
                ·{" "}
                <span className="font-mono" title="SHA-256 da foto enviada">
                  {b.sha256.slice(0, 16)}…
                </span>{" "}
                <a href={urlBuscaRosto(b.id, "foto")} target="_blank" rel="noreferrer" className="text-accent hover:underline">
                  ver foto
                </a>
              </>
            )}
          </div>
          <div className="mt-1 text-xs">
            {num(b.n_resultados)} resultados:{" "}
            {(["alta", "provavel", "fraca"] as Faixa[]).map((f) => (
              <span key={f} className={clsx("mr-2", FAIXA[f].cor)} title={FAIXA[f].titulo}>
                {FAIXA[f].rotulo} {num(b.por_faixa[f])}
              </span>
            ))}
          </div>
        </div>
        {b.n_resultados ? (
          <Link className="btn px-2 py-1 text-xs" to={`${pc ? "/analise" : "/explorar"}?rostos=${b.id}&ordem=similaridade&dir=desc`}>
            <ScanFace className="size-3.5" /> Abrir na Análise
          </Link>
        ) : null}
      </div>
      {podeEditar && sel.size > 0 && (
        <div className="flex flex-wrap items-center gap-2 rounded-lg border border-accent/40 bg-accent-soft/30 px-3 py-2 text-sm">
          {num(sel.size)} selecionados ·
          <select className="input max-w-64 py-1 text-xs" value={destino} onChange={(e) => setDestino(e.target.value)}>
            <option value="">Pôr no grupo…</option>
            {grupos.map((g) => (
              <option key={g.id} value={g.id}>
                {nomeGrupo(g as { rotulo: string; entidade?: string | null; estado?: string })}
              </option>
            ))}
          </select>
          <button className="btn btn-primary px-2 py-1 text-xs" disabled={!destino || porNoGrupo.isPending} onClick={() => porNoGrupo.mutate()}>
            Pôr
          </button>
          <button className="btn px-2 py-1 text-xs" onClick={() => setSel(new Set())}>
            Limpar
          </button>
        </div>
      )}
      {!b.n_resultados && <div className="text-sm text-muted">Nenhum rosto do caso passou da semelhança mínima.</div>}
      {(["alta", "provavel", "fraca"] as Faixa[]).map((f) =>
        por(f).length ? (
          <section key={f}>
            <div className={clsx("label mb-2", FAIXA[f].cor)} title={FAIXA[f].titulo}>
              Semelhança {FAIXA[f].rotulo} ({num(por(f).length)})
            </div>
            <div className="flex flex-wrap gap-2">
              {por(f).map((x) => {
                const r = x.rosto!;
                return (
                  <div key={x.rosto_id} className="relative">
                    <Miniatura
                      r={r}
                      selecionado={sel.has(r.id)}
                      onClick={() => setAberto({ ...r, origens: x.origens, similaridade: x.similaridade, faixa: x.faixa })}
                      rodape={
                        <>
                          <span className={FAIXA[f].cor}>{sim2(x.similaridade)}</span>
                          {(r.pessoa || r.grupo) && <span className="block truncate text-muted">{r.pessoa ?? r.grupo}</span>}
                        </>
                      }
                    />
                    {podeEditar && (
                      <input
                        type="checkbox"
                        className="absolute right-1 top-1 accent-[var(--accent)]"
                        checked={sel.has(r.id)}
                        onChange={() => alternar(r.id)}
                        title="Selecionar para pôr num grupo"
                      />
                    )}
                  </div>
                );
              })}
            </div>
          </section>
        ) : null,
      )}
      <Aviso texto={b.aviso} />
      {aberto && <RostoModal r={aberto} grupos={grupos} onClose={() => setAberto(null)} />}
    </div>
  );
}

// ─── Aba Busca ───────────────────────────────────────────────────────────────

const MINIMOS: { valor: string; rotulo: string }[] = [
  { valor: "0.35", rotulo: "fraca para cima (0,35)" },
  { valor: "0.45", rotulo: "provável para cima (0,45)" },
  { valor: "0.55", rotulo: "só alta (0,55)" },
];

export function Busca({ grupos, rosto, grupo, limpar }: { grupos: GrupoOpcao[]; rosto: number | null; grupo: number | null; limpar: () => void }) {
  const { podeEditar: editar } = useAuth();
  const podeEditar = editar || rostoAoVivo(); // no pacote a busca é só leitura, mas roda no servidor local
  const toast = useToast();
  const invalidar = useInvalidarRostos();
  const arquivo = useRef<HTMLInputElement>(null);
  const [foto, setFoto] = useState<FotoEnviada | null>(null);
  const [seq, setSeq] = useState<number | null>(null);
  const [minimo, setMinimo] = useState("0.35");
  const [tipos, setTipos] = useState<string[]>(["imagem", "video", "perfil"]);
  const [desde, setDesde] = useState("");
  const [ate, setAte] = useState("");
  const [motivo, setMotivo] = useState("");
  const [resultado, setResultado] = useState<BuscaDetalhe | null>(null);
  const [arrastando, setArrastando] = useState(false);
  const origem: "foto" | "rosto" | "grupo" | null = rosto != null ? "rosto" : grupo != null ? "grupo" : foto ? "foto" : null;

  useEffect(() => {
    setResultado(null);
    if (rosto != null || grupo != null) setFoto(null);
  }, [rosto, grupo]);

  const enviar = useMutation({
    mutationFn: (f: File) => api.enviar<FotoEnviada>("/rostos/busca/foto", f, { nome: f.name }),
    onSuccess: (r) => {
      limpar();
      setFoto(r);
      setSeq(r.rostos.length === 1 ? 1 : null);
      setResultado(null);
      if (!r.rostos.length) toast("Nenhum rosto encontrado nesta foto", "erro");
    },
    onError: (e) => toast(msgErro(e), "erro"),
  });
  const buscar = useMutation({
    mutationFn: () =>
      api.post<BuscaDetalhe>("/rostos/busca", {
        origem,
        sha256: foto?.sha256,
        nome: foto?.nome,
        seq,
        rosto_id: rosto,
        grupo_id: grupo,
        minimo: Number(minimo),
        tipos,
        desde: desde || null,
        ate: ate || null,
        motivo: motivo.trim() || null,
      }),
    onSuccess: (r) => {
      setResultado(r);
      invalidar();
    },
    onError: (e) => toast(msgErro(e), "erro"),
  });
  const escolher = (f: File | undefined) => f && enviar.mutate(f);
  // Colar também vale com um rosto ou grupo escolhido: a foto colada passa a ser o procurado.
  const usarColada = (f: File) => void (enviar.isPending || enviar.mutate(f));
  useColarImagem(!!podeEditar, usarColada, true);
  const pronto = origem === "foto" ? seq != null : origem != null;
  const grupoNome = grupos.find((g) => g.id === grupo);

  return (
    <div className="min-h-0 flex-1 overflow-y-auto">
      <div className="mx-auto max-w-5xl space-y-4 p-6">
        <Aviso texto="Busca só dentro do caso. É pista para orientar a análise, não perícia de comparação facial. Cada busca fica registrada (foto, quem buscou, motivo, parâmetros e resultado)." />
        {!podeEditar ? (
          <div className="text-sm text-muted">
            Seu acesso a este caso é só de leitura: a busca grava um registro no caso. Veja as buscas já feitas no histórico.
          </div>
        ) : (
          <div className="card space-y-4 p-4">
            <div>
              <div className="label mb-2">1. O rosto a procurar</div>
              {rosto != null || grupo != null || (emPacote() && !fotoAoVivo()) ? (
                <div className="flex items-center gap-3 text-sm">
                  {rosto != null && <img src={urlRosto(rosto)} alt="" className="size-16 rounded-lg object-cover" />}
                  <span>
                    {rosto == null && grupo == null
                      ? "Neste pacote a busca é entre os rostos dele: abra um grupo e use “Buscar mais desta pessoa”, ou um rosto e use “Buscar este rosto no caso”."
                      : rosto != null
                        ? `Rosto ${rosto} do pacote`
                        : `Grupo ${grupoNome ? nomeGrupo(grupoNome) : grupo} (rostos que ainda não estão nele)`}
                  </span>
                  {(!emPacote() || fotoAoVivo()) && (
                    <button className="btn px-2 py-0.5 text-xs" onClick={limpar}>
                      <X className="size-3.5" /> Trocar por uma foto
                    </button>
                  )}
                </div>
              ) : (
                <>
                  <div
                    className={clsx(
                      "flex cursor-pointer flex-col items-center justify-center gap-1 rounded-xl border-2 border-dashed px-4 py-6 text-sm text-muted transition",
                      arrastando ? "border-accent bg-accent-soft/30" : "border-border hover:border-accent",
                    )}
                    onClick={() => arquivo.current?.click()}
                    onDragOver={(e) => {
                      e.preventDefault();
                      setArrastando(true);
                    }}
                    onDragLeave={() => setArrastando(false)}
                    onDrop={(e) => {
                      e.preventDefault();
                      setArrastando(false);
                      escolher(e.dataTransfer.files[0]);
                    }}
                  >
                    <Upload className="size-5" />
                    {enviar.isPending ? "Procurando rostos na foto…" : "Arraste uma foto aqui, cole com Ctrl+V ou clique para escolher"}
                    <span className="text-xs text-faint">
                      {emPacote()
                        ? "A foto não é gravada; o começo do SHA-256 dela vai para o auditoria.log."
                        : "A foto fica guardada no caso com o SHA-256 (vai no pacote do caso)."}
                    </span>
                    <input ref={arquivo} type="file" accept="image/*" className="hidden" onChange={(e) => escolher(e.target.files?.[0])} />
                    <BotaoColarImagem usar={usarColada} desativado={enviar.isPending} />
                  </div>
                  {foto && foto.rostos.length > 0 && (
                    <div className="mt-3">
                      <div className="mb-1 text-xs text-muted">
                        {foto.rostos.length > 1 ? "A foto tem vários rostos: escolha qual procurar." : "Rosto encontrado na foto:"}{" "}
                        {!emPacote() && <span className="font-mono text-faint">{foto.sha256.slice(0, 16)}…</span>}
                      </div>
                      <div className="flex flex-wrap gap-2">
                        {foto.rostos.map((r) => (
                          <button
                            key={r.seq}
                            type="button"
                            onClick={() => setSeq(r.seq)}
                            className={clsx("overflow-hidden rounded-lg border", seq === r.seq ? "border-accent ring-2 ring-accent/40" : "border-border")}
                            title={`Qualidade ${r.qualidade}${r.motivos.length ? ` (${r.motivos.join(", ")})` : ""}`}
                          >
                            <img src={urlRostoEnviado(foto.sha256, r.seq)} alt="" className="size-20 object-cover" />
                            <div className="text-center text-[0.625rem] text-muted">{r.qualidade === "ruim" ? "ruim" : `${Math.round(r.lado_px)} px`}</div>
                          </button>
                        ))}
                      </div>
                    </div>
                  )}
                </>
              )}
            </div>
            <div className="grid gap-3 text-sm md:grid-cols-2">
              <label>
                <div className="label mb-1">2. Semelhança mínima</div>
                <select className="input w-full py-1" value={minimo} onChange={(e) => setMinimo(e.target.value)}>
                  {MINIMOS.map((m) => (
                    <option key={m.valor} value={m.valor}>
                      {m.rotulo}
                    </option>
                  ))}
                </select>
              </label>
              <div>
                <div className="label mb-1">Onde procurar</div>
                <div className="flex flex-wrap gap-3 py-1">
                  {[
                    ["imagem", "Imagens"],
                    ["video", "Vídeos"],
                    ["perfil", "Fotos de perfil"],
                  ].map(([v, r]) => (
                    <label key={v} className="flex items-center gap-1.5">
                      <input
                        type="checkbox"
                        className="accent-[var(--accent)]"
                        checked={tipos.includes(v)}
                        onChange={() => setTipos((t) => (t.includes(v) ? t.filter((x) => x !== v) : [...t, v]))}
                      />
                      {r}
                    </label>
                  ))}
                </div>
              </div>
              <label>
                <div className="label mb-1">De</div>
                <input type="date" className="input w-full py-1" value={desde} onChange={(e) => setDesde(e.target.value)} />
              </label>
              <label>
                <div className="label mb-1">Até</div>
                <input type="date" className="input w-full py-1" value={ate} onChange={(e) => setAte(e.target.value)} />
              </label>
              <label className="md:col-span-2">
                <div className="label mb-1">Motivo da busca (fica registrado)</div>
                <input
                  className="input w-full py-1"
                  maxLength={2000}
                  placeholder="ex.: identificar o homem da foto do ofício nº …"
                  value={motivo}
                  onChange={(e) => setMotivo(e.target.value)}
                />
              </label>
            </div>
            <div className="flex justify-end">
              <button className="btn btn-primary" disabled={!pronto || !tipos.length || buscar.isPending} onClick={() => buscar.mutate()}>
                <Search className="size-4" /> {buscar.isPending ? "Buscando…" : "Buscar no caso"}
              </button>
            </div>
          </div>
        )}
        {resultado && (
          <div className="card p-4">
            <Resultado b={resultado} grupos={grupos} />
          </div>
        )}
      </div>
    </div>
  );
}
