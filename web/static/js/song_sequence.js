// The one place that defines section names and sequence codes.
// parser.py holds the same table: change both together.
const SongSequence = {
    rules: [
        { canonical: 'verse', prefix: 'v', label: 'Verse' },
        { canonical: 'chorus', prefix: 'c', label: 'Chorus' },
        { canonical: 'bridge', prefix: 'b', label: 'Bridge' },
        { canonical: 'pre-chorus', prefix: 'pre', label: 'Pre-Chorus' },
        { canonical: 'post-chorus', prefix: 'post', label: 'Post-Chorus' },
        { canonical: 'tag', prefix: 'tag', label: 'Tag' },
        { canonical: 'vamp', prefix: 'vamp', label: 'Vamp' },
        { canonical: 'intro', prefix: 'in', label: 'Intro' },
        { canonical: 'outro', prefix: 'out', label: 'Outro' },
        { canonical: 'interlude', prefix: 'inter', label: 'Interlude' },
        { canonical: 'instrumental', prefix: 'inst', label: 'Instrumental' }
    ],

    ruleFor(sectionName) {
        return this.rules.find(item => item.canonical === sectionName) || null;
    },

    splitSequence(sequence) {
        return (sequence || '').split(',').map(token => token.trim()).filter(Boolean);
    },

    // sectionName is null when the token is not a valid code
    parseToken(rawToken) {
        if (!rawToken) return null;
        const match = rawToken.trim().match(/^([a-z]+)([1-9]\d*)?$/);
        const rule = match && this.rules.find(item => item.prefix === match[1]);
        if (!rule) return { tag: rawToken, sectionName: null, index: 0, displayHeader: rawToken };

        const number = match[2];
        return {
            tag: rawToken,
            sectionName: rule.canonical,
            index: number ? parseInt(number, 10) - 1 : 0,
            displayHeader: `${rule.label}${number ? ` ${number}` : ''}`
        };
    },

    getShortTag(sectionName, index, totalCount) {
        const rule = this.ruleFor(sectionName);
        if (!rule) return null;
        return totalCount > 1 ? `${rule.prefix}${index + 1}` : rule.prefix;
    },

    findSection(block, sectionName) {
        if (!block || !Array.isArray(block.lyrics) || !sectionName) return null;
        return block.lyrics.find(section => section.name === sectionName) || null;
    },

    // Exactly the entry asked for, or '' - never a different verse
    lineAt(block, sectionName, index, field = 'lyrics_text') {
        const section = this.findSection(block, sectionName);
        const lines = section && (section[field] || section.lyrics);
        return (Array.isArray(lines) && lines[index]) || '';
    },

    // Every section that has lyrics in at least one language
    getOptions(content) {
        const found = new Map();
        (content || []).forEach(block => (block.lyrics || []).forEach(section => {
            if (!this.ruleFor(section.name)) return;
            (section.lyrics || []).forEach((text, index) => {
                if (!text || !text.trim()) return;
                if (!found.has(section.name)) found.set(section.name, new Set());
                found.get(section.name).add(index);
            });
        }));

        const options = [];
        found.forEach((indices, name) => {
            const sorted = [...indices].sort((a, b) => a - b);
            const total = sorted[sorted.length - 1] + 1;
            sorted.forEach(index => {
                const token = this.getShortTag(name, index, total);
                options.push({ token, name, label: this.parseToken(token).displayHeader });
            });
        });
        return options;
    },

    getLyricText(contentArray, sectionName, index, lang1Code, lang2Code) {
        if (!Array.isArray(contentArray) || contentArray.length === 0) {
            return { lang1: '', lang2: '' };
        }

        const primaryBlock = contentArray.find(block => block.lang === lang1Code) || contentArray[0];
        const secondaryBlock = contentArray.find(block => block.lang === lang2Code) ||
            (contentArray.length > 1 ? contentArray[1] : null);

        return {
            lang1: this.lineAt(primaryBlock, sectionName, index),
            lang2: this.lineAt(secondaryBlock, sectionName, index)
        };
    },

    parseSequence(rawSequence, primaryBlock, options = {}) {
        const { fullSequence = false } = options;
        const sequenceItems = [];
        const seenKeys = new Set();
        const tokens = this.splitSequence(rawSequence);

        if (tokens.length === 0) {
            for (const section of (primaryBlock && primaryBlock.lyrics) || []) {
                const lines = section.lyrics || [];
                lines.forEach((line, index) => {
                    if (!line || !line.trim()) return;
                    sequenceItems.push({
                        name: section.name,
                        index,
                        label: this.getDisplayLabel(section.name, section.name, index, lines.length)
                    });
                });
            }
            return sequenceItems;
        }

        for (const token of tokens) {
            const parsed = this.parseToken(token);
            const itemKey = parsed.sectionName ? `${parsed.sectionName}_${parsed.index}` : token;
            if (!fullSequence && seenKeys.has(itemKey)) continue;
            seenKeys.add(itemKey);

            const section = this.findSection(primaryBlock, parsed.sectionName);
            const count = section && Array.isArray(section.lyrics) ? section.lyrics.length : 1;
            sequenceItems.push({
                name: parsed.sectionName,
                index: parsed.index,
                label: this.getDisplayLabel(token, parsed.sectionName, parsed.index, count)
            });
        }

        return sequenceItems;
    },

    getDisplayLabel(rawToken, sectionName, index, totalCount) {
        const rule = this.ruleFor(sectionName);
        if (!rule) return rawToken;
        return totalCount > 1 || /\d+$/.test(rawToken) ? `${rule.label} ${index + 1}` : rule.label;
    }
};