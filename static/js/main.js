/**
 * Hospital Resource Finder — Frontend UI Interactions
 * Handles mobile menu, Compare Hospitals tray (localStorage), view toggles,
 * demo credential helper, and browser Geolocation for proximity sorting.
 */
(function () {
    "use strict";

    const COMPARE_KEY = "hrf_compare_hospitals_v1";

    function loadCompareList() {
        try {
            const raw = localStorage.getItem(COMPARE_KEY);
            const parsed = raw ? JSON.parse(raw) : [];
            return Array.isArray(parsed) ? parsed.slice(0, 4) : [];
        } catch (_err) {
            return [];
        }
    }

    function saveCompareList(items) {
        try {
            localStorage.setItem(COMPARE_KEY, JSON.stringify(items.slice(0, 4)));
        } catch (_err) {
            // Ignore storage quota errors
        }
    }

    function buildCompareUrl(items) {
        if (!items.length) return "/compare";
        const ids = items.map(function (i) { return i.id; }).join(",");
        return "/compare?ids=" + encodeURIComponent(ids);
    }

    function syncCompareUI() {
        const items = loadCompareList();
        const navBadge = document.getElementById("navCompareCount");
        const navLink = document.getElementById("navCompareLink");
        const tray = document.getElementById("compareTray");
        const trayCount = document.getElementById("trayCompareCount");
        const trayPills = document.getElementById("trayComparePills");
        const goBtn = document.getElementById("goCompareBtn");

        const compareUrl = buildCompareUrl(items);
        if (navLink) navLink.setAttribute("href", compareUrl);
        if (goBtn) goBtn.setAttribute("href", compareUrl);

        if (navBadge) {
            if (items.length > 0) {
                navBadge.textContent = String(items.length);
                navBadge.hidden = false;
            } else {
                navBadge.hidden = true;
            }
        }

        if (tray && trayCount && trayPills) {
            const onComparePage = window.location.pathname.indexOf("/compare") === 0;
            if (items.length > 0 && !onComparePage) {
                tray.hidden = false;
                trayCount.textContent = String(items.length);
                trayPills.innerHTML = "";
                items.forEach(function (item) {
                    const pill = document.createElement("span");
                    pill.className = "tray-pill";
                    pill.textContent = item.name;
                    const btn = document.createElement("button");
                    btn.type = "button";
                    btn.className = "tray-pill-remove";
                    btn.setAttribute("aria-label", "Remove " + item.name + " from comparison");
                    btn.textContent = "×";
                    btn.addEventListener("click", function () {
                        removeCompareItem(item.id);
                    });
                    pill.appendChild(btn);
                    trayPills.appendChild(pill);
                });
            } else {
                tray.hidden = true;
            }
        }

        document.querySelectorAll(".js-compare-toggle").forEach(function (btn) {
            const id = Number(btn.getAttribute("data-hospital-id"));
            const exists = items.some(function (i) { return i.id === id; });
            if (exists) {
                btn.classList.add("is-selected");
                btn.textContent = "✓ In Compare";
            } else {
                btn.classList.remove("is-selected");
                btn.textContent = "+ Compare";
            }
        });
    }

    function toggleCompareItem(id, name) {
        let items = loadCompareList();
        const exists = items.some(function (i) { return i.id === id; });
        if (exists) {
            items = items.filter(function (i) { return i.id !== id; });
        } else {
            if (items.length >= 4) {
                alert("You can compare up to 4 hospitals at a time.");
                return;
            }
            items.push({ id: id, name: name });
        }
        saveCompareList(items);
        syncCompareUI();
    }

    function removeCompareItem(id) {
        const items = loadCompareList().filter(function (i) { return i.id !== id; });
        saveCompareList(items);
        syncCompareUI();
    }

    document.addEventListener("DOMContentLoaded", function () {
        // Mobile navigation toggle
        const mobileBtn = document.getElementById("mobileMenuBtn");
        const primaryNav = document.getElementById("primaryNav");
        if (mobileBtn && primaryNav) {
            mobileBtn.addEventListener("click", function () {
                const isOpen = primaryNav.classList.toggle("open");
                mobileBtn.setAttribute("aria-expanded", isOpen ? "true" : "false");
            });
        }

        // Sync Compare Page URL ids into localStorage if user landed directly on /compare?ids=...
        if (window.location.pathname.indexOf("/compare") === 0) {
            const params = new URLSearchParams(window.location.search);
            const rawIds = params.get("ids");
            if (!rawIds) {
                const stored = loadCompareList();
                if (stored.length > 0) {
                    window.location.replace(buildCompareUrl(stored));
                    return;
                }
            }
        }

        syncCompareUI();

        // Compare toggle buttons on hospital cards / detail page
        document.querySelectorAll(".js-compare-toggle").forEach(function (btn) {
            btn.addEventListener("click", function () {
                const id = Number(btn.getAttribute("data-hospital-id"));
                const name = btn.getAttribute("data-hospital-name") || ("Hospital #" + id);
                if (id) toggleCompareItem(id, name);
            });
        });

        const clearCompareBtn = document.getElementById("clearCompareBtn");
        if (clearCompareBtn) {
            clearCompareBtn.addEventListener("click", function () {
                saveCompareList([]);
                syncCompareUI();
            });
        }

        // Compare Page picker controls
        const addPickerBtn = document.getElementById("addCompareFromPickerBtn");
        const addPickerSelect = document.getElementById("addCompareSelect");
        if (addPickerBtn && addPickerSelect) {
            addPickerBtn.addEventListener("click", function () {
                const val = Number(addPickerSelect.value);
                if (!val) return;
                const opt = addPickerSelect.options[addPickerSelect.selectedIndex];
                const name = (opt && opt.getAttribute("data-name")) || opt.textContent;
                const params = new URLSearchParams(window.location.search);
                const existingIds = (params.get("ids") || "")
                    .split(",")
                    .map(function (x) { return Number(x.trim()); })
                    .filter(Boolean);
                if (existingIds.length >= 4) {
                    alert("Maximum 4 hospitals can be compared side-by-side.");
                    return;
                }
                if (existingIds.indexOf(val) === -1) existingIds.push(val);
                const stored = loadCompareList();
                if (!stored.some(function (i) { return i.id === val; }) && stored.length < 4) {
                    stored.push({ id: val, name: name });
                    saveCompareList(stored);
                }
                window.location.href = "/compare?ids=" + existingIds.join(",");
            });
        }

        document.querySelectorAll(".js-remove-compare").forEach(function (btn) {
            btn.addEventListener("click", function () {
                const id = Number(btn.getAttribute("data-hospital-id"));
                removeCompareItem(id);
                const params = new URLSearchParams(window.location.search);
                const remaining = (params.get("ids") || "")
                    .split(",")
                    .map(function (x) { return Number(x.trim()); })
                    .filter(function (x) { return x && x !== id; });
                window.location.href = remaining.length ? ("/compare?ids=" + remaining.join(",")) : "/compare";
            });
        });

        const resetComparePageBtn = document.getElementById("resetComparePageBtn");
        if (resetComparePageBtn) {
            resetComparePageBtn.addEventListener("click", function () {
                saveCompareList([]);
                window.location.href = "/compare";
            });
        }

        // Search Results View Mode Switcher (Split / List / Map) preserving filter state
        const splitPane = document.getElementById("resultsSplitPane");
        const viewInput = document.getElementById("viewModeInput");
        document.querySelectorAll("[data-view-target]").forEach(function (btn) {
            btn.addEventListener("click", function () {
                const mode = btn.getAttribute("data-view-target");
                if (!splitPane || !mode) return;
                splitPane.className = "results-split-pane view-mode-" + mode;
                document.querySelectorAll("[data-view-target]").forEach(function (b) {
                    b.classList.toggle("active", b === btn);
                });
                if (viewInput) viewInput.value = mode;
                const url = new URL(window.location.href);
                url.searchParams.set("view", mode);
                window.history.replaceState({}, "", url.toString());
                if (window.HRFMap && typeof window.HRFMap.invalidateSize === "function") {
                    setTimeout(function () { window.HRFMap.invalidateSize(); }, 120);
                }
            });
        });

        // Home Shortcut -> Search Field Highlight, Focus, Cue Dismissal & Auto-Submit
        const searchForm = document.getElementById("searchFilterForm");
        if (searchForm) {
            const urlObj = new URL(window.location.href);
            let focusKey = (urlObj.searchParams.get("focus") || "").toLowerCase();
            if (!focusKey && window.location.hash) {
                const hashMap = {
                    "#filterarea": "location",
                    "#filterservice": "service",
                    "#filterfacility": "facility"
                };
                focusKey = hashMap[window.location.hash.toLowerCase()] || "";
            }

            let activeHighlightGroup = null;
            let activeHighlightSelect = null;

            if (focusKey) {
                activeHighlightGroup = searchForm.querySelector('[data-focus-group="' + focusKey + '"]');
                if (activeHighlightGroup) {
                    activeHighlightGroup.classList.add("is-highlighted-target");
                    const cue = activeHighlightGroup.querySelector(".field-focus-cue");
                    if (cue) cue.hidden = false;
                    activeHighlightSelect = activeHighlightGroup.querySelector("select");

                    setTimeout(function () {
                        activeHighlightGroup.scrollIntoView({ behavior: "smooth", block: "center" });
                        if (activeHighlightSelect) {
                            activeHighlightSelect.focus({ preventScroll: true });
                        }
                    }, 80);

                    // Clean 'focus' param from URL so browser reload does not re-trigger animation
                    urlObj.searchParams.delete("focus");
                    window.history.replaceState({}, "", urlObj.toString());
                }
            }

            function clearHighlightCue() {
                if (!activeHighlightGroup) return;
                activeHighlightGroup.classList.remove("is-highlighted-target");
                const cue = activeHighlightGroup.querySelector(".field-focus-cue");
                if (cue) cue.hidden = true;
            }

            // Dismiss highlight cue when clicking outside the highlighted field group
            document.addEventListener("pointerdown", function (evt) {
                if (activeHighlightGroup && !activeHighlightGroup.contains(evt.target)) {
                    clearHighlightCue();
                }
            });

            // Immediate refresh on change for ALL filter dropdowns, checkboxes, and search box clear/commit
            searchForm.querySelectorAll("select, input[type='checkbox']").forEach(function (ctrl) {
                ctrl.addEventListener("change", function () {
                    if (ctrl.name === "area") {
                        const latEl = document.getElementById("latInput");
                        const lngEl = document.getElementById("lngInput");
                        if (latEl) latEl.value = "";
                        if (lngEl) lngEl.value = "";
                    }
                    clearHighlightCue();
                    searchForm.submit();
                });
            });

            const keywordInput = document.getElementById("filterQ");
            if (keywordInput) {
                let initialKeyword = keywordInput.value;
                keywordInput.addEventListener("search", function () {
                    if (keywordInput.value !== initialKeyword) {
                        clearHighlightCue();
                        searchForm.submit();
                    }
                });
                keywordInput.addEventListener("change", function () {
                    if (keywordInput.value !== initialKeyword) {
                        clearHighlightCue();
                        searchForm.submit();
                    }
                });
            }
        }

        // Immediate refresh on change for Emergency Search filter dropdowns as well
        const emergencyForm = document.getElementById("emergencySearchForm");
        if (emergencyForm) {
            emergencyForm.querySelectorAll("select").forEach(function (sel) {
                sel.addEventListener("change", function () {
                    if (sel.name === "area") {
                        const latEl = document.getElementById("latInput");
                        const lngEl = document.getElementById("lngInput");
                        if (latEl) latEl.value = "";
                        if (lngEl) lngEl.value = "";
                    }
                    emergencyForm.submit();
                });
            });
        }

        // Browser Geolocation helper for Search & Emergency pages
        const geoBtn = document.getElementById("useMyLocationBtn");
        const latInput = document.getElementById("latInput");
        const lngInput = document.getElementById("lngInput");
        const originHint = document.getElementById("originHint");
        if (geoBtn && latInput && lngInput) {
            geoBtn.addEventListener("click", function () {
                if (!navigator.geolocation) {
                    alert("Geolocation is not supported by this browser. Please select a Bengaluru locality.");
                    return;
                }
                geoBtn.textContent = "Locating...";
                navigator.geolocation.getCurrentPosition(
                    function (pos) {
                        latInput.value = pos.coords.latitude.toFixed(5);
                        lngInput.value = pos.coords.longitude.toFixed(5);
                        if (originHint) {
                            originHint.hidden = false;
                            originHint.textContent = "GPS coordinates captured. Submitting proximity search...";
                        }
                        const form = geoBtn.closest("form");
                        if (form) form.submit();
                    },
                    function () {
                        geoBtn.textContent = "⌖ Use my current GPS location";
                        alert("Unable to read GPS location. Select your nearest Bengaluru locality from the dropdown instead.");
                    },
                    { timeout: 7000 }
                );
            });
        }

        // Login page role tabs & evaluator demo quick-fill
        document.querySelectorAll("[data-portal-tab]").forEach(function (tab) {
            tab.addEventListener("click", function () {
                document.querySelectorAll("[data-portal-tab]").forEach(function (t) {
                    t.classList.toggle("active", t === tab);
                });
            });
        });

        document.querySelectorAll(".js-fill-demo").forEach(function (btn) {
            btn.addEventListener("click", function () {
                const emailEl = document.getElementById("loginEmail");
                const pwEl = document.getElementById("loginPassword");
                if (emailEl && pwEl) {
                    emailEl.value = btn.getAttribute("data-email") || "";
                    pwEl.value = btn.getAttribute("data-pw") || "";
                    emailEl.focus();
                }
            });
        });
    });
})();
