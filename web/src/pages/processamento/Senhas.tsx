// Senha manual para arquivo protegido por senha (PDF, Office): em massa, em todos os protegidos do caso.
import { useState } from "react";
import { KeyRound } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { previaDe } from "@/api/client";
import { Carregando, Erro, Modal } from "@/components/ui";
import { num } from "@/lib/format";
import { useOperacao } from "./comum";

function senhasDoTexto(texto: string): string[] {
  return [
    ...new Set(
      texto
        .split("\n")
        .map((s) => s.trim())
        .filter(Boolean),
    ),
  ];
}

export function InformarSenhas({ onClose }: { onClose: () => void }) {
  const [texto, setTexto] = useState("");
  // gcTime 0: a contagem muda a cada rodada, nunca mostrar a de uma abertura anterior
  const previa = useQuery({
    queryKey: ["previa", "aplicar_senha", "caso"],
    queryFn: () => previaDe("aplicar_senha", { senhas: ["x"] }),
    gcTime: 0,
  });
  const operacao = useOperacao();
  const senhas = senhasDoTexto(texto);
  const r = previa.data;
  return (
    <Modal titulo="Informar senha dos arquivos protegidos" onClose={onClose}>
      <p className="text-sm text-muted">
        Uma senha por linha. Cada arquivo protegido do caso ainda sem senha conhecida é testado com todas; a que abrir entra no catálogo do caso (testada de
        graça nos próximos) e, sendo PDF, o texto já sai lido nesta mesma rodada.
      </p>
      {previa.isLoading && <Carregando texto="Contando os arquivos protegidos…" />}
      {previa.error && <Erro erro={previa.error} />}
      {r && (
        <div className="mt-3 rounded-lg bg-surface-2 p-3 text-sm" data-testid="previa-senhas">
          {r.protegidos ? (
            <>
              <b>{num(r.protegidos)}</b> arquivo(s) protegido(s) por senha, ainda sem senha conhecida
            </>
          ) : (
            "Nenhum arquivo do caso está protegido por senha sem uma já conhecida."
          )}
        </div>
      )}
      <textarea
        className="input mt-3 min-h-28 w-full font-mono text-sm"
        placeholder={"uma senha por linha\n1234\nsenha-do-cofre"}
        value={texto}
        onChange={(e) => setTexto(e.target.value)}
        autoFocus
      />
      <div className="mt-4 flex justify-end gap-2">
        <button className="btn" onClick={onClose}>
          Cancelar
        </button>
        <button
          className="btn btn-primary"
          disabled={!senhas.length || !r?.protegidos || operacao.isPending}
          onClick={() => operacao.mutate({ operacao: "aplicar_senha", parametros: { senhas } }, { onSuccess: onClose })}
        >
          <KeyRound className="size-4" /> Testar {senhas.length > 1 ? `${senhas.length} senhas` : "senha"}
        </button>
      </div>
    </Modal>
  );
}
