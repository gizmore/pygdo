const assert = require('node:assert/strict');
const fs = require('node:fs');
const test = require('node:test');
const vm = require('node:vm');

test('anonymous session messages share the doorbell heartbeat', async () => {
    let timer;
    const read = [];
    const window = {
        gdo: {config: {webHeartbeat: '/beat', webSessionAlerts: true}},
        alert: value => read.push(value),
        setTimeout(fn) { timer = fn; return 1; },
        clearTimeout() { timer = null; },
    };
    const document = {hidden: false, addEventListener() {}};
    let body;
    vm.runInNewContext(fs.readFileSync(require.resolve('../js/pygdo-heartbeat.js'), 'utf8'), {
        window, document, URLSearchParams, performance: {now: () => 0},
        fetch: async (_, options) => {
            body = options.body.get('topics');
            return {ok: true, json: async () => ({data: {session_alerts: 'Hi', doorbell: 'pending'}})};
        },
    });
    const heartbeat = window.gdo.heartbeat;
    heartbeat.gdo_init();
    heartbeat.subscribe('doorbell', heartbeat.interval(), value => read.push(value));
    await timer();
    assert.equal(body, 'session_alerts,doorbell');
    assert.deepEqual(read, ['Hi', 'pending']);
});

test('one scheduler batches due topics, retains their cadence and stops in hidden tabs', async () => {
    let now = 0;
    let timer;
    let visibility;
    const calls = [];
    const read = [];
    const window = {
        gdo: {config: {webHeartbeat: '/core.web_heartbeat.json', webHeartbeatMs: 12000, webAlerts: true}},
        alert: (value) => read.push(value),
        setTimeout(callback, interval) { timer = {callback, interval}; return 1; },
        clearTimeout() { timer = null; },
    };
    const document = {hidden: false, addEventListener(_, callback) { visibility = callback; }};
    vm.runInNewContext(fs.readFileSync(require.resolve('../js/pygdo-heartbeat.js'), 'utf8'), {
        window, document, URLSearchParams, performance: {now: () => now},
        fetch: async (url, options) => {
            assert.equal(url, '/core.web_heartbeat.json');
            assert.equal(options.method, 'POST');
            assert.equal(options.headers['X-PyGDO-Heartbeat'], '1');
            calls.push(options.body.get('topics'));
            return {ok: true, json: async () => ({data: {alerts: 'Quack', online: 2}})};
        },
    });
    const heartbeat = window.gdo.heartbeat;
    heartbeat.gdo_init();
    heartbeat.subscribe('online', 20000, (value) => read.push(value));
    heartbeat.subscribe('too_fast', 499, () => assert.fail('invalid subscription'));
    assert.equal(timer.interval, 0);
    await timer.callback();
    assert.equal(timer.interval, 12000);
    now = 12000;
    await timer.callback();
    now = 24000;
    await timer.callback();
    assert.deepEqual(calls, ['alerts,online', 'alerts', 'alerts,online']);
    assert.deepEqual(read, ['Quack', 2, 'Quack', 'Quack', 2]);
    document.hidden = true;
    visibility();
    assert.equal(timer, null);
    now = 60000;
    document.hidden = false;
    visibility();
    assert.equal(timer.interval, 0);
    await timer.callback();
    assert.equal(calls.at(-1), 'alerts,online');
});
