'use client';
import { Sparkles, SquareDashed, X, Loader2, ShieldCheck, ShieldAlert, Timer, Layers } from 'lucide-react';

export const RISK_COLORS = {
    LOW: '#10b981',
    MEDIUM: '#f59e0b',
    HIGH: '#f97316',
    CRITICAL: '#f43f5e',
};

function approxAreaKm2(bounds) {
    if (!bounds) return 0;
    const s = bounds.getSouth(), n = bounds.getNorth(), w = bounds.getWest(), e = bounds.getEast();
    const midLat = ((s + n) / 2) * Math.PI / 180;
    return Math.abs((n - s) * 111.32 * (e - w) * 111.32 * Math.cos(midLat));
}

export default function AreaAnalysisPanel({ theme = 'dark', isDrawMode, onToggleDraw, selectedBounds, onClear, onAnalyze, isAnalyzing, analysis, error }) {
    const isDark = theme === 'dark';
    const panel = isDark ? 'bg-[#0a0a0a]/90 border-neutral-800 text-neutral-100' : 'bg-white/95 border-neutral-200 text-neutral-900';
    const muted = isDark ? 'text-neutral-400' : 'text-neutral-500';
    const card = isDark ? 'bg-neutral-900/80 border-neutral-800' : 'bg-neutral-50 border-neutral-200';
    const area = approxAreaKm2(selectedBounds);
    const tooLarge = area > 2500;
    const priorityZones = analysis
        ? analysis.priority_zone_ids.map((id) => analysis.zones.find((z) => z.id === id)).filter(Boolean)
        : [];
    const isFallback = analysis?.status === 'fallback';

    return (<div className={`absolute top-3 left-3 z-[1000] w-[320px] rounded-lg border shadow-xl backdrop-blur ${panel}`}>
      <div className={`flex items-center justify-between px-3 py-2 border-b ${isDark ? 'border-neutral-800' : 'border-neutral-200'}`}>
        <div className="flex items-center gap-2 text-[11px] font-mono font-bold tracking-widest uppercase">
          <Sparkles className="w-3.5 h-3.5 text-emerald-500"/> AI Area Analysis
        </div>
        {(selectedBounds || analysis || error) && (<button onClick={onClear} title="Clear" className={`p-1 rounded ${isDark ? 'hover:bg-neutral-800' : 'hover:bg-neutral-100'}`}>
            <X className="w-3.5 h-3.5"/>
          </button>)}
      </div>

      <div className="p-3 flex flex-col gap-2.5">
        <div className="flex gap-2">
          <button onClick={onToggleDraw} className={`flex-1 flex items-center justify-center gap-1.5 text-xs font-medium px-3 py-2 rounded transition-colors ${isDrawMode
            ? 'bg-emerald-500 text-black'
            : isDark ? 'bg-neutral-800 hover:bg-neutral-700' : 'bg-neutral-100 hover:bg-neutral-200'}`}>
            <SquareDashed className="w-3.5 h-3.5"/>
            {isDrawMode ? 'Drag on the map…' : selectedBounds ? 'Redraw area' : 'Draw area'}
          </button>
          <button onClick={onAnalyze} disabled={!selectedBounds || isAnalyzing || tooLarge} className="flex-1 flex items-center justify-center gap-1.5 text-xs font-semibold px-3 py-2 rounded bg-emerald-600 text-white hover:bg-emerald-500 disabled:opacity-40 disabled:cursor-not-allowed transition-colors">
            {isAnalyzing ? <Loader2 className="w-3.5 h-3.5 animate-spin"/> : <Sparkles className="w-3.5 h-3.5"/>}
            {isAnalyzing ? 'Analyzing…' : 'Analyze'}
          </button>
        </div>

        {selectedBounds && (<div className={`text-[11px] font-mono ${tooLarge ? 'text-rose-500' : muted}`}>
            Area ≈ {area.toFixed(1)} km²{tooLarge ? ' — limit is 2,500 km², draw a smaller area' : ''}
          </div>)}
        {!selectedBounds && !analysis && !error && (<p className={`text-xs leading-relaxed ${muted}`}>
            Draw a rectangle to get a risk summary for that area, based on the hazard zones, soil and UXO density stored in MinaR.
          </p>)}

        {error && (<div className="text-xs rounded border border-rose-500/40 bg-rose-500/10 text-rose-500 px-3 py-2">{error}</div>)}

        {analysis && (<div className={`rounded border ${card} p-3 flex flex-col gap-2`}>
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-mono font-bold px-2 py-0.5 rounded" style={{ background: `${RISK_COLORS[analysis.risk_level]}22`, color: RISK_COLORS[analysis.risk_level] }}>
                {analysis.risk_level} RISK
              </span>
              <span title={isFallback ? `AI output not used: ${analysis.validation_errors.join('; ')}` : 'Passed format and content checks'} className={`flex items-center gap-1 text-[10px] font-mono ${isFallback ? 'text-amber-500' : 'text-emerald-500'}`}>
                {isFallback ? <ShieldAlert className="w-3 h-3"/> : <ShieldCheck className="w-3 h-3"/>}
                {isFallback ? 'Rule-based fallback' : `${analysis.model} · validated`}
              </span>
            </div>
            <p className="text-xs leading-relaxed">{analysis.summary}</p>
            {priorityZones.length > 0 && (<div>
                <div className={`text-[10px] font-mono uppercase tracking-wider mb-1 ${muted}`}>Survey first</div>
                <ol className="text-xs flex flex-col gap-0.5">
                  {priorityZones.map((z, i) => (<li key={z.id} className="flex items-center gap-1.5">
                      <span className="w-1.5 h-1.5 rounded-full shrink-0" style={{ background: RISK_COLORS[z.risk_level] }}/>
                      <span className="font-mono text-[10px] opacity-60">{i + 1}.</span> {z.name}
                    </li>))}
                </ol>
              </div>)}
            <div className={`flex items-center gap-3 pt-1 text-[10px] font-mono ${muted}`}>
              <span className="flex items-center gap-1"><Layers className="w-3 h-3"/>{analysis.zones_found} zones</span>
              <span className="flex items-center gap-1"><Timer className="w-3 h-3"/>{(analysis.latency_ms / 1000).toFixed(1)} s</span>
              {analysis.analysis_id && <span>#{analysis.analysis_id}</span>}
            </div>
          </div>)}
      </div>
    </div>);
}
