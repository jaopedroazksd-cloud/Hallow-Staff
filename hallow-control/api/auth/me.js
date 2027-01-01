const { readSession, configured, allowed, staffGuild, clearCookie } = require("../_lib/session");
module.exports = async (req, res) => {
  res.setHeader("Cache-Control", "no-store");
  if (req.method !== "GET") { res.status(405).json({ error: "Method not allowed" }); return; }
  const user = readSession(req);
  if (!user) return res.status(200).json({ authenticated: false, configured: configured() });
  if (allowed(user.id)) return res.status(200).json({ authenticated: true, user, is_owner: true, configured: configured() });
  try {
    const guild = await staffGuild(user.id);
    if (!guild) {
      clearCookie(res, "hallow_session");
      return res.status(200).json({ authenticated: false, denied: true, configured: configured() });
    }
    return res.status(200).json({ authenticated: true, user, is_owner: false, access: "solar_staff", guild, configured: configured() });
  } catch (_) { return res.status(503).json({ authenticated: false, unavailable: true, configured: configured() }); }
};
