#coding: utf-8
import sys
import os.path
from datetime import datetime
import secrets
from threading import RLock

# Add the project root directory to sys.path
# __file__ is the path to the current script (web/index.py)
# os.path.dirname(__file__) is the directory of the current script (web/)
# os.path.join(os.path.dirname(__file__), '..') is the parent directory (project root)
# os.path.abspath(...) makes it an absolute path
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, project_root)


from flask import Flask, abort, current_app, g, redirect, render_template, request, session, url_for
from flask_socketio import SocketIO, emit
from app import utils as Utils
from app import tools as Tools
from web.api import api
from web.auth import init_auth, check_csrf
from web.permissions import can, has_permission, require_permission
import json

app = Flask(__name__)
init_auth(app)
# register blueprint of API
app.register_blueprint(api, url_prefix='/API')

# Add cache headers for static (profile picture) images to reduce bandwidth
@app.after_request
def add_cache_headers(response):
    if request.path.startswith('/static/img/'):
        # Cache images for 30 days
        response.headers['Cache-Control'] = 'public, max-age=2592000, immutable'
    return response

slides_data = {'pos': [0, 0], 'data': [], 'setting': {'slide_order': ["promote", "welcome", "announcement", "song", "sermon", "offering", "caring", "benediction"], 'assets': []}, 'msg': '', 'dynamic': '', 'key': 0, 'background': [], 'id': 0, 'assets': []}
client = {'admin': [], 'lead': [], 'musician': [], 'view': []}
operator_tokens = {}
client_lock = RLock()

# SocketIO section, for presentation control

socketio = SocketIO(app)

@socketio.on('connect')
def handle_connect(auth=None):
	if auth is not None and not isinstance(auth, dict):
		return False
	mode = (auth or {}).get('mode', 'view')
	if not isinstance(mode, str) or mode not in client:
		return False
	if mode in ('admin', 'lead'):
		csrf = (auth or {}).get('csrf')
		expected = session.get('csrf')
		if not isinstance(csrf, str) or not expected or not secrets.compare_digest(csrf, expected):
			return False
		if request.headers.get('Sec-Fetch-Site') == 'cross-site':
			return False
		permission = 'slides.edit' if mode == 'admin' else 'slides.control'
		if not has_permission(socket_identity(), permission):
			return False
	with client_lock:
		if mode in ('admin', 'lead'):
			prune_operators(mode)
		if mode in ('admin', 'lead') and client[mode]:
			return False
		client[mode].append(request.sid)
		if mode in ('admin', 'lead'):
			operator_tokens[request.sid] = request.cookies.get(current_app.config['AUTH_COOKIE_NAME'])


def socket_identity():
	# Socket.IO events retain the handshake cookies, so check the opaque token
	# against the database again on every privileged event, even after logout.
	service = current_app.extensions.get('auth_store')
	token = request.cookies.get(current_app.config['AUTH_COOKIE_NAME'])
	return service.identity(token) if service and token else None


def prune_operators(mode):
	service = current_app.extensions.get('auth_store')
	permission = 'slides.edit' if mode == 'admin' else 'slides.control'
	for sid in list(client[mode]):
		token = operator_tokens.get(sid)
		user = service.identity(token) if service and token else None
		if not has_permission(user, permission):
			client[mode].remove(sid)
			operator_tokens.pop(sid, None)
			socketio.emit('authorization_error', {'error': 'Slide control session has expired.'}, to=sid)


def authorized_socket_mode(permission, modes=('admin', 'lead')):
	mode = next((name for name in modes if request.sid in client[name]), None)
	if mode is None or not has_permission(socket_identity(), permission):
		if mode is not None:
			client[mode].remove(request.sid)
			operator_tokens.pop(request.sid, None)
		emit('authorization_error', {'error': 'Slide control requires an active authorized session.'})
		return None
	return mode

@socketio.on('disconnect')
def handle_disconnect():
	with client_lock:
		operator_tokens.pop(request.sid, None)
		known = False
		for connections in client.values():
			if request.sid in connections:
				connections.remove(request.sid)
				known = True
		if known and not any(client.values()):
			_init_slide()

@socketio.on('reload')
def reload_json():
	with client_lock:
		if not authorized_socket_mode('slides.edit', ('admin',)):
			return
		if __get_slide_json():
			emit('reload', slides_data, broadcast=True)

