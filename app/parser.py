import xml.etree.ElementTree as ET
import re
import json


_SONG_SEQUENCE_RULES = (
    ('verse', 'v'),
    ('chorus', 'c'),
    ('bridge', 'b'),
    ('prechorus', 'pre'),
    ('postchorus', 'post'),
    ('tag', 'tag'),
    ('vamp', 'vamp'),
    ('intro', 'in'),
    ('outro', 'out'),
    ('interlude', 'inter'),
    ('instrumental', 'inst'),
)


def _parse_sequence_token(raw_token):
    token = raw_token.strip().lower()
    match = re.fullmatch(r'([a-z-]+)(\d*)', token)
    if match:
        prefix, number = match.groups()
        rule = next(
            (rule for rule in _SONG_SEQUENCE_RULES if prefix in rule),
            None
        )
        if rule:
            return rule[0], max(0, int(number) - 1) if number else 0, number
    return token, 0, ''


def normalize_import_sequence(sequence, verse_count=None):
    aliases = {
        'verse': 'v', 'chorus': 'c', 'bridge': 'b',
        'p': 'pre', 'pre-chorus': 'pre', 't': 'tag',
        'i': 'in', 'intro': 'in', 'o': 'out', 'outro': 'out'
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

    for token in sequence.split(','):
        token = token.strip()
        if not token:
            continue
        name, index, number = _parse_sequence_token(token)
        temp = {"name": '{}{}'.format(name, ' ' + number if number else '')}
        target = name.lower().replace('-', '', 1)

        for lang in langs:
            lang_data = next((block for block in parsed_data if block.get('lang') == lang), {})
            section = next(
                (
                    section for section in lang_data.get('lyrics', [])
                    if section.get('name')
                    and section['name'].lower().replace('-', '', 1) == target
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
            visible_lines = [x for x in visible_lines if x.strip()]
            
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