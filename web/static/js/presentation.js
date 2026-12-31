/*
presentation.js: control worship slides
param: target div
*/

// Store worship set into object
let ratio = window.screen.width/window.screen.height;
let presentation;
let slides = [];
let pos = 0;
let order = 0;
let content_index = 0;
let msg = '';
let dynamic = '';
let key_change = 0;
let last_position = [-1, -1];
let background = [];
let mode = '';
let touchableElement;
let w_id;
let adding_slide = 0;
let slide_refreshed = false;
let presentationDisplayMode = 'normal';
const live_position_sender_id = window.crypto && typeof window.crypto.randomUUID === 'function' ?
    window.crypto.randomUUID() : Date.now().toString(36) + '-' + Math.random().toString(36).slice(2);
let live_position_sequence = 0;
let display_warning_timer = null;
const applied_live_position_sequences = new Map();
const live_position_channel = typeof BroadcastChannel === 'undefined' ?
    null : new BroadcastChannel('worship-live-position');

if (live_position_channel) {
    live_position_channel.addEventListener('message', function(event) {
        if (mode === 'view') {
            handle_presentation_response(event.data);
        }
    });
}

function send_admin_live_position() {
    const sequence = ++live_position_sequence;
    const message = {
        control_type: 'pos',
        pos: [pos, order],
        msg: msg,
        dynamic: dynamic,
        key: key_change,
        from: 'admin',
        sender_id: live_position_sender_id,
        sequence: sequence
    };
    if (live_position_channel) {
        live_position_channel.postMessage(message);
    }
    socket.emit('control', {
        type: 'pos',
        value: [pos, order],
        from: 'admin',
        sender_id: live_position_sender_id,
        sequence: sequence
    });
}

function is_new_live_position(data) {
    if (typeof data.sender_id !== 'string' || !Number.isSafeInteger(data.sequence)) {
        return true;
    }
    const lastSequence = applied_live_position_sequences.get(data.sender_id) || 0;
    if (data.sequence <= lastSequence) {
        return false;
    }
    applied_live_position_sequences.set(data.sender_id, data.sequence);
    return true;
}

function presentation_reveal_options(options) {
    return Object.assign({
        width: 1280,
        height: 720,
        margin: 0.04
    }, options || {});
}

function format_sequence_slide_label(name, groupIndex) {
    var label = name;
    if (!/\s\d+$/.test(label)) {
        label = label.replace(/(\D+)(\d.*)/, '$1 $2');
    }
    if (/\s\d+$/.test(label)) {
        return groupIndex ? label + '.' + groupIndex : label;
    }
    return groupIndex > 1 ? label + ' (Cont.)' : label;
}

    // Socket Server url
    let socket_url = window.location.host;
    let socket = io.connect(socket_url);

    const gamepad_directions = [
        { button: 12, action: 'up' },
        { button: 13, action: 'down' },
        { button: 14, action: 'left' },
        { button: 15, action: 'right' }
    ];
    let gamepad_buttons_pressed = new Set();

    function poll_gamepad_navigation() {
        if (typeof navigator.getGamepads === 'function' &&
                window.Reveal && typeof Reveal.isReady === 'function' && Reveal.isReady()) {
            const currentlyPressed = new Set();
            for (const gamepad of navigator.getGamepads()) {
                if (!gamepad) {
                    continue;
                }
                for (const direction of gamepad_directions) {
                    const button = gamepad.buttons[direction.button];
                    if (!button || !button.pressed) {
                        continue;
                    }
                    const buttonId = gamepad.index + ':' + direction.button;
                    currentlyPressed.add(buttonId);
                    if (!gamepad_buttons_pressed.has(buttonId)) {
                        Reveal[direction.action]();
                    }
                }
            }
            gamepad_buttons_pressed = currentlyPressed;
        } else {
            gamepad_buttons_pressed.clear();
        }
        window.requestAnimationFrame(poll_gamepad_navigation);
    }

    $(document).ready(function() {
        window.requestAnimationFrame(poll_gamepad_navigation);
    });

