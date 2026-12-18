"use strict";
window.gdo ??= {};
window.gdo.heartbeat = {
    topics: new Map(),
    timer: null,
    pending: false,
    ready: false,
    nextBeat: 0,

    gdo_init() {
        this.ready = true;
        const notify = message => {
            if (typeof message === 'string') window.alert(message);
        };
        if (window.gdo.config?.webAlerts) this.subscribe('alerts', this.interval(), notify);
        if (window.gdo.config?.webSessionAlerts) this.subscribe('session_alerts', this.interval(), notify);
        document.addEventListener('visibilitychange', () => this.schedule());
        this.schedule();
    },

    interval() {
        const configured = window.gdo.config?.webHeartbeatMs;
        return Number.isFinite(configured) && configured >= 1000 && configured <= 30000 ? configured : 15000;
    },

    subscribe(name, interval, receive) {
        if (!/^[a-z][a-z0-9_]{0,31}$/.test(name) || !Number.isFinite(interval) || interval < 500) return;
        this.topics.set(name, {interval, receive, due: 0});
        this.nextBeat = 0;
        this.schedule();
    },

    schedule() {
        if (this.timer !== null) window.clearTimeout(this.timer);
        this.timer = null;
        if (!this.ready || this.pending || document.hidden || !this.topics.size) return;
        this.timer = window.setTimeout(() => this.tick(), Math.max(0, Math.ceil(this.nextBeat - performance.now())));
    },

    async tick() {
        this.timer = null;
        const url = window.gdo.config?.webHeartbeat;
        if (this.pending || document.hidden || !url) return;
        const now = performance.now();
        const topics = Array.from(this.topics);
        this.nextBeat = now + this.interval();
        const due = topics.filter(([, topic]) => topic.due <= now);
        if (!due.length) return this.schedule();
        this.pending = true;
        for (const [, topic] of due) topic.due = now + topic.interval;
        try {
            const response = await fetch(url, {
                method: 'POST', credentials: 'same-origin', cache: 'no-store',
                headers: {'X-PyGDO-Heartbeat': '1'},
                body: new URLSearchParams({topics: due.map(([name]) => name).join(',')}),
            });
            if (!response.ok) return;
            const {data} = await response.json();
            for (const [name, topic] of due) {
                if (data && Object.hasOwn(data, name)) {
                    try {
                        topic.receive(data[name]);
                    } catch (error) {
                        console.error('Heartbeat subscriber failed:', name, error);
                    }
                }
            }
        } catch {
            // Retry on the next heartbeat after temporary request failures.
        } finally {
            this.pending = false;
            this.schedule();
        }
    },
};
