import os,json,sqlite3,uuid,calendar,tempfile,math,re,io
from datetime import date,datetime
from co_directory import local_phone
from zoneinfo import ZoneInfo
from flask import Flask,render_template,request,redirect,url_for,abort,Response,send_file
app=Flask(__name__)
app.config['MAX_CONTENT_LENGTH']=80*1024*1024
DB=os.environ.get('DATABASE','portal.sqlite')
def today(): return datetime.now(ZoneInfo('Asia/Karachi')).date()
def conn():
 c=sqlite3.connect(DB,timeout=60);c.row_factory=sqlite3.Row;return c
def month_after(d):
 y=d.year+(d.month==12);m=d.month%12+1
 return date(y,m,min(d.day,calendar.monthrange(y,m)[1]))
def meter_at(config, readings, through):
 total=config['baseline']
 for h in sorted(readings,key=lambda h:h['day']):
  if not config['baseline_date']<=h['day']<=str(through):continue
  new=config['baseline']+h['hours'] if h['mode']=='cumulative' else total+h['hours']
  if new<total:raise ValueError('Cumulative reading is lower than the preceding meter. Correct the readings first.')
  total=new
 return total

def number(v): return v if isinstance(v,(float,int)) else None
def phone_key(value):
 value=str(value or '').strip()
 if value.endswith('.0'):value=value[:-2]
 digits=re.sub(r'\D','',value)
 if digits.startswith('0092'):digits=digits[4:]
 elif digits.startswith('92') and len(digits)==12:digits=digits[2:]
 if len(digits)==11 and digits.startswith('0'):digits=digits[1:]
 return digits

def name_key(value):return ' '.join(str(value or '').casefold().split())

def person(c,name,phone='',role='CO'):
 name=str(name or '').strip();phone=str(phone or '').strip()
 if not name:return None
 if phone.endswith('.0'):phone=phone[:-2]
 # Conservative matching: never merge on name alone when no phone exists.
 key=name_key(name)+'|'+phone_key(phone) if phone_key(phone) else None
 old=c.execute('SELECT id FROM people WHERE match_key=? AND role=? AND id NOT IN (SELECT old_id FROM contact_aliases)',(key,role)).fetchone() if key else None
 if old:return old['id']
 id=str(uuid.uuid4());c.execute('INSERT INTO people(id,name,phone,role,lead,match_key) VALUES(?,?,?,?,?,?)',(id,name,phone,role,'',key));return id


def match_workbook_co(c,headers,row):
 from co_upload import header,ALIASES
 values={field:next((row[i] for i,h in enumerate(headers) if i<len(row) and header(h) in (aliases-{'name'} if field=='name' else aliases)),None) for field,aliases in ALIASES.items()}
 name=name_key(values['name']);phone=phone_key(local_phone(values['phone']));email=name_key(values['email'])
 contacts=c.execute("SELECT * FROM people WHERE role='CO' AND id NOT IN (SELECT old_id FROM contact_aliases)").fetchall()
 matches=[p for p in contacts if name and name_key(p['name'])==name]
 if len(matches)==1:return matches[0]['id']
 if matches:
  matches=[p for p in matches if (phone and phone_key(p['phone'])==phone) or (email and name_key(p['email'])==email)]
 elif not name:
  matches=[p for p in contacts if (phone and phone_key(p['phone'])==phone) or (email and name_key(p['email'])==email)]
 return matches[0]['id'] if len(matches)==1 else None

def import_rows(c,headers,rows,period,filename):
 if headers[:2]!=['NAME','SubRegion']:raise ValueError('Expected Mastersheet headers NAME and SubRegion')
 ids=[str(int(r[0])) if isinstance(r[0],float) else str(r[0]) for r in rows]
 if len(ids)!=len(set(ids)):raise ValueError('Duplicate site IDs in workbook')
 if not rows:raise ValueError('The Mastersheet contains no site rows')
 batch=str(uuid.uuid4());c.execute('INSERT INTO imports(id,period,filename,created,headers) VALUES(?,?,?,?,?)',(batch,period,filename,datetime.now().isoformat(),json.dumps(headers)))
 for sid,r in zip(ids,rows):
  r=list(r)+[None]*max(0,499-len(r))
  old=c.execute('SELECT id,edited,co FROM sites WHERE id=?',(sid,)).fetchone()
  if not old:
   co=None;c.execute('INSERT INTO sites(id,city,region,technology,lead,co,power,ranking) VALUES(?,?,?,?,?,?,?,?)',(sid,r[8] or '',r[1] or '',r[3] or '',r[5] or '',co,r[379] or 'Unknown',r[7] or 'Unclassified'))
  elif not old['edited']:
   c.execute('UPDATE sites SET city=?,region=?,technology=?,lead=?,power=?,ranking=? WHERE id=?',(r[8] or '',r[1] or '',r[3] or '',r[5] or '',r[379] or 'Unknown',r[7] or 'Unclassified',sid))
  if not old or not old['co']:
   match=match_workbook_co(c,headers,r)
   if match:c.execute('UPDATE sites SET co=? WHERE id=?',(match,sid))
  c.execute('INSERT INTO readings VALUES(?,?,?)',(batch,sid,json.dumps(r,default=str)))
 return batch

