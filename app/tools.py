from app import utils as Utils
from app import db as dB
import re
import os
import stat
from datetime import date, timedelta, datetime
from zipfile import ZipFile
import json
import base64
import requests
from pypinyin import pinyin, lazy_pinyin, Style

conf = Utils.conf

def get_translation(q, target):
    '''
    google Translate API, the url and key information are stored in cconf.json file
    :param: q - text to be translated
    :param: target - target language
    :return translated text, or error with code
    '''
    headers = {'Content-Type': 'application/json; charset=utf-8'}
    url = conf["googleTranslate"]["url"]
    key = Utils.get_api_key('googleTranslate')[0]
    url = url + key
    json = {"q": q, "target": target}
    response = requests.post(url, headers=headers, json=json)
    if response.status_code == 200:
        return response.json()["data"]["translations"][0]["translatedText"]
    return response.json(), response.status_code

def get_pinyin(t, s=0):
    '''
    Get the pinyin from input Chinese
    :param - t: text to be converted
    :param - s: default 0, 1=Bopomofo
    :return - converted pinyin or bopomofo
    '''
    if s == 0:
        h = lazy_pinyin(t, style=Style.TONE)
    elif s == 1:
        h = lazy_pinyin(t, style=Style.BOPOMOFO)
    return " ".join(h)

def convert_image(file):
    with open(file, 'rb') as image_file:
        base64_bytes = base64.b64encode(image_file.read())
        return base64_bytes

def get_background_files(name=None):
    if not name:
        dir_path = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
        backgrounds = ['bg', 'bg1']
        bgs = []
        for bg in backgrounds:
            bg_path = os.path.join(dir_path, 'web', 'static', 'presentation', bg)
            if os.path.exists(bg_path):
                temp = os.listdir(bg_path)
                temp = ['../static/presentation/{}/{}'.format(bg, x) for x in temp]
            bgs += temp
        return bgs

def add_worship_week(year):
    '''
    :param year - year to be inserted
    '''
    sql = "SELECT scheduled_date FROM worship where strftime('%Y', scheduled_date)  = '{}'".format(year)
    worship_dates = dB.run(sql)
    worship_dates = [x[0] for x in worship_dates]
    sundays = allsundays(2027)[1]
    sundays = [x for x in sundays if x not in worship_dates]
    if sundays:
        sql = "insert into worship (scheduled_date) values"
        for sunday in sundays:
            sql += "('{}'),".format(sunday)
        sql = sql[:-1]
        try:
            dB.run(sql)
            return "Weeks created {}".format(sundays), 200
        except Exception as e:
            return e, 400
    return "Weeks already in {}, No week to created. \n\n{}".format(year, worship_dates), 400

def get_worship_json(id):
    '''
    return worship json data, create one
    :param id - worship id
    :return worship data in json format, or None
    '''
    w = Utils.get_worship_date(id)
    json_file = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), 'files', 'json', '{}_{}.json'.format(w[0], id))
    if not os.path.exists(json_file):
        return None
    with open(json_file, 'r', encoding='utf8') as f:
        slides = json.load(f)
    return slides

