import { useEffect, useRef, useState } from "react";
import L from "leaflet";
import { Polyline, useMap } from "react-leaflet";

// Freehand geofence drawing: press, trace the outline, release.
export function FreehandDraw({ active, onDone }) {
  const map = useMap();
  const [path, setPath] = useState([]);
  const done = useRef(onDone);
  done.current = onDone;

  useEffect(() => {
    if (!active) return undefined;
    const el = map.getContainer();
    let lls = null;
    let lastPt = null;
    const down = (e) => {
      if (e.button > 0 || e.target.closest(".leaflet-control")) return;
      e.preventDefault();
      lastPt = map.mouseEventToContainerPoint(e);
      lls = [map.containerPointToLatLng(lastPt)];
      setPath([]);
    };
    const move = (e) => {
      if (!lls) return;
      const p = map.mouseEventToContainerPoint(e);
      if (p.distanceTo(lastPt) < 3) return;
      lastPt = p;
      lls.push(map.containerPointToLatLng(p));
      setPath([...lls]);
    };
    const up = () => {
      if (!lls) return;
      const px = lls.map((ll) => map.latLngToContainerPoint(ll));
      const simple = L.LineUtil.simplify(px, 3).slice(0, 400).map((q) => {
        const ll = map.containerPointToLatLng(q);
        return [ll.lat, ll.lng];
      });
      lls = null;
      setPath([]);
      done.current(simple.length >= 3 ? simple : null);
    };
    map.dragging.disable();
    map.doubleClickZoom.disable();
    el.style.cursor = "crosshair";
    el.style.touchAction = "none";
    el.addEventListener("pointerdown", down);
    el.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", up);
    return () => {
      el.removeEventListener("pointerdown", down);
      el.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", up);
      map.dragging.enable();
      map.doubleClickZoom.enable();
      el.style.cursor = "";
      el.style.touchAction = "";
      setPath([]);
    };
  }, [active, map]);

  if (path.length < 2) return null;
  return (
    <Polyline positions={path} interactive={false}
      pathOptions={{ color: "#22D3EE", weight: 2, dashArray: "4 4" }} />
  );
}
