"""Write a self-contained Leaflet map of company sites and buyers.

Usage:  python3 make_map.py [out/]      -> out/map.html (open it in a browser; needs internet for tiles)
Reads out/sites.csv and out/buyers.csv from build_csvs.py. Rows without coordinates are skipped.
"""
import csv, json, os, sys

d = sys.argv[1] if len(sys.argv) > 1 else "out"


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def load(name, fields):
    kept, skipped = [], 0
    with open(os.path.join(d, name), newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            lat, lon = num(r.get("lat")), num(r.get("lon"))
            if lat is None or lon is None:
                skipped += 1
                continue
            kept.append([round(lat, 5), round(lon, 5)] + [r.get(k) or "" for k in fields])
    return kept, skipped


sites, s_skip = load("sites.csv", ["site_id", "company_id", "name", "commune", "contracts", "total"])
buyers, b_skip = load("buyers.csv", ["buyer_siret", "name", "commune", "category"])
for s in sites:  # numbers as numbers, smaller JSON
    s[6] = int(float(s[6] or 0)); s[7] = round(float(s[7] or 0))

HTML = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Public procurement: company sites and buyers</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" integrity="sha384-sHL9NAb7lN7rfvG5lfHpm643Xkcjzp4jFvuavGOndn6pjVqS6ny56CAt3nsEVT4H" crossorigin="anonymous">
<link rel="stylesheet" href="https://unpkg.com/leaflet.markercluster@1.5.3/dist/MarkerCluster.css" integrity="sha384-pmjIAcz2bAn0xukfxADbZIb3t8oRT9Sv0rvO+BR5Csr6Dhqq+nZs59P0pPKQJkEV" crossorigin="anonymous">
<link rel="stylesheet" href="https://unpkg.com/leaflet.markercluster@1.5.3/dist/MarkerCluster.Default.css" integrity="sha384-wgw+aLYNQ7dlhK47ZPK7FRACiq7ROZwgFNg0m04avm4CaXS+Z9Y7nMu8yNjBKYC+" crossorigin="anonymous">
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js" integrity="sha384-cxOPjt7s7Iz04uaHJceBmS+qpjv2JkIHNVcuOrM+YHwZOmJGBXI00mdUXEq65HTH" crossorigin="anonymous"></script>
<script src="https://unpkg.com/leaflet.markercluster@1.5.3/dist/leaflet.markercluster.js" integrity="sha384-eXVCORTRlv4FUUgS/xmOyr66XBVraen8ATNLMESp92FKXLAMiKkerixTiBvXriZr" crossorigin="anonymous"></script>
<style>
  html, body, #map { height: 100%; margin: 0; font-family: system-ui, sans-serif; }
  #panel { position: absolute; top: 10px; left: 55px; z-index: 1000; background: #fff; padding: 8px 10px;
           border-radius: 6px; box-shadow: 0 1px 4px rgba(0,0,0,.3); font-size: 13px; max-width: 360px; }
  #panel input { width: 240px; padding: 4px 6px; font-size: 13px; }
  #info { margin-top: 4px; color: #444; }
  .legend span { display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin: 0 4px 0 8px; }
</style></head><body>
<div id="map"></div>
<div id="panel">
  <input id="q" placeholder="Company name or SIREN, then Enter">
  <div id="info">__NSITES__ sites, __NBUYERS__ buyers mapped (__SKIP_S__ sites, __SKIP_B__ buyers without coordinates)</div>
  <div class="legend"><span style="background:#2563eb"></span>company site<span style="background:#ea580c"></span>buyer<span style="background:#dc2626"></span>match</div>
</div>
<script>
const SITES = __SITES__;   // [lat, lon, site_id, company_id, name, commune, contracts, total]
const BUYERS = __BUYERS__; // [lat, lon, siret, name, commune, category]
const fmt = n => new Intl.NumberFormat('fr-FR', {maximumFractionDigits: 0}).format(n) + ' €';
const esc = s => String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const radius = t => Math.max(3, Math.min(30, Math.sqrt(t) / 150));