// init sharp and flat keys to be assigned to keys
let sharp = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
let flat = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"];
let keys = sharp;
let flat_keys = ["Db", "Eb", "F", "Ab", "Bb"];

// parse chord to different key by transpose number
function parse_chord(chord, diff) {
    //if (sharp.indexOf(chord)>=0) {
    if (flat_keys.indexOf(chord)>=0) {
        keys = flat;
    }
    diff = Number(diff);
    chord = chord.split('/');
    new_chord = []
    for(c in chord) {
        if(chord[c][1] == 'b' || chord[c][1] == '#') {
            pos_ = keys.indexOf(chord[c].substring(0,2))+diff
            if(pos_>= keys.length) {
                pos_ = pos_-keys.length;
            }
            else if(pos_<0) {
                pos_ = keys.length+pos_;
            }
        new_chord.push(keys[pos_]+chord[c].substring(2));
        chord[c] = chord[c].substring(0,2) + chord[c].substring(2);
        }
        else {
            pos_ = keys.indexOf(chord[c][0])+diff
            if(pos_>= keys.length) {
                pos_ = pos_-keys.length;
            }
            else if(pos_<0) {
                pos_ = keys.length+pos_;
            }
            new_chord.push(keys[pos_]+chord[c].substring(1));
            chord[c] = chord[c][0] + chord[c].substring(1);
        }
    }
    if(diff) {
        return new_chord.join('/');
    }
    return chord.join('/');
}

// Create buttons for pre-defined keys change
function get_transpose(init, transpose) {
    html = ''
    if (sharp.indexOf(init)>=0) {
        keys = sharp;
    }
    for (diff of transpose) {
        if (parseInt(diff) == 0) {
            continue;
        }
        key = keys.indexOf(init)+parseInt(diff);
        html += '<button name="transpose" title="Prepare to change to Key of ' + keys[key] + '" transpose="' + diff + '">Change Key to ' + keys[key] + '</button>';
    }
    return html;
}

function move_top(para) {
    let scrollTo = $('div.inner.present'); 
    let preview = $('.preview');

    if (scrollTo.length > 0 && preview.length > 0) {
        let base = preview.offset().top;
        preview.scrollTop(base);
        preview.scrollTop(scrollTo.offset().top - base);
    }
}

function save_slides() {
    var url = '/API/worship/' + w_id + '/edit';
    $.ajax({
        url: url,
        success: function(data) {
            alert('Slides Refreshed');
            socket.emit('reload');
            //window.location.reload();   // same admin page, whichever route it is served from
        },
        fail: function(data) {
            alert(data);
        }
    });
}

function show_data(pos) {
    data = slides[pos];
    // update admin/lead mode as well
    $('#slide_title').html(data.title);
    $('#slide_notes').html(data.notes)
    $('#top-left').html(data.title)
    if (mode == 'admin') {
        $('#fragment').empty();
        for(var i=0;i<=5;i++) {
            $('#fragment').append($('<option>', {
                value: i,
                text : i === 0 ? '-' : i
            }));
        }
        $('#fragment').val(data.style.fragment);
        // Songs are formatted with "-" lines in the lyrics editor instead
        $('.fragment-field').toggle(data.type !== 'song');
        $('#open_lyrics_editor').toggle(data.type === 'song');
    }
    else {
        b_left = [data.book, data.copyright, data.ccli];
        b_left = b_left.filter(n => n)
        $('#bottom-left').html(b_left.join(' · '))
    }
    b_right = [data.author, data.lyricist];
    b_right = b_right.filter(n => n)
    $('#bottom-right').html(b_right.join(' / '));
}

