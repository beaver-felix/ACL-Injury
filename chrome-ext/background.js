importScripts("scan.js");
chrome.runtime.onMessage.addListener((msg,sender,reply)=>{
  if(sender.id!==chrome.runtime.id || !sender.tab || msg?.type!=="guard-assess" || typeof msg.text!=="string")return false;
  assess(LOCAL_BACKEND,minimize(msg.text.slice(0,240)),null).then(reply,()=>reply("Chưa thể xác minh. Hãy kiểm tra qua kênh chính thức."));
  return true;
});