@socketio.on('sync_live_mode')
def sync_live_mode():
	# Lead is the source of truth when Admin first enters Live Mode. View
	# navigation is local, so the shared position remains Lead's position.
	with client_lock:
		if not authorized_socket_mode('slides.control', ('admin',)):
			return
		response = dict(slides_data)
		response['control_type'] = 'pos'
		response['target_mode'] = ''
		response['live_sync'] = True
		response['from'] = 'lead'
		emit('response', response, broadcast=True)

@socketio.on('control')
def handle_control(data):
	with client_lock:
		mode = authorized_socket_mode('slides.control')
		if not mode or not isinstance(data, dict):
			return
		control = data.get('type')
		value = data.get('value')
		target = data.get('mode', '')
		if not isinstance(target, str) or target not in ('', 'view', 'lead', 'admin', 'musician'):
			return
		if control == 'pos':
			if not isinstance(value, list) or len(value) != 2 or any(type(v) is not int or v < 0 for v in value):
				return
			# Admin edit mode has local navigation. Only live mode broadcasts.
			if mode == 'admin' and data.get('live_sync') is not True:
				return
			slides_data['dynamic'] = ''
			if slides_data['pos'][0] != value[0]:
				slides_data['key'] = 0
		elif control == 'msg' and isinstance(value, str) and len(value) <= 4096:
			pass
		else:
			# Do not let client input select arbitrary keys in presentation state.
			return
		slides_data[control] = value
		slides_data['from'] = mode
		response = dict(slides_data)
		response['control_type'] = control
		response['target_mode'] = target
		response['live_sync'] = mode == 'admin' and data.get('live_sync') is True
		emit('response', response, broadcast=True)

@socketio.on('msg')
def handle_announcement(data):
	with client_lock:
		if not authorized_socket_mode('slides.control'):
			return
		if isinstance(data, str) and len(data) <= 4096:
			emit('announcement', data, broadcast=True)

# Inject ID into page using context processor
@app.context_processor
def inject_worship_id():
    # This runs automatically before any template is rendered
    coming_sunday = __get_sundays()["sunday"]
    worship_id = Utils.get_worship_id(coming_sunday)[0]
    return dict(worship_id=worship_id)

# Rendering interfaces

# --------- Home and Profile Page ---------
@app.route("/")
def index():
	return render_template('home.html')

@app.route("/profile")
def profile():
	if not g.current_user:
		return redirect(url_for('auth.login'))
	return render_template('profile.html')

# -------- Worship Pages ---------
@app.route("/worship", endpoint="worship_home_base")
@app.route("/worship/edit", endpoint="worship_home_edit")
def worship_home():
	is_edit_route = request.path.rstrip('/').endswith('/worship/edit')
	if is_edit_route:
		require_permission('worship.edit')
	sundays = Tools.allsundays()
	worship = Utils.worship_list()
	worship = [{'date': x, 'worship': next((y for y in worship if y['date'] == x), -1)} for x in sundays[1]]
	return render_template('worship/worship.html', worship=worship, sundays=sundays, is_edit_route=is_edit_route)

@app.route("/worship/<id>")
@app.route("/worship/<id>/<tab>")
def worship_notes(id, tab=''):
	json_file = request.args.get('json', None)
	if json_file:
		require_permission('slides.edit')
		json_file = Tools.get_worship_json(id)
		if json_file:
			return render_template('json.html', json=json.dumps(json_file, indent=2, ensure_ascii=False, sort_keys=True), id=id)
		return "No Slides available", 400

	songs = Utils.get_worship_songs(id)
	w = Utils.worship_list(id)
	if w:
		w = w[0]
	return render_template('worship/notes.html', songs=songs, id=id, w=w, tab=tab)

@app.route("/worship/<id>/edit")
def worship_songs_editor(id):
	require_permission('worship.edit')
	songs = Utils.get_worship_songs(id)
	w = Utils.get_worship(id)
	return render_template('worship/songs.html', songs=songs, id=id, w=w)

