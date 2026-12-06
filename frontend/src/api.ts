import type {
  ArchivedPhoto,
  FeatureKey,
  PhotoGroup,
  PreferencePreset,
  PreferenceProfile,
  SyncInfo,
  SyncLogEntry,
  Trip,
} from './types';

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const err = await res.json();
      detail = err.detail || err.message || detail;
    } catch {
      // ignore json parse error
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  // Trips
  listTrips: () => request<Trip[]>('/api/trips'),
  createTrip: (name: string, description = '') =>
    request<Trip>('/api/trips', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, description }),
    }),
  getTrip: (tripId: number) => request<Trip>(`/api/trips/${tripId}`),
  regroupTrip: (tripId: number, similarity_threshold?: number, time_window_seconds?: number) =>
    request<{ trip_id: number; grouping: Record<string, number> }>(`/api/trips/${tripId}/regroup`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ similarity_threshold, time_window_seconds, preserve_reviewed: true }),
    }),
  finalizeTrip: (tripId: number, custom_curated_dir?: string) =>
    request<{
      trip_id: number;
      trip_name: string;
      kept_exported: number;
      archived_moved: number;
      saved_bytes: number;
      curated_dir: string;
      archive_dir: string;
    }>(`/api/trips/${tripId}/finalize`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ custom_curated_dir: custom_curated_dir || null }),
    }),
  listArchived: (tripId: number) => request<ArchivedPhoto[]>(`/api/trips/${tripId}/archived`),
  restoreArchived: (tripId: number, photoIds?: number[]) =>
    request<{ trip_id: number; restored: number }>(`/api/trips/${tripId}/restore`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ photo_ids: photoIds ?? null }),
    }),
  emptyArchive: (tripId: number) =>
    request<{ trip_id: number; deleted: number; freed_bytes: number }>(`/api/trips/${tripId}/archived`, {
      method: 'DELETE',
    }),
  openFolder: (path: string) =>
    request<{ opened: boolean }>(`/api/trips/open-folder?path=${encodeURIComponent(path)}`, {
      method: 'POST',
    }),

  // Groups
  listGroups: (tripId: number, filterBy = 'all') =>
    request<{
      trip_id: number;
      count: number;
      groups: PhotoGroup[];
      preference_profile: PreferenceProfile;
    }>(`/api/groups/trip/${tripId}?filter_by=${encodeURIComponent(filterBy)}`),

  selectBest: (groupId: number, photoId: number, learn = true) =>
    request<{
      group: PhotoGroup;
      learned_applied: boolean;
      preference_profile: PreferenceProfile;
    }>(`/api/groups/${groupId}/select-best`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ photo_id: photoId, learn }),
    }),

  togglePhotoStatus: (groupId: number, photoId: number, status: 'keep' | 'reject') =>
    request<{ group: PhotoGroup }>(`/api/groups/${groupId}/photos/${photoId}/status`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ status }),
    }),

  acceptAllRecommended: (tripId: number) =>
    request<{ trip_id: number; accepted_groups: number }>(`/api/groups/trip/${tripId}/accept-recommended`, {
      method: 'POST',
    }),

  // Sync
  getSyncInfo: (tripId: number) => request<SyncInfo>(`/api/sync/info?trip_id=${tripId}`),
  getSyncHistory: (tripId?: number) =>
    request<SyncLogEntry[]>(tripId ? `/api/sync/history?trip_id=${tripId}` : '/api/sync/history'),

  checkHashes: (tripId: number, hashes: string[]) =>
    request<{ existing: string[] }>('/api/sync/check-hashes', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ trip_id: tripId, hashes }),
    }),

  uploadPhotos: async (
    files: File[],
    tripId: number,
    options?: { deviceName?: string; sourceType?: string; token?: string; autoGroup?: boolean },
  ) => {
    const form = new FormData();
    form.append('trip_id', String(tripId));
    form.append('device_name', options?.deviceName || 'Mac Browser');
    form.append('source_type', options?.sourceType || 'wifi');
    form.append('auto_group', String(options?.autoGroup ?? true));
    if (options?.token) form.append('token', options.token);
    for (const f of files) {
      form.append('files', f, f.name);
    }
    return request<{
      trip_id: number;
      total_received: number;
      imported: number;
      skipped_duplicates: number;
      failed: number;
    }>('/api/sync/upload', { method: 'POST', body: form });
  },

  browseFolders: (path?: string) =>
    request<{ current: string; parent: string | null; folders: { name: string; path: string }[] }>(
      path ? `/api/sync/browse-folders?path=${encodeURIComponent(path)}` : '/api/sync/browse-folders',
    ),

  importFolder: (tripId: number, folderPath: string, recursive = true) =>
    request<{
      source: string;
      total_found: number;
      imported: number;
      skipped_duplicates: number;
      failed: number;
    }>('/api/sync/import-folder', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ trip_id: tripId, folder_path: folderPath, recursive }),
    }),

  getApplePhotosAlbums: () =>
    request<{ available: boolean; albums: { name: string; count: number }[]; error: string | null }>(
      '/api/sync/apple-photos/albums',
    ),

  importApplePhotos: (tripId: number, albumName: string | null, limit = 80) =>
    request<{
      source: string;
      total_found: number;
      imported: number;
      skipped_duplicates: number;
      failed: number;
    }>('/api/sync/apple-photos/import', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ trip_id: tripId, album_name: albumName, limit }),
    }),

  detectUsbDevices: () =>
    request<{ available: boolean; devices: { name: string; uuid: string; transport: string }[]; message: string }>(
      '/api/sync/usb/devices',
    ),

  importUsbIphone: (tripId: number, deviceName?: string, limit = 80) =>
    request<{
      source: string;
      total_found: number;
      imported: number;
      skipped_duplicates: number;
      failed: number;
    }>('/api/sync/usb/import', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ trip_id: tripId, device_name: deviceName || null, limit }),
    }),

  seedDemoPhotos: (tripId: number) =>
    request<{ trip_id: number; imported: number; skipped_duplicates: number }>(
      `/api/sync/seed-demo?trip_id=${tripId}`,
      { method: 'POST' },
    ),

  // Preferences
  getPreferences: () =>
    request<{
      profile: PreferenceProfile;
      presets: Record<string, PreferencePreset>;
      feature_labels: Record<FeatureKey, string>;
      recent_feedback: Array<{
        id: number;
        chosen_photo_id: number;
        rejected_photo_id: number;
        feature_diff: Record<FeatureKey, number>;
        created_at: string;
      }>;
    }>('/api/preferences'),

  updatePreferences: (payload: {
    preset_name?: string;
    explicit_weights?: Partial<Record<FeatureKey, number>>;
    similarity_threshold?: number;
    time_window_seconds?: number;
    trip_id_to_rescore?: number;
  }) =>
    request<{ profile: PreferenceProfile }>('/api/preferences', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  resetLearnedPreferences: () =>
    request<{ profile: PreferenceProfile; reset: boolean }>('/api/preferences/reset-learned', {
      method: 'POST',
    }),
};

export function formatBytes(bytes: number): string {
  if (!bytes || bytes <= 0) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB'];
  let idx = 0;
  let val = bytes;
  while (val >= 1024 && idx < units.length - 1) {
    val /= 1024;
    idx++;
  }
  return `${val.toFixed(idx === 0 ? 0 : 1)} ${units[idx]}`;
}

export async function sha256File(file: File): Promise<string | null> {
  if (!globalThis.crypto?.subtle) return null;
  try {
    const buf = await file.arrayBuffer();
    const digest = await crypto.subtle.digest('SHA-256', buf);
    return Array.from(new Uint8Array(digest))
      .map((b) => b.toString(16).padStart(2, '0'))
      .join('');
  } catch {
    return null;
  }
}
