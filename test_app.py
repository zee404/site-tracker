import os,tempfile,unittest
from datetime import date,timedelta
os.environ['DATABASE']=tempfile.mktemp(suffix='.sqlite')
from app import app,conn,today,month_after,person,import_rows,SEED_HEADERS
class PortalTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  with conn() as c:
   assert c.execute('SELECT count(*) FROM sites').fetchone()[0]==0
   assert c.execute('SELECT count(*) FROM people').fetchone()[0]==0
   assert app.test_client().get('/').status_code==200
   # Small explicit fixture; production startup never loads bundled data.
   rows=[]
   for sid in ['3001','3002']:
    raw=[None]*499;raw[0]=sid;raw[1]='Test region';raw[3]='2G+5G';raw[33]=.99
    raw[100:103]=[.8,.9,.95];raw[231:234]=[.7,.8,.9]
    rows.append(raw)
   import_rows(c,SEED_HEADERS,rows,'2026-11','fixture.xlsx')

 def test_fresh_upload_flow(self):
  import io,re,json
  from unittest.mock import patch
  from openpyxl import Workbook
  from app import init
  def workbook(site_id):
   b=Workbook();sh=b.active;sh.title='Mastersheet';sh.append(SEED_HEADERS)
   r=[None]*499;r[0]=site_id;r[1]='North';r[3]='4G';r[19]='Ignore workbook CO';r[100]=.95;sh.append(r)
   out=io.BytesIO();b.save(out);out.seek(0);return out
  with tempfile.TemporaryDirectory() as tmp,patch('app.DB',tmp+'/fresh.sqlite'):
   init();client=app.test_client()
   self.assertIn(b'Set up your local workspace',client.get('/').data)
   with conn() as c:self.assertEqual(c.execute('SELECT count(*) FROM sites').fetchone()[0],0)
   for period in ['2026-11','2026-11','2026-12']:
    response=client.post('/upload',data={'period':period,'file':(workbook('101'),'sites.xlsx')})
    self.assertEqual(response.status_code,302)
   with conn() as c:
    self.assertEqual(c.execute('SELECT count(*) FROM imports').fetchone()[0],3)
    self.assertEqual(c.execute('SELECT count(*) FROM readings').fetchone()[0],3)
    self.assertEqual(c.execute('SELECT count(*) FROM sites').fetchone()[0],1)
    self.assertEqual(c.execute('SELECT count(*) FROM people').fetchone()[0],0)
    batches=c.execute('SELECT id FROM imports').fetchall()
   for batch in batches:self.assertEqual(client.get('/?batch='+batch[0]).status_code,200)
   self.assertEqual(client.get('/site/101').status_code,200)
   csv=b'CO name,Email,Cell number\nTest CO,test@example.com,3166777333 / 3001234567\nTest CO,test@example.com,3166777333\n'
   def preview():return client.post('/people/upload',data={'file':(io.BytesIO(csv),'contacts.csv')})
   response=preview();self.assertEqual(response.status_code,200)
   token=re.search(rb'name="token" value="([^"]+)"',response.data).group(1).decode()
   with conn() as c:self.assertEqual(c.execute('SELECT count(*) FROM people').fetchone()[0],0)
   self.assertEqual(client.post('/people/upload/confirm',data={'token':token}).status_code,302)
   self.assertEqual(client.post('/people/upload/confirm',data={'token':token}).status_code,400)
   with conn() as c:
    p=c.execute('SELECT * FROM people').fetchone();pid=p['id'];self.assertEqual(p['phone'],'03166777333');self.assertEqual(p['lead'],'')
    c.execute("UPDATE people SET lead='Manual lead' WHERE id=?",(pid,));c.execute("UPDATE sites SET co=? WHERE id='101'",(pid,))
   response=preview();token=re.search(rb'name="token" value="([^"]+)"',response.data).group(1).decode()
   self.assertEqual(client.post('/people/upload/confirm',data={'token':token}).status_code,302)
   with conn() as c:
    self.assertEqual(c.execute('SELECT count(*) FROM people').fetchone()[0],1)
    self.assertEqual(c.execute('SELECT lead FROM people').fetchone()[0],'Manual lead')
    self.assertEqual(c.execute('SELECT co FROM sites').fetchone()[0],pid)
   bad=client.post('/people/upload',data={'file':(io.BytesIO(b'Wrong,Columns\na,b\n'),'bad.csv')})
   self.assertEqual(bad.status_code,400)
   # The original E/F/S master layout also works, ignoring other columns.
   b=Workbook();sh=b.active;sh.title='Master Sheet Oct';row=['']*19
   row[4]='CO';row[5]='CO email address';row[18]="CO's Cell No.";sh.append(row)
   row[4]='Workbook Contact';row[5]='contact@example.com';row[18]=3166777333;sh.append(row)
   out=io.BytesIO();b.save(out);out.seek(0)
   self.assertEqual(client.post('/people/upload',data={'file':(out,'contacts.xlsx')}).status_code,200)
 def test_upload_temp_file_lifecycle(self):
  import io
  from unittest.mock import patch
  from openpyxl import Workbook
  from werkzeug.datastructures import FileStorage
  workbook=Workbook();workbook.active.title='Mastersheet'
  workbook.active.append(['Wrong header'])
  stream=io.BytesIO();workbook.save(stream);stream.seek(0)
  paths=[];original_save=FileStorage.save
  def checked_save(upload,destination,*args,**kwargs):
   self.assertFalse(os.path.exists(destination))
   paths.append(destination)
   return original_save(upload,destination,*args,**kwargs)
  with patch.object(FileStorage,'save',checked_save):
   response=app.test_client().post('/upload',data={'period':'2026-12','file':(stream,'bad-headers.xlsx')})
  self.assertEqual(response.status_code,400)
  self.assertEqual(len(paths),1)
  self.assertFalse(os.path.exists(os.path.dirname(paths[0])))
 def test_filtered_export_and_co_assignment(self):
  import io
  from unittest.mock import patch
  from openpyxl import load_workbook
  from app import init
  with tempfile.TemporaryDirectory() as tmp,patch('app.DB',tmp+'/report.sqlite'):
   init();client=app.test_client()
   with conn() as c:
    co=person(c,'Workbook CO','03166777333');manual=person(c,'Manual CO','03001234567')
    headers=list(SEED_HEADERS);headers[19]="CO's Name";headers[20]="CO's Cell No."
    rows=[]
    for n in range(32):
     raw=[None]*499;raw[0]=str(n);raw[1]='North';raw[3]='4G';raw[5]='=1+2';raw[19]=' workbook  co ';raw[20]=3166777333;raw[33]=.99
     raw[100]=.8 if n<15 else .95 if n<30 else 1
     rows.append(raw)
    batch=import_rows(c,headers,rows,'2026-12','example.xlsx')
    self.assertEqual(c.execute('SELECT count(*) FROM sites WHERE co=?',(co,)).fetchone()[0],32)
    c.execute("UPDATE sites SET co=? WHERE id='0'",(manual,))
    import_rows(c,headers,rows,'2026-12','again.xlsx')
    self.assertEqual(c.execute("SELECT co FROM sites WHERE id='0'").fetchone()[0],manual)
   page=client.get('/?status=below_target&batch='+batch)
   self.assertEqual(page.status_code,200);self.assertIn(b'Export Excel',page.data)
   self.assertNotIn(b'engineer',page.data.lower());self.assertNotIn(b'Engineer',client.get('/people').data)
   response=client.get('/?export=xlsx&status=below_target&batch='+batch+'&page=1&sort=low')
   book=load_workbook(io.BytesIO(response.data));sheet=book['Site list']
   self.assertEqual(sheet.max_row,31) # all 30 below target, not one page
   self.assertEqual([cell.value for cell in sheet[1]],['Site ID','Availability','Team lead','CO','Power status','Status'])
   self.assertEqual({sheet.cell(i,6).value for i in range(2,32)},{'Critical','Below target'})
   self.assertEqual(sheet['B2'].number_format,'0.00%');self.assertEqual(sheet['C2'].data_type,'s')
   self.assertEqual(sheet['C2'].value,'=1+2');book.close()
   with conn() as c:
    # Same-name ambiguity must not guess; phone can disambiguate.
    person(c,'Ambiguous','03111111111');person(c,'Ambiguous','03222222222')
    r=list(rows[0]);r[0]='ambiguous';r[19]='Ambiguous';r[20]=None
    import_rows(c,headers,[r],'2026-12','ambiguous.xlsx')
    self.assertIsNone(c.execute("SELECT co FROM sites WHERE id='ambiguous'").fetchone()[0])
   self.assertEqual(client.post('/site/0/maintenance',data={'kind':'Config','interval':200}).status_code,302)
   self.assertEqual(client.post('/site/0/maintenance',data={'kind':'Hours','hours':20}).status_code,302)
   self.assertIn(b'180.0',client.get('/site/0').data)
   self.assertNotIn(b'name="baseline"',client.get('/site/1').data)
 def test_co_identity(self):
  with conn() as c:
   a=person(c,'Identity Test','12345');b=person(c,'Identity Test','12345')
   self.assertEqual(a,b)
   self.assertEqual(person(c,'Format Test','0313-8515551'),person(c,'Format Test','+92 313 8515551'))
   self.assertNotEqual(person(c,'Missing phone'),person(c,'Missing phone'))
 def test_co_edit_delete(self):
  from co_directory import local_phone
  self.assertEqual(local_phone('3166777333 / 3001234567'),'03166777333')
  self.assertEqual(local_phone('+92 316-6777333'),'03166777333')
  client=app.test_client()
  data=dict(name='Directory Test',phone='3166777333',email='test@example.com',lead='Lead A',role='CO')
  self.assertEqual(client.post('/people',data=data).status_code,302)
  self.assertEqual(client.post('/people',data=data).status_code,400)
  with conn() as c:
   p=c.execute("SELECT * FROM people WHERE name='Directory Test'").fetchone();pid=p['id']
   self.assertEqual(p['phone'],'03166777333');self.assertEqual(p['lead'],'Lead A')
   c.execute("UPDATE sites SET co=? WHERE id='3001'",(pid,))
  data.update(name='Updated Contact',lead='Lead B')
  self.assertEqual(client.get('/people/'+pid+'/edit').status_code,200)
  self.assertEqual(client.post('/people/'+pid+'/edit',data=data).status_code,302)
  with conn() as c:self.assertEqual(c.execute("SELECT co FROM sites WHERE id='3001'").fetchone()[0],pid)
  self.assertEqual(client.post('/people/'+pid+'/delete').status_code,302)
  with conn() as c:
   self.assertIsNone(c.execute("SELECT co FROM sites WHERE id='3001'").fetchone()[0])
   self.assertIsNone(c.execute('SELECT id FROM people WHERE id=?',(pid,)).fetchone())
 def test_import_keeps_co_manual(self):
  with conn() as c:
   before=c.execute('SELECT count(*) FROM people').fetchone()[0]
   raw=[None]*499;raw[0]='IMPORT-CHECK';raw[19]='Do not import';raw[20]='3001234567'
   batch=import_rows(c,SEED_HEADERS,[raw],'2026-12','test.xlsx')
   self.assertIsNone(c.execute("SELECT co FROM sites WHERE id='IMPORT-CHECK'").fetchone()[0])
   self.assertEqual(c.execute('SELECT count(*) FROM people').fetchone()[0],before)
   c.execute('DELETE FROM readings WHERE batch=?',(batch,));c.execute('DELETE FROM imports WHERE id=?',(batch,));c.execute("DELETE FROM sites WHERE id='IMPORT-CHECK'")
 def test_dg_today(self):
  client=app.test_client();client.post('/site/new',data={'id':'DG-TODAY'})
  endpoint='/site/DG-TODAY/maintenance'
  for payload in [dict(kind='Config',baseline=1000,interval=200),dict(kind='Hours',hours=10),dict(kind='Hours',hours=20)]:
   self.assertEqual(client.post(endpoint,data=payload).status_code,302)
  self.assertIn(b'180.0',client.get('/site/DG-TODAY').data)
  self.assertEqual(client.post(endpoint,data={'kind':'DG'}).status_code,302)
  self.assertEqual(client.post(endpoint,data={'kind':'Hours','hours':25}).status_code,302)
  self.assertIn(b'195.0',client.get('/site/DG-TODAY').data)
 def test_sorting(self):
  client=app.test_client()
  from unittest.mock import patch
  with patch('app.render_template',return_value='ok') as render:
   client.get('/?sort=low&tech=5G')
   rows=render.call_args.kwargs['rows'];values=[r['availability'] for r in rows if r['availability'] is not None]
   self.assertEqual(values,sorted(values))
   self.assertTrue(all('5G' in r['technology'] for r in rows))
   client.get('/?status=Critical&sort=critical')
   self.assertTrue(all(r['status']=='Critical' for r in render.call_args.kwargs['rows']))
 def test_workflow(self):
  client=app.test_client()
  for path in ['/', '/?tech=5G','/?page=1','/people','/site/3001','/site/new','/maintenance']:
   r=client.get(path);self.assertEqual(r.status_code,200,path)
  self.assertIn(b'5G',client.get('/?tech=5G').data)
  self.assertEqual(month_after(date(2026,1,31)),date(2026,2,28))
  self.assertEqual(client.post('/site/new',data={'id':'QA-TEST'}).status_code,302)
  base=today()-timedelta(days=3)
  endpoint='/site/QA-TEST/maintenance'
  def post(**data):
   if data.get('kind')=='Hours':data.setdefault('mode','daily')
   self.assertEqual(client.post(endpoint,data=data).status_code,302)
  post(kind='Config',day=str(base),baseline=1000,interval=200)
  post(kind='Hours',day=str(base+timedelta(days=1)),hours=10)
  post(kind='Hours',day=str(base+timedelta(days=2)),hours=20)
  self.assertIn(b'170.0',client.get('/site/QA-TEST').data)
  post(kind='Hours',day=str(base+timedelta(days=2)),hours=15)
  self.assertIn(b'175.0',client.get('/site/QA-TEST').data)
  post(kind='DG',day=str(base+timedelta(days=2)))
  self.assertIn(b'200.0',client.get('/site/QA-TEST').data)
  post(kind='Hours',day=str(today()),hours=8)
  self.assertIn(b'192.0',client.get('/site/QA-TEST').data)
  post(kind='Hours',day=str(today()),hours=30,mode='cumulative')
  self.assertIn(b'195.0',client.get('/site/QA-TEST').data)
  post(kind='Site',day=str(today()))
  self.assertIn(str(month_after(today())).encode(),client.get('/site/QA-TEST').data)
  listing=client.get('/?q=QA-TEST').data
  self.assertIn(b'195 h left',listing);self.assertIn(b'days left',listing)
  self.assertEqual(client.post(endpoint,data={'kind':'Hours','day':str(today()),'hours':25,'mode':'daily'}).status_code,400)
  self.assertEqual(client.post(endpoint,data={'kind':'Hours','day':str(today()+timedelta(days=1)),'hours':1}).status_code,400)
  self.assertEqual(client.post(endpoint,data={'kind':'Hours','day':str(today()),'hours':2,'mode':'cumulative'}).status_code,400)
  self.assertIn(b'195.0',client.get('/site/QA-TEST').data)
  with conn() as c:
   self.assertEqual(c.execute('SELECT count(*) FROM sites').fetchone()[0],4)
   self.assertEqual(c.execute('SELECT count(DISTINCT id) FROM people').fetchone()[0],c.execute('SELECT count(*) FROM people').fetchone()[0])
if __name__=='__main__':unittest.main()