@app.route("/worship/<id>/chords")
def get_weekly_chords(id):
	songs = Utils.get_worship_songs(id)
	ids = [str(song['id']) for song in songs]
	chords = Utils.get_song_chords(ids)

	for chord_data in chords:
		chord_id = chord_data.get("id")
    	# Find the matching weekly data for this specific song
		weekly_data = next((song for song in songs if str(song.get("id")) == str(chord_id)), None)

		if weekly_data and 'transpose' in weekly_data:
			t_val = weekly_data['transpose']
			chord_data['transpose_amount'] = int(t_val[0])
		else:
			chord_data['transpose_amount'] = 0

	return render_template('/worship/chords.html', chords=chords)

@app.route("/worship/<id>/sheets")
def get_weekly_sheets(id):
    songs = Utils.get_worship_songs(id)
    
    ids = [str(song['id']) for song in songs]
    sheets = Utils.get_song_sheet(ids)
    keys_1 = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
    keys_2 = ['C', 'Db', 'D', 'Eb', 'E', 'F', 'Gb', 'G', 'Ab', 'A', 'Bb', 'B']

    for sheet in sheets:
        sheet_id = sheet.get("id")
        print(sheet_id)
        weekly_data = next((song for song in songs if str(song.get("id")) == str(sheet_id)), None)

        if weekly_data and 'transpose' in weekly_data:
            t_val = weekly_data['transpose']
            print(int(t_val[0]))
            sheet['transpose_amount'] = int(t_val[0])
        else:
            sheet['transpose_amount'] = 0

        song_key = sheet.get('song_key')
        if song_key:
            keyof = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]
            if song_key in keys_1:
                k_init = keys_1.index(song_key)
                keys = keys_1
            else:
                k_init = keys_2.index(song_key)
                keys = keys_2
            
            keyof = [(x - k_init) % 12 for x in keyof]

            sheet['keyof_name'] = keys
            sheet['keyof'] = [keys[x] for x in keyof]

    return render_template('worship/sheets.html', sheets=sheets)

@app.route("/worship/schedule")
def schedule():
	now = datetime.now()
	year = str(now.year)
	sundays = __get_sundays()
	allsundays = sundays['all']
	assigned = []
	booked = [entry for entry in Utils.list_team(year) if entry['role_id'] != -1]
	for sun in allsundays:
		if any(x for x in booked if x['date'] == sun):
			assigned.append([sun, [x for x in booked if x['date'] == sun]])
		else:
			assigned.append([sun, []])
	team = Utils.list_team() if can('schedule.edit') else []
	if not can('schedule.edit'):
		# Only names already assigned to public service roles are needed for display.
		team = list({entry['id']: {'id': entry['id'], 'name': entry['name'], 'name_2': entry['name_2']} for entry in booked}.values())
	if can('schedule.edit'):
		marked = Utils.get_marked_user()
	elif can('schedule.availability.self') and g.current_user and g.current_user['team_id'] is not None:
		marked = [entry for entry in Utils.get_marked_user() if entry['id'] == g.current_user['team_id']]
	else:
		marked = []
	return render_template('worship/schedule.html', booked=assigned, team=team, marked=marked, sunday=sundays['sunday'])

@app.route("/song/list")
def song_list():
	'''
	:param: none
	:return: all song
	'''
	songs = Utils.get_songs()
	return render_template('song/song_list.html', songs=songs)

@app.route("/worship/chords/<ids>")
def get_song_chords(ids):
	ids = ids.split(',')
	chords = Utils.get_song_chords(ids)
	return render_template('/worship/chords.html', chords=chords)

@app.route("/worship/sheets")
@app.route("/worship/sheets/<ids>")
def get_song_sheet(ids=None):
	'''
	:param ids: song_ids
	:return: sheet object with ABC content, sheet link, and transpose numbers
	'''
	if not ids:
		sheets = Utils.get_song_sheet()
		sheets = [x for x in sheets if x["abc"] != '']
		return render_template('sheet.html', sheets=sheets)

	keys_1 = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
	keys_2 = ['C', 'Db', 'D', 'Eb', 'E', 'F', 'Gb', 'G', 'Ab', 'A', 'Bb', 'B']

	keyof = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]

	ids = ids.split(',')
	sheets = Utils.get_song_sheet(ids)
	for sheet in sheets:
		sheet['transpose_amount'] = 0

		if sheet['key']:
			keys = []
			if sheet['key'] in keys_1:
				k_init = keys_1.index(sheet['key'])
				keys = keys_1
			else:
				k_init = keys_2.index(sheet['key'])
				keys = keys_1
			keyof = [x - k_init for x in keyof]
			for i in range(0, len(keyof)): # adjust index when value is less than 0
				keyof[i] = keyof[i]+12 if keyof[i] < 0 else keyof[i]

			sheet['keyof_name'] = keys
			keyof_name = [keys[x] for x in keyof] # Translate int to key name
			sheet['keyof'] = keyof_name
	return render_template('worship/sheets.html', sheets=sheets)

