from datetime import date as Date
from pathlib import Path

from flask import Blueprint, abort, current_app, g, request, send_file
from app import utils as Utils
from app import tools as Tools
import os

api = Blueprint('api', __name__, template_folder='templates')
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}


def _authorize(permission, *, mutation=False):
    from web.permissions import require_permission
    require_permission(permission)
    if mutation:
        from web.auth import check_csrf
        check_csrf()


def _numeric_id(value):
    if not value or len(value) > 19 or not value.isascii() or not value.isdecimal():
        abort(400)
    number = int(value)
    if number > 9223372036854775807:
        abort(400)
    return number


def _song_fields(content, *, editing=True):
    allowed = {'title', 'author', 'lang', 'lang_2', 'song_key', 'sequence', 'bible_verse',
               'lyricist', 'book', 'copyright', 'ccli', 'content', 'video', 'score', 'abc'}
    if editing:
        allowed.add('bible')
    if not isinstance(content, list):
        abort(400)
    for field in content:
        if not isinstance(field, dict) or not isinstance(field.get('name'), str) or field['name'] not in allowed or 'value' not in field:
            abort(400)
        value = field['value']
        if isinstance(value, list) and field['name'] in {'video', 'score', 'abc'}:
            if any(not isinstance(item, str) for item in value):
                abort(400)
        elif isinstance(value, (dict, list)):
            abort(400)
    return content

# Worship section
@api.route("/worship/<id>/json", methods=["GET", "POST"])
def edit_worship_json(id):
    '''
    :param id: worship_id
    :return: none
    '''
    if request.method in ('GET', 'HEAD'):
        return Tools.get_worship_json(_numeric_id(id))
    _authorize('slides.edit', mutation=True)
    content = request.get_json()
    if content:
        result = Tools.create_json(_numeric_id(id), content)
        return result, 200
    return "No Json is provided", 400

@api.route("/worship/<id>/edit", methods=["POST"])
def edit_worship(id):
    '''
    :param id: worship_id
    :return: dB result
    '''

    _authorize('worship.edit', mutation=True)
    content = request.get_json(silent=True)
    if not isinstance(content, list):
        abort(400)
    try:
        result = Utils.edit_songset(_numeric_id(id), content)
    except (TypeError, KeyError, ValueError):
        abort(400)
    if isinstance(result, Exception):
        abort(500)
    return '', 200


@api.post('/worship/<id>/refresh')
def refresh_worship(id):
    _authorize('slides.edit', mutation=True)
    result = Tools.create_json(_numeric_id(id))
    if result == '':
        return "No song is arranged", 500
    return result, 200

@api.route("/worship/<id>/export", methods=["POST"])
def export(id):
    '''
    function allows slides to be export to html in the case when internet is down
    :param id: worship_id
    :return: return zip file name, so it can be downloaded
    '''

    _authorize('slides.edit', mutation=True)
    _numeric_id(id)
    try:
        result = Tools.create_html(id)
        return result, 200
    except Exception:
        return {'error': 'Presentation export failed'}, 500

@api.route("/worship/<id>/preview")
def preview(id):
    slides = Utils.get_worship_songs(_numeric_id(id))
    return slides

@api.route("/info/<int:id>")
def get_info(id):
    _authorize('info.manage')
    return Utils.get_info(id)

@api.route("/info/edit", methods=["POST"])
def edit_info():
    _authorize('info.manage', mutation=True)
    info = request.get_json()
    result = Utils.add_info(info)
    return result

@api.route("/calendar/<id>", methods=["POST", "PUT", "GET"])
def edit_calendar(id):
    if request.method in ('GET', 'HEAD'):
        _authorize('calendar.manage')
        return Utils.get_calendar_by_id(_numeric_id(id))
    _authorize('calendar.manage', mutation=True)
    info = request.get_json()
    if request.method == 'PUT':
        column, calendar = Utils.add_calendar(info["date"])
    elif request.method == 'POST':
        column, calendar = Utils.update_calendar(id, info["date"], info["name"])
    return calendar

@api.route("/info/duplicate", methods=["POST"])
def duplicate_info():
    _authorize('info.manage', mutation=True)
    d1 = request.args.get('d1', None)
    d2 = request.args.get('d2', None)
    return Utils.duplicate_info(d1, d2)

@api.route("/info/delete/<id>", methods=["DELETE"])
def del_info(id):
    _authorize('info.manage', mutation=True)
    return Utils.del_info_by_id(id)

