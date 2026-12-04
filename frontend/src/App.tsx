import { useEffect } from 'react';
import { Navigate, Route, Routes } from 'react-router-dom';
import Shell from './layouts/Shell';
import { useRealtime } from './hooks/useRealtime';
import { useStore } from './hooks/useStore';
import { setUnauthorizedHandler } from './services/api';
import AICenter from './pages/AICenter';
import Analytics from './pages/Analytics';
import BuildingDesigner from './pages/BuildingDesigner';
import BuildingMonitoring from './pages/BuildingMonitoring';
import MySafety from './pages/MySafety';
import Recipients from './pages/Recipients';
import EmergencyCenter from './pages/EmergencyCenter';
import IncidentHistory from './pages/IncidentHistory';
import Overview from './pages/Overview';
import Sensors from './pages/Sensors';
import Settings from './pages/Settings';

export default function App() {
  const loadInitial = useStore((s) => s.loadInitial);
  useEffect(() => {
    setUnauthorizedHandler(() => useStore.getState().logout());
    loadInitial();
  }, [loadInitial]);
  useRealtime();
  return (
    <Shell>
      <Routes>
        <Route path="/" element={<Overview />} />
        <Route path="/building" element={<BuildingMonitoring />} />
        <Route path="/ai" element={<AICenter />} />
        <Route path="/sensors" element={<Sensors />} />
        <Route path="/emergency" element={<EmergencyCenter />} />
        <Route path="/incidents" element={<IncidentHistory />} />
        <Route path="/analytics" element={<Analytics />} />
        <Route path="/settings" element={<Settings />} />
        <Route path="/designer" element={<BuildingDesigner />} />
        <Route path="/recipients" element={<Recipients />} />
        <Route path="/my-safety" element={<MySafety />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Shell>
  );
}