def init():
 with conn() as c:
  c.executescript('''CREATE TABLE IF NOT EXISTS sites(id TEXT PRIMARY KEY,city TEXT DEFAULT '',region TEXT DEFAULT '',technology TEXT DEFAULT '',lead TEXT DEFAULT '',co TEXT,engineer TEXT,power TEXT DEFAULT 'Unknown',ranking TEXT DEFAULT 'Unclassified',edited INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS contact_aliases(old_id TEXT PRIMARY KEY,canonical_id TEXT);
CREATE TABLE IF NOT EXISTS people(id TEXT PRIMARY KEY,name TEXT,phone TEXT,role TEXT,lead TEXT,match_key TEXT);
CREATE TABLE IF NOT EXISTS imports(id TEXT PRIMARY KEY,period TEXT,filename TEXT,created TEXT);
CREATE TABLE IF NOT EXISTS readings(batch TEXT,site TEXT,raw TEXT,PRIMARY KEY(batch,site));
CREATE TABLE IF NOT EXISTS pm(id TEXT PRIMARY KEY,site TEXT,kind TEXT,day TEXT,meter REAL,notes TEXT);
CREATE TABLE IF NOT EXISTS dg_config(site TEXT PRIMARY KEY,baseline REAL,baseline_date TEXT,interval REAL);
CREATE TABLE IF NOT EXISTS hours(site TEXT,day TEXT,hours REAL,PRIMARY KEY(site,day));
CREATE TABLE IF NOT EXISTS runtime_inputs(site TEXT,day TEXT,hours REAL,mode TEXT,PRIMARY KEY(site,day));''')
  if 'email' not in [r[1] for r in c.execute('PRAGMA table_info(people)')]:c.execute("ALTER TABLE people ADD COLUMN email TEXT DEFAULT ''")
  if 'edited' not in [r[1] for r in c.execute('PRAGMA table_info(sites)')]:c.execute('ALTER TABLE sites ADD COLUMN edited INTEGER DEFAULT 0')
  if 'headers' not in [r[1] for r in c.execute('PRAGMA table_info(imports)')]:c.execute("ALTER TABLE imports ADD COLUMN headers TEXT")
  c.execute('CREATE TABLE IF NOT EXISTS co_previews(token TEXT PRIMARY KEY,records TEXT,created TEXT)')
def reconcile_contacts():
 with conn() as c:
  c.execute('CREATE TABLE IF NOT EXISTS contact_aliases(old_id TEXT PRIMARY KEY,canonical_id TEXT)')
  seen={}
  for p in c.execute("SELECT * FROM people WHERE role='CO' ORDER BY id").fetchall():
   key=name_key(p['name'])+'|'+phone_key(p['phone']) if phone_key(p['phone']) else None
   if key and key in seen:
    c.execute('UPDATE sites SET co=? WHERE co=?',(seen[key],p['id']))
    c.execute('INSERT OR REPLACE INTO contact_aliases VALUES(?,?)',(p['id'],seen[key]))
   elif key:seen[key]=p['id']
   c.execute('UPDATE people SET match_key=? WHERE id=?',(key,p['id']))
init()
reconcile_contacts()
with open('master_headers.json') as f: SEED_HEADERS=json.load(f)

@app.before_request
def origin_check():
 if request.method=='POST' and request.headers.get('Origin') and request.headers['Origin']!=request.host_url.rstrip('/'):abort(403)

@app.errorhandler(ValueError)
def invalid(e):return render_template('error.html',message=str(e)),400

