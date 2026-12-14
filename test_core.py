import unittest, time
from unittest.mock import patch
from datetime import datetime, timezone, timedelta
import core
class PolicyTest(unittest.TestCase):
    def setUp(self):
        core.db=core.Memory()
    def test_default_off(self):
        self.assertIn("disabled",core.event("one",time.time()))
        self.assertFalse(core.demo_state()["locked"])
    def test_demo_success(self):
        core.put("enabled",True)
        self.assertEqual(core.event("one",time.time()),"Demo: lock verified")
        self.assertTrue(core.demo_state()["locked"])
        self.assertEqual(core.event("one",time.time()),"Duplicate ignored")
    def test_stale_email(self):
        self.assertIn("expired",core.event("one",time.time()-700))
    def test_cooldown(self):
        core.put("enabled",True)
        core.event("one",time.time())
        self.assertIn("cooldown",core.event("two",time.time()))
    def test_openings(self):
        for name in core.CLOSED:
            for value in (True,None):
                s=core.demo_state(); s["openings"][name]=value
                self.assertIn("Skipped",core.safe(s))
    def test_engine(self):
        for value in (True,None):
            s=core.demo_state();s["engine"]=value
            self.assertIn("Skipped",core.safe(s))
    def test_stale_state(self):
        s=core.demo_state()
        s["timestamp"]=(datetime.now(timezone.utc)-timedelta(minutes=3)).isoformat()
        self.assertIn("stale",core.safe(s))
    def test_unknown_lock(self):
        s=core.demo_state();s["locked"]=None
        self.assertIn("Skipped",core.safe(s))
    def test_live_gate(self):
        with patch.object(core,"MODE","live"),patch.dict("os.environ",{"LIVE_LOCK_APPROVED":"no"}),patch.object(core,"manager") as m:
            self.assertIn("not approved",core.run_lock())
            m.assert_not_called()
    def test_forced_report(self):
        stamp=datetime.now(timezone.utc)
        report={"syncDate":{"utc":stamp.isoformat()},"doorLock":False,"engine":False,
                "doorStatus":dict.fromkeys(("frontLeft","frontRight","backLeft","backRight","hood","trunk"),False)}
        raw={"payload":{"vehicleStatusRpt":{"vehicleStatus":report}}}
        self.assertIsNone(core.safe(core.forced_report(raw,datetime.fromisoformat)))
        del report["doorStatus"]["hood"]
        self.assertIn("unknown",core.safe(core.forced_report(raw,datetime.fromisoformat)))
        self.assertIn("missing",core.safe(core.forced_report({},datetime.fromisoformat)))
    def test_auto_live_gate(self):
        core.put("enabled",True)
        with patch.object(core,"MODE","live"),patch.dict("os.environ",{"LIVE_LOCK_APPROVED":"yes","AUTO_LOCK_APPROVED":"no"}),patch.object(core,"manager") as m:
            self.assertIn("automatic live locking not approved",core.run_lock(True))
            m.assert_not_called()
    def test_manual_recent_report(self):
        s=core.demo_state()
        s["timestamp"]=(datetime.now(timezone.utc)-timedelta(seconds=133)).isoformat()
        self.assertIn("stale",core.safe(s))
        self.assertIsNone(core.safe(s,max_age=300))
        s["engine"]=True
        self.assertIn("unsafe",core.safe(s,max_age=300))
        s["engine"]=False
        s["timestamp"]=(datetime.now(timezone.utc)-timedelta(seconds=301)).isoformat()
        self.assertIn("stale",core.safe(s,max_age=300))
    def test_supervised_old_report(self):
        s=core.demo_state()
        s["timestamp"]=(datetime.now(timezone.utc)-timedelta(hours=4)).isoformat()
        with patch.object(core,"MODE","live"),patch.dict("os.environ",{"LIVE_LOCK_APPROVED":"yes"}),patch.object(core,"manager") as m,patch.object(core,"snapshot",return_value=s),patch.object(core.time,"sleep"):
            from unittest.mock import Mock
            vm=Mock()
            vm.lock.return_value=None
            m.return_value=(vm,"test")
            self.assertIn("stale",core.run_lock())
            vm.lock.assert_not_called()
            core.delete("cooldown")
            self.assertIn("stale",core.run_lock(supervised=True))
            vm.lock.assert_not_called()
            core.delete("cooldown")
            s["engine"]=True
            self.assertIn("stale",core.run_lock(supervised=True))
            vm.lock.assert_not_called()
            self.assertIn("cannot be automatic",core.run_lock(automatic=True,supervised=True))
    def test_numeric_openings(self):
        from datetime import datetime, timezone
        report={"syncDate":{"utc":datetime.now(timezone.utc).isoformat()},"doorLock":False,"engine":False,"doorStatus":dict.fromkeys(("frontLeft","frontRight","backLeft","backRight","hood","trunk"),0)}
        raw={"payload":{"vehicleStatusRpt":{"vehicleStatus":report}}}
        self.assertIsNone(core.safe(core.forced_report(raw,datetime.fromisoformat)))
        report["doorStatus"]["hood"]=1
        self.assertIn("hood open",core.safe(core.forced_report(raw,datetime.fromisoformat)))
        report["doorStatus"]["hood"]=2
        self.assertIn("hood unknown",core.safe(core.forced_report(raw,datetime.fromisoformat)))
    def test_dry_email_no_command(self):
        state=core.demo_state()
        with patch.object(core,"MODE","live"),patch.object(core,"manager") as m,patch.object(core,"snapshot",return_value=state):
            from unittest.mock import Mock
            vm=Mock()
            m.return_value=(vm,"test")
            self.assertIn("Eligible",core.dry_email("dry-one",time.time()))
            self.assertIn("duplicate",core.dry_email("dry-one",time.time()))
            vm.lock.assert_not_called()
            self.assertIsNone(core.get("cooldown"))
    def test_fresh_status_waits(self):
        old=core.demo_state()
        old["timestamp"]=(datetime.now(timezone.utc)-timedelta(minutes=6)).isoformat()
        fresh=core.demo_state()
        with patch.object(core,"snapshot",side_effect=[old,fresh]) as read,patch.object(core.time,"sleep"):
            self.assertEqual(core.fresh_status(None,"test",time.time()),(fresh,None))
            self.assertEqual(read.call_count,2)
        with patch.object(core,"snapshot",return_value=old) as read,patch.object(core.time,"sleep"):
            self.assertIn("stale",core.fresh_status(None,"test",time.time())[1])
            self.assertEqual(read.call_count,6)
    def test_one_shot_consumed(self):
        core.put("enabled",True)
        core.put("enabled_at",time.time()-1)
        core.put("enabled_until",time.time()+900)
        self.assertEqual(core.event("first",time.time()),"Demo: lock verified")
        self.assertFalse(core.auto_enabled())
        core.delete("cooldown")
        self.assertIn("one-shot",core.event("second",time.time()))
    def test_expired_one_shot(self):
        core.put("enabled",True)
        core.put("enabled_until",time.time()-1)
        self.assertFalse(core.auto_enabled())
        self.assertIn("disabled",core.run_lock(automatic=True))
    def test_old_alert_not_eligible(self):
        core.put("enabled_at",time.time())
        with patch.object(core,"MODE","live"),patch.object(core,"run_lock") as run:
            self.assertIn("predates",core.event("old",time.time()-10))
            run.assert_not_called()
    def test_auto_paused_during_refresh(self):
        core.put("enabled",True)
        vm=__import__("unittest").mock.Mock()
        def fresh(*args):
            core.put("enabled",False)
            return core.demo_state(),None
        with patch.object(core,"MODE","live"),patch.dict("os.environ",{"LIVE_LOCK_APPROVED":"yes","AUTO_LOCK_APPROVED":"yes"}),patch.object(core,"manager",return_value=(vm,"test")),patch.object(core,"fresh_status",side_effect=fresh):
            self.assertIn("paused",core.run_lock(automatic=True))
            vm.lock.assert_not_called()
if __name__=="__main__": unittest.main()
