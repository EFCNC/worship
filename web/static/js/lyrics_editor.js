/*
lyrics_editor.js: the song lyrics editor shared by the presenter and admin pages.
Load after presentation.js; it uses that file's `slides` and `update_json`.

    LyricsEditor.open(sectionIndex, { onSaved: function() { ...redraw the page... } });
*/
var LyricsEditor = (function() {
    var root = null;
    var state = null;
    var guard = null;

    var css = [
        '#lyrics_editor{position:fixed;inset:0;z-index:1000;display:grid;align-items:start;justify-items:center;',
        'padding:16px;background:rgba(0,0,0,.72);color:#f5f7fa;font:14px/1.45 system-ui,-apple-system,sans-serif;text-align:left}',
        '#lyrics_editor[hidden]{display:none}',
        '#lyrics_editor *{box-sizing:border-box}',
        '#lyrics_editor .le-dialog{width:min(1080px,100%);max-height:94vh;max-height:94dvh;overflow:auto;padding:16px;',
        'background:#17191c;border:1px solid #4a5360;border-radius:10px;outline:0}',
        '#lyrics_editor h2{margin:0 0 6px;padding:0;color:#f5f7fa;font:700 21px/1.3 system-ui,sans-serif;text-transform:none}',
        '#lyrics_editor p{margin:0;color:#9aa1ab;font-size:12px}',
        '#lyrics_editor .le-tools{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:12px 0;color:#9aa1ab}',
        '#lyrics_editor [hidden]{display:none!important}',
        '#lyrics_editor button:not(.dc-x):not(.dc-choice){width:auto;min-width:34px;margin:0;padding:6px 12px;border:1px solid #343941;border-radius:5px;',
        'background:#101215;color:#fff;font:inherit;cursor:pointer}',
        '#lyrics_editor .le-fields{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(320px,100%),1fr));',
        'align-items:start;gap:0 12px}',
        '#lyrics_editor label{display:block;min-width:0;margin:12px 0 0;color:#9aa1ab;font-weight:400}',
        '#lyrics_editor .le-origin{color:#69d6ff}',
        '#lyrics_editor .le-region{color:#ffd166}',
        '#lyrics_editor .le-box{position:relative;margin-top:5px}',
        '#lyrics_editor .le-origin .le-box{border-left:3px solid #69d6ff}',
        '#lyrics_editor .le-region .le-box{border-left:3px solid #ffd166}',
        /* The coloured text is a <pre> under a transparent textarea, so both must measure identically */
        '#lyrics_editor pre,#lyrics_editor textarea{width:100%;min-height:120px;margin:0;padding:9px;',
        'border:1px solid #343941;border-radius:6px;font:14px/1.55 Consolas,Monaco,monospace;letter-spacing:normal;',
        'text-align:left;text-transform:none;white-space:pre;word-break:normal;overflow-wrap:normal;box-shadow:none}',
        '#lyrics_editor pre{position:absolute;inset:0;overflow:hidden;max-height:none;background:#101215;color:#fff;pointer-events:none}',
        '#lyrics_editor textarea{position:relative;display:block;overflow-x:auto;overflow-y:hidden;resize:none;background:transparent;',
        'color:transparent;caret-color:#fff}',
        '#lyrics_editor textarea:focus{outline:1px solid #6d7784}',
        '#lyrics_editor .hl-verse{color:#3182ce;font-weight:700}',
        '#lyrics_editor .hl-prechorus{color:#d69e2e;font-weight:700}',
        '#lyrics_editor .hl-chorus{color:#38a169;font-weight:700}',
        '#lyrics_editor .hl-postchorus{color:#805ad5;font-weight:700}',
        '#lyrics_editor .hl-bridge{color:#e53e3e;font-weight:700}',
        '#lyrics_editor .hl-break{color:#718096;font-weight:700}',
        '#lyrics_editor .hl-break-hint{color:#a0aec0;font-style:italic;font-weight:400}',
        '#lyrics_editor .le-actions{display:flex;justify-content:flex-end;gap:8px;margin-top:14px}',
        '#lyrics_editor #lyrics_cancel{border-color:#59616c;background:#262b32}',
        '#lyrics_editor button:hover{transform:none;transition:none}',
        '#lyrics_editor .le-tabs{display:flex;gap:4px;margin-top:12px;border-bottom:1px solid #343941}',
        '#lyrics_editor .le-tabs button.le-tab{border:0;border-bottom:2px solid transparent;border-radius:0;background:transparent;color:#9aa1ab}',
        '#lyrics_editor .le-tabs button[aria-selected="true"]{border-bottom-color:#00dfbd;color:#fff}',
        '#lyrics_editor .le-row{display:flex;align-items:center;gap:8px;margin-bottom:6px;padding:6px 8px;',
        'border:1px solid #343941;border-radius:7px;background:#202329}',
        '#lyrics_editor .le-row.is-dragging{border-color:#00dfbd;opacity:.4}',
        '#lyrics_editor .reorder-handle{padding:4px 8px;color:#9aa1ab;cursor:grab;touch-action:none}',
        '#lyrics_editor .le-name{flex:1;min-width:0;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}',
        '#lyrics_editor .le-add{display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin-bottom:12px;color:#9aa1ab}',
        '#lyrics_editor #lyrics_save{border-color:#087c6b;background:#15312d;color:#00dfbd;font-weight:700}'
    ].join('');

    var markup =
        '<div class="le-dialog" role="dialog" aria-modal="true" aria-labelledby="lyrics_editor_title" tabindex="-1">' +
            '<h2 id="lyrics_editor_title">Edit presentation lyrics</h2>' +
            '<p>Lyric content edits apply to this service only. Sequence order changes will be synced with the song planner (unless a new custom section is created).</p>' +
            '<div class="le-tabs" role="tablist">' +
                '<button type="button" role="tab" class="le-tab" data-tab="content">Content</button>' +
                '<button type="button" role="tab" class="le-tab" data-tab="arrange">Arrange</button>' +
            '</div>' +
            '<div class="le-tools">' +
                '<span id="lyrics_format">Format lines per slide ' +
                    '<button type="button" data-lines="1">1</button> ' +
                    '<button type="button" data-lines="2">2</button> ' +
                    '<button type="button" data-lines="3">3</button> ' +
                    '<button type="button" data-lines="4">4</button>' +
                '</span>' +
                '<button id="lyrics_restore" type="button">Restore original</button>' +
            '</div>' +
            '<div class="le-fields" id="lyrics_fields"></div>' +
            '<div id="lyrics_arrange">' +
                '<div class="le-add" id="lyrics_sections"></div>' +
                '<div id="lyrics_sequence"></div>' +
            '</div>' +
            '<div class="le-actions">' +
                '<button id="lyrics_cancel" type="button">Cancel</button>' +
                '<button id="lyrics_save" type="button">Save</button>' +
            '</div>' +
        '</div>';

    function escapeHtml(value) {
        return String(value || '').replace(/[&<>"']/g, function(character) {
            return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[character];
        });
    }

    function plainText(value) {
        var element = document.createElement('div');
        element.innerHTML = String(value || '').replace(/<br\s*\/?>/gi, '\n');
        return (element.textContent || '').replace(/\s+\n/g, '\n').trim();
    }

    /* ---- Languages ------------------------------------------------------ */

    function songLanguages(slide) {
        return Array.isArray(slide.lang) ? slide.lang : (slide.lang ? [slide.lang] : []);
    }

    // The field a language is read from, matching get_song_lyrics() in presentation.js
    function languageKey(item, language) {
        var base = language.split('-')[0];
        if (typeof item[language] === 'string') {
            return language;
        }
        return typeof item[base] === 'string' ? base : language;
    }

    // One key per text box, in the order the slide shows its languages
    function editorKeys(slide) {
        var first = lyricItems(slide)[0] || {};
        if (first.manual) {
            return ['origin_text', 'region_text'];
        }
        var languages = songLanguages(slide);
        var keys = [];
        languages.forEach(function(language) {
            var key = languageKey(first, language);
            if (keys.indexOf(key) === -1) {
                keys.push(key);
            }
        });
        Object.keys(first).forEach(function(key) {
            var skip = ['name', 'manual', 'original'].indexOf(key) !== -1 ||
                // Left behind by the old admin inline editing; songs with languages never show them
                (languages.length && (key === 'origin_text' || key === 'region_text')) ||
                languages.indexOf(key) !== -1;
            if (!skip && keys.indexOf(key) === -1 && typeof first[key] === 'string') {
                keys.push(key);
            }
        });
        return keys;
    }

    // Custom pages added to a song (a Bible passage, say) are not part of its lyrics
    function lyricItems(slide) {
        var items = slide.content || [];
        var allManual = items.every(function(item) { return item.manual; });
        return items.filter(function(item) { return allManual || !item.manual; });
    }

    function fullSongText(items, key) {
        return items.map(function(item) {
            var name = item.name ? '[' + item.name + ']\n' : '';
            return name + plainText(item[key] || '');
        }).join('\n\n');
    }

    // Keeps the pre-edit lyrics on the first section so they can be restored
    function keepOriginal(slide) {
        var items = lyricItems(slide);
        if (!items.length || slide.content.some(function(item) { return item.original; })) {
            return;
        }
        var original = {};
        editorKeys(slide).forEach(function(key) {
            original[key] = fullSongText(items, key);
        });
        slide.content[0].original = original;
    }

    /* ---- Line breaks ---------------------------------------------------- */

    // Replaces the "-" lines so every verse or chorus breaks after `size` lines
    function breakEvery(text, size) {
        var lines = text.replace(/\r/g, '').split('\n');
        var hasMarkers = lines.some(function(line) { return /^\s*\[[^\]]+\]\s*$/.test(line); });
        var count = 0;
        var result = [];
        lines.forEach(function(line) {
            if (/^\s*-\s*$/.test(line)) {
                return;
            }
            if (/^\s*\[[^\]]+\]\s*$/.test(line) || (!hasMarkers && !line.trim())) {
                count = 0;
            } else if (line.trim()) {
                if (count && count % size === 0) {
                    result.push('-');
                }
                count++;
            }
            result.push(line);
        });
        return result.join('\n');
    }

    // Line numbers on each slide page, split the way split_song_lines() does it
    function pageLines(lines, fragment) {
        var pages = [];
        var page = [];
        lines.forEach(function(line, index) {
            if (!line) {
                return;
            }
            if (line.trim() === '-') {
                if (!fragment && page.length) {
                    pages.push(page);
                    page = [];
                }
                return;
            }
            page.push(index);
            if (fragment && page.length === fragment) {
                pages.push(page);
                page = [];
            }
        });
        if (page.length) {
            pages.push(page);
        }
        return pages;
    }

    // Swaps one page's lines for new text, leaving breaks and other pages alone
    function replacePage(stored, fragment, pageIndex, text) {
        var lines = String(stored || '').replace(/\r/g, '').split('\n');
        var pages = pageLines(lines, fragment);
        var added = text.split('\n').filter(function(line) { return line.trim(); });
        var page = pages[pageIndex];
        if (!page) {
            if (!added.length) {
                return stored;
            }
            return (pages.length ? lines.concat('-', added) : added).join('\n');
        }
        var result = [];
        lines.forEach(function(line, index) {
            if (index === page[0]) {
                result.push.apply(result, added);
            }
            if (page.indexOf(index) === -1) {
                result.push(line);
            }
        });
        return result.join('\n');
    }

    function pageTexts(stored, fragment) {
        var lines = String(stored || '').replace(/\r/g, '').split('\n');
        return pageLines(lines, fragment).map(function(page) {
            return page.map(function(index) { return lines[index]; }).join('\n');
        });
    }

    /* ---- Text boxes ----------------------------------------------------- */

    function highlight(text) {
        var classes = {
            verse: 'hl-verse', chorus: 'hl-chorus', bridge: 'hl-bridge',
            'pre-chorus': 'hl-prechorus', prechorus: 'hl-prechorus',
            'post-chorus': 'hl-postchorus', postchorus: 'hl-postchorus'
        };
        var escaped = escapeHtml(text);
        escaped = escaped.replace(/\[([^\]]+)\]/g, function(match, tag) {
            var baseTag = tag.toLowerCase().trim().replace(/\s*\d+$/, '');
            return '<span class="' + (classes[baseTag] || 'hl-verse') + '">[' + tag + ']</span>';
        });
        escaped = escaped.replace(/^-(?=\n|$)/gm,
            '<span class="hl-break">-</span><span class="hl-break-hint"> (split slide)</span>');
        return escaped.endsWith('\n') ? escaped + ' ' : escaped;
    }

    function resize(textarea) {
        textarea.style.height = 'auto';
        // Add room for the borders and the sideways scrollbar, so no line is covered
        textarea.style.height =
            textarea.scrollHeight + textarea.offsetHeight - textarea.clientHeight + 'px';
        textarea.parentElement.querySelector('pre').innerHTML = highlight(textarea.value);
        followScroll(textarea);
    }

    // The coloured text underneath scrolls with the text box
    function followScroll(textarea) {
        textarea.parentElement.querySelector('pre').scrollLeft = textarea.scrollLeft;
    }

    function textareas() {
        return root.querySelectorAll('textarea');
    }

    function setText(change) {
        textareas().forEach(function(textarea) {
            textarea.value = change(textarea);
            resize(textarea);
        });
    }

    /* ---- Keeping "-" lines in step across languages ---------------------- */

    // Gives every line a "section:lyric lines so far" position
    function walkLines(text, visit) {
        var section = 0;
        var count = 0;
        text.split('\n').forEach(function(line) {
            var type = /^\s*\[[^\]]+\]\s*$/.test(line) ? 'marker' :
                /^\s*-\s*$/.test(line) ? 'break' : line.trim() ? 'lyric' : 'blank';
            if (type === 'marker') {
                section++;
                count = 0;
            } else if (type === 'lyric') {
                count++;
            }
            visit(line, type, section + ':' + count);
        });
    }

    function readBreaks(text) {
        var breaks = [];
        var lyrics = [];
        walkLines(text, function(line, type, position) {
            if (type === 'break') {
                breaks.push(position);
            } else if (type === 'lyric') {
                lyrics.push(position);
            }
        });
        return { breaks: breaks, shape: lyrics.join() };
    }

    function editBreaks(text, added, removed) {
        var existing = readBreaks(text).breaks;
        var result = [];
        walkLines(text, function(line, type, position) {
            if (type === 'break' && removed.indexOf(position) !== -1) {
                return;
            }
            result.push(line);
            if (type === 'lyric' && added.indexOf(position) !== -1 &&
                    existing.indexOf(position) === -1) {
                result.push('-');
            }
        });
        return result.join('\n');
    }

    function syncBreaks(source) {
        var before = readBreaks(source.dataset.previous || '');
        var after = readBreaks(source.value);
        // Only when the lyric lines are unchanged, so that just the breaks moved
        if (state.manual || before.shape !== after.shape) {
            return;
        }
        var added = after.breaks.filter(function(p) { return before.breaks.indexOf(p) === -1; });
        var removed = before.breaks.filter(function(p) { return after.breaks.indexOf(p) === -1; });
        if (!added.length && !removed.length) {
            return;
        }
        textareas().forEach(function(textarea) {
            if (textarea !== source) {
                textarea.value = editBreaks(textarea.value, added, removed);
                resize(textarea);
            }
        });
    }

    /* ---- Sections and their playing order -------------------------------- */

    // "chorus 1#0": the name, and which of the same-named sections it is
    function sectionKeys(items) {
        return items.map(function(item, index) {
            var earlier = items.slice(0, index).filter(function(other) {
                return other.name === item.name;
            });
            return item.name + '#' + earlier.length;
        });
    }

    // Shows each distinct section once and remembers the order they are sung in.
    // state.sequence holds section keys, and numbers for custom pages.
    function showSections(items, fragment) {
        var keys = Array.from(textareas()).map(function(t) { return t.dataset.key; });
        var unique = [];
        var found = {};
        state.sequence = items.map(function(item) {
            var text = JSON.stringify([item.name].concat(keys.map(function(key) {
                return plainText(item[key]);
            })));
            if (!found[text]) {
                unique.push(item);
                found[text] = sectionKeys(unique)[unique.length - 1];
            }
            return found[text];
        });
        state.pages.forEach(function(page, index) {
            state.sequence.splice(page.at, 0, index);
        });
        state.sections = sectionKeys(unique);
        setText(function(textarea) {
            var text = fullSongText(unique, textarea.dataset.key);
            return fragment ? breakEvery(text, fragment) : text;
        });
        return unique;
    }

    function currentBlocks() {
        return parseFullSong(textareas()[0].value, state.items);
    }

    // Follows sections that were renamed, added or deleted in the Content tab
    function updateSequence(keys) {
        var old = state.sections;
        var renamed = {};
        old.forEach(function(key, index) {
            if (keys.indexOf(key) === -1 && keys[index] && old.indexOf(keys[index]) === -1) {
                renamed[key] = keys[index];
            }
        });
        state.sequence = state.sequence.map(function(key) {
            if (typeof key === 'number') {
                return key;
            }
            return renamed[key] || (keys.indexOf(key) === -1 ? null : key);
        }).filter(function(key) { return key !== null; });
        keys.forEach(function(key) {
            if (old.indexOf(key) === -1 && Object.values(renamed).indexOf(key) === -1) {
                state.sequence.push(key);
            }
        });
        state.sections = keys;
    }

    function sectionName(name) {
        var parts = name.match(/^(.*?)( \d+)?$/);
        var canonical = parts[1].toLowerCase().replace('-', '');
        var rules = typeof SongSequence === 'undefined' ? [] : SongSequence.rules;
        var rule = rules.find(function(item) { return item.canonical === canonical; });
        return rule ? rule.label + (parts[2] || '') : name;
    }

    function sectionLabel(key) {
        if (typeof key === 'number') {
            return state.pages[key].item.name || 'Custom page';
        }
        var split = key.lastIndexOf('#');
        var version = Number(key.slice(split + 1));
        return sectionName(key.slice(0, split)) +
            (version ? ' (version ' + (version + 1) + ')' : '');
    }

    function renderArrange() {
        var keys = sectionKeys(currentBlocks());
        updateSequence(keys);
        root.querySelector('#lyrics_sequence').innerHTML = state.sequence.map(function(key, index) {
            return '<div class="le-row" data-index="' + index + '">' +
                '<span class="reorder-handle" title="Drag to reorder">&#9776;</span>' +
                '<span class="le-name">' + escapeHtml(sectionLabel(key)) + '</span>' +
                '<button type="button" data-move="-1" aria-label="Move up">&uarr;</button>' +
                '<button type="button" data-move="1" aria-label="Move down">&darr;</button>' +
                '<button type="button" data-remove aria-label="Remove"' +
                    (state.sequence.length === 1 ? ' disabled' : '') + '>&times;</button>' +
            '</div>';
        }).join('');
        root.querySelector('#lyrics_sections').innerHTML = 'Add ' + keys.map(function(key, index) {
            return '<button type="button" data-append="' + index + '">+ ' +
                escapeHtml(sectionLabel(key)) + '</button>';
        }).join('');
    }

    function moveEntry(from, to) {
        if (to >= 0 && to < state.sequence.length) {
            state.sequence.splice(to, 0, state.sequence.splice(from, 1)[0]);
        }
        renderArrange();
    }

    function showTab(name) {
        var arrange = name === 'arrange';
        state.tab = name;
        root.querySelectorAll('.le-tab').forEach(function(tab) {
            tab.setAttribute('aria-selected', String(tab.dataset.tab === name));
        });
        root.querySelector('#lyrics_fields').hidden = arrange;
        root.querySelector('#lyrics_arrange').hidden = !arrange;
        root.querySelector('#lyrics_format').hidden = arrange || state.manual;
        if (arrange) {
            renderArrange();
        } else {
            // Text boxes cannot be measured while hidden
            textareas().forEach(resize);
        }
    }

    function restoreOriginal() {
        var items = [];
        textareas().forEach(function(textarea) {
            parseFullSong(textarea.dataset.original, state.items).forEach(function(block, index) {
                items[index] = items[index] || { name: block.name };
                items[index][textarea.dataset.key] = block.text;
            });
        });
        showSections(items, 0);
        showTab(state.tab);
    }

    var sortableUrl = 'https://cdn.jsdelivr.net/npm/sortablejs@1.15.2/Sortable.min.js';
    var sortableLoading = null;

    function loadSortable() {
        if (typeof Sortable !== 'undefined') {
            return Promise.resolve();
        }
        sortableLoading = sortableLoading || new Promise(function(resolve, reject) {
            var script = document.createElement('script');
            script.src = sortableUrl;
            script.onload = resolve;
            script.onerror = reject;
            document.head.appendChild(script);
        });
        return sortableLoading;
    }

    // Drag rows by their .reorder-handle, with mouse or touch
    function dragToReorder(list, onDrop) {
        loadSortable().then(function() {
            Sortable.create(list, {
                handle: '.reorder-handle',
                animation: 150,
                ghostClass: 'is-dragging',
                // The same drag on every device: the row follows the pointer
                forceFallback: true,
                onEnd: function(event) { onDrop(event.oldIndex, event.newIndex); }
            });
        }).catch(function(error) {
            console.warn('Dragging is off because SortableJS did not load. The arrows still work.', error);
        });
    }

    /* ---- Keeping songs.html's sequence in step --------------------------- */

    // The reverse of the section names parse_lyrics_for_slides() builds
    var shortNames = {
        verse: 'v', prechorus: 'pre', chorus: 'c', bridge: 'b', tag: 'tag', intro: 'in',
        outro: 'out', postchorus: 'post', vamp: 'vamp', interlude: 'inter', instrumental: 'inst'
    };

    function sequenceOf(slide) {
        return lyricItems(slide).map(function(item) {
            var parts = String(item.name || '').match(/^(.*?)(?: (\d+))?$/);
            return (shortNames[parts[1]] || parts[1]) + (parts[2] || '');
        });
    }

    function languageCodes(value) {
        var values = Array.isArray(value) ? value : String(value || '').split(',');
        return Array.from(new Set(values.map(function(code) {
            return String(code).trim();
        }).filter(Boolean)));
    }

    // The same fields songs.html sends when it saves an arrangement
    function plannerEntry(song, index) {
        var order = song.language_version_order;
        if (song.type === 'song') {
            var languages = languageCodes(song.lang);
            var weekly = languageCodes(order);
            order = weekly.length ?
                weekly.filter(function(code) { return languages.indexOf(code) !== -1; }) :
                languages.slice(0, 2);
        }
        return {
            song_order: index + 1,
            type: song.type,
            song_id: song.id,
            sequence: song.alt_sequence,
            notes: song.notes,
            transpose: String(song.transpose || 0),
            scheduled_date: song.date,
            language_version_order: order
        };
    }

    // The planner saves every song at once, so read them all and change just this one
    function saveSequence(songId, occurrence, sequence) {
        var url = '/API/worship/' + w_id;
        fetch(url + '/preview').then(function(response) {
            return response.json();
        }).then(function(songs) {
            // Never post a partial list: it would replace the whole arrangement
            var complete = Array.isArray(songs) && songs.every(function(song) {
                return ['id', 'type', 'date', 'alt_sequence'].every(function(field) {
                    return field in song;
                });
            });
            var matches = complete ? songs.filter(function(song) {
                return song.type === 'song' && String(song.id) === String(songId);
            }) : [];
            if (!matches[occurrence]) {
                throw new Error('This song could not be found in the planner.');
            }
            matches[occurrence].alt_sequence = sequence;
            return fetch(url + '/edit', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(songs.map(plannerEntry))
            }).then(function(response) {
                if (!response.ok) {
                    throw new Error('The server rejected the new order.');
                }
            });
        }).catch(function(error) {
            window.alert('The slides were saved, but the song planner was not updated. ' + error.message);
        });
    }

    // Returns what to do after saving, if the order of sections changed
    function plannerUpdate(slide, before) {
        var after = sequenceOf(slide);
        if (slide.id === -1 || state.manual || after.join() === before.join()) {
            return null;
        }
        // A section added or renamed here has no lyrics in the song library
        if (after.some(function(token) { return before.indexOf(token) === -1; })) {
            window.alert('The song planner keeps its old order, because a section was added or renamed.');
            return null;
        }
        var occurrence = slides.slice(0, slides.indexOf(slide)).filter(function(other) {
            return other.type === 'song' && other.id === slide.id;
        }).length;
        return function() { saveSequence(slide.id, occurrence, after.join(',')); };
    }

    /* ---- Saving --------------------------------------------------------- */

    function parseFullSong(text, originalItems) {
        var lines = text.replace(/\r/g, '').split('\n');
        var blocks = [];
        var currentName = null;
        var currentLines = [];
        var sawMarker = false;

        function flush() {
            if (currentName !== null || currentLines.length) {
                blocks.push({ name: currentName, text: currentLines.join('\n').trim() });
            }
            currentName = null;
            currentLines = [];
        }

        lines.forEach(function(line) {
            var marker = line.match(/^\s*\[([^\]]+)\]\s*$/);
            if (marker) {
                sawMarker = true;
                flush();
                currentName = marker[1];
            } else {
                currentLines.push(line);
            }
        });
        flush();

        if (!sawMarker) {
            blocks = text.replace(/\r/g, '').split(/\n\s*\n/)
                .map(function(block) { return { name: null, text: block.trim() }; })
                .filter(function(block) { return block.text; });
        }

        return blocks.map(function(block, index) {
            var original = originalItems[index];
            return {
                name: block.name || (original && original.name) || 'lyrics-' + (index + 1),
                text: block.text
            };
        });
    }

    // Repeated sections (chorus 1 twice) are matched in order
    function matchingItem(items, blocks, index) {
        var name = blocks[index].name;
        var earlier = blocks.slice(0, index).filter(function(block) {
            return block.name === name;
        }).length;
        return items.filter(function(item) { return item.name === name; })[earlier];
    }

    // The lyrics as they stand, to notice edits made on another screen
    function lyricsSignature(slide) {
        return editorKeys(slide).sort().map(function(key) {
            return key + '=' + fullSongText(slide.content || [], key);
        }).join('\n');
    }

    // Another screen may have reordered or removed sections while the editor was open
    function findSlide() {
        function same(slide) {
            return slide && slide.id === state.id && slide.title === state.title;
        }
        return same(slides[state.sectionIndex]) ? slides[state.sectionIndex] : slides.find(same);
    }

    function save() {
        var slide = findSlide();
        if (!slide) {
            window.alert('This song is no longer in the service, so it was not saved.');
            return;
        }
        if (lyricsSignature(slide) !== state.signature && !window.confirm(
                'This song was changed on another screen. Save anyway and replace those changes?')) {
            return;
        }
        var before = sequenceOf(slide);
        var originalItems = state.items;
        var isManual = state.manual;
        var nextItems = null;
        var original = {};

        function write(item, key, text) {
            item[key] = isManual ? text.replace(/\n/g, '<br/>') : text;
        }

        textareas().forEach(function(textarea) {
            var key = textarea.dataset.key;
            var blocks = parseFullSong(textarea.value, originalItems);
            original[key] = textarea.dataset.original;
            if (!nextItems) {
                nextItems = blocks.map(function(block, index) {
                    var item = Object.assign({},
                        matchingItem(originalItems, blocks, index), { name: block.name });
                    if (isManual) {
                        item.manual = true;
                    }
                    write(item, key, block.text);
                    return item;
                });
                return;
            }
            blocks.forEach(function(block, index) {
                var item = matchingItem(nextItems, blocks, index);
                if (!item) {
                    item = { name: block.name };
                    if (isManual) {
                        item.manual = true;
                    }
                    nextItems.push(item);
                }
                write(item, key, block.text);
            });
        });

        var keys = sectionKeys(nextItems);
        updateSequence(keys);
        slide.content = state.sequence.map(function(key) {
            return typeof key === 'number' ?
                state.pages[key].item : Object.assign({}, nextItems[keys.indexOf(key)]);
        });
        slide.content.forEach(function(item) { delete item.original; });
        if (slide.content.length) {
            slide.content[0].original = original;
        }
        // The "-" lines now say where slides split
        slide.style = slide.style || {};
        slide.style.fragment = 0;
        delete slide.lines_per_slide;
        delete slide.default_lyrics;

        var onSaved = state.onSaved;
        var updatePlanner = plannerUpdate(slide, before);
        close();
        update_json(false, {
            success: function() {
                if (updatePlanner) {
                    updatePlanner();
                }
                onSaved();
            }
        });
    }

    /* ---- Dialog --------------------------------------------------------- */

    function close() {
        root.hidden = true;
        guard.reset();
        state = null;
    }

    function hasChanges() {
        return state.sequence.join() !== state.openedSequence ||
            Array.from(textareas()).some(function(textarea) {
                return textarea.value !== textarea.dataset.opened;
            });
    }

    function build() {
        var style = document.createElement('style');
        style.textContent = css;
        document.head.appendChild(style);
        root = document.createElement('div');
        root.id = 'lyrics_editor';
        root.hidden = true;
        root.innerHTML = markup;
        document.body.appendChild(root);

        root.querySelectorAll('[data-lines]').forEach(function(button) {
            button.addEventListener('click', function() {
                setText(function(textarea) {
                    return breakEvery(textarea.value, Number(button.dataset.lines));
                });
            });
        });
        root.querySelector('#lyrics_restore').addEventListener('click', restoreOriginal);
        dragToReorder(root.querySelector('#lyrics_sequence'), moveEntry);
        root.addEventListener('click', function(event) {
            var button = event.target.closest('button');
            if (!button || !state) {
                return;
            }
            var row = button.closest('.le-row');
            var index = row ? Number(row.dataset.index) : 0;
            if (button.dataset.tab) {
                showTab(button.dataset.tab);
            } else if (button.dataset.move) {
                moveEntry(index, index + Number(button.dataset.move));
            } else if (button.hasAttribute('data-remove')) {
                state.sequence.splice(index, 1);
                renderArrange();
            } else if (button.dataset.append) {
                state.sequence.push(state.sections[Number(button.dataset.append)]);
                renderArrange();
            }
        });
        root.querySelector('#lyrics_save').addEventListener('click', save);
        guard = DialogClose.attach(root, {
            panel: root.querySelector('.le-dialog'),
            close: close,
            isDirty: hasChanges
        });
        root.querySelector('#lyrics_cancel').addEventListener('click', guard.request);
        // Arrow keys, space and so on must not move the slides behind the editor
        root.addEventListener('keydown', function(event) {
            event.stopPropagation();
        });
        window.addEventListener('resize', function() {
            if (state) {
                textareas().forEach(resize);
            }
        });
    }

    function open(sectionIndex, options) {
        var slide = slides[sectionIndex];
        if (!slide || slide.type !== 'song') {
            return;
        }
        if (!root) {
            build();
        }
        state = {
            sectionIndex: sectionIndex,
            id: slide.id,
            title: slide.title,
            signature: lyricsSignature(slide),
            onSaved: (options && options.onSaved) || function() {}
        };

        var items = lyricItems(slide);
        state.manual = Boolean(items[0] && items[0].manual);
        state.pages = (slide.content || []).map(function(item, at) {
            return { item: item, at: at };
        }).filter(function(page) { return items.indexOf(page.item) === -1; });
        var fragment = Number(slide.style && slide.style.fragment) || 0;
        var stored = (slide.content || []).find(function(item) { return item.original; });
        var original = (stored && stored.original) || slide.default_lyrics || {};

        var fields = root.querySelector('#lyrics_fields');
        fields.replaceChildren();
        editorKeys(slide).forEach(function(key) {
            var label = document.createElement('label');
            label.className = key === 'origin_text' || key.indexOf('zh') === 0 ? 'le-origin' :
                key === 'region_text' || key.indexOf('en') === 0 ? 'le-region' : '';
            label.textContent = key === 'origin_text' ? 'Chinese / primary' :
                key === 'region_text' ? 'English / secondary' : key;
            var box = document.createElement('div');
            box.className = 'le-box';
            var shadow = document.createElement('pre');
            shadow.setAttribute('aria-hidden', 'true');
            var textarea = document.createElement('textarea');
            textarea.dataset.key = key;
            textarea.spellcheck = false;
            textarea.wrap = 'off';
            textarea.addEventListener('scroll', function() { followScroll(textarea); });
            textarea.dataset.original = typeof original[key] === 'string' ?
                original[key] : fullSongText(items, key);
            textarea.addEventListener('beforeinput', function() {
                textarea.dataset.previous = textarea.value;
            });
            textarea.addEventListener('input', function() {
                syncBreaks(textarea);
                resize(textarea);
            });
            box.append(shadow, textarea);
            label.appendChild(box);
            fields.appendChild(label);
        });

        // Songs saved with a fragment number show the breaks that number produces
        state.items = showSections(items, state.manual ? 0 : fragment);
        textareas().forEach(function(textarea) { textarea.dataset.opened = textarea.value; });
        state.openedSequence = state.sequence.join();

        root.hidden = false;
        showTab('content');
        root.querySelector('.le-dialog').scrollTop = 0;
        var firstTextarea = root.querySelector('textarea');
        if (firstTextarea) {
            firstTextarea.focus({ preventScroll: true });
        }
    }

    return {
        open: open,
        keepOriginal: keepOriginal,
        dragToReorder: dragToReorder,
        languageKey: languageKey,
        replacePage: replacePage,
        pageTexts: pageTexts
    };
})();