def create_html(id):
    '''
    Create a revealjs html and zip it up for standalone play
    :param id - worship id
    :return zip file name
    '''
    # TODO: read json and create html out of it, include revealjs files and zip them up
    slides = get_worship_json(id)
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), 'files', 'html')
    if not os.path.exists(path):
        os.makedirs(path, exist_ok=True)

    html_file = os.path.join(path, 'presentation_{}.html'.format(id))
    temp = json.dumps(slides, indent=4, ensure_ascii=False)
    temp += ";function move(num){order=order+num;if(order>=slides[pos].content.length){pos+=1;if(pos<=slides.length-1){order=0}else{pos-=1;order-=1}}else if(order<0){pos-=1;if(pos<0){pos=0;order=0}else{order=slides[pos].content.length-1}}load()}function show_lyrics(l){html='<div class=\"'+mode+' lyrics origin\">'+l.origin_text+'</div>';if(l.region_text){html+='<div class=\"'+mode+' lyrics region\">'+l.region_text+'</div>'}return html}function show_info(content,align){text=content.origin_text;text=text.replaceAll('\\n','<br/>');len=text.length;html='<div class=\"'+mode+' info origin\">'+text+'</div>';if(content.region_text){text=content.region_text;text=text.replaceAll('\\n','<br/>');len=text.length;html+='<div class=\"'+mode+' info region\">'+text+'</div>'}return html}function load(){div=document.getElementById('preview');data=slides[pos];var slide=document.createElement('div');slide.setAttribute('name',pos);slide.setAttribute('class','content');if(data.type=='song'){l=data.content[order];slide.innerHTML+=show_lyrics(l)}else if(data.type=='info'){html=show_info(data.content,data.style.align);slide.innerHTML+=html}else if(data.type=='link'){html='<div class=\"'+mode+' link\"><iframe src=\"'+data.content+'\" frameborder=\"0\" allowfullscreen=\"true\" mozallowfullscreen=\"true\" webkitallowfullscreen=\"true\" onload=\"this.width=screen.width;this.height=screen.height;\"></iframe>';slide.innerHTML+=html}div.innerHTML='';div.append(slide);if(data.style.background){div.css('background-image','url(\"'+data.style.background+'\")')}}document.onkeyup=function(e){e=e||window.event;switch(e.keyCode){case 38:move(-1);break;case 40:move(1);break}};load();"
    style = '<style > html{height:100%;background-color:#000}body{overflow:hidden}#preview{display:flex;justify-content:center;align-item:center;text-align:center;height:85vh;background-position:center;background-repeat:no-repeat;background-size:cover}#preview_div{overflow:hidden}.lyrics{font-size:clamp(100%, 1rem + 3vw, 60px);line-height:120%;color:#fff;text-shadow:-1px 0 black, 0 1px black, 1px 0 black, 0 -1px black}.info{font-size:clamp(100%, 1rem + 2vw, 55px);line-height:120%;color:#fff;text-align:left;text-shadow:-1px 0 black, 0 1px black, 1px 0 black, 0 -1px black}.info.region,.lyrics.region{color:#ffd800}#bottom-left{position:absolute;font-size:20px;bottom:130;left:10;padding:10px;color:#fff}#bottom-right{position:fixed;font-size:20px;bottom:130;right:0;padding:10px;color:#fff}</style>'
    html = '<html>' + style + '<body><div id="container"><div id="top-left"></div><div id="top-right"></div><div id="preview" class="preview view"></div><div id="bottom-left"></div><div id="bottom-right"></div></div></body><script>pos = 0;order = 0;mode = "view";slides=' + temp + ';</script></html>'
    with open(html_file, "w", encoding="utf-8") as f:
        f.write(html)

    return html_file

def simplify_json(json):
    slides = json['slides']
    simple = []
    for slide in slides:
        contents = slide.get('content', [])
        cc = []
        temp = {key: slide[key] for key in slide.keys() & {'id', 'lang', 'language_version_order', 'title', 'notes', 'style', 'author', 'lyricist', 'ccli', 'book', 'copyright', 'key', 'type', 'manual'}}
        temp['content'] = contents
        simple.append(temp)
    json['slides'] = simple
    return json

def language_version_order_parser(presentation):
    for slide in presentation.get('slides', []):
        if slide.get('type') != 'song':
            continue

        languages = slide.get('lang', [])
        if not isinstance(languages, list):
            continue
        languages = list(dict.fromkeys(
            str(language).strip() for language in languages
            if language is not None and str(language).strip()
        ))

        language_version_order = slide.get('language_version_order', [])
        if isinstance(language_version_order, str):
            language_version_order = language_version_order.split(',')
        if not isinstance(language_version_order, list):
            language_version_order = []
        language_version_order = list(dict.fromkeys(
            str(language).strip() for language in language_version_order
            if language is not None and str(language).strip()
        ))

        selected_languages = [
            language for language in language_version_order if language in languages
        ]
        slide['lang'] = selected_languages or languages[:2]

    return presentation

def _slide_identity(slide):
    """Return a repeatable identity for matching regenerated presentation slides."""
    slide_id = slide.get('id')
    slide_type = slide.get('type', '')
    if slide_id not in (None, -1, '-1'):
        return slide_type, 'id', str(slide_id)
    return slide_type, 'title', slide.get('title', '')


