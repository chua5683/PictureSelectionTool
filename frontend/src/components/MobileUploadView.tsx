import { useRef, useState } from 'react';
import { CheckCircle2, CloudUpload, Images, Loader2, RefreshCw, Smartphone, Sparkles } from 'lucide-react';
import { api, formatBytes, sha256File } from '../api';
import type { Trip } from '../types';

interface Props {
  trips: Trip[];
  activeTripId: number;
  syncToken: string;
  onSelectTrip: (tripId: number) => void;
  onSyncComplete: () => void;
  onSwitchToReview: () => void;
}

export function MobileUploadView({
  trips,
  activeTripId,
  syncToken,
  onSelectTrip,
  onSyncComplete,
  onSwitchToReview,
}: Props) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [uploading, setUploading] = useState(false);
  const [progressText, setProgressText] = useState('');
  const [progressPct, setProgressPct] = useState(0);
  const [summary, setSummary] = useState<{
    imported: number;
    skipped: number;
    failed: number;
    totalBytes: number;
  } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleFilesSelected = async (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    const files = Array.from(fileList);
    setUploading(true);
    setError(null);
    setSummary(null);
    setProgressPct(5);
    setProgressText(`Checking ${files.length} photo(s) for already-synced duplicates...`);

    try {
      // Incremental dedup: compute SHA-256 on-device when SubtleCrypto is available
      const toUpload: File[] = [];
      let skippedLocal = 0;

      const hashes: (string | null)[] = [];
      for (const f of files) {
        hashes.push(await sha256File(f));
      }
      const validHashes = hashes.filter((h): h is string => Boolean(h));
      let existingSet = new Set<string>();
      if (validHashes.length > 0) {
        try {
          const check = await api.checkHashes(activeTripId, validHashes);
          existingSet = new Set(check.existing);
        } catch {
          // Fall back to server-side dedup
        }
      }

      files.forEach((f, idx) => {
        const h = hashes[idx];
        if (h && existingSet.has(h)) {
          skippedLocal++;
        } else {
          toUpload.push(f);
        }
      });

      let totalImported = 0;
      let totalSkipped = skippedLocal;
      let totalFailed = 0;
      const totalBytes = toUpload.reduce((acc, f) => acc + f.size, 0);

      // Upload in batches of 6 so iPhone Safari stays responsive and resilient
      const batchSize = 6;
      for (let i = 0; i < toUpload.length; i += batchSize) {
        const batch = toUpload.slice(i, i + batchSize);
        const isLastBatch = i + batchSize >= toUpload.length;
        const pct = Math.min(95, Math.round(15 + (i / Math.max(1, toUpload.length)) * 80));
        setProgressPct(pct);
        setProgressText(
          `Syncing ${Math.min(i + batch.length, toUpload.length)} of ${toUpload.length} new photo(s) to Mac...`,
        );

        const res = await api.uploadPhotos(batch, activeTripId, {
          deviceName: 'iPhone Safari',
          sourceType: 'wifi',
          token: syncToken || undefined,
          autoGroup: isLastBatch,
        });
        totalImported += res.imported;
        totalSkipped += res.skipped_duplicates;
        totalFailed += res.failed;
      }

      setProgressPct(100);
      setProgressText('Sync complete!');
      setSummary({
        imported: totalImported,
        skipped: totalSkipped,
        failed: totalFailed,
        totalBytes,
      });
      onSyncComplete();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Upload failed');
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const activeTrip = trips.find((t) => t.id === activeTripId);

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex flex-col px-4 py-6 max-w-md mx-auto">
      <div className="flex items-center justify-between mb-6">
        <div className="flex items-center gap-2.5">
          <div className="w-10 h-10 rounded-2xl bg-indigo-500/20 border border-indigo-400/30 flex items-center justify-center">
            <Smartphone className="w-5 h-5 text-indigo-400" />
          </div>
          <div>
            <h1 className="text-lg font-semibold tracking-tight">FramePick Sync</h1>
            <p className="text-xs text-slate-400">iPhone → Mac Local Wi-Fi</p>
          </div>
        </div>
        <button
          onClick={onSwitchToReview}
          className="text-xs font-medium px-3 py-1.5 rounded-full bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700"
        >
          Open Culling UI
        </button>
      </div>

      {/* Trip Selector */}
      <div className="bg-slate-900/90 border border-slate-800 rounded-2xl p-4 mb-4">
        <label className="block text-xs font-medium text-slate-400 mb-1.5">Destination Album / Trip on Mac</label>
        <select
          value={activeTripId}
          onChange={(e) => onSelectTrip(Number(e.target.value))}
          className="w-full bg-slate-950 border border-slate-700 rounded-xl px-3 py-2.5 text-sm text-slate-100 focus:outline-none focus:border-indigo-500"
        >
          {trips.map((t) => (
            <option key={t.id} value={t.id}>
              {t.name} ({t.stats.total_photos} photos)
            </option>
          ))}
        </select>
        {activeTrip && (
          <div className="mt-3 flex items-center gap-4 text-xs text-slate-400">
            <span>{activeTrip.stats.total_photos} synced</span>
            <span>•</span>
            <span>{activeTrip.stats.burst_groups} duplicate sets</span>
            <span>•</span>
            <span className="text-emerald-400">{activeTrip.stats.keep_count} kept</span>
          </div>
        )}
      </div>

      {/* Big Upload Card */}
      <div className="bg-gradient-to-b from-indigo-950/50 to-slate-900 border border-indigo-500/30 rounded-3xl p-6 text-center shadow-xl">
        <input
          ref={fileInputRef}
          type="file"
          accept="image/*,.heic,.heif"
          multiple
          className="hidden"
          onChange={(e) => handleFilesSelected(e.target.files)}
        />
        <div className="w-16 h-16 mx-auto mb-4 rounded-2xl bg-indigo-500/20 border border-indigo-400/30 flex items-center justify-center">
          {uploading ? (
            <Loader2 className="w-8 h-8 text-indigo-400 animate-spin" />
          ) : (
            <CloudUpload className="w-8 h-8 text-indigo-400" />
          )}
        </div>

        <h2 className="text-lg font-semibold mb-1">Sync iPhone Photos to Mac</h2>
        <p className="text-xs text-slate-400 mb-5 leading-relaxed">
          Select travel or event photos from your Camera Roll. Full-resolution HEIC/JPEG files transfer directly over Wi-Fi — duplicates are automatically skipped.
        </p>

        <button
          disabled={uploading}
          onClick={() => fileInputRef.current?.click()}
          className="w-full py-3.5 px-5 rounded-2xl bg-indigo-500 hover:bg-indigo-400 active:scale-[0.99] disabled:opacity-50 font-semibold text-white text-base shadow-lg shadow-indigo-500/25 transition flex items-center justify-center gap-2"
        >
          <Images className="w-5 h-5" />
          {uploading ? 'Syncing to Mac...' : 'Select Photos to Sync'}
        </button>

        {uploading && (
          <div className="mt-5 text-left">
            <div className="flex justify-between text-xs text-indigo-300 mb-1.5">
              <span>{progressText}</span>
              <span>{progressPct}%</span>
            </div>
            <div className="w-full h-2 bg-slate-800 rounded-full overflow-hidden">
              <div
                className="h-full bg-indigo-400 transition-all duration-300"
                style={{ width: `${progressPct}%` }}
              />
            </div>
          </div>
        )}

        {error && (
          <div className="mt-4 p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300 text-left">
            {error}
          </div>
        )}

        {summary && (
          <div className="mt-5 p-4 rounded-2xl bg-emerald-500/10 border border-emerald-500/30 text-left">
            <div className="flex items-center gap-2 text-emerald-400 font-semibold text-sm mb-2">
              <CheckCircle2 className="w-4 h-4" />
              Synced to Mac!
            </div>
            <div className="grid grid-cols-3 gap-2 text-center">
              <div className="bg-slate-950/60 rounded-xl p-2">
                <div className="text-base font-bold text-white">{summary.imported}</div>
                <div className="text-[11px] text-slate-400">New</div>
              </div>
              <div className="bg-slate-950/60 rounded-xl p-2">
                <div className="text-base font-bold text-amber-300">{summary.skipped}</div>
                <div className="text-[11px] text-slate-400">Skipped</div>
              </div>
              <div className="bg-slate-950/60 rounded-xl p-2">
                <div className="text-base font-bold text-indigo-300">{formatBytes(summary.totalBytes)}</div>
                <div className="text-[11px] text-slate-400">Sent</div>
              </div>
            </div>
            <button
              onClick={onSwitchToReview}
              className="mt-3 w-full py-2.5 rounded-xl bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/30 text-emerald-300 text-xs font-semibold flex items-center justify-center gap-1.5"
            >
              <Sparkles className="w-4 h-4" />
              Review Best Shots Now
            </button>
          </div>
        )}
      </div>

      <div className="mt-6 bg-slate-900/60 border border-slate-800/80 rounded-2xl p-4 text-xs text-slate-400 space-y-2">
        <div className="flex items-center gap-2 text-slate-200 font-medium">
          <RefreshCw className="w-3.5 h-3.5 text-indigo-400" />
          Smart Incremental Sync
        </div>
        <p>
          Already-synced photos are fingerprinted with SHA-256 and skipped automatically, so you can safely select an entire trip day without duplicating files on your Mac.
        </p>
      </div>
    </div>
  );
}