# @app.route("/song/<id>")
# def get_song_by_id(id):
# 	'''
# 	:param id: song_id
# 	:param db: dB name, default worship.db
# 	:param lang: lang of the song
# 	:return: pre-filled data in song_editor
# 	'''

# 	if id == '-1':
# 		return render_template('song_editor.html', content={'id':-1})
# 	db = request.args.get('db', 'worship.db')
# 	lang = request.args.get('lang', None)
# 	if db != 'worship.db':
# 		content = Utils.get_song_by_id_(id, db)
# 		if "lang" not in content:
# 			content["lang"] = lang
# 		if "bible" not in content:
# 			content["bible"] = ''
# 		return render_template('song_editor.html', content=content)
# 	else:
# 		content = Utils.get_song_by_id(id)
# 		content["lyrics"] = content["lyrics_raw"]  # add key lyrics to be used by song_editor
# 		return render_template('song_editor.html', content=content)

@app.route("/song/<id>/edit") # Changed path
def edit_song(id): # Renamed for clarity
    '''
    :param id: song_id
    :return: song_editor.html
    '''

    require_permission('songs.edit')
    # Handle creating a new song
    if id == '-1':
        return render_template('song/song_editor.html', content={'id': -1})
    
    db = request.args.get('db', 'worship.db')
    lang = request.args.get('lang', None)
    
    if db != 'worship.db':
        content = Utils.get_song_by_id_(id, db)
        if "lang" not in content:
            content["lang"] = lang
        if "bible" not in content:
            content["bible"] = ''
    else:
        content = Utils.get_song_by_id(id)
        # add key lyrics to be used by song_editor
        content["lyrics"] = content["lyrics_raw"] 
        
    return render_template('song/song_editor.html', content=content)


@app.route("/assets")
def assets():
	require_permission('slides.edit')
	setting = slides_data['setting']
	assets = sorted(setting['assets'], key=lambda d: d['type'])
	promote = [x for x in setting['assets'] if x['inused'] == 1]
	print(assets, promote)

	return render_template('slides_assets.html', setting=setting, assets=assets, promote=promote)


# -------- Slides Pages ---------

# I think this one is specifically to reset a locked admin or lead page. We could make it slides/reset in the future.
@app.route("/slides/admin1", methods=['POST'])
def sildes_admin1():
	require_permission('slides.control')
	check_csrf()
	with client_lock:
		_init_slide()
		# Release operator reservations explicitly; public displays keep listening.
		operator_tokens.clear()
		client['admin'].clear()
		client['lead'].clear()
		return slides_data

@app.route("/slides")
def slides():
	return render_template('slides/slides.html')

@app.route("/slides/<mode>")
def slides_viewer(mode=None):
	if mode == 'admin1':
		abort(405)
	if mode not in ('admin', 'lead', 'view', 'musician', 'sheets', 'chords'):
		abort(404)
	if mode == 'admin':
		require_permission('slides.edit')
	elif mode == 'lead':
		require_permission('slides.control')
	if mode in ('admin', 'lead', 'view', 'musician'):
		with client_lock:
			if mode in ('admin', 'lead'):
				prune_operators(mode)
			if not slides_data['data']:
				__get_slide_json(create=mode in ('admin', 'lead'))
			if mode in ('admin', 'lead') and client[mode]:
				return 'This presentation mode is already connected. Close it before opening another.', 409
	if mode == 'admin':
		return render_template('slides/slides_admin.html', presentation=slides_data, mode=mode)
	elif mode == 'lead':
		return render_template('slides/slides_lead.html', presentation=slides_data, mode=mode)
	elif mode == 'view':
		return render_template('slides/slides_view.html', presentation=slides_data, mode=mode)
	elif mode == 'musician':
		return render_template('slides/slides_musician.html', presentation=slides_data, pos=slides_data['pos'], mode=mode)
	elif mode == 'sheets':
		coming_sunday = __get_sundays()["sunday"]
		id = Utils.get_worship_id(coming_sunday)[0]

		return redirect(url_for('get_weekly_sheets', id=id))
	elif mode == 'chords':
		coming_sunday = __get_sundays()["sunday"]
		id = Utils.get_worship_id(coming_sunday)[0]

		return redirect(url_for('get_weekly_chords', id=id))
	
	return render_template('slides/slides.html', presentation=slides_data, mode=mode)

