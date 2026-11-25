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
import EvaluationLab from "./pages/EvaluationLab.jsx";
import HowItWorks from "./pages/HowItWorks.jsx";
import Compliance from "./pages/Compliance.jsx";
import Admin from "./pages/Admin.jsx";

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
        <Route path="/candidates" element={<CandidateIntake user={session.user} />} />
        <Route path="/screening" element={<ScreeningList user={session.user} />} />
        <Route path="/screening/:id" element={<ScreeningDetail user={session.user} />} />
        <Route path="/audit" element={<AuditLogs user={session.user} />} />
        <Route path="/compliance" element={<Compliance user={session.user} />} />
        <Route path="/admin" element={<Admin user={session.user} />} />
        <Route path="/evaluation" element={<EvaluationLab />} />
        <Route path="/how-it-works" element={<HowItWorks />} />
        <Route path="/fairness" element={<Navigate to="/evaluation" replace />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Layout>
  );
}
