import clsx from "clsx";
import { CircleCheck, Tag } from "lucide-react";
import { useCallback, useState } from "react";
import { createPortal } from "react-dom";
import type { AudioItem } from "@/api/types";
import { useRevisarLote } from "@/components/AcoesLote";
import { DicaAtalhos } from "@/components/Atalhos";
import { GerenciadorMarcadores } from "@/components/GerenciadorMarcadores";
import { ChipsMarcadores, useAplicarMarcadores } from "@/components/Marcadores";
import { useTecla } from "@/lib/atalhos";
import { useAuth } from "@/lib/auth";
import { RELEVANCIA } from "@/lib/format";
import { useMarcadores } from "@/lib/marcadores";
import { emPacote } from "@/lib/pacote";
import { useTeclasMarcadores } from "@/pages/conversas/marcar";
import { useDetalhe } from "./Item";
import { Menu, NovoMarcador } from "./MenuItem";

// Revisão sem sair da mídia aberta: marcadores, relevância e verificado do item que está na tela (nunca os da seleção
// por baixo), pelos botões da faixa de baixo ou pelas mesmas teclas da gaveta e dos marcadores.

type MenuAberto = { x: number; y: number; novo: boolean };

/** ``acoes`` vão para o useAtalhos da tela cheia (só o registro mais novo dela vale, então não pode haver um segundo);
 *  ``barra`` é a faixa de baixo, com o menu e o gerenciador que ela abre. */
