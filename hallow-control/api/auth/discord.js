const crypto = require("crypto");
const { setCookie, configured } = require("../_lib/session");

module.exports = (req, res) => {
  if (req.method !== "GET") { res.status(405).json({ error: "Method not allowed" }); return; }
  if (!configured()) { res.status(503).json({ error: "Discord OAuth ainda não foi configurado no Vercel." }); return; }
  const state = crypto.randomBytes(24).toString("hex");
  setCookie(res, "hallow_oauth_state", state, 600);
  const redirect = process.env.DISCORD_REDIRECT_URI || "https://hallow-control.vercel.app/api/auth/callback";
  const url = new URL("https://discord.com/oauth2/authorize");
  url.searchParams.set("client_id", process.env.DISCORD_CLIENT_ID);
  url.searchParams.set("response_type", "code");
  url.searchParams.set("redirect_uri", redirect);
  url.searchParams.set("scope", "identify");
  url.searchParams.set("state", state);
  res.writeHead(302, { Location: url.toString(), "Cache-Control": "no-store" });
  res.end();
};