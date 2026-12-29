// Small isolated adapter: SVG from C# -> PNG Blob for the existing file saver.
export async function renderPng(svg) {
    const url = URL.createObjectURL(new Blob([svg], { type: 'image/svg+xml;charset=utf-8' }));
    try {
        const image = new Image();
        image.src = url;
        await image.decode();
        const canvas = document.createElement('canvas');
        canvas.width = image.naturalWidth;
        canvas.height = image.naturalHeight;
        const context = canvas.getContext('2d');
        if (!context) throw new Error('Canvas is unavailable');
        context.drawImage(image, 0, 0);
        const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/png'));
        if (!blob) throw new Error('PNG conversion failed');
        // Blazor wraps a Uint8Array as IJSStreamReference (same as screenshot.js).
        return new Uint8Array(await blob.arrayBuffer());
    } finally {
        URL.revokeObjectURL(url);
    }
}

// IndexedDB keeps large SVG snapshots outside the localStorage size limit.
function openChartDb() {
    return new Promise((resolve, reject) => {
        const request = indexedDB.open('swashbuckler-writing-charts', 1);
        request.onupgradeneeded = () => request.result.createObjectStore('results');
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
        request.onblocked = () => reject(new Error('图片存储被其他页面占用'));
    });
}

export async function loadChartState() {
    const db = await openChartDb();
    try {
        return await new Promise((resolve, reject) => {
            const tx = db.transaction('results', 'readonly');
            const request = tx.objectStore('results').get('latest');
            tx.oncomplete = () => resolve(request.result ?? null);
            tx.onerror = tx.onabort = () => reject(tx.error || request.error);
        });
    } finally { db.close(); }
}

export async function saveChartState(value) {
    const db = await openChartDb();
    try {
        await new Promise((resolve, reject) => {
            const tx = db.transaction('results', 'readwrite');
            tx.objectStore('results').put(value, 'latest');
            tx.oncomplete = resolve;
            tx.onerror = tx.onabort = () => reject(tx.error || new Error('图片保存失败'));
        });
    } finally { db.close(); }
}

// Recompute connector and label positions from the rotated slice midpoints.
// The SVG metadata is emitted by WritingChartBuilder.Pie.
export function updatePieLayout(svg, delta) {
    const layout = svg.querySelector('[data-pie-layout]');
    if (!layout) return;
    const d = layout.dataset;
    const cx = +d.cx, cy = +d.cy, r = +d.r, top = +d.top;
    const bottom = +d.height - 65, spacing = +d.spacing, scale = +d.labelScale || 1;
    const radians = delta * Math.PI / 180;
    for (const path of layout.querySelectorAll('[data-pie-slice]'))
        path.setAttribute('transform', `rotate(${delta} ${cx} ${cy})`);
    const labels = Array.from(layout.querySelectorAll('[data-pie-label]'), element => {
        const mid = +element.dataset.mid + radians;
        return { element, mid, right: Math.cos(mid) >= 0, y: cy + (r + 28) * Math.sin(mid) };
    });
    for (const right of [false, true]) {
        const side = labels.filter(l => l.right === right).sort((a, b) => a.y - b.y);
        const ys = side.map(l => l.y);
        for (let i = 0; i < ys.length; i++)
            ys[i] = Math.max(top + i * spacing, i ? Math.max(ys[i], ys[i - 1] + spacing) : ys[i]);
        for (let i = ys.length - 1; i >= 0; i--)
            ys[i] = Math.min(bottom - (ys.length - 1 - i) * spacing,
                i === ys.length - 1 ? ys[i] : Math.min(ys[i], ys[i + 1] - spacing));
        side.forEach((label, i) => {
            const sign = right ? 1 : -1, tip = cx + sign * (r + 55);
            const x = cx + r * Math.cos(label.mid), y = cy + r * Math.sin(label.mid);
            label.element.querySelector('polyline').setAttribute('points',
                `${x},${y} ${cx + sign * (r + 35)},${ys[i]} ${tip},${ys[i]}`);
            const text = label.element.querySelector('text');
            text.setAttribute('x', tip + sign * 7);
            text.setAttribute('y', ys[i] + 6 * scale);
            text.setAttribute('text-anchor', right ? 'start' : 'end');
        });
    }
}