def avg(values):
 values=[v for v in values if isinstance(v,(int,float)) and math.isfinite(v)]
 return sum(values)/len(values) if values else None

def rate(value):return value if isinstance(value,(int,float)) and 0<=value<=1 else None

def status(value,target):
 return 'No data' if value is None else 'No target' if target is None else 'On target' if value>=target else 'Critical' if value<.9 else 'Below target'

@app.route('/')
def index():
 with conn() as c:
  periods=c.execute('SELECT * FROM imports ORDER BY created DESC').fetchall();batch=request.args.get('batch') or (periods[0]['id'] if periods else '')
  data=c.execute('SELECT s.*,r.raw,p.name co_name FROM sites s LEFT JOIN readings r ON r.site=s.id AND r.batch=? LEFT JOIN people p ON p.id=s.co ORDER BY s.id',(batch,)).fetchall()
  tech=request.args.get('tech','');q=request.args.get('q','').strip().lower();window=request.args.get('window','monthly')
  rows=[];starts={'':100,'2G':135,'3G':167,'4G':199,'5G':231};start=starts.get(tech,100)
  allrows=[]
  for row in data:
   d=dict(row);r=json.loads(d.pop('raw')) if row['raw'] else [None]*499
   r+= [None]*max(0,499-len(r));d['raw']=r;d['grid']=r[6] or '';d['category']=r[28] or '';d['series']=[rate(v) for v in r[start:start+31]]
   d['last']=max((i for i,v in enumerate(r[100:131]) if rate(v) is not None),default=0)
   values=d['series'][:d['last']+1];values=values[-1:] if window=='daily' else values[-7:] if window=='weekly' else values
   d['availability']=avg(values);d['target']=rate(r[33 if window=='monthly' else 30]);d['status']=status(d['availability'],d['target']);d['ls']=avg([number(v) for v in r[289:320]])
   allrows.append(d)
  options={k:sorted(set(str(d[k] or '') for d in allrows)-{''}) for k in ['region','lead','co_name','power','ranking','grid','category']}
  exact=any(d['id']==q for d in allrows)
  for d in allrows:
   if tech and tech not in d['technology'].split('+'):continue
   if any(request.args.get(k) and request.args[k]!=str(d[k] or '') for k in options):continue
   selected_status=request.args.get('status')
   if selected_status=='below_target' and d['status'] not in ['Critical','Below target']:continue
   if selected_status and selected_status!='below_target' and selected_status!=d['status']:continue
   if q and (d['id']!=q if exact else q not in ' '.join(str(d[k] or '') for k in ['id','city','lead','co_name','grid']).lower()):continue
   rows.append(d)
  sort=request.args.get('sort','critical')
  ranks={'Critical':0,'Below target':1,'No data':2,'No target':3,'On target':4}
  rows.sort(key=lambda d:(ranks[d['status']],d['availability'] if d['availability'] is not None else 2) if sort=='critical' else (d['availability'] is None,(-1 if sort=='high' else 1)*(d['availability'] or 0)) if sort in ['low','high'] else (0,int(d['id'])) if d['id'].isdigit() else (1,d['id']))
  if request.args.get('export')=='xlsx':return export_sites(rows,periods,batch,window,tech)
  daily=[avg([d['series'][i] for d in rows]) for i in range(31)]
  monthly_start={'':34,'2G':47,'3G':60,'4G':73,'5G':86}.get(tech,34)
  monthly=[avg([rate(d['raw'][monthly_start+i]) for d in rows]) for i in range(12)]
  regions=[dict(name=r,count=sum(d['region']==r for d in rows),value=avg([d['availability'] for d in rows if d['region']==r])) for r in sorted(set(d['region'] for d in rows))]
  techstats=[dict(name=t,count=sum(t in d['technology'].split('+') for d in rows),value=avg([rate(d['raw'][i]) for d in rows if t in d['technology'].split('+')])) for t,i in [('2G',166),('3G',198),('4G',230),('5G',262)]]
  page=max(0,int(request.args.get('page',0)))
  visible=rows[page*25:page*25+25]
  for d in visible:
   sp=c.execute("SELECT day FROM pm WHERE site=? AND kind='Site' ORDER BY day DESC,rowid DESC LIMIT 1",(d['id'],)).fetchone()
   cfg=c.execute('SELECT * FROM dg_config WHERE site=?',(d['id'],)).fetchone()
   dp=c.execute("SELECT meter FROM pm WHERE site=? AND kind='DG' ORDER BY day DESC,rowid DESC LIMIT 1",(d['id'],)).fetchone()
   d['pm_days']=(month_after(date.fromisoformat(sp['day']))-today()).days if sp else None
   d['dg_remaining']=cfg['interval']-(meter_at(cfg,c.execute('SELECT * FROM runtime_inputs WHERE site=?',(d['id'],)).fetchall(),today())-(dp['meter'] if dp else cfg['baseline'])) if cfg else None
  return render_template('index.html',empty=not periods,rows=visible,count=len(rows),average=avg([d['availability'] for d in rows]),below=sum(d['status'] in ['Critical','Below target'] for d in rows),ls=avg([d['ls'] for d in rows]),periods=periods,batch=batch,options=options,page=page,daily=daily,monthly=monthly,regions=regions,techstats=techstats,window=window)

