"""Shared persistence, Kia adapter, and fail-closed locking policy."""
import os, json, time, secrets, hashlib, threading, urllib.request
from datetime import datetime, timezone
from cryptography.fernet import Fernet
from dotenv import load_dotenv
load_dotenv()
MODE = os.getenv("MODE", "demo")
if MODE not in ("demo", "live"):
    raise RuntimeError("Invalid MODE")
if MODE == "live" and os.getenv("VERCEL") and os.getenv("VERCEL_ENV") != "production":
    raise RuntimeError("Live mode is restricted to production deployments")
PREFIX = "telluride:community:v1:" + MODE + ":"

class Memory:
    def __init__(self):
        self.data = {}
        self.guard = threading.RLock()
    def call(self, *args):
        with self.guard:
            cmd, key, *rest = args
            if key in self.data and self.data[key][1] < time.time():
                del self.data[key]
            if cmd == "GET":
                return self.data.get(key, (None, 0))[0]
            if cmd == "SET":
                if "NX" in rest[1:] and key in self.data:
                    return None
                expiry = time.time() + int(rest[rest.index("EX")+1]) if "EX" in rest[1:] else float("inf")
                self.data[key] = (rest[0], expiry)
                return "OK"
            if cmd == "DEL":
                return int(self.data.pop(key, None) is not None)
            raise RuntimeError("Unknown command")

