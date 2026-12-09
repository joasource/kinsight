// Manutenção entre computadores: reapontar os caminhos gravados no banco (caso levado de outro PC) e levar só os
// resultados da análise (transcrições, texto das mídias) de um computador para outro. Operações de administrador.
import { useMutation, useQuery } from "@tanstack/react-query";
import { FolderSync, PackageOpen, Upload } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, previaDe } from "@/api/client";
import type { Tarefa } from "@/api/types";
import { CampoCaminho } from "@/components/Caminho";
import { Carregando, Erro, Modal, useToast } from "@/components/ui";
import { num } from "@/lib/format";

const msgErro = (e: unknown) => (e instanceof Error ? e.message : "Erro");

function useLancar() {
  const nav = useNavigate();
  const toast = useToast();
  return useMutation({
    mutationFn: (b: { operacao: string; parametros: Record<string, unknown> }) => api.post<Tarefa>("/tarefas", b),
    onSuccess: (t) => nav(`/tarefas/${t.id}`),
    onError: (e) => toast(msgErro(e), "erro"),
  });
}

function Campo({ titulo, ajuda, children }: { titulo: string; ajuda?: string; children: React.ReactNode }) {
  return (
    <div>
      <div className="mb-1.5 text-sm font-medium">{titulo}</div>
      {children}
      {ajuda && <div className="mt-1 text-xs text-muted">{ajuda}</div>}
    </div>
  );
}

// ─── Reapontar caminhos ──────────────────────────────────────────────────────

export function ReapontarCaminhos({ onClose }: { onClose: () => void }) {
  const [origens, setOrigens] = useState("");
  const [antigo, setAntigo] = useState("");
  const [novo, setNovo] = useState("");
  const parametros = { pasta_origens: origens || null, antigo: antigo || null, novo: novo || null };
  const previa = useMutation({ mutationFn: () => previaDe("reapontar_caminhos", parametros) });
  const lancar = useLancar();
  const r = previa.data;
  const nada = r && !r.prefixos.length && !r.exatos.length;
  const mexeu = () => previa.reset();
  return (
    <Modal titulo="Reapontar caminhos do caso" onClose={onClose} largura="max-w-2xl">
      <p className="text-sm text-muted">
        Use quando o caso veio de outro computador, ou o disco mudou de lugar, e mídias, UFDR ou zips não abrem. A pasta do caso é ajustada sozinha. Uma cópia
        de segurança do banco é feita antes de gravar.
      </p>
      <div className="mt-4 space-y-4">
        <Campo
          titulo="Pasta dos UFDR e zips da Apple (opcional)"
          ajuda="Onde eles estão neste computador. São achados por nome e tamanho, em qualquer subpasta."
        >
          <CampoCaminho modo="diretorio" valor={origens} onChange={(v) => (setOrigens(v), mexeu())} />
        </Campo>
        <div className="grid gap-3 sm:grid-cols-2">
          <Campo titulo="Prefixo antigo (opcional)" ajuda="Para uma troca além da pasta do caso.">
            <input className="input w-full" value={antigo} onChange={(e) => (setAntigo(e.target.value), mexeu())} placeholder="/media/analista/DiscoB/UFDR" />
          </Campo>
          <Campo titulo="Prefixo novo">
            <input className="input w-full" value={novo} onChange={(e) => (setNovo(e.target.value), mexeu())} placeholder="/mnt/d/extracoes" />
          </Campo>
        </div>
      </div>
      <div className="mt-3">
        <button className="btn" disabled={previa.isPending} onClick={() => previa.mutate()}>
          Ver o que muda
        </button>
      </div>
      {previa.isPending && <Carregando texto="Conferindo o que abre neste computador…" />}
      {previa.error && <Erro erro={previa.error} />}
      {r && (
        <div className="mt-3 space-y-2 rounded-lg bg-surface-2 p-3 text-sm" data-testid="previa-reapontar">
          {r.prefixos.map((p) => (
            <div key={p.antigo} className="break-all">
              <span className="font-mono text-xs">{p.antigo}</span> → <span className="font-mono text-xs">{p.novo}</span>
              <span className="ml-1 text-xs text-muted">({p.motivo})</span>
            </div>
          ))}
          {r.exatos.length > 0 && <div>{num(r.exatos.length)} arquivo(s) de fonte achado(s) pelo nome e tamanho.</div>}
          {nada ? (
            <div className="text-muted">Nada a trocar: os caminhos já apontam para a pasta do caso. Informe uma pasta ou um prefixo.</div>
          ) : (
            <div>
              Da amostra de {num(r.amostrados)} arquivos, <b>{num(r.abririam)}</b> passariam a abrir.
            </div>
          )}
          {(r.fontes_sem_arquivo > 0 || r.zips_sem_arquivo > 0) && (
            <div className="text-xs text-warn">
              Hoje: {num(r.fontes_sem_arquivo)} fonte(s) e {num(r.zips_sem_arquivo)} zip(s) sem arquivo.
            </div>
          )}
        </div>
      )}
      <div className="mt-4 flex justify-end gap-2">
        <button className="btn" onClick={onClose}>
          Cancelar
        </button>
        <button
          className="btn btn-primary"
          disabled={!r || !!nada || lancar.isPending}
          onClick={() => lancar.mutate({ operacao: "reapontar_caminhos", parametros })}
        >
          <FolderSync className="size-4" /> Reapontar
        </button>
      </div>
    </Modal>
  );
}

