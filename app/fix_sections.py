import xml.etree.ElementTree as ET
import re
import json


# The one list of section names and sequence codes.
# song_sequence.js holds the same table: change both together.
_SONG_SEQUENCE_RULES = (
    ('verse', 'v'),
    ('chorus', 'c'),
    ('bridge', 'b'),
    ('pre-chorus', 'pre'),
    ('post-chorus', 'post'),
    ('tag', 'tag'),
    ('vamp', 'vamp'),
    ('intro', 'in'),
    ('outro', 'out'),
    ('interlude', 'inter'),
    ('instrumental', 'inst'),
)
_NAME_BY_CODE = {code: name for name, code in _SONG_SEQUENCE_RULES}


def parse_sequence_token(raw_token):
    """Return (section name, index, number). The name is None for an invalid code."""
    match = re.fullmatch(r'([a-z]+)([1-9][0-9]*)?', raw_token.strip())
    if match and match[1] in _NAME_BY_CODE:
        number = match[2] or ''
        return _NAME_BY_CODE[match[1]], int(number or 1) - 1, number
    return None, 0, ''


def normalize_import_sequence(sequence, verse_count=None):
    aliases = {
        'verse': 'v', 'chorus': 'c', 'bridge': 'b',
        'p': 'pre', 'pre-chorus': 'pre', 't': 'tag',
        'i': 'in', 'intro': 'in', 'o': 'out', 'outro': 'out',
        'prechorus': 'pre', 'post-chorus': 'post', 'postchorus': 'post',
        'interlude': 'inter', 'instrumental': 'inst'
    }
    tokens = []
    for token in (sequence or '').split(','):
        token = token.strip().lower()
        if not token:
            continue
        numbered_verse = re.fullmatch(r'(\d+)', token)
        if numbered_verse:
            token = 'v' + numbered_verse.group(1)
        else:
            match = re.fullmatch(r'([a-z-]+)\s*(\d*)', token)
            if match:
                token = aliases.get(match.group(1), match.group(1)) + match.group(2)

        if verse_count == 1 and token == 'v1':
            token = 'v'
        tokens.append(token)
    return ','.join(tokens)


def parse_lyrics_for_import(content):
    try:
        tree = ET.fromstring(content)
        lyrics = []
        verses = tree.findall('./lyrics/verse')
        converted = ''
        sequence = []
        for verse in verses:
            lyrics = verse.text
            if verse.attrib["type"] == 'c':
                sequence.append('c')
                converted += "<chorus>\n{}\n</chorus>\n".format(lyrics)
            elif verse.attrib["type"] == 'b':
                sequence.append('b')
                converted += "<bridge>\n{}\n</bridge>\n".format(lyrics)
            else:
                sequence.append(verse.attrib['label'])
                converted += "<{}>\n{}\n</{}>\n".format(verse.attrib['label'], lyrics, verse.attrib['label'])
        return [converted, ','.join(sequence)]
    except Exception as e:
        print(e)
        return [content, '']


def parse_lyrics_for_slides(content, langs, sequence):
    parsed_data = json.loads(content)
    langs = langs.split(',')
    lyrics_ = []

    for token in (sequence or '').split(','):
        token = token.strip()
        if not token:
            continue
        name, index, number = parse_sequence_token(token)
        temp = {"name": '{} {}'.format(name, number) if number else name or token}

        for lang in langs:
            lang_data = next((block for block in parsed_data if block.get('lang') == lang), {})
            section = next(
                (
                    section for section in lang_data.get('lyrics', [])
                    if name and section.get('name') == name
                ),
                {}
            )
            lines = section.get('lyrics', [])
            text = lines[index] if index < len(lines) else ''
            text = re.sub(r'(\[[^]]+\])', '', text) if text else ''
            temp[lang] = text if text.strip() else ''

        lyrics_.append(temp)

    return lyrics_

def parse_lyrics(content, sequence):
    parsed_data = json.loads(content)
    lyrics_ = []

    for lang_block in parsed_data:
        processed_sections = []

        for section in lang_block.get('lyrics', []):
            lines = [re.sub(r'(^\n)|(\n$)', '', x) for x in section.get('lyrics', [])]
            visible_lines = [
                re.sub(r'(?m)^[ \t]*-[ \t]*(?:\n|$)', '', x)
                for x in lines
            ]
            # Keep blank entries, so the second entry stays number 2
            visible_lines = [x if x.strip() else '' for x in visible_lines]
            
            processed_sections.append({
                "name": section.get("name", ""),
                "lyrics": lines,
                "lyrics_text": [re.sub(r'(\[[^]]+\])', '', x) for x in visible_lines],
                "lyrics_chord": parse_chord(visible_lines)
            })
            
        lyrics_.append({
            "lang": lang_block.get('lang', ''),
            "version": lang_block.get('version', ''),
            "title": lang_block.get('title', ''),
            "lyrics": processed_sections
        })


    return lyrics_

def parse_chord(content):
    # chunk approach
    chords_ = []
    for c in content:
        chords = re.sub(r'\[([^]]+)\](\s?\w+)?(\s?)', '<span class="chunk" data-chord="\\1">\\2</span>\\3', c)
        chords = re.sub('">([^<]*)<\/span>', add_space, chords)
        chords_.append(chords)
    return chords_

def add_space(obj):
    l = len(obj[1])
    if l < 2:
        return obj[0]+"&nbsp;&nbsp;"*(2-l)
    return obj[0]