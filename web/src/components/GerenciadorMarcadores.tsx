import { useMutation, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Plus, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { api, getCasoAtual, qs } from "@/api/client";
import type { Marcador, MarcadorSalvo } from "@/api/types";
import { ImportarMarcas } from "@/components/ImportarMarcas";
import { useAplicarMarcadores } from "@/components/Marcadores";
import { Modal, useToast } from "@/components/ui";
import { rotuloTecla, teclaOcupada } from "@/lib/atalhos";
import { useAuth } from "@/lib/auth";
import { num } from "@/lib/format";
import { corTexto, TECLAS_MARCADOR, useMarcadores } from "@/lib/marcadores";
import { emPacote } from "@/lib/pacote";
import { usePreferencias } from "@/lib/preferencias";

type Rascunho = { nome: string; cor: string; comentario: string; tecla: string };
const VAZIO: Rascunho = { nome: "", cor: "", comentario: "", tecla: "" };
const deMarcador = (m: Marcador): Rascunho => ({ nome: m.nome, cor: m.cor, comentario: m.comentario ?? "", tecla: m.tecla ?? "" });

/** Gerenciador de marcadores (Ctrl+B na Análise, como no IPED): criar, renomear (os itens acompanham), cor,
 *  comentário, tecla e apagar; e pôr ou tirar os marcadores marcados nos itens selecionados ou no destacado. */
export function GerenciadorMarcadores({ selecionados, destacado, onClose }: { selecionados: number[]; destacado: number | null; onClose: () => void }) {
  const { podeEditar } = useAuth();
  const m = useMarcadores();
  const v = usePreferencias();
  const qc = useQueryClient();
  const toast = useToast();
  const { aplicar, pendente } = useAplicarMarcadores();

  // Conjunto em que Adicionar/Remover agem: os selecionados (se houver) ou o destacado.
  const [conjunto, setConjunto] = useState<"sel" | "dest">(selecionados.length ? "sel" : "dest");
  const alvo = conjunto === "sel" ? selecionados : destacado != null ? [destacado] : [];
  const [marcados, setMarcados] = useState<Set<string>>(new Set());
  const [editando, setEditando] = useState<string | null>(null); // nome; null = novo
  const [r, setR] = useState<Rascunho>(VAZIO);
  const [apagar, setApagar] = useState(false);
  const [importando, setImportando] = useState(false);
  const atual = editando != null ? m.porNome.get(editando) : undefined;
  useEffect(() => {
    if (editando != null && !atual) return; // recém-criado: a lista ainda não voltou, fica o que o servidor devolveu
    setR(atual ? deMarcador(atual) : VAZIO);
    setApagar(false);
    // Só ao trocar de marcador (a lista volta a cada gravação e não pode apagar o que está sendo digitado).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [editando]);

  const atualizar = () => {
    for (const k of ["marcadores", "audios", "audio", "meta", "conversa"]) qc.invalidateQueries({ queryKey: [k] });
  };
  const erro = (e: unknown) => toast(e instanceof Error ? e.message : "Erro", "erro");
  const salvar = useMutation({
    mutationFn: () => {
      const corpo = { nome: r.nome.trim(), cor: r.cor || undefined, comentario: r.comentario, tecla: r.tecla };
      return editando == null ? api.post<MarcadorSalvo>("/marcadores", corpo) : api.patch<MarcadorSalvo>(`/marcadores/${encodeURIComponent(editando)}`, corpo);
    },
    onSuccess: (s) => {
      atualizar();
      // Marcador novo já nasce nos itens selecionados (e escolhido nas caixas, para Adicionar/Remover).
      if (editando == null && selecionados.length) {
        aplicar(selecionados, [s.nome]);
        setMarcados((c) => new Set(c).add(s.nome));
      }
      setEditando(s.nome);
      setR(deMarcador(s));
      toast(s.tecla_de ? `Marcador salvo. A tecla ${s.tecla} era de “${s.tecla_de}” e passou para este.` : "Marcador salvo.");
    },
    onError: erro,
  });
  const remover = useMutation({
    mutationFn: (nome: string) => api.delete<{ n: number }>(`/marcadores/${encodeURIComponent(nome)}`),
    onSuccess: (res, nome) => {
      atualizar();
      setEditando(null);
      setMarcados((s) => {
        const n = new Set(s);
        n.delete(nome);
        return n;
      });
      toast(`Marcador “${nome}” apagado${res.n ? ` (saiu de ${num(res.n)} itens)` : ""}.`);
    },
    onError: erro,
  });

  const nomes = [...marcados].filter((n) => m.porNome.has(n));
  const mudou = !atual || JSON.stringify(deMarcador(atual)) !== JSON.stringify(r);
  const corVista = r.cor || (atual?.cor ?? "#B4B4F0");

  return (
    <Modal titulo="Marcadores" onClose={onClose} largura="max-w-3xl">
      {importando && <ImportarMarcas onClose={() => setImportando(false)} />}
      <div className="mb-3 flex flex-wrap items-center gap-3 text-sm">
        <span className="text-muted">Adicionar e Remover valem para:</span>
        <label className={clsx("flex items-center gap-1.5", !selecionados.length && "opacity-50")}>
          <input type="radio" checked={conjunto === "sel"} disabled={!selecionados.length} onChange={() => setConjunto("sel")} />
          Itens selecionados ({num(selecionados.length)})
        </label>
        <label className={clsx("flex items-center gap-1.5", destacado == null && "opacity-50")}>
          <input type="radio" checked={conjunto === "dest"} disabled={destacado == null} onChange={() => setConjunto("dest")} />
          Item destacado{destacado != null ? ` (#${destacado})` : ""}
        </label>
      </div>
      <div className="grid gap-4 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div className="flex min-h-0 flex-col">
          <ul className="max-h-80 min-h-40 overflow-y-auto rounded-lg border border-border">
            {m.lista.length === 0 && <li className="px-3 py-3 text-xs text-faint">Nenhum marcador neste caso. Crie o primeiro ao lado.</li>}
            {m.lista.map((x) => (
              <li key={x.nome} className={clsx("flex items-center gap-2 px-2 py-1 text-sm", editando === x.nome && "bg-accent-soft")}>
                <input
                  type="checkbox"
                  checked={marcados.has(x.nome)}
                  aria-label={`Escolher ${x.nome} para Adicionar/Remover`}
                  onChange={() =>
                    setMarcados((s) => {
                      const n = new Set(s);
                      if (n.has(x.nome)) n.delete(x.nome);
                      else n.add(x.nome);
                      return n;
                    })
                  }
                />
                <button
                  type="button"
                  className="flex min-w-0 flex-1 items-center gap-2 text-left"
                  onClick={() => setEditando(x.nome)}
                  title={x.comentario ?? undefined}
                >
                  <span className="size-3 shrink-0 rounded-[4px]" style={{ background: x.cor }} />
                  <span className="min-w-0 flex-1 truncate">{x.nome}</span>
                  <span className="text-xs tabular-nums text-faint">({num(x.n)})</span>
                  {x.tecla && <kbd className="rounded border border-border px-1 text-[0.625rem] text-muted">{x.tecla}</kbd>}
                </button>
              </li>
            ))}
          </ul>
          {podeEditar && (
            <div className="mt-2 flex flex-wrap gap-1.5">
              <button
                type="button"
                className="btn btn-primary px-2 py-1 text-xs"
                disabled={!nomes.length || !alvo.length || pendente}
                onClick={() => aplicar(alvo, nomes)}
                title="Põe os marcadores escolhidos (caixas) nos itens"
              >
                Adicionar
              </button>
              <button
                type="button"
                className="btn px-2 py-1 text-xs"
                disabled={!nomes.length || !alvo.length || pendente}
                onClick={() => aplicar(alvo, nomes, true)}
                title="Tira os marcadores escolhidos (caixas) dos itens"
              >
                Remover
              </button>
              {/* No Caso portátil não há servidor para importar nem exportar: o pacote tem o seu "Levar marcas" no menu lateral. */}
              {!emPacote() && (
                <>
                  <button
                    type="button"
                    className="btn btn-ghost px-2 py-1 text-xs"
                    onClick={() => setImportando(true)}
                    title="Trazer as marcas de um arquivo deste caso (Caso portátil, leitor exportado ou Levar marcas)"
                  >
                    Importar marcas…
                  </button>
                  <a
                    className="btn btn-ghost px-2 py-1 text-xs"
                    href={`/api/marcadores/exportar${qs({ caso: getCasoAtual() })}`}
                    download
                    title="Baixar um arquivo com os marcadores do caso e os itens marcados (fica na auditoria)"
                  >
                    Levar marcas
                  </a>
                </>
              )}
              <span className="self-center text-xs text-faint">
                {nomes.length ? `${nomes.length} escolhido(s)` : "Marque as caixas dos marcadores"} · {num(alvo.length)} item(ns)
              </span>
            </div>
          )}
        </div>

        <form
          className="flex flex-col gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (r.nome.trim() && mudou) salvar.mutate();
          }}
        >
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium uppercase tracking-wider text-faint">{editando == null ? "Novo marcador" : "Editar marcador"}</span>
            {editando != null && podeEditar && (
              <button type="button" className="btn btn-ghost px-2 py-0.5 text-xs" onClick={() => setEditando(null)}>
                <Plus className="size-3.5" /> Criar novo
              </button>
            )}
          </div>
          <input
            className="input"
            placeholder="Nome do marcador"
            maxLength={60}
            value={r.nome}
            disabled={!podeEditar}
            onChange={(e) => setR({ ...r, nome: e.target.value })}
            aria-label="Nome"
          />
          {editando != null && r.nome.trim().toLowerCase() !== editando && r.nome.trim() && (
            <p className="text-xs text-warn">Renomear leva os {num(atual?.n ?? 0)} itens junto para o nome novo.</p>
          )}
          <div>
            <div className="mb-1 flex items-center gap-2 text-xs text-muted">
              Cor
              <span className="rounded px-1.5" style={{ background: corVista, color: corTexto(corVista, m.paleta) }}>
                {r.nome.trim() || "exemplo"}
              </span>
              {editando == null && !r.cor && <span className="text-faint">(automática, se não escolher)</span>}
            </div>
            <div className="grid grid-cols-[repeat(13,minmax(0,1fr))] gap-0.5">
              {m.paleta.map((c) => (
                <button
                  key={c}
                  type="button"
                  disabled={!podeEditar}
                  className={clsx("aspect-square rounded-[4px] border", corVista.toUpperCase() === c ? "border-text ring-1 ring-text" : "border-transparent")}
                  style={{ background: c }}
                  onClick={() => setR({ ...r, cor: c })}
                  title={c}
                  aria-label={`Cor ${c}`}
                />
              ))}
            </div>
            <label className="mt-1 flex items-center gap-2 text-xs text-muted">
              Outra cor
              <input type="color" value={corVista} disabled={!podeEditar} onChange={(e) => setR({ ...r, cor: e.target.value.toUpperCase() })} />
            </label>
          </div>
          <textarea
            className="input min-h-16 resize-y text-sm"
            placeholder="Comentário (aparece ao passar o mouse sobre o marcador)"
            maxLength={2000}
            value={r.comentario}
            disabled={!podeEditar}
            onChange={(e) => setR({ ...r, comentario: e.target.value })}
            aria-label="Comentário"
          />
          <div>
            <div className="mb-1 text-xs text-muted">Tecla na Análise (põe o marcador; Alt ou Shift + a tecla tira)</div>
            <div className="flex flex-wrap gap-1">
              <TeclaBotao ativo={!r.tecla} disabled={!podeEditar} onClick={() => setR({ ...r, tecla: "" })} titulo="Sem tecla">
                nenhuma
              </TeclaBotao>
              {TECLAS_MARCADOR.map((t) => {
                const atalho = teclaOcupada(t, v);
                const dono = m.porTecla.get(t);
                const outro = dono && dono.nome !== editando ? dono.nome : null;
                return (
                  <TeclaBotao
                    key={t}
                    ativo={r.tecla === t}
                    disabled={!podeEditar || !!atalho}
                    onClick={() => setR({ ...r, tecla: t })}
                    titulo={
                      atalho
                        ? `Usada pelo atalho “${atalho.descricao}” (troque em Personalizar › Atalhos)`
                        : outro
                          ? `É de “${outro}”: passa para este ao salvar`
                          : `Tecla ${t}`
                    }
                  >
                    {rotuloTecla(t)}
                    {outro && <span className="ml-0.5 size-1.5 rounded-full" style={{ background: dono!.cor }} />}
                  </TeclaBotao>
                );
              })}
            </div>
          </div>
          {podeEditar && (
            <div className="mt-1 flex items-center gap-1.5">
              <button type="submit" className="btn btn-primary px-3 py-1 text-xs" disabled={!r.nome.trim() || !mudou || salvar.isPending}>
                {editando == null ? "Criar" : "Salvar"}
              </button>
              {editando != null &&
                (apagar ? (
                  <span className="flex items-center gap-1.5 text-xs">
                    <span className="text-danger">
                      Apagar “{editando}”{atual?.n ? ` e tirá-lo de ${num(atual.n)} itens` : ""}?
                    </span>
                    <button
                      type="button"
                      className="btn border-danger px-2 py-0.5 text-xs text-danger"
                      disabled={remover.isPending}
                      onClick={() => remover.mutate(editando)}
                    >
                      Apagar
                    </button>
                    <button type="button" className="btn btn-ghost px-2 py-0.5 text-xs" onClick={() => setApagar(false)}>
                      Cancelar
                    </button>
                  </span>
                ) : (
                  <button type="button" className="btn btn-ghost ml-auto px-2 py-1 text-xs text-danger" onClick={() => setApagar(true)}>
                    <Trash2 className="size-3.5" /> Apagar
                  </button>
                ))}
            </div>
          )}
          {!podeEditar && <p className="text-xs text-faint">Seu acesso a este caso é só de leitura.</p>}
        </form>
      </div>
    </Modal>
  );
}

function TeclaBotao({
  ativo,
  disabled,
  onClick,
  titulo,
  children,
}: {
  ativo: boolean;
  disabled?: boolean;
  onClick: () => void;
  titulo: string;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      className={clsx(
        "flex min-w-7 items-center justify-center rounded border px-1.5 py-0.5 text-xs",
        ativo ? "border-accent bg-accent-soft text-accent" : "border-border",
        disabled && "opacity-40",
      )}
      disabled={disabled}
      onClick={onClick}
      title={titulo}
      aria-pressed={ativo}
    >
      {children}
    </button>
  );
}
