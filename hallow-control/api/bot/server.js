const { readSession, allowed } = require("../_lib/session");

module.exports = async (req, res) => {
  res.setHeader("Cache-Control", "no-store");
  if (req.method !== "GET") { res.status(405).json({ error: "Method not allowed" }); return; }
  const user = readSession(req);
  if (!user) { res.status(401).json({ error: "Unauthorized" }); return; }
  const id = String(req.query.id || "");
  if (!/^\d{15,22}$/.test(id)) { res.status(400).json({ error: "Invalid server ID" }); return; }
  const base = (process.env.HALLOW_BOT_API_URL || "").replace(/\/+$/, "");
  const secret = process.env.HALLOW_BOT_API_SECRET;
  if (!base || !secret) { res.status(503).json({ error: "Bot API not configured" }); return; }
  try {
    const response = await fetch(base + "/api/servers/" + id, {
      headers: { Authorization: "Bearer " + secret, "X-Hallow-User-Id": String(user.id), "X-Hallow-Global-Owner": allowed(String(user.id)) ? "1" : "0" },
      signal: AbortSignal.timeout(10000)
    });
    const data = await response.json();
    if (!response.ok) { res.status(response.status).json({ error: data.error || "Bot API unavailable" }); return; }
    res.status(200).json(data);
  } catch (_) {
    res.status(502).json({ error: "Could not reach Hallow Staff" });
  }
};