def lead_options(c):
 return sorted({r[0] for r in c.execute("SELECT lead FROM sites UNION SELECT lead FROM people UNION SELECT name FROM people WHERE role='Team Lead'") if r[0]})

def person_fields():
 name=' '.join(request.form.get('name','').split())
 if not name:raise ValueError('Name is required')
 return name,local_phone(request.form.get('phone','')),request.form.get('email','').strip(),request.form.get('lead','').strip()

@app.route('/people',methods=['GET','POST'])
def people():
 with conn() as c:
  if request.method=='POST':
   role=request.form['role'];name,phone,email,lead=person_fields()
   if role not in ['CO','Team Lead']:raise ValueError('Select a valid role')
   if role=='CO' and any(name_key(p[0])==name_key(name) for p in c.execute("SELECT name FROM people WHERE role='CO'")):raise ValueError('A CO with this name already exists. Edit the existing entry.')
   c.execute('INSERT INTO people(id,name,phone,role,lead,match_key,email) VALUES(?,?,?,?,?,?,?)',(str(uuid.uuid4()),name,phone,role,lead,name_key(name)+'|'+phone_key(phone),email))
   return redirect('/people')
  records=c.execute("SELECT * FROM people WHERE role IN ('CO','Team Lead') AND id NOT IN (SELECT old_id FROM contact_aliases) ORDER BY role,name").fetchall()
  search=request.args.get('q','').casefold()
  return render_template('people.html',imported=request.args.get('imported'),skipped=request.args.get('skipped'),people=[p for p in records if search in ' '.join(str(p[k] or '') for k in ['name','phone','email','lead']).casefold()],leads=lead_options(c))

@app.route('/people/<pid>/edit',methods=['GET','POST'])
def edit_person(pid):
 with conn() as c:
  p=c.execute("SELECT * FROM people WHERE id=? AND role='CO'",(pid,)).fetchone()
  if not p:abort(404)
  if request.method=='POST':
   name,phone,email,lead=person_fields()
   if any(name_key(r[0])==name_key(name) for r in c.execute("SELECT name FROM people WHERE role='CO' AND id<>?",(pid,))):raise ValueError('Another CO already has this name. Edit or delete that entry first.')
   c.execute('UPDATE people SET name=?,phone=?,email=?,lead=?,match_key=? WHERE id=?',(name,phone,email,lead,name_key(name)+'|'+phone_key(phone),pid))
   return redirect('/people')
  return render_template('person.html',p=p,leads=lead_options(c))

@app.post('/people/<pid>/delete')
def delete_person(pid):
 with conn() as c:
  if not c.execute("SELECT 1 FROM people WHERE id=? AND role='CO'",(pid,)).fetchone():abort(404)
  c.execute('UPDATE sites SET co=NULL WHERE co=? OR co IN (SELECT old_id FROM contact_aliases WHERE canonical_id=?)',(pid,pid))
  aliases=[r[0] for r in c.execute('SELECT old_id FROM contact_aliases WHERE canonical_id=?',(pid,))]
  c.execute('DELETE FROM contact_aliases WHERE old_id=? OR canonical_id=?',(pid,pid))
  c.executemany("DELETE FROM people WHERE id=? AND role='CO'",[(i,) for i in aliases+[pid]])
 return redirect('/people')