// Base maps that need no API key. OSM tiles refuse pages opened from file:// (no Referer): serve over http.
const ign = L.tileLayer('https://data.geopf.fr/wmts?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0' +
  '&LAYER=GEOGRAPHICALGRIDSYSTEMS.PLANIGNV2&STYLE=normal&TILEMATRIXSET=PM&FORMAT=image/png' +
  '&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}', {maxZoom: 19, attribution: 'IGN-F/Géoplateforme'});
const osm = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',
  {maxZoom: 19, attribution: '&copy; OpenStreetMap contributors'});
const map = L.map('map', {preferCanvas: true, layers: [ign], worldCopyJump: true}).setView([43.7, 2.4], 7);

function sitePopup(s) {
  return `<b>${esc(s[4])}</b><br>${esc(s[5])}<br>SIREN ${esc(s[3])} · site ${esc(s[2])}` +
         `<br>${s[6]} contracts · ${fmt(s[7])}`;
}
const siteLayer = L.markerClusterGroup({chunkedLoading: true, disableClusteringAtZoom: 13});
siteLayer.addLayers(SITES.map(s => L.circleMarker([s[0], s[1]],
  {radius: radius(s[7]), color: '#1d4ed8', weight: 1, fillColor: '#2563eb', fillOpacity: .5})
  .bindPopup(sitePopup(s))));

const buyerLayer = L.markerClusterGroup({chunkedLoading: true, disableClusteringAtZoom: 13});
buyerLayer.addLayers(BUYERS.map(b => L.circleMarker([b[0], b[1]],
  {radius: 5, color: '#c2410c', weight: 1, fillColor: '#ea580c', fillOpacity: .6})
  .bindPopup(`<b>${esc(b[3])}</b><br>${esc(b[4])}<br>${esc(b[5])}<br>SIRET ${esc(b[2])}`)));

const matchLayer = L.layerGroup();
map.addLayer(siteLayer);
L.control.layers({'Plan IGN': ign, 'OpenStreetMap': osm},
  {'Company sites': siteLayer, 'Buyers': buyerLayer, 'Search matches': matchLayer},
  {collapsed: false}).addTo(map);

document.getElementById('q').addEventListener('keydown', e => {
  if (e.key !== 'Enter') return;
  const q = e.target.value.trim().toLowerCase();
  matchLayer.clearLayers();
  if (!q) { document.getElementById('info').textContent = 'Cleared.'; return; }
  const hits = SITES.filter(s => s[3].toLowerCase() === q || s[4].toLowerCase().includes(q));
  hits.forEach(s => L.circleMarker([s[0], s[1]],
    {radius: radius(s[7]) + 3, color: '#991b1b', weight: 2, fillColor: '#dc2626', fillOpacity: .8})
    .bindPopup(sitePopup(s)).addTo(matchLayer));
  map.addLayer(matchLayer);
  const companies = new Set(hits.map(s => s[3])).size;
  document.getElementById('info').textContent =
    `${hits.length} sites of ${companies} companies match "${e.target.value.trim()}"` + (hits.length > 2000 ? ' (be more specific)' : '');
  if (hits.length) map.fitBounds(L.latLngBounds(hits.map(s => [s[0], s[1]])).pad(0.2), {maxZoom: 12});
});
</script></body></html>
"""

def js(data):
    """JSON safe to embed in a <script> block (names come from public data)."""
    return (json.dumps(data, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e")
            .replace("&", "\\u0026").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


out = (HTML.replace("__SITES__", js(sites))
           .replace("__BUYERS__", js(buyers))
           .replace("__NSITES__", str(len(sites))).replace("__NBUYERS__", str(len(buyers)))
           .replace("__SKIP_S__", str(s_skip)).replace("__SKIP_B__", str(b_skip)))
path = os.path.join(d, "map.html")
with open(path, "w", encoding="utf-8") as f:
    f.write(out)
print(f"sites: {len(sites)} mapped, {s_skip} skipped (no coordinates)")
print(f"buyers: {len(buyers)} mapped, {b_skip} skipped (no coordinates)")
print("wrote", path)
print(f"Tip: python3 -m http.server --bind 127.0.0.1 -d {d} 8000  then open http://localhost:8000/map.html")
