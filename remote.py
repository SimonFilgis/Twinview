#!/usr/bin/python3
import os,sys,json,ssl,http.client,socket,base64,time,threading,queue
from pathlib import Path
from PyQt6.QtCore import *
from PyQt6.QtGui import *
from PyQt6.QtWidgets import *
from PyQt6.QtSvg import QSvgRenderer
base=Path(__file__).resolve().parent
data=base
sys.path.insert(0,str(data/'lib'))
import tempfile
import websocket
import power
import desktop
os.umask(0o077)
mac={k:v['mac'] for k,v in power.screens.items()}
mint='#73ead1'
peach='#ffb18d'
paths={
'power':'M12 2V11 M6.5 5.5a9 9 0 1 0 11 0',
'home':'M3 11L12 3 21 11V21H15V14H9V21H3Z',
'back':'M10 5L3 12 10 19M3 12H15Q21 12 21 19',
'up':'M5 15L12 8 19 15','down':'M5 9L12 16 19 9','left':'M15 5L8 12 15 19','right':'M9 5L16 12 9 19',
'input':'M10 4H21V20H10M2 12H15M10 7L15 12 10 17',
'menu':'M3 6H21M3 12H21M3 18H21',
'mute':'M2 9H6L12 4V20L6 15H2ZM16 9L22 15M22 9L16 15',
'minus':'M4 12H20','plus':'M4 12H20M12 4V20',
'info':'M12 2a10 10 0 1 0 .01 0M12 11V17M12 7V7.5',
'both':'M2 4H10V17H2ZM14 4H22V17H14ZM4 20H8M16 20H20',
'edit':'M4 16L17 3 21 7 8 20 3 21Z M14 6L18 10',
'wake':'M2 8Q12 0 22 8M5 12Q12 6 19 12M9 16Q12 13 15 16M12 20V20.1',
'play':'M4 4L13 12 4 20ZM16 5V19M21 5V19'}
def icon(name,color='#e7edf5'):
 pix=QPixmap(48,48);pix.fill(Qt.GlobalColor.transparent)
 p=QPainter(pix)
 QSvgRenderer(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="{paths[name]}" fill="none" stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>'.encode()).render(p)
 p.end();return QIcon(pix)
pair_dir=Path.home()/'.local/share/twinview'
def store_token(path,value):
 value=str(value).strip()
 if not value or value=='None':return
 path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
 with tempfile.NamedTemporaryFile(mode='w',dir=path.parent,delete=False) as f:
  f.write(value)
 os.replace(f.name,path)
class Link(QObject):
 result=pyqtSignal(str,str,str)
 def __init__(self,n,background=False):
  super().__init__();self.n=n;self.ip=power.address(n);self.hw=mac[n];self.background=background;self.q=queue.Queue(48);self.ws=None;self.checking=False;self.last=0;self.dead=threading.Event()
  if not background:threading.Thread(target=self.worker,daemon=True).start()
 def check(self):
  c=http.client.HTTPConnection(self.ip,8001,timeout=2)
  try:
   c.request('GET','/api/v2/')
   d=json.load(c.getresponse())['device']
   if d['wifiMac'].replace(':','').lower()!=self.hw:raise ValueError('Address changed')
   return str(d.get('PowerState') or 'unknown').strip().lower()
  finally:c.close()
 def poll(self):
  if self.checking:return
  self.checking=True
  def probe():
   try:state=self.check()
   except Exception as e:state='Address changed' if str(e)=='Address changed' else 'Unavailable'
   self.checking=False
   self.result.emit(self.n,'check',state)
  threading.Thread(target=probe,daemon=True).start()
 def listen(self,ws,dead,pong):
  try:
   while not dead.is_set():
    frame,_=ws.recv_data(control_frame=True)
    if frame==websocket.ABNF.OPCODE_CLOSE:break
    if frame==websocket.ABNF.OPCODE_PONG:pong.set()
  except Exception:pass
  finally:dead.set()
 def ready(self):
  if self.ws and not self.dead.is_set():
   if time.monotonic()-self.last<1.5:return
   try:
    self.pong.clear();self.ws.ping()
    if self.pong.wait(.45) and not self.dead.is_set():return
   except Exception:pass
  self.close_tv();self.check();self.connect_tv()
 def connect_tv(self):
  token=pair_dir/('token'+self.n)
  url='wss://'+self.ip+':8002/api/v2/channels/samsung.remote.control?name='+base64.b64encode(b'Linux Desktop').decode()
  saved=token.read_text().strip() if token.exists() else ''
  if saved:url+='&token='+saved
  elif self.background:raise PermissionError('Pair in Twinview first')
  self.ws=websocket.create_connection(url,timeout=8,sslopt={'cert_reqs':ssl.CERT_NONE},http_no_proxy=[self.ip])
  try:reply=json.loads(self.ws.recv())
  except websocket.WebSocketTimeoutException as exc:
   raise PermissionError('TV approval timed out') from exc
  if reply['event']!='ms.channel.connect':raise PermissionError()
  if 'token' in reply['data']:store_token(token,reply['data']['token'])
  self.ws.settimeout(None)
  self.dead=threading.Event();self.pong=threading.Event()
  threading.Thread(target=self.listen,args=(self.ws,self.dead,self.pong),daemon=True).start()
 def press(self,key):
  self.ws.send(json.dumps(dict(method='ms.remote.control',params=dict(Cmd='Click',DataOfCmd='KEY_'+key,Option='false',TypeOfRemote='SendRemoteKey'))))
  self.last=time.monotonic()
 def worker(self):
  # Opening the window alone must never initiate IP remote approval.
  while True:
   try:key,stamp=self.q.get(timeout=10)
   except queue.Empty:
    if self.ws and not self.dead.is_set():
     try:
      self.pong.clear();self.ws.ping()
      if not self.pong.wait(1):self.close_tv()
     except Exception:self.close_tv()
    continue
   try:
    if time.monotonic()-stamp>12:
     self.result.emit(self.n,key,'Timed out · retry');continue
    if key in ('wake','off'):
     self.result.emit(self.n,key,power.reconcile(self,key=='wake',manual=True));continue
    if key=='POWER' and (not self.ws or self.dead.is_set()):
     try:self.check()
     except OSError:
      power.wake(self.ip,self.hw);self.result.emit(self.n,key,'Wake packets sent');continue
    try:self.ready()
    except (OSError,websocket.WebSocketTimeoutException):
     if key!='POWER':raise
     self.result.emit(self.n,key,power.reconcile(self,True,manual=True));continue
    delay=.085-(time.monotonic()-self.last)
    if delay>0:time.sleep(delay)
    self.press(key)
    self.result.emit(self.n,key,'Sent')
   except Exception as e:
    self.close_tv()
    self.result.emit(self.n,key,'Address changed' if str(e)=='Address changed' else ('Approve on TV' if isinstance(e,PermissionError) else 'Unavailable'))
 def close_tv(self):
  if self.ws:
   self.dead.set()
   try:self.ws.shutdown()
   except Exception:pass
  self.ws=None
class Card(QPushButton):
 def mousePressEvent(self,e):
  self.origin=e.globalPosition().toPoint();self.ghost=None
  super().mousePressEvent(e)
 def mouseMoveEvent(self,e):
  if not e.buttons() & Qt.MouseButton.LeftButton:return
  pos=e.globalPosition().toPoint()
  if not self.ghost and (pos-self.origin).manhattanLength()>=QApplication.startDragDistance():
   self.setDown(False);self.ghost=QLabel(self.window());self.ghost.setPixmap(self.grab())
   self.ghost.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
   self.ghost.resize(self.size());self.ghost.show();self.ghost.raise_();self.setCursor(Qt.CursorShape.ClosedHandCursor)
  if self.ghost:self.ghost.move(self.window().mapFromGlobal(pos)-self.rect().center())
 def mouseReleaseEvent(self,e):
  if getattr(self,'ghost',None):
   self.ghost.hide();self.ghost.deleteLater();self.ghost=None;self.setCursor(Qt.CursorShape.PointingHandCursor)
   point=e.globalPosition().toPoint()
   for n,c in self.window().cards.items():
    if c.rect().adjusted(-4,-10,4,10).contains(c.mapFromGlobal(point)):
     self.window().move_card(self.n,n);break
   e.accept();return
  super().mouseReleaseEvent(e)

 def __init__(self,n):
  super().__init__();self.n=n;self.color=mint if n=='115' else peach if n=='116' else '#c2afff';self.ip=power.address(n);self.state='Checking';self.active=False
  self.setFixedHeight(132);self.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Fixed)
  self.setCursor(Qt.CursorShape.PointingHandCursor)
 def paintEvent(self,e):
  p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing)
  r=QRectF(self.rect()).adjusted(1.5,1.5,-1.5,-1.5);clip=QPainterPath();clip.addRoundedRect(r,16,16);p.setClipPath(clip)
  a=self.n=='115';w=self.width();p.fillRect(self.rect(),QColor('#202632'))
  p.save();p.scale(w/220,1)
  g=QLinearGradient(0,0,0,78);g.setColorAt(0,QColor('#155068' if a else '#794967'));g.setColorAt(1,QColor(self.color));p.fillRect(0,0,220,78,g)
  p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor('#dcfff1' if a else '#ffe3ad'));p.drawEllipse(QPointF(161 if a else 61,36),17,17)
  if not a:p.translate(220,0);p.scale(-1,1)
  for col,pts in zip((['#36788a','#205268','#103445'] if a else ['#ac6264','#733e55','#402c47']),[[(0,31),(28,48),(75,17),(114,46),(134,38),(161,58),(220,30)],[(0,53),(49,30),(112,65),(146,52),(170,61),(220,41)],[(0,49),(42,64),(84,57),(134,71),(179,61),(220,53)]]):
   p.setBrush(QColor(col));p.drawPolygon(QPolygon([QPoint(*v) for v in pts+[(220,79),(0,79)]]))
  p.restore()
  if self.n not in ('115','116'):p.fillRect(0,0,w,79,QColor(90,60,220,110))
  p.setPen(QColor('white'));p.setFont(QFont('Roboto',12,650));p.drawText(14,101,p.fontMetrics().elidedText(self.title,Qt.TextElideMode.ElideRight,w-53))
  p.setFont(QFont('Roboto',9));p.setPen(QColor('#c2cbd8'));p.drawText(14,120,self.ip+' · '+self.state)
  p.setClipping(False);p.setPen(QPen(QColor(self.color if self.active else '#8697aa' if self.underMouse() or self.hasFocus() else '#333b48'),2.5 if self.active else 1));p.setBrush(Qt.BrushStyle.NoBrush);p.drawPath(clip)
  if self.active:
   p.setBrush(QColor(self.color));p.setPen(Qt.PenStyle.NoPen);p.drawEllipse(QPointF(w-22,97),10,10);p.setPen(QPen(QColor('#152232'),2));p.drawPolyline(QPolygon([QPoint(w-27,97),QPoint(w-23,101),QPoint(w-17,94)]))