@app.route('/site/new',methods=['GET','POST'])
def new():
 if request.method=='POST':
  sid=request.form['id'].strip()
  if not sid:raise ValueError('Site ID is required')
  with conn() as c:
   if c.execute('SELECT 1 FROM sites WHERE id=?',(sid,)).fetchone():raise ValueError('Site ID already exists')
   c.execute('INSERT INTO sites(id) VALUES(?)',(sid,))
  return redirect(url_for('site',sid=sid))
 return render_template('new.html')

@app.route('/site/<sid>',methods=['GET','POST'])
def site(sid):
 with conn() as c:
  s=c.execute('SELECT * FROM sites WHERE id=?',(sid,)).fetchone()
  if not s:abort(404)
  if request.method=='POST':
   for field,role in [('co','CO')]:
    value=request.form.get(field)
    if value and not c.execute('SELECT 1 FROM people WHERE id=? AND role=?',(value,role)).fetchone():raise ValueError('Invalid '+role+' assignment')
   c.execute('UPDATE sites SET city=?,region=?,technology=?,lead=?,co=?,power=?,ranking=?,edited=1 WHERE id=?',tuple(request.form.get(k,'') for k in ['city','region','technology','lead','co','power','ranking'])+(sid,));return redirect(request.url)
  people=c.execute("SELECT * FROM people WHERE role IN ('CO','Team Lead') AND id NOT IN (SELECT old_id FROM contact_aliases) ORDER BY name").fetchall();config=c.execute('SELECT * FROM dg_config WHERE site=?',(sid,)).fetchone()
  hours=c.execute('SELECT * FROM runtime_inputs WHERE site=? ORDER BY day DESC,rowid DESC',(sid,)).fetchall();pm=c.execute('SELECT * FROM pm WHERE site=? ORDER BY day DESC,rowid DESC',(sid,)).fetchall()
  sp=next((p for p in pm if p['kind']=='Site'),None);dp=next((p for p in pm if p['kind']=='DG'),None)
  due=month_after(date.fromisoformat(sp['day'])) if sp else None
  current=meter_at(config,hours,today()) if config else None
  remaining=config['interval']-(meter_at(config,hours,today())-(dp['meter'] if dp else config['baseline'])) if config else None
  raw=c.execute('SELECT r.raw,i.headers FROM readings r JOIN imports i ON i.id=r.batch WHERE site=? ORDER BY i.created DESC LIMIT 1',(sid,)).fetchone()
  return render_template('site.html',headers=json.loads(raw['headers']) if raw and raw['headers'] else SEED_HEADERS,leads=lead_options(c),s=s,people=people,config=config,hours=hours,pm=pm,due=due,days=(due-today()).days if due else None,current=current-config['baseline'] if config else None,remaining=remaining,today=today(),raw=json.loads(raw[0]) if raw else [],site_daily=[rate(v) for v in json.loads(raw[0])[100:131]] if raw else [],site_monthly=[rate(v) for v in json.loads(raw[0])[34:46]] if raw else [])

@app.post('/site/<sid>/maintenance')
def maintenance(sid):
 kind=request.form['kind'];day=date.fromisoformat(request.form.get('day') or str(today()))
 if day>today():raise ValueError('Completed maintenance cannot be in the future')
 with conn() as c:
  if not c.execute('SELECT 1 FROM sites WHERE id=?',(sid,)).fetchone():abort(404)
  if kind=='Config':
   baseline=0;interval=float(request.form['interval'])
   if not math.isfinite(baseline) or not math.isfinite(interval) or baseline<0 or interval<=0:raise ValueError('PM interval must be a positive number of hours')
   if c.execute('SELECT 1 FROM dg_config WHERE site=?',(sid,)).fetchone():raise ValueError('DG interval already configured. Record maintenance to reset the PM cycle without erasing runtime history.')
   c.execute('INSERT INTO dg_config VALUES(?,?,?,?)',(sid,baseline,str(day),interval))
  elif kind=='Hours':
   cfg=c.execute('SELECT * FROM dg_config WHERE site=?',(sid,)).fetchone()
   if not cfg or str(day)<cfg['baseline_date']:raise ValueError('Configure the DG first; readings must follow its baseline date')
   value=float(request.form['hours'])
   mode=request.form.get('mode','cumulative')
   if mode not in ['daily','cumulative'] or not math.isfinite(value) or value<0 or (mode=='daily' and value>24):raise ValueError('Daily hours must be 0–24; cumulative hours must be nonnegative')
   c.execute('INSERT INTO runtime_inputs VALUES(?,?,?,?) ON CONFLICT(site,day) DO UPDATE SET hours=excluded.hours,mode=excluded.mode',(sid,str(day),value,mode))
   current=meter_at(cfg,c.execute('SELECT * FROM runtime_inputs WHERE site=?',(sid,)).fetchall(),today())
   service=c.execute("SELECT meter FROM pm WHERE site=? AND kind='DG' ORDER BY day DESC,rowid DESC LIMIT 1",(sid,)).fetchone()
   if service and current<service['meter']:raise ValueError('Reading cannot be below the meter recorded at the last DG service')
  elif kind in ['DG','Site']:
   meter=None
   if kind=='DG':
    cfg=c.execute('SELECT * FROM dg_config WHERE site=?',(sid,)).fetchone()
    if not cfg or str(day)<cfg['baseline_date']:raise ValueError('Configure DG maintenance before recording service')
    meter=meter_at(cfg,c.execute('SELECT * FROM runtime_inputs WHERE site=?',(sid,)).fetchall(),day)
   c.execute('INSERT INTO pm VALUES(?,?,?,?,?,?)',(str(uuid.uuid4()),sid,kind,str(day),meter,request.form.get('notes','')))
  else:raise ValueError('Invalid operation')
 return redirect(url_for('site',sid=sid))

