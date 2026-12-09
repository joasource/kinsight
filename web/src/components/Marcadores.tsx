import { useMutation, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { api } from "@/api/client";
import type { MarcadoresAplicados } from "@/api/types";
import { useToast } from "@/components/ui";
import { num } from "@/lib/format";
import { useMarcadores } from "@/lib/marcadores";

/** Marcadores do item como chips coloridos (nome na cor do marcador; o comentário vai na dica). */
export function ChipsMarcadores({ nomes, className, onTirar }: { nomes: readonly string[]; className?: string; onTirar?: (nome: string) => void }) {
  const m = useMarcadores();
  return (
    <>
      {nomes.map((t) => (
        <ChipMarcador key={t} nome={t} cor={m.cor(t)} texto={m.texto(t)} dica={m.porNome.get(t)?.comentario} className={className}>
          {onTirar && (
            <button
              className="opacity-70 hover:opacity-100"
              onClick={(e) => {
                e.stopPropagation();
                onTirar(t);
              }}
              aria-label={`Tirar o marcador ${t}`}
              title="Tirar o marcador desta mensagem"
            >
              ×
            </button>
          )}
        </ChipMarcador>
      ))}
    </>
  );
}

export function ChipMarcador({
  nome,
  cor,
  texto,
  dica,
  className,
  children,
}: {
  nome: string;
  cor: string;
  texto: string;
  dica?: string | null;
  className?: string;
  children?: React.ReactNode;
}) {
  return (
    <span
      className={clsx("inline-flex max-w-full shrink-0 items-center gap-1 truncate rounded px-1.5 text-[0.6875rem] leading-[1.125rem]", className)}
      style={{ background: cor, color: texto }}
      title={dica ? `${nome} — ${dica}` : nome}
    >
      <span className="truncate">{nome}</span>
      {children}
    </span>
  );
}

/** Quadrado arredondado na cor do marcador; com vários, uma faixa vertical por cor (como na galeria do IPED). */
export function QuadradoMarcadores({ nomes, tamanho = 12 }: { nomes: readonly string[]; tamanho?: number }) {
  const m = useMarcadores();
  if (!nomes.length) return null;
  return (
    <span
      className="inline-flex shrink-0 overflow-hidden"
      style={{ width: tamanho, height: tamanho, borderRadius: tamanho / 3 }}
      title={`Marcadores: ${nomes.join(", ")}`}
      aria-label={`Marcadores: ${nomes.join(", ")}`}
    >
      {nomes.map((t) => (
        <span key={t} className="h-full flex-1" style={{ background: m.cor(t) }} />
      ))}
    </span>
  );
}

/** Põe ou tira marcadores dos itens, com aviso e Desfazer (que refaz só os itens que mudaram). */
export function useAplicarMarcadores() {
  const qc = useQueryClient();
  const toast = useToast();
  const atualizar = () => {
    for (const k of ["audios", "audio", "marcadores", "meta", "conversa", "espelhos"]) qc.invalidateQueries({ queryKey: [k] });
  };
  const enviar = (ids: number[], nomes: string[], remover: boolean) =>
    api.post<MarcadoresAplicados>("/marcadores/aplicar", { ids, marcadores: nomes, remover });
  const m = useMutation({
    mutationFn: ({ ids, nomes, remover }: { ids: number[]; nomes: string[]; remover: boolean }) => enviar(ids, nomes, remover),
    onSuccess: (r, { ids, nomes, remover }) => {
      atualizar();
      const quais = nomes.length === 1 ? `“${nomes[0]}”` : `${nomes.length} marcadores`;
      if (!r.ids.length) {
        toast(remover ? `Nenhum dos ${num(ids.length)} itens tinha ${quais}.` : `Os ${num(ids.length)} itens já tinham ${quais}.`);
        return;
      }
      const itens = r.ids.length === 1 ? `item #${r.ids[0]}` : `${num(r.ids.length)} itens`;
      const s = nomes.length === 1 ? "" : "s";
      toast(remover ? `${quais} tirado${s} de ${itens}.` : `${quais} posto${s} em ${itens}.`, "ok", {
        rotulo: "Desfazer",
        fazer: () => enviar(r.ids, nomes, !remover).then(atualizar, (e) => toast(e instanceof Error ? e.message : "Erro", "erro")),
      });
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
  return { aplicar: (ids: number[], nomes: string[], remover = false) => m.mutate({ ids, nomes, remover }), pendente: m.isPending };
}
