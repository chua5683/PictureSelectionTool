import { useCallback, useEffect, useState } from 'react';
import {
  Camera,
  FolderCheck,
  Plus,
  Sliders,
  Smartphone,
  Sparkles,
} from 'lucide-react';
import { api } from './api';
import { CullingWorkspace } from './components/CullingWorkspace';
import { MobileUploadView } from './components/MobileUploadView';
import { OrganizeModal } from './components/OrganizeModal';
import { PreferencesPanel } from './components/PreferencesPanel';
import { SyncHub } from './components/SyncHub';
import type { Trip } from './types';

type Tab = 'sync' | 'cull' | 'preferences';

export default function App() {
  const params = new URLSearchParams(window.location.search);
  const initialMobileMode = params.get('mode') === 'mobile';
  const initialTripParam = Number(params.get('trip') || 0);
  const urlToken = params.get('token') || '';

  const [mobileUploadMode, setMobileUploadMode] = useState(initialMobileMode);
  const [activeTab, setActiveTab] = useState<Tab>('sync');
  const [trips, setTrips] = useState<Trip[]>([]);
  const [activeTripId, setActiveTripId] = useState<number>(initialTripParam || 1);
  const [showNewTrip, setShowNewTrip] = useState(false);
  const [newTripName, setNewTripName] = useState('');
  const [showOrganize, setShowOrganize] = useState(false);
  const [refreshTick, setRefreshTick] = useState(0);

  const loadTrips = useCallback(async () => {
    const list = await api.listTrips();
    setTrips(list);
    setActiveTripId((current) => {
      if (list.some((t) => t.id === current)) return current;
      return list[0]?.id ?? 1;
    });
  }, []);

  useEffect(() => {
    loadTrips();
  }, [loadTrips, refreshTick]);

  const activeTrip = trips.find((t) => t.id === activeTripId) || trips[0] || null;

  // Auto-open Culling tab on initial desktop load if the trip already has photos
  useEffect(() => {
    if (!initialMobileMode && activeTrip && activeTrip.stats.total_photos > 0 && refreshTick === 0) {
      setActiveTab('cull');
    }
  }, [activeTrip?.id]);

  const handleCreateTrip = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newTripName.trim()) return;
    const created = await api.createTrip(newTripName.trim());
    setNewTripName('');
    setShowNewTrip(false);
    await loadTrips();
    setActiveTripId(created.id);
    setActiveTab('sync');
  };

  if (mobileUploadMode) {
    return (
      <MobileUploadView
        trips={trips}
        activeTripId={activeTripId}
        syncToken={urlToken}
        onSelectTrip={setActiveTripId}
        onSyncComplete={() => setRefreshTick((n) => n + 1)}
        onSwitchToReview={() => {
          setMobileUploadMode(false);
          setActiveTab('cull');
        }}
      />
    );
  }

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex flex-col">
      {/* Top Studio Navbar */}
      <header className="h-[58px] border-b border-slate-800/90 bg-slate-950/90 backdrop-blur sticky top-0 z-40 px-4 flex items-center justify-between gap-3">
        {/* Brand + Album Picker */}
        <div className="flex items-center gap-3 min-w-0">
          <div className="flex items-center gap-2 shrink-0">
            <div className="w-8 h-8 rounded-xl bg-gradient-to-br from-indigo-500 to-violet-600 flex items-center justify-center shadow-lg shadow-indigo-500/25">
              <Camera className="w-4 h-4 text-white" />
            </div>
            <span className="font-bold tracking-tight text-sm sm:text-base hidden sm:inline">FramePick</span>
          </div>

          <div className="h-5 w-px bg-slate-800 hidden sm:block" />

          <div className="flex items-center gap-1.5 min-w-0">
            <select
              value={activeTripId}
              onChange={(e) => setActiveTripId(Number(e.target.value))}
              className="bg-slate-900 border border-slate-800 rounded-xl px-2.5 py-1.5 text-xs sm:text-sm font-medium text-slate-100 max-w-[160px] sm:max-w-[230px] truncate focus:outline-none focus:border-indigo-500"
            >
              {trips.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name} ({t.stats.total_photos})
                </option>
              ))}
            </select>
            <button
              onClick={() => setShowNewTrip((v) => !v)}
              className="p-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-800 text-slate-300"
              title="New Trip / Event Album"
            >
              <Plus className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Center Mode Tabs */}
        <nav className="flex items-center gap-1 bg-slate-900/90 p-1 rounded-xl border border-slate-800 shrink-0">
          <button
            onClick={() => setActiveTab('sync')}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium whitespace-nowrap flex items-center gap-1.5 transition ${
              activeTab === 'sync' ? 'bg-indigo-500 text-white shadow' : 'text-slate-400 hover:text-slate-100'
            }`}
          >
            <Smartphone className="w-3.5 h-3.5 shrink-0" />
            <span className="hidden md:inline">Sync & Import</span>
          </button>
          <button
            onClick={() => setActiveTab('cull')}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium whitespace-nowrap flex items-center gap-1.5 transition ${
              activeTab === 'cull' ? 'bg-indigo-500 text-white shadow' : 'text-slate-400 hover:text-slate-100'
            }`}
          >
            <Sparkles className="w-3.5 h-3.5 shrink-0" />
            <span className="hidden md:inline">Select Best</span>
            {activeTrip && activeTrip.stats.burst_groups > 0 && (
              <span className="px-1.5 py-0.2 rounded-full bg-black/25 text-[10px]">
                {activeTrip.stats.burst_groups}
              </span>
            )}
          </button>
          <button
            onClick={() => setActiveTab('preferences')}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium whitespace-nowrap flex items-center gap-1.5 transition ${
              activeTab === 'preferences' ? 'bg-indigo-500 text-white shadow' : 'text-slate-400 hover:text-slate-100'
            }`}
          >
            <Sliders className="w-3.5 h-3.5 shrink-0" />
            <span className="hidden md:inline">Preferences</span>
          </button>
        </nav>

        {/* Right Organize CTA */}
        <div className="flex items-center gap-2 shrink-0">
          {activeTrip && (
            <button
              onClick={() => setShowOrganize(true)}
              className="px-3 py-1.5 rounded-xl bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/30 text-emerald-300 text-xs font-semibold flex items-center gap-1.5 transition"
            >
              <FolderCheck className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">Organize</span>
              <span className="px-1.5 rounded bg-emerald-500/20 text-[10px]">{activeTrip.stats.keep_count}</span>
            </button>
          )}
        </div>
      </header>

      {/* Inline New Trip Creator */}
      {showNewTrip && (
        <form
          onSubmit={handleCreateTrip}
          className="bg-slate-900 border-b border-slate-800 px-4 py-3 flex items-center justify-center gap-2"
        >
          <input
            type="text"
            autoFocus
            value={newTripName}
            onChange={(e) => setNewTripName(e.target.value)}
            placeholder="New trip or event name (e.g. Kyoto Autumn 2026)"
            className="w-full max-w-sm bg-slate-950 border border-slate-700 rounded-xl px-3 py-1.5 text-xs text-slate-100 focus:outline-none focus:border-indigo-500"
          />
          <button
            type="submit"
            className="px-3.5 py-1.5 rounded-xl bg-indigo-500 hover:bg-indigo-400 text-xs font-semibold text-white"
          >
            Create Album
          </button>
          <button
            type="button"
            onClick={() => setShowNewTrip(false)}
            className="px-2.5 py-1.5 rounded-xl bg-slate-800 text-xs text-slate-400"
          >
            Cancel
          </button>
        </form>
      )}

      {/* Main Content */}
      <div className="flex-1">
        {activeTab === 'sync' && (
          <SyncHub
            activeTrip={activeTrip}
            onDataImported={() => setRefreshTick((n) => n + 1)}
            onGoToCull={() => setActiveTab('cull')}
          />
        )}
        {activeTab === 'cull' && (
          <CullingWorkspace
            key={`${activeTrip?.id}-${refreshTick}`}
            activeTrip={activeTrip}
            onStatsChanged={() => loadTrips()}
            onGoToSync={() => setActiveTab('sync')}
            onOpenOrganize={() => setShowOrganize(true)}
          />
        )}
        {activeTab === 'preferences' && activeTrip && (
          <PreferencesPanel
            activeTripId={activeTrip.id}
            onPreferencesUpdated={() => setRefreshTick((n) => n + 1)}
          />
        )}
      </div>

      {/* Non-destructive Organize & Archive Modal */}
      {showOrganize && activeTrip && (
        <OrganizeModal
          trip={activeTrip}
          onClose={() => setShowOrganize(false)}
          onUpdated={() => setRefreshTick((n) => n + 1)}
        />
      )}
    </div>
  );
}
