const { readSession, allowed, staffGuild } = require("../_lib/session");

module.exports = async (req, res) => {
  res.setHeader("Cache-Control", "no-store");
  if (req.method !== "GET") { res.status(405).json({ error: "Method not allowed" }); return; }
  const user = readSession(req);
  if (!user) { res.status(401).json({ error: "Unauthorized" }); return; }
  if (!allowed(user.id)) {
    try {
      const guild = await staffGuild(user.id);
      if (!guild) return res.status(403).json({ error: "Staff role required" });
      return res.status(200).json({ online: true, access: "solar_staff", guild_count: 1, guilds: [guild] });
    } catch (_) { return res.status(503).json({ error: "Staff verification unavailable" }); }
  }
  const base = (process.env.HALLOW_BOT_API_URL || "").replace(/\/+$/, "");
  const secret = process.env.HALLOW_BOT_API_SECRET;
  if (!base || !secret) { res.status(503).json({ error: "Bot API not configured" }); return; }
  try {
    const response = await fetch(base + "/api/servers", {
      headers: { Authorization: "Bearer " + secret, "X-Hallow-User-Id": String(user.id) },
      signal: AbortSignal.timeout(10000)
    });
    const data = await response.json();
    if (!response.ok) { res.status(response.status).json({ error: "Bot API unavailable" }); return; }
    res.status(200).json(data);
  } catch (_) {
    res.status(502).json({ error: "Could not reach Hallow Staff" });
  }
};
