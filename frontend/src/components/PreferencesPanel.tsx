import { useEffect, useState } from 'react';
import { Brain, RefreshCw, RotateCcw, Sliders, Sparkles } from 'lucide-react';
import { api } from '../api';
import type { FeatureKey, PreferencePreset, PreferenceProfile } from '../types';

interface Props {
  activeTripId: number;
  onPreferencesUpdated: () => void;
}

const FEATURE_ORDER: FeatureKey[] = ['sharpness', 'exposure', 'faces', 'composition', 'color'];

export function PreferencesPanel({ activeTripId, onPreferencesUpdated }: Props) {
  const [profile, setProfile] = useState<PreferenceProfile | null>(null);
  const [presets, setPresets] = useState<Record<string, PreferencePreset>>({});
  const [labels, setLabels] = useState<Record<FeatureKey, string>>({
    sharpness: 'Sharpness & focus',
    exposure: 'Exposure & dynamic range',
    faces: 'Faces, open eyes & smiles',
    composition: 'Composition & framing',
    color: 'Color & vibrancy',
  });
  const [saving, setSaving] = useState(false);
  const [regrouping, setRegrouping] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  const load = async () => {
    const data = await api.getPreferences();
    setProfile(data.profile);
    setPresets(data.presets);
    setLabels(data.feature_labels);
  };

  useEffect(() => {
    load();
  }, []);

  if (!profile) {
    return <div className="p-8 text-center text-slate-400 text-sm">Loading preferences...</div>;
  }

  const applyPreset = async (presetKey: string) => {
    setSaving(true);
    setMessage(null);
    try {
      const res = await api.updatePreferences({
        preset_name: presetKey,
        trip_id_to_rescore: activeTripId,
      });
      setProfile(res.profile);
      setMessage(`Applied "${presets[presetKey]?.name}" preset and re-ranked unreviewed bursts.`);
      onPreferencesUpdated();
    } finally {
      setSaving(false);
    }
  };

  const handleSliderChange = (key: FeatureKey, value: number) => {
    setProfile((prev) =>
      prev
        ? {
            ...prev,
            preset_name: 'custom',
            explicit_weights: { ...prev.explicit_weights, [key]: value },
          }
        : prev,
    );
  };

  const handleSaveWeights = async () => {
    if (!profile) return;
    setSaving(true);
    setMessage(null);
    try {
      const res = await api.updatePreferences({
        preset_name: profile.preset_name === 'custom' ? 'custom' : undefined,
        explicit_weights: profile.explicit_weights,
        similarity_threshold: profile.similarity_threshold,
        time_window_seconds: profile.time_window_seconds,
        trip_id_to_rescore: activeTripId,
      });
      setProfile(res.profile);
      setMessage('Saved preference weights and updated best-shot recommendations.');
      onPreferencesUpdated();
    } finally {
      setSaving(false);
    }
  };

  const handleRegroup = async () => {
    setRegrouping(true);
    setMessage(null);
    try {
      await api.regroupTrip(activeTripId, profile.similarity_threshold, profile.time_window_seconds);
      setMessage('Re-clustered similar shots using your updated grouping sensitivity.');
      onPreferencesUpdated();
    } finally {
      setRegrouping(false);
    }
  };

  const handleResetLearned = async () => {
    setSaving(true);
    try {
      const res = await api.resetLearnedPreferences();
      setProfile(res.profile);
      setMessage('Reset adaptive learned weights to zero.');
      onPreferencesUpdated();
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="max-w-5xl mx-auto px-4 sm:px-6 py-6 space-y-6">
      <div className="bg-slate-900/80 border border-slate-800 rounded-2xl p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-semibold text-white flex items-center gap-2">
            <Sliders className="w-5 h-5 text-indigo-400" />
            Selection Preferences & Adaptive Learning
          </h2>
          <p className="text-sm text-slate-400 mt-1">
            Tell FramePick what makes a photo “best” to you. Every time you override a pick during review, your learned profile automatically adapts.
          </p>
        </div>
        <div className="shrink-0 flex items-center gap-2 px-3.5 py-2 rounded-xl bg-indigo-500/10 border border-indigo-500/25">
          <Brain className="w-4 h-4 text-indigo-400" />
          <div className="text-xs">
            <span className="font-semibold text-white">{profile.feedback_count}</span>{' '}
            <span className="text-indigo-200">learned comparisons</span>
          </div>
        </div>
      </div>

      {message && (
        <div className="px-4 py-3 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-emerald-200 text-sm">
          {message}
        </div>
      )}

      {/* Presets */}
      <div>
        <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400 mb-3">Quick Style Presets</h3>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
          {Object.entries(presets).map(([key, preset]) => {
            const active = profile.preset_name === key;
            return (
              <button
                key={key}
                disabled={saving}
                onClick={() => applyPreset(key)}
                className={`text-left p-3.5 rounded-2xl border transition ${
                  active
                    ? 'bg-indigo-500/15 border-indigo-400 shadow-lg shadow-indigo-500/10'
                    : 'bg-slate-900/70 border-slate-800 hover:border-slate-700'
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className="text-sm font-semibold text-white">{preset.name}</span>
                  {active && <Sparkles className="w-3.5 h-3.5 text-indigo-400" />}
                </div>
                <p className="text-[11px] text-slate-400 mt-1.5 leading-relaxed">{preset.description}</p>
              </button>
            );
          })}
        </div>
      </div>

      {/* Sliders + Learned Deltas */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <div className="lg:col-span-7 bg-slate-900/80 border border-slate-800 rounded-2xl p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-white">Quality Factor Weights</h3>
            <button
              disabled={saving}
              onClick={handleSaveWeights}
              className="px-3.5 py-1.5 rounded-xl bg-indigo-500 hover:bg-indigo-400 text-xs font-semibold text-white transition"
            >
              {saving ? 'Applying...' : 'Save & Re-rank Bursts'}
            </button>
          </div>

          <div className="space-y-4">
            {FEATURE_ORDER.map((key) => {
              const explicitVal = profile.explicit_weights[key] ?? 0.2;
              const learnedDelta = profile.learned_weights[key] ?? 0;
              const effectiveVal = profile.effective_weights[key] ?? explicitVal;

              return (
                <div key={key} className="space-y-1.5">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-medium text-slate-200">{labels[key]}</span>
                    <div className="flex items-center gap-2">
                      <span className="text-slate-400">Base {Math.round(explicitVal * 100)}%</span>
                      {Math.abs(learnedDelta) >= 0.005 && (
                        <span
                          className={`px-1.5 py-0.5 rounded text-[10px] font-semibold ${
                            learnedDelta > 0
                              ? 'bg-emerald-500/15 text-emerald-300'
                              : 'bg-amber-500/15 text-amber-300'
                          }`}
                        >
                          {learnedDelta > 0 ? '+' : ''}
                          {Math.round(learnedDelta * 100)}% learned
                        </span>
                      )}
                      <span className="text-indigo-300 font-semibold w-12 text-right">
                        {Math.round(effectiveVal * 100)}%
                      </span>
                    </div>
                  </div>
                  <input
                    type="range"
                    min={0.02}
                    max={0.7}
                    step={0.02}
                    value={explicitVal}
                    onChange={(e) => handleSliderChange(key, Number(e.target.value))}
                    className="w-full accent-indigo-400"
                  />
                </div>
              );
            })}
          </div>

          <div className="pt-3 border-t border-slate-800 flex items-center justify-between">
            <span className="text-xs text-slate-400">
              Learned adjustments accumulate automatically when you choose winners in duplicate groups.
            </span>
            <button
              disabled={saving || profile.feedback_count === 0}
              onClick={handleResetLearned}
              className="shrink-0 ml-3 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 disabled:opacity-40 text-xs text-slate-300 flex items-center gap-1"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              Reset Learned
            </button>
          </div>
        </div>

        {/* Duplicate Grouping Sensitivity */}
        <div className="lg:col-span-5 bg-slate-900/80 border border-slate-800 rounded-2xl p-5 flex flex-col justify-between">
          <div className="space-y-4">
            <div>
              <h3 className="text-sm font-semibold text-white">Same-Frame Grouping Sensitivity</h3>
              <p className="text-xs text-slate-400 mt-1">
                Controls how aggressively photos taken at the same spot or burst are clustered together.
              </p>
            </div>

            <div className="space-y-1.5">
              <div className="flex justify-between text-xs">
                <span className="text-slate-300">Visual Similarity Threshold</span>
                <span className="text-indigo-300 font-semibold">{Math.round(profile.similarity_threshold * 100)}%</span>
              </div>
              <input
                type="range"
                min={0.62}
                max={0.92}
                step={0.02}
                value={profile.similarity_threshold}
                onChange={(e) =>
                  setProfile((prev) => (prev ? { ...prev, similarity_threshold: Number(e.target.value) } : prev))
                }
                className="w-full accent-indigo-400"
              />
              <div className="flex justify-between text-[10px] text-slate-500">
                <span>Looser (groups wider angles)</span>
                <span>Stricter (near-identical frames)</span>
              </div>
            </div>

            <div className="space-y-1.5">
              <div className="flex justify-between text-xs">
                <span className="text-slate-300">Burst Time Window</span>
                <span className="text-indigo-300 font-semibold">{profile.time_window_seconds}s</span>
              </div>
              <input
                type="range"
                min={10}
                max={300}
                step={5}
                value={profile.time_window_seconds}
                onChange={(e) =>
                  setProfile((prev) => (prev ? { ...prev, time_window_seconds: Number(e.target.value) } : prev))
                }
                className="w-full accent-indigo-400"
              />
              <p className="text-[11px] text-slate-500">
                Very similar photos of the exact same landmark still group even outside this window.
              </p>
            </div>
          </div>

          <button
            disabled={regrouping}
            onClick={handleRegroup}
            className="mt-5 w-full py-2.5 rounded-xl bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-semibold text-white flex items-center justify-center gap-1.5 transition"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${regrouping ? 'animate-spin' : ''}`} />
            {regrouping ? 'Re-clustering Photos...' : 'Re-group Current Album'}
          </button>
        </div>
      </div>
    </div>
  );
}
