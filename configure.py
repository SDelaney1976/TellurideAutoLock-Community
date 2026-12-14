"""Local interactive enrollment; never issues a lock command."""
import os, getpass, logging, json, urllib.request, sys
from core import save_token, MODE, put, Redis, snapshot
from cryptography.fernet import Fernet
import secrets
def main():
    remote = False
    if "--cloud" in sys.argv: raise SystemExit("Use your private dashboard /connect for cloud enrollment.")
    if not remote and MODE != "live":
        raise SystemExit("Set MODE=live in the private .env before enrollment.")
    if not remote: Fernet(os.environ["TOKEN_KEY"].encode())
    from hyundai_kia_connect_api import VehicleManager
    from hyundai_kia_connect_api.const import OTP_NOTIFY_TYPE
    logging.disable(logging.CRITICAL)
    vm = VehicleManager(region=3, brand=1, username=input("Kia account email: "),
                        password=getpass.getpass("Kia password: "), pin=getpass.getpass("Kia PIN (blank if unnecessary): "))
    result = vm.login()
    if result is not True:
        if not vm.otp_request:
            raise RuntimeError("No authentication challenge")
        options = [x for x in OTP_NOTIFY_TYPE if ("email" in x.name.lower() and vm.otp_request.has_email) or ("sms" in x.name.lower() and vm.otp_request.has_sms)]
        if not options:
            raise RuntimeError("No supported OTP destination")
        for i, option in enumerate(options):
            print(i+1,option.name)
        choice = int(input("Choose verification method: "))
        if not 1 <= choice <= len(options):
            raise RuntimeError("Invalid verification method")
        vm.send_otp(options[choice-1])
        vm.verify_otp_and_complete_login(getpass.getpass("Kia verification code: "))
    vehicles = list(vm.vehicles.values())
    for i, v in enumerate(vehicles):
        print(i+1,v.name,v.model)
    idx = int(input("Select your Telluride: "))
    if not 1 <= idx <= len(vehicles):
        raise RuntimeError("Invalid vehicle")
    v = vehicles[idx-1]
    if "telluride" not in str(v.model).lower():
        raise RuntimeError("Selected model not identified as Telluride")
    if input("Save encrypted session for this vehicle? Type YES: ") != "YES":
        return
    put("enabled",False)
    save_token(vm.token,v.id)
    print("Encrypted session saved. Auto-lock remains disabled.")
    print("Read-only status:",snapshot(vm,v.id))
if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("Enrollment stopped:", type(exc).__name__, "(no credentials printed)")
        raise SystemExit(1)