const rotationBindings = new WeakMap();
export function bindPieRotation(root, dotnet) {
    if (!root || rotationBindings.has(root)) return;
    const previews = new Map();
    let drag = null, queue = Promise.resolve(), previousSelection = null, suppressClick = false;
    const normalize = n => ((n % 360) + 360) % 360;
    const pie = key => root.querySelector(`[data-pie="${CSS.escape(key)}"]`);
    const slider = key => root.querySelector(`[data-pie-slider="${CSS.escape(key)}"]`);
    function preview(element) {
        const key = element.dataset.pie;
        if (previews.has(key)) return previews.get(key);
        const img = element.querySelector('img');
        if (!img) return null;
        const encoded = img.src.split(',')[1];
        const bytes = Uint8Array.from(atob(encoded), c => c.charCodeAt(0));
        const doc = new DOMParser().parseFromString(new TextDecoder().decode(bytes), 'image/svg+xml');
        if (!doc.querySelector('[data-pie-layout]')) return null;
        const svg = document.importNode(doc.documentElement, true);
        svg.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;pointer-events:none;user-select:none';
        const state = { element, img, svg, src: img.src, base: +element.dataset.angle || 0, angle: +element.dataset.angle || 0 };
        element.appendChild(svg);
        img.style.visibility = 'hidden';
        previews.set(key, state);
        return state;
    }
    function clear(key, state) {
        if (previews.get(key) !== state) return;
        state.svg.remove();
        state.img.style.visibility = '';
        previews.delete(key);
    }
    function draw(state, angle) {
        state.version = (state.version || 0) + 1;
        state.angle = angle;
        updatePieLayout(state.svg, angle - state.base);
        const range = slider(state.element.dataset.pie);
        if (range) range.value = Math.round(normalize(angle)) % 360;
    }
    function commit(key, state) {
        const angle = normalize(state.angle), version = state.version || 0;
        if (Math.abs(angle - normalize(state.base)) < 0.0001) { clear(key, state); return; }
        queue = queue.catch(() => {}).then(() => dotnet.invokeMethodAsync('RotatePie', key, angle))
            .then(() => {
                // Keep the live preview until Blazor has replaced the original image.
                let attempts = 0;
                const finish = () => {
                    if (previews.get(key) !== state || (state.version || 0) !== version) return;
                    if (state.img.src !== state.src || ++attempts > 120 || !state.element.isConnected) clear(key, state);
                    else requestAnimationFrame(finish);
                };
                requestAnimationFrame(finish);
            }).catch(() => clear(key, state));
    }
    function angleAt(event, state) {
        const rect = state.element.getBoundingClientRect();
        const layout = state.svg.querySelector('[data-pie-layout]').dataset;
        const x = (event.clientX - rect.left) * (+layout.width / rect.width) - (+layout.cx);
        const y = (event.clientY - rect.top) * (+layout.height / rect.height) - (+layout.cy);
        return Math.atan2(y, x) * 180 / Math.PI;
    }
    function unlock() {
        if (previousSelection === null) return;
        document.documentElement.style.userSelect = previousSelection;
        previousSelection = null;
    }
    const down = event => {
        const element = event.target?.closest?.('[data-pie]');
        if (!element || !root.contains(element) || drag || event.button !== 0) return;
        event.preventDefault();
        event.stopPropagation();
        const state = preview(element);
        if (!state) return;
        drag = { state, id: event.pointerId, last: angleAt(event, state), x: event.clientX, y: event.clientY, moved: false };
        previousSelection = document.documentElement.style.userSelect;
        document.documentElement.style.userSelect = 'none';
        element.setPointerCapture(event.pointerId);
    };
    const move = event => {
        if (!drag || event.pointerId !== drag.id) return;
        event.preventDefault();
        event.stopPropagation();
        if (Math.hypot(event.clientX - drag.x, event.clientY - drag.y) > 5) drag.moved = true;
        const angle = angleAt(event, drag.state);
        let step = angle - drag.last;
        if (step > 180) step -= 360;
        if (step < -180) step += 360;
        drag.last = angle;
        draw(drag.state, drag.state.angle + step);
    };
    const end = event => {
        if (!drag || event.pointerId !== drag.id) return;
        event.preventDefault();
        event.stopPropagation();
        const state = drag.state, key = state.element.dataset.pie;
        if (drag.moved && event.type === 'pointerup') {
            suppressClick = true;
            setTimeout(() => { suppressClick = false; }, 0);
        }
        drag = null;
        unlock();
        if (event.type === 'pointerup') commit(key, state);
        else clear(key, state);
    };
    const input = event => {
        const key = event.target.dataset.pieSlider;
        if (key === undefined) return;
        const element = pie(key), state = element && preview(element);
        if (state) draw(state, Number(event.target.value));
    };
    const change = event => {
        const key = event.target.dataset.pieSlider;
        if (key === undefined) return;
        const element = pie(key), state = element && preview(element);
        if (state) { draw(state, Number(event.target.value)); commit(key, state); }
    };
    const noSelect = event => {
        if (drag || event.target?.closest?.('[data-pie]')) { event.preventDefault(); event.stopPropagation(); }
    };
    const click = event => {
        if (suppressClick && event.target?.closest?.('[data-pie]')) {
            event.preventDefault(); event.stopImmediatePropagation(); suppressClick = false;
        }
    };
    root.addEventListener('click', click, true);
    root.addEventListener('pointerdown', down, true);
    root.addEventListener('pointermove', move, true);
    root.addEventListener('pointerup', end, true);
    root.addEventListener('pointercancel', end, true);
    root.addEventListener('lostpointercapture', end, true);
    root.addEventListener('mousedown', noSelect, true);
    root.addEventListener('dragstart', noSelect, true);
    document.addEventListener('selectstart', noSelect, true);
    root.addEventListener('input', input);
    root.addEventListener('change', change);
    rotationBindings.set(root, { down, move, end, input, change, noSelect, click, cleanup: () => {
        unlock();
        for (const [key, state] of previews) clear(key, state);
        document.removeEventListener('selectstart', noSelect, true);
    } });
}
export function unbindPieRotation(root) {
    const b = root && rotationBindings.get(root);
    if (!b) return;
    for (const [name, handler] of [['click', b.click], ['pointerdown', b.down], ['pointermove', b.move],
        ['pointerup', b.end], ['pointercancel', b.end], ['lostpointercapture', b.end],
        ['mousedown', b.noSelect], ['dragstart', b.noSelect]])
        root.removeEventListener(name, handler, true);
    root.removeEventListener('input', b.input);
    root.removeEventListener('change', b.change);
    b.cleanup();
    rotationBindings.delete(root);
}