@api.route("/upload",  methods=["POST"])
def upload():
    _authorize('slides.edit', mutation=True)
    if 'file' not in request.files:
        msg = 'No file part'
        return msg, 400
    file = request.files['file']

    # check if the file has been uploaded
    if file and __allowed_file(file.filename):
        # Keep existing spaces and Unicode photo names while discarding any
        # browser-supplied directory components (including Windows separators).
        filename = file.filename.replace('\\', '/').rsplit('/', 1)[-1]
        if not filename or any(ord(c) < 32 or c in '<>:"|?*' for c in filename) or not __allowed_file(filename):
            abort(400)
        root = Path(__file__).resolve().parents[1] / 'web' / 'static' / 'img'
        target = (root / filename).resolve()
        if target.parent != root.resolve():
            abort(400)
        try:
            file.save(target)
            return '/static/img/{}'.format(filename), 200
        except OSError:
            return {'error': 'Image could not be saved'}, 500
    return {'error': 'Choose a supported image file'}, 400

@api.route("/download")
def download():
    file = request.args.get('file', None)
    if not file:
        abort(404)
    project = Path(__file__).resolve().parents[1]
    try:
        target = Path(file)
        if not target.is_absolute():
            target = project / target
        target = target.resolve()
        roots = [(project / 'files' / directory).resolve() for directory in ('json', 'html', 'pdf')]
        # The Files page also lists administrator-configured EasySlides and
        # JSON export folders, which may legitimately be outside the checkout.
        for section in ('worship', 'easyslides'):
            configured = Utils.conf.get(section, {}).get('path')
            if configured:
                configured = Path(configured.format(''))
                if not configured.is_absolute():
                    configured = project / configured
                roots.append(configured.resolve())
        capture = Path(current_app.config.get('AUTH_CAPTURE_DIRECTORY', project / '.auth-mail')).resolve()
        private = [Path(current_app.config.get(name, project / 'db' / default)).resolve()
                   for name, default in (('AUTH_DATABASE', 'auth.db'), ('AUTH_TEAM_DATABASE', 'worship.db'))]
        allowed_type = target.suffix.lower() in {'.zip', '.json', '.xml', '.html', '.pdf', '.esi', '.esw'}
        if (not allowed_type or not target.is_file() or target.is_relative_to(capture)
                or target in private or not any(target.is_relative_to(root) for root in roots)):
            abort(404)
    except (OSError, ValueError):
        abort(404)
    # The saved report directory is distinct from the public presentation exports.
    if target.is_relative_to((project / 'files' / 'pdf').resolve()) or target.suffix.lower() == '.pdf':
        _authorize('reports.manage')
    return send_file(target, as_attachment=True)

# Song section
@api.route("/song/<id>", methods=["POST", "DELETE", "GET"])
def get_song(id):
    '''
    :param id: song_id
    :return: return song content
    '''
    if request.method == "POST":
        _authorize('songs.edit', mutation=True)
        song = _song_fields(request.get_json(silent=True))
        result = Utils.edit_song(id, song)
        return result
    if request.method in ('GET', 'HEAD'):
        content = Utils.get_song_by_id(id)
        return content
    if request.method == "DELETE":
        _authorize('songs.edit', mutation=True)
        return Utils.delete_song_by_id(id)

@api.route("/songs")
@api.route("/songs/<ids>")
def list_song(ids=None):
    '''
    :param ids: song_ids in comma
    :return: return list of songs
    '''
    if ids:
        return Utils.get_songs(ids)
    else:
        songs = Utils.get_songs()
        return songs[:5]

@api.route("/songs/ranking/<days>/<yes>")
@api.route("/songs/ranking/<days>")
def get_song_ranking(days, yes=None):
    '''
    :param days: ranking within days
    :return: return list of songs
    '''
    content = Utils.get_songs_para(_numeric_id(days), yes)
    return content

@api.route("/song/add", methods=["POST"])
def add_song():
    '''
    :param song: Form data of song content
    :return: 400 when title already in current dB
    '''

    _authorize('songs.edit', mutation=True)
    song = _song_fields(request.get_json(silent=True), editing=False)
    title = next((x['value'] for x in song if x['name'] == 'title'), None)
    if not isinstance(title, str) or not title.strip():
        abort(400)
    result = Utils.get_song_by_title(title)
    if result:
        return "{} already exist".format(title), 400
    song_id = Utils.add_song(song)
    if song_id:
        return str(song_id), 200
    return "Unknown Error!!", 500

@api.route("/sheet/<id>")
def music_1(id):
    err, xml = Tools.get_song_xml(id)
    if err == -1:
        return xml, 400
    return xml


@api.route("/groups", methods=["GET", "POST"])
def get_groups():
    if request.method == "POST":
        _authorize('people.edit', mutation=True)
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or not {'id', 'add', 'remove'}.issubset(data):
            abort(400)
        try:
            Utils._update_groups(_numeric_id(str(data['id'])), data['add'], data['remove'])
            return Utils.get_teams()
        except (TypeError, ValueError):
            abort(400)
    details = request.args.get('details', None)
    _authorize('people.view')
    groups = Utils.get_groups(details)
    return groups, 200

