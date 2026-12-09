// Service worker do app instalado (PWA). Não guarda nada no aparelho: os dados do caso são sigilosos
// e sempre vêm do servidor. Só troca a tela de erro do navegador por um aviso quando não há conexão.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));

const SEM_CONEXAO = `<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#0e1424"><title>kinsight</title>
<style>
body{margin:0;min-height:100dvh;display:flex;align-items:center;justify-content:center;background:#080c16;color:#e2e8f0;
font:16px/1.5 system-ui,-apple-system,sans-serif;padding:24px;box-sizing:border-box;text-align:center}
h1{font-size:20px;margin:16px 0 8px}p{margin:0 0 24px;color:#94a3b8;max-width:340px}
a{display:inline-block;padding:10px 20px;border-radius:10px;background:#22d3ee;color:#080c16;text-decoration:none;font-weight:600}
</style></head><body><div>
<svg width="64" height="64" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="8" fill="#0b1220"/><g fill="#22d3ee"><rect x="6" y="13" width="3" height="6" rx="1.5"/><rect x="11" y="9" width="3" height="14" rx="1.5"/><rect x="16" y="5" width="3" height="22" rx="1.5"/><rect x="21" y="11" width="3" height="10" rx="1.5"/></g><circle cx="25" cy="24" r="4" fill="none" stroke="#f59e0b" stroke-width="2"/></svg>
<h1>Sem conexão com o servidor</h1>
<p>O kinsight precisa do servidor para mostrar os casos. Nenhum dado fica guardado neste aparelho.</p>
<a href="">Tentar de novo</a>
</div></body></html>`;

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.mode !== "navigate" || new URL(req.url).pathname.startsWith("/api/")) return;
  e.respondWith(
    fetch(req).catch(
      () => new Response(SEM_CONEXAO, { status: 503, headers: { "Content-Type": "text/html; charset=utf-8" } }),
    ),
  );
});