def _preserve_lyric_edits(generated_content, previous_content):
    '''
    Keep wording and "-" breaks made in the lyrics editor when a song is rebuilt.
    The editor leaves the pre-edit lyrics in an 'original' entry. A section whose
    library lyrics changed since then takes the new library text instead.
    '''
    if not isinstance(generated_content, list) or not isinstance(previous_content, list):
        return generated_content
    original = next((page['original'] for page in previous_content if page.get('original')), None)
    if not original:
        return generated_content
    # The first page that has one is where the editor looks
    for page in previous_content:
        page.pop('original', None)

    def words(text):
        return [line.strip() for line in str(text or '').splitlines() if line.strip() not in ('', '-')]

    library_before = {}
    for key, text in original.items():
        parts = re.split(r'(?m)^\[([^\]\n]+)\][ \t]*$', text.replace('\r', ''))
        for name, body in zip(parts[1::2], parts[2::2]):
            library_before.setdefault((key, name), []).append(words(body))

    new_original = {
        key: '\n\n'.join('[{}]\n{}'.format(page.get('name', ''), str(page.get(key, '')).strip())
                         for page in generated_content)
        for key in original
    }

    seen = {}
    for page in generated_content:
        name = page.get('name')
        versions = [p for p in previous_content if p.get('name') == name and not p.get('manual')]
        if not versions:
            continue
        # Repeats that were edited differently stay different, in order
        version = versions[min(seen.get(name, 0), len(versions) - 1)]
        seen[name] = seen.get(name, 0) + 1
        for key in original:
            library = words(page.get(key))
            if key in version and (not library or library in library_before.get((key, name), [])):
                page[key] = version[key]

    if generated_content:
        generated_content[0]['original'] = new_original
    return generated_content


def _preserve_manual_pages(generated_content, previous_content):
    """Carry custom pages forward while refreshing database-backed content."""
    if not isinstance(previous_content, list) or generated_content == previous_content:
        return generated_content
    if not any(page.get('manual') is True for page in previous_content):
        return generated_content

    # Information slides start as a single object and become an array when a
    # subpage is added. Keep the regenerated information as the first page.
    if isinstance(generated_content, dict):
        generated_content = [dict(generated_content, name='Information')]
    pages = list(generated_content)
    remaining = list(enumerate(pages))
    additions = {}
    anchor = -1
    for previous in previous_content:
        if previous.get('manual') is True:
            additions.setdefault(anchor, []).append(previous)
            continue
        match = next((pair for pair in remaining
                      if pair[1].get('name') == previous.get('name')), None)
        if match is not None:
            anchor = match[0]
            remaining.remove(match)

    merged = list(additions.get(-1, []))
    for index, page in enumerate(pages):
        merged.append(page)
        merged.extend(additions.get(index, []))
    return merged


def _preserve_slide_order(generated_slides, previous_slides):
    """Keep custom slides and pages while following the selected song order."""
    previous_slides = previous_slides or []
    if not previous_slides:
        return list(generated_slides)

    def arranged_song(slide):
        # The offering hymn belongs to the template, not the song arrangement.
        return (slide.get('manual') is not True and slide.get('type') == 'song'
                and slide.get('id') not in (None, -1, '-1'))

    # Match by identity, not position: reordering songs must not transfer custom
    # subpages to a different song. Consume matches to support repeated songs.
    previous_matches = [slide for slide in previous_slides if slide.get('manual') is not True]
    for slide in generated_slides:
        match_index = next((i for i, previous in enumerate(previous_matches)
                            if _slide_identity(previous) == _slide_identity(slide)), None)
        if match_index is not None:
            previous = previous_matches.pop(match_index)
            slide['content'] = _preserve_manual_pages(
                _preserve_lyric_edits(slide.get('content'), previous.get('content')),
                previous.get('content'))

    song_slots = [i for i, slide in enumerate(previous_slides) if arranged_song(slide)]
    songs = iter(slide for slide in generated_slides if arranged_song(slide))
    remaining = [slide for slide in generated_slides
                 if not song_slots or not arranged_song(slide)]
    ordered = []
    for index, previous in enumerate(previous_slides):
        if previous.get('manual') is True:
            ordered.append(previous)
            continue
        if arranged_song(previous):
            song = next(songs, None)
            if song is not None:
                ordered.append(song)
            if index == song_slots[-1]:
                ordered.extend(songs)
            continue
        match_index = next((i for i, slide in enumerate(remaining)
                            if _slide_identity(slide) == _slide_identity(previous)), None)
        if match_index is not None:
            ordered.append(remaining.pop(match_index))
        elif previous.get('id') in (None, -1, '-1'):
            # Preserve older custom columns that predate the manual flag.
            ordered.append(previous)

    # Place newly generated columns (including first-time song selections) by
    # service-order neighbours without discarding the saved custom columns.
    for slide in remaining:
        generated_index = next(i for i, item in enumerate(generated_slides) if item is slide)
        next_slide = next((item for item in generated_slides[generated_index + 1:]
                           if any(saved is item for saved in ordered)), None)
        if next_slide is not None:
            insert_at = next(i for i, item in enumerate(ordered) if item is next_slide)
        else:
            previous_slide = next((item for item in reversed(generated_slides[:generated_index])
                                   if any(saved is item for saved in ordered)), None)
            insert_at = (next(i for i, item in enumerate(ordered) if item is previous_slide) + 1
                         if previous_slide is not None else len(ordered))
        ordered.insert(insert_at, slide)
    return ordered

