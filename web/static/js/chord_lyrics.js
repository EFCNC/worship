(function () {
    const containers = new Set();
    const measureElement = document.createElement('span');

    Object.assign(measureElement.style, {
        position: 'fixed',
        left: '-10000px',
        top: '0',
        display: 'inline-block',
        width: 'max-content',
        whiteSpace: 'nowrap',
        visibility: 'hidden',
        lineHeight: '1',
        pointerEvents: 'none'
    });

    function chordWidth(chunk) {
        const chord = chunk.dataset.chord || '';
        if (!chord) return 0;

        const style = window.getComputedStyle(chunk, '::before');
        measureElement.style.font = style.font;
        measureElement.style.letterSpacing = style.letterSpacing;
        measureElement.style.textTransform = style.textTransform;
        measureElement.style.padding = style.padding;
        measureElement.style.border = style.border;
        measureElement.style.boxSizing = style.boxSizing;
        measureElement.textContent = chord;

        return measureElement.getBoundingClientRect().width;
    }

    function adjustChordSpacing(container) {
        if (!(container instanceof Element)) return;

        containers.add(container);
        const chunks = [...container.querySelectorAll('span.chunk')];
        chunks.forEach(chunk => chunk.style.removeProperty('--chord-reserve'));
        if (chunks.length < 2) return;

        if (!measureElement.isConnected) document.body.appendChild(measureElement);

        const rows = new Map();
        for (const chunk of chunks) {
            const rect = chunk.getClientRects()[0];
            if (!rect) continue;

            let parentRows = rows.get(chunk.parentElement);
            if (!parentRows) {
                parentRows = [];
                rows.set(chunk.parentElement, parentRows);
            }

            let row = parentRows.find(candidate => Math.abs(candidate.top - rect.top) < 1);
            if (!row) {
                row = { top: rect.top, chunks: [] };
                parentRows.push(row);
            }
            row.chunks.push({ chunk, left: rect.left, width: chordWidth(chunk) });
        }

        for (const parentRows of rows.values()) {
            for (const row of parentRows) {
                for (let index = 0; index < row.chunks.length - 1; index++) {
                    const current = row.chunks[index];
                    const next = row.chunks[index + 1];
                    const reserve = current.width + 2 - (next.left - current.left);
                    if (reserve > 0) {
                        current.chunk.style.setProperty('--chord-reserve', `${reserve}px`);
                    }
                }
            }
        }
    }

    window.adjustChordSpacing = adjustChordSpacing;
    window.addEventListener('resize', () => {
        for (const container of containers) adjustChordSpacing(container);
    });
})();
