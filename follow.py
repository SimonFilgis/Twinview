"""Follow DRM display state and the USB-C dock independently of the remote UI."""
import os,time,threading,sys
from pathlib import Path
from gi.repository import Gio,GLib
from remote import Link,mac,power,data
def read(p):
 try:return p.read_text().strip()
 except OSError:return ''
def hardware():
 dock=any(read(p/'idVendor')=='25a4' and read(p/'idProduct')=='9311' for p in Path('/sys/bus/usb/devices').glob('*'))
 outputs={}
 for p in Path('/sys/class/drm').glob('card*-*'):
  if read(p/'status')!='connected':continue
  try:edid=(p/'edid').read_bytes()
  except OSError:continue
  if edid[8:10]!=bytes.fromhex('4c2d'):continue
  outputs[p.name.split('-',1)[1]]=read(p/'dpms')=='On' and read(p/'enabled')=='enabled'
 return dock,outputs
def plan(order,dock,outputs):
 ports=['DP-1','DP-2']
 extras=sorted(set(outputs)-set(ports))
 if not dock and len(extras)==len(order):ports=extras
 else:ports+=extras
 result={}
 for i,n in enumerate(order):
  if i<len(ports) and ports[i] in outputs:result[n]=outputs[ports[i]]
  elif dock and i<2:result[n]=any(outputs.values()) if outputs else True
 return result
class Watch:
 def __init__(self):
  self.current={};self.generation={};self.pending=None;self.suspended=False;self.fd=None;self.last=0;self.working={};self.retry={};self.addresses={};self.alerted=set()
  self.bus=Gio.bus_get_sync(Gio.BusType.SYSTEM,None)
  self.bus.signal_subscribe('org.freedesktop.login1','org.freedesktop.login1.Manager','PrepareForSleep','/org/freedesktop/login1',None,Gio.DBusSignalFlags.NONE,self.sleep)
  self.inhibit()
 def inhibit(self):
  try:
   reply,fds=self.bus.call_with_unix_fd_list_sync('org.freedesktop.login1','/org/freedesktop/login1','org.freedesktop.login1.Manager','Inhibit',GLib.Variant('(ssss)',('sleep','Twinview','Send TV standby requests','delay')),None,Gio.DBusCallFlags.NONE,1500,None,None)
   self.fd=fds.get(reply.unpack()[0])
  except Exception as e:print('Sleep delay unavailable',e)
 def release(self):
  if self.fd is not None:os.close(self.fd);self.fd=None
  return False
 def sleep(self,*args):
  self.suspended=args[5].unpack()[0]
  if self.suspended:
   if power.settings().value('follow',True,type=bool):
    for n,on in list(self.current.items()):
     if on:self.change(n,False)
   self.deadline=time.monotonic()+3.6
   GLib.timeout_add(100,self.finish)
  else:
   self.release();self.inhibit();self.pending=None;self.current.clear();self.generation.clear()
 def finish(self):
  if not self.suspended:return False
  if any(t.is_alive() for t in self.working.values()) and time.monotonic()<self.deadline:return True
  return self.release()
 def change(self,n,on):
  marker=object();self.generation[n]=marker;self.retry.pop(n,None)
  def valid():return self.generation.get(n) is marker
  print(n,"Fedora requests","wake" if on else "sleep")
  def run():
   link=Link(n,background=True)
   try:
    result=power.reconcile(link,on,valid)
    print(n,'wake' if on else 'sleep',result)
    if valid() and on and result=='TV unavailable':self.retry[n]=time.monotonic()+15
    alerts={
     'pair in Twinview':'Check IP Remote approval on the TV.',
     'power key unconfirmed':'Power change could not be verified. Check the screen before toggling.',
     'check TV address':'The TV address has changed. Check Edit in Twinview.',
    }
    if on:alerts['TV unavailable']='Wake unconfirmed. Retrying. Check Power On with Mobile and Wi-Fi.'
    if valid() and result not in alerts:self.alerted.discard(n)
    if valid() and result in alerts and n not in self.alerted:
     import subprocess
     self.alerted.add(n)
     subprocess.run(['notify-send','Twinview · '+n,alerts[result]],check=False)
   except Exception as e:print(n,type(e).__name__)
   finally:link.close_tv()
  t=threading.Thread(target=run,daemon=True);self.working[n]=t;t.start()
 def tick(self):
  if self.suspended:return True
  s=power.settings();s.sync()
  if not s.value('follow',True,type=bool):
   self.generation.clear();self.current.clear();self.pending=None;self.retry.clear();return True
  mac.update(s.value('extra',{}) or {})
  order=list(dict.fromkeys([n for n in s.value('order',['116','115'],type=list) if n in mac]+list(mac)))
  dock,outputs=hardware();target=plan(order,dock,outputs)
  now=time.monotonic();sig=(dock,outputs,order,[power.address(n) for n in order])
  if sig!=self.pending:
   self.pending=sig;self.last=now
   for n in list(self.generation):
    if target.get(n)!=self.current.get(n):
     self.generation.pop(n,None)
     self.retry[n]=now
   return True
  if now-self.last<(.45 if any(target.values()) else 1.6):return True
  for n in self.current.keys()-target.keys():
   self.generation.pop(n,None);self.retry.pop(n,None)
  for n,on in target.items():
   addr=power.address(n)
   if self.addresses.get(n)!=addr or self.current.get(n)!=on or now>=self.retry.get(n,float('inf')):self.change(n,on)
   self.addresses[n]=addr
  self.current=target
  return True
if __name__=='__main__':
 if '--check' in sys.argv:
  dock,outputs=hardware();print('dock',dock,outputs,plan(power.settings().value('order',['116','115'],type=list),dock,outputs));sys.exit()
 watch=Watch();GLib.timeout_add(750,watch.tick);GLib.MainLoop().run()
