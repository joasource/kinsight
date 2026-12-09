import { Component, Suspense, type ReactNode } from "react";
import { useLocation } from "react-router-dom";
import { RotateCcw } from "lucide-react";
import { Carregando } from "./ui";

class FalhaDaPagina extends Component<{ chave: string; children: ReactNode }, { erro: boolean; chave: string }> {
  state = { erro: false, chave: this.props.chave };

  static getDerivedStateFromError() {
    return { erro: true };
  }

  // Ir para outra página tira o aviso.
  static getDerivedStateFromProps(props: { chave: string }, state: { erro: boolean; chave: string }) {
    return props.chave !== state.chave ? { erro: false, chave: props.chave } : null;
  }

  render() {
    if (!this.state.erro) return this.props.children;
    return (
      <div className="flex h-full flex-col items-center justify-center gap-3 px-4 text-center">
        <div className="text-sm font-medium">Não foi possível abrir esta página.</div>
        <div className="max-w-md text-sm text-muted">Confira a conexão com o servidor. Se o kinsight acabou de ser atualizado, recarregar resolve.</div>
        <button className="btn" onClick={() => location.reload()}>
          <RotateCcw className="size-4" /> Recarregar
        </button>
      </div>
    );
  }
}

/** Onde a página da rota aparece nas molduras (Layout e LayoutAbas). As páginas carregam sob demanda (App.tsx):
 * enquanto o código chega, só o conteúdo mostra "Carregando…", e uma falha mostra o aviso em vez da tela em branco. */
export default function ConteudoDaRota({ children }: { children: ReactNode }) {
  return (
    <FalhaDaPagina chave={useLocation().pathname}>
      <Suspense fallback={<Carregando tela />}>{children}</Suspense>
    </FalhaDaPagina>
  );
}
