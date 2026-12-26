import { baixar } from "@/lib/baixar";
import clsx from "clsx";
import { Download, Eraser, Lock, LockOpen, Upload, UserX, Wand2 } from "lucide-react";
import { useRef, useState } from "react";
import { Modal, useToast } from "@/components/ui";
import { ORDENS_EXPLORADOR, type OrdemExplorador } from "@/components/Colunas";
import { useMenu } from "@/lib/paginas";
import {
  APARELHO,
  CHAVES_APARENCIA,
  CHAVES_ATALHOS,
  CHAVES_LISTAS,
  CHAVES_NAVEGACAO,
  CHAVES_PAINEL,
  arquivoPreferencias,
  gravarInstalacao,
  lerArquivoPreferencias,
  ondeGrava,
  padraoDoCodigo,
  useInstalacao,
  usePreferencias,
  valoresProprios,
  zerarUsuarios,
  type Chave,
  type Destaque,
} from "@/lib/preferencias";
import { abasPainel } from "./painel/registro";
import { CORES, ROTULOS } from "./Personalizar";

// Admin › Personalização: o padrão da equipe (camada "instalação" de lib/preferencias.ts), as travas e o zerar das
// escolhas dos usuários. Só exibição: não entra na auditoria. Os filtros salvos (e combinados) e o histórico de busca são de cada um e ficam de fora.

const AREAS: { id: string; titulo: string; chaves: Chave[] }[] = [
  { id: "aparencia", titulo: "Aparência", chaves: CHAVES_APARENCIA },
  { id: "navegacao", titulo: "Navegação", chaves: CHAVES_NAVEGACAO },
  { id: "listas", titulo: "Listas", chaves: CHAVES_LISTAS },
  { id: "painel", titulo: "Painel", chaves: CHAVES_PAINEL },
  { id: "atalhos", titulo: "Atalhos de teclado", chaves: CHAVES_ATALHOS },
];

const NOMES: Record<string, string> = {
  "aparencia.tema": "Tema",
  "aparencia.destaque": "Cor de destaque",
  "aparencia.cantos": "Cantos",
  "aparencia.densidade": "Densidade",
  "aparencia.texto": "Tamanho do texto",
  "navegacao.layout": "Layout",
  "navegacao.menu": "Barra lateral",
  "navegacao.recolhidas": "Seções recolhidas no menu",
  "navegacao.ordem": "Ordem do menu",
  "navegacao.ocultos": "Páginas escondidas",
  "navegacao.favoritos": "Favoritos",
  "navegacao.nomes": "Nomes próprios das páginas",
  "navegacao.inicio": "Página inicial",
  "listas.explorador.colunas": "Ordem das colunas do Explorador",
  "listas.explorador.ocultas": "Colunas escondidas no Explorador",
  "listas.explorador.ordenacao": "Ordenação do Explorador ao abrir",
  "listas.conversas.ordenacao": "Ordem da lista de Conversas",
  "listas.conversas.colecoes": "Coleções do aparelho na lista de Conversas",
  "listas.busca.modo": "Modo inicial da busca",
  "painel.abas.ordem": "Ordem das abas do Painel",
  "painel.abas.ocultas": "Abas escondidas",
  "painel.inicio": "Aba que abre primeiro",
  "painel.blocos.ordem": "Ordem dos blocos",
  "painel.blocos.ocultos": "Blocos escondidos",
  "painel.blocos.larguras": "Largura dos blocos",
  "painel.minha.blocos": "Blocos da aba própria",
  "painel.minha.nome": "Nome da aba própria",
  "atalhos.teclas": "Teclas trocadas",
  "atalhos.simples": "Atalhos de uma tecla só",
};

const APARELHO_NOME = APARELHO === "pc" ? "deste computador" : "deste celular";

