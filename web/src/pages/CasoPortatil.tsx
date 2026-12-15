import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { Download, HardDriveDownload, Package } from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, previaDe, urlPacotePortatil } from "@/api/client";
import type { ConversaLeitor, PacotePortatil, Tarefa } from "@/api/types";
import { Cabecalho } from "@/components/Layout";
import { usePastaDestino } from "@/components/PastaDestino";
import { Carregando, Erro, Kpi, useToast } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { dataHora, num, tamanho } from "@/lib/format";
import { nomeFonte, useFontes } from "@/lib/fontes";
import { useMarcadores } from "@/lib/marcadores";

// Caso portátil: o caso numa pasta que abre em qualquer navegador, sem servidor e sem o kinsight. A prévia diz o que
// levaria (e avisa quando a mídia não cabe num pendrive); gerar é uma tarefa como as outras. O recorte vale para o
// pacote inteiro: o que fica de fora não entra em arquivo nenhum.

// Como a mídia vai (o servidor tem os mesmos quatro modos) e quais tipos entram. O modo diz como o tipo vai; a escolha
// de tipos diz quais entram: tipo desmarcado não leva nem original nem miniatura (o item fica só com o texto).
const MODOS_MIDIA: { valor: string; rotulo: string; descricao: string }[] = [
  {
    valor: "originais_e_miniaturas",
    rotulo: "Original e miniatura",
    descricao: "O arquivo original (SHA-256 conferido) e uma miniatura para a galeria abrir rápido.",
  },
  { valor: "originais", rotulo: "Só originais", descricao: "Os arquivos originais, como na extração." },
  {
    valor: "miniaturas",
    rotulo: "Só miniaturas",
    descricao:
      "Imagens reduzidas, quadros de vídeo e capas de PDF: cabe num pendrive, mas o pacote NÃO contém os originais e não serve de prova das mídias. Áudio não tem miniatura e fica fora.",
  },
  { valor: "nenhuma", rotulo: "Sem mídia", descricao: "Só os textos e a análise: nem mídias nem fotos de perfil." },
];
const TIPOS_MIDIA: { valor: string; rotulo: string }[] = [
  { valor: "imagem", rotulo: "Imagens" },
  { valor: "figurinha", rotulo: "Figurinhas" },
  { valor: "video", rotulo: "Vídeos" },
  { valor: "audio", rotulo: "Áudios" },
  { valor: "documento", rotulo: "Documentos (PDF e arquivos)" },
  { valor: "outros", rotulo: "Outros" },
];
const TODOS_OS_TIPOS = TIPOS_MIDIA.map((t) => t.valor);

export default function CasoPortatil() {
  const { podeEditar } = useAuth();
  const nav = useNavigate();
  const toast = useToast();
  const [modulos, setModulos] = useState<string[] | null>(null); // null: os que a prévia marca por padrão
  const [midia, setMidia] = useState("originais_e_miniaturas");
  const [emailsAnexos, setEmailsAnexos] = useState(true);
  const [emailsEml, setEmailsEml] = useState(true);
  const [emailsHtml, setEmailsHtml] = useState(true); // com o módulo E-mails: o HTML original higienizado (a leitura do PC)
  const [levarAcessos, setLevarAcessos] = useState<boolean | null>(null); // null: o padrão do recorte
  const [tiposMidia, setTiposMidia] = useState<string[]>(TODOS_OS_TIPOS);
  const [de, setDe] = useState("");
  const [ate, setAte] = useState("");
  const [relMin, setRelMin] = useState(0);
  const [videoMax, setVideoMax] = useState<number | null>(null);
  // Predefinição: só preenche os campos abaixo (camadas, mídias, contexto); o que o analista mexer depois vale e a
  // predefinição fica registrada no manifesto como "alterada".
  const [predef, setPredef] = useState("");
  const [camadas, setCamadas] = useState<string[] | null>(null); // null: todas
  const [contexto, setContexto] = useState(0);
  const [marcadoresEscolhidos, setMarcadoresEscolhidos] = useState<string[]>([]);
  const marcadoresDoCaso = useMarcadores();
  // Por celular: só os itens das fontes escolhidas; a fonte que ficar de fora não aparece em arquivo nenhum do pacote.
  const fontesDoCaso = useFontes();
  const [fontesEscolhidas, setFontesEscolhidas] = useState<number[]>([]);
  // Conversas: "todas" (padrão) ou só as escolhidas; as mídias, os contatos e os módulos acompanham o que ficou.
  const [escolherConversas, setEscolherConversas] = useState(false);
  const [conversas, setConversas] = useState<number[]>([]);
  const [filtroConversa, setFiltroConversa] = useState("");
  const listaConversas = useQuery({
    queryKey: ["leitor-conversas"],
    queryFn: () => api.get<{ itens: ConversaLeitor[] }>("/leitor/conversas"),
    enabled: escolherConversas,
  });
  const conversasVisiveis = (listaConversas.data?.itens ?? []).filter(
    (c): c is ConversaLeitor & { id: number } =>
      typeof c.id === "number" && (!filtroConversa || `${c.nome} ${c.sub}`.toLowerCase().includes(filtroConversa.toLowerCase())),
  );
  const semConversa = escolherConversas && conversas.length === 0;
  // Senha: cifra o conteúdo do pacote (AES-GCM, aberto no navegador). Só vai na hora de gerar (nunca na prévia) e o
  // pacote com senha não leva mídia.
  const [senha, setSenha] = useState("");
  const [senha2, setSenha2] = useState("");
  const comSenha = senha.length > 0;
  const senhaRuim = comSenha && (senha.length < 8 || senha !== senha2);

  const modoEfetivo = comSenha ? "nenhuma" : midia;
  const levaOriginal = modoEfetivo === "originais" || modoEfetivo === "originais_e_miniaturas";
  const semTipo = modoEfetivo !== "nenhuma" && tiposMidia.length === 0;

  // Sempre a lista explícita (os fixos mais os marcados): lista vazia, para o servidor, quer dizer "todos os prontos".
  const [fixos, setFixos] = useState<string[]>([]);
  // Módulo que precisa de camada (Síntese: fatos; Vozes e rostos: IA) some quando a camada sai do recorte.
  const [exigencias, setExigencias] = useState<Record<string, string[]>>({});
  const [padraoCamadas, setPadraoCamadas] = useState<string[] | null>(null); // o que `camadas: null` quer dizer (ver abaixo)
  const camadasEfetivas = camadas ?? padraoCamadas;
  const faltaCamada = (chave: string) => camadasEfetivas !== null && (exigencias[chave] ?? []).some((x) => !camadasEfetivas.includes(x));
  // Dependências entre módulos (Rede precisa de Pessoas, que precisa de Conversas): o servidor recusa o pacote sem elas.
  const [dependencias, setDependencias] = useState<Record<string, string[]>>({});
  const [semEmails, setSemEmails] = useState(false); // nenhum e-mail no recorte: o módulo E-mails não se aplica (nem serve de porta)
  /** Módulos de `lista` que ficam de pé: sem camada faltando e com todas as dependências também de pé (os fixos sempre contam). */
  const consistentes = (lista: string[]) => {
    let atual = lista.filter((c) => !faltaCamada(c) && !(c === "emails" && semEmails));
    for (;;) {
      const ok = atual.filter((c) => (dependencias[c] ?? []).every((d) => atual.includes(d) || fixos.includes(d)));
      if (ok.length === atual.length) return ok;
      atual = ok;
    }
  };
  const params = {
    conversas: escolherConversas ? conversas : [],
    modulos: modulos === null ? [] : [...fixos, ...consistentes(modulos)],
    midia: comSenha || semTipo ? "nenhuma" : midia, // sem tipo nenhum o servidor recusa; o botão já está desligado
    tipos_midia: tiposMidia.length === TODOS_OS_TIPOS.length ? null : tiposMidia,
    de: de || null,
    ate: ate || null,
    relevancia_min: relMin,
    video_max_mb: levaOriginal ? videoMax : null,
    acessos: levarAcessos,
    emails_html: emailsHtml,
    emails_anexos: emailsAnexos && !comSenha,
    emails_eml: emailsEml && !comSenha,
    camadas,
    contexto,
    marcadores: marcadoresEscolhidos,
    fontes: fontesEscolhidas,
    predefinicao: predef || null,
  };
  // Sem Conversas o pacote é "só mídias": o Explorador (tabela e galeria) é o único lugar onde elas aparecem. Sem ele o servidor
  // recusa o pedido, então a prévia não é pedida e a anterior fica na tela até o analista marcar um dos dois.
  // Os e-mails também são uma porta: "só e-mails" é o pacote com o módulo E-mails e sem Conversas nem Explorador.
  const semConversas = modulos !== null && !params.modulos.includes("conversas");
  const comEmails = params.modulos.includes("emails");
  const soEmails = semConversas && comEmails && !params.modulos.includes("explorador");
  const soMidias = semConversas && !soEmails;
  const semPorta = semConversas && !comEmails && !params.modulos.includes("explorador");
  const previa = useQuery({
    queryKey: ["previa-portatil", params],
    queryFn: () => previaDe("portatil", params),
    enabled: podeEditar && !semPorta,
    placeholderData: keepPreviousData,
  });
  const lista = useQuery({ queryKey: ["portatil-pacotes"], queryFn: () => api.get<{ itens: PacotePortatil[] }>("/portatil/pacotes") });
  const { pasta: pastaDestino, bloco: blocoDestino } = usePastaDestino();
  const gerar = useMutation({
    mutationFn: () =>
      api.post<Tarefa>("/tarefas", { operacao: "portatil", parametros: { ...params, senha: comSenha ? senha : null, pasta_destino: pastaDestino } }),
    onSuccess: (t) => nav(`/tarefas/${t.id}`),
    onError: (e) => toast(e instanceof Error ? e.message : String(e), "erro"),
  });
  const pv = previa.data;
  useEffect(() => {
    const f = pv?.modulos.filter((m) => m.fixo).map((m) => m.chave);
    if (f?.length) setFixos(f);
    if (pv) setExigencias(Object.fromEntries(pv.modulos.map((m) => [m.chave, m.exige_camadas])));
    if (pv) setSemEmails(pv.emails_no_recorte === 0);
    if (pv) setDependencias(Object.fromEntries(pv.modulos.map((m) => [m.chave, m.depende])));
  }, [pv]);
  const todasCamadas = pv?.camadas.map((c) => c.chave) ?? [];
  // `null` ao servidor = as camadas padrão do recorte, que NÃO incluem as só do portátil (grupos de rostos e de vozes). Guarda-se
  // aqui o que esse padrão é, pela primeira prévia sem escolha; qualquer conjunto diferente dele (a predefinição Equipe, por
  // exemplo) vai como lista explícita. Tratar "todas as camadas da lista" como `null` pedia os módulos de rostos sem a camada.
  useEffect(() => {
    if (pv && camadas === null && padraoCamadas === null) setPadraoCamadas(pv.camadas.filter((c) => c.ativa).map((c) => c.chave));
  }, [pv, camadas, padraoCamadas]);
  const camadasAtivas = camadasEfetivas ?? todasCamadas;
  const igualAoPadrao = (c: string[]) => !!padraoCamadas && c.length === padraoCamadas.length && c.every((x) => padraoCamadas.includes(x));
  const escolherPredefinicao = (chave: string) => {
    setPredef(chave);
    const d = pv?.predefinicoes.find((x) => x.chave === chave);
    if (!d) return; // "Personalizado": mantém os campos como estão
    setCamadas(igualAoPadrao(d.camadas) ? null : d.camadas);
    setMidia(d.midia);
    setTiposMidia(d.tipos_midia);
    setContexto(d.contexto);
    if (chave !== "prova") setMarcadoresEscolhidos([]);
  };
  const alternarCamada = (chave: string) => {
    const novas = camadasAtivas.includes(chave) ? camadasAtivas.filter((c) => c !== chave) : [...camadasAtivas, chave];
    setCamadas(igualAoPadrao(novas) ? null : novas);
  };
  const faltaMarcador = predef === "prova" && marcadoresEscolhidos.length === 0;
  const marcados = consistentes(modulos ?? pv?.modulos.filter((m) => m.selecionado && !m.fixo).map((m) => m.chave) ?? []);
  const titulo = (chave: string) => pv?.modulos.find((m) => m.chave === chave)?.titulo ?? chave;
  const alternar = (chave: string) => {
    if (marcados.includes(chave)) {
      // Tirar um módulo tira também os que dependem dele.
      const sai = new Set([chave]);
      for (let mudou = true; mudou;) {
        mudou = false;
        for (const c of marcados) {
          if (sai.has(c) || !(dependencias[c] ?? []).some((d) => sai.has(d))) continue;
          sai.add(c);
          mudou = true;
        }
      }
      setModulos(marcados.filter((c) => !sai.has(c)));
      if (sai.size > 1)
        toast(
          `Também saíram do pacote: ${[...sai]
            .filter((c) => c !== chave)
            .map(titulo)
            .join(", ")} (dependem de ${titulo(chave)}).`,
          "ok",
        );
    } else {
      // Pôr um módulo põe também o que ele exige.
      const entra = new Set<string>();
      const puxar = (c: string) => {
        if (entra.has(c) || fixos.includes(c)) return;
        entra.add(c);
        (dependencias[c] ?? []).forEach(puxar);
      };
      puxar(chave);
      setModulos([...new Set([...marcados, ...entra])]);
      if (entra.size > 1)
        toast(
          `Também entraram no pacote: ${[...entra]
            .filter((c) => c !== chave)
            .map(titulo)
            .join(", ")} (${titulo(chave)} precisa deles).`,
          "ok",
        );
    }
  };

  return (
    <div className="flex h-full flex-col">
      <Cabecalho titulo="Caso portátil" sub="O caso numa pasta que abre em qualquer navegador, sem servidor, sem internet e sem o kinsight.">
        {podeEditar && (
          <button
            className="btn btn-primary"
            disabled={!pv || (pv.itens === 0 && pv.emails === 0) || gerar.isPending || faltaMarcador || senhaRuim || semTipo || semConversa || semPorta}
            onClick={() => gerar.mutate()}
          >
            <Package className="size-4" /> Gerar pacote
          </button>
        )}
      </Cabecalho>
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-6">
        {podeEditar && (
          <div className="grid gap-4 lg:grid-cols-2">
            <div className="card space-y-3 p-4">
              <div className="text-sm font-medium">O que levar</div>
              {!pv ? (
                <Carregando />
              ) : (
                pv.modulos.map((m) => (
                  <label key={m.chave} className="flex items-start gap-2 text-sm" title={m.pronto ? undefined : `Chega na ${m.fase}`}>
                    <input
                      type="checkbox"
                      className="mt-1"
                      checked={!faltaCamada(m.chave) && (m.fixo || marcados.includes(m.chave))}
                      disabled={m.fixo || !m.pronto || faltaCamada(m.chave) || (m.chave === "emails" && semEmails)}
                      onChange={() => alternar(m.chave)}
                    />
                    <span>
                      {m.titulo}
                      {m.fixo && <span className="chip ml-2 py-0 text-[0.625rem]">sempre</span>}
                      {!m.pronto && <span className="chip ml-2 py-0 text-[0.625rem]">em breve · {m.fase}</span>}
                      {m.chave === "emails" && semEmails && <span className="chip ml-2 py-0 text-[0.625rem]">sem e-mails no recorte</span>}
                      {m.pronto && faltaCamada(m.chave) && (
                        <span className="chip ml-2 border-warn/50 py-0 text-[0.625rem] text-warn">
                          precisa de: {m.exige_camadas.map((c) => pv?.camadas.find((x) => x.chave === c)?.rotulo ?? c).join(", ")}
                        </span>
                      )}
                      <span className="block text-xs text-muted">{m.descricao}</span>
                    </span>
                  </label>
                ))
              )}
              {marcados.includes("emails") && (
                <fieldset className="space-y-1 text-xs text-muted">
                  <legend className="mb-1 font-medium">E-mails (o texto vai sempre)</legend>
                  <label className="flex items-start gap-2">
                    <input
                      type="checkbox"
                      className="mt-0.5"
                      disabled={comSenha}
                      checked={emailsAnexos && !comSenha}
                      onChange={(e) => setEmailsAnexos(e.target.checked)}
                    />
                    <span>Arquivos dos anexos (não depende da escolha de mídias; HTML e SVG vão com o nome neutralizado)</span>
                  </label>
                  <label className="flex items-start gap-2">
                    <input
                      type="checkbox"
                      className="mt-0.5"
                      disabled={comSenha}
                      checked={emailsEml && !comSenha}
                      onChange={(e) => setEmailsEml(e.target.checked)}
                    />
                    <span>Arquivo .eml original de cada e-mail</span>
                  </label>
                  <label className="flex items-start gap-2">
                    <input type="checkbox" className="mt-0.5" checked={emailsHtml} onChange={(e) => setEmailsHtml(e.target.checked)} />
                    <span>HTML original na leitura (higienizado, sem script e sem imagem remota; pesa bem mais)</span>
                  </label>
                  {comSenha && <div>Pacote com senha não leva arquivo de anexo nem .eml (ficariam à mostra).</div>}
                </fieldset>
              )}
              {soEmails && (
                <div className="rounded-lg border border-border p-2 text-xs text-muted" role="status">
                  Pacote só de e-mails: a página E-mails e a Integridade, sem a página de conversas.
                </div>
              )}
              {soMidias && (
                <div className={`rounded-lg border p-2 text-xs ${semPorta ? "border-warn/50 text-warn" : "border-border text-muted"}`} role="status">
                  {semPorta
                    ? "Sem Conversas, as mídias só aparecem no Explorador e Análise: marque-o para poder gerar."
                    : "Pacote só de mídias: fotos, vídeos, áudios e documentos, sem o texto das mensagens, sem a página de conversas e sem os módulos que dependem delas (Pessoas, Rede, Síntese…)."}
                </div>
              )}
              <div className="space-y-2 border-t border-border pt-3">
                <div className="text-sm font-medium">
                  {soEmails ? "De quais conversas vêm os e-mails" : soMidias ? "De quais conversas vêm as mídias" : "Quais conversas"}
                </div>
                <label className="flex items-center gap-2 text-sm">
                  <input type="radio" name="conversas-portatil" checked={!escolherConversas} onChange={() => setEscolherConversas(false)} />
                  Todas as conversas do caso
                </label>
                <label className="flex items-center gap-2 text-sm">
                  <input type="radio" name="conversas-portatil" checked={escolherConversas} onChange={() => setEscolherConversas(true)} />
                  Só as que eu escolher <span className="text-xs text-muted">— as mídias e os módulos levam apenas o que é delas</span>
                </label>
                {escolherConversas && (
                  <div className="rounded-lg border border-border">
                    <input
                      className="input w-full rounded-b-none border-0 border-b border-border text-xs"
                      placeholder="Filtrar conversas…"
                      value={filtroConversa}
                      onChange={(e) => setFiltroConversa(e.target.value)}
                    />
                    <div className="max-h-56 overflow-y-auto p-1">
                      {listaConversas.isLoading && <Carregando />}
                      {conversasVisiveis.map((c) => (
                        <label key={c.id} className="flex items-center gap-2 rounded px-2 py-1 text-xs hover:bg-surface-2">
                          <input
                            type="checkbox"
                            className="accent-[var(--accent)]"
                            checked={conversas.includes(c.id)}
                            onChange={() => setConversas((a) => (a.includes(c.id) ? a.filter((x) => x !== c.id) : [...a, c.id]))}
                          />
                          <span className="min-w-0 flex-1 truncate">{c.nome}</span>
                          <span className="text-faint">{num(c.n)} itens</span>
                        </label>
                      ))}
                    </div>
                    <div className="flex items-center justify-between border-t border-border px-2 py-1 text-[0.6875rem] text-faint">
                      <span>{conversas.length} escolhida(s)</span>
                      <span className="flex gap-3">
                        <button
                          type="button"
                          className="underline"
                          onClick={() => setConversas([...new Set([...conversas, ...conversasVisiveis.map((c) => c.id)])])}
                        >
                          marcar as listadas
                        </button>
                        <button type="button" className="underline" onClick={() => setConversas([])}>
                          limpar
                        </button>
                      </span>
                    </div>
                  </div>
                )}
                {semConversa && <div className="text-xs text-warn">Escolha ao menos uma conversa (ou volte para “todas”).</div>}
              </div>
            </div>
            <div className="card space-y-3 p-4">
              <div className="text-sm font-medium">Recorte</div>
              <label className="block text-xs text-muted">
                Predefinição
                <select className="input mt-1 block w-full text-sm" value={predef} onChange={(e) => escolherPredefinicao(e.target.value)}>
                  <option value="">Personalizado</option>
                  {pv?.predefinicoes.map((d) => (
                    <option key={d.chave} value={d.chave}>
                      {d.titulo}
                    </option>
                  ))}
                </select>
                {predef && <span className="mt-1 block text-xs text-faint">{pv?.predefinicoes.find((d) => d.chave === predef)?.descricao}</span>}
              </label>
              {predef === "prova" && (
                <div className="space-y-1" role="group" aria-label="Marcadores da prova">
                  <div className="text-xs text-muted">Marcadores a levar (só os itens com algum deles, com o contexto):</div>
                  <div className="flex flex-wrap gap-1.5">
                    {marcadoresDoCaso.lista.map((m) => (
                      <button
                        key={m.nome}
                        type="button"
                        aria-pressed={marcadoresEscolhidos.includes(m.nome)}
                        className="chip"
                        style={marcadoresEscolhidos.includes(m.nome) ? { background: m.cor, color: marcadoresDoCaso.texto(m.nome) } : undefined}
                        onClick={() => setMarcadoresEscolhidos((l) => (l.includes(m.nome) ? l.filter((x) => x !== m.nome) : [...l, m.nome]))}
                      >
                        {m.nome}
                      </button>
                    ))}
                    {marcadoresDoCaso.lista.length === 0 && <span className="text-xs text-faint">O caso não tem marcadores.</span>}
                  </div>
                </div>
              )}
              <details className="text-sm">
                <summary className="cursor-pointer text-xs text-muted">
                  Camadas da análise: {camadasAtivas.length} de {todasCamadas.length}
                </summary>
                <div className="mt-2 space-y-1.5">
                  {pv?.camadas.map((c) => (
                    <label key={c.chave} className="flex items-start gap-2 text-xs">
                      <input type="checkbox" className="mt-0.5" checked={camadasAtivas.includes(c.chave)} onChange={() => alternarCamada(c.chave)} />
                      <span>
                        {c.rotulo}
                        <span className="block text-faint">{c.descricao}</span>
                      </span>
                    </label>
                  ))}
                </div>
              </details>
              <fieldset className="space-y-1.5 rounded-lg border border-border p-3" aria-label="Mídias do pacote">
                <legend className="px-1 text-xs text-muted">Mídias e fotos de perfil</legend>
                {MODOS_MIDIA.map((m) => (
                  <label key={m.valor} className="flex items-start gap-2 text-sm">
                    <input
                      type="radio"
                      name="midia-portatil"
                      className="mt-1"
                      checked={modoEfetivo === m.valor}
                      disabled={comSenha && m.valor !== "nenhuma"}
                      onChange={() => setMidia(m.valor)}
                    />
                    <span>
                      {m.rotulo}
                      <span className="block text-xs text-faint">{m.descricao}</span>
                    </span>
                  </label>
                ))}
                {comSenha && <div className="text-xs text-faint">O pacote com senha não leva mídia.</div>}
                {modoEfetivo !== "nenhuma" && (
                  <div className="space-y-1 pt-1" role="group" aria-label="Tipos de mídia">
                    <div className="text-xs text-muted">Tipos a levar (o que ficar desmarcado não vai nem em miniatura):</div>
                    {TIPOS_MIDIA.map((t) => {
                      const n = pv?.por_tipo.find((x) => x.tipo === t.valor);
                      const semMiniatura = modoEfetivo === "miniaturas" && t.valor === "audio";
                      return (
                        <label key={t.valor} className="flex flex-wrap items-center gap-2 text-xs">
                          <input
                            type="checkbox"
                            checked={tiposMidia.includes(t.valor)}
                            onChange={() => setTiposMidia((l) => (l.includes(t.valor) ? l.filter((x) => x !== t.valor) : [...l, t.valor]))}
                          />
                          {t.rotulo}
                          {n && n.arquivos > 0 && (
                            <span className="text-faint">
                              {num(n.arquivos)} no recorte · {tamanho(n.bytes)}
                              {semMiniatura ? " · sem miniatura: fica fora" : ""}
                            </span>
                          )}
                        </label>
                      );
                    })}
                    {semTipo && <div className="text-xs text-warn">Escolha ao menos um tipo, ou “Sem mídia”.</div>}
                  </div>
                )}
              </fieldset>
              <div className="space-y-1.5 rounded-lg border border-border p-3" role="group" aria-label="Proteção por senha">
                <div className="text-xs text-muted">
                  Senha do pacote (opcional): cifra todo o conteúdo (AES-256-GCM) e é pedida ao abrir no navegador. Ela não fica gravada em lugar nenhum: sem
                  ela o pacote não abre. A integridade (verificar.py) se confere sem a senha.
                </div>
                <div className="flex flex-wrap gap-2">
                  <input
                    type="password"
                    autoComplete="new-password"
                    className="input w-56 text-sm"
                    placeholder="Senha (8 caracteres ou mais)"
                    aria-label="Senha do pacote"
                    value={senha}
                    onChange={(e) => setSenha(e.target.value)}
                  />
                  <input
                    type="password"
                    autoComplete="new-password"
                    className="input w-56 text-sm"
                    placeholder="Repita a senha"
                    aria-label="Repita a senha"
                    value={senha2}
                    onChange={(e) => setSenha2(e.target.value)}
                    disabled={!comSenha}
                  />
                </div>
                {senhaRuim && (
                  <div className="text-xs text-warn" role="status">
                    {senha.length < 8 ? "A senha precisa de pelo menos 8 caracteres." : "As duas senhas não são iguais."}
                  </div>
                )}
              </div>
              {fontesDoCaso.varias && (
                <div className="space-y-1" role="group" aria-label="Fontes do pacote">
                  <div className="text-xs text-muted">
                    Fontes a levar{fontesEscolhidas.length === 0 ? ": todas" : ""}. O que ficar de fora não aparece em arquivo nenhum do pacote.
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {fontesDoCaso.lista.map((f) => (
                      <button
                        key={f.id}
                        type="button"
                        aria-pressed={fontesEscolhidas.includes(f.id)}
                        className={fontesEscolhidas.includes(f.id) ? "chip border-accent bg-accent-soft text-accent" : "chip"}
                        onClick={() => setFontesEscolhidas((l) => (l.includes(f.id) ? l.filter((x) => x !== f.id) : [...l, f.id]))}
                      >
                        {nomeFonte(f, f.id)}
                      </button>
                    ))}
                  </div>
                </div>
              )}
              <div className="flex flex-wrap gap-3 text-xs text-muted">
                <label>
                  De
                  <input type="date" className="input mt-1 block text-sm" value={de} onChange={(e) => setDe(e.target.value)} />
                </label>
                <label>
                  Até
                  <input type="date" className="input mt-1 block text-sm" value={ate} onChange={(e) => setAte(e.target.value)} />
                </label>
                <label>
                  Relevância mínima
                  <select className="input mt-1 block text-sm" value={relMin} onChange={(e) => setRelMin(Number(e.target.value))}>
                    <option value={0}>Todas</option>
                    <option value={1}>Baixa +</option>
                    <option value={2}>Média +</option>
                    <option value={3}>Alta</option>
                  </select>
                </label>
                <label>
                  Contexto (mensagens)
                  <input
                    type="number"
                    min={0}
                    max={50}
                    className="input mt-1 block w-24 text-sm"
                    value={contexto}
                    onChange={(e) => setContexto(Math.min(50, Math.max(0, Number(e.target.value) || 0)))}
                  />
                </label>
                <label>
                  Vídeos até (MB)
                  <input
                    type="number"
                    min={1}
                    className="input mt-1 block w-24 text-sm"
                    disabled={!levaOriginal}
                    placeholder="sem limite"
                    value={videoMax ?? ""}
                    onChange={(e) => setVideoMax(e.target.value ? Math.max(1, Number(e.target.value)) : null)}
                  />
                </label>
              </div>
              {!!pv?.acessos && (
                <label className="flex items-start gap-2 text-xs">
                  <input
                    type="checkbox"
                    className="mt-0.5"
                    checked={levarAcessos ?? marcadoresEscolhidos.length === 0}
                    onChange={(e) => setLevarAcessos(e.target.checked)}
                  />
                  <span>
                    Levar os acessos às contas ({num(pv.acessos)})
                    <span className="block text-faint">
                      Logins, IPs e aparelhos do retorno do Google, no “No mesmo momento”. São da conta, não de uma conversa: vão os das fontes com item no
                      pacote, no período escolhido (sem período, todos), mesmo que o recorte leve poucas mensagens. Num recorte por marcadores a caixa vem
                      desmarcada.
                    </span>
                  </span>
                </label>
              )}
              <div className="text-xs text-faint">O que ficar fora do recorte não entra em arquivo nenhum do pacote, nem no índice de busca.</div>
            </div>
          </div>
        )}

        {podeEditar && previa.error && <Erro erro={previa.error} />}
        {pv && (
          <div className="space-y-3">
            <div className="grid gap-3 md:grid-cols-4">
              <Kpi rotulo="Conversas" valor={num(pv.conversas)} icone={<Package />} />
              <Kpi rotulo="Itens" valor={num(pv.itens)} detalhe={`de ${num(pv.itens_total)} no caso`} icone={<Package />} />
              {pv.emails > 0 && <Kpi rotulo="E-mails" valor={num(pv.emails)} detalhe="no módulo E-mails" icone={<Package />} />}
              <Kpi
                rotulo="Arquivos de mídia"
                valor={num(pv.arquivos)}
                detalhe={`${tamanho(pv.bytes_midia)}${pv.miniaturas ? ` · ${num(pv.miniaturas)} miniaturas` : ""}`}
                icone={<HardDriveDownload />}
                tom="accent-2"
              />
              <Kpi rotulo="Textos e índice" valor={`~${tamanho(pv.bytes_dados)}`} icone={<HardDriveDownload />} />
            </div>
            {pv.recorte.length > 0 && <div className="text-xs text-muted">Recorte: {pv.recorte.join(" · ")}</div>}
            {pv.avisos.map((a) => (
              <div key={a} className="card border-warn/40 p-3 text-sm text-warn">
                {a}
              </div>
            ))}
          </div>
        )}

        {podeEditar && <div className="card p-4">{blocoDestino}</div>}

        <div className="card p-4">
          <div className="mb-2 text-sm font-medium">Pacotes gerados</div>
          {lista.isLoading ? (
            <Carregando />
          ) : lista.error ? (
            <Erro erro={lista.error} />
          ) : !lista.data?.itens.length ? (
            <div className="text-sm text-muted">Nenhum pacote gerado ainda.</div>
          ) : (
            <div className="space-y-2">
              {lista.data.itens.map((p) => (
                <div key={p.nome} className="rounded-lg border border-border p-3 text-sm">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-medium">{dataHora(p.gerado_em)}</span>
                    <span className="text-xs text-muted">
                      {p.gerado_por}
                      {p.conteudo &&
                        ` · ${num(p.conteudo.conversas)} conversas · ${num(p.conteudo.itens)} itens · ${num(p.conteudo.arquivos_copiados)} arquivos${p.conteudo.miniaturas ? ` · ${num(p.conteudo.miniaturas)} miniaturas` : ""}`}
                    </span>
                  </div>
                  <div className="mt-2 flex flex-wrap items-center gap-2">
                    <a className="btn px-2 py-0.5 text-xs" href={urlPacotePortatil(p.nome)}>
                      <Download className="size-3" /> {p.nome}.zip <span className="text-faint">{tamanho(p.bytes)}</span>
                    </a>
                    <span className="text-xs text-faint">descompacte e abra index.html; verificar.py confere os SHA-256</span>
                  </div>
                  <div className="mt-1.5 break-all font-mono text-[0.625rem] text-faint" title="SHA-256 do manifesto">
                    manifesto {p.manifesto_sha256}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
