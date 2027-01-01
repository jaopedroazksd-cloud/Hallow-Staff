const crypto = require("crypto");

function secret() {
  const value = process.env.HALLOW_CONTROL_SESSION_SECRET;
  if (!value || value.length < 32) throw new Error("HALLOW_CONTROL_SESSION_SECRET must have at least 32 characters");
  return value;
}
function sign(value) {
  return crypto.createHmac("sha256", secret()).update(value).digest("base64url");
}
function cookie(req, name) {
  const raw = req.headers.cookie || "";
  const item = raw.split(";").map(v => v.trim()).find(v => v.startsWith(name + "="));
  return item ? decodeURIComponent(item.slice(name.length + 1)) : "";
}
function setCookie(res, name, value, maxAge) {
  const current = res.getHeader("Set-Cookie");
  const next = name + "=" + encodeURIComponent(value) + "; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=" + maxAge;
  res.setHeader("Set-Cookie", current ? (Array.isArray(current) ? [...current, next] : [current, next]) : next);
}
function clearCookie(res, name) {
  res.setHeader("Set-Cookie", name + "=; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=0");
}
function createSession(user) {
  const payload = Buffer.from(JSON.stringify({ user, exp: Date.now() + 7 * 24 * 60 * 60 * 1000 })).toString("base64url");
  return payload + "." + sign(payload);
}
function readSession(req) {
  try {
    const token = cookie(req, "hallow_session");
    const [payload, signature] = token.split(".");
    if (!payload || !signature) return null;
    const expected = sign(payload);
    const actualBuffer = Buffer.from(signature);
    const expectedBuffer = Buffer.from(expected);
    if (actualBuffer.length !== expectedBuffer.length || !crypto.timingSafeEqual(actualBuffer, expectedBuffer)) return null;
    const data = JSON.parse(Buffer.from(payload, "base64url").toString("utf8"));
    if (!data.exp || data.exp < Date.now()) return null;
    return data.user || null;
  } catch (_) { return null; }
}
const OWNER_ID = "1327679436128129159";
const SOLAR_ID = "1444433317125558294";
function allowed(userId) { return String(userId) === OWNER_ID; }
async function staffGuild(userId) {
  if (!/^\d{15,22}$/.test(String(userId)) || allowed(userId)) return null;
  const base = (process.env.HALLOW_BOT_API_URL || "").replace(/\/+$/, "");
  const secret = process.env.HALLOW_BOT_API_SECRET;
  if (!base || !secret) throw new Error("Bot API not configured");
  const response = await fetch(base + "/api/servers", {
    headers: { Authorization: "Bearer " + secret, "X-Hallow-User-Id": String(userId) },
    signal: AbortSignal.timeout(10000), cache: "no-store"
  });
  if (response.status === 403) return null;
  if (!response.ok) throw new Error("Staff verification unavailable");
  const data = await response.json();
  if (data.access !== "solar_staff" || data.guild_count !== 1 || !Array.isArray(data.guilds) || data.guilds.length !== 1 || String(data.guilds[0].id) !== SOLAR_ID) return null;
  const guild = data.guilds[0];
  const channels = Array.isArray(guild.channels) ? guild.channels.filter(c=>c && /^\d{15,22}$/.test(String(c.id)) && typeof c.name==="string" && ["text","news","voice","stage_voice","forum","media"].includes(c.type)).map(c=>({id:String(c.id),name:c.name.slice(0,100),type:c.type})) : null;
  const staff_permissions = Object.fromEntries(["administrator","manage_guild","manage_roles","manage_channels","manage_messages","ban_members","kick_members","moderate_members","view_audit_log"].map(p=>[p,guild.staff_permissions?.[p]===true]));
  return { channels, staff_permissions, id: SOLAR_ID, name: String(guild.name || "Solar Trades"), member_count: Number.isSafeInteger(guild.member_count) ? guild.member_count : null, icon: typeof guild.icon === "string" && guild.icon.startsWith("https://cdn.discordapp.com/") ? guild.icon : null };
}
function configured() {
  return Boolean(process.env.DISCORD_CLIENT_ID && process.env.DISCORD_CLIENT_SECRET &&
    process.env.HALLOW_CONTROL_SESSION_SECRET);
}
module.exports = { cookie, setCookie, clearCookie, createSession, readSession, allowed, configured, staffGuild };
