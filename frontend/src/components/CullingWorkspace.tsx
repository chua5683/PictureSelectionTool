import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Brain,
  Check,
  CheckCheck,
  ChevronLeft,
  ChevronRight,
  Columns2,
  Eye,
  Grid2x2,
  Image as ImageIcon,
  Maximize2,
  Smile,
  Sparkles,
  Star,
  X,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import { api, formatBytes } from '../api';
import type { PhotoGroup, PhotoItem, PreferenceProfile, Trip } from '../types';

interface Props {
  activeTrip: Trip | null;
  onStatsChanged: () => void;
  onGoToSync: () => void;
  onOpenOrganize: () => void;
}

type FilterMode = 'all' | 'bursts' | 'unreviewed' | 'reviewed';
type ViewMode = 'compare' | 'focus';

function MetricBar({ label, value, highlight }: { label: string; value: number; highlight?: boolean }) {
  const pct = Math.round((value || 0) * 100);
  return (
    <div className="space-y-0.5">
      <div className="flex justify-between text-[10px]">
        <span className="text-slate-400">{label}</span>
        <span className={highlight ? 'text-emerald-300 font-semibold' : 'text-slate-300'}>{pct}</span>
      </div>
      <div className="h-1.5 bg-slate-800 rounded-full overflow-hidden">
        <div
          className={`h-full rounded-full ${highlight ? 'bg-emerald-400' : 'bg-indigo-400/80'}`}
          style={{ width: `${Math.max(4, pct)}%` }}
        />
      </div>
    </div>
  );
}

