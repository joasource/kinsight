// Roda da raiz do repositório (npm run lint), para alcançar também o leitor exportado,
// que fica no pacote Python. Os padrões com **/ valem tanto de lá quanto de dentro de web/ (editor).
import js from "@eslint/js";
import globals from "globals";
import reactHooks from "eslint-plugin-react-hooks";
import tseslint from "typescript-eslint";

export default tseslint.config(
  { ignores: ["**/node_modules/", "**/dist/", "**/api/static/", "**/api/schema.d.ts", "**/e2e/.*/"] },
  {
    files: ["**/src/**/*.{ts,tsx}"],
    extends: [js.configs.recommended, ...tseslint.configs.recommended],
    languageOptions: { ecmaVersion: 2022, globals: globals.browser },
    plugins: { "react-hooks": reactHooks },
    rules: {
      "react-hooks/rules-of-hooks": "error",
      "react-hooks/exhaustive-deps": "error",
      // `_` à frente marca o que fica sem uso de propósito (desestruturação para descartar campos).
      "@typescript-eslint/no-unused-vars": ["error", { argsIgnorePattern: "^_", varsIgnorePattern: "^_", ignoreRestSiblings: true }],
    },
  },
  {
    // Testes de navegador (Playwright): TypeScript sem React (o `use` das fixtures não é o hook do React).
    files: ["**/web/e2e/**/*.ts", "e2e/**/*.ts"],
    extends: [js.configs.recommended, ...tseslint.configs.recommended],
    languageOptions: { ecmaVersion: 2022, globals: globals.browser },
  },
  {
    // Leitor exportado: script clássico de navegador, sem módulos nem build.
    files: ["**/export/leitor/js/*.js"],
    extends: [js.configs.recommended],
    languageOptions: { ecmaVersion: 2022, sourceType: "script", globals: globals.browser },
    // As partes são coladas num só script: o que uma declara a outra usa.
    rules: { "no-undef": "off", "no-unused-vars": "off", "no-redeclare": "off" },
  },
  {
    files: ["**/web/*.{js,ts}", "*.{js,ts}"],
    languageOptions: { globals: globals.node },
  },
);
