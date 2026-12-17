import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import Welcome from '@/pages/Welcome';
import { AppLayout } from '@/components/AppLayout';
import Dashboard from '@/pages/Dashboard';
import Clients from '@/pages/Clients';
import ClientDetail from '@/pages/ClientDetail';
import DocumentHub from '@/pages/DocumentHub';
import GstReconciliation from '@/pages/GstReconciliation';
import Audit from '@/pages/Audit';
import Assistant from '@/pages/Assistant';
import Regulatory from '@/pages/Regulatory';
import ComplianceCalendar from '@/pages/ComplianceCalendar';
import Tasks from '@/pages/Tasks';
import ReviewQueue from '@/pages/ReviewQueue';
import Reports from '@/pages/Reports';
import ActivityLog from '@/pages/ActivityLog';
import Settings from '@/pages/Settings';
import Help from '@/pages/Help';

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Welcome />} />
        <Route path="/app" element={<AppLayout><Dashboard /></AppLayout>} />
        <Route path="/app/clients" element={<AppLayout><Clients /></AppLayout>} />
        <Route path="/app/clients/:clientId" element={<AppLayout><ClientDetail /></AppLayout>} />
        <Route path="/app/documents" element={<AppLayout><DocumentHub /></AppLayout>} />
        <Route path="/app/gst" element={<AppLayout><GstReconciliation /></AppLayout>} />
        <Route path="/app/audit" element={<AppLayout><Audit /></AppLayout>} />
        <Route path="/app/assistant" element={<AppLayout><Assistant /></AppLayout>} />
        <Route path="/app/regulatory" element={<AppLayout><Regulatory /></AppLayout>} />
        <Route path="/app/calendar" element={<AppLayout><ComplianceCalendar /></AppLayout>} />
        <Route path="/app/tasks" element={<AppLayout><Tasks /></AppLayout>} />
        <Route path="/app/reviews" element={<AppLayout><ReviewQueue /></AppLayout>} />
        <Route path="/app/reports" element={<AppLayout><Reports /></AppLayout>} />
        <Route path="/app/activity" element={<AppLayout><ActivityLog /></AppLayout>} />
        <Route path="/app/settings" element={<AppLayout><Settings /></AppLayout>} />
        <Route path="/app/help" element={<AppLayout><Help /></AppLayout>} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