// ─── Levar resultados entre computadores ─────────────────────────────────────

const DOMINIOS = [
  ["transcricoes", "Transcrições", "Versões de transcrição. Chegam sem adotar: adotar é decisão sua, na Central de processamento."],
  ["extracoes", "Texto das mídias", "OCR, fala dos vídeos e descrição por IA."],
  [
    "classificacoes",
    "Classificações da IA",
    "Relevância, categorias, resumo e menções, com o modelo de origem. Só em itens ainda não classificados aqui; sua revisão não viaja.",
  ],
  [
    "fatos",
    "Fatos da síntese",
    "Transações, bens, eventos e vínculos extraídos das conversas. Chegam como sugeridos, sem a sua decisão; a citação é conferida de novo aqui.",
  ],
  [
    "temas",
    "Temas da síntese",
    "Os grupos de assuntos com os itens de cada um. Só entram num caso que ainda não tem temas, para não misturar dois agrupamentos.",
  ],
  ["dossies", "Dossiês das conversas", "Com os itens que sustentam cada entrada. Só entram em conversa que ainda não tem dossiê, e chegam sem a sua revisão."],
  ["fios", "Fios abertos", "Assuntos pendentes de cada conversa. Chegam como pendentes, sem a sua decisão."],
  [
    "decisoes",
    "Decisões do analista",
    "Seus ajustes na análise da IA, confirmar/descartar, a revisão de relevância, a decisão sobre fatos e fios e os marcadores (com as etiquetas dos itens). Só entram onde este caso ainda não decidiu; nada é sobrescrito.",
  ],
  ["vozes", "Vozes", "Vetor de voz de cada áudio, sem os grupos: agrupar no outro computador é rápido."],
  ["rostos", "Rostos", "Detecções, vetores e recortes, sem os grupos nem as suas marcas."],
  ["embeddings", "Embeddings da busca semântica", "Pesados."],
] as const;

const TITULOS: Record<string, string> = Object.fromEntries(DOMINIOS.map(([k, t]) => [k, t]));

type Exemplo = {
  dominio: string;
  item?: number | null;
  anexo?: number | null;
  conversa?: number | null;
  nome?: string | null;
  sha256?: string | null;
  motor?: string | null;
  tipo?: string | null;
  versao?: string | null;
};

