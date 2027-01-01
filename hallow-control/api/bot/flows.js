const { readSession, allowed } = require("../_lib/session");

module.exports = async (req, res) => {
  res.setHeader("Cache-Control", "no-store");
  if (!["GET", "POST", "DELETE"].includes(req.method)) { res.status(405).json({ error: "Method not allowed" }); return; }
  const user = readSession(req);
  if (!user) { res.status(401).json({ error: "Unauthorized" }); return; }
  if (!allowed(String(user.id)) && String(req.query.id || "") !== "1444433317125558294") { res.status(403).json({error:"Acesso limitado à Solar Trades."});return; }
  if (!["GET","HEAD"].includes(req.method) && (req.headers["sec-fetch-site"] === "cross-site" || (req.headers.origin && req.headers.origin !== "https://hallow-control.vercel.app") || (["POST","PUT"].includes(req.method) && !String(req.headers["content-type"]||"").startsWith("application/json")))) { res.status(403).json({error:"Requisição inválida."});return; }
  const id = String(req.query.id || "");
  if (!/^\d{15,22}$/.test(id)) { res.status(400).json({ error: "Invalid server ID" }); return; }
  const base = (process.env.HALLOW_BOT_API_URL || "").replace(/\/+$/, "");
  const secret = process.env.HALLOW_BOT_API_SECRET;
  if (!base || !secret) { res.status(503).json({ error: "Bot API not configured" }); return; }
  try {
    let path = "/api/servers/" + id + "/flows";
    const studio = String(req.query.studio || "");
    if (studio) {
      if (!["intelligence", "panel-studio"].includes(studio)) { res.status(403).json({error:"Acesso exclusivo do proprietário."}); return; }
      if (req.method === "DELETE" || (studio === "intelligence" && req.method !== "GET")) { res.status(405).json({error:"Método não permitido."}); return; }
      if (req.method === "POST" && (req.headers["sec-fetch-site"] === "cross-site" || !String(req.headers["content-type"] || "").startsWith("application/json"))) { res.status(403).json({error:"Requisição inválida."}); return; }
      path = "/api/servers/" + id + "/" + studio;
      if (studio === "intelligence") { const days = String(req.query.days || "7"); if (!/^\d{1,2}$/.test(days)) {res.status(400).json({error:"Período inválido."});return;} path += "?days=" + days; }
    } else if (req.method === "DELETE") {
      const flowId = String(req.query.flow_id || "");
      if (!/^\d+$/.test(flowId)) { res.status(400).json({ error: "Invalid flow ID" }); return; }
      path += "/" + flowId;
    } else if (req.method === "POST" && String(req.query.test || "") === "1") {
      path += "/test";
    }
    const response = await fetch(base + path, {
      method: req.method,
      headers: {
        Authorization: "Bearer " + secret,
        "X-Hallow-User-Id": String(user.id),
        ...(req.method === "POST" ? { "Content-Type": "application/json" } : {})
      },
      ...(req.method === "POST" ? { body: JSON.stringify(req.body || {}) } : {}),
      signal: AbortSignal.timeout(studio === 'panel-studio' && req.body?.operation === 'generate' ? 45000 : 15000)
    });
    const body = await response.text();
    let data;
    try { data = JSON.parse(body); } catch (_) { res.status(502).json({ error: "Hallow Staff returned an invalid response" }); return; }
    res.status(response.status).json(data);
  } catch (_) {
    res.status(502).json({ error: "Could not reach Hallow Staff" });
  }
};
