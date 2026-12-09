import { Copy, Search } from "lucide-react";
import { useState } from "react";
import type { AudioDetalhe } from "@/api/types";
import { nomeTipo } from "@/components/ItemConversa";
import { useToast } from "@/components/ui";
import { APP, dataHora, FONTE_TS, nomeConta, nomeConversa, semAcento, tamanho, TIPO_CONVERSA } from "@/lib/format";

// Aba Metadados do visualizador: tudo o que o caso sabe do item, em grupos, cada valor copiável (como a aba de
// propriedades do IPED). Os "detalhes do decodificador" vêm como o parser os deixou.

export type Linha = [rotulo: string, valor: string | number | null | undefined, mono?: boolean];
type Grupo = { titulo: string; linhas: Linha[] };

const sn = (b: boolean | null | undefined) => (b ? "sim" : "não");
/** Como o importador ligou o arquivo à mensagem (anexos.vinculo). */
export const VINCULO: Record<string, string> = {
  file_id: "identificador do arquivo no relatório",
  msgstore: "banco do WhatsApp do aparelho (msgstore.db)",
  chatstorage: "banco do WhatsApp do aparelho (ChatStorage.sqlite)",
  nome: "nome do arquivo",
};
export const HASH = { 1: "confere com o arquivo", 0: "DIVERGENTE" } as Record<number, string>;

/** Achata o JSON dos detalhes: {"origem": [{"arquivo": "x"}]} → "origem[0].arquivo" = "x". */
export function achatar(v: unknown, prefixo = ""): Linha[] {
  if (v == null || typeof v !== "object") return prefixo ? [[prefixo, v == null ? null : String(v), true]] : [];
  const entradas = Array.isArray(v) ? v.map((x, i) => [`[${i}]`, x] as const) : Object.entries(v).map(([k, x]) => [k, x] as const);
  return entradas.flatMap(([k, x]) => achatar(x, prefixo ? (k.startsWith("[") ? `${prefixo}${k}` : `${prefixo}.${k}`) : k));
}

export function gruposMetadados(a: AudioDetalhe, nomeFonte: (id: number) => string): Grupo[] {
  return [
    {
      titulo: "Básicas",
      linhas: [
        ["Item", `#${a.id}`, true],
        ["Tipo", nomeTipo(a.item_tipo ?? "outro", 1)],
        ["Fonte", nomeFonte(a.fonte_id)],
        ["Aplicativo", a.app ? (APP[a.app] ?? a.app) : null],
        ["Conversa", nomeConversa(a)],
        ["Tipo de conversa", TIPO_CONVERSA[a.conversa_tipo] ?? a.conversa_tipo],
        ["Conversa (JID)", a.jid, true],
        ["Conta", nomeConta(a)],
        ["Remetente", a.remetente_nome],
        ["Remetente (identificador)", a.remetente, true],
        ["Enviada pelo titular", a.de_titular == null ? null : sn(a.de_titular === 1)],
        ["Data e hora (local)", dataHora(a.ts_local, true)],
        ["Data e hora (UTC)", a.ts_utc, true],
        ["Fonte da data", FONTE_TS[a.ts_fonte] ?? a.ts_fonte],
        ["Sessão na conversa", a.sessao],
      ],
    },
    {
      titulo: "Mensagem",
      linhas: [
        ["ID da mensagem", a.msg_uid, true],
        ["Situação", a.status_msg],
        ["Estado no aparelho", a.estado_origem],
        ["Apagada", sn(a.deleted)],
        ["Encaminhada", sn(a.encaminhada)],
        ["Responde ao item", a.resposta_id != null ? `#${a.resposta_id}` : a.resposta_sem_alvo ? "não identificado no relatório" : null, true],
        ["Mesma mensagem que", a.duplicata_de != null ? `#${a.duplicata_de} (${a.duplicata_criterio ?? "?"})` : null, true],
        ["Também nas fontes", a.tambem_fontes.length ? a.tambem_fontes.map(nomeFonte).join(", ") : null],
        ["Decodificador", a.decodificador],
        ["Origem", a.origem],
      ],
    },
    {
      titulo: "Arquivo",
      linhas: [
        ["Nome", a.nome, true],
        ["Extensão", a.ext],
        ["Tamanho", a.tamanho != null ? `${tamanho(a.tamanho)} (${a.tamanho.toLocaleString("pt-BR")} bytes)` : null],
        ["Duração (s)", a.duracao],
        ["SHA-256", a.sha256, true],
        ["MD5", a.md5, true],
        ["Hash conferido", a.hash_ok == null ? (a.sha256 ? "não verificado" : null) : HASH[a.hash_ok]],
        ["Cópias no caso (mesmo hash)", a.n_ocorrencias > 1 ? a.n_ocorrencias : null],
        ["ID no IPED", a.iped_id, true],
        ["Contêiner", a.container, true],
        ["Caminho", a.path, true],
      ],
    },
    ...(a.anexos ?? [])
      .filter((n) => n.tipo !== "link" || n.url)
      .map((n, i) => ({
        titulo: `Anexo ${i + 1}`,
        linhas: [
          ["Nome", n.nome, true],
          ["Tipo", n.tipo],
          ["MIME", n.mime, true],
          ["Tamanho", n.tamanho != null ? tamanho(n.tamanho) : null],
          ["Endereço", n.url, true],
          ["Arquivo", n.tem_arquivo ? (n.hash_ok != null ? HASH[n.hash_ok] : "localizado") : "não localizado"],
          ["SHA-256", n.sha256, true],
          ["MD5", n.md5, true],
          ["Caminho no aparelho", n.caminho, true],
          ["Ligado à mensagem por", n.vinculo ? (VINCULO[n.vinculo] ?? n.vinculo) : null],
        ] as Linha[],
      })),
    { titulo: "Padrões detectados pelo IPED (pistas)", linhas: Object.entries(a.regex).map(([k, v]) => [k, v, true] as Linha) },
    { titulo: "Detalhes do decodificador", linhas: achatar(a.detalhes) },
  ];
}

