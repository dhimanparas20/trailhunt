/**
 * MapLocationPicker: search a place (Nominatim) and drop a pin on an
 * interactive map (Leaflet + OSM tiles — free, no API key). The chosen
 * point is stored as "lat,lng" in Trek.map_location.
 */

import { useEffect, useRef, useState } from "react";
import L from "leaflet";
import { CrosshairSimple, MapPin, SpinnerGap, X } from "@phosphor-icons/react";

import "leaflet/dist/leaflet.css";

export function MapLocationPicker({
  value,
  onChange,
}: {
  value: string;
  onChange: (next: string) => void;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<L.Map | null>(null);
  const markerRef = useRef<L.Marker | null>(null);
  const [search, setSearch] = useState("");
  const [results, setResults] = useState<{ name: string; lat: string; lng: string }[]>([]);
  const [searching, setSearching] = useState(false);

  const initial = value ? value.split(",").map(Number) : [23.5204, 78.6352]; // ~India centre
  const parsed: [number, number] = [Number.isFinite(initial[0]) ? initial[0] : 23.5204, Number.isFinite(initial[1]) ? initial[1] : 78.6352];

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    // Fix default marker icon path (leaflet's bundler quirk).
    delete (L.Icon.Default.prototype as { _getIconUrl?: unknown })._getIconUrl;
    L.Icon.Default.mergeOptions({
      iconRetinaUrl:
        "https://unpkg.com/leaflet@1.9.4/dist/images/marker-icon-2x.png",
      iconUrl: "https://unpkg.com/leaflet@1.9.4/dist/images/marker-icon.png",
      shadowUrl: "https://unpkg.com/leaflet@1.9.4/dist/images/marker-shadow.png",
    });
    const map = L.map(containerRef.current, {
      center: parsed,
      zoom: value ? 13 : 5,
      scrollWheelZoom: false, // don't hijack page scroll
    });
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).addTo(map);
    map.on("click", (event: L.LeafletMouseEvent) => {
      onChange(`${event.latlng.lat.toFixed(6)},${event.latlng.lng.toFixed(6)}`);
    });
    if (value) {
      markerRef.current = L.marker(parsed, { draggable: true }).addTo(map);
      markerRef.current.on("dragend", () => {
        const pos = markerRef.current?.getLatLng();
        if (pos) onChange(`${pos.lat.toFixed(6)},${pos.lng.toFixed(6)}`);
      });
    }
    mapRef.current = map;
    return () => {
      map.remove();
      mapRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Pin follows external value changes (e.g. from a search result pick).
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    if (!value) {
      markerRef.current?.remove();
      markerRef.current = null;
      return;
    }
    const [lat, lng] = value.split(",").map(Number);
    const pos: L.LatLngExpression = [lat, lng];
    if (!markerRef.current) {
      markerRef.current = L.marker(pos, { draggable: true }).addTo(map);
      markerRef.current.on("dragend", () => {
        const p = markerRef.current?.getLatLng();
        if (p) onChange(`${p.lat.toFixed(6)},${p.lng.toFixed(6)}`);
      });
    } else {
      markerRef.current.setLatLng(pos);
    }
    map.setView(pos, Math.max(map.getZoom(), 12));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value]);

  const doSearch = async () => {
    const query = search.trim();
    if (!query) return;
    setSearching(true);
    try {
      const response = await fetch(
        `https://nominatim.openstreetmap.org/search?format=json&limit=6&q=${encodeURIComponent(query)}`,
        { headers: { Accept: "application/json" } },
      );
      const data: { display_name: string; lat: string; lon: string }[] = await response.json();
      setResults(
        data.map((row) => ({
          name: row.display_name,
          lat: Number(row.lat).toFixed(6),
          lng: Number(row.lon).toFixed(6),
        })),
      );
    } catch {
      setResults([]);
    } finally {
      setSearching(false);
    }
  };

  return (
    <div className="flex flex-col gap-3">
      <span className="block text-[12.5px] font-semibold text-ink-2">Destination pin (optional)</span>
      <p className="-mt-1 text-xs text-muted">
        Search for the place, or click the map to drop the pin. Shows on the trip page as a{" "}
        <em>View on map</em> link.
      </p>

      <div className="flex gap-2">
        <div className="relative flex-1">
          <input
            type="text"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                event.preventDefault();
                void doSearch();
              }
            }}
            placeholder="Kedarkantha base, Sankri, Rishikesh…"
            className="w-full rounded-xl border border-transparent bg-glass-3/40 neu-inset px-4 py-2.5 text-sm text-ink placeholder:text-muted focus:border-accent/40 focus:outline-none focus:ring-3 focus:ring-accent/20"
          />
        </div>
        <button
          type="button"
          onClick={() => void doSearch()}
          className="press neu-raised flex min-h-11 items-center gap-2 rounded-2xl border border-line bg-glass-2 px-4 text-sm font-semibold text-ink hover:bg-glass-3"
        >
          {searching ? <SpinnerGap size={16} className="animate-spin" /> : <CrosshairSimple size={16} />}
          Search
        </button>
      </div>

      {results.length > 0 ? (
        <ul className="flex max-h-40 flex-col gap-1 overflow-y-auto rounded-2xl border border-line bg-glass-2 p-1.5">
          {results.map((row) => (
            <li key={`${row.lat},${row.lng}`}>
              <button
                type="button"
                onClick={() => onChange(`${row.lat},${row.lng}`)}
                className="press flex w-full items-start gap-2 rounded-lg px-2.5 py-2 text-left text-sm text-ink-2 hover:bg-glass-3 hover:text-ink"
              >
                <MapPin size={14} className="mt-0.5 shrink-0 text-accent" />
                <span className="line-clamp-2">{row.name}</span>
              </button>
            </li>
          ))}
        </ul>
      ) : null}

      <div
        ref={containerRef}
        className="neu-raised h-56 w-full overflow-hidden rounded-2xl border border-line sm:h-64"
        aria-label="Map — click to drop the destination pin"
      />

      <div className="flex items-center justify-between gap-3">
        <span className="text-xs text-muted">
          {value ? (
            <span className="inline-flex items-center gap-1.5 font-semibold text-ink-2">
              <MapPin size={12} className="text-accent" /> {value}
            </span>
          ) : (
            "No pin set — optional."
          )}
        </span>
        {value ? (
          <button
            type="button"
            onClick={() => {
              onChange("");
              setResults([]);
            }}
            className="press flex items-center gap-1.5 rounded-full border border-line bg-glass-2 px-3 py-1.5 text-xs font-semibold text-ink-2 hover:text-danger"
          >
            <X size={12} /> Clear pin
          </button>
        ) : null}
      </div>
    </div>
  );
}