def create_json(id, worship=None):
    root = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), 'files')
    if not worship:
        songs = Utils.get_worship_songs(id, True)
        if not songs:
            songs = []
            worship_date = Utils.get_worship_date(id)[0]
        else:
            worship_date = songs[0]["date"]
            style = {'align': '', 'background': '', 'opacity': 1, 'color': '', 'bgcolor': '', 'fragment': 0}

        template_file = os.path.join(root, 'template.json')
        with open(template_file, "r", encoding="utf-8") as f:
            template = json.loads(f.read())

        previous_presentation = get_worship_json(id)
        slides = previous_presentation
        if slides:
            slides = slides['slides']
            for section, default in template.items():
                if not isinstance(default, dict):
                    continue
                previous = next((slide for slide in slides
                                 if slide.get('manual') is not True
                                 and _slide_identity(slide) == _slide_identity(default)), None)
                if previous is None:
                    continue
                if previous.get('style'):
                    default['style'] = previous['style']
                if section in ('welcome', 'benediction', 'offering'):
                    template[section] = previous

        sermon = Utils.get_worship(id)
        info = Utils.get_info(id)
        announce = [[re.search('(^[^\[]+)', x['info'])[0], re.findall('\[[^\]]+\](.+)$', x['info'])] for x in info if
             x['type'] == 'announcement']
        a_origin = ''
        a_region = ''
        for a in announce:
            a_origin += '<li>' + a[0] + '</li>'
            if a[1]:
                a_region += '<li>' + a[1][0] + '</li>'

        a_origin = '<ul>' + a_origin + '</ul>' if a_origin else ''
        a_region = '<ul>' + a_region + '</ul>' if a_region else ''

        caring = [[re.search('(^[^\[]+)', x['info'])[0], re.findall('\[[^\]]+\](.+)$', x['info'])] for x in info if
             x['type'] == 'caring']

        c_origin = ''
        c_region = ''
        for c in caring:
            c_origin += '<li>' + c[0] + '</li>'
            if c[1]:
                c_region += '<li>' + c[1][0] + '</li>'
        c_origin = '<ul>' + c_origin + '</ul>' if c_origin else ''
        c_region = '<ul>' + c_region + '</ul>' if c_region else ''

        template["song"] = []
        template["announcement"]["content"]["origin_text"] = a_origin
        template["announcement"]["content"]["region_text"] = a_region
        template["caring"]["content"]["origin_text"] = c_origin
        template["caring"]["content"]["region_text"] = c_region
        sermons = sermon.get('sermons', {}) or {}
        sermon_variant = next((sermons.get(lang) or {} for lang in ['zh', 'zh-TW', 'en'] if (sermons.get(lang) or {}).get('title') or (sermons.get(lang) or {}).get('speaker') or (sermons.get(lang) or {}).get('bible') or (sermons.get(lang) or {}).get('outline')), {})
        template["sermon"]["content"]["origin_text"] = '{title}<br/>{bible}<br/>{speaker}<br/>{outline}'.format(
            title=sermon_variant.get('title', ''),
            bible=sermon_variant.get('bible', ''),
            speaker=sermon_variant.get('speaker', ''),
            outline=sermon_variant.get('outline', ''),
        )

        order = template["order"]
        temp = []
        # Regenerate the arrangement, preserving styles and manual pages below.
        for item in order:
            if item in template:
                if item == 'song':
                    for song in songs:
                        if slides:
                            match_style = next((x['style'] for x in slides if x['id'] == song['id']), None)
                            if match_style:
                                song['style'] = match_style
                            else:
                                song['style'] = style
                        else:
                            song['style'] = style
                        temp.append(song)
                else:
                    temp.append(template[item])
        temp = _preserve_slide_order(temp, slides)
        setting = {"slide_order": order, "assets": []}
        if previous_presentation:
            setting.update(previous_presentation.get('setting', {}))
        worship_json = {"setting": setting, "slides": temp}
        worship_json = language_version_order_parser(worship_json)

    else:
        worship_date = Utils.get_worship_date(id)[0]
        worship_json = worship

    path = os.path.join(root, 'json')
    if not os.path.exists(path):
        os.makedirs(path, exist_ok=True)

    json_file = os.path.join(path, '{}_{}.json'.format(worship_date, id))
    # simplify json data
    worship_json = simplify_json(worship_json)
    with open(json_file, "w", encoding="utf-8") as f:
        json.dump(worship_json, f, indent=4, ensure_ascii=False, sort_keys=True)

    return json_file

