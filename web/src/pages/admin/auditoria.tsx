import clsx from "clsx";
import { useQuery } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "@/api/client";
import type { Auditoria } from "@/api/types";
import { Carregando, Segmentado } from "@/components/ui";
import { BotaoAdmin, ConfirmarAcao, useAcaoAdmin } from "@/components/AdminAcoes";
import { useModoAdmin } from "@/components/ModoAdmin";
import { dataHora, dicaUtc, fusoCaso, fusoInstalacao, num } from "@/lib/format";

const ACOES: Record<string, string> = {
  login: "Entrou",
  login_falhou: "Falha de login",
  login_bloqueado: "Login bloqueado",
  ouvir: "Ouviu áudio",
  abrir_anexo: "Abriu anexo",
  revisar: "Revisou",
  revisar_lote: "Revisão em lote",
  tags: "Marcadores do item",
  marcador_criar: "Criou marcador",
  marcador_editar: "Editou marcador",
  marcador_renomear: "Renomeou marcador",
  marcador_apagar: "Apagou marcador",
  marcador_por: "Pôs marcador",
  marcador_tirar: "Tirou marcador",
  exportar: "Exportou",
  exportar_completo: "Exportação completa",
  rotular_conversa: "Rotulou conversa",
  rotular_participante: "Rotulou participante",
  rotular_conta: "Rotulou conta",
  usuario_criar: "Criou usuário",
  usuario_editar: "Editou usuário",
  usuario_desativar: "Desativou usuário",
  usuario_apagar: "Apagou usuário",
  modo_admin_entrar: "Ativou o modo administrador",
  modo_admin_sair: "Saiu do modo administrador",
  modo_admin_falhou: "Senha errada no modo administrador",
  modo_admin_motivo: "Trocou o motivo do modo administrador",
  admin_apagar: "Admin: apagou",
  admin_editar: "Admin: alterou",
  admin_desfazer: "Admin: desfez operação",
  admin_restaurar_backup: "Admin: restaurou backup",
  admin_backup: "Admin: criou backup",
  admin_apagar_backup: "Admin: apagou backup",
  admin_importar_backup: "Admin: importou backup",
  admin_apagar_registro: "Admin: apagou registro de operação",
  admin_esvaziar_lixeira: "Admin: esvaziou a lixeira",
  usuario_senha: "Redefiniu senha",
  senha_alterada: "Alterou senha",
  token_apagar: "Apagou token",
  tokens_apagar_inativos: "Apagou tokens revogados e vencidos",
  tokens_uso_apagar: "Apagou registros de uso de tokens",
  tarefa_criar: "Iniciou tarefa",
  senhas_ver: "Viu as senhas dos arquivos",
  tarefa_cancelar: "Cancelou tarefa",
  fonte_rotular: "Rotulou fonte",
  caso_criar: "Criou caso",
  caso_anexar: "Anexou caso",
  caso_arquivar: "Arquivou caso",
  caso_reativar: "Reativou caso",
  caso_configurar: "Configurou caso",
  caso_migrar_legado: "Migração da Etapa 1",
};

function ApagarAuditoria({
  escopo,
  usuario,
  acao,
  ids,
  onClose,
}: {
  escopo: "caso" | "instancia";
  usuario: string;
  acao: string;
  ids?: number[];
  onClose: () => void;
}) {
  const [de, setDe] = useState("");
  const [ate, setAte] = useState("");
  const base = escopo === "caso" ? "/admin/auditoria" : "/admin/instancia/auditoria";
  const fuso = escopo === "caso" ? fusoCaso() : fusoInstalacao();
  const filtro = ids ? { ids } : { usuario: usuario || null, acao: acao || null, de: de || null, ate: ate || null, fuso };
  const { data } = useQuery({
    queryKey: ["auditoria-contar", escopo, filtro],
    queryFn: () => api.post<{ registros: number }>(`${base}/contar`, filtro),
  });
  const executar = useAcaoAdmin();
  const n = data?.registros ?? 0;
  return (
    <ConfirmarAcao
      titulo={`Apagar registros da auditoria ${escopo === "caso" ? "do caso" : "da instância"}`}
      texto={
        <>
          {ids ? `${ids.length} registro(s) marcado(s).` : "Registros que atendem ao filtro abaixo."} Por padrão fica uma linha nova registrando a remoção
          (quantos, por quem e o motivo) e dá para desfazer em Operações. Marque <b>sem rastro</b> para não deixar nem essa linha.
        </>
      }
      botao={`Apagar ${num(n)} registro(s)`}
      perigo
      digitar={n > 20 ? String(n) : undefined}
      pronto={n > 0}
      onClose={onClose}
      onConfirmar={async (o) => {
        await executar((forcar) => api.post(`${base}/apagar`, { ...filtro, ...o, forcar }), `${num(n)} registro(s) de auditoria apagado(s).`);
      }}
    >
      {!ids && (
        <div className="grid grid-cols-2 gap-2 text-xs">
          <div className="col-span-2 text-muted">
            Usuário: <b className="text-text">{usuario || "todos"}</b> · Ação: <b className="text-text">{acao ? (ACOES[acao] ?? acao) : "todas"}</b>
          </div>
          <label className="space-y-1">
            <span className="label">De ({fuso})</span>
            <input type="date" className="input w-full" value={de} onChange={(e) => setDe(e.target.value)} />
          </label>
          <label className="space-y-1">
            <span className="label">Até, inclusive ({fuso})</span>
            <input type="date" className="input w-full" value={ate} onChange={(e) => setAte(e.target.value)} />
          </label>
        </div>
      )}
      <div className="text-sm">{data ? <b>{num(n)} registro(s) serão apagados.</b> : "Contando…"}</div>
    </ConfirmarAcao>
  );
}