# --------- Admin Pages ---------
@app.route("/admin")
def admin_home():
	coming_sunday = __get_sundays()["sunday"]
	id = Utils.get_worship_id(coming_sunday)[0]
	return render_template('admin/home.html', id=id)

@app.route("/admin/info")
def admin_info():
	require_permission('info.manage')
	coming_sunday = __get_sundays()["sunday"]
	id = Utils.get_worship_id(coming_sunday)[0]
	return render_template('admin/info.html', id=id)

@app.route("/admin/people")
def admin_people():
	require_permission('people.view')
	id = request.args.get('id', None)
	groups = Utils.get_groups()
	sundays = __get_sundays()
	if not id:
		people = Utils.get_team_present(sundays['worship_id'])
	else:
		people = Utils.get_team_present(id)
	return render_template('admin/people.html', people=people, groups=[x[1] for x in groups], sundays=sundays)

@app.route("/admin/calendar")
def admin_calendar():
	require_permission('calendar.manage')
	now = datetime.now()
	year = str(now.year)
	column, calendar = Utils.get_calendar(year)
	return render_template('admin/calendar.html', column=column, calendar=calendar)

@app.route("/admin/report/<id>")
def admin_report(id):
	require_permission('reports.manage')
	if not id.isascii() or not id.isdecimal():
		abort(404)
	report, saved = Tools.get_report(id)
	return render_template('admin/report_pdf.html', saved=saved, report=report, id=id)

# --------- Other Pages ---------
@app.route("/files")
def file_list():
	'''
	:return: Return a list of easyslides zip file that's been exported
	'''

	path = Utils.conf["easyslides"]["path"].format('')
	files = os.listdir(os.path.dirname(path))
	files = [{'filename': x, 'path': os.path.join(path, x)} for x in files if os.path.isfile(os.path.join(path, x))]
	worship_path = Utils.conf["worship"]["path"]
	json_files = os.listdir(worship_path)
	json_files = [{'date': x.split('_')[0], 'id': x.split('_')[1].split('.')[0], 'path': os.path.join(worship_path, x)} for x in json_files]
	return render_template('files.html', zip=files, json=json_files)

@app.route("/playground/<name>")
def playground(name):
	'''
	This endpoint is for testinf purpose, name will be pointed to each testing template
	:param name:  name
	'''
	if not current_app.config.get('AUTH_DEVELOPMENT'):
		abort(404)
	require_permission('permissions.manage')
	return render_template(name+'.html')

def __get_sundays():
	sundays = Tools.allsundays()
	id = Utils.get_worship_id(sundays[0])[0]
	return dict(sunday=sundays[0], all=sundays[1], worship_id=id)

def _init_slide():
	global slides_data
	slides_data = {'pos': [0, 0], 'data': [], 'setting': {'slide_order': ["promote", "welcome", "announcement", "song", "sermon", "offering", "caring", "benediction"], 'assets': []}, 'msg': '', 'dynamic': '', 'key': 0, 'background': [], 'id': 0, 'assets': []}

def __get_slide_json(create=True):
	coming_sunday = __get_sundays()["sunday"]
	id = Utils.get_worship_id(coming_sunday)[0]
	slides = Tools.get_worship_json(id)
	global slides_data
	if not slides:
		if not create:
			return False
		Tools.create_json(id)
		slides = Tools.get_worship_json(id)
	if not slides:
		return False
	setting = slides['setting']
	slide = slides['slides']
	slides_data['id'] = id
	slides_data['data'] = slide
	slides_data['setting'] = setting
	slides_data['pos'] = [0, 0]
	slides_data['msg'] = ''
	slides_data['dynamic'] = ''
	return True

if __name__ == '__main__':
	app.run(host="0.0.0.0", port=5000, debug=app.config['AUTH_DEVELOPMENT'])
