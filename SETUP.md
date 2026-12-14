# Beginner setup checklist

## 1. Prepare accounts

You need your own US Kia Connect account with a working remote-lock feature, a free personal GitHub account, a Vercel account, a dedicated Upstash Redis database, and a Gmail account. Use a desktop browser for setup. If you have Hotmail/Outlook, see step 5. Verify current plans/quotas; free tiers are not guaranteed indefinitely. Vercel Hobby is for eligible personal/noncommercial projects. No local Kia app is required.

Make a fresh **private** repository using the files in this public community source, not the original author's personal repository. Use your own project name. If the GitHub Use this template button is not available, ask ChatGPT to copy the files to a new private repository or download the source ZIP and upload its contents to your private repository. Do not upload a ZIP archive as the actual app source.

## 2. Deploy a demo

Import your private repository into Vercel using the Flask/Python configuration. Choose Python 3.13. In Project Settings > Environment Variables, enter:
- MODE=demo
- LIVE_LOCK_APPROVED=no
- AUTO_LOCK_APPROVED=no
- ADMIN_PASSWORD: a unique generated password, at least 24 characters.
- WEBHOOK_SECRET: a separate random secret of at least 32 characters.
- TOKEN_KEY: a valid generated Fernet key. Use a private Codespace/secure terminal or trusted local password tooling with Python cryptography installed: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. Never paste output into chat.
- PUBLIC_BASE_URL: your own https://<project>.vercel.app base URL (set after Vercel assigns it; no trailing path).

Generate your password and webhook secret using your password manager. Never use examples as real secrets. Do not share these values in screenshots. Set live configuration only for Production, and isolate preview variables. Vercel requires redeployment after environment changes. Log into your dashboard and test demo actions only.

## 3. Connect Redis

From Vercel Marketplace, install **Upstash for Redis**, create a separate database (free plan where available), and connect it to your own project. The database name may be random. Integration may automatically create KV_REST_API_URL and KV_REST_API_TOKEN; these are supported. Alternatively set UPSTASH_REDIS_REST_URL and UPSTASH_REDIS_REST_TOKEN privately. Redeploy. Verify demo history persists across requests. Never share Redis credentials with anyone.

## 4. Read-only Kia setup

Set MODE=live while keeping LIVE_LOCK_APPROVED=no and AUTO_LOCK_APPROVED=no, then redeploy Production. Open the private dashboard's Connect Kia screen or /connect. Enter your own Kia login and any applicable PIN only directly into your secured dashboard. Follow the provider's 2FA challenge. This uses the unofficial API, not official Kia OAuth; the encrypted session may include username/password/PIN if required by its refresh flow. Do not enter OTPs into ChatGPT. Choose the exact Telluride. If multiple vehicles have indistinguishable notification identities, stay in dry-run.

Use Refresh and the read-only safety check. Test the displayed status and reported timestamp against your real vehicle. No remote command should be enabled. If a forced read is stale or unavailable, investigate rather than bypassing safeguards.

## 5. Email setup

Original reference: sender no-reply@notification.kiausa.com, subject Door Unlocked!, body "One or more doors of your MY TELLURIDE have been left unlocked." Confirm your actual message first. The script matches the exact subject and vehicle name; change VEHICLE_NAME only to your real notification nickname. A From address alone is spoofable.

**Gmail already receives alerts:** no forwarding needed. In Gmail, create a filter by sender + exact subject. Apply the TellurideAutoLock label to new matching mail, not old mail. Mark a genuine message not spam if needed.

**Hotmail/Outlook:** Settings > Mail > Rules. Create a narrow rule for the verified sender and exact subject, Redirect to your Gmail if available. Never forward all mail or 2FA messages. Verify original sender, timestamp and trusted authentication are preserved. If not, use direct Gmail delivery if Kia permits, or stay dry-run. Other email providers need an equivalent verified route.

Create a private project at https://script.google.com and put the contents of gmail.gs into its editor. Open Project Settings > Script Properties; set ENDPOINT to your own dashboard's https://<project>.vercel.app/webhook/email, WEBHOOK_SECRET to the same private Vercel secret, VEHICLE_NAME to the actual alert nickname, LIVE=no and EMAIL_AUTH_REVIEWED=no. Never put these secrets in source. Run checkKiaMail once and review the Google permissions: GmailApp may require broad mailbox access. Only authorize your own trusted private script. Add one time-driven trigger, every minute.

Use Gmail's Show original on a new genuine message: verify provider-authenticated aligned DMARC and the actual sender and original date. The script's conservative header check is not a full guarantee and some valid forwarded messages will remain dry-run. Do not loosen it to make a command work. In particular, ensure the alert means the selected Telluride and that original timestamps are reliable.

