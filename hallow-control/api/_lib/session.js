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
function allowed(userId) {
  const ids = (process.env.HALLOW_CONTROL_ALLOWED_USERS || "").split(",").map(x => x.trim()).filter(Boolean);
  return ids.includes(userId);
}
function configured() {
  return Boolean(process.env.DISCORD_CLIENT_ID && process.env.DISCORD_CLIENT_SECRET &&
    process.env.HALLOW_CONTROL_SESSION_SECRET && process.env.HALLOW_CONTROL_ALLOWED_USERS);
}
module.exports = { cookie, setCookie, clearCookie, createSession, readSession, allowed, configured };