function apply_presentation_display_mode(displayMode) {
    if (mode !== 'lead' && mode !== 'admin' && mode !== 'view') { return; }

    presentationDisplayMode = ['blank', 'blackout'].includes(displayMode) ? displayMode : 'normal';
    if (presentation && typeof presentation === 'object') {
        presentation.display_mode = presentationDisplayMode;
    }

    var blank = presentationDisplayMode !== 'normal';
    var blankButton = document.querySelector('[data-action="blank"]');
    if (blankButton) {
        blankButton.setAttribute('aria-pressed', String(presentationDisplayMode === 'blank'));
    }
    var blackoutButton = document.querySelector('[data-action="blackout"]');
    if (blackoutButton) {
        blackoutButton.setAttribute('aria-pressed', String(presentationDisplayMode === 'blackout'));
    }

    document.body.classList.toggle('presentation-background-only', blank);
    document.body.classList.toggle('presentation-blackout', presentationDisplayMode === 'blackout');
    document.body.classList.toggle('presentation-view', mode === 'view');
    var banner = document.querySelector('.presentation-blank-banner');
    if (banner) {
        clearTimeout(display_warning_timer);
        if (presentationDisplayMode === 'blackout') {
            banner.textContent = '!!! SLIDES ARE CURRENTLY BLACKED OUT !!!';
        }
        else if (presentationDisplayMode === 'blank') {
            banner.textContent = '!!! SLIDES ARE CURRENTLY BLANKED !!!';
        }
        else {
            display_warning_timer = setTimeout(function() {
                banner.textContent = '!!! SLIDES ARE CURRENTLY BLANKED !!!';
            }, 220);
        }
    }
}

document.addEventListener('presentation:slides-loaded', function() {
    if (mode === 'lead' || mode === 'admin' || mode === 'view') {
        apply_presentation_display_mode(presentation && presentation.display_mode);
    }
});

function show_msg() {
    if (msg != '') {
        $('#top-right').html(msg).fadeIn("slow");
    }
    else {
        $('#top-right').fadeOut("slow").empty();
    }
}

function create_view(type, origin, region, name) {
    let grid = document.createElement('div');
    grid.setAttribute('name', name);
    let grid_o = document.createElement('div');
    if (mode == 'admin') {
        grid_o.setAttribute('contentEditable', 'true');
    }
    grid_o.setAttribute('class', type + ' origin');
    let grid_r = document.createElement('div');
    if (mode == 'admin') {
        grid_r.setAttribute('contentEditable', 'true');
    }
    grid_r.setAttribute('class', type + ' region');
    grid_o.innerHTML = origin;
    grid_r.innerHTML = region;
    grid.append(grid_o, grid_r);
    return grid;
}

// Bible pages name their languages (zh, en) as songs do; other pages use origin/region
function create_page_view(type, content) {
    if (content.origin_text !== undefined || content.region_text !== undefined ||
            typeof content.zh !== 'string') {
        return create_view(type, content.origin_text || '', content.region_text || '',
            content.name || 'info');
    }
    return create_song_view([
        { code: 'zh', html: content.zh },
        { code: 'en', html: content.en || '' }
    ], content.name, type);
}

function create_song_view(languages, name, type = 'song') {
    let grid = document.createElement('div');
    grid.setAttribute('name', name);
    const languageClasses = ['origin', 'region', 'language-third'];
    languages.forEach(function(language, index) {
        let lyrics = document.createElement('div');
        lyrics.setAttribute('class', type + ' ' + languageClasses[index % languageClasses.length]);
        lyrics.setAttribute('data-language', language.code);
        if (mode == 'admin') {
            lyrics.setAttribute('contentEditable', 'true');
        }
        lyrics.innerHTML = language.html;
        grid.append(lyrics);
    });
    return grid;
}

function get_song_lyrics(content, language) {
    if (typeof language !== 'string' || !language) {
        return '';
    }
    if (typeof content[language] === 'string') {
        return content[language];
    }
    let baseLanguage = language.split('-')[0];
    return typeof content[baseLanguage] === 'string' ? content[baseLanguage] : '';
}

