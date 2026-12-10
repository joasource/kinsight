import { useQuery } from "@tanstack/react-query";
import { Database, FileSearch, FolderSync, Plus, Shuffle, Smartphone } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import type { Fonte, RetornosGoogle } from "@/api/types";
import { Cabecalho } from "@/components/Layout";
import { Carregando, Erro } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { CartaoFonte } from "./fontes/CartaoFonte";
import { LerFormatos } from "./fontes/Formatos";
import { LevarResultados, ReapontarCaminhos } from "./fontes/Resultados";

export default function Fontes() {
  const { podeEditar, admin } = useAuth();
  const [janela, setJanela] = useState<"caminhos" | "resultados" | "formatos" | null>(null);
  const { data, isLoading, error } = useQuery({ queryKey: ["fontes"], queryFn: () => api.get<Fonte[]>("/fontes") });
  // só para saber se há retorno de dados cadastrais (o ofício só de IMEI não tem fonte): mostra o atalho da página
  const retornos = useQuery({ queryKey: ["google-retornos"], queryFn: () => api.get<RetornosGoogle>("/google/retornos") });
  return (
    <div className="flex h-full flex-col">
      <Cabecalho titulo="Fontes de dados" sub="O que foi importado neste caso, com origem, hash e situação dos arquivos.">
        {admin && (
          <>
            <button className="btn" onClick={() => setJanela("caminhos")} title="Conserta os caminhos gravados no banco (caso levado de outro computador)">
              <FolderSync className="size-4" /> Reapontar caminhos
            </button>
            <button className="btn" onClick={() => setJanela("resultados")} title="Levar só transcrições e texto das mídias de um computador para outro">
              <Shuffle className="size-4" /> Levar resultados
            </button>
          </>
        )}
        {!!retornos.data?.retornos.length && (
          <Link to="/fontes/retornos-google" className="btn" title="Ofícios de dados cadastrais do Google e os aparelhos e contas consultados">
            <Smartphone className="size-4" /> Retornos do Google
          </Link>
        )}
        {podeEditar && (
          <button
            className="btn"
            onClick={() => setJanela("formatos")}
            title="Guarda o formato dos arquivos, para o Leitor abrir conversas grandes mais rápido"
          >
            <FileSearch className="size-4" /> Ler formatos
          </button>
        )}
        {podeEditar && (
          <Link to="/fontes/importar" className="btn btn-primary">
            <Plus className="size-4" /> Importar dados
          </Link>
        )}
      </Cabecalho>
      {janela === "caminhos" && <ReapontarCaminhos onClose={() => setJanela(null)} />}
      {janela === "formatos" && <LerFormatos onClose={() => setJanela(null)} />}
      {janela === "resultados" && <LevarResultados onClose={() => setJanela(null)} />}
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-6">
        {error ? (
          <Erro erro={error} />
        ) : isLoading ? (
          <Carregando />
        ) : !data?.length ? (
          <div className="card mx-auto flex max-w-lg flex-col items-center p-10 text-center">
            <div className="rounded-2xl bg-accent-soft p-4 text-accent">
              <Database className="size-7" />
            </div>
            <div className="mt-4 text-lg font-semibold">Nenhuma fonte importada</div>
            <div className="mt-1 text-sm text-muted">
              Escolha o CSV exportado pelo IPED (e a pasta dos áudios) ou um relatório UFDR do Cellebrite. Você verá uma pré-visualização antes de gravar
              qualquer coisa.
            </div>
            {podeEditar && (
              <Link to="/fontes/importar" className="btn btn-primary mt-5">
                <Plus className="size-4" /> Importar dados
              </Link>
            )}
          </div>
        ) : (
          data.map((f) => <CartaoFonte key={f.id} f={f} ativas={data.filter((x) => !x.fora_em).length} />)
        )}
      </div>
    </div>
  );
}
