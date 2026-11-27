import React, { useState } from "react";
import { Navigate, Route, Routes, useNavigate } from "react-router-dom";
import Layout from "./components/Layout.jsx";
import { clearSession, getToken, getUser } from "./api.js";
import Login from "./pages/Login.jsx";
import Dashboard from "./pages/Dashboard.jsx";
import Jobs from "./pages/Jobs.jsx";
import JobDashboard from "./pages/JobDashboard.jsx";
import CandidateIntake from "./pages/CandidateIntake.jsx";
import ScreeningList from "./pages/ScreeningList.jsx";
import ScreeningDetail from "./pages/ScreeningDetail.jsx";
import AuditLogs from "./pages/AuditLogs.jsx";
import HowItWorks from "./pages/HowItWorks.jsx";
import Compliance from "./pages/Compliance.jsx";
import Admin from "./pages/Admin.jsx";
import { hasAnyRole } from "./utils/access.js";

function Allowed({ user, roles, children }) {
  if (!user || !hasAnyRole(user, roles)) return <Navigate to="/" replace />;
  return children;
}

export default function App() {
  const [session, setSession] = useState(() =>
    getToken() ? { token: getToken(), user: getUser() } : null
  );
  const navigate = useNavigate();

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
        <Route path="/jobs/:id" element={<JobDashboard user={session.user} />} />
        <Route path="/candidates" element={
          <Allowed user={session.user} roles={["recruiter", "hiring_manager", "system_admin"]}>
            <CandidateIntake user={session.user} />
          </Allowed>
        } />
        <Route path="/screening" element={<ScreeningList user={session.user} />} />
        <Route path="/screening/:id" element={<ScreeningDetail user={session.user} />} />
        <Route path="/audit" element={
          <Allowed user={session.user} roles={["system_admin"]}>
            <AuditLogs user={session.user} />
          </Allowed>
        } />
        <Route path="/compliance" element={<Compliance user={session.user} />} />
        <Route path="/admin" element={
          <Allowed user={session.user} roles={["system_admin"]}>
            <Admin user={session.user} />
          </Allowed>
        } />
        <Route path="/how-it-works" element={
          <Allowed user={session.user} roles={["system_admin"]}>
            <HowItWorks />
          </Allowed>
        } />
        <Route path="/evaluation" element={<Navigate to="/how-it-works" replace />} />
        <Route path="/fairness" element={<Navigate to="/how-it-works" replace />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Layout>
  );
}
