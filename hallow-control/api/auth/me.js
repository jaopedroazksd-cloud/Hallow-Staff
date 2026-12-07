const { readSession, configured } = require("../_lib/session");
module.exports = (req, res) => {
  res.setHeader("Cache-Control", "no-store");
  if (req.method !== "GET") { res.status(405).json({ error: "Method not allowed" }); return; }
  const user = readSession(req);
  res.status(200).json({ authenticated: Boolean(user), user, configured: configured() });
};