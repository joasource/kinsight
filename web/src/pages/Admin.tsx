import { DatabaseBackup, History, Paintbrush, ScrollText, ServerCog, ShieldAlert, Sparkles, Table2, Users } from "lucide-react";
import { useState } from "react";
import { Cabecalho } from "@/components/Layout";
import { Segmentado } from "@/components/ui";
import { BackupsTab, OperacoesTab } from "./AdminControle";
import { DadosTab } from "./AdminDados";
import { ProdutosTab } from "./AdminProdutos";
import { PersonalizacaoTab } from "./AdminPersonalizacao";
import { UsuariosTab } from "./admin/usuarios";
import { AuditoriaTab } from "./admin/auditoria";
import { SistemaTab } from "./admin/sistema";
import { LogTab } from "./admin/log";

// LogTab.test importa daqui.
export { LogTab };

export default function Admin() {
  const [aba, setAba] = useState<"usuarios" | "operacoes" | "produtos" | "dados" | "backups" | "personalizacao" | "auditoria" | "sistema" | "log">("usuarios");
  return (
    <div className="flex h-full flex-col">
      <Cabecalho
        titulo="Administração"
        sub="Usuários (de todos os casos), operações e backups do administrador, padrão de exibição da equipe, trilha de auditoria, registro de execuções do caso e log técnico do servidor."
      >
        <Segmentado
          valor={aba}
          onChange={setAba}
          opcoes={[
            {
              valor: "usuarios",
              rotulo: (
                <span className="flex items-center gap-1.5">
                  <Users className="size-3.5" /> Usuários
                </span>
              ),
            },
            {
              valor: "operacoes",
              rotulo: (
                <span className="flex items-center gap-1.5">
                  <ShieldAlert className="size-3.5" /> Operações
                </span>
              ),
            },
            {
              valor: "produtos",
              rotulo: (
                <span className="flex items-center gap-1.5">
                  <Sparkles className="size-3.5" /> Produtos
                </span>
              ),
            },
            {
              valor: "dados",
              rotulo: (
                <span className="flex items-center gap-1.5">
                  <Table2 className="size-3.5" /> Dados
                </span>
              ),
            },
            {
              valor: "backups",
              rotulo: (
                <span className="flex items-center gap-1.5">
                  <DatabaseBackup className="size-3.5" /> Backups
                </span>
              ),
            },
            {
              valor: "personalizacao",
              rotulo: (
                <span className="flex items-center gap-1.5">
                  <Paintbrush className="size-3.5" /> Personalização
                </span>
              ),
            },
            {
              valor: "auditoria",
              rotulo: (
                <span className="flex items-center gap-1.5">
                  <History className="size-3.5" /> Auditoria
                </span>
              ),
            },
            {
              valor: "sistema",
              rotulo: (
                <span className="flex items-center gap-1.5">
                  <ServerCog className="size-3.5" /> Execuções
                </span>
              ),
            },
            {
              valor: "log",
              rotulo: (
                <span className="flex items-center gap-1.5">
                  <ScrollText className="size-3.5" /> Log
                </span>
              ),
            },
          ]}
        />
      </Cabecalho>
      <div className="min-h-0 flex-1 overflow-y-auto p-6">
        {aba === "usuarios" && <UsuariosTab />}
        {aba === "operacoes" && <OperacoesTab />}
        {aba === "produtos" && <ProdutosTab />}
        {aba === "dados" && <DadosTab />}
        {aba === "backups" && <BackupsTab />}
        {aba === "personalizacao" && <PersonalizacaoTab />}
        {aba === "auditoria" && <AuditoriaTab />}
        {aba === "sistema" && <SistemaTab />}
        {aba === "log" && <LogTab />}
      </div>
    </div>
  );
}