export function AuditoriaTab() {
  const [usuario, setUsuario] = useState("");
  const [acao, setAcao] = useState("");
  const [escopo, setEscopo] = useState<"caso" | "instancia">("caso");
  const [sel, setSel] = useState<Set<number>>(new Set());
  const [apagar, setApagar] = useState<"filtro" | "marcados" | null>(null);
  const { ativo } = useModoAdmin();
  const { data, isLoading } = useQuery({
    queryKey: ["auditoria", escopo, usuario, acao],
    queryFn: () => api.get<Auditoria[]>(escopo === "caso" ? "/auditoria" : "/auditoria/instancia", { usuario, acao, limit: 1000 }),
  });
  useEffect(() => setSel(new Set()), [escopo, usuario, acao]);
  const fuso = escopo === "caso" ? fusoCaso() : fusoInstalacao();
  return (
    <>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Segmentado
          valor={escopo}
          onChange={setEscopo}
          opcoes={[
            { valor: "caso", rotulo: "Este caso" },
            { valor: "instancia", rotulo: "Instância (logins, usuários, casos)" },
          ]}
        />
        <input className="input w-48" placeholder="Usuário" value={usuario} onChange={(e) => setUsuario(e.target.value)} />
        <select className="input" value={acao} onChange={(e) => setAcao(e.target.value)}>
          <option value="">Todas as ações</option>
          {Object.entries(ACOES).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </select>
        <div className="flex-1" />
        {sel.size > 0 && (
          <BotaoAdmin perigo onClick={() => setApagar("marcados")}>
            <Trash2 className="size-3.5" /> Apagar marcados ({sel.size})
          </BotaoAdmin>
        )}
        <BotaoAdmin perigo onClick={() => setApagar("filtro")}>
          <Trash2 className="size-3.5" /> Apagar registros…
        </BotaoAdmin>
      </div>
      {isLoading ? (
        <Carregando />
      ) : (
        <div className="card overflow-hidden">
          <table className="w-full text-sm">
            <thead className="bg-surface-2/60 text-left">
              <tr className="[&>th]:label [&>th]:px-4 [&>th]:py-2.5">
                {ativo && (
                  <th className="w-8">
                    <input
                      type="checkbox"
                      checked={!!data?.length && sel.size === data.length}
                      onChange={(e) => setSel(e.target.checked ? new Set(data?.map((a) => a.id)) : new Set())}
                    />
                  </th>
                )}
                <th>Data/hora ({fuso})</th>
                <th>Usuário</th>
                <th>Ação</th>
                <th>Alvo</th>
                <th>Detalhes</th>
                <th>IP</th>
              </tr>
            </thead>
            <tbody>
              {data?.map((a) => (
                <tr key={a.id} className={clsx("border-t border-border/60 [&>td]:px-4 [&>td]:py-2", sel.has(a.id) && "bg-danger/5")}>
                  {ativo && (
                    <td>
                      <input
                        type="checkbox"
                        checked={sel.has(a.id)}
                        onChange={(e) => {
                          const s = new Set(sel);
                          if (e.target.checked) s.add(a.id);
                          else s.delete(a.id);
                          setSel(s);
                        }}
                      />
                    </td>
                  )}
                  <td className="whitespace-nowrap font-mono text-xs" title={dicaUtc(a.ts)}>
                    {dataHora(a.ts, true, fuso)}
                  </td>
                  <td className="font-mono text-xs">{a.usuario}</td>
                  <td className={clsx(a.acao.includes("falhou") || a.acao.includes("bloqueado") ? "text-danger" : "")}>{ACOES[a.acao] ?? a.acao}</td>
                  <td className="max-w-48 truncate text-xs text-muted">{a.alvo}</td>
                  <td className="max-w-md truncate font-mono text-[0.6875rem] text-faint" title={a.detalhes ?? ""}>
                    {a.detalhes}
                  </td>
                  <td className="font-mono text-xs text-muted">{a.ip}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {apagar && (
        <ApagarAuditoria
          escopo={escopo}
          usuario={usuario}
          acao={acao}
          ids={apagar === "marcados" ? [...sel] : undefined}
          onClose={() => {
            setApagar(null);
            setSel(new Set());
          }}
        />
      )}
    </>
  );
}
