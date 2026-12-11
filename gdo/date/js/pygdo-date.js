"use strict";
window.gdo.date = {

    gdo_init: function() {
        console.log("Loading date module")
        setInterval(window.gdo.date.updateTimes, 1000)
    },

    humanDuration: function(seconds, nUnits, withMillis) {
        const factors = {
            tu_us: 1000000,
            tu_ms: 1000,
            tu_s: 60,
            tu_m: 60,
            tu_h: 24,
            tu_d: 7,
            tu_w: 52.14,
            tu_y: 9999,
        };

        const values = [];
        const factorKeys = Object.keys(factors);
        const unitLabel = function(unit) {
            // Language JSON is loaded asynchronously. Never render a bare
            // number while it is still on its way; the stable unit suffix is
            // both readable and replaced by the translation on the next tick.
            return window.gdo.lang?.[unit] || unit.substring(3);
        };

        let remainder = Math.round(seconds);
        if (withMillis) {
            const micros = Math.round(seconds * factors.tu_us);
            remainder = Math.floor(micros / factors.tu_us);
            values.push([micros % 1000, unitLabel('tu_us')]);
            values.push([Math.floor(micros / 1000) % 1000, unitLabel('tu_ms')]);
        }

        for (const unit of factorKeys.slice(2)) { // s and above
            const factor = factors[unit];
            const value = remainder % factor;
            remainder = Math.floor(remainder / factor);
            if (value) {
                values.push([value, unitLabel(unit)]);
            }
        }

        const result = values
            .filter(([v]) => v)
            .slice(-nUnits)
            .reverse()
            .map(([v, u]) => `${v}${u}`)
            .join(" ");

        return result || "0s";
    },

    updateTimes: function() {
        const now = Date.now();
        for (const element of document.querySelectorAll('.ago[data-ts]')) {
            const timestamp = element.dataset.ts;
            if (!timestamp?.trim() || !Number.isFinite(Number(timestamp))) continue;
            const elapsed = Math.max(0, now - Math.round(Number(timestamp) * 1000)) / 1000;
            element.textContent = window.gdo.date.humanDuration(elapsed, 2, true);
        }
        for (const element of document.querySelectorAll('.gdt-duration-countdown[data-countdown-until]')) {
            const remaining = Math.max(0, Math.ceil(Number(element.dataset.countdownUntil) - now / 1000));
            const units = Number(element.dataset.countdownUnits);
            if (!Number.isFinite(remaining) || !Number.isInteger(units) || units < 1) continue;
            element.textContent = remaining === 0 ? element.dataset.countdownEnded
                : window.gdo.date.humanDuration(remaining, units, false);
        }
    },

};
