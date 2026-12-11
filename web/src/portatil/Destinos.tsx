import { urlDoFio } from "@/lib/emails";
import { useEffect, useState } from "react";
import { Link, Navigate, useLocation, useNavigate, useParams } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import { carregar } from "./adaptador";
import { localizar } from "./emails";
import { lerManifesto, temModulo } from "./manifesto";

// Para onde levam os links dos blocos do Painel (que apontam para páginas da interface). O leitor de conversas é uma
// página à parte, aberta por endereço com `#conversa=<id>&item=<id>`; o que o pacote não tem diz "não incluído".

/** O pacote leva o leitor de conversas (módulo Conversas)? Sem ele ("só mídias"), os itens abrem no Explorador. */
export const temLeitor = () => !!lerManifesto()?.modulos.some((x) => x.chave === "conversas" && x.presente);

/** O endereço do leitor de conversas, na conversa e no item pedidos (sem o leitor, o item no Explorador). */
export const enderecoLeitor = (conversa: number | string, item?: number | string | null) =>
  ehConversaDeAcervo(lerManifesto(), String(conversa))
    ? `#${urlDoAcervoNoPacote(String(conversa), item ? String(item) : null)}`
    : temLeitor()
      ? `conversas.html#conversa=${conversa}${item ? `&item=${item}` : ""}`
      : item
        ? `#/explorador?audio=${item}`
        : "#/explorador";

/** A conversa de um item citado por algum módulo: o mapa que cada um grava em `/portatil/item-conversa/<módulo>` ou,
 * nos dados da Síntese lidos sob demanda, o tema (cada item traz a conversa), o fio e o dossiê (todo item citado é da
 * conversa do dossiê). */
export function conversaDoItem(item: number | string): number | null {
  const dados = window.K?.dados ?? {};
  const id = Number(item);
  for (const [k, v] of Object.entries(dados)) {
    if (k.startsWith("/portatil/item-conversa/") && (v as Record<string, number>)[String(item)]) return (v as Record<string, number>)[String(item)];
    if (k.startsWith("/sintese/temas/")) {
      const a = (v as { audios?: { id: number; conversa_id: number | null }[] }).audios?.find((x) => x.id === id);
      if (a?.conversa_id) return a.conversa_id;
    }
    if (k === "/sintese/fios") {
      const f = (v as { itens: { conversa_id: number; audio_inicio: number | null; audios: number[] }[] }).itens.find(
        (x) => x.audio_inicio === id || x.audios.includes(id),
      );
      if (f) return f.conversa_id;
    }
    if (k.startsWith("/sintese/dossies/") && (v as { audios?: Record<string, unknown> }).audios?.[String(item)]) return Number(k.split("/").pop());
  }
  return null;
}

function IrParaLeitor({ href }: { href: string }) {
  window.location.replace(href);
  return <div className="card p-6 text-sm text-muted">Abrindo as conversas…</div>;
}

/** A conversa é de acervo neste pacote? Pacote anterior não traz a lista: nenhuma. */
export function ehConversaDeAcervo(m: { conversas_acervo?: number[] } | null, id: string | undefined): boolean {
  return !!id && !!m?.conversas_acervo?.includes(Number(id));
}

/** Onde ver o item de acervo no pacote: o Explorador, na conversa e no item. */
export function urlDoAcervoNoPacote(conversa: string, item: string | null): string {
  const q = new URLSearchParams({ conversas: conversa });
  if (item) q.set("audio", item);
  return `/explorador?${q}`;
}

export function Conversa() {
  const { id } = useParams();
  const item = new URLSearchParams(useLocation().search).get("audio");
  const nav = useNavigate();
  // O e-mail não é conversa: com o módulo E-mails, o link antigo (`/conversas/<id>?audio=<item>`) leva ao fio.
  const comEmails = temModulo(lerManifesto(), "emails");
  const [procurando, setProcurando] = useState(comEmails);
  useEffect(() => {
    if (!comEmails) return;
    let cancelado = false;
    void localizar({ carregar }, item ? Number(item) : null, item ? null : Number(id)).then((r) => {
      if (cancelado) return;
      if (r) nav(urlDoFio(r.fio, r.conta_id), { replace: true });
      else setProcurando(false);
    });
    return () => {
      cancelado = true;
    };
  }, [comEmails, item, id, nav]);
  if (procurando) return <div className="card p-6 text-sm text-muted">Abrindo o e-mail…</div>;
  // Acervo (Drive, Fotos, Notas…) não é conversa e o leitor não o tem: o link vai para o Explorador, no item.
  if (ehConversaDeAcervo(lerManifesto(), id)) return <Navigate to={urlDoAcervoNoPacote(id ?? "", item)} replace />;
  if (!temLeitor()) return item ? <Navigate to={`/explorador?audio=${item}`} replace /> : <NaoIncluido />;
  return <IrParaLeitor href={enderecoLeitor(id ?? "", item)} />;
}

/** `/explorar?audio=N` (item citado num bloco): abre a conversa do item; sem ela, não incluído. */
export function Explorar() {
  const p = new URLSearchParams(useLocation().search);
  const audio = p.get("audio");
  const conversa = audio ? conversaDoItem(audio) : null;
  if (audio && !temLeitor()) return <Navigate to={`/explorador?audio=${audio}`} replace />;
  if (audio && conversa) return <IrParaLeitor href={enderecoLeitor(conversa, audio)} />;
  return <NaoIncluido />;
}

export function NaoIncluido() {
  const { pathname } = useLocation();
  return (
    <div className="card mx-auto max-w-xl space-y-3 p-6 text-sm" role="status">
      <h1 className="text-lg font-semibold">Não incluído neste pacote</h1>
      <p className="text-muted">
        <code>{pathname}</code> é uma página da interface do kinsight que este pacote não leva. Os módulos presentes estão no menu.
      </p>
      <Link to="/" className="btn inline-flex">
        <ArrowLeft className="size-4" /> Voltar ao início
      </Link>
    </div>
  );
}
