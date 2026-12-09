import clsx from "clsx";
import { useQuery } from "@tanstack/react-query";
import { ArrowUp, AudioLines, CornerDownLeft, File, Folder, FolderOpen, HardDrive, Search } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { api } from "@/api/client";
import type { ListagemFs } from "@/api/types";
import { num } from "@/lib/format";
import { Carregando, Modal } from "./ui";

type Modo = "arquivo" | "diretorio";

function tamanho(b: number | null) {
  if (b == null) return "";
  if (b < 1024) return `${b} B`;
  if (b < 1024 ** 2) return `${(b / 1024).toFixed(0)} KB`;
  if (b < 1024 ** 3) return `${(b / 1024 ** 2).toFixed(1).replace(".", ",")} MB`;
  return `${(b / 1024 ** 3).toFixed(2).replace(".", ",")} GB`;
}

function pai(caminho: string) {
  const i = caminho.replace(/\/+$/, "").lastIndexOf("/");
  return i > 0 ? caminho.slice(0, i) : "/";
}

/** Navegador de pastas do servidor (somente leitura). */
export function SeletorCaminho({
  modo,
  inicial,
  extensoes = [],
  titulo,
  onEscolher,
  onClose,
}: {
  modo: Modo;
  inicial?: string | null;
  extensoes?: string[];
  titulo?: string;
  onEscolher: (caminho: string) => void;
  onClose: () => void;
}) {
  const [dir, setDir] = useState<string | undefined>(inicial ? (modo === "arquivo" ? pai(inicial) : inicial) : undefined);
  const [digitado, setDigitado] = useState(inicial ?? "");
  const [marcado, setMarcado] = useState<string | null>(modo === "arquivo" ? (inicial ?? null) : null);
  const [filtro, setFiltro] = useState("");
  const mostrar = modo === "diretorio" ? "diretorios" : "todos";
  const { data, isFetching, error } = useQuery({
    queryKey: ["fs", dir, mostrar],
    queryFn: () => api.get<ListagemFs>("/fs", { caminho: dir, mostrar }),
    staleTime: 5_000,
    retry: false,
  });

  useEffect(() => {
    if (data) setDigitado(modo === "diretorio" ? data.caminho : (marcado ?? data.caminho + "/"));
  }, [data, modo, marcado]);

  const itens = useMemo(() => {
    const f = filtro.trim().toLowerCase();
    // A API não filtra por extensão (.ufdr, .db, .zip…): é aqui. Sem lista, vale qualquer arquivo.
    const daExtensao = (nome: string) => !extensoes.length || extensoes.some((e) => nome.toLowerCase().endsWith(e));
    return (data?.itens ?? []).filter((i) => (i.tipo === "dir" || daExtensao(i.nome)) && (!f || i.nome.toLowerCase().includes(f)));
  }, [data, filtro, extensoes]);

  const partes = (data?.caminho ?? "").split("/").filter(Boolean);
  const juntar = (n: string) => (data!.caminho === "/" ? `/${n}` : `${data!.caminho}/${n}`);
  const podeEscolher = modo === "diretorio" ? !!data : !!marcado;

  const ir = (valor: string) => {
    const v = valor.trim();
    if (!v.startsWith("/")) return;
    if (modo === "arquivo" && extensoes.some((e) => v.toLowerCase().endsWith(e))) {
      setMarcado(v);
      setDir(pai(v));
    } else {
      setMarcado(null);
      setDir(v);
    }
  };

  return (
    <Modal titulo={titulo ?? (modo === "arquivo" ? "Escolher arquivo" : "Escolher pasta")} onClose={onClose} largura="max-w-4xl">
      <div className="flex gap-4" style={{ height: "min(62vh, 560px)" }}>
        <div className="hidden w-52 shrink-0 space-y-0.5 overflow-y-auto md:block">
          <div className="label mb-1.5 px-2">Atalhos</div>
          {data?.atalhos.map((a) => (
            <button
              type="button"
              key={a.caminho}
              onClick={() => {
                setMarcado(null);
                setDir(a.caminho);
              }}
              className={clsx(
                "flex w-full items-start gap-2 rounded-lg px-2 py-1.5 text-left text-xs transition hover:bg-surface-2",
                data.caminho === a.caminho && "bg-accent-soft text-accent",
              )}
              title={a.caminho}
            >
              <HardDrive className="mt-0.5 size-3.5 shrink-0" />
              <span className="min-w-0">
                <span className="block truncate font-medium">{a.rotulo}</span>
                <span className="block truncate font-mono text-[0.625rem] text-faint">{a.caminho}</span>
              </span>
            </button>
          ))}
        </div>
        <div className="flex min-w-0 flex-1 flex-col">
          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              e.stopPropagation();
              ir(digitado);
            }}
          >
            <input
              className="input min-w-0 flex-1 font-mono text-xs"
              value={digitado}
              onChange={(e) => setDigitado(e.target.value)}
              placeholder="/caminho/absoluto"
              spellCheck={false}
            />
            <button className="btn" title="Ir para o caminho digitado">
              <CornerDownLeft className="size-4" />
            </button>
          </form>
          <div className="mt-2 flex flex-wrap items-center gap-1 text-xs">
            <button
              type="button"
              className="btn btn-ghost px-1.5 py-1"
              disabled={!data?.pai}
              onClick={() => data?.pai && (setMarcado(null), setDir(data.pai))}
              title="Pasta acima"
            >
              <ArrowUp className="size-3.5" />
            </button>
            <button type="button" className="rounded px-1 font-mono text-muted hover:text-text" onClick={() => setDir("/")}>
              /
            </button>
            {partes.map((p, i) => (
              <span key={i} className="flex items-center gap-1">
                <button
                  type="button"
                  className="rounded px-1 font-mono text-muted hover:text-text"
                  onClick={() => setDir("/" + partes.slice(0, i + 1).join("/"))}
                >
                  {p}
                </button>
                {i < partes.length - 1 && <span className="text-faint">/</span>}
              </span>
            ))}
            <div className="relative ml-auto">
              <Search className="pointer-events-none absolute left-2 top-1/2 size-3.5 -translate-y-1/2 text-faint" />
              <input className="input w-40 py-1 pl-7 text-xs" placeholder="Filtrar" value={filtro} onChange={(e) => setFiltro(e.target.value)} />
            </div>
          </div>
          <div className="mt-2 min-h-0 flex-1 overflow-y-auto rounded-xl border border-border">
            {error ? (
              <div className="p-4 text-sm text-danger">{(error as Error).message}</div>
            ) : !data || isFetching ? (
              <Carregando />
            ) : itens.length === 0 ? (
              <div className="p-6 text-center text-sm text-muted">
                {modo === "diretorio" ? "Nenhuma subpasta." : `Nenhuma pasta ou arquivo ${extensoes.join(", ")} aqui.`}
              </div>
            ) : (
              itens.map((i) => {
                const caminho = juntar(i.nome);
                const sel = marcado === caminho;
                const Icone = i.tipo === "dir" ? Folder : File;
                return (
                  <button
                    type="button"
                    key={i.nome}
                    className={clsx(
                      "flex w-full items-center gap-2.5 border-b border-border/50 px-3 py-1.5 text-left text-sm transition last:border-0",
                      sel ? "bg-accent-soft text-accent" : "hover:bg-surface-2",
                    )}
                    onClick={() => (i.tipo === "dir" ? (setMarcado(null), setDir(caminho)) : setMarcado(caminho))}
                    onDoubleClick={() => i.tipo === "arquivo" && modo === "arquivo" && onEscolher(caminho)}
                  >
                    <Icone className={clsx("size-4 shrink-0", i.tipo === "dir" ? "text-accent-2" : "text-muted")} />
                    <span className="min-w-0 flex-1 truncate">{i.nome}</span>
                    <span className="shrink-0 text-xs tabular-nums text-faint">{tamanho(i.tamanho)}</span>
                  </button>
                );
              })
            )}
            {data?.truncado && <div className="p-2 text-center text-xs text-faint">Lista truncada — use o filtro.</div>}
          </div>
          <div className="mt-3 flex items-center justify-between gap-3">
            <div className="min-w-0 text-xs text-muted">
              {data && (
                <span className="flex items-center gap-1.5">
                  <FolderOpen className="size-3.5" />
                  {num(data.arquivos)} {data.arquivos === 1 ? "arquivo" : "arquivos"} nesta pasta
                  {data.audios > 0 && (
                    <span className="flex items-center gap-1 text-accent">
                      <AudioLines className="size-3.5" /> {num(data.audios)} de áudio
                    </span>
                  )}
                </span>
              )}
            </div>
            <div className="flex shrink-0 gap-2">
              <button type="button" className="btn" onClick={onClose}>
                Cancelar
              </button>
              <button
                type="button"
                className="btn btn-primary"
                disabled={!podeEscolher}
                onClick={() => onEscolher(modo === "diretorio" ? data!.caminho : marcado!)}
              >
                {modo === "diretorio" ? "Usar esta pasta" : "Escolher arquivo"}
              </button>
            </div>
          </div>
        </div>
      </div>
    </Modal>
  );
}