@app.post('/upload')
def upload():
 f=request.files['file'];period=request.form['period'];datetime.strptime(period,'%Y-%m')
 suffix=os.path.splitext(f.filename)[1].lower()
 if suffix not in ['.xlsb','.xlsx']:raise ValueError('Upload XLSB or XLSX')
 # Windows locks an open NamedTemporaryFile against FileStorage.save/reopening.
 # Own the directory instead, closing each file handle before the next step.
 with tempfile.TemporaryDirectory(prefix='siteops-upload-') as directory:
  path=os.path.join(directory,'workbook'+suffix)
  f.save(path)
  if suffix=='.xlsb':
   from pyxlsb import open_workbook
   with open_workbook(path) as b:
    sheet=next((n for n in b.sheets if n.replace(' ','').casefold()=='mastersheet'),None)
    if not sheet:raise ValueError('Workbook must contain a Mastersheet tab')
    with b.get_sheet(sheet) as sh:grid=[[x.v for x in r] for r in sh.rows()]
  else:
   from openpyxl import load_workbook
   b=load_workbook(path,read_only=True,data_only=True)
   try:
    sheet=next((n for n in b.sheetnames if n.replace(' ','').casefold()=='mastersheet'),None)
    if not sheet:raise ValueError('Workbook must contain a Mastersheet tab with NAME and SubRegion headers')
    grid=list(b[sheet].values)
   finally:b.close()
  start=next((i for i,r in enumerate(grid) if len(r)>1 and r[0]=='NAME' and r[1]=='SubRegion'),None)
  if start is None:raise ValueError('Mastersheet headers not found')
  with conn() as c:
   batch=import_rows(c,list(grid[start]),[list(r) for r in grid[start+1:] if r and r[0] is not None and str(r[0]).strip()],period,f.filename)
   assigned=c.execute("SELECT count(*) FROM readings r JOIN sites s ON r.site=s.id WHERE r.batch=? AND co IS NOT NULL AND co<>''",(batch,)).fetchone()[0]
   total=c.execute('SELECT count(*) FROM readings WHERE batch=?',(batch,)).fetchone()[0]
 return redirect(url_for('index',batch=batch,assigned=assigned,unassigned=total-assigned))

@app.context_processor
def context():
 return dict(now_month=today().strftime('%Y-%m'),headers=SEED_HEADERS)

@app.route('/maintenance')
def maintenance_board():
 with conn() as c:
  rows=[]
  for s in c.execute('SELECT id,city FROM sites ORDER BY id').fetchall():
   sp=c.execute("SELECT day FROM pm WHERE site=? AND kind='Site' ORDER BY day DESC LIMIT 1",(s['id'],)).fetchone()
   cfg=c.execute('SELECT * FROM dg_config WHERE site=?',(s['id'],)).fetchone()
   dp=c.execute("SELECT day,meter FROM pm WHERE site=? AND kind='DG' ORDER BY day DESC,rowid DESC LIMIT 1",(s['id'],)).fetchone()
   if not sp and not cfg:continue
   days=(month_after(date.fromisoformat(sp['day']))-today()).days if sp else None
   remaining=cfg['interval']-(meter_at(cfg,c.execute('SELECT * FROM runtime_inputs WHERE site=?',(s['id'],)).fetchall(),today())-(dp['meter'] if dp else cfg['baseline'])) if cfg else None
   rows.append(dict(s,days=days,remaining=remaining))
  return render_template('maintenance.html',rows=rows)

