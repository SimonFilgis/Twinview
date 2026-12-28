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
 if reported=='on' or renderer(link.ip):return 'on'
 return reported
def reconcile(link,desired,valid_request=lambda:True,manual=False):
 # Only send one toggle per transition. Never retry a toggle after an ambiguous send.
 for delay in (([0,1,2] if manual else [0,2,4,8,15,30,60,120]) if desired else [0,1]):
  if delay:time.sleep(delay)
  if not valid_request():return 'cancelled'
  try:actual=state(link)
  except ValueError:return 'check TV address'
  except Exception:
   if desired:wake(link.ip,link.hw)
   continue
  if actual==('on' if desired else 'standby'):return 'already '+actual
  if actual not in ('standby','on'):return 'unknown state'
  try:
   link.ready()
   if not valid_request():return 'cancelled'
   if state(link)!=actual:return 'state changed'
  except PermissionError:return 'pair in Twinview'
  except Exception:
   if desired:wake(link.ip,link.hw)
   continue
  if not valid_request():return 'cancelled'
  link.press('POWER')
  time.sleep(2)
  try:return 'reported '+state(link)
  except Exception:return 'sent, offline'
 return 'TV unavailable'