export function CullingWorkspace({ activeTrip, onStatsChanged, onGoToSync, onOpenOrganize }: Props) {
  const [filterBy, setFilterBy] = useState<FilterMode>('all');
  const [groups, setGroups] = useState<PhotoGroup[]>([]);
  const [profile, setProfile] = useState<PreferenceProfile | null>(null);
  const [selectedGroupId, setSelectedGroupId] = useState<number | null>(null);
  const [focusedPhotoIdx, setFocusedPhotoIdx] = useState(0);
  const [viewMode, setViewMode] = useState<ViewMode>('compare');
  const [zoomed, setZoomed] = useState(false);
  const [loading, setLoading] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  const tripId = activeTrip?.id;

  const showToast = useCallback((msg: string) => {
    setToast(msg);
    setTimeout(() => {
      setToast((cur) => (cur === msg ? null : cur));
    }, 2600);
  }, []);

  const loadGroups = useCallback(async () => {
    if (!tripId) return;
    setLoading(true);
    try {
      const data = await api.listGroups(tripId, filterBy);
      setGroups(data.groups);
      setProfile(data.preference_profile);
      setSelectedGroupId((prev) => {
        if (prev && data.groups.some((g) => g.id === prev)) return prev;
        return data.groups[0]?.id ?? null;
      });
    } finally {
      setLoading(false);
    }
  }, [tripId, filterBy]);

  useEffect(() => {
    loadGroups();
  }, [loadGroups]);

  const activeGroupIndex = useMemo(
    () => groups.findIndex((g) => g.id === selectedGroupId),
    [groups, selectedGroupId],
  );
  const activeGroup = activeGroupIndex >= 0 ? groups[activeGroupIndex] : groups[0] ?? null;

  useEffect(() => {
    setFocusedPhotoIdx(0);
    setZoomed(false);
  }, [activeGroup?.id]);

  const moveGroup = useCallback(
    (delta: number) => {
      if (!groups.length) return;
      const nextIdx = Math.max(0, Math.min(groups.length - 1, (activeGroupIndex < 0 ? 0 : activeGroupIndex) + delta));
      setSelectedGroupId(groups[nextIdx].id);
    },
    [groups, activeGroupIndex],
  );

  const handleSelectBest = useCallback(
    async (group: PhotoGroup, photo: PhotoItem, advance = true) => {
      const wasOverride = group.recommended_photo_id !== null && group.recommended_photo_id !== photo.id;
      const res = await api.selectBest(group.id, photo.id, true);
      setProfile(res.preference_profile);

      // Refresh entire group list so re-ranked unreviewed bursts reflect updated learned weights!
      if (tripId) {
        const refreshed = await api.listGroups(tripId, filterBy);
        setGroups(refreshed.groups);
      }
      onStatsChanged();

      if (res.learned_applied && wasOverride) {
        showToast('Best shot picked — preferences adapted from your choice!');
      } else if (group.photos.length > 1) {
        showToast(`Kept ${photo.original_filename} & rejected ${group.photos.length - 1} duplicate(s)`);
      } else {
        showToast(`Kept ${photo.original_filename}`);
      }

      if (advance && activeGroupIndex >= 0 && activeGroupIndex < groups.length - 1) {
        const nextUnreviewed = groups.slice(activeGroupIndex + 1).find((g) => !g.reviewed);
        if (nextUnreviewed) {
          setSelectedGroupId(nextUnreviewed.id);
        } else {
          setSelectedGroupId(groups[activeGroupIndex + 1].id);
        }
      }
    },
    [tripId, filterBy, onStatsChanged, showToast, activeGroupIndex, groups],
  );

  const handleToggleStatus = async (group: PhotoGroup, photo: PhotoItem) => {
    const nextStatus = photo.status === 'keep' ? 'reject' : 'keep';
    const res = await api.togglePhotoStatus(group.id, photo.id, nextStatus);
    setGroups((prev) => prev.map((g) => (g.id === group.id ? res.group : g)));
    onStatsChanged();
  };

  const handleAcceptAllRecommended = async () => {
    if (!tripId) return;
    const res = await api.acceptAllRecommended(tripId);
    await loadGroups();
    onStatsChanged();
    showToast(`Accepted top recommendations across ${res.accepted_groups} group(s).`);
  };

  // Keyboard shortcuts for lightning-fast Mac culling
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement || e.target instanceof HTMLSelectElement) {
        return;
      }
      if (!activeGroup) return;

      if (e.key === 'ArrowRight') {
        e.preventDefault();
        setFocusedPhotoIdx((i) => Math.min(activeGroup.photos.length - 1, i + 1));
      } else if (e.key === 'ArrowLeft') {
        e.preventDefault();
        setFocusedPhotoIdx((i) => Math.max(0, i - 1));
      } else if (e.key === 'ArrowDown' || e.key === 'j') {
        e.preventDefault();
        moveGroup(1);
      } else if (e.key === 'ArrowUp' || e.key === 'k') {
        e.preventDefault();
        moveGroup(-1);
      } else if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        const photo = activeGroup.photos[focusedPhotoIdx];
        if (photo) handleSelectBest(activeGroup, photo, true);
      } else if (e.key === 'a' || e.key === 'A') {
        e.preventDefault();
        const rec = activeGroup.photos.find((p) => p.is_recommended) || activeGroup.photos[0];
        if (rec) handleSelectBest(activeGroup, rec, true);
      } else if (e.key === 'c' || e.key === 'C') {
        e.preventDefault();
        setViewMode((m) => (m === 'compare' ? 'focus' : 'compare'));
      } else if (e.key === 'z' || e.key === 'Z') {
        e.preventDefault();
        if (viewMode === 'compare') {
          setViewMode('focus');
          setZoomed(true);
        } else {
          setZoomed((z) => !z);
        }
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [activeGroup, focusedPhotoIdx, moveGroup, handleSelectBest, viewMode]);

  if (!activeTrip || (activeTrip.stats.total_photos === 0 && !loading)) {
    return (
      <div className="max-w-lg mx-auto my-20 px-6 text-center">
        <div className="w-16 h-16 mx-auto mb-4 rounded-2xl bg-slate-900 border border-slate-800 flex items-center justify-center">
          <ImageIcon className="w-8 h-8 text-slate-500" />
        </div>
        <h3 className="text-lg font-semibold text-white">No photos in this album yet</h3>
        <p className="text-sm text-slate-400 mt-1.5 mb-5">
          Sync photos from your iPhone over Wi-Fi/USB, import a Mac folder, or load sample travel bursts to try smart selection.
        </p>
        <button
          onClick={onGoToSync}
          className="px-5 py-2.5 rounded-xl bg-indigo-500 hover:bg-indigo-400 text-sm font-semibold text-white shadow-lg shadow-indigo-500/20"
        >
          Go to iPhone Sync & Import
        </button>
      </div>
    );
  }

  const focusedPhoto = activeGroup?.photos[focusedPhotoIdx] || activeGroup?.photos[0] || null;
  const stats = activeTrip.stats;
  const reviewProgress =
    stats.total_groups > 0 ? Math.round((stats.reviewed_groups / stats.total_groups) * 100) : 0;

  return (
    <div className="flex flex-col lg:flex-row h-[calc(100vh-58px)] overflow-hidden relative">
      {/* Toast Notification */}
      {toast && (
        <div className="fixed top-16 left-1/2 -translate-x-1/2 z-50 px-4 py-2 rounded-full bg-slate-900/95 border border-indigo-500/40 shadow-2xl text-xs font-medium text-indigo-100 flex items-center gap-2 pointer-events-none">
          <Sparkles className="w-3.5 h-3.5 text-indigo-400" />
          {toast}
        </div>
      )}

      {/* Left Sidebar: Group List */}
      <aside className="w-full lg:w-76 xl:w-84 shrink-0 border-b lg:border-b-0 lg:border-r border-slate-800/90 bg-slate-950/90 flex flex-col max-h-56 lg:max-h-none">
        <div className="p-3.5 border-b border-slate-800/80 space-y-3">
          <div className="flex items-center justify-between text-xs">
            <span className="font-semibold text-slate-200">
              {stats.burst_groups} Similar Set{stats.burst_groups === 1 ? '' : 's'}
            </span>
            <span className="text-slate-400">
              {stats.reviewed_groups}/{stats.total_groups} reviewed
            </span>
          </div>
          <div className="w-full h-1.5 bg-slate-800 rounded-full overflow-hidden">
            <div
              className="h-full bg-gradient-to-r from-indigo-500 to-emerald-400 transition-all"
              style={{ width: `${reviewProgress}%` }}
            />
          </div>

          <div className="grid grid-cols-4 gap-1 bg-slate-900 p-1 rounded-xl border border-slate-800">
            {(
              [
                ['all', 'All'],
                ['bursts', 'Similar'],
                ['unreviewed', 'Todo'],
                ['reviewed', 'Done'],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                onClick={() => setFilterBy(key)}
                className={`py-1 rounded-lg text-[11px] font-medium transition ${
                  filterBy === key ? 'bg-indigo-500 text-white shadow' : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          <div className="flex gap-2">
            <button
              onClick={handleAcceptAllRecommended}
              className="flex-1 py-1.5 px-2.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-[11px] font-medium text-slate-200 flex items-center justify-center gap-1"
              title="Approve AI recommended winner for every unreviewed group"
            >
              <CheckCheck className="w-3.5 h-3.5 text-emerald-400" />
              Accept All Best
            </button>
            <button
              onClick={onOpenOrganize}
              className="py-1.5 px-3 rounded-lg bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/30 text-[11px] font-semibold text-emerald-300"
            >
              Organize ({stats.keep_count})
            </button>
          </div>
        </div>

        {/* Scrollable Group Items */}
        <div className="flex-1 overflow-y-auto p-2 space-y-1.5">
          {groups.map((grp) => {
            const isSelected = grp.id === activeGroup?.id;
            const cover = grp.photos.find((p) => p.id === grp.selected_photo_id) || grp.photos[0];
            return (
              <button
                key={grp.id}
                onClick={() => setSelectedGroupId(grp.id)}
                className={`w-full text-left p-2 rounded-xl border transition flex items-center gap-2.5 ${
                  isSelected
                    ? 'bg-indigo-500/15 border-indigo-400/70'
                    : 'bg-slate-900/40 border-transparent hover:bg-slate-900 hover:border-slate-800'
                }`}
              >
                <div className="relative w-12 h-12 rounded-lg overflow-hidden bg-slate-800 shrink-0">
                  {cover && (
                    <img src={cover.thumb_url} alt="" className="w-full h-full object-cover" loading="lazy" />
                  )}
                  {grp.photos.length > 1 && (
                    <span className="absolute bottom-0.5 right-0.5 px-1 py-0.2 rounded bg-black/75 text-[10px] font-bold text-white">
                      {grp.photos.length}
                    </span>
                  )}
                </div>
                <div className="flex-1 min-w-0">
                  <div className="flex items-center justify-between gap-1">
                    <span className="text-xs font-medium text-slate-100 truncate">{grp.label}</span>
                    {grp.reviewed && <Check className="w-3.5 h-3.5 text-emerald-400 shrink-0" />}
                  </div>
                  <div className="text-[11px] text-slate-400 mt-0.5 flex items-center gap-1.5">
                    {grp.group_type === 'burst' ? (
                      <span className="text-amber-300/90">
                        {Math.round(grp.avg_similarity * 100)}% match
                      </span>
                    ) : (
                      <span>Unique frame</span>
                    )}
                    <span>•</span>
                    <span className="text-emerald-400">
                      {grp.photos.filter((p) => p.status === 'keep').length} keep
                    </span>
                  </div>
                </div>
              </button>
            );
          })}
          {groups.length === 0 && !loading && (
            <div className="p-6 text-center text-xs text-slate-500">No groups match this filter.</div>
          )}
        </div>
      </aside>

      {/* Main Comparison Stage */}
      <main className="flex-1 flex flex-col min-w-0 bg-slate-950 overflow-hidden">
        {activeGroup ? (
          <>
            {/* Stage Header */}
            <div className="px-4 sm:px-5 py-3 border-b border-slate-800/80 bg-slate-900/40 flex flex-wrap items-center justify-between gap-3">
              <div className="min-w-0">
                <div className="flex items-center gap-2 flex-wrap">
                  <h2 className="text-sm sm:text-base font-semibold text-white truncate">{activeGroup.label}</h2>
                  {activeGroup.reviewed ? (
                    <span className="px-2 py-0.5 rounded-full bg-emerald-500/15 border border-emerald-500/30 text-[11px] font-medium text-emerald-300">
                      Reviewed
                    </span>
                  ) : (
                    <span className="px-2 py-0.5 rounded-full bg-amber-500/15 border border-amber-500/30 text-[11px] font-medium text-amber-300">
                      Auto-ranked
                    </span>
                  )}
                  {profile && profile.feedback_count > 0 && (
                    <span className="hidden sm:inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-indigo-500/15 text-[11px] text-indigo-300">
                      <Brain className="w-3 h-3" />
                      Personalized ({profile.feedback_count} picks)
                    </span>
                  )}
                </div>
                {activeGroup.recommendation_reasons.length > 0 && (
                  <div className="flex items-center gap-1.5 flex-wrap mt-1">
                    <span className="text-[11px] text-slate-400">Top pick why:</span>
                    {activeGroup.recommendation_reasons.map((r, i) => (
                      <span
                        key={i}
                        className="text-[11px] px-2 py-0.5 rounded-md bg-slate-800/90 text-indigo-200 border border-slate-700/80"
                      >
                        {r}
                      </span>
                    ))}
                  </div>
                )}
              </div>

              <div className="flex items-center gap-2">
                <div className="flex bg-slate-900 rounded-lg border border-slate-800 p-0.5">
                  <button
                    onClick={() => setViewMode('compare')}
                    className={`px-2.5 py-1 rounded-md text-xs flex items-center gap-1 ${
                      viewMode === 'compare' ? 'bg-slate-700 text-white' : 'text-slate-400 hover:text-slate-200'
                    }`}
                  >
                    <Grid2x2 className="w-3.5 h-3.5" />
                    Compare ({activeGroup.photos.length})
                  </button>
                  <button
                    onClick={() => setViewMode('focus')}
                    className={`px-2.5 py-1 rounded-md text-xs flex items-center gap-1 ${
                      viewMode === 'focus' ? 'bg-slate-700 text-white' : 'text-slate-400 hover:text-slate-200'
                    }`}
                  >
                    <Columns2 className="w-3.5 h-3.5" />
                    Inspect
                  </button>
                </div>

                <div className="flex items-center gap-1">
                  <button
                    disabled={activeGroupIndex <= 0}
                    onClick={() => moveGroup(-1)}
                    className="p-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 disabled:opacity-30 border border-slate-800 text-slate-300"
                    title="Previous group (↑)"
                  >
                    <ChevronLeft className="w-4 h-4" />
                  </button>
                  <button
                    disabled={activeGroupIndex >= groups.length - 1}
                    onClick={() => moveGroup(1)}
                    className="p-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 disabled:opacity-30 border border-slate-800 text-slate-300"
                    title="Next group (↓)"
                  >
                    <ChevronRight className="w-4 h-4" />
                  </button>
                </div>
              </div>
            </div>

            {/* Stage Content */}
            {viewMode === 'compare' ? (
              <div className="flex-1 overflow-y-auto p-4 sm:p-5">
                <div
                  className={`grid gap-4 ${
                    activeGroup.photos.length === 1
                      ? 'grid-cols-1 max-w-2xl mx-auto'
                      : activeGroup.photos.length === 2
                        ? 'grid-cols-1 md:grid-cols-2'
                        : 'grid-cols-1 md:grid-cols-2 xl:grid-cols-3'
                  }`}
                >
                  {activeGroup.photos.map((photo, idx) => {
                    const isFocused = idx === focusedPhotoIdx;
                    const isKept = photo.status === 'keep';
                    const isRec = photo.is_recommended;
                    const m = photo.metrics;

                    return (
                      <div
                        key={photo.id}
                        onClick={() => setFocusedPhotoIdx(idx)}
                        className={`group rounded-2xl overflow-hidden border transition flex flex-col bg-slate-900/70 ${
                          isKept
                            ? 'border-emerald-400/80 ring-1 ring-emerald-400/40 shadow-xl shadow-emerald-950/30'
                            : isFocused
                              ? 'border-indigo-400/70'
                              : 'border-slate-800 hover:border-slate-700'
                        }`}
                      >
                        {/* Image Container */}
                        <div className="relative aspect-[4/3] bg-black overflow-hidden">
                          <img
                            src={photo.preview_url}
                            alt={photo.original_filename}
                            className={`w-full h-full object-contain transition duration-200 ${
                              photo.status === 'reject' ? 'opacity-65 group-hover:opacity-100' : ''
                            }`}
                          />

                          {/* Top Badges */}
                          <div className="absolute top-2.5 left-2.5 flex items-center gap-1.5 flex-wrap">
                            {isRec && (
                              <span className="px-2 py-0.5 rounded-full bg-amber-500/90 text-slate-950 text-[11px] font-bold flex items-center gap-1 shadow">
                                <Star className="w-3 h-3 fill-slate-950" />
                                AI Best
                              </span>
                            )}
                            {isKept ? (
                              <span className="px-2 py-0.5 rounded-full bg-emerald-500/90 text-slate-950 text-[11px] font-bold flex items-center gap-1 shadow">
                                <Check className="w-3 h-3 stroke-[3]" />
                                Keep
                              </span>
                            ) : (
                              <span className="px-2 py-0.5 rounded-full bg-slate-950/80 border border-slate-700 text-slate-300 text-[11px] font-medium">
                                Duplicate
                              </span>
                            )}
                          </div>

                          {/* Score Pill */}
                          <div className="absolute top-2.5 right-2.5 flex items-center gap-1.5">
                            <span className="px-2 py-0.5 rounded-lg bg-slate-950/85 border border-slate-700/80 text-xs font-bold text-white">
                              {photo.quality_score.toFixed(1)}
                            </span>
                            <button
                              onClick={(e) => {
                                e.stopPropagation();
                                setFocusedPhotoIdx(idx);
                                setViewMode('focus');
                              }}
                              className="p-1.5 rounded-lg bg-slate-950/80 hover:bg-slate-800 text-slate-200 border border-slate-700/80"
                              title="Inspect full size"
                            >
                              <Maximize2 className="w-3.5 h-3.5" />
                            </button>
                          </div>

                          {/* Face / Expression indicator */}
                          {(m.face_count ?? 0) > 0 && (
                            <div className="absolute bottom-2 left-2 flex items-center gap-1.5">
                              {(m.eyes_open_faces ?? 0) > 0 && (
                                <span className="px-2 py-0.5 rounded-md bg-black/75 text-[10px] text-emerald-300 flex items-center gap-1">
                                  <Eye className="w-3 h-3" /> Eyes open
                                </span>
                              )}
                              {(m.smiling_faces ?? 0) > 0 && (
                                <span className="px-2 py-0.5 rounded-md bg-black/75 text-[10px] text-amber-300 flex items-center gap-1">
                                  <Smile className="w-3 h-3" /> Smile
                                </span>
                              )}
                            </div>
                          )}
                        </div>

                        {/* Metadata + Metrics + Action Buttons */}
                        <div className="p-3.5 flex-1 flex flex-col justify-between space-y-3">
                          <div>
                            <div className="flex items-center justify-between gap-2 text-xs">
                              <span className="font-medium text-slate-200 truncate" title={photo.original_filename}>
                                {photo.original_filename}
                              </span>
                              <span className="text-[11px] text-slate-500 shrink-0">
                                {photo.width}×{photo.height} · {formatBytes(photo.file_size)}
                              </span>
                            </div>

                            <div className="grid grid-cols-5 gap-2 mt-2.5">
                              <MetricBar label="Sharp" value={m.sharpness} highlight={m.sharpness >= 0.72} />
                              <MetricBar label="Light" value={m.exposure} highlight={m.exposure >= 0.75} />
                              <MetricBar label="Faces" value={m.faces} highlight={m.faces >= 0.75} />
                              <MetricBar label="Frame" value={m.composition} highlight={m.composition >= 0.72} />
                              <MetricBar label="Color" value={m.color} highlight={m.color >= 0.72} />
                            </div>
                          </div>

                          <div className="flex items-center gap-2 pt-1">
                            <button
                              onClick={(e) => {
                                e.stopPropagation();
                                handleSelectBest(activeGroup, photo, true);
                              }}
                              className={`flex-1 py-2 px-3 rounded-xl text-xs font-semibold transition flex items-center justify-center gap-1.5 ${
                                isKept && activeGroup.reviewed
                                  ? 'bg-emerald-500 text-slate-950 hover:bg-emerald-400'
                                  : 'bg-indigo-500 hover:bg-indigo-400 text-white'
                              }`}
                            >
                              <Star className="w-3.5 h-3.5" />
                              {activeGroup.photos.length > 1 ? 'Keep Best Only' : 'Keep Photo'}
                            </button>

                            <button
                              onClick={(e) => {
                                e.stopPropagation();
                                handleToggleStatus(activeGroup, photo);
                              }}
                              className={`px-2.5 py-2 rounded-xl text-xs font-medium border transition ${
                                isKept
                                  ? 'bg-slate-800 hover:bg-rose-500/20 border-slate-700 hover:border-rose-500/40 text-slate-300 hover:text-rose-200'
                                  : 'bg-slate-800 hover:bg-emerald-500/20 border-slate-700 hover:border-emerald-500/40 text-slate-300 hover:text-emerald-200'
                              }`}
                              title={isKept ? 'Mark as reject' : 'Also keep this shot'}
                            >
                              {isKept ? <X className="w-4 h-4" /> : <Check className="w-4 h-4" />}
                            </button>
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            ) : (
              /* Single Focus & Zoom Loupe View */
              focusedPhoto && (
                <div className="flex-1 flex flex-col overflow-hidden">
                  <div className="flex-1 relative bg-black flex items-center justify-center overflow-auto p-3">
                    <img
                      src={focusedPhoto.preview_url}
                      alt={focusedPhoto.original_filename}
                      onClick={() => setZoomed((z) => !z)}
                      className={`transition-transform duration-200 cursor-zoom-in ${
                        zoomed ? 'scale-150 sm:scale-[2.0] cursor-zoom-out' : 'max-h-full max-w-full object-contain'
                      }`}
                    />

                    <div className="absolute bottom-4 left-1/2 -translate-x-1/2 flex items-center gap-2 bg-slate-900/90 backdrop-blur border border-slate-700/80 px-3 py-2 rounded-2xl shadow-2xl">
                      <button
                        onClick={() => setZoomed((z) => !z)}
                        className="px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 flex items-center gap-1"
                      >
                        {zoomed ? <ZoomOut className="w-3.5 h-3.5" /> : <ZoomIn className="w-3.5 h-3.5" />}
                        {zoomed ? '100%' : 'Zoom 2×'}
                      </button>
                      <button
                        onClick={() => handleSelectBest(activeGroup, focusedPhoto, true)}
                        className="px-4 py-1.5 rounded-lg bg-indigo-500 hover:bg-indigo-400 text-xs font-semibold text-white flex items-center gap-1.5"
                      >
                        <Star className="w-3.5 h-3.5" />
                        Keep Best Only (Enter)
                      </button>
                      <span className="text-xs text-slate-400 px-1.5">
                        Score <strong className="text-white">{focusedPhoto.quality_score.toFixed(1)}</strong>
                      </span>
                    </div>
                  </div>

                  {/* Filmstrip */}
                  <div className="h-24 border-t border-slate-800 bg-slate-950 px-4 flex items-center gap-2.5 overflow-x-auto">
                    {activeGroup.photos.map((p, idx) => (
                      <button
                        key={p.id}
                        onClick={() => {
                          setFocusedPhotoIdx(idx);
                          setZoomed(false);
                        }}
                        className={`relative h-16 w-24 rounded-lg overflow-hidden border-2 shrink-0 transition ${
                          idx === focusedPhotoIdx
                            ? 'border-indigo-400 scale-105'
                            : p.status === 'keep'
                              ? 'border-emerald-500/60'
                              : 'border-slate-800 opacity-60 hover:opacity-100'
                        }`}
                      >
                        <img src={p.thumb_url} alt="" className="w-full h-full object-cover" />
                        <span className="absolute bottom-0.5 right-0.5 px-1 rounded bg-black/75 text-[10px] text-white font-semibold">
                          {p.quality_score.toFixed(0)}
                        </span>
                      </button>
                    ))}
                  </div>
                </div>
              )
            )}

            {/* Keyboard Hint Footer (Desktop) */}
            <div className="hidden lg:flex items-center justify-between px-5 py-2 border-t border-slate-800/80 bg-slate-900/30 text-[11px] text-slate-500">
              <div className="flex items-center gap-4">
                <span>
                  <kbd className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-300">←</kbd>{' '}
                  <kbd className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-300">→</kbd> Switch photo
                </span>
                <span>
                  <kbd className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-300">↑</kbd>{' '}
                  <kbd className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-300">↓</kbd> Next/Prev group
                </span>
                <span>
                  <kbd className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-300">Enter</kbd> Keep best & advance
                </span>
                <span>
                  <kbd className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-300">A</kbd> Accept AI pick
                </span>
                <span>
                  <kbd className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-300">C</kbd> Compare / Inspect
                </span>
              </div>
              <span className="text-slate-400">
                {stats.keep_count} kept · {stats.reject_count} duplicates ready to archive ({formatBytes(stats.reclaimable_bytes)})
              </span>
            </div>
          </>
        ) : (
          <div className="flex-1 flex items-center justify-center text-slate-500 text-sm">
            Select a photo group from the sidebar to review.
          </div>
        )}
      </main>
    </div>
  );
}
