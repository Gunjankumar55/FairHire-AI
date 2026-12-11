const ROLE_DEFAULTS = {
  recruiter: {
    jobs_criteria: ["read", "write", "delete"],
    candidates_resumes: ["read", "write"],
    screenings_reports: ["read", "write", "delete"],
    audit_logs: ["read"],
  },
  hiring_manager: {
    jobs_criteria: ["read", "write"],
    candidates_resumes: ["read"],
    screenings_reports: ["read"],
    audit_logs: ["read"],
  },
  hr_operations: {
    jobs_criteria: ["read", "delete"],
    candidates_resumes: ["read"],
    screenings_reports: ["read", "delete"],
    audit_logs: ["read"],
    hr_operations: ["read", "write"],
    compliance_governance: ["read", "write"],
  },
  system_admin: {
    users_settings: ["read", "write", "delete"],
    jobs_criteria: ["read", "write", "delete"],
    candidates_resumes: ["read", "write", "delete"],
    screenings_reports: ["read", "write", "delete"],
    audit_logs: ["read", "write", "delete"],
    compliance_governance: ["read", "write", "delete"],
    hr_operations: ["read", "write", "delete"],
  },
};

export function rolesFor(user) {
  const roles = Array.isArray(user?.roles) ? user.roles : [];
  return roles.length ? roles : user?.role ? [user.role] : [];
}

export function permissionsFor(user) {
  if (user?.permissions && typeof user.permissions === "object") {
    return user.permissions;
  }
  // Older sessions do not carry permissions; fall back to the role defaults until /auth/me refreshes.
  const merged = {};
  rolesFor(user).forEach((role) => {
    Object.entries(ROLE_DEFAULTS[role] || {}).forEach(([resource, actions]) => {
      merged[resource] = [...new Set([...(merged[resource] || []), ...actions])];
    });
  });
  return merged;
}

export function hasPermission(user, resource, action) {
  return (permissionsFor(user)[resource] || []).includes(action);
}

export function hasRole(user, role) {
  return rolesFor(user).includes(role);
}

export function hasAnyRole(user, roles) {
  const assigned = new Set(rolesFor(user));
  return roles.some((role) => assigned.has(role));
}

export function canRecruit(user) {
  return hasAnyRole(user, ["recruiter", "hiring_manager", "system_admin"]);
}

export function canRecordDecision(user) {
  return hasRole(user, "recruiter");
}

export function canCommunicateCandidates(user) {
  return hasAnyRole(user, ["recruiter", "hiring_manager", "hr_operations", "system_admin"]);
}

export function canDeleteJobs(user) {
  return hasPermission(user, "jobs_criteria", "delete");
}

export function canCloseJobs(user) {
  return hasAnyRole(user, ["recruiter", "hr_operations", "system_admin"]);
}

export function canDeleteCandidates(user) {
  // Deleting a candidate application removes its screening run, so the permission is on reports.
  return hasPermission(user, "screenings_reports", "delete");
}

export function canManageCandidatePortal(user) {
  return hasAnyRole(user, ["recruiter", "hr_operations", "system_admin"]);
}

export function canApproveCriteria(user) {
  return hasAnyRole(user, ["hiring_manager", "system_admin"]);
}
