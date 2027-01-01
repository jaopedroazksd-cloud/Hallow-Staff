const { readSession, allowed } = require("../_lib/session");

const moduleRoutes = {
  ai: "/api/control/ai",
  memory: "/api/control/memory",
  knowledge: "/api/control/knowledge",
  extensions: "/api/control/extensions",
  sandbox: "/api/control/sandbox",
  settings: "/api/control/settings",
  moderation: "/api/control/moderation",
  tickets: "/api/control/tickets",
  community: "/api/control/community",
  tickets_panel: "/api/control/tickets/panel",
  licenses: "/api/control/licenses"
};

module.exports = async (req, res) => {
  res.setHeader("Cache-Control", "no-store");
  const user = readSession(req);
  if (!user) { res.status(401).json({ error: "Unauthorized" }); return; }
  if (!allowed(String(user.id))) { res.status(403).json({ error: "Owner account only" }); return; }

  let base = process.env.HALLOW_BOT_API_URL || ""; while (base.endsWith("/")) base = base.slice(0, -1);
  const secret = process.env.HALLOW_BOT_API_SECRET;
  if (!base || !secret) { res.status(503).json({ error: "Bot API not configured" }); return; }

  const moduleName = String(req.query.module || "");
  const action = String(req.query.action || "");
  const isModule = Object.prototype.hasOwnProperty.call(moduleRoutes, moduleName);
  const isRoleAssignment = action === "assign_roles";
  const isRolePermissionUpdate = action === "manage_role_permissions";
  const isAccessManagement = action === "manage_access";
  if ((moduleName === "moderation" || moduleName === "licenses" || isRoleAssignment || isRolePermissionUpdate || isAccessManagement) && !allowed(String(user.id))) {
    res.status(403).json({ error: "Owner account only" }); return;
  }
  if (isModule) {
    const methods = moduleName === "licenses" ? ["GET", "POST", "PUT", "DELETE"] : moduleName === "memory" ? ["GET", "DELETE"] :
      ["sandbox", "tickets_panel"].includes(moduleName) ? ["POST"] : moduleName === "moderation" ? ["GET", "POST"] :
      ["ai", "settings", "tickets"].includes(moduleName) ? ["GET", "PUT"] : ["GET"];
    if (!methods.includes(req.method)) { res.status(405).json({ error: "Method not allowed" }); return; }
  } else if (isRoleAssignment ? req.method !== "POST" : isRolePermissionUpdate ? req.method !== "PUT" : req.method !== "GET") {
    res.status(405).json({ error: "Method not allowed" }); return;
  }

  let target;
  if (isModule) {
    target = new URL(moduleRoutes[moduleName], base);
    if (req.query.guild_id) target.searchParams.set("guild_id", String(req.query.guild_id));
  } else {
    const id = String(req.query.id || "");
    if (!/^[0-9]{15,22}$/.test(id)) { res.status(400).json({ error: "Invalid server ID" }); return; }
    if (isRolePermissionUpdate) {
      const roleId = String(req.query.role_id || "");
      if (!/^[0-9]{15,22}$/.test(roleId)) { res.status(400).json({ error: "Invalid role ID" }); return; }
      target = new URL("/api/servers/" + id + "/roles/" + roleId + "/permissions", base);
    } else {
      target = new URL(isRoleAssignment ? "/api/servers/" + id + "/roles/assign" : "/api/servers/" + id, base);
    }
  }

  try {
    const response = await fetch(target.toString(), {
      method: req.method,
      headers: {
        Authorization: "Bearer " + secret,
        "X-Hallow-User-Id": String(user.id),
        ...( ["POST", "PUT"].includes(req.method) ? { "Content-Type": "application/json" } : {})
      },
      ...(["POST", "PUT"].includes(req.method) ? { body: JSON.stringify(req.body || {}) } : {}),
      signal: AbortSignal.timeout(35000)
    });
    const body = await response.text();
    let data;
    try { data = JSON.parse(body); }
    catch (_) { data = { error: "Invalid response from Hallow Staff", detail: body.slice(0, 300) }; }
    res.status(response.status).json(data);
  } catch (_) {
    res.status(502).json({ error: "Could not reach Hallow Staff" });
  }
};
