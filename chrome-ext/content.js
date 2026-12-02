// Installed only on the active tab after the user enables the guard.
(() => {
  if(globalThis.scamLensGuardInstalled)return;
  globalThis.scamLensGuardInstalled=true;
  let on=false,permit=null,generation=0;
  chrome.runtime.onMessage.addListener((msg,_sender,reply)=>{
    if(msg.type==="guard-toggle"){on=!on;permit=null;generation++;}
    if(msg.type==="guard-status"||msg.type==="guard-toggle")reply({on});
  });
  const riskyAction = /chuyển tiền|chuyển khoản|thanh toán|đặt cọc|transfer|pay now|gửi mã|đọc mã OTP|quét mã QR nhận|urgent deposit/i;
  const sensitiveField = /(?:otp|pin|cvv|card.?num|mật khẩu|mã xác nhận|số thẻ)/i;
  function destination(action, form){
    try {
      if (form) {
        const overridden = action?.hasAttribute("formaction");
        const raw = overridden ? action.getAttribute("formaction") : form.getAttribute("action");
        const url = !raw ? location.href : (overridden ? action.formAction : form.action);
        const target = action?.hasAttribute("formtarget") ? action.formTarget : form.target;
        return JSON.stringify([url, target || document.querySelector("base[target]")?.target || "_self"]);
      }
      return JSON.stringify([action?.href || new URL(action?.getAttribute("href") || "", document.baseURI).href,
        action?.target || document.querySelector("base[target]")?.target || "_self"]);
    } catch { return ""; }
  }
  function intercept(e){
    if(!on||!e.isTrusted)return;
    const submitting = e.type === "submit";
    const target = submitting ? e.target : e.target.closest?.("a,button,[role=button],input[type=submit]");
    if (!target) return;
    if (!submitting && target.form && target.type === "submit") return;
    const action = submitting ? e.submitter : target;
    const label = (action?.innerText || action?.getAttribute("aria-label") || "").trim().slice(0, 240);
    const sensitiveForm = submitting && [...target.querySelectorAll("input")].some(input =>
      input.type === "password" || /one-time-code|cc-number|cc-csc/.test(input.autocomplete) ||
      sensitiveField.test(input.name));
    if (!sensitiveForm && !riskyAction.test(label)) return;
    const origin = destination(action, submitting ? target : null);
    if(permit?.target===target && permit.action===action && permit.origin===origin && permit.type===e.type && Date.now()<permit.until){permit=null;return;}
    e.preventDefault();e.stopImmediatePropagation();
    const epoch=++generation;
    const text=(label || "Gửi biểu mẫu có trường bảo mật").replace(/https?:\/\/\S+|\S+@\S+|\d(?:[ .-]?\d){3,}/gi,"[ẩn]");
    if(!window.confirm("Tạm dừng thao tác. Gửi riêng nhãn sau để kiểm tra?\n"+text))return;
    const timer=setTimeout(()=>finish("Hết thời gian xác minh."),4000);
    function finish(result){
      if(epoch!==generation || !on)return;
      generation++; clearTimeout(timer);
      if(window.confirm(result+"\nCho phép bạn tự thực hiện lại thao tác này một lần trong 10 giây?")){
        permit={target,action,origin,type:e.type,until:Date.now()+10000};
      }
    }
    chrome.runtime.sendMessage({type:"guard-assess",text}).then(finish,()=>finish("Chưa thể xác minh."));
  }
  for(const type of ["click","submit"])window.addEventListener(type,intercept,true);
})();