// Onde está o conflito, pelo que cada domínio aponta: item, anexo, conversa (dossiê, fio), nome (marcador, tema) ou o arquivo examinado (rostos).
function alvoDoExemplo(e: Exemplo): string {
  const partes = [
    e.item != null && `item ${e.item}`,
    e.anexo != null && `anexo ${e.anexo}`,
    e.conversa != null && `conversa ${e.conversa}`,
    e.nome && `“${e.nome}”`,
    e.sha256 && `arquivo ${e.sha256.slice(0, 12)}${e.motor ? ` (${e.motor})` : ""}`,
  ].filter(Boolean);
  const detalhe = [e.tipo, e.versao && `versão ${e.versao}`].filter(Boolean);
  return (partes.join(" · ") || "sem alvo") + (detalhe.length ? ` — ${detalhe.join(", ")}` : "");
}

type Escolha = Record<(typeof DOMINIOS)[number][0], boolean>;

function Escolhas({ v, onChange }: { v: Escolha; onChange: (v: Escolha) => void }) {
  return (
    <div className="space-y-2">
      {DOMINIOS.map(([k, t, d]) => (
        <label key={k} className="flex cursor-pointer items-start gap-3">
          <input type="checkbox" className="mt-1 size-4 accent-[var(--accent)]" checked={v[k]} onChange={(e) => onChange({ ...v, [k]: e.target.checked })} />
          <span className="text-sm">
            <span className="font-medium">{t}</span>
            <span className="block text-xs text-muted">{d}</span>
          </span>
        </label>
      ))}
    </div>
  );
}

const PADRAO: Escolha = {
  transcricoes: true,
  extracoes: true,
  classificacoes: true,
  fatos: true,
  temas: true,
  dossies: true,
  fios: true,
  decisoes: false,
  vozes: true,
  rostos: true,
  embeddings: false,
};