/** Campo de caminho com botão "Procurar…" (digitar também funciona). */
export function CampoCaminho({
  modo,
  valor,
  onChange,
  placeholder,
  extensoes,
  titulo,
  onConfirmar,
}: {
  modo: Modo;
  valor: string;
  onChange: (v: string) => void;
  /** Chamado quando o caminho é escolhido no seletor ou ao sair do campo digitado. */
  onConfirmar?: (v: string) => void;
  placeholder?: string;
  extensoes?: string[];
  titulo?: string;
}) {
  const [aberto, setAberto] = useState(false);
  const Icone = modo === "arquivo" ? File : Folder;
  return (
    <>
      <div className="flex gap-2">
        <div className="relative min-w-0 flex-1">
          <Icone className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-faint" />
          <input
            className="input w-full pl-8 font-mono text-xs"
            value={valor}
            placeholder={placeholder ?? "/caminho/absoluto"}
            onChange={(e) => onChange(e.target.value)}
            onBlur={(e) => onConfirmar?.(e.target.value)}
            spellCheck={false}
          />
        </div>
        <button type="button" className="btn" onClick={() => setAberto(true)}>
          <FolderOpen className="size-4" /> Procurar…
        </button>
      </div>
      {aberto && (
        <SeletorCaminho
          modo={modo}
          inicial={valor || null}
          extensoes={extensoes}
          titulo={titulo}
          onClose={() => setAberto(false)}
          onEscolher={(c) => {
            onChange(c);
            onConfirmar?.(c);
            setAberto(false);
          }}
        />
      )}
    </>
  );
}
