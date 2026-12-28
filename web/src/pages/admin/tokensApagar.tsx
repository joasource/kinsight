// Apagar de vez tokens e registros de uso (só com o modo administrador ativo).

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { api } from "@/api/client";
import type { TokenAcesso } from "@/api/types";
import { ConfirmarAcao } from "@/components/AdminAcoes";
import { useModoAdmin } from "@/components/ModoAdmin";
import { useToast } from "@/components/ui";
import { num } from "@/lib/format";

export type Apagamento =
  | { tipo: "token"; token: TokenAcesso }
  | { tipo: "inativos"; tokens: TokenAcesso[] }
  | { tipo: "registro"; id: number }
  | { tipo: "registros"; token?: TokenAcesso; recusados?: boolean };

export const inativo = (t: TokenAcesso) => t.estado === "revogado" || t.estado === "expirado";

const registros = (n: number) => (n === 1 ? "1 registro" : `${num(n)} registros`);

function Confirmacao({ pedido, onClose }: { pedido: Apagamento; onClose: () => void }) {
  const { executar } = useModoAdmin();
  const qc = useQueryClient();
  const toast = useToast();
  const filtro =
    pedido.tipo === "token"
      ? { token: pedido.token.id }
      : pedido.tipo === "registros"
        ? { token: pedido.token?.id, recusados: pedido.recusados || undefined }
        : null;
  const { data: total } = useQuery({
    queryKey: ["tokens-uso", "total", filtro],
    queryFn: () => api.get<{ registros: number }>("/tokens/uso/total", filtro ?? {}),
    enabled: !!filtro,
    staleTime: 0,
  });
  const n = total?.registros ?? 0;

  let titulo: string, botao: string, rota: string, corpo: object, oQue: ReactNode, feito: string;
  if (pedido.tipo === "token") {
    const t = pedido.token;
    [titulo, botao, rota, corpo, feito] = ["Apagar token", "Apagar de vez", `/tokens/${t.id}/apagar`, {}, "Token apagado."];
    oQue = (
      <>
        O token <b>{t.nome}</b> some, com o que está registrado do que ele leu ({total ? registros(n) : "contando…"}).
        {!inativo(t) && <div className="mt-2 font-medium text-danger">Ele ainda não foi revogado: a chave para de funcionar na hora.</div>}
      </>
    );
  } else if (pedido.tipo === "inativos") {
    const q = pedido.tokens.length;
    [titulo, botao, rota, corpo] = ["Apagar revogados e expirados", `Apagar ${q} token(s)`, "/tokens/apagar-inativos", {}];
    feito = "Tokens apagados.";
    oQue = (
      <>
        Somem {q} token(s), com o que está registrado do que leram: <b>{pedido.tokens.map((t) => t.nome).join(", ")}</b>.
      </>
    );
  } else if (pedido.tipo === "registro") {
    [titulo, botao, rota, corpo] = ["Apagar registro", "Apagar 1 registro", "/tokens/uso/apagar", { ids: [pedido.id] }];
    feito = "Registro apagado.";
    oQue = <>Este registro some da lista do que cada token leu.</>;
  } else {
    const de = pedido.token ? (
      <>
        {" "}
        do token <b>{pedido.token.nome}</b>
      </>
    ) : pedido.recusados ? (
      " de recusas"
    ) : (
      " de todos os tokens"
    );
    [titulo, botao, rota, corpo] = ["Apagar registros", `Apagar ${registros(n)}`, "/tokens/uso/apagar", filtro ?? {}];
    feito = "Registros apagados.";
    oQue = (
      <>
        {total ? <b>{registros(n)}</b> : "Contando…"}
        {de} {n === 1 ? "some" : "somem"} da lista do que cada token leu. Os tokens continuam.
      </>
    );
  }

  return (
    <ConfirmarAcao
      titulo={titulo}
      texto={
        <>
          {oQue}
          <div className="mt-2">
            <b>É definitivo: não dá para desfazer.</b> A auditoria que fica dentro dos casos não é tocada.
          </div>
        </>
      }
      botao={botao}
      perigo
      digitar={pedido.tipo === "registros" && n > 20 ? String(n) : undefined}
      pronto={!filtro || (!!total && (pedido.tipo === "token" || n > 0))}
      onClose={onClose}
      onConfirmar={async (o) => {
        const r = await executar(() => api.post(rota, { ...corpo, ...o }));
        if (!r) return;
        toast(feito);
        qc.invalidateQueries({ queryKey: ["tokens"] });
        qc.invalidateQueries({ queryKey: ["tokens-uso"] });
      }}
    />
  );
}

export function useApagar() {
  const [pedido, setPedido] = useState<Apagamento | null>(null);
  return { apagar: setPedido, janela: pedido && <Confirmacao pedido={pedido} onClose={() => setPedido(null)} /> };
}