def get_report(id):
    root = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), 'files')
    report_file = os.path.join(root, 'pdf', '{}.html'.format(id))
    if os.path.exists(report_file):
        with open(report_file, "r", encoding="utf-8") as f:
            return f.read(), 1
    report_file = os.path.join(root, 'pdf', '0.html')
    with open(report_file, 'r', encoding='utf-8') as f:
        return f.read(), 0

def save_report(id, html):
    root = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), 'files')
    report_file = os.path.join(root, 'pdf', '{}.html'.format(id))
    with open(report_file, 'w', encoding='utf-8') as f:
        f.write(html)

def _get_report(id):
    root = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), 'files')
    template_file = os.path.join(root, 'pdf_template.json')
    with open(template_file, "r", encoding="utf-8") as f:
        template = json.loads(f.read())
    #this_week = Utils.get_worship(id)

    '''
    announce = [[re.search('(^[^\[]+)', x['info'])[0], re.findall('\[[^\]]+\](.+)$', x['info'])] for x in info if
             x['type'] == 'announcement']
    a_origin = ''
    a_region = ''
    for a in announce:
        a_origin += '<li>' + a[0] + '</li>'
        if a[1]:
            a_region += '<li>' + a[1][0] + '</li>'

    a_origin = '<ul>' + a_origin + '</ul>' if a_origin else ''
    a_region = '<ul>' + a_region + '</ul>' if a_region else ''

    caring = [[re.search('(^[^\[]+)', x['info'])[0], re.findall('\[[^\]]+\](.+)$', x['info'])] for x in info if x['type'] == 'caring']

    c_origin = ''
    c_region = ''
    for c in caring:
        c_origin += '<li>' + c[0] + '</li>'
        if c[1]:
            c_region += '<li>' + c[1][0] + '</li>'
    c_origin = '<ul>' + c_origin + '</ul>' if c_origin else ''
    c_region = '<ul>' + c_region + '</ul>' if c_region else ''
    '''
    return template

def create_xml(worship):
    theme = '<?xml version="1.0" encoding="utf-8"?>\n<Easyslides>\n<ListItem>\n<ListHeader>\n<FormatData>\n'
    theme += conf["easyslides"]["templates"]["theme"][0]
    theme += "</FormatData>\n<Notes />\n</ListHeader>\n"
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), 'files', 'xml', worship[0]["date"])
    if not os.path.exists(path):
        os.makedirs(path, exist_ok=True)
    itemNo = 1
    for w in worship:
        filename = re.sub('(:|,)', '', w['title'])
        song_list = "<Item>\n<ItemID>IE;{}.esi</ItemID>\n<Title1>{}</Title1>\n<Folder/>\n<FormatData></FormatData>\n</Item>\n".format(filename, w["title"])
        song_theme = '<?xml version="1.0" encoding="utf-8"?>\n<Easyslides>\n<Item>\n<Type>I</Type>'
        song_theme += "<Title1>" + w["title"] + "</Title1>\n"
        if w["type"] == "s":
            song_theme += "<CurItemNo>" + str(itemNo) +"</CurItemNo>\n<Contents>"
            for lyrics in w["content"]:
                song_theme += "\n[{}]\n{}".format(lyrics["name"], lyrics["origin"].replace('<br>', '\n'))
                if lyrics["region"] != "":
                    song_theme += "\n[region 2]\n{}".format(lyrics["region"].replace('<br>', '\n'))
            song_theme += "\n</Contents>\n<Sequence>" + w["sequence"] + "</Sequence>\n"
        elif w["type"] == "i":
            song_theme += "<BibleReference>B0;ASV;;48;3;8;3;8;" + "</BibleReference>"
            song_theme += "<CurItemNo>" + str(itemNo) + "</CurItemNo>\n<Contents>[1]" + w["notes"] + "</Contents>"
            song_theme += "<Copyright>" + w["version"] + "</Copyright>"
        song_theme += conf["easyslides"]["templates"]["song"][0]
        song_theme = re.sub('(\n)+', '\n', song_theme)
        itemNo += 1
        with open(os.path.join(path, '{}.esi'.format(filename)), "w", encoding="utf_8_sig") as f:
            f.write(song_theme)
            theme += song_list
    theme += "</ListItem>\n</Easyslides>"
    theme = re.sub(r'(\n)+', r'\n', theme)
    with open(os.path.join(path, '{}.esw'.format(worship[0]["date"])), "w", encoding="utf_8_sig") as f:
        f.write(theme)

    return zip_file(path)