function split_song_lines(lines, fragment) {
    if (fragment > 0) {
        lines = lines.filter(function(line) {
            return line.trim() !== '-';
        });
        let pages = [];
        for (let i = 0; i < lines.length; i += fragment) {
            pages.push(lines.slice(i, i + fragment));
        }
        return pages.length ? pages : [[]];
    }

    let pages = [];
    let page = [];
    lines.forEach(function(line) {
        if (line.trim() === '-') {
            if (page.length) pages.push(page);
            page = [];
        } else {
            page.push(line);
        }
    });
    if (page.length) pages.push(page);
    return pages.length ? pages : [[]];
}

// Helper function to safely extract lines from either a list or raw text
function parseContent(htmlString) {
    if (!htmlString) return { isList: false, lines: [] };

    let tempDiv = document.createElement('div');
    tempDiv.innerHTML = htmlString;
    let listItems = tempDiv.querySelectorAll('li');

    if (listItems.length > 0) {
        return { isList: true, lines: Array.from(listItems).map(li => li.innerHTML) };
    }
    else {
        let rawText = htmlString.replaceAll('\n', '<br/>');
        return { isList: false, lines: rawText.split(/<br\s*\/?>/i).filter(n => n.trim() !== '') };
    }
}

function get_slide_background_brightness(slide) {
    let style = slide && slide.style ? slide.style : {};
    let brightness = Number(style.brightness);
    if (!Number.isFinite(brightness)) {
        brightness = Number(style.opacity);
    }
    if (!Number.isFinite(brightness)) {
        brightness = 1;
    }
    return Math.max(0, Math.min(1, brightness));
}

function appendGoogleSlidesPdfPages(data, section) {
    if (!Array.isArray(data.content)) {
        return;
    }
    data.content.forEach(function(page, pageIndex) {
        let sub_section = document.createElement('section');
        if (page.image_url) {
            let image = document.createElement('img');
            image.src = page.image_url;
            image.alt = page.name || 'Slide ' + (pageIndex + 1);
            image.style.cssText =
                'display:block;width:100%;height:100%;max-width:none;max-height:none;' +
                'margin:0 auto;object-fit:contain';
            sub_section.append(image);
        }
        else {
            sub_section.append(create_view(
                'info',
                page.origin_text || page.zh || '',
                page.region_text || page.en || '',
                page.name || 'Page ' + (pageIndex + 1)
            ));
        }
        sub_section.setAttribute('order', pageIndex);
        section.append(sub_section);
    });
}

function apply_slide_background_brightness(horizontalIndex, brightness) {
    // Column images belong to the horizontal background; media can belong
    // to a vertical page. Filter each content layer, not the stack wrapper,
    // so nested backgrounds are not dimmed twice and text stays unchanged.
    let root = Reveal.getSlide(horizontalIndex);
    let backgrounds = [Reveal.getSlideBackground(horizontalIndex)];
    let pages = root ? Array.from(root.children).filter(function(child) {
        return child.tagName === 'SECTION';
    }) : [];
    pages.forEach(function(page, verticalIndex) {
        backgrounds.push(Reveal.getSlideBackground(horizontalIndex, verticalIndex));
    });
    backgrounds.forEach(function(background) {
        let content = background && background.children ? background.children[0] : null;
        if (content) {
            content.style.opacity = '1';
            content.style.filter = 'brightness(' + brightness + ')';
        }
    });
}

function apply_background_brightness() {
    if (typeof Reveal === 'undefined' || !slides.length) {
        return;
    }
    slides.forEach(function(slide, horizontalIndex) {
        apply_slide_background_brightness(horizontalIndex, get_slide_background_brightness(slide));
    });
}