/** Valor legível de uma chave (listas viram contagem; a ordem, "personalizada"). */
function useDescrever() {
  const v = usePreferencias();
  const { todas } = useMenu(v["navegacao.layout"]);
  const abas = abasPainel(v).todas;
  return (k: Chave, x: unknown): string => {
    if (typeof x === "boolean") return x ? "Ligados" : "Desligados";
    if (Array.isArray(x)) {
      if (!x.length) return "nenhum";
      if (k.endsWith(".ordem") || k === "listas.explorador.colunas") return "personalizada";
      return `${x.length}`;
    }
    if (k === "aparencia.destaque") return CORES[x as Destaque]?.nome ?? String(x);
    if (k === "aparencia.texto") return `${x}%`;
    if (k === "navegacao.inicio") return todas.find((p) => p.id === x)?.nome ?? String(x);
    if (k === "painel.inicio") return abas.find((a) => a.id === x)?.rotulo ?? String(x);
    if (k === "listas.explorador.ordenacao") {
      const [campo, dir] = String(x).split(":");
      return `${ORDENS_EXPLORADOR[campo as OrdemExplorador] ?? campo} ${dir === "desc" ? "↓" : "↑"}`;
    }
    return ROTULOS[String(x)] ?? String(x);
  };
}

function ZerarUsuarios({ area, onClose }: { area: (typeof AREAS)[number]; onClose: () => void }) {
  const toast = useToast();
  const [rodando, setRodando] = useState(false);
  const zerar = async () => {
    setRodando(true);
    try {
      const n = await zerarUsuarios(area.chaves);
      toast(n ? `Escolhas de ${area.titulo} zeradas em ${n} usuário(s).` : `Ninguém tinha mudado ${area.titulo}.`);
      onClose();
    } catch (e) {
      toast(e instanceof Error ? e.message : String(e), "erro");
      setRodando(false);
    }
  };
  return (
    <Modal titulo={`Zerar ${area.titulo} de todos`} onClose={onClose}>
      <p className="text-sm text-muted">
        Tira o que cada usuário mudou em <b className="text-text">{area.titulo}</b>, em todos os aparelhos, inclusive o que você mudou. Todos passam a ver o
        padrão da equipe e podem mudar de novo o que não estiver travado. Não dá para desfazer.
      </p>
      <div className="mt-5 flex justify-end gap-2">
        <button type="button" className="btn" onClick={onClose}>
          Cancelar
        </button>
        <button type="button" className="btn bg-danger text-white hover:bg-danger/90" disabled={rodando} onClick={zerar}>
          <UserX className="size-4" /> Zerar
        </button>
      </div>
    </Modal>
  );
}

