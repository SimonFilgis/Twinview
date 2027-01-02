"""KDE quick menu, per-user login entry and single-instance command delivery."""
import sys, os
from pathlib import Path
from PyQt6.QtCore import QStandardPaths, QLockFile, QProcess, QSignalBlocker
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QMessageBox
from PyQt6.QtGui import QCursor, QIcon
BASE=Path(__file__).resolve().parent
ENTRY='local.twinview.Remote.desktop'
def startup_file():
    return Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.ConfigLocation))/'autostart'/ENTRY

def set_startup(enabled):
    path=startup_file()
    try:
        if enabled:
            path.parent.mkdir(parents=True,exist_ok=True)
            tmp=path.with_suffix('.tmp'+str(os.getpid()))
            tmp.write_text(f'''[Desktop Entry]
Type=Application
Name=Twinview
Exec=/usr/bin/python3 "{BASE}/remote.py" --background
Icon={BASE}/twinview.svg
Terminal=false
''')
            tmp.replace(path)
        else:
            path.unlink(missing_ok=True)
    except OSError as exc:
        QMessageBox.warning(None,'Twinview',str(exc))
    return path.exists()

def sync(control):
    with QSignalBlocker(control):
        control.setChecked(startup_file().exists())

def bind(control):
    sync(control)
    def change(value):
        set_startup(value)
        sync(control)
    control.toggled.connect(change)

def menu(send,quit_action=False):
    m=QMenu()
    m.setStyleSheet('QMenu{background:#192231;color:#edf4fc;border:1px solid #425066;padding:6px} QMenu::item{padding:9px 22px 9px 32px;border-radius:6px} QMenu::item:selected{background:#35475e} QMenu::indicator:unchecked{width:12px;height:12px;border:1px solid #93a6bc;border-radius:3px;margin-left:8px} QMenu::indicator:checked{width:12px;height:12px;background:#73ead1;border:1px solid #73ead1;border-radius:3px;margin-left:8px} QMenu::separator{height:1px;background:#405064;margin:5px}')
    m.addAction(QIcon.fromTheme('system-shutdown'),'Power off all TVs',lambda:send('off'))
    m.addAction('Wake all TVs',lambda:send('wake'))
    m.addSeparator()
    m.addAction('Open Twinview',lambda:send('open'))
    auto=m.addAction('Autostart at login')
    auto.setCheckable(True)
    bind(auto)
    m.aboutToShow.connect(lambda:sync(auto))
    if quit_action:
        m.addSeparator()
        m.addAction('Quit remote',QApplication.quit)
    return m

def dispatch(command):
    return QProcess.startDetached('/usr/bin/python3',[str(BASE/'remote.py'),'--'+command])[0]

def quick():
    m=menu(dispatch)
    m.exec(QCursor.pos())

def start(app,Remote):
    cmd=next((x[2:] for x in sys.argv if x in ('--off','--wake','--background','--open')),'open')
    name=QStandardPaths.writableLocation(QStandardPaths.StandardLocation.RuntimeLocation)+'/twinview-remote'
    server=QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    lock=QLockFile(name+'.lock')
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        client=QLocalSocket()
        client.connectToServer(name)
        if client.waitForConnected(1000):
            client.write((cmd+'\n').encode())
            client.flush()
            if client.bytesToWrite():client.waitForBytesWritten(1000)
            client.disconnectFromServer()
            return 0
        raise RuntimeError(client.errorString())
    QLocalServer.removeServer(name)
    if not server.listen(name):raise RuntimeError(server.errorString())
    window=Remote()
    tray=QSystemTrayIcon(window.windowIcon())
    tray.setToolTip('Twinview · TV remote')
    def execute(action):
        w=window
        while hasattr(w,'next_window'):w=w.next_window
        if action=='open':
            w.showNormal();w.raise_();w.activateWindow()
        elif action in ('off','wake'):
            w.quick_power(action)
    def accept():
        while server.hasPendingConnections():
            c=server.nextPendingConnection()
            def read(c=c):
                if c.canReadLine():
                    execute(bytes(c.readLine()).decode(errors='ignore').strip())
                    c.disconnectFromServer()
            c.readyRead.connect(read)
            c.disconnected.connect(c.deleteLater)
            read()
    server.newConnection.connect(accept)
    context=menu(execute,True)
    tray.setContextMenu(context)
    tray.activated.connect(lambda reason:execute('open') if reason==QSystemTrayIcon.ActivationReason.Trigger else None)
    app.setQuitOnLastWindowClosed(False)
    app.twintray=tray
    tray.show()
    execute(cmd)
    return app.exec()
