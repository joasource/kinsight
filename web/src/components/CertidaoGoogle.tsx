import { useMutation, useQuery } from "@tanstack/react-query";
import { ClipboardCopy, FileText, RefreshCw } from "lucide-react";
import { useMemo, useState } from "react";
import { api } from "@/api/client";
import type { CertidaoGoogle as Certidao, RetornosGoogle } from "@/api/types";
import { Carregando, Erro, Modal, useToast } from "@/components/ui";
import { fusos } from "@/pages/Casos";
import { htmlDoTexto } from "@/lib/certidao";
import { copiarTabela, copiarTexto } from "@/lib/copiar";
import { fusoCaso } from "@/lib/format";
import { usePreferencia } from "@/lib/preferencias";

type Fuso = "original" | "caso" | "outro";

function Campo({ rotulo, valor, mudar, dica }: { rotulo: string; valor: string; mudar: (v: string) => void; dica?: string }) {
  return (
    <label className="block text-xs text-muted">
      {rotulo}
      <input className="input mt-1 w-full" value={valor} placeholder={dica} maxLength={200} onChange={(e) => mudar(e.target.value)} />
    </label>
  );
}

/** Certidão de recebimento do retorno de dados cadastrais do Google: o analista escolhe os ofícios, quem certifica,
 *  a data e o meio do recebimento e o fuso do período; gera o texto, ajusta na caixa e copia (texto simples ou para o
 *  Word). Gerar de novo nunca descarta a edição sem perguntar. */