@api.route("/search/song")
def search_song():
    '''
    :param keywords: search keywords
    :return: dict with matched song results. left=songs from imported dB, right=songs from current dB
    '''

    keywords = request.args.get('keywords', None)
    if keywords is None:
        return {"No keyword provided!"}, 400
    right = Utils.search_song_efcnc(keywords)
    left = Utils.search_songs(keywords)
    # remove title from left if it's already in current dB
    left = [x for x in left if not any(y for y in right if y['title'] == x['title'])]
    return {'left': left, 'right': right}, 200

@api.route("/backgrounds")
def list_bg():
    bg_files = Tools.get_background_files()
    return bg_files

@api.route("/sermon/<id>", methods=["GET", "POST"])
def edit_sermon(id):
    '''
    :id: worship id
    '''
    if request.method == 'POST':
        _authorize('worship.edit', mutation=True)
        sermon_data = request.get_json()
        Utils.update_sermon(sermon_data)
        return "good"
    sermon = Utils.get_worship(id)
    return sermon

# BibleAPI section
@api.route("/bible/books")
def list_book():
    '''
    :return: bible books
    '''

    result = Utils.bible_books('cmn_cuv')
    return result

@api.route("/search/bible")
def search_bible():
    '''
    :param keywords: search keywords
    :param page: pagination
    :param range: search range (OT, NT)
    :return: bible verses in dict list
    '''

    keywords = request.args.get('keywords', None)
    page = request.args.get('page', 0)
    range = request.args.get('range', None)
    page = int(page)*10
    result = Utils.search_bible(keywords, page, range)
    if result[1] != 200:
        return result
    verses = result[0]["data"]["verses"]
    return verses

# Team section
@api.route("/inst_team/<id>")
def arrange_team(id):
    '''
    :param id: worship_id
    :return: available team member, role, and current roster
    '''

    _authorize('schedule.edit')
    content = Utils.get_worship_teams(id)
    return {'team': content[0], 'inst': content[1], 'roster': content[2], 'marked': content[3]}

@api.route("/people", methods=["PUT", "POST"])
@api.route("/people/<id>", methods=["PUT", "POST", "GET", "DELETE"])
def edit_people(id=None):
    '''
    update people (team) with col name and value
    :param id - user_id
    :param json data with col name and new value
    :return 200
    '''
    _authorize('people.edit', mutation=request.method not in ('GET', 'HEAD'))
    if id is None or not id.isascii() or not id.isdecimal():
        return {'error': 'Provide a roster ID'}, 400
    if request.method not in ('POST', 'DELETE'):
        abort(405)
    if request.method == 'POST':
        data = request.get_json(silent=True)
        editable = {'name', 'name_2', 'title', 'email', 'line', 'line_id', 'discord', 'discord_id', 'other', 'phone', 'family_id', 'group', 'worship_id'}
        if not isinstance(data, list) or not data or any(
                not isinstance(field, dict) or len(field) != 1 or not set(field).issubset(editable)
                for field in data):
            return {'error': 'Unsupported people field'}, 400
        seen = set()
        normalized = []
        for field in data:
            key, value = next(iter(field.items()))
            key = {'line': 'line_id', 'discord': 'discord_id'}.get(key, key)
            if key in seen or (key != 'group' and isinstance(value, (dict, list))) or (
                    key == 'group' and (not isinstance(value, list) or any(not isinstance(item, (str, int)) for item in value))):
                return {'error': 'Invalid people field value'}, 400
            seen.add(key)
            normalized.append({key: value})
        data = normalized
        if 'worship_id' not in seen:
            return {'error': 'Provide a worship ID'}, 400
    if request.method == "DELETE":
        service = current_app.extensions.get('auth_store')
        if service:
            with service.transaction() as con:
                if con.execute('SELECT 1 FROM auth_accounts WHERE team_id=?', (int(id),)).fetchone():
                    return {'error': 'Linked roster records require server account maintenance to remove'}, 403
        elif Path(current_app.config.get('AUTH_DATABASE', Path(__file__).resolve().parents[1] / 'db' / 'auth.db')).is_file():
            # A missing secret must not silently remove the linked-record safeguard.
            return {'error': 'Configure authentication before removing roster records'}, 503
        worship_id = request.args.get('worship_id', None)
        Utils.delete_team(id)
        if worship_id:
            people = Utils.get_team_present(worship_id)
            return people, 200
        return [], 200
    if request.method == "POST":
        worship_id = next(x['worship_id'] for x in data if 'worship_id' in x)
        data = [x for x in data if 'worship_id' not in x]
        fields = [x for x in data if 'group' not in x]
        groups = [x for x in data if 'group' in x]
        if groups:
            groups = groups[0]['group']
        if int(id) == 0:
            r = Utils.add_teams(fields)
            if r[1] == 200:
                print("New user added", r[0])
                Utils.update_groups(r[0], groups)
                r = Utils.update_rollcall(worship_id, {'user_id': r[0], 'present': 1})
                if r[1] == 200:
                    people = Utils.get_team_present(worship_id)
                    return people, 200
                return r[0], r[1]
            return r[0], 400
        for field in fields:
            r = Utils.update_teams(id, field)
            if r[1] == 400:
                return r[0], 400
        if groups:
            r = Utils.update_groups(id, groups)
        people = Utils.get_team_present(worship_id)
        return people, 200