class Remote(QWidget):
 def __init__(self,existing=None):
  super().__init__();self.setWindowTitle('Twinview');self.setWindowIcon(QIcon(str(base/'twinview.svg')))
  self.settings=QSettings('Twinview','Remote')
  mac.update(self.settings.value('extra',{}) or {})
  saved=self.settings.value('order',['116','115'],type=list)
  self.order=list(dict.fromkeys([n for n in saved if n in mac]+list(mac)))
  self.setFixedWidth(max(480,42+len(mac)*205));self.cards={};self.links={};self.actions={};self.notes={}
  self.setStyleSheet('''QWidget{background:#131720;color:#f1f5fb;font:14px Roboto}
  QPushButton{background:#252c39;border:1px solid #323b4b;border-radius:13px;font-weight:500;padding:0 8px}
  QPushButton:hover{background:#354054;border-color:#53617a} QPushButton:pressed{background:#44526a}
  QPushButton:focus{border:1px solid #91b9d1} QPushButton:disabled{color:#818897}
  QCheckBox::indicator:unchecked{width:12px;height:12px;border:1px solid #91a1b7;border-radius:3px} QLabel{background:transparent} QLineEdit{padding:7px;border:1px solid #778899}''')
  v=QVBoxLayout(self);v.setContentsMargins(21,19,21,17);v.setSpacing(12)
  def row():
   h=QHBoxLayout();h.setSpacing(9);v.addLayout(h);return h
  def label(t,css):
   l=QLabel(t);l.setStyleSheet(css);return l
  self.label=label
  def button(t,i,fn,tip='',height=46):
   b=QPushButton(t);b.setFixedHeight(height);b.setCursor(Qt.CursorShape.PointingHandCursor);b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
   if i:b.setIcon(icon(i));b.setIconSize(QSize(19,19))
   b.clicked.connect(lambda:fn());b.setToolTip(tip or t);b.setAccessibleName(tip or t);return b
  h=row();h.addWidget(label('Twinview','font: bold 26px Roboto'));h.addStretch()
  self.addbtn=button('','plus',self.add_screen,'Add a Samsung TV on this network',36)
  self.addbtn.setVisible(len(mac)<3);h.addWidget(self.addbtn)
  h.addWidget(button(' Edit','edit',self.rename,'Edit name and IPv4 address',36))
  self.both=button(' Both' if len(mac)==2 else ' All','both',lambda:self.select('both'),'Control all screens',36);h.addWidget(self.both)
  h=row();self.strip=h
  for n in self.order:
   c=Card(n);c.title=self.settings.value(n,'Screen '+n);c.setAccessibleName(c.title);c.clicked.connect(lambda _,n=n:self.select(n));h.addWidget(c,1);self.cards[n]=c
   link=(existing or {}).get(n) or Link(n);link.result.connect(self.result);self.links[n]=link
  h=row();self.target=label('','font:bold 15px Roboto');h.addWidget(self.target);h.addStretch()
  self.wake=button(' Wake','wake',lambda:self.send('wake'),'Wake from network standby or send Wake-on-LAN packets',40);h.addWidget(self.wake)
  self.power=button(' Power','power',self.toggle,'Toggle power, regardless of reported state',40);self.power.setIcon(icon('power','#ff989b'));self.power.setStyleSheet('QPushButton{background:#402933;color:#ffb4b5;border-color:#623642} QPushButton:hover{background:#653542}');h.addWidget(self.power)
  def key(t,i,k,tip='',height=46):
   b=button(t,i,lambda:self.send(k),tip,height);self.actions[k]=b;return b
  h=row()
  for t,i,k in [(' Home','home','HOME'),(' Source','input','SOURCE'),(' Menu','menu','MENU')]:h.addWidget(key(t,i,k),1)
  h=row();left=QVBoxLayout();right=QVBoxLayout();h.addLayout(left,1)
  pad=QFrame();pad.setFixedSize(206,206);pad.setStyleSheet('QFrame{background:#202734;border-radius:103px}');h.addWidget(pad);h.addLayout(right,1)
  for t,i,k,x,y in [('','up','UP',72,5),('','down','DOWN',72,139),('','left','LEFT',5,72),('','right','RIGHT',139,72),('OK','','ENTER',72,72)]:
   b=key(t,i,k,k.title(),62);b.setParent(pad);b.setGeometry(x,y,62,62);b.setStyleSheet('QPushButton{border:none;border-radius:31px;background:transparent} QPushButton:hover,QPushButton:focus{background:#394659} QPushButton:pressed{background:#52627c}' if i else 'QPushButton{background:#e2edfa;color:#162338;font:bold 16px Roboto;border-radius:31px} QPushButton:hover{background:white} QPushButton:pressed{background:#91cabc}')
  for box,items in [(left,[('','plus','VOLUP','Volume up'),(' Mute','mute','MUTE','Mute / unmute'),('','minus','VOLDOWN','Volume down')]),(right,[(' Back','back','RETURN','Back'),(' Info','info','INFO','Show input information to identify this screen'),(' Exit','','EXIT','Exit TV menu')])]:
   for t,i,k,tip in items:box.addWidget(key(t,i,k,tip,60))
  h=row()
  for t,k in [('Rewind','REWIND'),('Play','PLAY'),('Pause','PAUSE'),('Forward','FF')]:h.addWidget(key(t,'',k),1)
  self.feedback=label('','color:#cad6e5;font:13px Roboto');self.feedback.setAlignment(Qt.AlignmentFlag.AlignCenter);v.addWidget(self.feedback)
  h=row();self.follow=QCheckBox('Follow Fedora displays');self.follow.setChecked(self.settings.value('follow',True,type=bool))
  self.follow.toggled.connect(self.set_follow);h.addWidget(self.follow);h.addStretch()
  self.autostart=QCheckBox('Autostart at login');desktop.bind(self.autostart);h.addWidget(self.autostart)
  self.autotimer=QTimer(self);self.autotimer.timeout.connect(lambda:desktop.sync(self.autostart));self.autotimer.start(750)
  self.pending_power=set()
  self.hint=label('','color:#9eacc1;font:13px Roboto');v.addWidget(self.hint)
  self.hints()
  for sequence,n in [('1',0),('2',1),('3',2),('B','both')]:
   QShortcut(QKeySequence(sequence),self,activated=lambda n=n:self.select('both' if n=='both' else self.order[n]) if n=='both' or n<len(self.order) else None).setAutoRepeat(False)
  for sequence,k in [('Left','LEFT'),('Right','RIGHT'),('Up','UP'),('Down','DOWN'),('Return','ENTER'),('Enter','ENTER'),('Esc','RETURN'),('M','MUTE')]:
   QShortcut(QKeySequence(sequence),self,activated=self.actions[k].click).setAutoRepeat(False)
  self.select(self.order[0]);self.poll();self.timer=QTimer(self);self.timer.timeout.connect(self.poll);self.timer.start(20000)
 def set_follow(self,value):
  self.settings.setValue('follow',value);self.settings.sync()
 def hints(self):
  self.hint.setText(('1 / 2' if len(self.order)==2 else '1 / 2 / 3')+'   Select by position      B   All      Arrows   Navigate      Enter   OK')
 def move_card(self,src,dst):
  if src==dst:return
  i=self.order.index(dst);self.order.remove(src);self.order.insert(i,src)
  self.strip.removeWidget(self.cards[src]);self.strip.insertWidget(i,self.cards[src],1)
  self.settings.setValue('order',self.order);self.settings.sync()
  self.select(self.selected);self.feedback.setText('Screen order saved · shortcuts follow the new positions.')
 def add_screen(self):
  ip,ok=QInputDialog.getText(self,'Add Samsung TV','Full IPv4 address',text='')
  if not ok:return
  try:
   ip=power.valid(ip)
   for k,l in self.links.items():
    if l.ip==ip:self.select(k);return
   n=ip.split('.')[-1]
   if n in mac:n='third'
   c=http.client.HTTPConnection(ip,8001,timeout=2)
   c.request('GET','/api/v2/');d=json.load(c.getresponse())['device'];c.close()
   addr=bytes.fromhex(d['wifiMac'].replace(':','')).hex()
   if d.get('OS')!='Tizen' or len(addr)!=12 or addr in mac.values():raise ValueError()
  except Exception:
   QMessageBox.warning(self,'Add screen','No new Tizen TV found at this address. Check the IP and power.');return
  if QMessageBox.question(self,'Add screen','Add '+str(d.get('modelName','Samsung TV'))+' at '+ip+'? Approve Linux Desktop on the TV when prompted.')!=QMessageBox.StandardButton.Yes:return
  self.settings.setValue('ip/'+n,ip)
  self.settings.setValue('extra',{n:addr});self.settings.setValue('order',self.order+[n]);self.settings.sync()
  self.next_window=Remote(self.links);self.next_window.select(n);self.next_window.show();self.next_window.send('INFO')
  self.timer.stop();self.hide()

 def select(self,n):
  self.selected=n;self.targets=self.order[:] if n=='both' else [n]
  for k,c in self.cards.items():c.active=k in self.targets;c.update()
  self.both.setStyleSheet('background:#38576a' if n=='both' else '')
  self.target.setText(('Both screens' if len(mac)==2 else 'All screens') if n=='both' else self.cards[n].title)
  self.feedback.setText('Drag screens to reorder   ·   Info identifies the selected TV')
 def rename(self):
  if self.selected=='both':
   self.feedback.setText('Select one screen to rename it.');return
  n=self.selected;c=self.cards[n];d=QDialog(self);d.setWindowTitle('Edit screen');form=QFormLayout(d)
  title=QLineEdit(c.title);title.setMaxLength(14);ip=QLineEdit(c.ip);ip.setMinimumWidth(210)
  form.addRow('Screen name',title);form.addRow('IPv4 address',ip)
  buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel)
  buttons.accepted.connect(d.accept);buttons.rejected.connect(d.reject);form.addRow(buttons)
  if not d.exec():return
  try:
   addr=power.valid(ip.text())
   if any(l.ip==addr for k,l in self.links.items() if k!=n):raise ValueError()
  except ValueError:QMessageBox.warning(self,'Address','Enter a unique IPv4 address.');return
  c.title=title.text().strip() or c.title;c.setAccessibleName(c.title)
  self.settings.setValue(n,c.title);self.settings.setValue('ip/'+n,addr);self.settings.sync()
  if c.ip!=addr:
   c.ip=addr;old=self.links[n];old.result.disconnect(self.result);old.close_tv()
   self.links[n]=Link(n);self.links[n].result.connect(self.result);self.links[n].poll()
  self.select(n)
 def poll(self):
  for l in self.links.values():
   l.poll()
 def quick_power(self,key):
  if self.pending_power:return
  self.pending_power=set(self.order)
  self.quick_results={}
  for n in self.order:
   if self.links[n].q.full():self.result(n,key,'Busy')
   else:self.links[n].q.put((key,time.monotonic()))
 def result(self,n,key,msg):
  if key in ('wake','off') and n in self.pending_power:
   self.quick_results[n]=msg
   self.pending_power.discard(n)
   if not self.pending_power:
    text='\n'.join(self.cards[k].title+' · '+self.quick_results[k] for k in self.order)
    tray=getattr(QApplication.instance(),'twintray',None)
    if tray:tray.showMessage('Twinview',text)
  if key=='check':
   c=self.cards[n];c.state='Reachable' if msg in ('on','standby') else msg;c.setToolTip(c.ip+' · Samsung reports '+msg+'\nPower readings can be inaccurate.');c.update()
  else:
   self.notes[n]=f'.{n}  {key.title()} · {msg}'
   self.feedback.setText('     '.join(self.notes.get(x,'') for x in self.targets))
 def toggle(self):
  if len(self.targets)>1 and QMessageBox.question(self,'Toggle all screens?','Each screen will switch to its opposite power state. Continue?',QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.Cancel,QMessageBox.StandardButton.Cancel)!=QMessageBox.StandardButton.Yes:return
  self.send('POWER');self.power.setEnabled(False);QTimer.singleShot(1100,lambda:self.power.setEnabled(True))
 def send(self,key):
  self.notes.clear();self.feedback.setText('Sending…')
  for n in self.targets:
   l=self.links[n]
   if l.q.full() or (key=='POWER' and not l.q.empty()):self.feedback.setText('Busy · try again');continue
   l.q.put((key,time.monotonic()))
if __name__=='__main__':
 if '--quick' in sys.argv and os.environ.get('DISPLAY'):os.environ['QT_QPA_PLATFORM']='xcb'
 app=QApplication(sys.argv);app.setStyle('Fusion');app.setDesktopFileName('local.twinview.Remote')
 if '--quick' in sys.argv:desktop.quick()
 else:sys.exit(desktop.start(app,Remote))
