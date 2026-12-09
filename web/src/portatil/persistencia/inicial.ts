// Importado primeiro por `main.tsx`: os módulos da interface leem `localStorage` assim que carregam (a cópia das preferências), e a
// essa altura ele já tem de ser o do pacote (vazio), não o do navegador, que é um só para todo arquivo local.
import { instalarArmazem } from "./armazem";

instalarArmazem();