@api.route("/report/<id>", methods=["PUT"])
def save_report(id):
    '''
    :param id: id of the week
    :return: True or False
    :PUT: html content
    '''

    _authorize('reports.manage', mutation=True)
    _numeric_id(id)
    content = request.get_json()
    Tools.save_report(id, content['html'])
    return "Report Saved", 200

@api.route("/roles/<dd>", methods=["POST", "PUT", "DELETE"])
def edit_roles(dd):
    '''
    :param date: date for matching the availability of each team
    :return: available team on provided date
    :POST: update team/role/date
    '''

    _authorize('schedule.edit', mutation=True)
    content = request.get_json(silent=True)
    if not isinstance(content, dict):
        abort(400)
    role = content.get('role_id')
    try:
        # -1 is personal availability, never a publicly editable roster role.
        if isinstance(role, bool) or not isinstance(role, (str, int)) or int(role) <= 0:
            abort(400)
    except (TypeError, ValueError):
        abort(400)
    if request.method == 'POST':
        if 'pre_id' in content and content['pre_id'] == 0:
            content['worship_id'] = Utils.get_worship_id(dd)[0]
        return Utils.edit_role(dd, content)
    elif request.method == 'PUT':
        return Utils.edit_role(dd, content, True)
    elif request.method == 'DELETE':
        return Utils.remove_role(dd, content)

@api.route("/roles/user/<id>", methods=["POST"])
def mark_user(id):
    '''
    :param id: user id
    :param mark: 1=unavailable, 0=available
    :param date: worship date
    :return: nothing, if error return 500
    '''
    _authorize('schedule.availability.self', mutation=True)
    user = getattr(g, 'current_user', None)
    if not user or user['kind'] != 'member':
        return {'error': 'Sign in as a member to update your availability'}, 403
    if str(user['team_id']) != id:
        abort(403)
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        abort(400)
    mark, date = data.get('mark'), data.get('date')
    try:
        if type(mark) is not int or mark not in (0, 1) or not isinstance(date, str) or Date.fromisoformat(date).isoformat() != date:
            raise ValueError()
    except (TypeError, ValueError):
        return {'error': 'Provide a date and availability value'}, 400
    result = Utils.edit_user_schedule(user['team_id'], mark, date)
    return result

@api.route("/rollcall/<id>", methods=["POST", "GET"])
def edit_rollcall(id):
    if request.method in ('GET', 'HEAD'):
        group = request.args.get('group', None)
        if group:
            _authorize('reports.manage')
            total1, present1 = Utils.get_present_by_group(int(id) - 1)
            total2, present2 = Utils.get_present_by_group(int(id) - 2)
            return [[total1, present1], [total2, present2]]
        _authorize('people.view')
        return Utils.get_team_present(id), 200
    _authorize('attendance.manage', mutation=True)
    data = request.get_json()
    r = Utils.update_rollcall(id, data)
    if r[1] == 200:
        return Utils.get_team_present(id), 200
    return r[0], 400

@api.route("/translate", methods=["POST"])
def translate():
    _authorize('worship.edit', mutation=True)
    content = request.get_json()
    if 'text' not in content:
        return "Please provide text in the POST", 400
    if content["text"] == '':
        return "Please provide the text you would like to be translated!", 400
    target = content["target"]
    q = content["text"]
    if target == 'pinyin':
        pinyin = content["pinyin"]
        return Tools.get_pinyin(q, pinyin)
    return Tools.get_translation(q, target)

@api.route("/query", methods=["POST"])
def sql():
    if not (current_app.config.get('AUTH_DEVELOPMENT') and current_app.config.get('ALLOW_DEVELOPMENT_SQL')):
        abort(404)
    _authorize('permissions.manage', mutation=True)
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get('sql'), str):
        abort(400)
    sql = data['sql']
    return Utils.run_sql(sql)

def __allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS
