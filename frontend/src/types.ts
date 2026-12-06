export interface TripStats {
  total_photos: number;
  keep_count: number;
  reject_count: number;
  archived_count: number;
  pending_count: number;
  reclaimable_bytes: number;
  archived_bytes: number;
  total_groups: number;
  burst_groups: number;
  reviewed_groups: number;
  reviewed_bursts: number;
}

export interface Trip {
  id: number;
  name: string;
  description: string;
  created_at: string;
  updated_at: string;
  last_organized_at?: string | null;
  stats: TripStats;
  paths?: {
    curated_dir: string;
    archive_dir: string;
  };
}

export interface PhotoMetrics {
  sharpness: number;
  exposure: number;
  faces: number;
  composition: number;
  color: number;
  laplacian_var?: number;
  face_count?: number;
  eyes_open_faces?: number;
  smiling_faces?: number;
  mean_brightness?: number;
  contrast?: number;
  clipped_shadows?: number;
  clipped_highlights?: number;
}

export interface PhotoItem {
  id: number;
  trip_id: number;
  original_filename: string;
  source_type: string;
  file_size: number;
  width: number;
  height: number;
  taken_at?: string | null;
  camera_model?: string | null;
  gps_lat?: number | null;
  gps_lon?: number | null;
  quality_score: number;
  status: 'pending' | 'keep' | 'reject' | 'archived';
  is_recommended: boolean;
  metrics: PhotoMetrics;
  thumb_url: string;
  preview_url: string;
  original_url: string;
}

export interface PhotoGroup {
  id: number;
  trip_id: number;
  label: string;
  group_type: 'burst' | 'single';
  recommended_photo_id: number | null;
  selected_photo_id: number | null;
  reviewed: boolean;
  avg_similarity: number;
  taken_start?: string | null;
  taken_end?: string | null;
  recommendation_reasons: string[];
  photos: PhotoItem[];
}

export type FeatureKey = 'sharpness' | 'exposure' | 'faces' | 'composition' | 'color';

export interface PreferenceProfile {
  preset_name: string;
  explicit_weights: Record<FeatureKey, number>;
  learned_weights: Record<FeatureKey, number>;
  effective_weights: Record<FeatureKey, number>;
  learning_rate: number;
  feedback_count: number;
  similarity_threshold: number;
  time_window_seconds: number;
  updated_at: string;
}

export interface PreferencePreset {
  name: string;
  description: string;
  weights: Record<FeatureKey, number>;
}

export interface SyncInfo {
  local_ip: string;
  port: number;
  lan_base_url: string;
  mobile_sync_url: string;
  shortcut_upload_url: string;
  sync_token: string;
  qr_code_data_uri: string;
  shortcut_steps: string[];
}

export interface SyncLogEntry {
  id: number;
  trip_id: number;
  source_type: string;
  device_name: string;
  total_files: number;
  imported_files: number;
  skipped_duplicates: number;
  failed_files: number;
  details: string;
  created_at: string;
}

export interface ArchivedPhoto {
  id: number;
  original_filename: string;
  file_size: number;
  width: number;
  height: number;
  taken_at?: string | null;
  quality_score: number;
  archived_path?: string | null;
  thumb_url: string;
  preview_url: string;
}
