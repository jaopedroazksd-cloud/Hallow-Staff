const { readSession, allowed } = require("../_lib/session");

module.exports = async (req, res) => {
  res.setHeader("Cache-Control", "no-store");
  if (req.method !== "GET") return res.status(405).json({ error: "Method not allowed" });
  const user = readSession(req);
  if (!user) return res.status(401).json({ error: "Unauthorized" });
  const base = (process.env.HALLOW_BOT_API_URL || "").replace(/\/+$/, "");
  const secret = process.env.HALLOW_BOT_API_SECRET;
  if (!base || !secret) return res.status(503).json({ error: "Bot API not configured" });
  const parsed = Number.parseInt(req.query.days || "30", 10);
  const days = Math.min(90, Math.max(7, Number.isFinite(parsed) ? parsed : 30));
  try {
    const response = await fetch(base + "/api/analytics?days=" + days, {
      headers: {
        Authorization: "Bearer " + secret,
        "X-Hallow-User-Id": String(user.id),
        "X-Hallow-Global-Owner": allowed(String(user.id)) ? "1" : "0"
      },
      signal: AbortSignal.timeout(12000)
    });
    const body = await response.text();
    let data;
    try { data = JSON.parse(body); }
    catch (_) { return res.status(502).json({ error: "Hallow Staff returned an invalid response" }); }
    if (!response.ok) return res.status(response.status).json({ error: data.error || "Bot API unavailable" });
    return res.status(200).json(data);
  } catch (_) {
    return res.status(502).json({ error: "Could not reach Hallow Staff" });
  }
};