/** Linhas de propriedade/valor, cada valor copiável (só as preenchidas chegam aqui). */
export function TabelaMetadados({ linhas, larguraRotulo = "w-44" }: { linhas: Linha[]; larguraRotulo?: string }) {
  const toast = useToast();
  return (
    <table className="w-full table-fixed text-xs">
      <tbody>
        {linhas.map(([k, v, mono]) => (
          <tr key={k} className="group border-b border-border/40 align-top">
            <td className={`${larguraRotulo} py-1 pr-2 text-faint`}>{k}</td>
            <td className={mono ? "break-all py-1 font-mono text-[0.6875rem]" : "break-words py-1"}>{String(v)}</td>
            <td className="w-6 py-1 text-right">
              <button
                className="text-faint opacity-0 hover:text-accent group-hover:opacity-100"
                title="Copiar o valor"
                onClick={() => navigator.clipboard.writeText(String(v)).then(() => toast("Copiado."))}
              >
                <Copy className="size-3" />
              </button>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function PainelMetadados({ detalhe, nomeFonte }: { detalhe: AudioDetalhe; nomeFonte: (id: number) => string }) {
  const [busca, setBusca] = useState("");
  const alvo = semAcento(busca.trim());
  const grupos = gruposMetadados(detalhe, nomeFonte)
    .map((g) => ({
      ...g,
      linhas: g.linhas.filter(([k, v]) => v != null && v !== "" && (!alvo || semAcento(`${k} ${v}`).includes(alvo))),
    }))
    .filter((g) => g.linhas.length);
  return (
    <div className="absolute inset-0 flex flex-col">
      <label className="flex shrink-0 items-center gap-1.5 border-b border-border px-3 py-1">
        <Search className="size-3.5 text-faint" />
        <input
          className="min-w-0 flex-1 bg-transparent py-0.5 text-xs outline-none"
          placeholder="Procurar propriedade ou valor…"
          value={busca}
          onChange={(e) => setBusca(e.target.value)}
        />
      </label>
      <div className="min-h-0 flex-1 overflow-auto px-3 pb-3">
        {grupos.map((g) => (
          <section key={g.titulo} className="mt-2.5">
            <div className="label mb-1">{g.titulo}</div>
            <TabelaMetadados linhas={g.linhas} />
          </section>
        ))}
        {!grupos.length && <div className="mt-3 text-xs text-muted">Nada com “{busca}”.</div>}
      </div>
    </div>
  );
}
