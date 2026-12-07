const { readSession, allowed } = require("../_lib/session");

module.exports = async (req, res) => {
  res.setHeader("Cache-Control", "no-store");
  if (!["GET", "POST", "DELETE"].includes(req.method)) { res.status(405).json({ error: "Method not allowed" }); return; }
  const user = readSession(req);
  if (!user) { res.status(401).json({ error: "Unauthorized" }); return; }
  const id = String(req.query.id || "");
  if (!/^\d{15,22}$/.test(id)) { res.status(400).json({ error: "Invalid server ID" }); return; }
  const base = (process.env.HALLOW_BOT_API_URL || "").replace(/\/+$/, "");
  const secret = process.env.HALLOW_BOT_API_SECRET;
  if (!base || !secret) { res.status(503).json({ error: "Bot API not configured" }); return; }
  try {
    let path = "/api/servers/" + id + "/flows";
    if (req.method === "DELETE") {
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
        "X-Hallow-Global-Owner": allowed(String(user.id)) ? "1" : "0",
        ...(req.method === "POST" ? { "Content-Type": "application/json" } : {})
      },
      ...(req.method === "POST" ? { body: JSON.stringify(req.body || {}) } : {}),
      signal: AbortSignal.timeout(15000)
    });
    const body = await response.text();
    let data;
    try { data = JSON.parse(body); } catch (_) { res.status(502).json({ error: "Hallow Staff returned an invalid response" }); return; }
    res.status(response.status).json(data);
  } catch (_) {
    res.status(502).json({ error: "Could not reach Hallow Staff" });
  }
};