export function LevarResultados({ onClose }: { onClose: () => void }) {
  const [modo, setModo] = useState<"exportar" | "importar">("exportar");
  const [escolha, setEscolha] = useState<Escolha>(PADRAO);
  const [destino, setDestino] = useState("");
  const [arquivo, setArquivo] = useState("");
  const lancar = useLancar();
  const nenhum = !Object.values(escolha).some(Boolean);
  const parametros = { ...escolha, arquivo };
  const previa = useQuery({
    queryKey: ["previa-importar-resultados", parametros],
    queryFn: () => previaDe("importar_resultados", parametros),
    enabled: modo === "importar" && arquivo.toLowerCase().endsWith(".zip") && !nenhum,
    retry: false,
  });
  const r = previa.data;
  const conflitos = r ? Object.values(r.por_dominio).reduce((s, d) => s + d.conflitos, 0) : 0;
  return (
    <Modal titulo="Levar resultados entre computadores" onClose={onClose} largura="max-w-2xl">
      <p className="text-sm text-muted">
        Um .zip pequeno com só o que a análise produziu, sem mensagens nem mídias, para mesclar neste mesmo caso em outro computador. Só acrescenta: o que já
        existe ali fica como está.
      </p>
      <div className="mt-3 flex gap-2">
        <button className={modo === "exportar" ? "btn btn-primary" : "btn"} onClick={() => setModo("exportar")}>
          <PackageOpen className="size-4" /> Exportar daqui
        </button>
        <button className={modo === "importar" ? "btn btn-primary" : "btn"} onClick={() => setModo("importar")}>
          <Upload className="size-4" /> Importar para cá
        </button>
      </div>
      <div className="mt-4 space-y-4">
        <Escolhas v={escolha} onChange={setEscolha} />
        {modo === "exportar" ? (
          <Campo titulo="Pasta de destino (opcional)" ajuda="Padrão: exports/resultados/ do caso.">
            <CampoCaminho modo="diretorio" valor={destino} onChange={setDestino} />
          </Campo>
        ) : (
          <Campo titulo="Pacote de resultados (.zip)">
            <div data-testid="campo-pacote">
              <CampoCaminho modo="arquivo" extensoes={[".zip"]} valor={arquivo} onChange={setArquivo} />
            </div>
          </Campo>
        )}
      </div>
      {modo === "importar" && (
        <div className="mt-3 rounded-lg bg-surface-2 p-3 text-sm" data-testid="previa-resultados">
          {previa.error ? (
            <Erro erro={previa.error} />
          ) : previa.isFetching ? (
            "Conferindo o pacote…"
          ) : r ? (
            <div className="space-y-1">
              <div className="text-xs text-muted">
                De {r.pacote.caso} · {r.pacote.computador} · {r.pacote.gerado_em}
              </div>
              {r.fontes
                .filter((f) => !f.no_caso)
                .map((f) => (
                  <div key={f.sha256} className="text-xs text-warn">
                    A fonte {f.rotulo ?? f.arquivo ?? f.sha256.slice(0, 12)} não está neste caso: os registros dela serão pulados.
                  </div>
                ))}
              {Object.entries(r.por_dominio).map(([d, s]) => (
                <div key={d}>
                  <b>{TITULOS[d] ?? d}</b>: {num(s.novos)} novos · {num(s.iguais)} já existiam · {num(s.conflitos)} em conflito (fica o daqui) ·{" "}
                  {num(s.sem_correspondencia)} sem item correspondente{s.arquivo_diferente > 0 && <> · {num(s.arquivo_diferente)} de arquivo diferente</>}
                </div>
              ))}
              {((r.por_dominio.vozes?.novos ?? 0) > 0 || (r.por_dominio.rostos?.novos ?? 0) > 0) && (
                <div className="text-xs text-warn" data-testid="aviso-agrupar">
                  Vozes e rostos chegam sem grupos: depois de importar, rode "Agrupar vozes" e "Agrupar rostos" na Central de processamento.
                </div>
              )}
              {conflitos > 0 && (
                <div className="space-y-1" data-testid="conflitos">
                  <div className="text-xs text-muted">
                    Conflito = o pacote traz algo que já existe aqui com conteúdo diferente (texto, nota, estado ou itens). Fica o que já estava aqui; nada é
                    sobrescrito.
                  </div>
                  {r.conflitos_exemplos.length > 0 && (
                    <ul className="list-disc pl-5 text-xs" data-testid="conflitos-exemplos">
                      {r.conflitos_exemplos.map((e, i) => (
                        <li key={i} className="break-words">
                          {TITULOS[e.dominio] ?? e.dominio}: {alvoDoExemplo(e)}
                        </li>
                      ))}
                    </ul>
                  )}
                  {r.conflitos_exemplos.length > 0 && r.conflitos_exemplos.length < conflitos && (
                    <div className="text-xs text-muted">
                      Mostrando {num(r.conflitos_exemplos.length)} de {num(conflitos)} conflitos.
                    </div>
                  )}
                </div>
              )}
            </div>
          ) : (
            "Escolha o pacote para ver o que seria mesclado."
          )}
        </div>
      )}
      <div className="mt-4 flex justify-end gap-2">
        <button className="btn" onClick={onClose}>
          Cancelar
        </button>
        {modo === "exportar" ? (
          <button
            className="btn btn-primary"
            disabled={nenhum || lancar.isPending}
            onClick={() => lancar.mutate({ operacao: "exportar_resultados", parametros: { ...escolha, destino: destino || null } })}
          >
            Exportar
          </button>
        ) : (
          <button
            className="btn btn-primary"
            disabled={!r || lancar.isPending}
            onClick={() => lancar.mutate({ operacao: "importar_resultados", parametros: { ...parametros, motivo: "Resultados trazidos de outro computador" } })}
          >
            Importar
          </button>
        )}
      </div>
    </Modal>
  );
}
