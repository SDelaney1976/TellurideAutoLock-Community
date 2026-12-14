from flask import Flask, request, render_template_string, redirect, jsonify, session, abort
import os, secrets, hmac, time, math, logging, hashlib, json
from types import SimpleNamespace
from datetime import datetime, timedelta
from urllib.parse import urlsplit
from core import save_token
from cryptography.fernet import Fernet
from core import claim, auto_enabled
from core import MODE, get, put, delete, event, run_lock, manager, snapshot, demo_state, safe, audit, dry_email
logging.getLogger("hyundai_kia_connect_api").setLevel(logging.CRITICAL)
app = Flask(__name__)
password = os.getenv("ADMIN_PASSWORD","")
webhook = os.getenv("WEBHOOK_SECRET","")
if len(password)<24 or len(webhook)<32:
    raise RuntimeError("Set strong ADMIN_PASSWORD and WEBHOOK_SECRET")
app.secret_key = hmac.digest(password.encode(), b"telluride-session-v1", "sha256")
app.config.update(SESSION_COOKIE_HTTPONLY=True,SESSION_COOKIE_SAMESITE="Strict",
                  SESSION_COOKIE_SECURE=bool(os.getenv("VERCEL")),MAX_CONTENT_LENGTH=32768,PERMANENT_SESSION_LIFETIME=timedelta(hours=4))
@app.after_request
def headers(response):
    response.headers.update({"Cache-Control":"no-store","X-Content-Type-Options":"nosniff",
      "X-Frame-Options":"DENY","Content-Security-Policy":"default-src 'none'; img-src data:; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"})
    return response
