/**
 * Hospital Resource Finder — Leaflet + OpenStreetMap Integration
 * Renders stored hospital coordinates, accessible popups, emergency markers,
 * and card-to-marker focus interactions.
 */
(function () {
    "use strict";

    function readJsonScript(id, fallback) {
        const el = document.getElementById(id);
        if (!el) return fallback;
        try {
            return JSON.parse(el.textContent);
        } catch (_e) {
            return fallback;
        }
    }

    function escapeHtml(text) {
        const div = document.createElement("div");
        div.textContent = text == null ? "" : String(text);
        return div.innerHTML;
    }

    function createHospitalIcon(isEmergency) {
        const bg = isEmergency ? "#D92D20" : "#1D63DC";
        const html =
            '<span class="hrf-map-pin" style="background:' + bg + ';">' +
            '<svg viewBox="0 0 20 20" width="14" height="14" aria-hidden="true">' +
            '<path d="M10 4v12M4 10h12" stroke="#fff" stroke-width="2.6" stroke-linecap="round"/>' +
            "</svg></span>";
        return L.divIcon({
            className: "hrf-div-icon",
            html: html,
            iconSize: [30, 30],
            iconAnchor: [15, 15],
            popupAnchor: [0, -14]
        });
    }

    function buildPopupHtml(m) {
        const verClass = m.verification_status === "Verified" ? "badge-verified" : "badge-needs-ver";
        const distHtml = m.distance_km != null
            ? '<span class="badge badge-distance">' + escapeHtml(m.distance_km) + " km</span>"
            : "";
        const phoneHtml = m.phone
            ? '<div class="popup-meta">&#9742; ' + escapeHtml(m.phone) + "</div>"
            : '<div class="popup-meta text-muted">Phone: Needs verification</div>';
        const svcs = (m.services || []).slice(0, 3).map(escapeHtml).join(" &bull; ");

        return (
            '<div class="hrf-popup">' +
            '<div class="popup-badges">' +
            '<span class="badge ' + verClass + '">' + escapeHtml(m.verification_status) + "</span> " +
            distHtml +
            "</div>" +
            '<strong class="popup-title">' + escapeHtml(m.name) + "</strong>" +
            '<div class="popup-meta">' + escapeHtml(m.area) + "</div>" +
            phoneHtml +
            (svcs ? '<div class="popup-svcs">' + svcs + "</div>" : "") +
            '<div class="popup-actions">' +
            '<a href="' + escapeHtml(m.detail_url) + '" class="btn btn-primary btn-xs">Details</a> ' +
            '<a href="' + escapeHtml(m.directions_url) + '" target="_blank" rel="noopener noreferrer" class="btn btn-outline-primary btn-xs">Directions</a>' +
            "</div>" +
            "</div>"
        );
    }

    document.addEventListener("DOMContentLoaded", function () {
        const mapContainer = document.getElementById("searchMap") || document.getElementById("detailMap");
        if (!mapContainer) return;

        if (typeof window.L === "undefined") {
            mapContainer.innerHTML =
                '<div class="map-fallback-notice">Interactive map library could not be loaded in offline mode. Stored coordinates and external directions links remain fully available on each hospital card.</div>';
            return;
        }

        const markersData = readJsonScript("mapMarkersData", []);
        const config = readJsonScript("mapConfigData", {
            tileUrl: "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
            attribution: "&copy; OpenStreetMap contributors",
            defaultLat: 12.9716,
            defaultLng: 77.5946
        });
        const origin = readJsonScript("mapOriginData", null);

        const isSingleDetail = mapContainer.id === "detailMap";
        const initialZoom = isSingleDetail ? 15 : 12;
        const map = L.map(mapContainer, { scrollWheelZoom: false }).setView(
            [config.defaultLat || 12.9716, config.defaultLng || 77.5946],
            initialZoom
        );
        window.HRFMap = map;

        L.tileLayer(config.tileUrl, {
            maxZoom: 19,
            attribution: config.attribution
        }).addTo(map);

        const bounds = [];
        const markerById = {};

        if (origin && origin.lat != null && origin.lng != null && !isSingleDetail) {
            const originMarker = L.circleMarker([origin.lat, origin.lng], {
                radius: 8,
                color: "#0F3D8A",
                fillColor: "#3B82F6",
                fillOpacity: 0.9,
                weight: 2
            }).addTo(map);
            originMarker.bindPopup("<strong>Reference Location:</strong><br>" + escapeHtml(origin.label || "Selected Origin"));
            bounds.push([origin.lat, origin.lng]);
        }

        markersData.forEach(function (m) {
            if (m.latitude == null || m.longitude == null) return;
            const marker = L.marker([m.latitude, m.longitude], {
                icon: createHospitalIcon(Boolean(m.has_emergency)),
                title: m.name
            }).addTo(map);

            marker.bindPopup(buildPopupHtml(m), { maxWidth: 280 });
            markerById[m.hospital_id] = marker;
            bounds.push([m.latitude, m.longitude]);

            if (isSingleDetail) {
                marker.openPopup();
            }
        });

        if (bounds.length === 1) {
            map.setView(bounds[0], isSingleDetail ? 15 : 13);
        } else if (bounds.length > 1) {
            map.fitBounds(bounds, { padding: [36, 36], maxZoom: 14 });
        }

        // Connect 'Pin on Map' buttons on result cards
        document.querySelectorAll(".js-focus-marker").forEach(function (btn) {
            btn.addEventListener("click", function () {
                const hid = Number(btn.getAttribute("data-hospital-id"));
                const target = markerById[hid];
                if (!target) return;
                const splitPane = document.getElementById("resultsSplitPane");
                if (splitPane && splitPane.classList.contains("view-mode-list")) {
                    splitPane.className = "results-split-pane view-mode-split";
                    setTimeout(function () { map.invalidateSize(); }, 100);
                }
                map.setView(target.getLatLng(), 15, { animate: true });
                target.openPopup();
                mapContainer.scrollIntoView({ behavior: "smooth", block: "nearest" });
            });
        });
    });
})();
