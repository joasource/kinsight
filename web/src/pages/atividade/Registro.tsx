import { Copy, ExternalLink, Info, MapPin } from "lucide-react";
import { Link } from "react-router-dom";
import type { RegistroAtividade } from "@/api/types";
import { MenuMarcadores } from "@/components/AcoesLote";
import { ChipsMarcadores } from "@/components/Marcadores";
import { Carregando, RelBadge, useToast } from "@/components/ui";
import { copiarTexto } from "@/lib/copiar";
import { diaExtenso } from "@/pages/calendario/dias";
import { SeloOrigem } from "@/pages/emails/Lista";
import { useDetalhe } from "@/pages/analise/Item";
import { GRUPOS } from "./Linha";

function Campo({ rotulo, children }: { rotulo: string; children: React.ReactNode }) {
  if (children == null || children === "" || children === false) return null;
  return (
    <div className="flex gap-2 text-sm">
      <span className="w-28 shrink-0 text-faint">{rotulo}</span>
      <span className="min-w-0 break-words">{children}</span>
    </div>
  );
}

/** O endereço de um lugar consultado, só como texto copiável: abrir o mapa de fora denunciaria a investigação. */
export const enderecoDoLugar = (lat: number, lon: number) => `https://www.google.com/maps/@${lat},${lon},17z`;

function Copiavel({ valor, rotulo }: { valor: string; rotulo: string }) {
  const toast = useToast();
  return (
    <>
      <span className="break-all font-mono text-xs">{valor}</span>{" "}
      <button className="text-accent" aria-label={`Copiar ${rotulo}`} onClick={() => void copiarTexto(valor).then(() => toast(`${rotulo} copiado`))}>
        <Copy className="inline size-3" />
      </button>
    </>
  );
}

/** O registro aberto: quando (fuso do caso), produto e grupo, o texto inteiro, o endereço (só texto), o lugar consultado e a origem. */
export default function Registro({
  r,
  podeEditar,
  onTirar,
  onInfo,
}: {
  r: RegistroAtividade;
  podeEditar: boolean;
  onTirar: (nome: string) => void;
  onInfo: () => void;
}) {
  const { data: d, isLoading } = useDetalhe(r.id);
  const origem = ((d?.detalhes?.origem ?? []) as { arquivo?: string }[]).map((o) => o.arquivo).filter(Boolean);
  const m = (d?.detalhes?.atividade ?? {}) as { acao?: string; canal?: string; detalhes?: string[]; com_e_sem_porque?: boolean };
  return (
    <article className="min-h-0 flex-1 space-y-3 overflow-y-auto p-4" aria-label="Registro aberto">
      <header className="space-y-2">
        <h2 className="break-words text-lg font-semibold">{r.titulo}</h2>
        <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted">
          <span title={r.ts_utc ? `${r.ts_utc} (UTC)` : undefined} data-testid="registro-quando">
            {r.dia ? `${diaExtenso(r.dia)}, ${r.hora}` : "sem data"}
          </span>
          {r.apagado && <SeloOrigem tom="perigo">apagado</SeloOrigem>}
          <span>· item #{r.id}</span>
          <RelBadge n={r.relevancia ?? r.relevancia_ia} compacto />
          <ChipsMarcadores nomes={r.marcadores} onTirar={podeEditar ? onTirar : undefined} />
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <MenuMarcadores ids={[r.id]} desligado={!podeEditar} dica="Põe ou tira marcadores deste registro" />
          <Link className="btn btn-ghost px-2 py-1 text-xs text-accent" to={`/analise?conteudo=atividade&audio=${r.id}`}>
            <ExternalLink className="size-3.5" /> Abrir na Análise
          </Link>
          <button className="btn btn-ghost px-2 py-1 text-xs" onClick={onInfo}>
            <Info className="size-3.5" /> Informações do item
          </button>
        </div>
      </header>
      <div className="space-y-1.5">
        <Campo rotulo="Produto">{r.produto}</Campo>
        <Campo rotulo="Grupo">{r.grupo ? (GRUPOS[r.grupo] ?? r.grupo) : null}</Campo>
        <Campo rotulo="Ação original">{m.acao}</Campo>
        <Campo rotulo="Endereço">{r.url && <Copiavel valor={r.url} rotulo="O endereço" />}</Campo>
        <Campo rotulo="Domínio">{r.dominio}</Campo>
        <Campo rotulo="Canal">{m.canal}</Campo>
        <Campo rotulo="Detalhes do Google">{m.detalhes?.join(", ")}</Campo>
        <Campo rotulo="Registros iguais">{r.vezes ? `${r.vezes} vezes no mesmo arquivo` : null}</Campo>
        <Campo rotulo="No HTML original">
          {m.com_e_sem_porque ? "O registro aparece com e sem a explicação “Why is this here?”; conta como um só." : null}
        </Campo>
      </div>
      {r.lugar && (
        <section className="space-y-1 rounded-lg border border-border p-3" aria-label="Lugar consultado" data-testid="registro-lugar">
          <div className="flex items-center gap-1 text-sm font-medium">
            <MapPin className="size-4 text-accent" /> Lugar consultado
          </div>
          <div className="text-sm">{r.titulo}</div>
          <div className="font-mono text-xs">
            {r.lugar.lat}, {r.lugar.lon}
          </div>
          <div className="text-xs">
            <Copiavel valor={enderecoDoLugar(r.lugar.lat, r.lugar.lon)} rotulo="O endereço do mapa" />
          </div>
          <div className="text-xs text-warn">Lugar que foi consultado no Maps; não é a localização do aparelho.</div>
        </section>
      )}
      {isLoading ? (
        <Carregando />
      ) : (
        d?.texto && (
          <div className="whitespace-pre-wrap break-words text-sm leading-relaxed" data-testid="registro-texto">
            {d.texto}
          </div>
        )
      )}
      {origem.length > 0 && <p className="break-all text-xs text-faint">Lido de: {origem.join("; ")}</p>}
    </article>
  );
}
