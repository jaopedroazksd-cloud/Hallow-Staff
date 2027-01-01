const { cookie, setCookie, clearCookie, createSession, configured, allowed, staffGuild } = require("../_lib/session");

module.exports = async (req, res) => {
  if (req.method !== "GET") { res.status(405).end("Method not allowed"); return; }
  const base = "https://hallow-control.vercel.app";
  const fail = (reason) => { res.writeHead(302, { Location: base + "/?auth=" + reason, "Cache-Control": "no-store" }); res.end(); };
  if (!configured()) return fail("setup");
  const { code, state } = req.query || {};
  const savedState = cookie(req, "hallow_oauth_state");
  clearCookie(res, "hallow_oauth_state");
  if (!code || !state || !savedState || state !== savedState) return fail("invalid_state");
  try {
    const redirectUri = process.env.DISCORD_REDIRECT_URI || base + "/api/auth/callback";
    const tokenResponse = await fetch("https://discord.com/api/oauth2/token", {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({
        client_id: process.env.DISCORD_CLIENT_ID,
        client_secret: process.env.DISCORD_CLIENT_SECRET,
        grant_type: "authorization_code",
        code,
        redirect_uri: redirectUri
      })
    });
    if (!tokenResponse.ok) return fail("oauth_error");
    const token = await tokenResponse.json();
    const userResponse = await fetch("https://discord.com/api/users/@me", {
      headers: { Authorization: "Bearer " + token.access_token }
    });
    if (!userResponse.ok) return fail("profile_error");
    const profile = await userResponse.json();
    const user = {
      id: profile.id,
      username: profile.username,
      global_name: profile.global_name || profile.username,
      avatar: profile.avatar ? "https://cdn.discordapp.com/avatars/" + profile.id + "/" + profile.avatar + ".png?size=128" : null
    };
    if (!allowed(user.id)) {
      const guild = await staffGuild(user.id);
      if (!guild) return fail("denied");
    }
    setCookie(res, "hallow_session", createSession(user), 604800);
    res.writeHead(302, { Location: base + "/", "Cache-Control": "no-store" });
    res.end();
  } catch (_) { return fail("oauth_error"); }
};