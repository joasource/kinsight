import { Cog, Copy, Download, ExternalLink, Eye, Maximize2, TextSearch } from "lucide-react";
import { urlAnexo } from "@/api/client";
import type { Anexo, AudioItem } from "@/api/types";
import { nomeTipo } from "@/components/ItemConversa";
import { useToast } from "@/components/ui";
import { copiarTexto } from "@/lib/copiar";
import { Menu, type Entrada } from "./MenuItem";
import { midiasDoItem } from "./Midia";
import type { Ocorrencia } from "./Texto";

// Menus do botão direito nas abas Anexos e Ocorrências do painel de relacionamentos (as abas com itens usam o
// MenuItem, com ``rel``). Valem para a linha clicada.

const limpo = (s: string) => s.replace(/\s+/g, " ").trim();

/** O trecho em volta da ocorrência, como aparece na lista (até 60 caracteres de cada lado). */
export function trechoDe(o: Ocorrencia): string {
  const t = o.secao.texto;
  const ini = Math.max(0, o.inicio - 60);
  const fim = Math.min(t.length, o.fim + 60);
  return `${ini > 0 ? "…" : ""}${limpo(t.slice(ini, fim))}${fim < t.length ? "…" : ""}`;
}

/** A frase inteira em que a ocorrência está: de um ponto final, ! ? ou quebra de linha até o seguinte. */
export function fraseDe(o: Ocorrencia): string {
  const t = o.secao.texto;
  const fimAntes = /[.!?\n][^.!?\n]*$/.exec(t.slice(0, o.inicio));
  const ini = fimAntes ? fimAntes.index + 1 : 0;
  const depois = /[.!?\n]/.exec(t.slice(o.fim));
  const fim = depois ? o.fim + depois.index + (depois[0] === "\n" ? 0 : 1) : t.length;
  return limpo(t.slice(ini, fim));
}

function useCopiar() {
  const toast = useToast();
  return (texto: string) => copiarTexto(texto).then((ok) => toast(ok ? "Copiado." : "Não foi possível copiar.", ok ? "ok" : "erro"));
}

function baixar(url: string, nome: string) {
  const el = document.createElement("a");
  el.href = url;
  el.download = nome;
  document.body.appendChild(el);
  el.click();
  el.remove();
}

export type MenuAnexoAlvo = { x: number; y: number; anexo: Anexo; k: number };

export function MenuAnexo({
  alvo,
  item,
  podeEditar,
  onPrevia,
  onTelaCheia,
  onProcessar,
  onFechar,
}: {
  alvo: MenuAnexoAlvo;
  /** O item dono do anexo (o destacado). */
  item: AudioItem;
  podeEditar: boolean;
  onPrevia: () => void;
  /** Abre a mídia ``k`` do item (posição em midiasDoItem) em tela cheia. */
  onTelaCheia: (k: number) => void;
  onProcessar: () => void;
  onFechar: () => void;
}) {
  const copiar = useCopiar();
  const { anexo: n } = alvo;
  const feito = (f: () => void) => () => {
    onFechar();
    f();
  };
  const link = n.tipo === "link";
  const nome = n.nome || (link ? n.url : null) || `anexo-${n.id}`;
  const k = midiasDoItem(item).findIndex((m) => m.anexo?.id === n.id);
  const semArquivo = !n.tem_arquivo ? "O arquivo não foi localizado na extração" : undefined;

  const entradas: Entrada[] = link
    ? [
        { id: "previa", rotulo: "Ver na pré-visualização", icone: Eye, fazer: feito(onPrevia) },
        {
          id: "aba",
          rotulo: "Abrir o link numa aba nova",
          icone: ExternalLink,
          desligada: !n.url,
          dica: n.url ?? undefined,
          fazer: feito(() => window.open(n.url!, "_blank", "noopener,noreferrer")),
        },
        "-",
        { id: "c-url", rotulo: "Copiar o endereço", icone: Copy, desligada: !n.url, fazer: feito(() => copiar(n.url!)) },
      ]
    : [
        { id: "previa", rotulo: "Ver na pré-visualização", icone: Eye, fazer: feito(onPrevia) },
        {
          id: "cheia",
          rotulo: "Abrir em tela cheia",
          icone: Maximize2,
          desligada: k < 0,
          dica: k < 0 ? (semArquivo ?? "Só foto, vídeo e áudio abrem em tela cheia") : undefined,
          fazer: feito(() => onTelaCheia(k)),
        },
        {
          id: "aba",
          rotulo: "Abrir numa aba nova",
          icone: ExternalLink,
          desligada: !n.tem_arquivo,
          dica: semArquivo,
          fazer: feito(() => window.open(urlAnexo(n.id), "_blank", "noopener")),
        },
        {
          id: "baixar",
          rotulo: "Baixar o original",
          icone: Download,
          desligada: !n.tem_arquivo,
          dica: semArquivo ?? nome,
          fazer: feito(() => baixar(urlAnexo(n.id), nome)),
        },
        "-",
        {
          id: "copiar",
          rotulo: "Copiar",
          icone: Copy,
          sub: [
            { id: "c-nome", rotulo: "Nome do arquivo", desligada: !n.nome, fazer: feito(() => copiar(n.nome!)) },
            {
              id: "c-num",
              rotulo: "Número do anexo",
              dica: "“anexo N”: abre o item pelo campo Ir para item",
              fazer: feito(() => copiar(`anexo ${n.id}`)),
            },
          ],
        },
        ...(podeEditar ? (["-", { id: "processar", rotulo: "Processar o item…", icone: Cog, fazer: feito(onProcessar) }] as Entrada[]) : []),
      ];
  return (
    <Menu
      x={alvo.x}
      y={alvo.y}
      titulo={`Anexo ${alvo.k + 1} · ${link ? "link" : nomeTipo(n.tipo, 1)} do item #${item.id}`}
      entradas={entradas}
      onFechar={onFechar}
    />
  );
}

export type MenuOcorrenciaAlvo = { x: number; y: number; o: Ocorrencia };

export function MenuOcorrencia({ alvo, onMostrar, onFechar }: { alvo: MenuOcorrenciaAlvo; onMostrar: (n: number) => void; onFechar: () => void }) {
  const copiar = useCopiar();
  const { o } = alvo;
  const feito = (f: () => void) => () => {
    onFechar();
    f();
  };
  const entradas: Entrada[] = [
    { id: "mostrar", rotulo: "Mostrar no Texto", icone: TextSearch, fazer: feito(() => onMostrar(o.n)) },
    "-",
    { id: "c-frase", rotulo: "Copiar a frase", icone: Copy, dica: "A frase inteira em que o termo aparece", fazer: feito(() => copiar(fraseDe(o))) },
    { id: "c-trecho", rotulo: "Copiar o trecho", icone: Copy, dica: "O trecho como aparece na lista", fazer: feito(() => copiar(trechoDe(o))) },
  ];
  return <Menu x={alvo.x} y={alvo.y} titulo={`Ocorrência ${o.n + 1} · ${o.secao.titulo}`} entradas={entradas} onFechar={onFechar} />;
}
