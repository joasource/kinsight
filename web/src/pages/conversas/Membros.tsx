import clsx from "clsx";
import { ClipboardCopy, Crown, LogOut, Search, ShieldCheck, Smartphone, Users } from "lucide-react";
import { useMemo, useState } from "react";
import type { AudioItem, ConversaDetalhe, MembroGrupo } from "@/api/types";
import { Avatar } from "@/components/FotoPerfil";
import { useToast } from "@/components/ui";
import { copiarTabela } from "@/lib/copiar";
import { data, dataHora, nomeConta, num, ORIGEM_NOME, semAcento } from "@/lib/format";

/** Filtro da conversa por quem mandou: a chave de um membro ou o remetente bruto de quem não está na lista. */
export type FiltroMembro = string | null;

/** Quem escreveu e não está na lista de membros da fonte (saiu do grupo, ou aparece por outro identificador). */
type Avulso = { chave: string; nome: string; n: number };

const LIMITE = 300; // grupos com milhares de membros: o resto a um clique (ou pela busca)

export function nomeMembro(m: MembroGrupo): string {
  return m.rotulo || m.nome_fonte || m.nome_relatorio || m.telefone || m.identificador.split("@")[0];
}

const COMO_SAIU: Record<string, string> = { saiu: "saiu", removido: "foi removido", ex: "saiu ou foi removido" };

/** "saiu em 03/03/2024", "foi removido", "saiu ou foi removido" (iPhone: o banco não diz como nem quando). */
export function saida(m: MembroGrupo, completa = false): string {
  const como = COMO_SAIU[m.como_saiu ?? "ex"];
  return m.saiu_em ? `${como} em ${completa ? dataHora(m.saiu_em) : data(m.saiu_em)}` : como;
}

/** Quem mandou o item: a chave do membro ou, para quem não está na lista, o remetente bruto. */
export function autorDoItem(c: ConversaDetalhe): (a: AudioItem) => string | undefined {
  const dono = new Map<string, string>();
  for (const m of c.membros) for (const r of m.remetentes) dono.set(r, m.chave);
  const titular = c.membros.find((m) => m.titular)?.chave;
  return (a) => {
    if (a.item_tipo === "sistema") return undefined; // aviso do aplicativo ("System Message"), não é ninguém
    if (a.de_titular === 1) return titular;
    return a.remetente ? (dono.get(a.remetente) ?? a.remetente) : undefined;
  };
}

/** Mensagens de cada membro (pela chave) e de quem escreveu sem estar na lista. */
function contarMembros(c: ConversaDetalhe): { porMembro: Map<string, number>; avulsos: Avulso[] } {
  const autor = autorDoItem(c);
  const membros = new Set(c.membros.map((m) => m.chave));
  const porMembro = new Map<string, number>();
  const avulsos = new Map<string, Avulso>();
  for (const a of c.audios) {
    const k = autor(a);
    if (!k) continue;
    if (membros.has(k)) porMembro.set(k, (porMembro.get(k) ?? 0) + 1);
    else {
      const x = avulsos.get(k) ?? { chave: k, nome: a.remetente_nome || k.split("@")[0], n: 0 };
      x.n++;
      avulsos.set(k, x);
    }
  }
  return { porMembro, avulsos: [...avulsos.values()].sort((x, y) => y.n - x.n) };
}

const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

