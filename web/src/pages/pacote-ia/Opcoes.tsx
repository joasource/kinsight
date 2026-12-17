import type { OpcoesMarkdown } from "@/api/types";
import { Fichas } from "./Fichas";
import { alternar, type Recorte, type Selecao } from "./tipos";

const LIMITES: { valor: number | null; rotulo: string }[] = [
  { valor: 25000, rotulo: "25 mil tokens" },
  { valor: 50000, rotulo: "50 mil tokens" },
  { valor: 100000, rotulo: "100 mil tokens" },
  { valor: 200000, rotulo: "200 mil tokens" },
  { valor: null, rotulo: "Sem limite (um arquivo por conversa)" },
];

function Caixa({
  rotulo,
  dica,
  ligada,
  onChange,
  desligada,
}: {
  rotulo: string;
  dica?: string;
  ligada: boolean;
  onChange: (v: boolean) => void;
  desligada?: boolean;
}) {
  return (
    <label className="flex items-start gap-2 text-sm">
      <input type="checkbox" className="mt-1" checked={ligada} disabled={desligada} onChange={(e) => onChange(e.target.checked)} />
      <span>
        {rotulo}
        {dica && <span className="block text-xs text-muted">{dica}</span>}
      </span>
    </label>
  );
}

/** O que cada item leva, quais tipos e acervos entram, o recorte analítico e como o pacote se divide. */
export function Opcoes({ sel, mudar, opcoes }: { sel: Selecao; mudar: (p: Partial<Selecao>) => void; opcoes: OpcoesMarkdown | undefined }) {
  if (!opcoes) return null;
  return (
    <div className="card space-y-4 p-4">
      <div className="text-sm font-medium">O que levar</div>

      <div className="space-y-1.5">
        <div className="text-xs font-medium text-muted">Tipos de item (nenhum marcado: todos)</div>
        <Fichas rotulo="Tipos de item" opcoes={opcoes.tipos_item} valor={sel.tipos_item} onChange={(tipos_item) => mudar({ tipos_item })} />
      </div>

      <div className="space-y-1.5">
        <div className="text-xs font-medium text-muted">Acervos além das conversas</div>
        <Fichas rotulo="Acervos" opcoes={opcoes.acervos} valor={sel.acervos} onChange={(acervos) => mudar({ acervos })} />
        <div className="text-xs text-faint">Valem quando você não marca conversas uma a uma; para levar só alguns, marque-os na lista.</div>
      </div>

      <fieldset className="space-y-1.5">
        <legend className="mb-1 text-xs font-medium text-muted">Conteúdo de cada item</legend>
        {opcoes.conteudos.map((c) => (
          <Caixa
            key={c.valor}
            rotulo={c.rotulo}
            ligada={sel.conteudo.includes(c.valor)}
            desligada={sel.conteudo.length === 1 && sel.conteudo.includes(c.valor)}
            onChange={() => mudar({ conteudo: alternar(sel.conteudo, c.valor) })}
          />
        ))}
        <div className="text-xs text-faint">Cada trecho sai rotulado com o motor e a confiança; a descrição por IA sai sempre como sugestão a revisar.</div>
      </fieldset>

      <div className="space-y-2">
        <label className="block text-xs font-medium text-muted">
          Recorte analítico
          <select className="input mt-1 block w-full text-sm" value={sel.recorte} onChange={(e) => mudar({ recorte: e.target.value as Recorte })}>
            {opcoes.recortes.map((r) => (
              <option key={r.valor} value={r.valor}>
                {r.rotulo}
              </option>
            ))}
          </select>
        </label>
        {sel.recorte === "marcados" && (
          <div className="space-y-1">
            <div className="text-xs text-muted">Marcadores (nenhum marcado: qualquer marcador)</div>
            <Fichas
              rotulo="Marcadores"
              opcoes={opcoes.marcadores.map((m) => ({ valor: m.nome, rotulo: `${m.nome} · ${m.itens}` }))}
              valor={sel.marcadores}
              onChange={(marcadores) => mudar({ marcadores })}
            />
            {opcoes.marcadores.length === 0 && <div className="text-xs text-faint">O caso não tem marcadores.</div>}
          </div>
        )}
        {sel.recorte === "relevancia" && (
          <label className="block text-xs text-muted">
            Relevância mínima (triagem; a do analista vale sobre a da IA)
            <select className="input mt-1 block w-full text-sm" value={sel.relevancia_min} onChange={(e) => mudar({ relevancia_min: Number(e.target.value) })}>
              <option value={1}>1 — baixa ou mais</option>
              <option value={2}>2 — média ou mais</option>
              <option value={3}>3 — só alta</option>
            </select>
          </label>
        )}
      </div>

      <fieldset className="space-y-1.5">
        <legend className="mb-1 text-xs font-medium text-muted">Extras</legend>
        <Caixa
          rotulo="Resumo da IA (dossiês e fatos), rotulado como confirmado ou sugestão"
          ligada={sel.resumo_ia}
          onChange={(resumo_ia) => mudar({ resumo_ia })}
        />
        <Caixa rotulo="Incluir apagados recuperados" ligada={sel.apagados} onChange={(apagados) => mudar({ apagados })} />
        <Caixa rotulo="Incluir mensagens encaminhadas" ligada={sel.encaminhadas} onChange={(encaminhadas) => mudar({ encaminhadas })} />
        <Caixa
          rotulo="Incluir cópias de outras fontes"
          dica="A mesma mensagem registrada por outra extração entra como item próprio, com a marca de cópia."
          ligada={sel.duplicatas}
          onChange={(duplicatas) => mudar({ duplicatas })}
        />
        <Caixa
          rotulo="Atividade completa do Google"
          dica="Navegação, uso de app e vídeos ficam fora por padrão: são muito volume e dizem pouco, um a um."
          ligada={sel.atividade_completa}
          onChange={(atividade_completa) => mudar({ atividade_completa })}
        />
      </fieldset>

      <div className="grid gap-2 sm:grid-cols-2">
        <label className="block text-xs font-medium text-muted">
          Tamanho de cada arquivo
          <select
            className="input mt-1 block w-full text-sm"
            value={sel.max_tokens_arquivo ?? ""}
            onChange={(e) => mudar({ max_tokens_arquivo: e.target.value === "" ? null : Number(e.target.value) })}
          >
            {LIMITES.map((l) => (
              <option key={l.rotulo} value={l.valor ?? ""}>
                {l.rotulo}
              </option>
            ))}
          </select>
        </label>
        <label className="block text-xs font-medium text-muted">
          Dividir por
          <select
            className="input mt-1 block w-full text-sm"
            value={sel.dividir_por}
            onChange={(e) => mudar({ dividir_por: e.target.value as Selecao["dividir_por"] })}
          >
            <option value="conversa">Conversa (e tamanho)</option>
            <option value="mes">Mês (e tamanho)</option>
          </select>
        </label>
      </div>
      <div className="text-xs text-faint">
        Estimativa de tokens (cerca de 3,2 caracteres por token). Nenhum item é partido ao meio: o que passa do limite vai sozinho num arquivo.
      </div>
    </div>
  );
}