## 6. Dry-run test

Park safely, turn engine off, close every opening, remove all people/pets/keys and leave the car unlocked. Wait for a NEW genuine notification. Last owner's Kia alerts took about 4–5 minutes; actual timing can differ. Apps Script adds roughly a minute, subject to delays. Confirm dashboard activity says dry run and either eligible or a clear skip. Confirm no physical lock was issued. Test already-locked, door/hatch ajar, engine running, old/unknown state and duplicates with mocks or safe read-only checks.

## 7. Exactly one supervised email test

Only after read-only and dry-run pass, explicitly approve one live test. Be beside your safely parked, engine-off, empty vehicle, all openings closed and all keys outside. Ensure this is a single enrolled vehicle. In Production set LIVE_LOCK_APPROVED=yes and AUTO_LOCK_APPROVED=yes, redeploy; the dashboard remains disabled. In the script set EMAIL_AUTH_REVIEWED=yes only if original authenticated alert and vehicle identity were verified, and LIVE=yes. In your dashboard check the safety confirmation and select **One email test (15 min)**. Trigger a NEW alert after activation. The test expires after 15 minutes or the first eligible event attempt and disables itself. Check dashboard and physically verify the lock. A pending/accepted command is not confirmation. Never automatically resend an uncertain command. Pause when finished and return script LIVE=no. If any condition is unknown, investigate with no live command.

## 8. Optional ongoing automatic locking

Keep it off if you cannot reliably ensure no occupants, pets or keys are inside; this system cannot reliably detect them or true walk-away. Separate owner consent is necessary. After the one-shot and physical check, review the pause process. With both Production approval switches set yes, script LIVE=yes and verified email authentication, use the dashboard safety checkbox and Enable auto-lock. Old alerts are not eligible. Pause before loading, passengers, service, valet, or other situations where locking is not wanted. Use official Kia app or physical key for independent verification.

To stop: dashboard Pause, turn off script trigger or LIVE=no, and set both approval switches to no with redeployment for durable disable. An in-flight command may already have been dispatched. To disconnect: Pause then Disconnect Kia (confirm box), disable trigger and revoke/delete your own integration resources as desired. History stays until you delete it/Redis. Do not delete or alter the Kia account itself.

## 9. Add AutoLock to your phone (optional)

Once your own dashboard has been deployed, open its production HTTPS dashboard URL (not the GitHub source page, a preview deployment, or the webhook URL). You can do this at any point, including demo mode. An icon opens the same private dashboard; it does not change auto-lock permissions or background automation.

### Android (Google Chrome)

1. Open Chrome on your phone and go to your own AutoLock dashboard.
2. Tap the three-dot menu next to the address bar.
3. Choose **Add to Home screen** or **Install and create shortcut** (the label varies by Chrome version).
4. Choose **Create shortcut**, or **Install** if Chrome offers that option. Name it **Telluride AutoLock** if prompted.
5. Tap **Add** or **Install** and confirm any launcher prompt.
6. Tap the new icon on your home screen to open your dashboard.

[Google's official instructions](https://support.google.com/chrome/answer/15085120?co=GENIE.Platform%3DAndroid&hl=en)

### iPhone (Safari)

1. Open Safari and navigate to your own AutoLock dashboard.
2. Tap the **Share** icon (square with an arrow pointing up); some Safari layouts place it under the page menu.
3. Scroll to **Add to Home Screen**. If missing, use **Edit Actions** to add it.
4. Name the icon **Telluride AutoLock**. Turn on **Open as Web App** if that option is shown.
5. Tap **Add**.
6. Tap your new home-screen icon to open the dashboard.

[Apple's official instructions](https://support.apple.com/guide/iphone/open-as-web-app-iphea86e5236/ios)

The home-screen shortcut is not a native App Store or Google Play app. Some browser versions show the ordinary browser address bar; others open websites in a standalone window. No additional permissions, account sharing or app-store fees are required to add the shortcut. Keep dashboard authentication enabled, use a locked phone, and do not put passwords or webhook secrets in the URL. You may need to sign in separately or again when the session expires. The dashboard requires internet access and the cloud automation works even when the shortcut is closed.

## References
- https://github.com/Hyundai-Kia-Connect/hyundai_kia_connect_api
- https://vercel.com/docs/frameworks/backend/flask
- https://vercel.com/docs/environment-variables
- https://upstash.com/docs/redis/howto/vercelintegration
- https://developers.google.com/apps-script/guides/triggers/installable
- https://developers.google.com/apps-script/guides/services/quotas
- https://support.google.com/mail/answer/6579
- https://support.microsoft.com/en-us/outlook/mail/use-rules-to-automatically-forward-messages
