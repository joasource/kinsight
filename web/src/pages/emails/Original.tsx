import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { api, urlEml } from "@/api/client";
import type { MensagemEmail, OriginalEmail } from "@/api/types";
import { Modal } from "@/components/ui";
import { num, tamanho } from "@/lib/format";
import { emPacote } from "@/lib/pacote";

/**
 * O e-mail como veio. O HTML já chega higienizado do servidor (sem script, sem imagem remota, `cid:` como `data:`) e
 * ainda roda num iframe com `sandbox` vazio: sem script, sem formulário, sem navegação, sem mesma origem. A CSP do
 * documento (`default-src 'none'`) é a terceira trava.
 */
/** De onde se baixa o .eml: a rota da API ou, no Caso portátil, o arquivo copiado ao lado da página (o campo ``eml`` só existe lá;
 * o ``<a>`` não passa pelo adaptador). Null: não há o que baixar. */
export function hrefDoEml(m: MensagemEmail): string | null {
  if (emPacote()) return (m as MensagemEmail & { eml?: string | null }).eml ?? null;
  return m.tem_original && !m.relatorio_cellebrite ? urlEml(m.id) : null;
}

export default function Original({ m, modo, onClose }: { m: MensagemEmail; modo: "html" | "cabecalhos"; onClose: () => void }) {
  const q = useQuery({
    queryKey: ["email-original", m.id],
    queryFn: () => api.get<OriginalEmail>(`/emails/${m.id}/original`),
    staleTime: Infinity,
    retry: false,
  });
  const o = q.data;
  const hrefEml = hrefDoEml(m);
  return (
    <Modal titulo={modo === "html" ? "Original (HTML)" : "Cabeçalhos completos"} onClose={onClose} largura="max-w-4xl">
      {q.isPending && <div className="text-sm text-faint">Abrindo e conferindo o SHA-256…</div>}
      {q.isError && <div className="text-sm text-danger">{(q.error as Error).message}</div>}
      {o && (
        <div className="space-y-3">
          <div className="space-y-1 text-xs text-muted">
            <div>
              SHA-256 conferido: <span className="break-all font-mono">{o.sha256}</span> · {tamanho(o.tamanho)}
            </div>
            {!emPacote() && <div>A primeira abertura de cada e-mail nesta sessão fica na auditoria do caso; cada download também.</div>}
          </div>
          {modo === "html" &&
            (o.tem_html && o.html ? (
              <>
                <div className="text-xs text-muted">
                  Imagens remotas bloqueadas: {num(o.imagens_bloqueadas)} · imagens do próprio e-mail: {num(o.imagens_embutidas)}. Links não abrem; o endereço
                  aparece ao pousar o mouse.
                </div>
                <iframe
                  title="Original do e-mail"
                  sandbox=""
                  referrerPolicy="no-referrer"
                  srcDoc={o.html}
                  className="h-[60dvh] w-full rounded-lg border border-border bg-white"
                />
              </>
            ) : (
              <div className="text-sm italic text-faint">Este e-mail não tem parte HTML: o texto mostrado no fio é o original.</div>
            ))}
          {modo === "cabecalhos" && (
            <dl className="grid grid-cols-[10rem_1fr] gap-x-3 gap-y-1 font-mono text-xs">
              {o.cabecalhos.map(([nome, valor], i) => (
                <div key={i} className="contents">
                  <dt className="text-faint">{nome}</dt>
                  <dd className="break-all">{valor}</dd>
                </div>
              ))}
            </dl>
          )}
          {hrefEml && (
            <a
              className="btn inline-flex px-2 py-1 text-xs"
              href={hrefEml}
              target={emPacote() ? "_blank" : undefined} // do disco o navegador ignora o download e sairia da página

              download
              title={
                emPacote()
                  ? "O .eml byte a byte, copiado para o pacote com o SHA-256 conferido"
                  : "O arquivo .eml byte a byte, conferido pelo SHA-256 (fica na auditoria)"
              }
            >
              <Download className="size-3.5" /> Baixar .eml
            </a>
          )}
        </div>
      )}
    </Modal>
  );
}
