import React, { useEffect, useState } from "react";
import { Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import Layout from "./components/Layout.jsx";
import { api, clearSession, getToken, getUser, setSession as storeSession } from "./api.js";
import Login from "./pages/Login.jsx";
import Dashboard from "./pages/Dashboard.jsx";
import Jobs from "./pages/Jobs.jsx";
import JobDashboard from "./pages/JobDashboard.jsx";
import CandidateComparison from "./pages/CandidateComparison.jsx";
import CandidateIntake from "./pages/CandidateIntake.jsx";
import ScreeningList from "./pages/ScreeningList.jsx";
import ScreeningDetail from "./pages/ScreeningDetail.jsx";
import AuditLogs from "./pages/AuditLogs.jsx";
import HowItWorks from "./pages/HowItWorks.jsx";
import Admin from "./pages/Admin.jsx";
import AIUsage from "./pages/AIUsage.jsx";
import HROperations from "./pages/HROperations.jsx";
import MailHistory from "./pages/MailHistory.jsx";
import PipelineBoard from "./pages/PipelineBoard.jsx";
import CandidatePortal from "./pages/CandidatePortal.jsx";
import JobApply from "./pages/JobApply.jsx";
import { hasAnyRole, hasPermission } from "./utils/access.js";

function Allowed({ user, roles, resource, children }) {
  if (!user) return <Navigate to="/" replace />;
  if (roles && !hasAnyRole(user, roles)) return <Navigate to="/" replace />;
  if (resource && !hasPermission(user, resource, "read")) return <Navigate to="/" replace />;
  return children;
}

export default function App() {
  const [session, setSession] = useState(() =>
    getToken() ? { token: getToken(), user: getUser() } : null,
  );
  const navigate = useNavigate();
  const location = useLocation();

  // Refresh the signed-in user so admin permission changes apply without a new login.
  useEffect(() => {
    const token = getToken();
    if (!token) return undefined;
    let cancelled = false;
    api("/auth/me")
      .then((user) => {
        if (cancelled) return;
        storeSession(token, user);
        setSession((current) => (current ? { ...current, user } : current));
      })
      .catch(() => {});
    return () => { cancelled = true; };
  }, []);

  // Candidate-facing pages are public: the unguessable link is the credential, so they must
  // render without a recruiter/HR session and outside the internal app shell.
  const publicPath = location.pathname || (typeof window !== "undefined" ? window.location.pathname : "");
  if (publicPath.startsWith("/portal") || publicPath.startsWith("/apply")) {
    return (
      <Routes>
        <Route path="/portal/:token" element={<CandidatePortal />} />
        <Route path="/apply/:token" element={<JobApply />} />
        <Route path="/apply" element={<JobApply />} />
        <Route path="/portal" element={<CandidatePortal />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    );
  }

  if (!session) {
    return <Login onLogin={(s) => setSession(s)} />;
  }

  const logout = () => {
    clearSession();
    setSession(null);
    navigate("/");
  };

  return (
    <Layout user={session.user} onLogout={logout}>
      <Routes>
        <Route path="/" element={<Dashboard user={session.user} />} />
        <Route path="/jobs" element={<Jobs user={session.user} />} />
        <Route
          path="/jobs/:id/compare"
          element={
            <Allowed
              user={session.user}
              roles={["recruiter", "hiring_manager"]}
              resource="screenings_reports"
            >
              <CandidateComparison />
            </Allowed>
          }
        />
        <Route
          path="/jobs/:id"
          element={<JobDashboard user={session.user} />}
        />
        <Route
          path="/jobs/:id/board"
          element={
            <Allowed user={session.user} roles={["recruiter", "hiring_manager", "system_admin"]}
                     resource="screenings_reports">
              <PipelineBoard user={session.user} />
            </Allowed>
          }
        />
        <Route
          path="/candidates"
          element={
            <Allowed
              user={session.user}
              roles={["recruiter", "hiring_manager", "system_admin"]}
              resource="candidates_resumes"
            >
              <CandidateIntake user={session.user} />
            </Allowed>
          }
        />
        <Route
          path="/screening"
          element={<ScreeningList user={session.user} />}
        />
        <Route
          path="/screening/:id"
          element={<ScreeningDetail user={session.user} />}
        />
        <Route
          path="/audit"
          element={
            <Allowed user={session.user} roles={["system_admin"]} resource="audit_logs">
              <AuditLogs user={session.user} />
            </Allowed>
          }
        />
        <Route
          path="/compliance"
          element={<Navigate to="/hr?view=governance" replace />}
        />
        <Route
          path="/hr"
          element={
            <Allowed user={session.user} resource="hr_operations">
              <HROperations user={session.user} />
            </Allowed>
          }
        />
        <Route
          path="/mail-history"
          element={
            <Allowed user={session.user} resource="hr_operations">
              <MailHistory />
            </Allowed>
          }
        />
        <Route
          path="/hr/approvals"
          element={
            <Allowed
              user={session.user}
              roles={["hiring_manager", "system_admin"]}
              resource="jobs_criteria"
            >
              <HROperations user={session.user} approvalsOnly />
            </Allowed>
          }
        />
        <Route
          path="/admin"
          element={
            <Allowed user={session.user} roles={["system_admin"]} resource="users_settings">
              <Admin user={session.user} />
            </Allowed>
          }
        />
        <Route
          path="/ai-usage"
          element={
            <Allowed user={session.user} roles={["system_admin"]} resource="users_settings">
              <AIUsage />
            </Allowed>
          }
        />
        <Route
          path="/how-it-works"
          element={
            <Allowed user={session.user} roles={["system_admin"]} resource="screenings_reports">
              <HowItWorks />
            </Allowed>
          }
        />
        <Route
          path="/evaluation"
          element={<Navigate to="/how-it-works" replace />}
        />
        <Route
          path="/fairness"
          element={<Navigate to="/hr?view=governance" replace />}
        />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Layout>
  );
}
