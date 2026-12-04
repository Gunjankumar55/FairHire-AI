export function rolesFor(user) {
  const roles = Array.isArray(user?.roles) ? user.roles : [];
  return roles.length ? roles : user?.role ? [user.role] : [];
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
  return hasAnyRole(user, ["recruiter", "hr_operations", "system_admin"]);
}

export function canCloseJobs(user) {
  return hasAnyRole(user, ["recruiter", "hr_operations", "system_admin"]);
}

export function canDeleteCandidates(user) {
  return hasAnyRole(user, ["recruiter", "hr_operations", "system_admin"]);
}

export function canManageCandidatePortal(user) {
  return hasAnyRole(user, ["recruiter", "hr_operations", "system_admin"]);
}

export function canApproveCriteria(user) {
  return hasAnyRole(user, ["hiring_manager", "system_admin"]);
}
