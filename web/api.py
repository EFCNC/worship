from flask import Blueprint, request, send_file
from app import utils as Utils
from app import tools as Tools
import os

api = Blueprint('api', __name__, template_folder='templates')
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}

# Worship section
@api.route("/worship/<id>/json", methods=["GET", "POST"])
def edit_worship_json(id):
    '''
    :param id: worship_id
    :return: none
    '''
    if request.method == 'GET':
        return Tools.get_worship_json(id)
    content = request.get_json()
    if content:
        result = Tools.create_json(int(id), content)
        return result, 200
    return "No Json is provided", 400

@api.route("/worship/<id>/edit", methods=["POST", "GET"])
def edit_worship(id):
    '''
    :param id: worship_id
    :return: dB result
    '''

    if request.method == 'POST':
        content = request.get_json()
        Utils.edit_songset(int(id), content)
        return '', 200
    result = Tools.create_json(int(id))
    if result == '':
        return "No song is arranged", 500
    return result, 200

@api.route("/worship/<id>/export")
def export(id):
    '''
    function allows slides to be export to html in the case when internet is down
    :param id: worship_id
    :return: return zip file name, so it can be downloaded
    '''

    try:
        result = Tools.create_html(id)
        return result, 200
    except Exception as e:
        return e, 500

@api.route("/worship/<id>/preview")
def preview(id):
    slides = Utils.get_worship_songs(id)
    return slides

@api.route("/languages")
def get_language():
    return Utils.get_lang()

@api.route("/info/translate", methods=["POST", "DELETE", "PUT"])
def add_info_language():
    info = request.get_json()
    if request.method == 'DELETE':
        return Utils.delete_translation(info['id'])
    if request.method == 'PUT':
        return Utils.edit_translation(info['id'], info['content'])
    return Utils.add_translation('info', info['id'], info['content'], info['lang'])

@api.route("/info/<id>")
def get_info(id):
    info = Utils.get_info(id)
    return info

@api.route("/info/edit", methods=["POST"])
def edit_info():
    info = request.get_json()
    result = Utils.add_info(info)
    return result

@api.route("/calendar/<id>", methods=["POST", "PUT", "GET"])
def edit_calendar(id):
    if request.method == 'GET':
        return Utils.get_calendar_by_id(int(id))
    info = request.get_json()
    if request.method == 'PUT':
        column, calendar = Utils.add_calendar(info["date"])
    elif request.method == 'POST':
        column, calendar = Utils.update_calendar(id, info["date"], info["name"])
    return calendar

@api.route("/info/duplicate")
def duplicate_info():
    d1 = request.args.get('d1', None)
    d2 = request.args.get('d2', None)
    return Utils.duplicate_info(d1, d2)

@api.route("/info/delete/<id>")
def del_info(id):
    return Utils.del_info_by_id(id)

@api.route("/upload",  methods=["POST"])
def upload():
    if 'file' not in request.files:
        msg = 'No file part'
        return msg, 400
    file = request.files['file']

    # check if the file has been uploaded
    if file and __allowed_file(file.filename):
        filename = file.filename
        root = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), 'web', 'static', 'img')
        try:
            file.save(os.path.join(root, filename))
            return '/static/img/{}'.format(filename), 200
        except Exception as e:
            return e, 500

@api.route("/download")
def download():
    file = request.args.get('file', None)
    return send_file(file, as_attachment=True)

# Song section
@api.route("/song/<id>", methods=["POST", "DELETE", "GET"])
def get_song(id):
    '''
    :param id: song_id
    :return: return song content
    '''
    if request.method == "POST":
        song = request.get_json()
        result = Utils.edit_song(id, song)
        return result
    if request.method == "GET":
        content = Utils.get_song_by_id(id)
        return content
    if request.method == "DELETE":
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
    content = Utils.get_songs_para(days, yes)
    return content

@api.route("/song/add", methods=["POST"])
def add_song():
    '''
    :param song: Form data of song content
    :return: 400 when title already in current dB
    '''

    song = request.get_json()
    title = next((x['value'] for x in song if x['name'] == 'title'), None)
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
        data = request.get_json()
        try:
            Utils.update_groups(data['id'], data['add'], data['remove'])
            return Utils.get_teams()
        except Exception as e:
            return e, 400
    details = request.args.get('details', None)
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
    if request.method == "DELETE":
        worship_id = request.args.get('worship_id', None)
        Utils.delete_team(id)
        if worship_id:
            people = Utils.get_team_present(worship_id)
            return people, 200
        return [], 200
    if request.method == "POST":
        data = request.get_json()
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

    if request.method == 'POST':
        content = request.get_json()
        if 'pre_id' in content and content['pre_id'] == 0:
            content['worship_id'] = Utils.get_worship_id(dd)[0]
        return Utils.edit_role(dd, content)
    elif request.method == 'PUT':
        content = request.get_json()
        return Utils.edit_role(dd, content, True)
    elif request.method == 'DELETE':
        content = request.get_json()
        return Utils.remove_role(dd, content)

@api.route("/roles/user/<id>", methods=["GET"])
def mark_user(id):
    '''
    :param id: user id
    :param mark: 1=unavailable, 0=available
    :param date: worship date
    :return: nothing, if error return 500
    '''
    mark = request.args.get('mark', 0)
    date = request.args.get('date', None)
    result = Utils.edit_user_schedule(int(id), int(mark), date)
    return result

@api.route("/rollcall/<id>", methods=["POST", "GET"])
def edit_rollcall(id):
    if request.method == "GET":
        group = request.args.get('group', None)
        if group:
            total1, present1 = Utils.get_present_by_group(int(id) - 1)
            total2, present2 = Utils.get_present_by_group(int(id) - 2)
            return [[total1, present1], [total2, present2]]
        return Utils.get_team_present(id), 200
    data = request.get_json()
    r = Utils.update_rollcall(id, data)
    if r[1] == 200:
        return Utils.get_team_present(id), 200
    return r[0], 400

@api.route("/translate", methods=["POST"])
def translate():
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

@api.route("/query", methods=["GET"])
def sql():
    sql = request.args.get('sql', None)
    return Utils.run_sql(sql)

def __allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS