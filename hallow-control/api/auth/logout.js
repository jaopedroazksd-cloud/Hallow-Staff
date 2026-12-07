const { clearCookie } = require("../_lib/session");
module.exports = (req, res) => {
  if (req.method !== "POST") { res.status(405).json({ error: "Method not allowed" }); return; }
  clearCookie(res, "hallow_session");
  res.status(200).json({ success: true });
};