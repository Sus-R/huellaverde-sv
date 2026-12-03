// Mapas con Leaflet + teselas de OpenStreetMap (API externa consumida desde el navegador)
window.HV = window.HV || {};
HV.esc = function (s) { var d = document.createElement("div"); d.textContent = s == null ? "" : String(s); return d.innerHTML; };
HV.tiles = function (map) {
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 18,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
  }).addTo(map);
};
HV.pointsMap = function (id, points) {
  var el = document.getElementById(id);
  if (!el || typeof L === "undefined") return;
  var map = L.map(id, { scrollWheelZoom: false }).setView([13.72, -89.2], 8);
  HV.tiles(map);
  var bounds = [];
  (points || []).forEach(function (p) {
    var icon = L.divIcon({ html: '<div style="font-size:26px;line-height:26px">' + p.icon + "</div>", className: "", iconSize: [26, 26], iconAnchor: [13, 13] });
    L.marker([p.lat, p.lng], { icon: icon }).addTo(map)
      .bindPopup("<strong>" + HV.esc(p.title) + "</strong><br>" + HV.esc(p.date) + "<br>" + HV.esc(p.place) + '<br><a href="' + encodeURI(p.url) + '">Ver actividad →</a>');
    bounds.push([p.lat, p.lng]);
  });
  if (bounds.length > 1) map.fitBounds(bounds, { padding: [30, 30], maxZoom: 11 });
  else if (bounds.length === 1) map.setView(bounds[0], 13);
  return map;
};
// Selector de ubicación para el formulario de actividad
HV.pickerMap = function (id, latInput, lngInput) {
  var latEl = document.getElementById(latInput), lngEl = document.getElementById(lngInput);
  var lat = parseFloat(latEl.value) || 13.69, lng = parseFloat(lngEl.value) || -89.22;
  var map = L.map(id).setView([lat, lng], latEl.value ? 13 : 9);
  HV.tiles(map);
  var marker = L.marker([lat, lng], { draggable: true }).addTo(map);
  function set(ll) {
    marker.setLatLng(ll);
    latEl.value = ll.lat.toFixed(6);
    lngEl.value = ll.lng.toFixed(6);
  }
  map.on("click", function (e) { set(e.latlng); });
  marker.on("dragend", function () { set(marker.getLatLng()); });
  return { map: map, set: function (la, ln, z) { set(L.latLng(la, ln)); map.setView([la, ln], z || 14); } };
};