class Redis:
    def __init__(self):
        self.url = os.getenv("UPSTASH_REDIS_REST_URL") or os.environ["KV_REST_API_URL"]
        self.token = os.getenv("UPSTASH_REDIS_REST_TOKEN") or os.environ["KV_REST_API_TOKEN"]
        if not self.url.startswith("https://"):
            raise ValueError("HTTPS required")
    def call(self, *args):
        req = urllib.request.Request(self.url, data=json.dumps(args).encode(), headers={
            "Authorization": "Bearer " + self.token, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as response:
            data = json.load(response)
        if "error" in data:
            raise RuntimeError("Redis operation failed")
        return data["result"]

db = Redis() if os.getenv("UPSTASH_REDIS_REST_URL") or os.getenv("KV_REST_API_URL") or MODE == "live" else Memory()
def get(key, default=None):
    val = db.call("GET", PREFIX+key)
    return json.loads(val) if val is not None else default
def put(key, value, *opts):
    return db.call("SET", PREFIX+key, json.dumps(value), *opts)
def claim(key, seconds):
    return put(key, True, "NX", "EX", seconds) == "OK"
def delete(key):
    return db.call("DEL", PREFIX+key)
def audit(result):
    history = get("history", [])
    put("history", [{"time": datetime.now(timezone.utc).isoformat(), "result": result}]+history[:39])
    return result

def save_token(token, vehicle_id):
    payload = {name: getattr(token, name, None) for name in ("username","password","access_token","refresh_token","device_id","pin")}
    payload["valid_until"] = token.valid_until.isoformat()
    cipher = Fernet(os.environ["TOKEN_KEY"].encode())
    put("auth", cipher.encrypt(json.dumps({"token":payload,"vehicle_id":vehicle_id}).encode()).decode())

def read_token():
    from hyundai_kia_connect_api.Token import Token
    data = json.loads(Fernet(os.environ["TOKEN_KEY"].encode()).decrypt(get("auth").encode()))
    payload = data["token"]
    payload["valid_until"] = datetime.fromisoformat(payload["valid_until"])
    return Token(**payload), data["vehicle_id"]

def manager():
    from hyundai_kia_connect_api import VehicleManager
    token, vid = read_token()
    vm = VehicleManager(region=3, brand=1, username=token.username, password=token.password,
                        pin=token.pin or "", token=token)
    vm.check_and_refresh_token()
    if not vm.vehicles:
        vm.initialize_vehicles()
    if vid not in vm.vehicles:
        raise RuntimeError("Selected vehicle unavailable")
    save_token(vm.token, vid)
    return vm, vid

CLOSED = ("front_left_door_is_open","front_right_door_is_open","back_left_door_is_open",
          "back_right_door_is_open","hood_is_open","trunk_is_open")
def boolean(value):
    if type(value) is bool:
        return value
    if type(value) is int and value in (0, 1):
        return bool(value)
    return None

def forced_report(raw, parse_stamp):
    # US Kia rems/rvs returns the actual live report under payload.
    # Never combine fresh timestamps with cached door/engine fields.
    report = raw.get("payload", {}).get("vehicleStatusRpt", {}).get("vehicleStatus", {})
    doors = report.get("doorStatus") or {}
    stamp = report.get("syncDate", {}).get("utc")
    return {"locked": boolean(report.get("doorLock")),
            "engine": boolean(report.get("engine")),
            "openings": {key: boolean(doors.get(field)) for key, field in zip(
                CLOSED, ("frontLeft", "frontRight", "backLeft", "backRight", "hood", "trunk"))},
            "timestamp": parse_stamp(stamp).isoformat() if stamp else None}

def snapshot(vm, vid, force=False):
    if force:
        from hyundai_kia_connect_api.utils import parse_datetime
        raw = vm.api._get_forced_vehicle_state(vm.token, vm.get_vehicle(vid))
        return forced_report(raw, lambda stamp: parse_datetime(stamp, vm.api.data_timezone))
    vm.update_vehicle_with_cached_state(vid)
    v = vm.get_vehicle(vid)
    stamp = v.last_updated_at
    return {"locked":boolean(v.is_locked), "engine":boolean(v.engine_is_running),
            "openings":{k:boolean(getattr(v,k,None)) for k in CLOSED},
            "timestamp": stamp.isoformat() if stamp else None}
def demo_state():
    return {"locked":get("demo_locked",False),"engine":False,
            "openings":dict.fromkeys(CLOSED,False),"timestamp":datetime.now(timezone.utc).isoformat()}
def safe(state, since=None, max_age=90):
    try:
        stamp = datetime.fromisoformat(state["timestamp"])
        age = (datetime.now(timezone.utc)-stamp).total_seconds()
        if not -5 <= age <= max_age or (since and stamp.timestamp() < since):
            return "Skipped: stale vehicle status"
    except (TypeError, ValueError, KeyError):
        return "Skipped: missing vehicle timestamp"
    if state.get("locked") is True:
        return "Already locked"
    if state.get("locked") is not False or state.get("engine") is not False:
        return "Skipped: lock or engine state unsafe/unknown"
    if any(state.get("openings",{}).get(k) is not False for k in CLOSED):
        return "Skipped: opening ajar or unknown: " + ", ".join(k.replace("_is_open","").replace("_"," ") + (" open" if state.get("openings",{}).get(k) is True else " unknown") for k in CLOSED if state.get("openings",{}).get(k) is not False)
    return None

def fresh_status(vm, vid, started):
    """Wait briefly for the forced refresh to propagate; fail closed."""
    state = snapshot(vm, vid, True)
    reason = safe(state, started-5)
    for _ in range(5):
        if reason not in ("Skipped: stale vehicle status", "Skipped: missing vehicle timestamp"):
            break
        time.sleep(3)
        state = snapshot(vm, vid)
        reason = safe(state, started-5)
    return state, reason

def auto_enabled():
    if not get("enabled",False): return False
    until = get("enabled_until",0)
    if until and time.time() >= until:
        put("enabled",False)
        return False
    return True

def run_lock(automatic=False, supervised=False):
    if automatic and supervised:
        return audit("Skipped: supervised mode cannot be automatic")
    if automatic and not auto_enabled():
        return audit("Skipped: auto-lock disabled")
    if automatic and MODE == "live" and os.getenv("AUTO_LOCK_APPROVED") != "yes":
        return audit("Skipped: automatic live locking not approved")
    if MODE == "live" and os.getenv("LIVE_LOCK_APPROVED") != "yes":
        return audit("Skipped: live locking not approved")
    # Atomic cooldown prevents concurrent requests and duplicate commands.
    if not claim("cooldown", 300):
        return audit("Skipped: five-minute cooldown")
    try:
        if MODE == "demo":
            reason = safe(demo_state())
            if reason:
                return audit(reason)
            put("demo_locked", True)
            return audit("Demo: lock verified")
        vm, vid = manager()
        started = time.time()
        state, reason = fresh_status(vm, vid, started)
        put("status", state)
        if reason:
            return audit(reason + " (reported: " + str(state.get("timestamp")) + ")")
        if automatic and not auto_enabled():
            return audit("Skipped: auto-lock paused")
        # Exactly one command; no command retries even on timeout.
        sent = time.time()
        action_id = vm.lock(vid)
        audit("Kia accepted lock request; awaiting vehicle confirmation")
        if action_id:
            try:
                result = vm.check_action_status(vid, action_id, synchronous=False)
                audit("Kia command status: " + result.name + "; physical lock not yet verified")
            except Exception:
                audit("Kia command acknowledgment check unavailable")
        for _ in range(3):
            time.sleep(5)
            state = snapshot(vm, vid)
            put("status", state)
            stamp = datetime.fromisoformat(state["timestamp"]) if state["timestamp"] else None
            if state["locked"] is True and stamp and stamp.timestamp() >= sent-1:
                return audit("Lock verified by newer vehicle status")
        return audit("Lock requested; not verified. Check Kia app.")
    except Exception:
        return audit("Operation failed or outcome unknown; check Kia app. No retry.")

def dry_email(message_id, received_at):
    if not -30 <= time.time()-received_at <= 600:
        return audit("Dry run: expired or future email")
    if not claim("dry:"+hashlib.sha256(message_id.encode()).hexdigest(),86400*7):
        return "Dry run: duplicate ignored"
    try:
        started=time.time()
        if MODE=="demo":
            state=demo_state()
        else:
            vm,vid=manager()
            state,decision=fresh_status(vm,vid,started)
        if MODE=="demo":
            decision=safe(state,started-5)
        state["safety_result"]=decision or "Eligible under automatic status checks (no lock sent)"
        put("status",state)
        return audit("Dry run email: "+state["safety_result"])
    except Exception:
        return audit("Dry run email: status read failed; no lock sent")

def event(message_id, received_at):
    age = time.time()-received_at
    if not -30 <= age <= 600:
        return audit("Skipped: expired or future email")
    if MODE == "live" and received_at <= get("enabled_at", float("inf")):
        return audit("Skipped: alert predates activation")
    key = "event:"+hashlib.sha256(message_id.encode()).hexdigest()
    if not claim(key, 86400*7):
        return "Duplicate ignored"
    until=get("enabled_until",0)
    if until:
        if not auto_enabled() or not claim("once:"+str(get("enabled_at",0)),900):
            return audit("Skipped: one-shot authorization expired or consumed")
        try:
            return run_lock(automatic=True)
        finally:
            put("enabled",False)
    return run_lock(automatic=True)
