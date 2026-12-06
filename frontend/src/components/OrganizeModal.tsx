import { useEffect, useState } from 'react';
import {
  ArchiveRestore,
  CheckCircle2,
  FolderCheck,
  FolderOpen,
  Loader2,
  ShieldCheck,
  Trash2,
  X,
} from 'lucide-react';
import { api, formatBytes } from '../api';
import type { ArchivedPhoto, Trip } from '../types';

interface Props {
  trip: Trip;
  onClose: () => void;
  onUpdated: () => void;
}

export function OrganizeModal({ trip, onClose, onUpdated }: Props) {
  const [tab, setTab] = useState<'finalize' | 'archive'>('finalize');
  const [customDir, setCustomDir] = useState('');
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{
    kept_exported: number;
    archived_moved: number;
    saved_bytes: number;
    curated_dir: string;
    archive_dir: string;
  } | null>(null);
  const [archivedPhotos, setArchivedPhotos] = useState<ArchivedPhoto[]>([]);
  const [error, setError] = useState<string | null>(null);

  const loadArchive = async () => {
    try {
      const list = await api.listArchived(trip.id);
      setArchivedPhotos(list);
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    loadArchive();
  }, [trip.id]);

  const handleFinalize = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.finalizeTrip(trip.id, customDir.trim() || undefined);
      setResult(res);
      await loadArchive();
      onUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Finalize failed');
    } finally {
      setBusy(false);
    }
  };

  const handleRestore = async (photoIds?: number[]) => {
    setBusy(true);
    try {
      await api.restoreArchived(trip.id, photoIds);
      await loadArchive();
      onUpdated();
    } finally {
      setBusy(false);
    }
  };

  const handlePurge = async () => {
    if (!window.confirm('Permanently delete all archived duplicate files for this trip? Kept curated photos are NOT affected.')) {
      return;
    }
    setBusy(true);
    try {
      await api.emptyArchive(trip.id);
      await loadArchive();
      onUpdated();
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-slate-900 border border-slate-800 rounded-3xl max-w-2xl w-full max-h-[88vh] flex flex-col overflow-hidden shadow-2xl">
        {/* Header */}
        <div className="px-6 py-4 border-b border-slate-800 flex items-center justify-between">
          <div>
            <h3 className="text-base font-semibold text-white flex items-center gap-2">
              <ShieldCheck className="w-5 h-5 text-emerald-400" />
              Non-Destructive Organize & Reversible Archive
            </h3>
            <p className="text-xs text-slate-400 mt-0.5">Album: {trip.name}</p>
          </div>
          <button onClick={onClose} className="p-1.5 rounded-lg hover:bg-slate-800 text-slate-400">
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Tabs */}
        <div className="px-6 pt-3 flex gap-2 border-b border-slate-800">
          <button
            onClick={() => setTab('finalize')}
            className={`pb-2.5 px-2 text-xs font-semibold border-b-2 transition ${
              tab === 'finalize'
                ? 'border-emerald-400 text-emerald-300'
                : 'border-transparent text-slate-400 hover:text-slate-200'
            }`}
          >
            Organize Best Photos
          </button>
          <button
            onClick={() => setTab('archive')}
            className={`pb-2.5 px-2 text-xs font-semibold border-b-2 transition ${
              tab === 'archive'
                ? 'border-amber-400 text-amber-300'
                : 'border-transparent text-slate-400 hover:text-slate-200'
            }`}
          >
            Reversible Archive ({archivedPhotos.length})
          </button>
        </div>

        <div className="p-6 overflow-y-auto flex-1 space-y-5">
          {tab === 'finalize' ? (
            <>
              <div className="grid grid-cols-3 gap-3">
                <div className="bg-slate-950 border border-slate-800 rounded-2xl p-4 text-center">
                  <div className="text-2xl font-bold text-emerald-400">{trip.stats.keep_count}</div>
                  <div className="text-xs text-slate-400 mt-0.5">Best Kept Photos</div>
                </div>
                <div className="bg-slate-950 border border-slate-800 rounded-2xl p-4 text-center">
                  <div className="text-2xl font-bold text-amber-300">{trip.stats.reject_count}</div>
                  <div className="text-xs text-slate-400 mt-0.5">Duplicates to Archive</div>
                </div>
                <div className="bg-slate-950 border border-slate-800 rounded-2xl p-4 text-center">
                  <div className="text-2xl font-bold text-indigo-300">
                    {formatBytes(trip.stats.reclaimable_bytes)}
                  </div>
                  <div className="text-xs text-slate-400 mt-0.5">Duplicate Space</div>
                </div>
              </div>

              <div className="bg-slate-950/70 border border-slate-800 rounded-2xl p-4 text-xs text-slate-300 space-y-2 leading-relaxed">
                <div className="font-semibold text-white">What happens when you organize (100% safe):</div>
                <ul className="list-disc list-inside space-y-1 text-slate-400">
                  <li>
                    All <strong className="text-emerald-300">Kept</strong> photos are copied at full original quality (with EXIF intact) into <code className="text-slate-200">Curated/{trip.name}/YYYY-MM-DD/</code>.
                  </li>
                  <li>
                    All <strong className="text-amber-300">Rejected duplicates</strong> are moved to a reversible <code className="text-slate-200">Archive/{trip.name}/</code> folder — nothing is permanently deleted unless you empty the archive later.
                  </li>
                </ul>
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-400 mb-1.5">
                  Optional custom Curated output folder (leave blank for default Mac library)
                </label>
                <input
                  type="text"
                  value={customDir}
                  onChange={(e) => setCustomDir(e.target.value)}
                  placeholder="e.g. ~/Pictures/Curated"
                  className="w-full bg-slate-950 border border-slate-800 rounded-xl px-3.5 py-2.5 text-xs text-slate-200 focus:outline-none focus:border-emerald-500"
                />
              </div>

              {error && (
                <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
                  {error}
                </div>
              )}

              {result && (
                <div className="p-4 rounded-2xl bg-emerald-500/10 border border-emerald-500/30 space-y-3">
                  <div className="flex items-center gap-2 text-emerald-300 font-semibold text-sm">
                    <CheckCircle2 className="w-4 h-4" />
                    Organized {result.kept_exported} kept photo(s) & archived {result.archived_moved} duplicate(s)!
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <button
                      onClick={() => api.openFolder(result.curated_dir)}
                      className="px-3 py-1.5 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 text-xs font-medium text-emerald-200 flex items-center gap-1.5"
                    >
                      <FolderOpen className="w-3.5 h-3.5" />
                      Open Curated in Finder
                    </button>
                    <button
                      onClick={() => api.openFolder(result.archive_dir)}
                      className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs font-medium text-slate-200 flex items-center gap-1.5"
                    >
                      <FolderOpen className="w-3.5 h-3.5" />
                      Open Archive in Finder
                    </button>
                  </div>
                </div>
              )}

              <button
                disabled={busy || (trip.stats.keep_count === 0 && trip.stats.reject_count === 0)}
                onClick={handleFinalize}
                className="w-full py-3 rounded-2xl bg-emerald-500 hover:bg-emerald-400 disabled:opacity-40 text-slate-950 font-bold text-sm flex items-center justify-center gap-2 shadow-lg shadow-emerald-500/20 transition"
              >
                {busy ? <Loader2 className="w-4 h-4 animate-spin" /> : <FolderCheck className="w-4 h-4" />}
                {busy ? 'Organizing Photos...' : 'Export Kept Best Photos & Archive Duplicates'}
              </button>
            </>
          ) : (
            <div className="space-y-4">
              {archivedPhotos.length === 0 ? (
                <div className="py-12 text-center text-xs text-slate-500">
                  No archived duplicate photos yet.
                </div>
              ) : (
                <>
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs text-slate-400">
                      {archivedPhotos.length} archived photo(s) ({formatBytes(trip.stats.archived_bytes)}) — restore any photo back to your album with 1 click.
                    </span>
                    <div className="flex items-center gap-2 shrink-0">
                      <button
                        disabled={busy}
                        onClick={() => handleRestore()}
                        className="px-3 py-1.5 rounded-lg bg-indigo-500/20 hover:bg-indigo-500/30 text-indigo-200 text-xs font-semibold flex items-center gap-1"
                      >
                        <ArchiveRestore className="w-3.5 h-3.5" />
                        Restore All
                      </button>
                      <button
                        disabled={busy}
                        onClick={handlePurge}
                        className="px-3 py-1.5 rounded-lg bg-rose-500/15 hover:bg-rose-500/25 text-rose-300 text-xs font-semibold flex items-center gap-1"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                        Empty Archive
                      </button>
                    </div>
                  </div>

                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
                    {archivedPhotos.map((p) => (
                      <div
                        key={p.id}
                        className="bg-slate-950 border border-slate-800 rounded-xl overflow-hidden flex flex-col"
                      >
                        <div className="aspect-[4/3] bg-black">
                          <img src={p.thumb_url} alt={p.original_filename} className="w-full h-full object-cover" />
                        </div>
                        <div className="p-2 flex items-center justify-between gap-1">
                          <span className="text-[11px] text-slate-300 truncate">{p.original_filename}</span>
                          <button
                            disabled={busy}
                            onClick={() => handleRestore([p.id])}
                            className="shrink-0 px-2 py-0.5 rounded bg-slate-800 hover:bg-indigo-500/30 text-[10px] font-semibold text-indigo-300"
                          >
                            Restore
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                </>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
