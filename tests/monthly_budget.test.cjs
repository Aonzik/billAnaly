const assert = require('node:assert/strict');
const test = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname, '../static/dashboard.js'), 'utf8');

function dashboard(storage) {
    const selector = { value: '', replaceChildren() {} };
    const input = { value: '', focus() {} };
    const requests = [];
    const events = {};
    const page = vm.createContext({
        document: {
            addEventListener(name, handler) { events[name] = handler; },
            getElementById(id) { return id === 'month-selector' ? selector : input; },
        },
        window: { addEventListener() {} },
        location: { reload() {} },
        localStorage: {
            getItem: key => storage.get(key) ?? null,
            setItem: (key, value) => storage.set(key, String(value)),
        },
        Option: class {},
        alert() {},
        async fetch(url) {
            if (url === '/api/months') return { ok: true, json: async () => ['2026-12', '2026-11', '2026-10', '2026-09', '2025-12'] };
            requests.push(url);
            return { ok: true, json: async () => ({ expense_transactions: [] }) };
        },
    });
    vm.runInContext(source, page);
    for (const name of ['renderKpiCards', 'renderBarLineChart', 'renderDonutChart', 'renderLatteFactor',
        'renderMerchantRank', 'renderTransactionCharts', 'renderWordCloud']) page[name] = () => {};
    return { page, selector, input, requests, load: events.DOMContentLoaded };
}

test('各账期独立保存，切换和重新加载使用相同预算', async () => {
    const storage = new Map([['user_monthly_budget', '2600']]);
    const { page, selector, input, load } = dashboard(storage);
    await load();
    assert.equal(selector.value, '2026-12');
    assert.equal(input.value, 2600);
    input.value = '3180.5';
    page.applyBudgetChange();
    selector.value = '2025-12';
    page.onMonthChange();
    assert.equal(input.value, 2600);
    input.value = '0';
    page.applyBudgetChange();
    assert.equal(page.getCurrentBudget(), 0);
    selector.value = '2026-12';
    page.onMonthChange();
    assert.equal(input.value, 3180.5);
    const next = dashboard(storage);
    await next.load();
    assert.equal(next.input.value, 3180.5);
    assert.deepEqual(next.requests, [
        '/api/refresh_analysis?year=2026&month=12&monthly_budget=3180.5',
        'expense_data_2026-12.json',
    ]);
    assert.equal(storage.get('user_monthly_budget'), '2600');
});

test('直接切月时保存上一账期，9 月 3300 和 10 月 4600 分别回填并核算', async () => {
    const storage = new Map([['selected_year_month', '2026-09'], ['user_monthly_budget', '2700']]);
    for (const [month, amount, target, expected] of [
        ['09', '3300', '10', 2700],
        ['10', '4600', '09', 3300],
        ['09', '3300', '10', 4600],
    ]) {
        const { page, input, selector, load } = dashboard(storage);
        await load();
        assert.equal(selector.value, '2026-' + month);
        input.value = amount;
        selector.value = '2026-' + target;
        page.onMonthChange();
        assert.equal(input.value, expected);
        const next = dashboard(storage);
        await next.load();
        assert.equal(next.input.value, expected);
        assert.equal(next.requests[0], `/api/refresh_analysis?year=2026&month=${target}&monthly_budget=${expected}`);
    }
});

test('失效账期回到最新月份，非法输入不覆盖默认预算', async () => {
    const { page, selector, input, load } = dashboard(new Map([['selected_year_month', '2020-01']]));
    await load();
    assert.equal(selector.value, '2026-12');
    for (const value of ['', '-1', 'Infinity']) {
        input.value = value;
        page.applyBudgetChange();
        assert.equal(page.getCurrentBudget(), 2700);
    }
});
