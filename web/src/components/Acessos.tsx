import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import type { AcessoCaso, AcessoUsuario, NivelAcesso } from "@/api/types";
import { Carregando, Modal, Segmentado, useToast } from "@/components/ui";
import { useCaso } from "@/lib/caso";
import { dataHora, fusoInstalacao } from "@/lib/format";

type Valor = NivelAcesso | "nenhum";

const OPCOES: { valor: Valor; rotulo: string }[] = [
  { valor: "nenhum", rotulo: "Sem acesso" },
  { valor: "leitura", rotulo: "Leitura" },
  { valor: "escrita", rotulo: "Escrita" },
];

function concedido(por: string | null, em: string | null) {
  if (!em) return null;
  return `liberado por ${por ?? "—"} em ${dataHora(em, false, fusoInstalacao())}`;
}

/** Concede, altera ou retira o acesso e atualiza as listas que dependem dele. */
function useMudarAcesso() {
  const qc = useQueryClient();
  const toast = useToast();
  const { recarregar } = useCaso();
  return useMutation({
    mutationFn: ({ uid, slug, nivel }: { uid: number; slug: string; nivel: Valor }) =>
      api.put(`/usuarios/${uid}/acessos/${slug}`, { nivel: nivel === "nenhum" ? null : nivel }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["acessos-usuario"] });
      qc.invalidateQueries({ queryKey: ["acessos-caso"] });
      qc.invalidateQueries({ queryKey: ["usuarios"] });
      recarregar();
      toast("Acesso atualizado.");
    },
    onError: (e) => toast(e instanceof Error ? e.message : "Erro", "erro"),
  });
}

/** Admin → Usuários: os casos da instância e o acesso do usuário a cada um. */
export function AcessosUsuario({ uid, login, onClose }: { uid: number; login: string; onClose: () => void }) {
  const { data, isLoading } = useQuery({
    queryKey: ["acessos-usuario", uid],
    queryFn: () => api.get<AcessoUsuario[]>(`/usuarios/${uid}/acessos`),
  });
  const mudar = useMudarAcesso();
  return (
    <Modal titulo={`Casos de ${login}`} onClose={onClose} largura="max-w-2xl">
      <div className="mb-3 text-sm text-muted">
        Sem acesso, o caso nem aparece para o usuário. <b className="text-text">Leitura</b> permite consultar, ouvir e exportar.{" "}
        <b className="text-text">Escrita</b> permite também revisar, rotular, importar e lançar tarefas. A mudança vale na hora e fica na auditoria da
        instância.
      </div>
      {isLoading ? (
        <Carregando />
      ) : !data?.length ? (
        <div className="text-sm text-muted">Nenhum caso na instância.</div>
      ) : (
        <div className="divide-y divide-border/60 rounded-xl border border-border">
          {data.map((c) => (
            <div key={c.slug} className="flex items-center gap-3 px-4 py-2.5">
              <div className="min-w-0 flex-1">
                <div className="truncate text-sm font-medium">
                  {c.nome} {c.arquivado && <span className="chip ml-1">arquivado</span>}
                </div>
                <div className="truncate text-xs text-faint">
                  <span className="font-mono">{c.slug}</span>
                  {c.nivel && ` · ${concedido(c.concedido_por, c.concedido_em)}`}
                </div>
              </div>
              <Segmentado<Valor>
                valor={c.nivel ?? "nenhum"}
                opcoes={OPCOES}
                onChange={(nivel) => nivel !== (c.nivel ?? "nenhum") && mudar.mutate({ uid, slug: c.slug, nivel })}
              />
            </div>
          ))}
        </div>
      )}
    </Modal>
  );
}

/** Configurações do caso (admin): quem acessa o caso aberto, e como. */
export function AcessosCaso({ slug }: { slug: string }) {
  const { data, isLoading } = useQuery({
    queryKey: ["acessos-caso", slug],
    queryFn: () => api.get<AcessoCaso[]>(`/casos/${slug}/acessos`),
  });
  const mudar = useMudarAcesso();
  return (
    <div className="card p-6">
      <div className="font-semibold">Quem acessa este caso</div>
      <div className="mt-1 text-sm text-muted">
        Administradores acessam todos os casos. Os demais usuários só enxergam o caso se receberem leitura ou escrita aqui (ou em Administração → Usuários).
      </div>
      {isLoading ? (
        <Carregando />
      ) : (
        <div className="mt-4 divide-y divide-border/60 rounded-xl border border-border">
          {data?.map((u) => (
            <div key={u.id} className="flex items-center gap-3 px-4 py-2.5">
              <div className="min-w-0 flex-1">
                <div className="truncate text-sm font-medium">
                  {u.nome || u.login}
                  {!u.ativo && <span className="chip ml-2 text-danger">desativado</span>}
                </div>
                <div className="truncate text-xs text-faint">
                  <span className="font-mono">{u.login}</span>
                  {u.nivel && u.nivel !== "admin" && ` · ${concedido(u.concedido_por, u.concedido_em)}`}
                </div>
              </div>
              {u.nivel === "admin" ? (
                <span className="chip text-accent">administrador · acesso total</span>
              ) : (
                <Segmentado<Valor>
                  valor={u.nivel ?? "nenhum"}
                  opcoes={OPCOES}
                  onChange={(nivel) => nivel !== (u.nivel ?? "nenhum") && mudar.mutate({ uid: u.id, slug, nivel })}
                />
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