function load_slides(lang) {
    $('.slides').empty();
    if (!slides.length) {
        $('#slide_title, #slide_notes').empty();
        document.dispatchEvent(new CustomEvent('presentation:slides-loaded'));
        return;
    }
    pos = Math.max(0, Math.min(pos, slides.length - 1));
    $('#slide_title').html(slides[pos].title);
    $('#slide_notes').html(slides[pos].notes);
    for(var i=0;i<slides.length;i++) {
        data = slides[i];
        bg_url = data.style.background;
        let section = document.createElement('section');
        if (bg_url) {
            section.setAttribute('data-background-image', bg_url);
            section.setAttribute('data-background-opacity', 1);
            section.setAttribute('data-background-brightness', get_slide_background_brightness(data));
        }
        fragment = Number(data.style.fragment) || 0;
        if(data.type == 'info' || data.type == 'bible') {
            if (Array.isArray(data.content)) {
                data.content.forEach(function(content, contentIndex) {
                    let sub_section = document.createElement('section');
                    sub_section.append(create_page_view(data.type, content));
                    sub_section.setAttribute('order', contentIndex);
                    section.append(sub_section);
                });
            }
            else {
            // SETTING: Tune these numbers based on your presentation font size!
            //let max_lines_per_slide = 5;
            let max_chars_per_slide = 120;

            let parsedOrigin = parseContent(data.content.origin_text);
            let parsedRegion = parseContent(data.content.region_text);

            let origin_lines = parsedOrigin.lines;
            let region_lines = parsedRegion.lines;
            let isList = parsedOrigin.isList;

                // NEW: Dynamic chunking based on both character count and line count
                while (origin_lines.length > 0) {
                    let current_chunk_o = [];
                    let current_chunk_r = [];
                    let current_char_count = 0;

                    // Build the slide line-by-line
                    while (origin_lines.length > 0) {
                        let next_line_o = origin_lines[0];

                        // Strip HTML tags to get an accurate count of visible characters
                        let next_line_text_only = next_line_o.replace(/(<([^>]+)>)/gi, "");
                        let next_line_length = next_line_text_only.length;

                        // If we already have at least 1 line AND adding the next line
                        // pushes us over the char limit OR the line limit, stop building this slide.
                        if (current_chunk_o.length > 0 &&
                            (current_char_count + next_line_length > max_chars_per_slide || current_chunk_o.length >= fragment)) {
                            break;
                        }

                        // Safe to add! Remove the line from our master list and add it to the chunk
                        current_chunk_o.push(origin_lines.shift());
                        if (region_lines.length > 0) {
                            current_chunk_r.push(region_lines.shift());
                        }

                        current_char_count += next_line_length;
                    }

                    // Reconstruct the HTML for this specific chunk
                    let o_html = '';
                    let r_html = '';

                    if (isList) {
                        o_html = '<ul>' + current_chunk_o.map(obj => '<li>' + obj + '</li>').join('') + '</ul>';
                        r_html = current_chunk_r.length > 0 ? '<ul>' + current_chunk_r.map(obj => '<li>' + obj + '</li>').join('') + '</ul>' : '';
                    }
                    else {
                        o_html = current_chunk_o.join('<br/>');
                        r_html = current_chunk_r.join('<br/>');
                    }

                    let sub_section = document.createElement('section');
                    sub_section.append(create_view(data.type, o_html, r_html, 'info'));
                    section.append(sub_section);
                }
            }
        }
        else if (data.type == 'song') {
            for(var j=0;j<data.content.length;j++) {
                s_name = data.content[j].name;
                if (data.content[j].manual === true) {
                    let sub_section = document.createElement('section');
                    sub_section.classList.add('top-align');
                    sub_section.append(create_page_view(data.type, data.content[j]));
                    sub_section.setAttribute('order', j);
                    section.append(sub_section);
                }
                else {
                    let selectedLanguages = lang
                        ? [lang]
                        : (Array.isArray(data.lang) ? data.lang : []);
                    let languageLines = selectedLanguages.map(function(language) {
                        return {
                            code: language,
                            lines: get_song_lyrics(data.content[j], language)
                                .split(/\n/)
                                .filter(line => line)
                        };
                    });
                    let languagePages = languageLines.map(function(language) {
                        return split_song_lines(language.lines, fragment);
                    });
                    let pageCount = languagePages.reduce(
                        (max, pages) => Math.max(max, pages.length), 1);

                    for (let page = 0; page < pageCount; page++) {
                        let languageContent = languageLines.map(function(language, index) {
                            return {
                                code: language.code,
                                html: (languagePages[index][page] || []).join('<br/>')
                            };
                        });
                        let sub_section = document.createElement('section');
                        if (fragment > 0) {
                            sub_section.classList.add('top-align');
                        }
                        sub_section.append(create_song_view(languageContent, s_name));
                        sub_section.setAttribute('order', j);
                        section.append(sub_section);
                    }
                }
            }
        }
        else if (data.type == 'media') {
            let sub_section = document.createElement('section');
            sub_section.setAttribute('data-background-iframe', data.content.origin_text);
            section.append(sub_section);
        }
        else if (data.type == 'google-slides') {
            GoogleSlides.render(data, section);
        }
        else if (data.type == 'google-slides-pdf') {
            appendGoogleSlidesPdfPages(data, section);
        }
        $('.slides').append(section);
    }
    document.dispatchEvent(new CustomEvent('presentation:slides-loaded'));
}