// Use the same Panzoom library and fullscreen image layout as PreviewImageDialog.
const chartPreviewInstances = new Map();
const pendingChartPreviews = new Map();

// CustomMDialog may move its content into a portal after Blazor renders.
// Wait for the actual connected, visible element and a stable parent.
function waitForPreviewElement(id) {
    return new Promise(resolve => {
        let frame = 0, last = null, stable = 0;
        const finish = element => {
            cancelAnimationFrame(frame);
            clearTimeout(timeout);
            pendingChartPreviews.delete(id);
            resolve(element);
        };
        const timeout = setTimeout(() => finish(null), 10000);
        pendingChartPreviews.set(id, () => finish(null));
        const check = () => {
            const element = document.getElementById(id);
            if (element instanceof HTMLElement && element.isConnected &&
                element.parentElement && element.getBoundingClientRect().width > 0 &&
                element.getBoundingClientRect().height > 0) {
                const parent = element.parentElement;
                stable = parent === last ? stable + 1 : 0;
                last = parent;
                if (stable >= 2) { finish(element); return; }
            } else { last = null; stable = 0; }
            frame = requestAnimationFrame(check);
        };
        frame = requestAnimationFrame(check);
    });
}

export async function initChartPreview(id) {
    if (!id) return false;
    if (chartPreviewInstances.has(id)) return true;
    pendingChartPreviews.get(id)?.();
    const element = await waitForPreviewElement(id);
    if (!element || !element.isConnected || !element.parentElement) return false;
    const instance = window.panzoom(element, {
        maxZoom: 1000, minZoom: 0.25, smoothScroll: false,
        zoomDoubleClickSpeed: 1,
        onTouch: () => false,
        onDoubleClick: () => {
            instance.zoomTo(0, 0, 1);
            instance.moveTo(0, 0);
            instance.zoomAbs(0, 0, 1);
            return true;
        }
    });
    chartPreviewInstances.set(id, instance);
    return true;
}
export function disposeChartPreview(id) {
    pendingChartPreviews.get(id)?.();
    chartPreviewInstances.get(id)?.dispose();
    chartPreviewInstances.delete(id);
}
