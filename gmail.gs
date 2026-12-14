// Private Google Apps Script. Set ENDPOINT, WEBHOOK_SECRET, VEHICLE_NAME in Script Properties.
// LIVE=no by default. EMAIL_AUTH_REVIEWED=yes only after verifying a genuine new alert;
// direct Gmail recommended. Forwarded mail that fails authentication is dry-run only.
// No message is automatically deleted.
function checkKiaMail() {
  const p=PropertiesService.getScriptProperties();
  const endpoint=p.getProperty('ENDPOINT')||'';
  const secret=p.getProperty('WEBHOOK_SECRET')||'';
  const vehicle=p.getProperty('VEHICLE_NAME')||'MY TELLURIDE';
  if(!/^https:\/\/[a-z0-9.-]+\.vercel\.app\/webhook\/email$/i.test(endpoint) || secret.length<32)
    throw new Error('Set your own Vercel endpoint and secret in private script properties');
  const label=GmailApp.getUserLabelByName('TellurideAutoLock');
  if(!label) return;
  const guard=LockService.getScriptLock();
  if(!guard.tryLock(1000)) return;
  try {
    for(const thread of label.getThreads(0,20)) {
      for(const msg of thread.getMessages()) {
        if(msg.isInTrash()) continue;
        const from=msg.getFrom().trim().toLowerCase();
        const match=from.match(/<([^<>]+)>$/);
        if((match?match[1]:from)!=='no-reply@notification.kiausa.com') continue;
        if(msg.getSubject().trim()!=='Door Unlocked!') continue;
        if(!msg.getPlainBody().toLowerCase().includes(('One or more doors of your '+vehicle+' have been left unlocked.').toLowerCase())) continue;
        const age=Date.now()-msg.getDate().getTime();
        if(age<0 || age>600000) continue;
        // This is a conservative additional signal, not proof on its own.
        // Do not enable live if the original authentication or vehicle is ambiguous.
        const auth=msg.getHeader('Authentication-Results')||'';
        const aligned=/^mx\.google\.com\s*;/i.test(auth.trim()) &&
          /(?:^|[;\s])dmarc=pass\b[^;]*\bheader\.from=(?:notification\.)?kiausa\.com\b/i.test(auth);
        const live=p.getProperty('LIVE')==='yes' && p.getProperty('EMAIL_AUTH_REVIEWED')==='yes' && aligned;
        // Use original Message-ID when available to dedupe redirects.
        const mid=msg.getHeader('Message-ID')||msg.getId();
        const res=UrlFetchApp.fetch(endpoint,{
          method:'post',contentType:'application/json',headers:{Authorization:'Bearer '+secret},
          payload:JSON.stringify({type:'kia_unlocked',id:mid,received_at:msg.getDate().getTime()/1000,dry_run:!live}),
          muteHttpExceptions:true,followRedirects:false
        });
        if(res.getResponseCode()!==200) continue;
        // No email deletion and no command retry. Server deduplicates the event.
      }
    }
  } finally {guard.releaseLock();}
}
