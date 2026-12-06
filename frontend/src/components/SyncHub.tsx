import { useEffect, useRef, useState } from 'react';
import {
  Apple,
  Check,
  ChevronRight,
  CloudUpload,
  Copy,
  FolderOpen,
  History,
  Loader2,
  QrCode,
  RefreshCw,
  Smartphone,
  Sparkles,
  Usb,
} from 'lucide-react';
import { api } from '../api';
import type { SyncInfo, SyncLogEntry, Trip } from '../types';

interface Props {
  activeTrip: Trip | null;
  onDataImported: () => void;
  onGoToCull: () => void;
}

export function SyncHub({ activeTrip, onDataImported, onGoToCull }: Props) {
  const [syncInfo, setSyncInfo] = useState<SyncInfo | null>(null);
  const [history, setHistory] = useState<SyncLogEntry[]>([]);
  const [copiedUrl, setCopiedUrl] = useState(false);
  const [showShortcutGuide, setShowShortcutGuide] = useState(false);

  // Drag & drop / upload state
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [busyMessage, setBusyMessage] = useState<string | null>(null);
  const [statusBanner, setStatusBanner] = useState<{ kind: 'success' | 'error'; text: string } | null>(null);

  // Mac folder browser state
  const [folderPath, setFolderPath] = useState('~/Pictures');
  const [recursive, setRecursive] = useState(true);
  const [browserDir, setBrowserDir] = useState<{
    current: string;
    parent: string | null;
    folders: { name: string; path: string }[];
  } | null>(null);

  // Apple Photos state
  const [appleAlbums, setAppleAlbums] = useState<{ name: string; count: number }[] | null>(null);
  const [appleError, setAppleError] = useState<string | null>(null);
  const [selectedAlbum, setSelectedAlbum] = useState<string>('');
  const [appleLimit, setAppleLimit] = useState(60);

  // USB iPhone state
  const [usbInfo, setUsbInfo] = useState<{
    available: boolean;
    devices: { name: string; uuid: string; transport: string }[];
    message: string;
  } | null>(null);
  const [usbLimit, setUsbLimit] = useState(60);

  const tripId = activeTrip?.id ?? 1;

  const refreshMeta = async () => {
    const [infoRes, histRes, dirsRes] = await Promise.allSettled([
      api.getSyncInfo(tripId),
      api.getSyncHistory(tripId),
      api.browseFolders(),
    ]);
    if (infoRes.status === 'fulfilled') setSyncInfo(infoRes.value);
    if (histRes.status === 'fulfilled') setHistory(histRes.value);
    if (dirsRes.status === 'fulfilled') setBrowserDir(dirsRes.value);
  };

  useEffect(() => {
    refreshMeta();
  }, [tripId]);

  const handleCopy = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedUrl(true);
      setTimeout(() => setCopiedUrl(false), 1800);
    } catch {
      // ignore
    }
  };

  const handleLocalUpload = async (files: FileList | File[]) => {
    const arr = Array.from(files);
    if (!arr.length) return;
    setBusyMessage(`Uploading & analyzing ${arr.length} photo(s)...`);
    setStatusBanner(null);
    try {
      const res = await api.uploadPhotos(arr, tripId, { deviceName: 'Mac Upload', sourceType: 'wifi' });
      setStatusBanner({
        kind: 'success',
        text: `Imported ${res.imported} new photo(s) (${res.skipped_duplicates} duplicate(s) skipped). Similar shots have been grouped!`,
      });
      onDataImported();
      refreshMeta();
    } catch (err) {
      setStatusBanner({ kind: 'error', text: err instanceof Error ? err.message : 'Upload failed' });
    } finally {
      setBusyMessage(null);
    }
  };

  const handleImportFolder = async () => {
    if (!folderPath.trim()) return;
    setBusyMessage(`Scanning & analyzing photos in ${folderPath}...`);
    setStatusBanner(null);
    try {
      const res = await api.importFolder(tripId, folderPath.trim(), recursive);
      setStatusBanner({
        kind: 'success',
        text: `Found ${res.total_found} photos: imported ${res.imported} new, skipped ${res.skipped_duplicates} duplicates.`,
      });
      onDataImported();
      refreshMeta();
    } catch (err) {
      setStatusBanner({ kind: 'error', text: err instanceof Error ? err.message : 'Folder import failed' });
    } finally {
      setBusyMessage(null);
    }
  };

  const handleBrowse = async (path?: string) => {
    try {
      const data = await api.browseFolders(path);
      setBrowserDir(data);
      if (path) setFolderPath(data.current);
    } catch (err) {
      setStatusBanner({ kind: 'error', text: err instanceof Error ? err.message : 'Could not browse folder' });
    }
  };

  const handleLoadAppleAlbums = async () => {
    setBusyMessage('Checking Apple Photos library...');
    setAppleError(null);
    try {
      const res = await api.getApplePhotosAlbums();
      setAppleAlbums(res.albums);
      setAppleError(res.error);
    } catch (err) {
      setAppleError(err instanceof Error ? err.message : 'Failed to query Photos.app');
    } finally {
      setBusyMessage(null);
    }
  };

  const handleImportApplePhotos = async () => {
    setBusyMessage('Exporting from Apple Photos & analyzing...');
    setStatusBanner(null);
    try {
      const res = await api.importApplePhotos(tripId, selectedAlbum || null, appleLimit);
      setStatusBanner({
        kind: 'success',
        text: `Apple Photos sync complete: ${res.imported} imported, ${res.skipped_duplicates} duplicates skipped.`,
      });
      onDataImported();
      refreshMeta();
    } catch (err) {
      setStatusBanner({ kind: 'error', text: err instanceof Error ? err.message : 'Apple Photos import failed' });
    } finally {
      setBusyMessage(null);
    }
  };

  const handleScanUsb = async () => {
    setBusyMessage('Scanning USB for connected iPhone...');
    try {
      const res = await api.detectUsbDevices();
      setUsbInfo(res);
    } catch (err) {
      setUsbInfo({
        available: false,
        devices: [],
        message: err instanceof Error ? err.message : 'USB scan failed',
      });
    } finally {
      setBusyMessage(null);
    }
  };

  const handleUsbImport = async (deviceName?: string) => {
    setBusyMessage('Importing photos from USB iPhone...');
    setStatusBanner(null);
    try {
      const res = await api.importUsbIphone(tripId, deviceName, usbLimit);
      setStatusBanner({
        kind: 'success',
        text: `USB iPhone sync complete: ${res.imported} new photo(s), ${res.skipped_duplicates} duplicates skipped.`,
      });
      onDataImported();
      refreshMeta();
    } catch (err) {
      setStatusBanner({ kind: 'error', text: err instanceof Error ? err.message : 'USB import failed' });
    } finally {
      setBusyMessage(null);
    }
  };

  const handleSeedDemo = async () => {
    setBusyMessage('Generating sample travel bursts & analyzing quality...');
    setStatusBanner(null);
    try {
      const res = await api.seedDemoPhotos(tripId);
      setStatusBanner({
        kind: 'success',
        text: `Loaded ${res.imported} sample travel photos into "${activeTrip?.name ?? 'Album'}". Ready to review burst groups!`,
      });
      onDataImported();
      refreshMeta();
    } catch (err) {
      setStatusBanner({ kind: 'error', text: err instanceof Error ? err.message : 'Failed to load samples' });
    } finally {
      setBusyMessage(null);
    }
  };

  return (
    <div className="max-w-6xl mx-auto px-4 sm:px-6 py-6 space-y-6">
      {/* Header Banner */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 bg-slate-900/70 border border-slate-800 rounded-2xl p-5">
        <div>
          <h2 className="text-xl font-semibold text-white flex items-center gap-2">
            <Smartphone className="w-5 h-5 text-indigo-400" />
            iPhone Sync & Mac Photo Import
          </h2>
          <p className="text-sm text-slate-400 mt-1">
            Sync photos into <span className="text-slate-200 font-medium">{activeTrip?.name}</span> over Wi-Fi, USB cable, Apple Photos, or any Mac folder. Duplicates are automatically skipped.
          </p>
        </div>
        <div className="flex items-center gap-2.5 shrink-0">
          <button
            disabled={Boolean(busyMessage)}
            onClick={handleSeedDemo}
            className="px-3.5 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-slate-200 flex items-center gap-1.5 transition"
          >
            <Sparkles className="w-3.5 h-3.5 text-amber-400" />
            Load Sample Travel Bursts
          </button>
          {(activeTrip?.stats.total_photos ?? 0) > 0 && (
            <button
              onClick={onGoToCull}
              className="px-4 py-2 rounded-xl bg-indigo-500 hover:bg-indigo-400 text-xs font-semibold text-white flex items-center gap-1.5 shadow-lg shadow-indigo-500/20 transition"
            >
              Start Selecting Best Shots
              <ChevronRight className="w-4 h-4" />
            </button>
          )}
        </div>
      </div>

      {/* Busy / Status Banners */}
      {busyMessage && (
        <div className="flex items-center gap-3 px-4 py-3 rounded-xl bg-indigo-500/10 border border-indigo-500/30 text-indigo-200 text-sm">
          <Loader2 className="w-4 h-4 animate-spin shrink-0" />
          <span>{busyMessage}</span>
        </div>
      )}
      {statusBanner && (
        <div
          className={`flex items-center justify-between gap-3 px-4 py-3 rounded-xl border text-sm ${
            statusBanner.kind === 'success'
              ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-200'
              : 'bg-rose-500/10 border-rose-500/30 text-rose-200'
          }`}
        >
          <span>{statusBanner.text}</span>
          {statusBanner.kind === 'success' && (
            <button
              onClick={onGoToCull}
              className="shrink-0 px-3 py-1 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/30 text-emerald-200 text-xs font-semibold"
            >
              Review Now →
            </button>
          )}
        </div>
      )}

      {/* Row 1: iPhone Wi-Fi QR Sync + Drag & Drop */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        {/* Wi-Fi QR Card */}
        <div className="lg:col-span-7 bg-slate-900/80 border border-slate-800 rounded-2xl p-5 flex flex-col justify-between">
          <div className="flex flex-col sm:flex-row gap-5 items-start">
            <div className="shrink-0 bg-white p-2.5 rounded-2xl shadow-lg mx-auto sm:mx-0">
              {syncInfo?.qr_code_data_uri ? (
                <img
                  src={syncInfo.qr_code_data_uri}
                  alt="Scan on iPhone to sync photos"
                  className="w-36 h-36 rounded-lg"
                />
              ) : (
                <div className="w-36 h-36 flex items-center justify-center text-slate-400">
                  <QrCode className="w-10 h-10" />
                </div>
              )}
            </div>

            <div className="flex-1 min-w-0">
              <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-indigo-500/15 text-indigo-300 text-xs font-medium mb-2">
                <Smartphone className="w-3.5 h-3.5" />
                iPhone Wi-Fi Sync (No App Store Needed)
              </div>
              <h3 className="text-base font-semibold text-white">Scan with iPhone Camera</h3>
              <p className="text-xs text-slate-400 mt-1 leading-relaxed">
                Make sure your iPhone and Mac are on the same Wi-Fi network. Point your iPhone camera at this QR code to open the mobile sync page, pick photos from Camera Roll (HEIC/JPEG), and send them straight to your Mac.
              </p>

              {syncInfo && (
                <div className="mt-3 flex items-center gap-2">
                  <code className="flex-1 truncate text-xs bg-slate-950 border border-slate-800 rounded-lg px-2.5 py-1.5 text-slate-300">
                    {syncInfo.mobile_sync_url}
                  </code>
                  <button
                    onClick={() => handleCopy(syncInfo.mobile_sync_url)}
                    className="px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 flex items-center gap-1"
                  >
                    {copiedUrl ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                    {copiedUrl ? 'Copied' : 'Copy'}
                  </button>
                </div>
              )}

              <button
                onClick={() => setShowShortcutGuide((v) => !v)}
                className="mt-3 text-xs font-medium text-indigo-400 hover:text-indigo-300 flex items-center gap-1"
              >
                {showShortcutGuide ? 'Hide' : 'Show'} 1-Tap Apple Shortcuts Automation Setup
              </button>
            </div>
          </div>

          {showShortcutGuide && syncInfo && (
            <div className="mt-4 pt-4 border-t border-slate-800 space-y-2">
              <div className="text-xs font-semibold text-slate-200">iOS Shortcut Setup (1-Tap Background Sync)</div>
              <ol className="list-decimal list-inside space-y-1 text-xs text-slate-400">
                {syncInfo.shortcut_steps.map((step, i) => (
                  <li key={i} className="leading-relaxed">
                    {step}
                  </li>
                ))}
              </ol>
            </div>
          )}
        </div>

        {/* Drag & Drop Quick Upload */}
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setIsDragging(true);
          }}
          onDragLeave={() => setIsDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setIsDragging(false);
            handleLocalUpload(e.dataTransfer.files);
          }}
          className={`lg:col-span-5 rounded-2xl border-2 border-dashed p-6 flex flex-col items-center justify-center text-center transition ${
            isDragging
              ? 'border-indigo-400 bg-indigo-500/10'
              : 'border-slate-800 bg-slate-900/50 hover:border-slate-700'
          }`}
        >
          <input
            ref={fileInputRef}
            type="file"
            accept="image/*,.heic,.heif"
            multiple
            className="hidden"
            onChange={(e) => e.target.files && handleLocalUpload(e.target.files)}
          />
          <div className="w-12 h-12 rounded-2xl bg-slate-800 flex items-center justify-center mb-3">
            <CloudUpload className="w-6 h-6 text-indigo-400" />
          </div>
          <h3 className="text-sm font-semibold text-white">Drop Photos Here</h3>
          <p className="text-xs text-slate-400 mt-1 max-w-xs">
            Drag & drop HEIC, JPEG, PNG, or WebP files from Finder or AirDrop directly into this trip.
          </p>
          <button
            disabled={Boolean(busyMessage)}
            onClick={() => fileInputRef.current?.click()}
            className="mt-4 px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-medium text-white transition"
          >
            Choose Files from Mac
          </button>
        </div>
      </div>

      {/* Row 2: Mac Folder, Apple Photos, USB iPhone */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
        {/* Mac Folder Import */}
        <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-5 flex flex-col">
          <div className="flex items-center gap-2 text-white font-semibold text-sm mb-1">
            <FolderOpen className="w-4 h-4 text-amber-400" />
            Import Mac Folder
          </div>
          <p className="text-xs text-slate-400 mb-3">
            Non-destructively copy & analyze photos from any folder on your Mac (e.g., AirDrop or SD card).
          </p>

          <input
            type="text"
            value={folderPath}
            onChange={(e) => setFolderPath(e.target.value)}
            placeholder="~/Pictures/JapanTrip"
            className="w-full bg-slate-950 border border-slate-800 rounded-xl px-3 py-2 text-xs text-slate-200 focus:outline-none focus:border-indigo-500"
          />

          {browserDir && (
            <div className="mt-2.5 flex-1 max-h-32 overflow-y-auto space-y-1 pr-1">
              {browserDir.parent && (
                <button
                  onClick={() => handleBrowse(browserDir.parent!)}
                  className="w-full text-left px-2 py-1 rounded-lg hover:bg-slate-800 text-xs text-indigo-300"
                >
                  ← Up to parent folder
                </button>
              )}
              {browserDir.folders.slice(0, 12).map((d) => (
                <button
                  key={d.path}
                  onClick={() => {
                    setFolderPath(d.path);
                    handleBrowse(d.path);
                  }}
                  className="w-full text-left px-2 py-1 rounded-lg hover:bg-slate-800 text-xs text-slate-300 truncate flex items-center gap-1.5"
                >
                  <FolderOpen className="w-3.5 h-3.5 text-slate-500 shrink-0" />
                  <span className="truncate">{d.name}</span>
                </button>
              ))}
            </div>
          )}

          <label className="mt-3 flex items-center gap-2 text-xs text-slate-400">
            <input
              type="checkbox"
              checked={recursive}
              onChange={(e) => setRecursive(e.target.checked)}
              className="rounded border-slate-700 bg-slate-950 text-indigo-500"
            />
            Include subfolders
          </label>

          <button
            disabled={Boolean(busyMessage)}
            onClick={handleImportFolder}
            className="mt-3 w-full py-2 rounded-xl bg-amber-500/20 hover:bg-amber-500/30 border border-amber-500/30 text-amber-200 text-xs font-semibold transition"
          >
            Import Folder
          </button>
        </div>

        {/* Apple Photos Import */}
        <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-5 flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-1">
              <div className="flex items-center gap-2 text-white font-semibold text-sm">
                <Apple className="w-4 h-4 text-sky-400" />
                Apple Photos Library
              </div>
              <button
                onClick={handleLoadAppleAlbums}
                className="text-[11px] text-sky-400 hover:text-sky-300 flex items-center gap-1"
              >
                <RefreshCw className="w-3 h-3" />
                Load Albums
              </button>
            </div>
            <p className="text-xs text-slate-400 mb-3">
              Pull originals directly from macOS Photos.app (great if iCloud Photos already synced your iPhone).
            </p>

            {appleError && (
              <div className="mb-3 p-2.5 rounded-xl bg-rose-500/10 border border-rose-500/20 text-[11px] text-rose-300">
                {appleError}
              </div>
            )}

            <div className="space-y-2.5">
              <div>
                <label className="block text-[11px] text-slate-400 mb-1">Album (optional — blank for Recent)</label>
                {appleAlbums && appleAlbums.length > 0 ? (
                  <select
                    value={selectedAlbum}
                    onChange={(e) => setSelectedAlbum(e.target.value)}
                    className="w-full bg-slate-950 border border-slate-800 rounded-xl px-2.5 py-2 text-xs text-slate-200"
                  >
                    <option value="">Recent Library Photos</option>
                    {appleAlbums.map((a) => (
                      <option key={a.name} value={a.name}>
                        {a.name} ({a.count})
                      </option>
                    ))}
                  </select>
                ) : (
                  <input
                    type="text"
                    value={selectedAlbum}
                    onChange={(e) => setSelectedAlbum(e.target.value)}
                    placeholder="Leave blank for most recent photos"
                    className="w-full bg-slate-950 border border-slate-800 rounded-xl px-2.5 py-2 text-xs text-slate-200"
                  />
                )}
              </div>

              <div>
                <label className="block text-[11px] text-slate-400 mb-1">Max photos to pull: {appleLimit}</label>
                <input
                  type="range"
                  min={10}
                  max={250}
                  step={10}
                  value={appleLimit}
                  onChange={(e) => setAppleLimit(Number(e.target.value))}
                  className="w-full accent-sky-400"
                />
              </div>
            </div>
          </div>

          <button
            disabled={Boolean(busyMessage)}
            onClick={handleImportApplePhotos}
            className="mt-4 w-full py-2 rounded-xl bg-sky-500/20 hover:bg-sky-500/30 border border-sky-500/30 text-sky-200 text-xs font-semibold transition"
          >
            Import from Apple Photos
          </button>
        </div>

        {/* USB iPhone Import */}
        <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-5 flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-1">
              <div className="flex items-center gap-2 text-white font-semibold text-sm">
                <Usb className="w-4 h-4 text-emerald-400" />
                USB iPhone Import
              </div>
              <button
                disabled={Boolean(busyMessage)}
                onClick={handleScanUsb}
                className="text-[11px] text-emerald-400 hover:text-emerald-300 flex items-center gap-1"
              >
                <RefreshCw className="w-3 h-3" />
                Scan USB
              </button>
            </div>
            <p className="text-xs text-slate-400 mb-3">
              Plug in your iPhone via USB-C / Lightning, unlock it, and pull recent shots using native macOS ImageCaptureCore.
            </p>

            {usbInfo && (
              <div className="mb-3 p-2.5 rounded-xl bg-slate-950 border border-slate-800 text-xs space-y-1.5">
                <div className="text-slate-300">{usbInfo.message}</div>
                {usbInfo.devices.map((d) => (
                  <div key={d.uuid || d.name} className="flex items-center justify-between pt-1">
                    <span className="text-emerald-300 font-medium">{d.name}</span>
                    <button
                      onClick={() => handleUsbImport(d.name)}
                      className="px-2 py-0.5 rounded bg-emerald-500/20 text-emerald-200 text-[11px]"
                    >
                      Sync
                    </button>
                  </div>
                ))}
              </div>
            )}

            <div>
              <label className="block text-[11px] text-slate-400 mb-1">Recent photos limit: {usbLimit}</label>
              <input
                type="range"
                min={10}
                max={250}
                step={10}
                value={usbLimit}
                onChange={(e) => setUsbLimit(Number(e.target.value))}
                className="w-full accent-emerald-400"
              />
            </div>
          </div>

          <button
            disabled={Boolean(busyMessage)}
            onClick={() => handleUsbImport(usbInfo?.devices[0]?.name)}
            className="mt-4 w-full py-2 rounded-xl bg-emerald-500/20 hover:bg-emerald-500/30 border border-emerald-500/30 text-emerald-200 text-xs font-semibold transition"
          >
            Import from Plugged-in iPhone
          </button>
        </div>
      </div>

      {/* Recent Sync History */}
      {history.length > 0 && (
        <div className="bg-slate-900/60 border border-slate-800 rounded-2xl p-5">
          <div className="flex items-center gap-2 text-sm font-semibold text-white mb-3">
            <History className="w-4 h-4 text-slate-400" />
            Recent Sync Activity
          </div>
          <div className="divide-y divide-slate-800/80">
            {history.slice(0, 6).map((h) => (
              <div key={h.id} className="py-2.5 flex items-center justify-between text-xs">
                <div className="flex items-center gap-2.5 min-w-0">
                  <span className="px-2 py-0.5 rounded-md bg-slate-800 text-slate-300 uppercase text-[10px] font-semibold">
                    {h.source_type}
                  </span>
                  <span className="text-slate-200 font-medium truncate">{h.device_name || 'Sync'}</span>
                  <span className="text-slate-500 truncate hidden sm:inline">{h.details}</span>
                </div>
                <div className="flex items-center gap-3 shrink-0 text-slate-400">
                  <span className="text-emerald-400">+{h.imported_files} new</span>
                  {h.skipped_duplicates > 0 && (
                    <span className="text-amber-400">{h.skipped_duplicates} dup skipped</span>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