function _load_slides() {
    $('.slides').empty();
    if (!slides.length) {
        $('#slide_title, #slide_notes').empty();
        document.dispatchEvent(new CustomEvent('presentation:slides-loaded'));
        return;
    }
    pos = Math.max(0, Math.min(pos, slides.length - 1));
    $('#slide_title').html(slides[pos].title);
    $('#slide_notes').html(slides[pos].notes);
    for(var i=0;i<slides.length;i++) {
        data = slides[i];
        let bg_url = data.style.background;
        let section = document.createElement('section');
        if (bg_url) {
            section.setAttribute('data-background-image', bg_url);
            section.setAttribute('data-background-opacity', 1);
            section.setAttribute('data-background-brightness', get_slide_background_brightness(data));
        }
        fragment = Number(data.style.fragment) || 0;
        if(data.type == 'info' || data.type == 'bible') {
            if (Array.isArray(data.content)) {
                data.content.forEach(function(content, contentIndex) {
                    let sub_section = document.createElement('section');
                    sub_section.append(create_view(
                        data.type,
                        content.origin_text || '',
                        content.region_text || '',
                        content.name || 'info'
                    ));
                    sub_section.setAttribute('order', contentIndex);
                    section.append(sub_section);
                });
            }
            else {
            // SETTING: Tune these numbers based on your presentation font size!
            //let max_lines_per_slide = 5;
            let max_chars_per_slide = 120; 

            let parsedOrigin = parseContent(data.content.origin_text);
            let parsedRegion = parseContent(data.content.region_text);

            let origin_lines = parsedOrigin.lines;
            let region_lines = parsedRegion.lines;
            let isList = parsedOrigin.isList; 

                // NEW: Dynamic chunking based on both character count and line count
                while (origin_lines.length > 0) {
                    let current_chunk_o = [];
                    let current_chunk_r = [];
                    let current_char_count = 0;

                    // Build the slide line-by-line
                    while (origin_lines.length > 0) {
                        let next_line_o = origin_lines[0];
                        
                        // Strip HTML tags to get an accurate count of visible characters
                        let next_line_text_only = next_line_o.replace(/(<([^>]+)>)/gi, "");
                        let next_line_length = next_line_text_only.length;

                        // If we already have at least 1 line AND adding the next line 
                        // pushes us over the char limit OR the line limit, stop building this slide.
                        if (current_chunk_o.length > 0 && 
                            (current_char_count + next_line_length > max_chars_per_slide || current_chunk_o.length >= fragment)) {
                            break; 
                        }

                        // Safe to add! Remove the line from our master list and add it to the chunk
                        current_chunk_o.push(origin_lines.shift());
                        if (region_lines.length > 0) {
                            current_chunk_r.push(region_lines.shift());
                        }
                        
                        current_char_count += next_line_length;
                    }

                    // Reconstruct the HTML for this specific chunk
                    let o_html = '';
                    let r_html = '';

                    if (isList) {
                        o_html = '<ul>' + current_chunk_o.map(obj => '<li>' + obj + '</li>').join('') + '</ul>';
                        r_html = current_chunk_r.length > 0 ? '<ul>' + current_chunk_r.map(obj => '<li>' + obj + '</li>').join('') + '</ul>' : '';
                    } 
                    else {
                        o_html = current_chunk_o.join('<br/>');
                        r_html = current_chunk_r.join('<br/>');
                    }
                    
                    let sub_section = document.createElement('section');
                    sub_section.append(create_view(data.type, o_html, r_html, 'info'));
                    section.append(sub_section);
                }
            }
        }
        else if (data.type == 'song') {
            for(var j=0;j<data.content.length;j++) {
                s_name = data.content[j].name;
                if (data.content[j].manual === true) {
                    let sub_section = document.createElement('section');
                    sub_section.classList.add('top-align');
                    sub_section.append(create_view(data.type, data.content[j].origin_text || '', data.content[j].region_text || '', s_name));
                    sub_section.setAttribute('order', j);
                    section.append(sub_section);
                }
                else if (fragment > 0) {
                    origin_ = data.content[j].origin_text.split(/<br\/?>/).filter(n => n);
                    region_ = data.content[j].region_text.split(/<br\/?>/).filter(n => n);
                    while(origin_.length>0) {
                        o_fragment = origin_.splice(0, fragment).join('<br/>')
                        r_fragment = region_.splice(0, fragment).join('<br/>')
                        let sub_section = document.createElement('section');
                        sub_section.classList.add('top-align');
                        sub_section.append(create_view(data.type, o_fragment, r_fragment, s_name));
                        sub_section.setAttribute('order', j);
                        section.append(sub_section);
                    }
                }
                else {
                    let sub_section = document.createElement('section');
                    sub_section.append(create_view(data.type, data.content[j].origin_text, data.content[j].region_text, s_name));
                    sub_section.setAttribute('order', j);
                    section.append(sub_section);
                }
            }
        }
        else if (data.type == 'media') {
            let sub_section = document.createElement('section');
            sub_section.setAttribute('data-background-iframe', data.content.origin_text);
            section.append(sub_section);
        }
        else if (data.type == 'google-slides-pdf') {
            appendGoogleSlidesPdfPages(data, section);
        }
        $('.slides').append(section);
    }
    document.dispatchEvent(new CustomEvent('presentation:slides-loaded'));
}