export function PersonalizacaoTab() {
  const { instalacao, travas } = useInstalacao();
  const descrever = useDescrever();
  const toast = useToast();
  const [zerando, setZerando] = useState<(typeof AREAS)[number] | null>(null);
  const arquivo = useRef<HTMLInputElement>(null);

  const gravar = async (dados: Record<string, unknown>, tr: string[], ok?: string) => {
    try {
      await gravarInstalacao(dados, tr);
      if (ok) toast(ok);
    } catch (e) {
      toast(e instanceof Error ? e.message : String(e), "erro");
    }
  };
  const semArea = (chaves: Chave[]) => Object.fromEntries(Object.entries(instalacao).filter(([k]) => !chaves.includes(k as Chave)));
  const usarMinhas = (a: (typeof AREAS)[number]) =>
    gravar({ ...semArea(a.chaves), ...valoresProprios(a.chaves) }, travas, `${a.titulo}: o padrão da equipe agora é o que você vê.`);
  const limpar = (a: (typeof AREAS)[number]) => gravar(semArea(a.chaves), travas, `${a.titulo}: padrão da equipe limpo (vale o do kinsight).`);
  const travarArea = (a: (typeof AREAS)[number], sim: boolean) =>
    gravar(instalacao, sim ? [...new Set([...travas, ...a.chaves])] : travas.filter((t) => !a.chaves.includes(t as Chave)));
  const alternarTrava = (k: Chave) => gravar(instalacao, travas.includes(k) ? travas.filter((t) => t !== k) : [...travas, k]);

  const importar = async (f: File | undefined) => {
    if (!f) return;
    try {
      const dados = lerArquivoPreferencias(await f.text());
      delete dados["filtros.salvos"];
      delete dados["busca.historico"];
      delete dados["filtros.combinados"];
      await gravar(dados, travas, `${Object.keys(dados).length} preferência(s) importada(s) como padrão da equipe.`);
    } catch (e) {
      toast(e instanceof Error ? e.message : String(e), "erro");
    }
  };

  return (
    <div className="mx-auto grid max-w-4xl gap-5">
      <div className="card flex flex-wrap items-center justify-between gap-3 p-4">
        <p className="min-w-0 basis-96 grow text-sm text-muted">
          O <b className="text-text">padrão da equipe</b> é o que cada usuário vê enquanto não muda nada em Personalizar. Uma escolha{" "}
          <b className="text-text">travada</b> não pode ser mudada pelos usuários: vale o padrão da equipe ou, sem ele, o do kinsight. Muda só a exibição (não
          entra na auditoria); quem já está com o kinsight aberto vê ao recarregar.
        </p>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            className="btn"
            disabled={!Object.keys(instalacao).length}
            onClick={() => baixar(arquivoPreferencias(instalacao), "kinsight-padrao-da-equipe.json")}
          >
            <Download className="size-4" /> Exportar
          </button>
          <button type="button" className="btn" onClick={() => arquivo.current?.click()} title="Substitui o padrão da equipe pelo do arquivo (as travas ficam)">
            <Upload className="size-4" /> Importar
          </button>
          <input
            ref={arquivo}
            type="file"
            accept=".json,application/json"
            className="hidden"
            onChange={(e) => {
              importar(e.target.files?.[0]);
              e.target.value = "";
            }}
          />
        </div>
      </div>

      {AREAS.map((a) => {
        const todasTravadas = a.chaves.every((k) => travas.includes(k));
        const minhas = valoresProprios(a.chaves);
        const iguais = a.chaves.every((k) => JSON.stringify(minhas[k]) === JSON.stringify(instalacao[k]));
        return (
          <section key={a.id} className="card px-5 py-2">
            <div className="flex flex-wrap items-center justify-between gap-2 pb-2 pt-3">
              <h2 className="label">{a.titulo}</h2>
              <div className="flex flex-wrap gap-1">
                <button
                  type="button"
                  className="btn btn-ghost px-2 py-1 text-xs"
                  disabled={iguais}
                  onClick={() => usarMinhas(a)}
                  title={`Copia o que você vê agora (nas escolhas por aparelho, as ${APARELHO_NOME})`}
                >
                  <Wand2 className="size-3.5" /> Usar as minhas
                </button>
                <button type="button" className="btn btn-ghost px-2 py-1 text-xs" disabled={!a.chaves.some((k) => k in instalacao)} onClick={() => limpar(a)}>
                  <Eraser className="size-3.5" /> Limpar
                </button>
                <button type="button" className="btn btn-ghost px-2 py-1 text-xs" onClick={() => travarArea(a, !todasTravadas)}>
                  {todasTravadas ? <LockOpen className="size-3.5" /> : <Lock className="size-3.5" />} {todasTravadas ? "Destravar tudo" : "Travar tudo"}
                </button>
                <button type="button" className="btn btn-ghost px-2 py-1 text-xs text-danger" onClick={() => setZerando(a)}>
                  <UserX className="size-3.5" /> Zerar dos usuários
                </button>
              </div>
            </div>
            <ul className="grid grid-cols-[minmax(0,1fr)]">
              {a.chaves.map((k) => {
                const tem = k in instalacao;
                const preso = travas.includes(k);
                return (
                  <li key={k} className="flex items-center gap-3 border-t border-border py-2">
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-sm">{NOMES[k] ?? k}</div>
                      <div className="text-xs text-faint">{ondeGrava(k) === "aparelho" ? "por aparelho (PC e celular)" : "em todos os aparelhos"}</div>
                    </div>
                    <div className={clsx("shrink-0 text-right text-sm", tem ? "text-text" : "text-faint")}>
                      {tem ? descrever(k, instalacao[k]) : `${descrever(k, padraoDoCodigo(k))} (do kinsight)`}
                    </div>
                    <button
                      type="button"
                      className={clsx(
                        "grid size-7 shrink-0 place-items-center rounded-lg transition hover:bg-surface-3",
                        preso ? "text-warn" : "text-faint hover:text-text",
                      )}
                      onClick={() => alternarTrava(k)}
                      aria-pressed={preso}
                      aria-label={`${preso ? "Destravar" : "Travar"} ${NOMES[k] ?? k}`}
                      title={preso ? "Travada: os usuários não podem mudar" : "Livre: cada usuário pode mudar"}
                    >
                      {preso ? <Lock className="size-4" /> : <LockOpen className="size-4" />}
                    </button>
                  </li>
                );
              })}
            </ul>
          </section>
        );
      })}
      {zerando && <ZerarUsuarios area={zerando} onClose={() => setZerando(null)} />}
    </div>
  );
}
