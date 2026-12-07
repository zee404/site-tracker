"""Read a contact sheet as data only. No workbook instructions are executed."""
import csv, io, re
from collections import Counter
from co_directory import local_phone

def key(value):return ' '.join(str(value or '').casefold().split())
def header(value):return re.sub(r'[^a-z0-9]','',key(value))
ALIASES={'name':{'name','coname','co','cosname'},'email':{'email','coemail','emailaddress','coemailaddress'},'phone':{'phone','cellnumber','cocellnumber','cocellno','coscellno','cellno','mobile','mobilenumber'}}

def parse_contacts(file):
 suffix=file.filename.rsplit('.',1)[-1].lower()
 if suffix=='csv':
  try:sheets=[list(csv.reader(io.StringIO(file.read().decode('utf-8-sig'))))]
  except UnicodeDecodeError:raise ValueError('Save the CSV as UTF-8 or upload an XLSX file')
 elif suffix=='xlsx':
  from openpyxl import load_workbook
  try:
   book=load_workbook(file,read_only=True,data_only=True)
   try:
    names=[n for n in book.sheetnames if n.replace(' ','').casefold().startswith('master')]
    if not names:names=book.sheetnames[:1]
    sheets=[list(book[n].values) for n in names]
   finally:book.close()
  except (OSError,ValueError,KeyError) as e:raise ValueError('Unable to read CO workbook') from e
 else:raise ValueError('Upload an XLSX workbook or UTF-8 CSV contact sheet')
 groups={};found=False
 for rows in sheets:
  for i,row in enumerate(rows[:30]):
   mapping={field:next((j for j,v in enumerate(row) if header(v) in aliases),None) for field,aliases in ALIASES.items()}
   if all(v is not None for v in mapping.values()):
    found=True;break
  else:continue
  for row in rows[i+1:]:
   get=lambda field:row[mapping[field]] if mapping[field]<len(row) else ''
   name=' '.join(str(get('name') or '').split())
   if key(name) in {'','0','na','n/a','none','-'}:continue
   g=groups.setdefault(key(name),dict(name=name,phones=[],emails=[],count=0))
   g['count']+=1;phone=local_phone(get('phone'));email=str(get('email') or '').strip()
   if phone:g['phones'].append(phone)
   if email and '@' in email:g['emails'].append(email)
  break
 if not found:raise ValueError('Expected headers: CO name, Email, Cell number. The master sheet E/F/S layout is also supported by its column headers.')
 records=[]
 for g in groups.values():
  records.append(dict(name=g['name'],phone=Counter(g['phones']).most_common(1)[0][0] if g['phones'] else '',email=Counter(g['emails']).most_common(1)[0][0] if g['emails'] else '',duplicates=g['count']-1,conflict=len(set(g['phones']))>1 or len(set(g['emails']))>1))
 if not records:raise ValueError('No CO contacts found in this sheet')
 return records
