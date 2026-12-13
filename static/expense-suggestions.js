// 只在新增表单中补全历史消费，不改变日期、账户或交易类型。
(() => {
    const input = document.getElementById('name');
    const list = document.getElementById('name-suggestions');
    let timer;
    let request;
    let active = -1;

    function close() {
        clearTimeout(timer);
        request?.abort();
        active = -1;
        list.hidden = true;
        list.replaceChildren();
        input.setAttribute('aria-expanded', 'false');
        input.removeAttribute('aria-activedescendant');
    }

    function select(item) {
        input.value = item.品名;
        document.getElementById('category').value = item.分类;
        document.getElementById('merchant').value = item.目标账户 ?? '';
        document.getElementById('amount').value = item.实际金额;
        close();
    }

    function option(item, index) {
        const row = document.createElement('div');
        row.id = 'expense-option-' + index;
        row.setAttribute('role', 'option');
        row.setAttribute('aria-selected', 'false');
        const name = document.createElement('strong');
        const detail = document.createElement('small');
        const price = document.createElement('span');
        name.textContent = item.品名;
        detail.textContent = [item.分类, item.目标账户].filter(Boolean).join(' · ');
        price.textContent = '¥' + Number(item.实际金额).toFixed(2);
        row.append(name, detail, price);
        row.addEventListener('click', () => select(item));
        return row;
    }

    async function search(keyword) {
        request = new AbortController();
        const { signal } = request;
        try {
            const response = await fetch('/api/db/expense-suggestions?q=' + encodeURIComponent(keyword), { signal });
            if (!response.ok) return;
            const items = await response.json();
            if (signal.aborted || input.value.trim() !== keyword || !items.length) return;
            list.replaceChildren(...items.map(option));
            list.hidden = false;
            input.setAttribute('aria-expanded', 'true');
        } catch (error) {
            if (!signal.aborted) console.warn('历史账单候选加载失败', error);
        }
    }

    function schedule(event) {
        close();
        const keyword = input.value.trim();
        if (keyword && !event.isComposing) timer = setTimeout(() => search(keyword), 160);
    }

    input.addEventListener('input', schedule);
    input.addEventListener('focus', schedule);
    input.addEventListener('compositionstart', close);
    input.addEventListener('compositionend', schedule);
    input.addEventListener('blur', close);
    input.form.addEventListener('submit', close);
    // 鼠标按下时保留输入焦点，让 click 先于失焦关闭执行。
    list.addEventListener('mousedown', event => event.preventDefault());
    input.addEventListener('keydown', event => {
        if (event.isComposing || event.keyCode === 229) return;
        if (event.key === 'Escape') {
            close();
            return;
        }
        if (list.hidden) return;
        const rows = list.children;
        if (event.key === 'Enter' && active >= 0) {
            event.preventDefault();
            rows[active].click();
        } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
            event.preventDefault();
            if (active >= 0) rows[active].setAttribute('aria-selected', 'false');
            if (event.key === 'ArrowDown') active = (active + 1) % rows.length;
            else active = active <= 0 ? rows.length - 1 : active - 1;
            rows[active].setAttribute('aria-selected', 'true');
            input.setAttribute('aria-activedescendant', rows[active].id);
            rows[active].scrollIntoView({ block: 'nearest' });
        }
    });
})();
