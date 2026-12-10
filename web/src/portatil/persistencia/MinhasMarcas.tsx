import { baixar } from "@/lib/baixar";
import { Download, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { type MarcasLocais, type PreviaImportacao, ler, nomeDoArquivo, previaImportacao, serializar } from "../marcasLocais";
import { estadoLocal, importarMarcacoes, nomesAnalistaVisiveis, restaurarDoAnalista } from "../servidor/revisaoLocal";
import { carregar } from "../adaptador";
import { alvoDasMarcas } from "../emails";

interface Pendente {
  entrada: MarcasLocais;
  previa: PreviaImportacao;
}

/** Levar e trazer as marcações próprias (marcadores e os itens marcados) entre pacotes do mesmo caso: o arquivo é v2 e leva o caso_uid;
 * traz sempre com prévia e confirmação, e nunca tira nada do que já está marcado aqui. */
const plural = (n: number, um: string, varios: string) => `${n} ${n === 1 ? um : varios}`;

export default function MinhasMarcas({ pacote, caso }: { pacote: string; caso: string | null }) {
  const arquivo = useRef<HTMLInputElement>(null);
  const [mensagem, setMensagem] = useState<string | null>(null);
  const [pendente, setPendente] = useState<Pendente | null>(null);

  const levar = () => {
    const marcas = estadoLocal().marcas;
    if (!marcas.marcadores.length) return setMensagem("Você ainda não marcou nada neste pacote.");
    baixar(new Blob([serializar(marcas, new Date().toISOString(), caso)], { type: "application/json" }), nomeDoArquivo(pacote));
    setMensagem(null);
  };
  const falhou = (e: unknown) => setMensagem(`Não foi possível trazer as marcas: ${e instanceof Error ? e.message : "erro ao ler o pacote"}`);
  const trazer = async (f: File | undefined) => {
    if (!f) return;
    try {
      const r = ler(await f.text(), { pacote, caso });
      if ("erro" in r) return setMensagem(r.erro);
      const { meta, t } = await alvoDasMarcas({ carregar });
      setMensagem(null);
      setPendente({ entrada: r.ok, previa: previaImportacao(estadoLocal().marcas, r.ok, nomesAnalistaVisiveis(meta), new Set(t.id)) });
    } catch (e) {
      falhou(e);
    }
  };
  const confirmar = async () => {
    if (!pendente) return;
    try {
      const { meta, t } = await alvoDasMarcas({ carregar });
      importarMarcacoes(meta, t, pendente.entrada);
      window.location.reload(); // a interface relê as marcas
    } catch (e) {
      falhou(e);
    }
  };
  const adotados = estadoLocal().marcas.adotados?.length ?? 0;
  const restaurar = () => {
    if (
      !window.confirm(
        "Devolver os marcadores do analista ao que o pacote traz? O que você mudou neles (marcas postas ou tiradas, nome, cor, apagados) será descartado, só neste navegador.",
      )
    )
      return;
    const r = restaurarDoAnalista();
    if ("erro" in r) return setMensagem(r.erro);
    window.location.reload(); // a interface relê as marcas
  };
  const p = pendente?.previa;
  const marcasNovas = p ? [...p.novos, ...p.juntam].reduce((s, x) => s + x.itens, 0) : 0;

  return (
    <section className="mt-4 border-t border-border px-2 pt-3" aria-label="Minhas marcas">
      <div className="text-xs font-medium uppercase tracking-wider text-faint">Minhas marcas</div>
      <p className="mt-1 text-xs text-faint">Seus marcadores ficam neste navegador. Leve-os em arquivo para outro pacote do mesmo caso.</p>
      {mensagem && (
        <p className="mt-1 text-xs text-warn" role="status">
          {mensagem}
        </p>
      )}
      <div className="mt-2 flex flex-wrap gap-1">
        <button className="btn btn-ghost px-2 py-1 text-xs" onClick={levar} title="Baixar um arquivo com os seus marcadores e as mensagens marcadas">
          <Download className="size-3.5" /> Levar marcas
        </button>
        <button
          className="btn btn-ghost px-2 py-1 text-xs"
          onClick={() => arquivo.current?.click()}
          title="Trazer as marcas de um arquivo de outro pacote deste caso"
        >
          <Upload className="size-3.5" /> Trazer marcas
        </button>
        <input
          ref={arquivo}
          type="file"
          accept="application/json,.json"
          className="hidden"
          aria-label="Marcas em arquivo (.json)"
          onChange={(x) => {
            void trazer(x.target.files?.[0]);
            x.target.value = "";
          }}
        />
      </div>
      {adotados > 0 && (
        <div className="mt-1">
          <button className="btn btn-ghost px-2 py-1 text-xs" onClick={restaurar} title="Desfazer as mudanças nos marcadores que vieram do analista">
            Restaurar marcadores do analista ({adotados})
          </button>
        </div>
      )}
      {pendente && p && (
        <div className="card mt-2 p-2 text-xs" role="dialog" aria-label="Trazer marcas">
          <div className="font-medium">Trazer marcas</div>
          <ul className="mt-1 list-disc pl-4">
            <li>
              {plural(p.novos.length, "marcador novo", "marcadores novos")}: {p.novos.map((x) => `${x.nome} (${x.itens})`).join(", ") || "—"}
            </li>
            <li>
              {plural(p.juntam.length, "já existe e será juntado", "já existem e serão juntados")}:{" "}
              {p.juntam.map((x) => `${x.nome} (+${x.itens})`).join(", ") || "—"}
            </li>
            {p.recusados.length > 0 && <li className="text-warn">Fora, por serem nomes de marcador do analista: {p.recusados.join(", ")}</li>}
            {p.foraDoPacote > 0 && <li>{plural(p.foraDoPacote, "marca", "marcas")} de mensagens que este pacote não leva: de fora.</li>}
          </ul>
          <p className="mt-1 text-faint">{plural(marcasNovas, "marca", "marcas")} a acrescentar. Nada do que você já marcou aqui é tirado.</p>
          <div className="mt-2 flex gap-1">
            <button className="btn px-2 py-1 text-xs" onClick={() => void confirmar()} disabled={!p.novos.length && !marcasNovas}>
              Trazer
            </button>
            <button className="btn btn-ghost px-2 py-1 text-xs" onClick={() => setPendente(null)}>
              Cancelar
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