function update_json(download, callbacks) {
    callbacks = callbacks || {};
    $('#loading').show();
    if (mode === 'admin' && typeof refresh_admin_preview === 'function') {
        refresh_admin_preview();
    }
    var jsonData = JSON.stringify({"setting": setting, "slides": slides});
    return $.ajax({
        type: "post",
        url: "/API/worship/" + w_id + "/json",
        data: jsonData,
        contentType: "application/json",
        dataType: 'json',
        complete: function(response) {
            if(response.status==200) {
                if (callbacks.success) {
                    callbacks.success(response);
                }
                if(download) {
                    window.location = '/API/download?file=' + response.responseText;
                }
                else {
                    socket.emit('reload');
                }
            }
            else if (callbacks.error) {
                callbacks.error(response);
            }
            $('#loading').hide();
        }
    });
}


// socket.io event

socket.on('connect', function () {
    console.log('connected to the server. I am ' , mode);
});

socket.on('reload', function (presentation) {
    slides = presentation['data'];
    console.log('Admin reload json data', slides);
    w_id = presentation['id'];
    adding_slide = 0;
    pos = Math.max(0, Math.min(pos, Math.max(0, slides.length - 1)));

    // When reload is broadcast, load the slide from the data and sync it before move to current pos and order
    load_slides();
    Reveal.sync();
    apply_background_brightness();
    Reveal.slide(pos, order);
    change_slide();
    apply_presentation_display_mode(presentation.display_mode);
});

