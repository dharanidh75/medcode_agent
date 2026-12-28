import { Dashboard, ReportPage } from './Reporting';
import SessionGate from './SessionGate';
import { supabase } from './supabaseClient';
import { Routes, Route } from 'react-router-dom';
import { Activity, Bell, HelpCircle } from 'lucide-react';
import Sidebar from './Sidebar';
import UploadPage from './UploadPage';
import ProcessedPage from './ProcessedPage';
import ReviewPage from './ReviewPage';

function App() {
  return <SessionGate>{user => <Workspace key={user.id} user={user} />}</SessionGate>;
}

function Workspace({ user }) {
  return (
    <div className="app-container">
      {/* Topbar */}
      <div className="topbar">
        <div className="topbar-brand">
          <div className="topbar-logo">
            <Activity size={17} strokeWidth={2.5} />
          </div>
          <span className="topbar-wordmark">MedCode</span>
          <span className="topbar-tag">Coder Portal</span>
        </div>

        <div className="topbar-actions">
          <button className="icon-btn" title="Help" type="button">
            <HelpCircle size={17} />
          </button>
          <button className="icon-btn" title="Notifications" type="button">
            <Bell size={17} />
          </button>
          <div className="topbar-user">
            <div className="topbar-user-avatar">{user.email?.slice(0, 1).toUpperCase()}</div>
            <div className="topbar-user-info">
              <span className="topbar-user-name">{user.email}</span>
              <span className="topbar-user-role"><button type="button" onClick={() => supabase.auth.signOut({ scope: 'local' })}>Sign out</button></span>
            </div>
          </div>
        </div>
      </div>

      {/* Main Layout containing Sidebar and Content */}
      <div className="main-layout">
        <Sidebar />

        <div className="content-area">
          <Routes>
            <Route path="/dashboard" element={<Dashboard />} />
            <Route path="/reports/:requestId" element={<ReportPage />} />
            <Route path="/" element={<UploadPage owner={user.id} />} />
            <Route path="/processed" element={<ProcessedPage owner={user.id} />} />
            <Route path="/review/:requestId" element={<ReviewPage />} />
          </Routes>
        </div>
      </div>
    </div>
  );
}

export default App;
