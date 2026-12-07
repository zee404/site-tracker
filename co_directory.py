"""CO phone normalization and deliberate directory replacement."""
import re, json, sqlite3, uuid, os
from datetime import datetime

def local_phone(value):
 value=str(value or '').strip()
 if value.endswith('.0'):value=value[:-2]
 # Pick the first mobile number when a cell includes multiple contacts.
 matches=re.findall(r'(?:\+?92|0092|0)?3\d{2}[\s-]*\d{7}',value)
 if matches:value=matches[0]
 else:value=re.split(r'[,;/\n]|\s+(?:and|&)\s+',value)[0]
 digits=re.sub(r'\D','',value)
 if digits.startswith('0092'):digits=digits[4:]
 elif digits.startswith('92') and len(digits)==12:digits=digits[2:]
 return '0'+digits.lstrip('0') if digits else ''

def replace_directory(database, records):
 if not records:raise ValueError('Refusing to replace COs with an empty directory')
 c=sqlite3.connect(database)
 backup=database+'.before-co-replacement-'+datetime.now().strftime('%Y%m%d-%H%M%S')
 with sqlite3.connect(backup) as dest:c.backup(dest)
 with c:
  old=c.execute("SELECT count(*) FROM people WHERE role='CO'").fetchone()[0]
  c.execute('UPDATE sites SET co=NULL')
  c.execute("DELETE FROM contact_aliases WHERE old_id IN (SELECT id FROM people WHERE role='CO') OR canonical_id IN (SELECT id FROM people WHERE role='CO')")
  c.execute("DELETE FROM people WHERE role='CO'")
  for p in records:
   phone=local_phone(p['phone']);key=' '.join(p['name'].casefold().split())+'|'+phone.lstrip('0')
   c.execute('INSERT INTO people(id,name,phone,role,lead,match_key,email) VALUES(?,?,?,?,?,?,?)',(str(uuid.uuid4()),p['name'],phone,'CO','',key,p['email']))
 c.close()
 return dict(removed=old,imported=len(records),backup=backup)

if __name__=='__main__':
 from app import DB
 print(json.dumps(replace_directory(DB,json.load(open('co_seed.json')))))