export function useRevisaoMidia(a: AudioItem | null) {
  const { podeEditar } = useAuth();
  const comTecla = useTecla();
  // O detalhe é o que se atualiza depois de gravar; a lista pode já não ter o item (saiu do filtro).
  const detalhe = useDetalhe(a?.id ?? null).data;
  const item = detalhe && detalhe.id === a?.id ? detalhe : a;
  const marcadores = useMarcadores();
  const { aplicar } = useAplicarMarcadores();
  const revisar = useRevisarLote();
  const [menu, setMenu] = useState<MenuAberto | null>(null);
  const [gerenciar, setGerenciar] = useState(false);
  const fecharMenu = useCallback(() => setMenu(null), []);
  // Em fase de captura: as teclas dos marcadores da página por baixo (que miram a seleção) já a encontram tratada.
  useTeclasMarcadores(a ? [a.id] : [], podeEditar && !!a, "Abra um item", true);

  const podeGerenciar = podeEditar && !emPacote();
  const relevancia = (n: number | null) => a && revisar.mutate({ ids: [a.id], relevancia: n });
  const verificar = () => a && item && revisar.mutate({ ids: [a.id], verificado: !item.verificado });
  const abrirMenu = (novo: boolean) => {
    const r = document.querySelector('[data-revisao="marcador"]')?.getBoundingClientRect();
    setMenu({ x: r?.left ?? 0, y: r?.bottom ?? 0, novo });
  };
  const acoes = podeEditar
    ? {
        ...Object.fromEntries(RELEVANCIA.map((_, n) => [`gaveta.relevancia-${n}`, () => void relevancia(n)])),
        "gaveta.verificado": () => void verificar(),
        "imagem.marcadores": () => abrirMenu(false),
        "imagem.novo-marcador": () => abrirMenu(true),
        "analise.marcadores": podeGerenciar && (() => setGerenciar(true)),
      }
    : {};

  const botao = "btn btn-ghost px-2 py-0.5 text-xs text-white";
  const marcado = "bg-white/20 font-semibold";
  const barra = item && (
    <div className="flex shrink-0 flex-wrap items-center justify-center gap-x-3 gap-y-1.5 px-3 py-2 text-xs text-white/75" data-testid="revisao-midia">
      <div className="flex max-w-full flex-wrap items-center justify-center gap-1">
        <ChipsMarcadores nomes={item.tags} onTirar={podeEditar ? (nome) => aplicar([item.id], [nome], true) : undefined} />
        {podeEditar && (
          <button
            data-revisao="marcador"
            className={botao}
            // O foco não muda de lugar (espaço continua tocando) e o menu aberto não fecha antes do clique.
            onMouseDown={(e) => {
              e.preventDefault();
              e.stopPropagation();
            }}
            onClick={() => (menu ? fecharMenu() : abrirMenu(false))}
            aria-expanded={!!menu}
            title={comTecla("Pôr, tirar ou criar marcador", "imagem.marcadores")}
          >
            <Tag className="size-3.5" /> Marcador
          </button>
        )}
      </div>
      {podeEditar ? (
        <>
          <div className="flex items-center gap-0.5" role="group" aria-label="Relevância">
            {RELEVANCIA.map((r, n) => (
              <button
                key={r}
                className={clsx(botao, item.relevancia === n && marcado)}
                onMouseDown={(e) => e.preventDefault()}
                // Clicar de novo na relevância atual tira (como na gaveta); a tecla sempre define.
                onClick={() => relevancia(item.relevancia === n ? null : n)}
                aria-pressed={item.relevancia === n}
                title={comTecla(`Relevância ${n} · ${r}`, `gaveta.relevancia-${n}`)}
              >
                <span className="size-2 rounded-full" style={{ background: `var(--rel-${n})` }} /> {r}
              </button>
            ))}
          </div>
          <button
            className={clsx(botao, item.verificado && marcado)}
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => verificar()}
            aria-pressed={item.verificado}
            title={comTecla(item.verificado ? "Tirar o verificado" : "Marcar como verificado", "gaveta.verificado")}
          >
            <CircleCheck className={clsx("size-3.5", item.verificado && "text-accent")} /> {item.verificado ? "Verificado" : "Verificar"}
          </button>
          <DicaAtalhos
            className="hidden text-white/50 lg:block"
            semTodos
            ids={[
              ["gaveta.relevancia-0", "gaveta.relevancia-3", "relevância"],
              ["gaveta.verificado", "verificado"],
              ["imagem.marcadores", "marcadores"],
              ["imagem.novo-marcador", "novo"],
            ]}
          />
        </>
      ) : (
        <>
          {item.relevancia != null && <span>Relevância: {RELEVANCIA[item.relevancia]}</span>}
          {item.verificado && <span>Verificado</span>}
        </>
      )}
      {/* No corpo da página: dentro da tela cheia o menu e a janela herdariam o texto branco. */}
      {menu &&
        createPortal(
          <Menu
            x={menu.x}
            y={menu.y}
            titulo={`Marcadores do item #${item.id}`}
            onFechar={fecharMenu}
            entradas={[
              ...marcadores.lista.map((m) => {
                const posto = item.tags.includes(m.nome);
                return {
                  id: `m-${m.nome}`,
                  rotulo: m.nome,
                  cor: m.cor,
                  tecla: m.tecla ?? undefined,
                  estado: posto ? ("todos" as const) : ("nenhum" as const),
                  dica: [m.comentario, posto ? "Clique tira" : "Clique põe"].filter(Boolean).join(" · "),
                  fazer: () => aplicar([item.id], [m.nome], posto),
                };
              }),
              ...(podeGerenciar
                ? [
                    {
                      id: "gerenciar",
                      rotulo: "Gerenciar marcadores…",
                      icone: Tag,
                      fazer: () => {
                        fecharMenu();
                        setGerenciar(true);
                      },
                    },
                  ]
                : []),
            ]}
            rodape={
              <NovoMarcador
                focar={menu.novo}
                onCriar={(nome) => {
                  fecharMenu();
                  aplicar([item.id], [nome]);
                }}
              />
            }
          />,
          document.body,
        )}
      {gerenciar && createPortal(<GerenciadorMarcadores selecionados={[]} destacado={item.id} onClose={() => setGerenciar(false)} />, document.body)}
    </div>
  );
  return { acoes, barra };
}
