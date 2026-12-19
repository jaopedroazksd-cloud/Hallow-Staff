const { readSession, allowed } = require("../_lib/session");

module.exports = async (req, res) => {
  res.setHeader("Cache-Control", "no-store");
  if (!["GET", "POST", "PUT", "DELETE"].includes(req.method)) {
    res.status(405).json({ error: "Method not allowed" }); return;
  }
  const user = readSession(req);
  if (!user) { res.status(401).json({ error: "Unauthorized" }); return; }
  if (!allowed(String(user.id))) { res.status(403).json({ error: "Owner account only" }); return; }
  const base = (process.env.HALLOW_BOT_API_URL || "").replace(/\\/+$/, "");
  const secret = process.env.HALLOW_BOT_API_SECRET;
  if (!base || !secret) { res.status(503).json({ error: "Bot API not configured" }); return; }
  try {
    const response = await fetch(base + "/api/control/licenses", {
      method: req.method,
      headers: {
        Authorization: "Bearer " + secret,
        "X-Hallow-User-Id": String(user.id),
        "X-Hallow-Global-Owner": "1",
        ...(req.method !== "GET" ? { "Content-Type": "application/json" } : {})
      },
      ...(req.method !== "GET" ? { body: JSON.stringify(req.body || {}) } : {}),
      signal: AbortSignal.timeout(15000)
    });
    const body = await response.text();
    let data;
    try { data = JSON.parse(body); }
    catch (_) { data = { error: "Invalid response from Hallow Staff" }; }
    res.status(response.status).json(data);
  } catch (_) { res.status(502).json({ error: "Could not reach Hallow Staff" }); }
};
