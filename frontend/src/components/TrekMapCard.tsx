/**
 * TrekMapCard: read-only Leaflet mini-map of a trip's pinned location
 * ("lat,lng" from Trek.map_location) with an "Open in Google Maps" link.
 * Shown to guests and participants on the trip preview page.
 */

import { useEffect, useRef } from "react";
import L from "leaflet";
import { ArrowSquareOut, MapPin } from "@phosphor-icons/react";

import "leaflet/dist/leaflet.css";

export function TrekMapCard({ location, label }: { location: string; label?: string }) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<L.Map | null>(null);

  const parts = location.split(",").map(Number);
  const center: [number, number] = [Number.isFinite(parts[0]) ? parts[0] : 23.5204, Number.isFinite(parts[1]) ? parts[1] : 78.6352];

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    delete (L.Icon.Default.prototype as { _getIconUrl?: unknown })._getIconUrl;
    L.Icon.Default.mergeOptions({
      iconRetinaUrl: "https://unpkg.com/leaflet@1.9.4/dist/images/marker-icon-2x.png",
      iconUrl: "https://unpkg.com/leaflet@1.9.4/dist/images/marker-icon.png",
      shadowUrl: "https://unpkg.com/leaflet@1.9.4/dist/images/marker-shadow.png",
    });
    const map = L.map(containerRef.current, {
      center,
      zoom: 11,
      scrollWheelZoom: false, // don't hijack page scroll
      attributionControl: false,
    });
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).addTo(map);
    L.marker(center).addTo(map);
    mapRef.current = map;
    return () => {
      map.remove();
      mapRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div className="overflow-hidden rounded-2xl border border-line">
      <div ref={containerRef} className="h-44 w-full bg-glass-2" role="img" aria-label={`Map showing ${label ?? "the trip location"}`} />
      <div className="flex items-center justify-between gap-2 border-t border-line bg-glass-2 px-4 py-2.5">
        <p className="flex min-w-0 items-center gap-1.5 text-sm font-semibold text-ink">
          <MapPin size={15} className="shrink-0 text-accent" />
          <span className="truncate">{label ?? "Pinned location"}</span>
        </p>
        <a
          href={`https://www.google.com/maps?q=${location}`}
          target="_blank"
          rel="noopener noreferrer"
          className="press flex shrink-0 items-center gap-1.5 text-[13px] font-semibold text-accent hover:underline"
        >
          Google Maps <ArrowSquareOut size={13} />
        </a>
      </div>
    </div>
  );
}