def zip_file(path):
    root = os.path.basename(path)
    zip_file_name = os.path.join(os.path.dirname(path), '{}.zip'.format(os.path.basename(path)))
    try:
        with ZipFile(zip_file_name, 'w') as zipObj:
            for folderName, subfolders, filenames in os.walk(path):
                for filename in filenames:
                    filepath = os.path.join(folderName, filename)
                    zipObj.write(filepath, arcname=os.path.join(root, filename))
    except Exception as e:
        print(e)
    return zip_file_name

def allsundays(year=None):
    now = datetime.now()
    coming_sunday = (now + timedelta(days=6-now.weekday())).strftime("%Y-%m-%d")
    if not year:
        year = now.year
    else:
        year = int(year)
    d = date(year, 1, 1)
    d += timedelta(days=6 - d.weekday())  # First Sunday
    sundays = []
    sundays.append(d.strftime("%Y-%m-%d"))
    while True:
        d += timedelta(days=7)
        if d.year > year:
            break
        sundays.append(d.strftime("%Y-%m-%d"))

    # return the coming sunday as well as all sundays
    return [coming_sunday, sundays]

def match_bible_books(book):
    '''
    :param book: book name as full name or short name
    :return: book index for easyslide, None if not found
    '''

    full_name = ['', 'GENESIS', 'EXODUS', 'LEVITICUS', 'NUMBERS', 'DEUTERONOMY', 'JOSHUA', 'JUDGES', 'RUTH', '1 SAMUEL', '2 SAMUEL', '1 KINGS', '2 KINGS', '1 CHRONICLES', '2 CHRONICLES', 'EZRA', 'NEHEMIAH', 'ESTHER', 'JOB', 'PSALMS', 'PROVERBS', 'ECCLESIASTES', 'SONG OF SOLOMON', 'ISAIAH', 'JEREMIAH', 'LAMENTATIONS', 'EZEKIEL', 'DANIEL', 'HOSEA', 'JOEL', 'AMOS', 'OBADIAH', 'JONAH', 'MICAH', 'NAHUM', 'HABAKKUK', 'ZEPHANIAH', 'HAGGAI', 'ZECHARIAH', 'MALACHI', 'MATTHEW', 'MARK', 'LUKE', 'JOHN', 'ACTS', 'ROMANS', '1 CORINTHIANS', '2 CORINTHIANS', 'GALATIANS', 'EPHESIANS', 'PHILIPPIANS', 'COLOSSIANS', '1 THESSALONIANS', '2 THESSALONIANS', '1 TIMOTHY', '2 TIMOTHY', 'TITUS', 'PHILEMON', 'HEBREWS', 'JAMES', '1 PETER', '2 PETER', '1 JOHN', '2 JOHN', '3 JOHN', 'JUDE', 'REVELATION']
    short_name = ['', 'GEN', 'EXO', 'LEV', 'NUM', 'DEU', 'JOS', 'JDG', 'RUT', '1SA', '2SA', '1KI', '2KI', '1CH', '2CH', 'EZR', 'NEH', 'EST', 'JOB', 'PSA', 'PRO', 'ECC', 'SNG', 'ISA', 'JER', 'LAM', 'EZK', 'DAN', 'HOS', 'JOL', 'AMO', 'OBA', 'JON', 'MIC', 'NAM', 'HAB', 'ZEP', 'HAG', 'ZEC', 'MAL', 'MAT', 'MRK', 'LUK', 'JHN', 'ACT', 'ROM', '1CO', '2CO', 'GAL', 'EPH', 'PHP', 'COL', '1TH', '2TH', '1TI', '2TI', 'TIT', 'PHM', 'HEB', 'JAS', '1PE', '2PE', '1JN', '2JN', '3JN', 'JUD', 'REV']
    if book.upper() not in full_name:
        if book.upper() not in short_name:
            return None
        else:
            return short_name.index(book.upper())
    else:
        return full_name.index((book.upper()))

def merge_song_languages(lang, lang_2):
    languages = []
    for value in (lang, lang_2):
        for language in (value or '').split(','):
            language = language.strip()
            if language and language not in languages:
                languages.append(language)
    return ','.join(languages)

