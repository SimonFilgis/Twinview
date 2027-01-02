import ipaddress,socket,subprocess,json,time,http.client
from pathlib import Path
from PyQt6.QtCore import QSettings
config=Path(__file__).with_name('screens.json')
if not config.exists():raise SystemExit('Create screens.json from screens.example.json first.')
screens=json.loads(config.read_text())
def settings():return QSettings('Twinview','Remote')
def address(n):
 return settings().value('ip/'+n,screens.get(n,{}).get('ip',''))
def valid(s):
 a=ipaddress.IPv4Address(s.strip())
 if a.is_unspecified or a.is_multicast or a.is_loopback or int(a)==2**32-1:raise ValueError()
 return str(a)
def wake(ip,mac):
 packet=bytes.fromhex('ff'*6+mac*16)
 targets={ip}
 try:
  for dev in json.loads(subprocess.check_output(['ip','-j','-4','addr'],timeout=2)):
   for entry in dev['addr_info']:
    net=ipaddress.ip_interface(entry['local']+'/'+str(entry['prefixlen'])).network
    if ipaddress.ip_address(ip) in net and net.prefixlen<31:targets.add(str(net.broadcast_address))
 except Exception:pass
 with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
  s.setsockopt(socket.SOL_SOCKET,socket.SO_BROADCAST,1)
  for _ in range(3):
   for host in targets:
    for port in (9,7):
     try:s.sendto(packet,(host,port))
     except OSError:pass
   time.sleep(.1)
def renderer(ip):
 c=http.client.HTTPConnection(ip,9197,timeout=.7)
 try:
  c.request('GET','/dmr');return c.getresponse().status==200
 except (OSError,http.client.HTTPException):return False
 finally:c.close()

def state(link):
 reported=link.check()
 media=renderer(link.ip)
 if reported=='on':return 'on' if media else 'reported on'
 if not media and reported in ('standby','off'):return 'standby'
 return 'uncertain'

def reconcile(link,desired,valid_request=lambda:True,manual=False):
 # A power key is a toggle. A single event must never send a second one.
 goal='on' if desired else 'standby'
 delays=[0,1,1,2,3,5,8,12,20,30] if desired else [0,1,2,3,5]
 if manual:delays=delays[:5]
 sent=False
 denied=False
 last_attempt=len(delays)-1
 previous=None
 confirmed=0
 for attempt,delay in enumerate(delays):
  if delay:time.sleep(delay)
  if not valid_request():return 'cancelled'
  try:actual=state(link)
  except json.JSONDecodeError:actual='unavailable'
  except ValueError:return 'check TV address'
  except Exception:actual='unavailable'
  if not valid_request():return 'cancelled'
  if actual!=previous:
   print(getattr(link,'n','TV'),goal,'observed',actual,flush=True)
   previous=actual
  if actual==goal or (desired and actual=='reported on'):
   confirmed+=1
   if confirmed>=2 and actual=='reported on':return 'TV reports on, media service unavailable'
   if confirmed==1 and attempt==last_attempt:delays.append(1)
   if confirmed>=2:return ('verified ' if sent else 'already ')+goal
   continue
  confirmed=0
  if desired and (actual!='standby' or denied or (sent and attempt>=2)):
   wake(link.ip,link.hw)
  if actual not in ('standby','on') or sent or denied:continue
  try:
   link.ready()
   if not valid_request():return 'cancelled'
   if state(link)!=actual:continue
  except PermissionError:
   denied=True
   print(getattr(link,'n','TV'),'IP remote approval required',flush=True)
   if not desired:return 'pair in Twinview'
   continue
  except Exception as exc:
   print(getattr(link,'n','TV'),'connection',type(exc).__name__,flush=True)
   link.close_tv()
   if desired and valid_request():wake(link.ip,link.hw)
   continue
  if not valid_request():return 'cancelled'
  sent=True
  print(getattr(link,'n','TV'),'sending one power key for',goal,flush=True)
  try:link.press('POWER')
  except Exception:pass
 if denied:return 'pair in Twinview'
 if sent:return 'power key unconfirmed'
 return 'TV unavailable'
