# Telluride AutoLock — Community Edition

A free, independent, self-hosted convenience project for US Kia Telluride owners. Based on a successful 2027 Telluride personal setup, with community-specific safety changes. This is experimental and unofficial, not affiliated with Kia. It is an email-triggered delayed lock, not proximity-based walk-away locking.

## Start with ChatGPT (no coding experience required)

Copy this into a new ChatGPT conversation:

> I want to install Telluride AutoLock Community Edition from this GitHub repository. Read README.md, AGENTS.md and SETUP.md in the repository, then help me deploy the existing code using my own private GitHub repository, Vercel, Upstash Redis, Gmail and Google Apps Script. I am a beginner. Do as much of the safe setup as your tools allow and guide me one step at a time. Keep live commands and automatic locking disabled by default. Never ask for credentials or codes in chat, and do not send any vehicle command without my explicit approval. Ask me the intake questions first.

Include the link to the repository with that prompt. No need to recreate the application from scratch. See [SETUP.md](SETUP.md) for the full checklist.

## What you get

- Mobile dashboard with vehicle status, reported timestamp, range/fuel/odometer and other available read-only values; unknown values remain unknown.
- Private dashboard login, encrypted Kia enrollment including 2FA, Redis history and five events per page.
- Demo, read-only, email dry-run, supervised one-shot email trial and optional automatic locking.
- Fresh status checks, atomic cooldown and event deduplication. No unlock, remote start or location control.
- No need to leave a computer or phone running. No ChatGPT or AI API calls after deployment.

## Add AutoLock to your phone

Open your own deployed dashboard on your Android phone or iPhone and add its home-screen icon. You do not need to install a separate native app or visit an app store. See [phone setup instructions](SETUP.md#9-add-autolock-to-your-phone-optional) for Android and iPhone.

## Important limitations

Kia Connect is unofficially accessed using the open-source [hyundai_kia_connect_api](https://github.com/Hyundai-Kia-Connect/hyundai_kia_connect_api) pinned at 5.2.1. The personal reference used a US 2027 Telluride. Compatibility may change. Review applicable Kia terms before enrolling. This release's automated tests use fake vehicles; the community changes have not been tested against a real vehicle.

Do not rely on this system to detect people, pets, physical keys, phone keys or whether the car is truly parked. Never assume the car will refuse to lock if a key is inside. Leave automatic locking off if you cannot reliably manage those risks. Pause when loading, servicing, using valet or leaving passengers. Use the official Kia app or a physical key to verify or restore normal access.

## Privacy

Each owner hosts a separate deployment and private Redis database. No data is sent to the community author. The encrypted Kia session may contain credentials and tokens required by the upstream library; it is not official OAuth. Keep all keys and passwords private. Never copy someone else's environment variables or deploy to another owner's infrastructure. No telemetry is collected by this source on behalf of the author.

## Development

Python 3.13; install with `python -m pip install -e .` inside a fresh virtual environment. Use demo mode and fake credentials for testing: `MODE=demo python -m unittest -v test_core`. Review `.env.example`. A private deployment needs real, strong values in its own environment only. See [SETUP.md](SETUP.md).