@app.route("/",methods=["GET"])
def index():
    if not session.get("ok"):
        return render_template_string(PAGE,login=True)
    history=get("history",[])
    pages=max(1,(len(history)+4)//5)
    page=max(1,min(pages,request.args.get("page",1,type=int) or 1))
    return render_template_string(PAGE, login=False, mode=MODE, enabled=auto_enabled(),
        approved=os.getenv("LIVE_LOCK_APPROVED")=="yes", state=demo_state() if MODE=="demo" else get("status",{}),
        history=history[(page-1)*5:page*5], page=page, pages=pages, csrf=session["csrf"], telemetry=get("telemetry",{}), auto_approved=os.getenv("AUTO_LOCK_APPROVED")=="yes")
@app.post("/login")
def login():
    if get("login_block",False): abort(429)
    if not hmac.compare_digest(request.form.get("password",""),password):
        put("login_block",True,"EX",5)
        abort(403)
    session.clear()
    session.update(ok=True,csrf=secrets.token_hex(32))
    session.permanent=True
    return redirect("/")
def public_endpoint():
    base = os.getenv("PUBLIC_BASE_URL") or ("https://" + os.getenv("VERCEL_PROJECT_PRODUCTION_URL",""))
    parsed = urlsplit(base)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.path not in ("","/") or parsed.query or parsed.fragment:
        abort(400, "Set PUBLIC_BASE_URL to your own HTTPS deployment URL")
    return base.rstrip("/") + "/webhook/email"

@app.post("/action")
def action():
    if not session.get("ok") or not hmac.compare_digest(request.form.get("csrf",""),session.get("csrf","!")):
        abort(403)
    act=request.form.get("action")
    if act=="pause": put("enabled",False)
    elif act in ("enable","enable_once"):
        if request.form.get("confirm")!="yes" or (MODE=="live" and (os.getenv("LIVE_LOCK_APPROVED")!="yes" or os.getenv("AUTO_LOCK_APPROVED")!="yes")):
            abort(403)
        put("enabled_at",time.time())
        put("enabled_until",time.time()+900 if act=="enable_once" else 0)
        put("enabled",True)
    elif act=="mail_setup":
        return render_template_string("""<h1>Private email setup</h1><p>Copy these values into Google Apps Script properties. Do not share the secret.</p><p>ENDPOINT: {{endpoint}}</p><p>WEBHOOK_SECRET: <textarea readonly rows="3" cols="40">{{secret}}</textarea></p><p><a href="/">Return to dashboard</a></p>""",endpoint=public_endpoint(),secret=webhook)
    elif act=="enroll":
        if MODE!="live" or os.getenv("LIVE_LOCK_APPROVED")=="yes": abort(403)
        code=secrets.token_urlsafe(12)
        put("enrollment_code",hashlib.sha256(code.encode()).hexdigest(),"EX",600)
        return render_template_string("<h1>Private enrollment code</h1><p>{{code}}</p><p>Expires in 10 minutes. Enter in your Codespace only.</p><a href='/'>Return</a>",code=code)
    elif act in ("lock","supervised_lock"):
        if request.form.get("confirm")!="yes": abort(403)
        if act=="supervised_lock" and request.form.get("supervised_confirm")!="yes": abort(403)
        run_lock(supervised=act=="supervised_lock")
    elif act in ("refresh","force_status"):
        if MODE=="live":
            try:
                vm,vid=manager()
                started=time.time()
                state=snapshot(vm,vid,force=act=="force_status")
                if act=="refresh":
                    put("telemetry", dashboard_telemetry(vm.get_vehicle(vid),state.get("timestamp")))
                if act=="force_status":
                    decision=safe(state,started-5)
                    state["safety_result"]=decision or "Eligible under automatic status checks (no lock sent)"
                    audit("Read-only safety check: "+state["safety_result"])
                put("status",state)
            except Exception:
                put("status",{"error":"Read failed; re-enroll if needed"})
    elif act=="reset" and MODE=="demo":
        put("demo_locked",False)
        delete("cooldown")
    elif act=="disconnect":
        if request.form.get("confirm")!="yes": abort(403)
        put("enabled",False)
        for key in ("auth","status","telemetry","enrollment_code"): delete(key)
        delete(connect_key())
        session.clear()
    elif act=="logout":
        session.clear()
    else: abort(400)
    return redirect("/")
@app.post("/enroll")
def enroll():
    if MODE!="live" or os.getenv("LIVE_LOCK_APPROVED")=="yes": abort(403)
    data=request.get_json(silent=True)
    code=(data.get("code","") if isinstance(data,dict) else "") or request.headers.get("Authorization","").removeprefix("Bearer ")
    if not isinstance(code,str): abort(400)
    code=code.strip()
    digest=hashlib.sha256(code.encode()).hexdigest()
    if not hmac.compare_digest(digest,get("enrollment_code","")): abort(403)
    if not isinstance(data,dict) or not isinstance(data.get("token"),dict) or not isinstance(data.get("vehicle_id"),str): abort(400)
    if not claim("enrollment:"+digest,600): abort(403)
    delete("enrollment_code")
    import json
    cipher=Fernet(os.environ["TOKEN_KEY"].encode())
    put("enabled",False)
    put("auth",cipher.encrypt(json.dumps({"token":data["token"],"vehicle_id":data["vehicle_id"]}).encode()).decode())
    return jsonify(result="Encrypted session saved")

CONNECT_PAGE = """<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Connect Kia</title><style>body{font:17px system-ui;background:#101820;color:white;margin:24px}main{max-width:520px;margin:auto}label{display:block;margin:15px 0}input,select,button{font:inherit;padding:12px;max-width:90%;border-radius:8px}a{color:#b8e2d2}button{background:#b8e2d2} .pager{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-top:14px}.pager a,.pager span.nav-disabled{border:1px solid #34434b;border-radius:9px;padding:10px 12px;text-decoration:none;font-size:13px}.pager .nav-disabled{opacity:.35}.pager small{letter-spacing:0;text-transform:none}</style><main><h1>Connect your Kia</h1><p>Read-only setup. Remote locking is disabled.</p>
{% if error %}<p>{{error}}</p>{% endif %}
<form method="post"><input type="hidden" name="csrf" value="{{csrf}}">
{% if stage=="login" %}<label>Kia email<br><input type="email" name="email" required autocomplete="username"></label><label>Kia password<br><input type="password" name="password" required autocomplete="current-password"></label><label>Kia PIN (optional)<br><input type="password" name="pin" autocomplete="off"></label><button name="step" value="login">Connect</button>
{% elif stage=="method" %}<label>Verification method<br><select name="method">{% for value,label in options %}<option value="{{value}}">{{label}}</option>{% endfor %}</select></label><button name="step" value="send">Send verification code</button>
{% elif stage=="verify" %}<label>Kia verification code<br><input name="otp" autocomplete="one-time-code" inputmode="numeric" required></label><button name="step" value="verify">Verify</button>
{% elif stage=="vehicle" %}<label>Choose Telluride<br><select name="vehicle">{% for v in vehicles %}<option value="{{v.id}}">{{v.name}} · {{v.model}}</option>{% endfor %}</select></label><button name="step" value="save">Save encrypted session</button>{% endif %}</form><p><a href="/">Back to dashboard</a></p></main>"""
def connect_view(stage="login",error=None,**kwargs):
    return render_template_string(CONNECT_PAGE,stage=stage,error=error,csrf=session["csrf"],**kwargs)
def connect_cipher():
    return Fernet(os.environ["TOKEN_KEY"].encode())
def connect_key():
    return "connect:"+hashlib.sha256(session["csrf"].encode()).hexdigest()
def connect_save(data):
    put(connect_key(),connect_cipher().encrypt(json.dumps(data).encode()).decode(),"EX",600)
def connect_load():
    return json.loads(connect_cipher().decrypt(get(connect_key(),"").encode(),ttl=600))
def connect_manager(data):
    from hyundai_kia_connect_api import VehicleManager
    vm=VehicleManager(region=3,brand=1,username=data["username"],password=data["password"],pin=data["pin"])
    if data.get("device_id"): vm.api.device_id=data["device_id"]
    if data.get("otp"): vm.otp_request=SimpleNamespace(**data["otp"])
    return vm
def connect_vehicles(vm):
    vehicles=[{"id":v.id,"name":v.name,"model":v.model} for v in vm.vehicles.values() if "telluride" in str(v.model).lower()]
    if not vehicles: return connect_view(error="No Telluride was found.")
    token={name:getattr(vm.token,name,None) for name in ("username","password","access_token","refresh_token","device_id","pin")}
    token["valid_until"]=vm.token.valid_until.isoformat()
    connect_save({"stage":"vehicle","token":token,"vehicles":vehicles})
    return connect_view("vehicle",vehicles=vehicles)
@app.route("/connect",methods=["GET","POST"])
def connect():
    if not session.get("ok"): return redirect("/")
    if MODE!="live" or os.getenv("LIVE_LOCK_APPROVED")=="yes": abort(403)
    if request.method=="GET":
        delete(connect_key())
        return connect_view()
    if not hmac.compare_digest(request.form.get("csrf",""),session.get("csrf","!")): abort(403)
    step=request.form.get("step")
    try:
        from hyundai_kia_connect_api.const import OTP_NOTIFY_TYPE
        if step=="login":
            if not claim("connect-login-rate",15): return connect_view(error="Please wait 15 seconds before trying again.")
            data={"username":request.form["email"],"password":request.form["password"],"pin":request.form.get("pin","")}
            vm=connect_manager(data)
            if vm.login() is True: return connect_vehicles(vm)
            otp=vm.otp_request
            if otp is None: return connect_view(error="Kia did not return a verification challenge.")
            data.update(stage="method",device_id=vm.api.device_id,otp={"otp_key":otp.otp_key,"request_id":otp.request_id},options=[(x.name,x.name) for x in OTP_NOTIFY_TYPE if ("email" in x.name.lower() and otp.has_email) or ("sms" in x.name.lower() and otp.has_sms)])
            connect_save(data)
            return connect_view("method",options=data["options"])
        data=connect_load()
        if not claim("connect-step:"+hashlib.sha256((connect_key()+str(data.get("stage"))).encode()).hexdigest(),5): abort(429)
        if step=="send" and data["stage"]=="method":
            method=request.form.get("method")
            if method not in [x[0] for x in data["options"]]: abort(400)
            vm=connect_manager(data)
            vm.send_otp(OTP_NOTIFY_TYPE[method])
            data["stage"]="verify"
            connect_save(data)
            return connect_view("verify")
        if step=="verify" and data["stage"]=="verify":
            delete(connect_key())
            vm=connect_manager(data)
            vm.verify_otp_and_complete_login(request.form["otp"].strip())
            return connect_vehicles(vm)
        if step=="save" and data["stage"]=="vehicle":
            vid=request.form.get("vehicle")
            if vid not in [v["id"] for v in data["vehicles"]]: abort(400)
            from hyundai_kia_connect_api.Token import Token
            token=data["token"]
            token["valid_until"]=datetime.fromisoformat(token["valid_until"])
            put("enabled",False)
            save_token(Token(**token),vid)
            delete(connect_key())
            return redirect("/")
        return connect_view(error="Enrollment expired. Please start again.")
    except Exception as exc:
        logging.warning("Kia enrollment failed: %s",type(exc).__name__)
        delete(connect_key())
        return connect_view(error="Enrollment could not complete ("+type(exc).__name__+"). No vehicle command was sent.")

@app.post("/webhook/email")
def email():
    if not hmac.compare_digest(request.headers.get("Authorization",""),"Bearer "+webhook):
        abort(403)
    item=request.get_json(silent=True)
    if not isinstance(item,dict) or item.get("type")!="kia_unlocked":
        abort(400)
    mid=item.get("id")
    stamp=item.get("received_at")
    if not isinstance(mid,str) or not 1<=len(mid)<=256 or type(stamp) not in (int,float) or not math.isfinite(stamp):
        abort(400)
    if item.get("dry_run") is not False or os.getenv("AUTO_LOCK_APPROVED")!="yes" or not auto_enabled():
        return jsonify(result=dry_email(mid,stamp),trash=False)
    result=event(mid,stamp)
    return jsonify(result=result,trash=result=="Lock verified by newer vehicle status")
def dashboard_telemetry(v, stamp):
    result={"timestamp":stamp}
    for key, attr, unit in (("range","fuel_driving_range","fuel_driving_range_unit"),("odometer","odometer","odometer_unit"),("service","next_service_distance","next_service_distance_unit")):
        value=getattr(v,attr,None)
        label=getattr(v,unit,None) or getattr(v,"_"+unit,None)
        if type(value) in (int,float) and math.isfinite(value) and value>=0 and label in ("mi","km"):
            result[key]=f"{value:,.0f} {label}"
    for key,attr in (("fuel","fuel_level"),("battery","car_battery_percentage")):
        value=getattr(v,attr,None)
        if type(value) in (int,float) and math.isfinite(value) and 0<=value<=100:
            result[key]=round(value)
    for key,attr in (("tires","tire_pressure_all_warning_is_on"),("washer","washer_fluid_warning_is_on"),("brake","brake_fluid_warning_is_on"),("key","smart_key_battery_warning_is_on")):
        value=getattr(v,attr,None)
        if type(value) is bool: result[key]=value
    return result

PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Telluride // Command Center</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#090d12;color:#eef2f5;font:15px system-ui,sans-serif}main{max-width:1120px;margin:auto;padding:24px}header{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:24px}.brand{font-weight:900;letter-spacing:.19em;font-size:17px}.muted,small{color:#9baab8}small,.eyebrow{font-size:11px;text-transform:uppercase;letter-spacing:.16em;font-weight:750}.badge{display:inline-block;border:1px solid #34434b;border-radius:99px;padding:6px 11px;font-size:11px;font-weight:800;letter-spacing:.07em}.good{color:#69e6b4}.warn{color:#ffc175}.hero{position:relative;overflow:hidden;background:radial-gradient(ellipse at 75% 45%,#35434a 0,#172128 46%,#111820 75%);border:1px solid #35424b;border-radius:24px;padding:30px;min-height:300px;display:grid;grid-template-columns:1fr 1.3fr;align-items:center;gap:8px}.hero h1{font-size:clamp(40px,6vw,76px);letter-spacing:-.06em;line-height:.95;margin:15px 0}.hero .vehicle-render{width:100%;height:auto;display:block;border-radius:16px;mix-blend-mode:lighten}.hero p{margin:12px 0}.grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:16px 0}.tile,section{border:1px solid #26333d;background:#121a22;border-radius:17px;padding:18px}.tile strong{display:block;font-size:clamp(21px,3.5vw,30px);margin:10px 0 4px;letter-spacing:-.04em}.bar{height:5px;background:#2c3943;border-radius:8px;overflow:hidden;margin-top:12px}.bar i{display:block;height:100%;background:#69e6b4}.colgrid{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin:16px 0}section{margin:0 0 16px} .colgrid section{margin:0}h2{font-size:20px;letter-spacing:-.03em;margin:0 0 14px}p{line-height:1.5}.line{display:flex;justify-content:space-between;gap:12px;padding:10px 0;border-bottom:1px solid #26333d}.line:last-child{border:0}.buttons{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}button,input{font:inherit}button{border:1px solid #42515b;border-radius:10px;padding:11px 14px;background:#202d36;color:#f0f4f5;font-weight:700;cursor:pointer}button.primary{background:#69e6b4;color:#10241b;border-color:#69e6b4}button:disabled{opacity:.45;cursor:not-allowed}label{display:block;color:#c3ced7;line-height:1.5;margin:12px 0;font-size:13px}input[type=checkbox]{accent-color:#69e6b4;width:16px;height:16px;vertical-align:middle}input[type=password]{display:block;width:100%;padding:13px;background:#090d12;color:white;border:1px solid #41515c;border-radius:10px}a{color:#69e6b4}details{margin-top:15px}summary{cursor:pointer;color:#aebec8;font-weight:650}hr{border:0;border-top:1px solid #293640}.activity{list-style:none;padding:0;margin:0}.activity li{position:relative;padding:12px 0 12px 22px;border-left:1px solid #34434b;margin-left:5px;overflow-wrap:anywhere}.activity li:before{content:"";position:absolute;left:-5px;top:18px;width:9px;height:9px;background:#69e6b4;border-radius:50%}.activity small{display:block;margin-top:5px;letter-spacing:.04em;text-transform:none}.login{max-width:440px;margin:24px auto}.foot{display:flex;align-items:center;justify-content:space-between;gap:12px;color:#9baab8;font-size:12px}.notice{border-left:3px solid #ffc175;padding:8px 12px;background:#27241e;color:#f4d9b4;border-radius:6px} @media(max-width:680px){main{padding:14px}.hero{grid-template-columns:1fr;padding:22px;gap:0}.hero .vehicle-render{max-height:260px;object-fit:contain}.grid{grid-template-columns:repeat(2,minmax(0,1fr))}.colgrid{grid-template-columns:1fr}.tile,section{padding:15px}header{margin-bottom:16px}}
</style><main><header><div class="brand">TELLURIDE<span class="good"> // </span>CONTROL</div><span class="badge">{{'PRIVATE ACCESS' if login else ('LIVE VEHICLE' if mode=='live' else 'SIMULATION')}}</span></header>
<div class="hero"><div><small>2027 / KIA / COMMAND CENTER</small><h1>Telluride.</h1><p class="muted">Your vehicle. Your control.</p>{% if not login %}<span class="badge {{'good' if state.get('locked') is sameas true else 'warn'}}">{{'LAST REPORTED · LOCKED' if state.get('locked') is sameas true else ('LAST REPORTED · UNLOCKED' if state.get('locked') is sameas false else 'STATUS UNKNOWN')}}</span>{% endif %}</div>
</div>
{% if login %}<section class="login"><h2>Welcome back</h2><form action="/login" method="post"><label for="pw">Dashboard password</label><input id="pw" type="password" name="password" required autocomplete="current-password"><div class="buttons"><button class="primary">Sign in</button></div></form></section>
{% else %}
<div class="grid">{% for key,label in [('fuel','Fuel level'),('range','Estimated range'),('odometer','Odometer'),('battery','12V battery')] %}<div class="tile"><small>{{label}}</small><strong>{{telemetry.get(key,'—')}}{% if key in ['fuel','battery'] and key in telemetry %}%{% endif %}</strong>{% if key in ['fuel','battery'] and key in telemetry %}<div class="bar"><i style="width:{{telemetry[key]}}%"></i></div>{% else %}<small>{{'Reported by Kia' if key in telemetry else 'Not reported'}}</small>{% endif %}</div>{% endfor %}</div>
<p class="muted"><small>Telemetry report: {{telemetry.get('timestamp') or 'Read cached status to load available metrics'}} · May differ from lock status report.</small></p>
<div class="colgrid"><section><h2>Vehicle security</h2><div class="line"><span>Door locks</span><b class="{{'good' if state.get('locked') is sameas true else 'warn'}}">{{'Locked' if state.get('locked') is sameas true else ('Unlocked' if state.get('locked') is sameas false else 'Unknown')}}</b></div><div class="line"><span>Engine</span><b>{{'Running' if state.get('engine') is sameas true else ('Off' if state.get('engine') is sameas false else 'Unknown')}}</b></div>{% for name,value in state.get('openings',{}).items() %}<div class="line"><span>{{name.replace('_is_open','').replace('_',' ')|title}}</span><b class="{{'warn' if value is not sameas false else 'good'}}">{{'Open' if value is sameas true else ('Closed' if value is sameas false else 'Unknown')}}</b></div>{% endfor %}<p class="muted">Last reported: {{state.get('timestamp') or 'Not checked'}} (UTC)</p>{% if state.get('error') %}<p class="notice">{{state.error}}</p>{% endif %}{% if state.get('safety_result') %}<p class="notice">{{state.safety_result}} · No lock command sent.</p>{% endif %}<form action="/action" method="post"><input type="hidden" name="csrf" value="{{csrf}}"><div class="buttons"><button name="action" value="refresh">Read cached status</button>{% if mode=='live' %}<button class="primary" name="action" value="force_status">Check fresh status (no lock)</button>{% endif %}{% if mode=='demo' %}<button name="action" value="reset">Reset simulated car</button>{% endif %}</div>{% if mode=='live' and not approved %}<p><a href="/connect">Connect Kia account</a> <button name="action" value="enroll">Create enrollment code</button></p>{% endif %}</form></section>
<section><h2>AutoLock controls</h2><span class="badge {{'good' if enabled and (auto_approved or mode=='demo') else 'warn'}}">AUTOLOCK {{'ON' if enabled and (auto_approved or mode=='demo') else 'OFF'}}</span><p class="muted">{{'Simulated vehicle only' if mode=='demo' else ('Manual live commands approved' if approved else 'Live commands blocked')}} · {{'Automatic commands approved' if auto_approved else 'Email dry-run'}}</p><form action="/action" method="post"><input type="hidden" name="csrf" value="{{csrf}}"><label><input type="checkbox" name="confirm" value="yes"> I confirm the vehicle is parked, engine off, empty of people and pets, all openings closed, and all keys outside. I understand the system cannot detect occupants or keys. All live locks require a fresh vehicle report.</label><div class="buttons"><button class="primary" name="action" value="lock" {% if mode=='live' and not approved %}disabled{% endif %}>Lock now</button><button name="action" value="enable" {% if mode=='live' and (not approved or not auto_approved) %}disabled{% endif %}>Enable auto-lock</button><button name="action" value="enable_once" {% if mode=='live' and (not approved or not auto_approved) %}disabled{% endif %}>One email test (15 min)</button><button name="action" value="pause">Pause</button><button name="action" value="disconnect">Disconnect Kia</button></div>{% if mode=='live' and approved %}<details><summary>Supervised test</summary><label><input type="checkbox" name="supervised_confirm" value="yes"> I am beside the vehicle, have visually confirmed it is unlocked, engine off, empty, all openings closed and keys outside. I will verify the lock physically.</label><button name="action" value="supervised_lock">Supervised lock test</button></details>{% endif %}</form><hr><h2>Health &amp; maintenance</h2>{% for key,label in [('tires','Tire pressure warning'),('washer','Washer fluid warning'),('brake','Brake fluid warning'),('key','Key battery warning')] %}<div class="line"><span>{{label}}</span><b class="{{'warn' if telemetry.get(key) is sameas true else ''}}">{{'Warning' if telemetry.get(key) is sameas true else ('No warning' if telemetry.get(key) is sameas false else 'Not reported')}}</b></div>{% endfor %}<div class="line"><span>Service odometer target</span><b>{{telemetry.get('service','Not reported')}}</b></div></section></div>
<div class="colgrid"><section><h2>Email automation</h2><span class="badge">{{'LIVE ENABLED' if enabled and auto_approved else 'DRY RUN'}}</span><p class="muted">Kia alert → email webhook → safety checks → eligible lock command only when approved.</p><form action="/action" method="post"><input type="hidden" name="csrf" value="{{csrf}}"><button name="action" value="mail_setup">Private email setup</button></form></section><section id="activity"><h2>Activity timeline</h2><ul class="activity">{% for entry in history %}<li>{{entry.result}}<small>{{entry.time}}</small></li>{% else %}<li>No events yet</li>{% endfor %}</ul>{% if pages>1 %}<nav class="pager" aria-label="Activity pages">{% if page>1 %}<a href="/?page={{page-1}}#activity">‹ Newer</a>{% else %}<span class="nav-disabled">‹ Newer</span>{% endif %}<small>Page {{page}} of {{pages}}</small>{% if page<pages %}<a href="/?page={{page+1}}#activity">Older ›</a>{% else %}<span class="nav-disabled">Older ›</span>{% endif %}</nav>{% endif %}</section></div><div class="foot"><span>PRIVATE CONTROL / KIA CONNECT · Unofficial integration</span><form action="/action" method="post"><input type="hidden" name="csrf" value="{{csrf}}"><button name="action" value="logout">Sign out</button></form></div>{% endif %}</main></html>"""
if __name__=="__main__":
    app.run(host="127.0.0.1",port=8000,debug=False)
