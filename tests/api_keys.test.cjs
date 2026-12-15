const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

test('账户页创建密钥、复制接入提示和隐藏密钥', async () => {
    const html = fs.readFileSync(path.join(__dirname, '../static/account.html'), 'utf8');
    const elements = {};
    for (const [, id] of html.matchAll(/id="([^"]+)"/g)) elements[id] = {};
    elements['key-form'].querySelectorAll = () => [];
    elements['key-list'].replaceChildren = () => {};
    elements['key-name'].value = 'Muse';
    elements['key-days'].value = '90';
    let copied, spec;
    const context = {
        window: {addEventListener() {}},
        location: {origin: 'https://example.org'},
        document: {getElementById: id => elements[id]},
        FormData: class {getAll() {return ['expenses:read'];}},
        navigator: {clipboard: {writeText: text => {copied = text;}}},
        async fetch(url, options) {
            assert.equal(url, '/api/auth/keys');
            if (options.method === 'POST') spec = JSON.parse(options.body);
            return {ok: true, json: async () => options.method ? {key: 'secret'} : []};
        },
    };
    vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../static/api-keys.js'), 'utf8'), context);
    context.window.setupConnectors({can_read: true});
    await elements['key-form'].onsubmit({preventDefault() {}});
    assert.deepEqual(spec, {name: 'Muse', days: 90, scopes: ['expenses:read']});
    await elements['copy-key'].onclick();
    assert.equal(copied, 'secret');
    await elements['copy-muse'].onclick();
    assert.ok(copied.includes('https://example.org/api/v1/openapi.json'));
    assert.ok(!copied.includes('secret'));
    elements['close-key'].onclick();
    assert.equal(elements['key-value'].value, '');
    assert.equal(elements['key-once'].hidden, true);
});