@app.get('/people/template.csv')
def co_template():
 return Response('CO name,Email,Cell number\r\n',mimetype='text/csv',headers={'Content-Disposition':'attachment; filename=co-template.csv'})

@app.post('/people/upload')
def co_upload():
 from co_upload import parse_contacts
 f=request.files.get('file')
 if not f or not f.filename:raise ValueError('Choose a CO sheet to upload')
 records=parse_contacts(f)
 with conn() as c:
  existing={name_key(p[0]) for p in c.execute("SELECT name FROM people WHERE role='CO'")}
  for p in records:p['exists']=name_key(p['name']) in existing
  token=str(uuid.uuid4())
  c.execute("DELETE FROM co_previews WHERE created < datetime('now','-1 day')")
  c.execute("INSERT INTO co_previews VALUES(?,?,datetime('now'))",(token,json.dumps(records)))
 return render_template('co_preview.html',records=records,token=token,new=sum(not p['exists'] for p in records))

@app.post('/people/upload/confirm')
def confirm_co_upload():
 with conn() as c:
  c.execute('BEGIN IMMEDIATE')
  preview=c.execute("SELECT records FROM co_previews WHERE token=? AND created >= datetime('now','-1 day')",(request.form.get('token',''),)).fetchone()
  if not preview:raise ValueError('This preview has expired or was already imported. Upload the sheet again.')
  existing={name_key(p[0]) for p in c.execute("SELECT name FROM people WHERE role='CO'")}
  added=skipped=0
  for p in json.loads(preview['records']):
   if name_key(p['name']) in existing:skipped+=1;continue
   c.execute('INSERT INTO people(id,name,phone,email,role,lead,match_key) VALUES(?,?,?,?,?,?,?)',(str(uuid.uuid4()),p['name'],p['phone'],p['email'],'CO','',name_key(p['name'])+'|'+phone_key(p['phone'])))
   existing.add(name_key(p['name']));added+=1
  c.execute('DELETE FROM co_previews WHERE token=?',(request.form['token'],))
 return redirect(url_for('people',imported=added,skipped=skipped))


def export_sites(rows,periods,batch,window,tech):
 from openpyxl import Workbook
 from openpyxl.styles import Font,PatternFill,Alignment
 from openpyxl.utils import get_column_letter
 workbook=Workbook();sheet=workbook.active;sheet.title='Site list'
 sheet.append(['Site ID','Availability','Team lead','CO','Power status','Status'])
 for d in rows:
  sheet.append([str(d['id']),d['availability'],d['lead'] or '',d['co_name'] or 'Unassigned',d['power'] or '',d['status']])
  for cell in sheet[sheet.max_row]:
   if isinstance(cell.value,str):cell.data_type='s' # Workbook values must never become Excel formulas.
  sheet.cell(sheet.max_row,2).number_format='0.00%'
 for cell in sheet[1]:
  cell.font=Font(name='Calibri',bold=True,color='FFFFFF');cell.fill=PatternFill('solid',fgColor='245C50')
 sheet.freeze_panes='A2';sheet.auto_filter.ref=sheet.dimensions
 for i,width in enumerate([18,18,28,28,24,20],1):sheet.column_dimensions[get_column_letter(i)].width=width
 context=workbook.create_sheet('Report context')
 selected=next((p for p in periods if p['id']==batch),None)
 for row in [('Reporting month',selected['period'] if selected else ''),('Workbook',selected['filename'] if selected else ''),('Snapshot',batch),('View',window),('Technology',tech or 'Combined'),('Exported sites',len(rows)),('Filters',json.dumps({k:v for k,v in request.args.items() if k not in ['export','page']}))]:
  context.append(row)
  for cell in context[context.max_row]:
   if isinstance(cell.value,str):cell.data_type='s'
 context.column_dimensions['A'].width=24;context.column_dimensions['B'].width=80
 output=io.BytesIO();workbook.save(output);output.seek(0)
 return send_file(output,mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',as_attachment=True,download_name='site-list.xlsx')
