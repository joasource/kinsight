import { useQuery } from "@tanstack/react-query";
import { BookUser, Phone, PhoneIncoming, PhoneOutgoing, Trash2 } from "lucide-react";
import { type ReactNode, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "@/api/client";
import { Carregando, Segmentado, Vazio } from "@/components/ui";
import { num } from "@/lib/format";
import { enderecoLeitor } from "./Destinos";
import {
  type ApagadoPacote,
  type ContatoPacote,
  type Direcao,
  type LigacaoPacote,
  type ListaPacote,
  dataLocal,
  duracaoCurta,
  filtrarApagados,
  filtrarContatos,
  filtrarLigacoes,
} from "./listas";
import ListaVirtual from "./ListaVirtual";
import type { ManifestoPacote } from "./manifesto";

type Aba = "contatos" | "ligacoes" | "apagados";
const ABAS: { valor: Aba; rotulo: string }[] = [
  { valor: "contatos", rotulo: "Contatos" },
  { valor: "ligacoes", rotulo: "Ligações" },
  { valor: "apagados", rotulo: "Apagados" },
];
const APP = (a: string | null) => (a === "telefone" ? "Telefone" : a === "whatsapp" ? "WhatsApp" : (a ?? "—"));

function Corte({ lista }: { lista: ListaPacote<unknown> }) {
  if (!lista.cortado) return null;
  return (
    <div className="card border-warn/50 p-3 text-xs text-warn" role="status">
      O pacote guarda só as {num(lista.itens.length)} mais recentes desta lista.
    </div>
  );
}

function Contatos({ m }: { m: ManifestoPacote }) {
  const { data, isLoading } = useQuery({ queryKey: ["portatil-contatos"], queryFn: () => api.get<ListaPacote<ContatoPacote>>("/portatil/contatos") });
  const [q, setQ] = useState("");
  const [app, setApp] = useState("");
  const itens = useMemo(() => filtrarContatos(data?.itens ?? [], { q, app }), [data, q, app]);
  if (isLoading || !data) return <Carregando />;
  const apps = [...new Set(data.itens.map((c) => c.app).filter((a): a is string => !!a))].sort();
  const fonte = (id: number) => m.fontes.find((f) => f.id === id);
  return (
    <div className="space-y-3">
      {!data.completo && (
        <div className="card p-3 text-xs text-muted" role="note">
          Pacote com recorte: só os contatos cujo telefone é de uma conversa que está no pacote. A agenda inteira vai no pacote do caso inteiro.
        </div>
      )}
      <Filtros q={q} setQ={setQ} total={itens.length} de={data.total} rotulo="contato" plural="contatos">
        {apps.length > 1 && (
          <select className="input h-8 w-auto py-1 text-sm" value={app} onChange={(e) => setApp(e.target.value)} aria-label="Aplicativo">
            <option value="">Todos os aplicativos</option>
            {apps.map((a) => (
              <option key={a} value={a}>
                {APP(a)}
              </option>
            ))}
          </select>
        )}
      </Filtros>
      {itens.length === 0 ? (
        <Vazio titulo="Nenhum contato">Nada com esses filtros neste pacote.</Vazio>
      ) : (
        <ListaVirtual
          itens={itens}
          chave={(c) => c.id}
          linha={(c) => (
            <div className="px-4 py-2 text-sm">
              <div className="flex flex-wrap items-baseline gap-x-2">
                <span className="font-medium">{c.nome || "(sem nome)"}</span>
                <span className="chip py-0 text-[0.625rem]">{APP(c.app)}</span>
                {c.grupo && <span className="text-xs text-muted">{c.grupo}</span>}
                {c.apagado === 1 && <span className="chip border-warn/50 py-0 text-[0.625rem] text-warn">apagado no aparelho</span>}
                <span className="ml-auto text-xs text-faint">{fonte(c.fonte_id)?.rotulo ?? fonte(c.fonte_id)?.tipo ?? `Fonte #${c.fonte_id}`}</span>
              </div>
              {c.ids.length > 0 && (
                <div className="mt-0.5 flex flex-wrap gap-x-3 text-xs text-muted">
                  {c.ids.map((i) => (
                    <span key={`${i.tipo}:${i.valor}`}>
                      {i.tipo}: <span className="font-mono">{i.valor}</span>
                      {i.categoria ? ` (${i.categoria})` : ""}
                    </span>
                  ))}
                </div>
              )}
            </div>
          )}
        />
      )}
    </div>
  );
}

function Filtros({
  q,
  setQ,
  total,
  de,
  rotulo,
  plural,
  children,
}: {
  q: string;
  setQ: (v: string) => void;
  total: number;
  de: number;
  rotulo: string;
  plural: string;
  children?: ReactNode;
}) {
  return (
    <div className="card flex flex-wrap items-center gap-2 p-3">
      {children}
      <span className="text-xs text-muted">
        {num(total)} {total === 1 ? rotulo : plural}
        {total !== de && ` de ${num(de)}`}
      </span>
      <input className="input ml-auto h-8 w-full py-1 text-sm sm:w-64" placeholder="Procurar…" value={q} onChange={(e) => setQ(e.target.value)} />
    </div>
  );
}

function useNomes() {
  return useQuery({ queryKey: ["portatil-conversas-nomes"], queryFn: () => api.get<Record<string, string>>("/portatil/conversas-nomes") }).data ?? {};
}

const abrir = (conversa: number | null, item: number) => conversa && window.location.assign(enderecoLeitor(conversa, item));

function Ligacoes() {
  const { data, isLoading } = useQuery({ queryKey: ["portatil-ligacoes"], queryFn: () => api.get<ListaPacote<LigacaoPacote>>("/portatil/ligacoes") });
  const nomes = useNomes();
  const [q, setQ] = useState("");
  const [direcao, setDirecao] = useState<Direcao>("todas");
  const [app, setApp] = useState("");
  const itens = useMemo(() => filtrarLigacoes(data?.itens ?? [], { q, direcao, app, nomes }), [data, q, direcao, app, nomes]);
  if (isLoading || !data) return <Carregando />;
  const apps = [...new Set(data.itens.map((l) => l.app).filter((a): a is string => !!a))].sort();
  const segundos = itens.reduce((s, l) => s + (l.duracao ?? 0), 0);
  return (
    <div className="space-y-3">
      <Corte lista={data} />
      <Filtros q={q} setQ={setQ} total={itens.length} de={data.total} rotulo="ligação" plural="ligações">
        <Segmentado<Direcao>
          valor={direcao}
          onChange={setDirecao}
          opcoes={[
            { valor: "todas", rotulo: "Todas" },
            { valor: "feitas", rotulo: "Feitas" },
            { valor: "recebidas", rotulo: "Recebidas" },
          ]}
        />
        {apps.length > 1 && (
          <select className="input h-8 w-auto py-1 text-sm" value={app} onChange={(e) => setApp(e.target.value)} aria-label="Aplicativo">
            <option value="">Todos os aplicativos</option>
            {apps.map((a) => (
              <option key={a} value={a}>
                {APP(a)}
              </option>
            ))}
          </select>
        )}
        <span className="text-xs text-muted">conversado: {duracaoCurta(segundos)}</span>
      </Filtros>
      {itens.length === 0 ? (
        <Vazio titulo="Nenhuma ligação">Nada com esses filtros neste pacote.</Vazio>
      ) : (
        <ListaVirtual
          itens={itens}
          chave={(l) => l.id}
          linha={(l) => {
            const Icone = l.de_titular === 1 ? PhoneOutgoing : l.de_titular === 0 ? PhoneIncoming : Phone;
            return (
              <button
                type="button"
                onClick={() => abrir(l.conversa_id, l.id)}
                className="flex w-full items-start gap-3 px-4 py-2 text-left text-sm hover:bg-surface-2"
                title="Abrir no leitor de conversas"
              >
                <Icone className="mt-0.5 size-4 shrink-0 text-muted" />
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-medium">{l.parte ?? "(sem identificação)"}</span>
                  <span className="block text-xs text-muted">
                    {l.texto ?? "Ligação"}
                    {l.video === 1 && " · vídeo"} · {APP(l.app)}
                    {l.conversa_id && nomes[String(l.conversa_id)] ? ` · ${nomes[String(l.conversa_id)]}` : ""}
                  </span>
                </span>
                <span className="shrink-0 text-right text-xs tabular-nums text-muted">
                  <span className="block">{dataLocal(l.ts)}</span>
                  <span className="block">{duracaoCurta(l.duracao)}</span>
                </span>
              </button>
            );
          }}
        />
      )}
    </div>
  );
}

const TIPO = (t: string) =>
  ({ texto: "Texto", audio: "Áudio", imagem: "Imagem", video: "Vídeo", documento: "Documento", figurinha: "Figurinha", ligacao: "Ligação" })[t] ?? t;

function Apagados() {
  const { data, isLoading } = useQuery({ queryKey: ["portatil-apagados"], queryFn: () => api.get<ListaPacote<ApagadoPacote>>("/portatil/apagados") });
  const nomes = useNomes();
  const [q, setQ] = useState("");
  const [tipo, setTipo] = useState("");
  const [como, setComo] = useState("");
  const itens = useMemo(() => filtrarApagados(data?.itens ?? [], { q, tipo, como, nomes }), [data, q, tipo, como, nomes]);
  if (isLoading || !data) return <Carregando />;
  const tipos = [...new Set(data.itens.map((a) => a.tipo))].sort();
  return (
    <div className="space-y-3">
      <Corte lista={data} />
      <div className="card p-3 text-xs text-muted" role="note">
        Itens que o aparelho tinha apagado, ou que a extração recuperou por carving (“recuperado”). Cada linha abre a mensagem no leitor.
      </div>
      <Filtros q={q} setQ={setQ} total={itens.length} de={data.total} rotulo="item" plural="itens">
        <select className="input h-8 w-auto py-1 text-sm" value={tipo} onChange={(e) => setTipo(e.target.value)} aria-label="Tipo">
          <option value="">Todos os tipos</option>
          {tipos.map((t) => (
            <option key={t} value={t}>
              {TIPO(t)}
            </option>
          ))}
        </select>
        <select className="input h-8 w-auto py-1 text-sm" value={como} onChange={(e) => setComo(e.target.value)} aria-label="Como foi achado">
          <option value="">Apagados e recuperados</option>
          <option value="apagado">Só apagados</option>
          <option value="recuperado">Só recuperados</option>
        </select>
      </Filtros>
      {itens.length === 0 ? (
        <Vazio titulo="Nenhum item apagado">Nada com esses filtros neste pacote.</Vazio>
      ) : (
        <ListaVirtual
          itens={itens}
          chave={(a) => a.id}
          linha={(a) => (
            <button
              type="button"
              onClick={() => abrir(a.conversa_id, a.id)}
              className="flex w-full items-start gap-3 px-4 py-2 text-left text-sm hover:bg-surface-2"
              title="Abrir no leitor de conversas"
            >
              <Trash2 className="mt-0.5 size-4 shrink-0 text-muted" />
              <span className="min-w-0 flex-1">
                <span className="block break-words">{a.previa ?? <span className="text-faint">({TIPO(a.tipo)} sem texto)</span>}</span>
                <span className="block text-xs text-muted">
                  {TIPO(a.tipo)} · {a.como} · {a.de_titular === 1 ? "titular" : (a.remetente ?? "—")}
                  {a.conversa_id && nomes[String(a.conversa_id)] ? ` · ${nomes[String(a.conversa_id)]}` : ""}
                </span>
              </span>
              <span className="shrink-0 text-xs tabular-nums text-muted">{dataLocal(a.ts)}</span>
            </button>
          )}
        />
      )}
    </div>
  );
}

// Contatos, ligações e apagados do pacote: três listas simples e só leitura, filtradas no navegador sobre o que foi
// gravado (export/portatil/contatos.py). Cada lista é lida do arquivo dela quando a aba abre.
export default function ContatosPortatil({ m }: { m: ManifestoPacote }) {
  const [sp, setSp] = useSearchParams();
  const pedida = sp.get("aba") as Aba | null;
  const aba = ABAS.some((a) => a.valor === pedida) ? (pedida as Aba) : "contatos";
  const total = m.contatos;
  return (
    <div className="mx-auto max-w-5xl space-y-3">
      <header>
        <h1 className="text-xl font-semibold tracking-tight">Contatos, ligações e apagados</h1>
        <p className="mt-1 text-sm text-muted">
          <BookUser className="mr-1 inline size-3.5" />A agenda do aparelho, o registro de ligações e os itens apagados ou recuperados, do que está neste
          pacote.
        </p>
      </header>
      <Segmentado<Aba>
        valor={aba}
        onChange={(v) => setSp(v === "contatos" ? {} : { aba: v }, { replace: true })}
        opcoes={ABAS.map((a) => ({ valor: a.valor, rotulo: `${a.rotulo}${total ? ` (${num(total[a.valor === "ligacoes" ? "ligacoes" : a.valor])})` : ""}` }))}
      />
      {aba === "contatos" && <Contatos m={m} />}
      {aba === "ligacoes" && <Ligacoes />}
      {aba === "apagados" && <Apagados />}
    </div>
  );
}
