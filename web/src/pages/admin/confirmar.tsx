// Confirmação das ações do administrador, comum às abas Produtos e Dados.

import { useState, type ReactNode } from "react";
import { api } from "@/api/client";
import type { ResultadoAcao } from "@/api/types";
import { ConfirmarAcao, useAcaoAdmin } from "@/components/AdminAcoes";
import { useModoAdmin, type OpcoesAcao } from "@/components/ModoAdmin";

/** Confirmação genérica: monta o corpo com motivo/sem rastro e chama a rota com "forçar" quando preciso. */
export function useConfirmar() {
  const acao = useAcaoAdmin();
  const { ativo, pedirAtivacao } = useModoAdmin();
  const [pedido, setPedido] = useState<{
    titulo: string;
    texto: ReactNode;
    botao: string;
    perigo?: boolean;
    digitar?: string;
    rota: string;
    corpo?: Record<string, unknown>;
    msg: string;
    metodo?: "post" | "patch";
    extra?: ReactNode;
  } | null>(null);
  const abrir = (p: NonNullable<typeof pedido>) => (ativo ? setPedido(p) : pedirAtivacao());
  const modal = pedido && (
    <ConfirmarAcao
      titulo={pedido.titulo}
      texto={pedido.texto}
      botao={pedido.botao}
      perigo={pedido.perigo}
      digitar={pedido.digitar}
      onClose={() => setPedido(null)}
      onConfirmar={async (o: OpcoesAcao) => {
        const f = pedido.metodo === "patch" ? api.patch : api.post;
        await acao((forcar) => f<ResultadoAcao>(pedido.rota, { ...pedido.corpo, ...o, forcar }), pedido.msg);
      }}
    >
      {pedido.extra}
    </ConfirmarAcao>
  );
  return { abrir, modal };
}