function handle_presentation_response(data) {
    if (data.control_type === 'display_mode') {
        apply_presentation_display_mode(data.value);
        return;
    }
    if (data.control_type === 'msg') {
        msg = data.msg;
        if (!data.target_mode || data.target_mode === mode) {
            show_msg();
        }
        return;
    }
    if (data.target_mode && data.target_mode !== mode) {
        return;
    }
    if (data.control_type === 'pos' && mode === 'admin' &&
            data.from === 'lead' &&
            typeof admin_navigation_mode !== 'undefined' &&
            admin_navigation_mode !== 'live') {
        return;
    }
    if (data.control_type === 'pos' && mode === 'view' &&
            data.from === 'admin' && !is_new_live_position(data)) {
        return;
    }
    pos = data.pos[0];
    order = data.pos[1];
    msg = data.msg;
    dynamic = data.dynamic;
    from = data.from;
    // TODO: For musician key change
    key_change = data.key;
    console.log('Server sent: pos:', pos, 'order', order, 'msg:', msg, 'key:', key_change, 'dynamic:', dynamic, 'from:', from);
    if (from != mode ||
            (mode === 'admin' && typeof presenter_mobile_sync !== 'undefined' &&
                presenter_mobile_sync)) {
        var currentIndices = Reveal.getIndices();
        slide_refreshed = currentIndices.h !== pos ||
            (Number.isInteger(currentIndices.v) ? currentIndices.v : 0) !== order;
        Reveal.slide(pos, order);
        change_slide();
    }
}

socket.on('response', handle_presentation_response);

function change_slide() {
    show_data(pos);
    show_msg();
    if (mode === 'admin' && typeof sync_background_panel === 'function') {
        sync_background_panel();
    }
    if(mode=='lead') {
        load_preview();
    }
}


// contentEditable for origin, region, title, and notes
let div_content = {};
$(document).on('click', '.admin', function() {
    $(this).attr('contentEditable', 'true');
    div_content[$(this).attr('class')] = $(this).html();
});

$(document).on('focusout', '.admin', function() {
    temp = $(this).html();
    current_elm = this;
    if ($(this).attr('class') in div_content) {
        if (temp != div_content[$(this).attr('class')]) {
                // When notes div is changed
                if ($(this).attr('class').match('notes')) {
                console.log("changed")
                slides[pos].notes = temp;
            }
            // When title div is changed
            else if ($(this).attr('class').match('title')) {
                console.log("changed")
                slides[pos].title = temp;
            }
            // When info div is changed
            else if ($(this).attr('class').match('info')) {
                if ($(this).attr('class').match('origin')) {
                    console.log("changed");
                    slides[pos].content.origin_text = temp;
                }
                else if ($(this).attr('class').match('region')) {
                    console.log("changed");
                    slides[pos].content.region_text = temp;
                }
            }
            // When lyrics div is changed
            else if ($(this).attr('class').match('lyrics')) {
                if ($(this).attr('class').match('origin')) {
                    console.log("changed");
                    slides[pos].content[order].origin_text = temp;
                }
                else if ($(this).attr('class').match('region')) {
                    console.log("changed");
                    slides[pos].content[order].region_text = temp;
                }
            }
            update_json();
        }
        div_content = {};
    }
});


document.addEventListener('keydown', (event) => {
  // Ignore if modifier keys are held (e.g., Ctrl+F, Cmd+F)
  if (event.ctrlKey || event.metaKey || event.altKey) return;

  // Ignore if the user is typing in an input, textarea, select, or contentEditable element
  const target = event.target;
  const isTyping =
    target.tagName === 'INPUT' ||
    target.tagName === 'TEXTAREA' ||
    target.tagName === 'SELECT' ||
    target.isContentEditable;

  if (isTyping) return;

  // Check for the "f" key (case-insensitive)
  if (event.key.toLowerCase() === 'f') {
    toggleFullscreen();
  }
});

function toggleFullscreen() {
  const element = document.documentElement;

  if (!document.fullscreenElement) {
    element.requestFullscreen().catch((err) => {
      console.error(`Error enabling fullscreen: ${err.message}`);
    });
  } else {
    document.exitFullscreen();
  }
}