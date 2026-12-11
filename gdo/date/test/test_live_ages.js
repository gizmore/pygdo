const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

test('one shared tick updates all timestamp ages and the existing countdowns', () => {
    const ages = [
        {dataset: {ts: '1700000000.250'}, textContent: ''},
        {dataset: {ts: '1700000001.900'}, textContent: ''},
        {dataset: {ts: 'broken'}, textContent: 'unchanged'},
    ];
    const countdown = {
        dataset: {countdownUntil: '1700000003', countdownUnits: '2', countdownEnded: 'Done'},
    };
    const context = {
        window: {gdo: {lang: {tu_ms: 'ms'}}},
        document: {querySelectorAll: selector => selector === '.ago[data-ts]' ? ages : [countdown]},
        Date: {now: () => now},
    };
    const script = path.join(__dirname, '../js/pygdo-date.js');
    let now = 1700000000500;
    vm.runInNewContext(fs.readFileSync(script, 'utf8'), context);
    const date = context.window.gdo.date;
    date.updateTimes();
    assert.deepEqual(ages.map(age => age.textContent), ['250ms', '0s', 'unchanged']);
    assert.equal(countdown.textContent, '3s');

    now += 1000;
    date.updateTimes();
    assert.equal(ages[0].textContent, '1s 250ms');
    assert.equal(countdown.textContent, '2s');

    now += 1500;
    date.updateTimes();
    assert.equal(ages[1].textContent, '1s 100ms');
    assert.equal(countdown.textContent, 'Done');
    assert.equal(date.humanDuration(0.999, 2, true), '999ms');
    assert.equal(date.humanDuration(1.0, 2, true), '1s');
});