export function CertidaoGoogle({ inicial, onClose }: { inicial?: number[]; onClose: () => void }) {
  const toast = useToast();
  const { data, error, isLoading } = useQuery({ queryKey: ["google-retornos"], queryFn: () => api.get<RetornosGoogle>("/google/retornos") });
  const [marcados, setMarcados] = useState<number[] | null>(inicial ?? null);
  // Na ordem dos ofícios, como a certidão os lista (OF-9 antes de OF-10).
  const oficios = useMemo(() => [...(data?.retornos ?? [])].sort((a, b) => a.rotulo.localeCompare(b.rotulo, "pt-BR", { numeric: true })), [data]);
  const escolhidos = useMemo(() => marcados ?? data?.retornos.map((o) => o.id) ?? [], [marcados, data]);
  const [nome, setNome] = usePreferencia("certidao.nome");
  const [cargo, setCargo] = usePreferencia("certidao.cargo");
  const [matricula, setMatricula] = usePreferencia("certidao.matricula");
  const [lotacao, setLotacao] = usePreferencia("certidao.lotacao");
  const [cidade, setCidade] = usePreferencia("certidao.cidade");
  const [recebimento, setRecebimento] = useState("");
  const [meio, setMeio] = useState("");
  const [fuso, setFuso] = useState<Fuso>("original");
  const doCaso = fusoCaso();
  const [outro, setOutro] = useState(doCaso === "America/Sao_Paulo" ? "America/Manaus" : "America/Sao_Paulo");
  const [texto, setTexto] = useState("");
  const [gerado, setGerado] = useState("");
  const [pedidoGerado, setPedidoGerado] = useState("");
  const [confirmar, setConfirmar] = useState(false);

  const pedido = {
    retornos: escolhidos,
    fuso: fuso === "original" ? null : fuso === "caso" ? doCaso : outro,
    recebimento: recebimento || null,
    meio: meio.trim() || null,
    certificante: { nome, cargo, matricula, lotacao, cidade },
  };
  const chave = JSON.stringify(pedido);
  const editado = texto !== gerado;
  const gerar = useMutation({
    mutationFn: () => api.post<Certidao>("/google/retornos/certidao", pedido),
    onSuccess: (r) => {
      setTexto(r.texto);
      setGerado(r.texto);
      setPedidoGerado(chave);
      setConfirmar(false);
    },
  });
  const pedirGerar = () => (editado && texto ? setConfirmar(true) : gerar.mutate());

  const alternar = (id: number) => setMarcados(escolhidos.includes(id) ? escolhidos.filter((x) => x !== id) : [...escolhidos, id]);
  // Copiar direto no clique: fora de https o comando de copiar só vale dentro do gesto do usuário.
  const copiar = (word: boolean) =>
    (word ? copiarTabela(htmlDoTexto(texto), texto) : copiarTexto(texto)).then((ok) =>
      toast(
        ok ? (word ? "Copiado para colar no Word." : "Texto copiado.") : "O navegador não deixou copiar: selecione o texto e use Ctrl+C.",
        ok ? "ok" : "erro",
      ),
    );

  return (
    <Modal titulo="Certidão de recebimento" onClose={onClose} largura="max-w-3xl">
      {error ? (
        <Erro erro={error} />
      ) : isLoading || !data ? (
        <Carregando />
      ) : (
        <div className="space-y-4 text-sm" data-testid="certidao-google">
          <fieldset>
            <legend className="mb-1 text-xs font-medium text-muted">Ofícios incluídos</legend>
            <div className="grid gap-1 sm:grid-cols-2">
              {oficios.map((o) => (
                <label key={o.id} className="flex items-start gap-2 break-words">
                  <input type="checkbox" className="mt-0.5" checked={escolhidos.includes(o.id)} onChange={() => alternar(o.id)} />
                  <span>
                    {o.rotulo}
                    {!o.rotulo.includes(o.ref_interna) && <span className="text-xs text-muted"> (ref. {o.ref_interna})</span>}
                  </span>
                </label>
              ))}
            </div>
          </fieldset>
          <fieldset className="grid gap-2 sm:grid-cols-2">
            <legend className="mb-1 text-xs font-medium text-muted">Quem certifica (lembrado para as próximas)</legend>
            <Campo rotulo="Nome" valor={nome} mudar={setNome} />
            <Campo rotulo="Cargo" valor={cargo} mudar={setCargo} />
            <Campo rotulo="Matrícula" valor={matricula} mudar={setMatricula} />
            <Campo rotulo="Lotação" valor={lotacao} mudar={setLotacao} />
            <Campo rotulo="Cidade" valor={cidade} mudar={setCidade} />
          </fieldset>
          <fieldset className="grid gap-2 sm:grid-cols-2">
            <legend className="mb-1 text-xs font-medium text-muted">Recebimento</legend>
            <label className="block text-xs text-muted">
              Data (vazio = a da carta mais recente)
              <input type="date" className="input mt-1 w-full" value={recebimento} onChange={(e) => setRecebimento(e.target.value)} />
            </label>
            <Campo rotulo="Meio" valor={meio} mudar={setMeio} dica="plataforma LERS (Law Enforcement Request System) da Google LLC" />
          </fieldset>
          <fieldset>
            <legend className="mb-1 text-xs font-medium text-muted">Datas e período</legend>
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
              <label className="flex items-center gap-1.5">
                <input type="radio" name="fuso-certidao" checked={fuso === "original"} onChange={() => setFuso("original")} /> Original (UTC, como no resumo do
                Google)
              </label>
              <label className="flex items-center gap-1.5">
                <input type="radio" name="fuso-certidao" checked={fuso === "caso"} onChange={() => setFuso("caso")} /> Fuso do caso ({doCaso})
              </label>
              <label className="flex items-center gap-1.5">
                <input type="radio" name="fuso-certidao" checked={fuso === "outro"} onChange={() => setFuso("outro")} /> Outro
              </label>
              {fuso === "outro" && (
                <select className="input max-w-full" value={outro} onChange={(e) => setOutro(e.target.value)} aria-label="Fuso">
                  {fusos().map((f) => (
                    <option key={f} value={f}>
                      {f}
                    </option>
                  ))}
                </select>
              )}
            </div>
          </fieldset>
          <div className="flex flex-wrap items-center gap-2">
            <button type="button" className="btn btn-primary" disabled={!escolhidos.length || gerar.isPending} onClick={pedirGerar}>
              {gerado ? <RefreshCw className="size-4" /> : <FileText className="size-4" />} {gerado ? "Gerar de novo" : "Gerar texto"}
            </button>
            {gerado && pedidoGerado !== chave && <span className="text-xs text-warn">As escolhas mudaram depois do texto gerado.</span>}
            {!escolhidos.length && <span className="text-xs text-warn">Marque ao menos um ofício.</span>}
          </div>
          {confirmar && (
            <div className="flex flex-wrap items-center gap-2 rounded-xl border border-warn/40 p-3 text-xs">
              O texto foi editado; gerar de novo substitui a edição.
              <button type="button" className="btn btn-primary" onClick={() => gerar.mutate()}>
                Substituir
              </button>
              <button type="button" className="btn" onClick={() => setConfirmar(false)}>
                Manter a edição
              </button>
            </div>
          )}
          {gerar.error && <Erro erro={gerar.error} />}
          {gerado && (
            <>
              <textarea
                className="input h-80 w-full font-mono text-xs leading-relaxed"
                value={texto}
                onChange={(e) => setTexto(e.target.value)}
                aria-label="Texto da certidão"
                spellCheck={false}
              />
              <div className="flex flex-wrap gap-2">
                <button type="button" className="btn" onClick={() => copiar(false)}>
                  <ClipboardCopy className="size-4" /> Copiar texto
                </button>
                <button type="button" className="btn" onClick={() => copiar(true)}>
                  <ClipboardCopy className="size-4" /> Copiar para o Word
                </button>
                <span className="self-center text-xs text-muted">Confira o texto antes de usar; marcas entre [ ] são o que o kinsight não sabe.</span>
              </div>
            </>
          )}
        </div>
      )}
    </Modal>
  );
}
