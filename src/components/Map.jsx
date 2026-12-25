'use client';
import { useEffect, useState } from 'react';
import { MapContainer, WMSTileLayer, TileLayer, LayerGroup, Rectangle, Popup, LayersControl, Polyline, Polygon, useMapEvents, GeoJSON, useMap } from 'react-leaflet';
import L from 'leaflet';
import RegionInfoPanel from './RegionInfoPanel';
import AreaAnalysisPanel, { RISK_COLORS } from './AreaAnalysisPanel';

function RegionStyleUpdater({ selectedRegion }) {
    const map = useMap();
    useEffect(() => {
        const updateLayer = (layer) => {
            if (layer.eachLayer) {
                layer.eachLayer(updateLayer);
            }
            
            if (layer.feature && layer.feature.properties && layer.setStyle) {
                const feature = layer.feature;
                const isDisputed = feature?.properties?.name === 'Zangazur Collidor';
                const isSelected = selectedRegion?.properties?.name === feature.properties.name;
                const isSomethingSelected = !!selectedRegion;
                
                let color = feature?.properties?.color || '#3388ff';
                let opacity = 0.8;
                let fillOpacity = feature?.properties?.fillOpacity !== undefined ? feature.properties.fillOpacity : 0.2;
                let weight = 2;
                
                if (isSomethingSelected) {
                    if (isSelected) {
                        weight = 4;
                        opacity = 1;
                        fillOpacity = 0.4;
                        if (layer.bringToFront) layer.bringToFront();
                    } else {
                        color = 'transparent';
                        opacity = 0;
                        fillOpacity = 0;
                    }
                }
                
                layer.setStyle({
                    color,
                    weight,
                    opacity,
                    stroke: !isSomethingSelected || isSelected,
                    fill: !isSomethingSelected || isSelected,
                    fillColor: isDisputed ? 'url(#disputed-stripes)' : color,
                    fillOpacity: isDisputed ? (isSomethingSelected && !isSelected ? 0 : 1.0) : fillOpacity,
                    className: 'region-feature-transition'
                });

                // Hide the tooltips (region labels) of unselected regions
                const tooltip = layer.getTooltip();
                if (tooltip && tooltip._container) {
                    tooltip._container.style.transition = ''; // Let Leaflet handle its own transitions
                    tooltip._container.style.opacity = (isSomethingSelected && !isSelected) ? '0' : '1';
                }
            }
        };
        
        map.eachLayer(updateLayer);
    }, [selectedRegion, map]);
    return null;
}
import { hazardCoordinates, contactLineCoords, dangerZoneCoords, moderateZoneCoords, strategicRoads, cleanedZonesCoords, karabakhRegionsGeoJSON } from '@/lib/mock-data';
const customIcon = new L.Icon({
    iconUrl: 'https://unpkg.com/leaflet@1.9.4/dist/images/marker-icon.png',
    iconRetinaUrl: 'https://unpkg.com/leaflet@1.9.4/dist/images/marker-icon-2x.png',
    shadowUrl: 'https://unpkg.com/leaflet@1.9.4/dist/images/marker-shadow.png',
    iconSize: [25, 41],
    iconAnchor: [12, 41],
    popupAnchor: [1, -34],
    shadowSize: [41, 41]
});
const invisibleIcon = new L.Icon({
    iconUrl: 'data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciPjwvc3ZnPg==',
    iconSize: [1, 1],
    iconAnchor: [0, 0]
});
export default function Map() {
    const [mounted, setMounted] = useState(false);
    const [selectedRegion, setSelectedRegion] = useState(null);
    const [panelTheme, setPanelTheme] = useState('dark');
    const [selectedDate, setSelectedDate] = useState(() => {
        const today = new Date();
        return today.toISOString().split('T')[0]; // YYYY-MM-DD
    });
    const [isAnalyzing, setIsAnalyzing] = useState(false);
    const [analysis, setAnalysis] = useState(null);
    const [analysisError, setAnalysisError] = useState(null);
    const [geoData, setGeoData] = useState(null);
    const [isDrawMode, setIsDrawMode] = useState(false);
    const [selectedBounds, setSelectedBounds] = useState(null);
    const [detectedAnomalies] = useState(hazardCoordinates);
    useEffect(() => {
        setMounted(true);

    }, []);
    if (!mounted)
        return null;
    const handleDeepAnalysis = async () => {
        if (!selectedBounds)
            return;
        setIsAnalyzing(true);
        setAnalysisError(null);
        try {
            const res = await fetch('/api/analyze', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    bbox: {
                        west: selectedBounds.getWest(),
                        south: selectedBounds.getSouth(),
                        east: selectedBounds.getEast(),
                        north: selectedBounds.getNorth(),
                    },
                }),
            });
            const data = await res.json().catch(() => ({}));
            if (!res.ok) {
                setAnalysis(null);
                setAnalysisError(data.error || `Analysis failed (HTTP ${res.status}).`);
                return;
            }
            setAnalysis(data);
        }
        catch (e) {
            console.error(e);
            setAnalysisError('Could not reach the analysis service.');
        }
        finally {
            setIsAnalyzing(false);
            setIsDrawMode(false);
        }
    };
    const clearAnalysis = () => {
        setSelectedBounds(null);
        setAnalysis(null);
        setAnalysisError(null);
        setIsDrawMode(false);
    };
    // Custom component to handle drawing
    function AreaSelector() {
        const [startPos, setStartPos] = useState(null);
        const [currentPos, setCurrentPos] = useState(null);
        const map = useMapEvents({
            mousedown(e) {
                if (!isDrawMode)
                    return;
                setStartPos(e.latlng);
                setCurrentPos(e.latlng);
                map.dragging.disable();
            },
            mousemove(e) {
                if (isDrawMode && startPos) {
                    setCurrentPos(e.latlng);
                }
            },
            mouseup(e) {
                if (isDrawMode && startPos) {
                    setCurrentPos(e.latlng);
                    map.dragging.enable();
                    const bounds = L.latLngBounds(startPos, e.latlng);
                    setSelectedBounds(bounds);
                    setAnalysis(null);
                    setAnalysisError(null);
                    setIsDrawMode(false);
                    setStartPos(null);
                    setCurrentPos(null);
                }
            }
        });
        if (isDrawMode && startPos && currentPos) {
            return <Rectangle bounds={L.latLngBounds(startPos, currentPos)} pathOptions={{ color: '#10b981', weight: 2, fillOpacity: 0.2, dashArray: '5,5' }}/>;
        }
        if (selectedBounds) {
            return <Rectangle bounds={selectedBounds} pathOptions={{ color: '#10b981', weight: 2, fillOpacity: 0.1 }}/>;
        }
        return null;
    }
    // Center on the Eastern Karabakh contact line (Fuzuli to Aghdam)
    const center = [39.80, 47.00];
    // Helper for TileLayer.WMS to re-render when date changes by passing time parameter
    return (<div className="w-full h-full relative group">
      <svg style={{ height: 0, width: 0, position: 'absolute' }}>
        <defs>
          <pattern id="disputed-stripes" patternUnits="userSpaceOnUse" width="16" height="16" patternTransform="rotate(45)">
            <rect width="16" height="16" fill="#ef4444" fillOpacity="0.25"/>
            <line x1="0" y1="0" x2="0" y2="16" stroke="#ffffff" strokeWidth="4" opacity="0.4"/>
          </pattern>
        </defs>
      </svg>
      <MapContainer center={[39.5, 46.5]} zoom={9} minZoom={9} maxBounds={[[38.8, 44.5], [40.8, 48.0]]} maxBoundsViscosity={1.0} style={{ height: '100%', width: '100%' }} className={`z-0 bg-[#0a0a0a] ${isDrawMode ? 'cursor-crosshair' : ''}`} zoomControl={false}>
        <RegionStyleUpdater selectedRegion={selectedRegion} />
        <AreaSelector />
        {analysis && analysis.zones.length > 0 && (<GeoJSON key={`analysis-${analysis.analysis_id ?? analysis.summary}`} data={{
                type: 'FeatureCollection',
                features: analysis.zones.filter((z) => z.geometry).map((z) => ({ type: 'Feature', geometry: z.geometry, properties: z })),
            }} style={(feature) => {
                const z = feature.properties;
                const isPriority = analysis.priority_zone_ids.includes(z.id);
                const color = z.status === 'cleared' ? RISK_COLORS.LOW : RISK_COLORS[z.risk_level];
                return { color, weight: isPriority ? 3 : 1.5, fillColor: color, fillOpacity: isPriority ? 0.35 : 0.15, dashArray: isPriority ? undefined : '4,4' };
            }} onEachFeature={(feature, layer) => {
                const z = feature.properties;
                layer.bindTooltip(`${z.name} · ${z.risk_level} · ${z.status}`, { sticky: true });
            }}/>)}
        <LayersControl position="topright">
          {geoData && (<LayersControl.Overlay checked name="International Borders">
              <GeoJSON data={geoData} interactive={false} style={() => ({
                color: '#a855f7', // Purple/Violet borders for clear visibility
                weight: 2,
                fillOpacity: 0,
                dashArray: '4, 4'
            })}/>
            </LayersControl.Overlay>)}

          <LayersControl.Overlay checked name="Labels & Cities (CartoDB)">
            <TileLayer url="https://{s}.basemaps.cartocdn.com/dark_only_labels/{z}/{x}/{y}{r}.png?key=cb1_2dx8_1_694863e9a838499a2d52223b" 
    // @ts-ignore
    subdomains={['a', 'b', 'c', 'd']} transparent={true} attribution="&copy; OpenStreetMap contributors &copy; CARTO" noWrap={true}/>
          </LayersControl.Overlay>
          <LayersControl.Overlay checked name="Strategic Roads & Transit Corridors">
            <LayerGroup>
              {strategicRoads.map((road, idx) => (<Polyline key={`road-${idx}`} positions={road.coords} pathOptions={{
                color: road.type === 'transit' ? '#f59e0b' : '#3b82f6',
                weight: 4,
                dashArray: road.type === 'transit' ? '6,6' : undefined,
                opacity: 0.9
            }}>
                  <Popup>
                    <div className="font-mono text-xs">
                      <div className="font-bold text-slate-800">{road.name}</div>
                      <div className="text-slate-500 uppercase">{road.type} Route</div>
                    </div>
                  </Popup>
                </Polyline>))}
            </LayerGroup>
          </LayersControl.Overlay>
          
          <LayersControl.BaseLayer checked name="Dark Road Map (CartoDB)">
            <LayerGroup>
              <TileLayer url="https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png?key=cb1_2dx8_1_694863e9a838499a2d52223b" attribution="&copy; CARTO" noWrap={true}
    // @ts-ignore
    subdomains={['a', 'b', 'c', 'd']}/>
              <GeoJSON data={karabakhRegionsGeoJSON} style={(feature) => {
            const isDisputed = feature?.properties?.name === 'Zangazur Collidor';
            return {
                color: feature?.properties?.color || '#3388ff',
                weight: 2,
                opacity: 0.8,
                fillColor: isDisputed ? 'url(#disputed-stripes)' : (feature?.properties?.color || '#3388ff'),
                fillOpacity: isDisputed ? 1.0 : (feature?.properties?.fillOpacity !== undefined ? feature.properties.fillOpacity : 0.2)
            };
        }} onEachFeature={(feature, layer) => {
            if (feature.properties && feature.properties.name) {
                if (layer.getCenter) {
                const originalGetCenter = layer.getCenter.bind(layer);
                layer.getCenter = function() {
                    const center = originalGetCenter();
                    if (feature.properties.name === 'Kalbajar') {
                        return L.latLng(40.050, 46.100);
                    }
                    if (feature.properties.name === 'Agdere') {
                        return L.latLng(40.180, 46.600);
                    }
                    if (feature.properties.name === 'Aghdam') {
                        return L.latLng(40.043, 46.950);
                    }
                    return center;
                };
            }
            layer.bindTooltip(feature.properties.name, {
                permanent: true,
                direction: 'center',
                className: 'region-label-tooltip'
            });
            }
        }}/>
            </LayerGroup>
          </LayersControl.BaseLayer>

          <LayersControl.BaseLayer name="Dark Road Map (CartoDB) - Custom">
            <LayerGroup>
              <TileLayer url="https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png?key=cb1_2dx8_1_694863e9a838499a2d52223b" attribution="&copy; CARTO" noWrap={true}
    // @ts-ignore
    subdomains={['a', 'b', 'c', 'd']}/>
              <GeoJSON data={karabakhRegionsGeoJSON} style={(feature) => {
            const isDisputed = feature?.properties?.name === 'Zangazur Collidor';
            return {
                color: feature?.properties?.color || '#3388ff',
                weight: 2,
                opacity: 0.8,
                fillColor: isDisputed ? 'url(#disputed-stripes)' : (feature?.properties?.color || '#3388ff'),
                fillOpacity: isDisputed ? 1.0 : (feature?.properties?.fillOpacity !== undefined ? feature.properties.fillOpacity : 0.2)
            };
        }} onEachFeature={(feature, layer) => {
            layer.on({
                click: (e) => {
                    setPanelTheme('dark');
                    setSelectedRegion(feature);
                    const map = e.target._map;
                    // Fly to bounds and offset slightly to the left to make room for the right panel
                    map.flyToBounds(e.target.getBounds(), { paddingBottomRight: [400, 0], duration: 1.2 });
                }
            });
            if (feature.properties && feature.properties.name) {
                if (layer.getCenter) {
                const originalGetCenter = layer.getCenter.bind(layer);
                layer.getCenter = function() {
                    const center = originalGetCenter();
                    if (feature.properties.name === 'Kalbajar') {
                        return L.latLng(40.050, 46.100);
                    }
                    if (feature.properties.name === 'Agdere') {
                        return L.latLng(40.180, 46.600);
                    }
                    if (feature.properties.name === 'Aghdam') {
                        return L.latLng(40.043, 46.950);
                    }
                    return center;
                };
            }
            layer.bindTooltip(feature.properties.name, {
                permanent: true,
                direction: 'center',
                className: 'region-label-tooltip'
            });
            }
        }}/>
            </LayerGroup>
          </LayersControl.BaseLayer>

          <LayersControl.BaseLayer name="Standard Road Map (OSM)">
            <LayerGroup>
              <TileLayer url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" attribution="&copy; OpenStreetMap contributors" noWrap={true}/>
              <GeoJSON data={karabakhRegionsGeoJSON} style={(feature) => {
            const isDisputed = feature?.properties?.name === 'Zangazur Collidor';
            return {
                color: feature?.properties?.color || '#3388ff',
                weight: 2,
                opacity: 0.8,
                fillColor: isDisputed ? 'url(#disputed-stripes)' : (feature?.properties?.color || '#3388ff'),
                fillOpacity: isDisputed ? 1.0 : (feature?.properties?.fillOpacity !== undefined ? feature.properties.fillOpacity : 0.2)
            };
        }} onEachFeature={(feature, layer) => {
            layer.on({
                click: (e) => {
                    setPanelTheme('light');
                    setSelectedRegion(feature);
                    const map = e.target._map;
                    // Fly to bounds and offset slightly to the left to make room for the right panel
                    map.flyToBounds(e.target.getBounds(), { paddingBottomRight: [400, 0], duration: 1.2 });
                }
            });
            if (feature.properties && feature.properties.name) {
                if (layer.getCenter) {
                const originalGetCenter = layer.getCenter.bind(layer);
                layer.getCenter = function() {
                    const center = originalGetCenter();
                    if (feature.properties.name === 'Kalbajar') {
                        return L.latLng(40.050, 46.100);
                    }
                    if (feature.properties.name === 'Agdere') {
                        return L.latLng(40.180, 46.600);
                    }
                    if (feature.properties.name === 'Aghdam') {
                        return L.latLng(40.043, 46.950);
                    }
                    return center;
                };
            }
            layer.bindTooltip(feature.properties.name, {
                permanent: true,
                direction: 'center',
                className: 'region-label-tooltip'
            });
            }
        }}/>
            </LayerGroup>
          </LayersControl.BaseLayer>

          <LayersControl.BaseLayer name="Topography (Terrain & Mountains)">
            <TileLayer url="https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png" attribution="Map data: &copy; OpenStreetMap contributors, SRTM | Map style: &copy; OpenTopoMap (CC-BY-SA)" maxZoom={17} noWrap={true}/>
          </LayersControl.BaseLayer>
          <LayersControl.BaseLayer name="True Color (Sentinel-2)">
            <WMSTileLayer url="/api/process" layers="TRUE_COLOR" format="image/png" transparent={true} attribution="Copernicus Data Space Ecosystem" maxNativeZoom={14} maxZoom={18} noWrap={true}
    // @ts-ignore
    time={selectedDate}/>
          </LayersControl.BaseLayer>

          <LayersControl.BaseLayer name="False Color (B8, B4, B3)">
            <WMSTileLayer url="/api/process" layers="FALSE_COLOR" format="image/png" transparent={true} attribution="Copernicus Data Space Ecosystem" maxNativeZoom={14} maxZoom={18} noWrap={true}
    // @ts-ignore
    time={selectedDate}/>
          </LayersControl.BaseLayer>

          <LayersControl.BaseLayer name="Highlight Optimized Natural Color">
            <WMSTileLayer url="/api/process" layers="HONC" format="image/png" transparent={true} attribution="Copernicus Data Space Ecosystem" maxNativeZoom={14} maxZoom={18} noWrap={true}
    // @ts-ignore
    time={selectedDate}/>
          </LayersControl.BaseLayer>

          <LayersControl.BaseLayer name="Wildfires">
            <WMSTileLayer url="/api/process" layers="WILDFIRE" format="image/png" transparent={true} attribution="Copernicus Data Space Ecosystem" maxNativeZoom={14} maxZoom={18} noWrap={true}
    // @ts-ignore
    time={selectedDate}/>
          </LayersControl.BaseLayer>

          <LayersControl.BaseLayer name="NDVI (Vegetation)">
            <WMSTileLayer url="/api/process" layers="NDVI" format="image/png" transparent={true} attribution="Copernicus Data Space Ecosystem" maxNativeZoom={14} maxZoom={18} noWrap={true}
    // @ts-ignore
    time={selectedDate}/>
          </LayersControl.BaseLayer>

          <LayersControl.BaseLayer name="False Color (Urban)">
            <WMSTileLayer url="/api/process" layers="URBAN" format="image/png" transparent={true} attribution="Copernicus Data Space Ecosystem" maxNativeZoom={14} maxZoom={18} noWrap={true}
    // @ts-ignore
    time={selectedDate}/>
          </LayersControl.BaseLayer>

          <LayersControl.BaseLayer name="Moisture Index (NDMI)">
            <WMSTileLayer url="/api/process" layers="MOISTURE" format="image/png" transparent={true} attribution="Copernicus Data Space Ecosystem" maxNativeZoom={14} maxZoom={18} noWrap={true}
    // @ts-ignore
    time={selectedDate}/>
          </LayersControl.BaseLayer>

          <LayersControl.BaseLayer name="SWIR">
            <WMSTileLayer url="/api/process" layers="SWIR" format="image/png" transparent={true} attribution="Copernicus Data Space Ecosystem" maxNativeZoom={14} maxZoom={18} noWrap={true}
    // @ts-ignore
    time={selectedDate}/>
          </LayersControl.BaseLayer>

          <LayersControl.BaseLayer name="NDWI (Water)">
            <WMSTileLayer url="/api/process" layers="NDWI" format="image/png" transparent={true} attribution="Copernicus Data Space Ecosystem" maxNativeZoom={14} maxZoom={18} noWrap={true}
    // @ts-ignore
    time={selectedDate}/>
          </LayersControl.BaseLayer>

          <LayersControl.BaseLayer name="NDSI (Snow)">
            <WMSTileLayer url="/api/process" layers="NDSI" format="image/png" transparent={true} attribution="Copernicus Data Space Ecosystem" maxNativeZoom={14} maxZoom={18} noWrap={true}
    // @ts-ignore
    time={selectedDate}/>
          </LayersControl.BaseLayer>

          <LayersControl.Overlay checked name="U-Net Susceptibility Heatmap">
            <>
              {detectedAnomalies.map((hazard) => (<Rectangle key={hazard.id} bounds={[
                [hazard.lat - 0.015, hazard.lng - 0.02],
                [hazard.lat + 0.015, hazard.lng + 0.02]
            ]} pathOptions={{
                color: hazard.prob > 0.9 ? '#f43f5e' : '#0ea5e9', // Rose for high probability, Cyan for lower (radar style)
                weight: 2,
                dashArray: hazard.prob > 0.9 ? '5, 5' : '',
                fillColor: hazard.prob > 0.9 ? '#f43f5e' : '#0ea5e9',
                fillOpacity: 0.15
            }}>
                  <Popup className="bg-slate-950 text-slate-200 border-0 rounded-none shadow-lg shadow-cyan-900/50">
                    <div className="font-mono p-2 min-w-[220px] bg-slate-950 border border-cyan-500/50">
                      <div className="text-cyan-400 font-bold tracking-widest border-b border-cyan-500/30 pb-2 mb-2 flex items-center justify-between">
                        <span>SAR ANOMALY</span>
                        <span className="animate-pulse bg-cyan-500/20 px-1.5 py-0.5 rounded text-[9px]">L-BAND</span>
                      </div>
                      <div className="text-xs text-slate-300 flex justify-between py-1"><span>SIG CLASS:</span> <span className="text-slate-100">{hazard.type.toUpperCase()}</span></div>
                      <div className="text-xs text-slate-300 flex justify-between py-1"><span>CONFIDENCE:</span> <span className={hazard.prob > 0.9 ? 'text-rose-400' : 'text-cyan-400'}>{(hazard.prob * 100).toFixed(1)}%</span></div>
                      <div className="text-[10px] mt-3 pt-2 border-t border-slate-800 text-slate-500 flex justify-between">
                        <span>LAT: {hazard.lat.toFixed(4)}</span>
                        <span>LNG: {hazard.lng.toFixed(4)}</span>
                      </div>
                    </div>
                  </Popup>
                </Rectangle>))}
            </>
          </LayersControl.Overlay>
          <LayersControl.Overlay checked name="Danger Zones (Deep Risk)">
            <>
              <Polygon positions={dangerZoneCoords} pathOptions={{ color: '#ef4444', fillColor: '#ef4444', fillOpacity: 0.1, weight: 1 }}/>
              <Polygon positions={moderateZoneCoords} pathOptions={{ color: '#f59e0b', fillColor: '#f59e0b', fillOpacity: 0.05, weight: 1 }}/>
            </>
          </LayersControl.Overlay>

          <LayersControl.Overlay checked name="Historical Line of Contact (1994-2020)">
            <Polyline positions={contactLineCoords} pathOptions={{ color: '#ef4444', weight: 4, dashArray: '10, 10' }}>
              <Popup className="bg-slate-900 text-slate-200 border-red-500">
                <div className="font-mono text-xs">
                  <div className="font-bold text-red-500 mb-1">HISTORICAL LINE OF CONTACT</div>
                  <div>Length: Approx 200km</div>
                  <div className="text-slate-400 mt-1">Former de facto separation line between Armenian and Azerbaijani forces.</div>
                </div>
              </Popup>
            </Polyline>
          </LayersControl.Overlay>
          <LayersControl.Overlay checked name="Cleaned Zones / Safe Areas">
            <LayerGroup>
              {cleanedZonesCoords.map((zone, idx) => (<Polygon key={`cz-${idx}`} positions={zone.coords} pathOptions={{ color: '#00ff88', fillColor: '#00ff88', fillOpacity: 0.15, weight: 2 }}>
                  <Popup className="bg-[#050505] text-slate-200 border-emerald-500">
                    <div className="font-mono text-xs p-1">
                      <div className="font-bold text-emerald-500 mb-1">CLEARED ZONE</div>
                      <div className="text-slate-300">{zone.name}</div>
                      <div className="text-slate-500 mt-1">Status: Certified Safe</div>
                    </div>
                  </Popup>
                </Polygon>))}
            </LayerGroup>
          </LayersControl.Overlay>

        </LayersControl>
      </MapContainer>
      <AreaAnalysisPanel theme={panelTheme} isDrawMode={isDrawMode} onToggleDraw={() => setIsDrawMode((v) => !v)} selectedBounds={selectedBounds} onClear={clearAnalysis} onAnalyze={handleDeepAnalysis} isAnalyzing={isAnalyzing} analysis={analysis} error={analysisError}/>
      <RegionInfoPanel region={selectedRegion} theme={panelTheme} onClose={() => {
        setSelectedRegion(null);
        // We could also reset map bounds here, but leaving it as is works smoothly
      }} />
    </div>);
}