export function Membros({ c, filtro, onFiltro }: { c: ConversaDetalhe; filtro: FiltroMembro; onFiltro: (f: string) => void }) {
  const toast = useToast();
  const [busca, setBusca] = useState("");
  const [todos, setTodos] = useState(false);
  const { porMembro, avulsos } = useMemo(() => contarMembros(c), [c]);
  const ordenados = useMemo(
    () =>
      [...c.membros].sort(
        (x, y) =>
          Number(y.titular) - Number(x.titular) ||
          (porMembro.get(y.chave) ?? 0) - (porMembro.get(x.chave) ?? 0) ||
          Number(y.admin) - Number(x.admin) ||
          nomeMembro(x).localeCompare(nomeMembro(y), "pt-BR"),
      ),
    [c.membros, porMembro],
  );
  const filtrados = useMemo(() => {
    const t = semAcento(busca.trim());
    if (!t) return ordenados;
    return ordenados.filter((m) => semAcento([nomeMembro(m), m.nome_relatorio, m.nome_fonte, m.telefone, m.numero].filter(Boolean).join(" ")).includes(t));
  }, [ordenados, busca]);
  const atuais = filtrados.filter((m) => !m.ex);
  const ex = useMemo(
    () =>
      filtrados
        .filter((m) => m.ex)
        .sort((x, y) => (y.saiu_em ?? "").localeCompare(x.saiu_em ?? "") || (porMembro.get(y.chave) ?? 0) - (porMembro.get(x.chave) ?? 0)),
    [filtrados, porMembro],
  );
  const visiveis = todos || busca ? atuais : atuais.slice(0, LIMITE);
  const nAtuais = c.membros.filter((m) => !m.ex).length;
  const nEx = c.membros.length - nAtuais;
  const admins = c.membros.filter((m) => m.admin && !m.ex).length;
  const calados = c.membros.filter((m) => !m.ex && !porMembro.get(m.chave)).length;

  const copiar = async () => {
    const cab = [
      "Nome",
      "Telefone / identificador",
      "Nome no relatório",
      "Situação",
      "Entrou em",
      "Administrador",
      "Criador",
      "Titular do aparelho",
      "Mensagens",
    ];
    const linhas = [...ordenados.filter((m) => !m.ex), ...ordenados.filter((m) => m.ex)].map((m) => [
      m.rotulo || m.nome_fonte || "",
      m.telefone || m.identificador,
      m.nome_relatorio || "",
      m.ex ? saida(m, true) : "membro",
      m.entrou_em ? dataHora(m.entrou_em) : "",
      m.admin && !m.ex ? "sim" : "",
      m.dono ? "sim" : "",
      m.titular ? "sim" : "",
      String(porMembro.get(m.chave) ?? 0),
    ]);
    const titulo =
      `Membros do grupo ${c.rotulo || c.nome || c.jid} (conta ${nomeConta(c)}): ${nAtuais}` +
      (nEx ? ` membros e ${nEx} ex-membros (saíram ou foram removidos, segundo o banco do WhatsApp)` : ", segundo o relatório da extração");
    const html =
      `<p><b>${esc(titulo)}</b></p><table border="1" cellspacing="0" cellpadding="3" style="border-collapse:collapse;font-size:10pt">` +
      `<tr>${cab.map((x) => `<th>${esc(x)}</th>`).join("")}</tr>` +
      linhas.map((l) => `<tr>${l.map((x) => `<td>${esc(x)}</td>`).join("")}</tr>`).join("") +
      "</table>";
    const texto = [titulo, cab.join("\t"), ...linhas.map((l) => l.join("\t"))].join("\n");
    const ok = await copiarTabela(html, texto);
    toast(ok ? `${num(linhas.length)} linhas copiadas (cole no Word ou no Excel).` : "Não foi possível copiar.", ok ? undefined : "erro");
  };

  return (
    <div className="card mt-3 space-y-2 p-3">
      <div className="flex flex-wrap items-center gap-2">
        <Users className="size-4 text-accent" />
        <div className="flex-1 text-sm">
          <span className="font-medium">{num(nAtuais)} membros</span>
          <span className="text-muted">
            {" "}
            · {num(admins)} {admins === 1 ? "administrador" : "administradores"} · {num(calados)} sem mensagens nesta conversa
            {nEx > 0 && ` · ${num(nEx)} ex-membros`}
          </span>
        </div>
        {c.membros.length > 12 && (
          <div className="relative">
            <Search className="pointer-events-none absolute left-2 top-1/2 size-3.5 -translate-y-1/2 text-faint" />
            <input className="input w-48 py-1 pl-7 text-xs" placeholder="Nome ou número…" value={busca} onChange={(e) => setBusca(e.target.value)} />
          </div>
        )}
        <button className="btn px-2 py-1 text-xs" onClick={copiar} title="Copia a tabela de membros: formatada para o Word, em colunas para o Excel">
          <ClipboardCopy className="size-3.5" /> Copiar
        </button>
      </div>
      <p className="text-[0.6875rem] text-faint">
        Lista de participantes segundo o relatório da extração (a composição do grupo na data da extração)
        {nEx > 0 && ", com quem já tinha saído separado segundo o banco do WhatsApp"}. Clique num membro para ver só as mensagens dele.
      </p>
      <div className="max-h-96 space-y-0.5 overflow-y-auto">
        {visiveis.map((m) => (
          <Linha key={m.chave} m={m} n={porMembro.get(m.chave) ?? 0} ativo={filtro === m.chave} onFiltro={onFiltro} />
        ))}
        {!todos && !busca && atuais.length > LIMITE && (
          <button className="btn btn-ghost w-full justify-center py-1 text-xs" onClick={() => setTodos(true)}>
            Mostrar os outros {num(atuais.length - LIMITE)}
          </button>
        )}
        {busca && filtrados.length === 0 && <div className="px-2 py-1 text-xs text-faint">Nenhum membro com “{busca}”.</div>}
        {ex.length > 0 && (
          <>
            <div className="label flex items-center gap-1 pt-2">
              <LogOut className="size-3" /> Ex-membros ({num(ex.length)})
            </div>
            <p className="mb-1 text-[0.6875rem] text-faint">
              Saíram ou foram removidos antes da extração, segundo o banco do WhatsApp no UFDR (no iPhone, sem data). O relatório da extração lista muitos deles
              como participantes.
            </p>
            {ex.map((m) => (
              <Linha key={m.chave} m={m} n={porMembro.get(m.chave) ?? 0} ativo={filtro === m.chave} onFiltro={onFiltro} />
            ))}
          </>
        )}
      </div>
      {avulsos.length > 0 && !busca && (
        <div>
          <div className="label mt-1">Escreveram e não estão na lista ({num(avulsos.length)})</div>
          <p className="mb-1 text-[0.6875rem] text-faint">
            Mandaram mensagem no grupo, mas o relatório não os lista como membros: provavelmente saíram ou foram removidos antes da extração, ou aparecem por
            outro identificador.
          </p>
          <div className="space-y-0.5">
            {avulsos.map((x) => (
              <button
                type="button"
                key={x.chave}
                onClick={() => onFiltro(x.chave)}
                className={clsx(
                  "flex w-full items-center gap-2 rounded-lg px-2 py-1 text-left text-sm",
                  filtro === x.chave ? "bg-accent/15" : "hover:bg-surface-2",
                )}
                title={`Remetente segundo o relatório: ${x.chave}\nClique para ver só as mensagens dele`}
              >
                <Avatar chaves={[x.chave]} nome={x.nome} className="size-6 text-[0.625rem]" />
                <span className="min-w-0 truncate">{x.nome}</span>
                <span className="ml-auto shrink-0 font-mono text-xs text-muted">{num(x.n)}</span>
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function Linha({ m, n, ativo, onFiltro }: { m: MembroGrupo; n: number; ativo: boolean; onFiltro: (f: string) => void }) {
  const nome = nomeMembro(m);
  return (
    <button
      type="button"
      disabled={!n}
      onClick={() => onFiltro(m.chave)}
      className={clsx(
        "flex w-full items-center gap-2 rounded-lg px-2 py-1 text-left text-sm",
        ativo ? "bg-accent/15" : n ? "hover:bg-surface-2" : "cursor-default",
      )}
      title={[
        m.nome_relatorio && m.nome_relatorio !== nome ? `Nome no relatório: ${m.nome_relatorio}` : null,
        m.nome_fonte && m.nome_fonte !== nome ? `Nome segundo ${ORIGEM_NOME[m.nome_origem ?? ""] ?? "a fonte"}: ${m.nome_fonte}` : null,
        `Identificador: ${m.identificador}`,
        m.entrou_em ? `Entrou no grupo em ${dataHora(m.entrou_em)}` : null,
        m.ex ? `Ex-membro: ${saida(m, true)} (banco do WhatsApp)` : null,
        m.so_no_banco && !m.ex ? "O relatório da extração não o lista; está no banco do WhatsApp" : null,
        n ? "Clique para ver só as mensagens dele" : "Nenhuma mensagem dele nesta conversa",
      ]
        .filter(Boolean)
        .join("\n")}
    >
      <Avatar chaves={[m.numero, m.identificador, ...m.remetentes]} nome={nome} className={clsx("size-6 text-[0.625rem]", m.ex && "opacity-60")} />
      <span className={clsx("min-w-0 truncate", (!m.rotulo && !m.nome_fonte) || m.ex ? "text-muted" : "")}>{nome}</span>
      {m.telefone && nome !== m.telefone && <span className="shrink-0 font-mono text-[0.6875rem] text-faint">{m.telefone}</span>}
      {m.titular && (
        <span className="chip shrink-0 py-0 text-[0.625rem]" title="Dono do aparelho de onde a conversa foi extraída">
          <Smartphone className="size-3" /> titular
        </span>
      )}
      {m.dono ? (
        <span className="chip shrink-0 border-warn/50 py-0 text-[0.625rem] text-warn" title="Criador do grupo (banco do WhatsApp)">
          <Crown className="size-3" /> criador
        </span>
      ) : (
        m.admin &&
        !m.ex && (
          <span className="chip shrink-0 border-warn/50 py-0 text-[0.625rem] text-warn" title="Administrador do grupo">
            <ShieldCheck className="size-3" /> admin
          </span>
        )
      )}
      {m.ex && (
        <span className="chip shrink-0 border-danger/40 py-0 text-[0.625rem] text-danger" title="Banco do WhatsApp no UFDR">
          <LogOut className="size-3" /> {saida(m)}
        </span>
      )}
      <span className={clsx("ml-auto shrink-0 font-mono text-xs", n ? "text-muted" : "text-faint")}>{n ? num(n) : m.ex ? "" : "calado"}</span>
    </button>
  );
}