def migrate_song_languages():
    connection = dB.open(dB.db_name)
    try:
        with connection:
            cursor = connection.cursor()
            rows = cursor.execute('select song_id, lang, lang_2 from songs').fetchall()
            merged_languages = {
                song_id: merge_song_languages(lang, lang_2)
                for song_id, lang, lang_2 in rows
            }
            cursor.executemany(
                'update songs set lang=? where song_id=?',
                [(merged_languages[song_id], song_id) for song_id in merged_languages],
            )
            presentation_rows = cursor.execute(
                "select rowid, song_id, version from presentation "
                "where type='song' and (version is null or trim(version)='')"
            ).fetchall()
            cursor.executemany(
                'update presentation set version=? where rowid=?',
                [(merged_languages.get(song_id, ''), row_id)
                 for row_id, song_id, _ in presentation_rows
                 if song_id in merged_languages],
            )
        return len(rows)
    finally:
        connection.close()

def update_table(old):
    #sql = "alter table presentation add langs TEXT"
    #result = dB.run(sql)
    for r in old:
        print('update {} with sequence {}'.format(r['id'], r['sequence']))
        lang_txt = merge_song_languages(r['lang'], r['lang_2'])

        sql = "update songs set content=?, sequence=?, lang=? where song_id=?"
        dB.run_para(sql, [str(r['content']), r['sequence'], lang_txt, r['id']])
        sql = 'update presentation set version=? where song_id=?'
        dB.run_para(sql, [lang_txt, r['id']])

def update_sequence():
    sql = "select song_id, worship_id, sequence from presentation"
    result = dB.run(sql)
    sequence = []
    for r in result:
        if r[2] != '':
            sequence.append(dict(song_id=r[0], worship_id=r[1], sequence=r[2]))

    for s in sequence:
        sql = "update presentation set sequence=? where song_id=? and worship_id=?"
        ss = convert_sequence(s["sequence"])
        print(sql, ss, s["song_id"], s["worship_id"])
        dB.run_para(sql, [ss, s["song_id"], s["worship_id"]])

def convert_sequence(sequence):
    sequence = sequence.split(',')
    new_sequence = []
    v = []
    c = []
    p = []
    o = []
    b = []
    t = []

    for s in sequence:
        if re.match('v\d?', s) or re.match('\d', s):
            if s not in v:
                v.append(s)
            if v.index(s) == 0:
                new_sequence.append('v')
            else:
                new_sequence.append('v{}'.format(v.index(s)+1))
        elif re.match('c\d?', s):
            if s not in c:
                c.append(s)
            if c.index(s) == 0:
                new_sequence.append('c')
            else:
                new_sequence.append('c{}'.format(c.index(s)+1))
        elif re.match('b\d?', s):
            if s not in b:
                b.append(s)
            if b.index(s) == 0:
                new_sequence.append('b')
            else:
                new_sequence.append('b{}'.format(b.index(s)+1))
        elif re.match('p\d?', s):
            if s not in p:
                p.append(s)
            if p.index(s) == 0:
                new_sequence.append('pre')
            else:
                new_sequence.append('pre{}'.format(p.index(s)+1))
        elif s == 'f':
            if s not in o:
                o.append(s)
            if o.index(s) == 0:
                new_sequence.append('out')
            else:
                new_sequence.append('out{}'.format(o.index(s)+1))
        elif s == 't':
            if s not in t:
                t.append(s)
            if t.index(s) == 0:
                new_sequence.append('tag')
            else:
                new_sequence.append('tag{}'.format(t.index(s)+1))
    if len(v) > 1:
        new_sequence = [re.sub('^v$', 'v1', x) for x in new_sequence]
    if len(c) > 1:
        new_sequence = [re.sub('^c$', 'c1', x) for x in new_sequence]
    if len(p) > 1:
        new_sequence = [re.sub('^pre$', 'pre1', x) for x in new_sequence]
    if len(o) > 1:
        new_sequence = [re.sub('^out$', 'out1', x) for x in new_sequence]
    if len(b) > 1:
        new_sequence = [re.sub('^b$', 'b1', x) for x in new_sequence]
    if len(t) > 1:
        new_sequence = [re.sub('^tag$', 'tag1', x) for x in new_sequence]


    return ','.join(new_sequence)
