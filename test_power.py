import unittest
from unittest.mock import Mock,patch
import power

class PowerTests(unittest.TestCase):
 def setUp(self):
  self.link=Mock(ip='192.0.2.10',hw='020000000001',n='test')
  for name in ('wake','renderer','time'):
   patcher=patch.object(power,name)
   setattr(self,name,patcher.start())
   self.addCleanup(patcher.stop)
 def test_overnight(self):
  self.link.check.side_effect=[TimeoutError(),'unknown','standby','standby','on','on']
  self.renderer.side_effect=[False,False,False,True,True]
  self.assertEqual(power.reconcile(self.link,True),'verified on')
  self.link.press.assert_called_once_with('POWER')
  self.assertGreaterEqual(self.wake.call_count,2)
 def test_misleading_standby(self):
  self.link.check.return_value='standby'
  self.renderer.return_value=True
  self.assertEqual(power.reconcile(self.link,True),'TV unavailable')
  self.link.press.assert_not_called()
  self.wake.assert_called()
 def test_no_repeat_when_approval_needed(self):
  self.link.check.return_value='standby'
  self.renderer.return_value=False
  self.link.ready.side_effect=PermissionError()
  self.assertEqual(power.reconcile(self.link,True),'pair in Twinview')
  self.link.ready.assert_called_once()
  self.link.press.assert_not_called()
 def test_no_double_toggle(self):
  self.link.check.return_value='on'
  self.renderer.return_value=True
  self.assertEqual(power.reconcile(self.link,False),'power key unconfirmed')
  self.link.press.assert_called_once()
 def test_cancel(self):
  self.assertEqual(power.reconcile(self.link,True,lambda:False),'cancelled')
  self.link.check.assert_not_called()
 def test_network_wake(self):
  self.link.check.side_effect=[TimeoutError(),'on','on']
  self.renderer.side_effect=[True,True]
  self.assertEqual(power.reconcile(self.link,True),'already on')
  self.link.ready.assert_not_called()
 def test_late_wake(self):
  self.link.check.side_effect=['unknown']*4+['on','on']
  self.renderer.side_effect=[False]*4+[True,True]
  self.assertEqual(power.reconcile(self.link,True,manual=True),'already on')
  self.link.press.assert_not_called()

 def test_immediate_standby_wake(self):
  self.link.check.side_effect=['standby','standby','on','on']
  self.renderer.side_effect=[False,False,True,True]
  self.link.press.side_effect=lambda key:self.time.sleep.assert_not_called()
  self.assertEqual(power.reconcile(self.link,True),'verified on')
  self.link.press.assert_called_once_with('POWER')
  self.wake.assert_not_called()
 def test_already_waking(self):
  self.link.check.side_effect=['standby','on','on','on']
  self.renderer.side_effect=[False,True,True,True]
  self.assertEqual(power.reconcile(self.link,True),'already on')
  self.link.press.assert_not_called()
 def test_manual_wake_without_renderer(self):
  self.link.check.side_effect=[TimeoutError(),'on','on']
  self.renderer.return_value=False
  self.assertEqual(power.reconcile(self.link,True),'TV reports on, media service unavailable')
  self.wake.assert_called_once()
  self.link.ready.assert_not_called()
  self.link.press.assert_not_called()
 def test_no_blind_sleep_without_renderer(self):
  self.link.check.return_value='on'
  self.renderer.return_value=False
  power.reconcile(self.link,False)
  self.link.press.assert_not_called()