def get_lyrics_json(p, content, lang, title, lang_2=None):
    region = re.findall('\[region\s2\][^<]*', content)
    content = re.sub('\[region\s2\][^<]*', '', content)
    lyrics = re.findall('<([0-9a-zA-Z\-]+)>([^<]+)<\/[0-9a-zA-Z\-]+>', content)
    verse = []
    bridge = []
    pre_chorus = []
    chorus = []
    outro = []
    tag = []
    verse1 = []
    bridge1 = []
    pre_chorus1 = []
    chorus1 = []
    outro1 = []
    tag1 = []
    r = 0
    region = [re.sub('(^\r?\n?)|(\r?\n?$)', '', x.replace('[region 2]', '')) for x in region]
    for l in lyrics:
        ll = re.sub('(^\r?\n?)|(\r?\n?$)', '', l[1])
        if l[0] == 'verse' or re.match('\d', l[0]):
            verse.append(ll)
            if region:
                try:
                    verse1.append(region[r])
                except Exception as e:
                    pass
        elif re.match('chorus\d?', l[0]):
            chorus.append(ll)
            if region:
                try:
                    chorus1.append(region[r])
                except Exception as e:
                    pass
        elif re.match('bridge\d?', l[0]):
            bridge.append(ll)
            if region:
                try:
                    bridge1.append(region[r])
                except Exception as e:
                    pass
        elif re.match('pre-chorus\d?', l[0]) or l[0] == 'prechorus':
            pre_chorus.append(ll)
            if region:
                try:
                    pre_chorus1.append(region[r])
                except Exception as e:
                    pass
        elif l[0] == 'f':
            outro.append(ll)
            if region:
                try:
                    outro1.append(region[r])
                except Exception as e:
                    pass
        elif l[0] == 'tag':
            tag.append(ll)
            if region:
                try:
                    tag1.append(region[r])
                except Exception as e:
                    pass
        r += 1
    if p == 0:
        verse = [dict(lang=lang, title=title, content=verse)]
        if verse1:
            verse.append(dict(lang=lang_2, title=title, content=verse1))
        pre_chorus = [dict(lang=lang, title=title, content=pre_chorus)]
        if pre_chorus1:
            pre_chorus.append(dict(lang=lang_2, title=title, content=pre_chorus1))
        chorus = [dict(lang=lang, title=title, content=chorus)]
        if chorus1:
            chorus.append(dict(lang=lang_2, title=title, content=chorus1))
        bridge = [dict(lang=lang, title=title, content=bridge)]
        if bridge1:
            bridge.append(dict(lang=lang_2, title=title, content=bridge1))
        tag = [dict(lang=lang, title=title, content=tag)]
        if tag1:
            tag.append(dict(lang=lang_2, title=title, content=tag1))
        outro = [dict(lang=lang, title=title, content=outro)]
        if outro1:
            outro.append(dict(lang=lang_2, title=title, content=outro1))
        temp = [dict(name='verse', lyrics=verse), dict(name='pre-chorus',  lyrics=pre_chorus), dict(name='chorus', lyrics=chorus), dict(name='bridge',  lyrics=bridge), dict(name='tag',  lyrics=tag), dict(name='outro',  lyrics=outro)]
    elif p == 1:
        temp_l = [dict(name='verse', lyrics=verse)]
        if pre_chorus:
            temp_l.append(dict(name='pre-chorus', lyrics=pre_chorus))
        if chorus:
            temp_l.append(dict(name='chorus', lyrics=chorus))
        if bridge:
            temp_l.append(dict(name='bridge', lyrics=bridge))
        if tag:
            temp_l.append(dict(name='tag', lyrics=tag))
        if outro:
            temp_l.append(dict(name='outro', lyrics=outro))
        temp = [dict(lang=lang, version=lang, title=title, lyrics=temp_l)]
        if lang_2:
            temp_l = [dict(name='verse', lyrics=verse1)]
            if pre_chorus:
                temp_l.append(dict(name='pre-chorus', lyrics=pre_chorus1))
            if chorus:
                temp_l.append(dict(name='chorus', lyrics=chorus1))
            if bridge:
                temp_l.append(dict(name='bridge', lyrics=bridge1))
            if tag:
                temp_l.append(dict(name='tag', lyrics=tag1))
            if outro:
                temp_l.append(dict(name='outro', lyrics=outro1))
            temp.append(dict(lang=lang_2, version=lang_2, title='', lyrics=temp_l))
    return temp

def convert_songs(p=0):
    sql = 'update songs set lang_2 = "zh-pinyin" where lang_2 = "zh-pingyin"'
    result = dB.run(sql)

    sql = "select s.title, s.author, s.lang, s.lang_2, s.song_key, s.sequence, s.bible_verse, s.lyricist, s.book, s.copyright, s.ccli, s.content, s.song_id as id from songs s order by s.song_id"
    result = dB.run(sql)
    songs = []
    for r in result:
        ll = get_lyrics_json(p, r[11], r[2], r[0], r[3])
        songs.append({'id': r[12], 'content': json.dumps(ll), 'sequence': convert_sequence(r[5]), 'lang': r[2], 'lang_2': r[3]})
    update_table(songs)
    update_sequence()
    if p == 1:
        migrate_song_languages()