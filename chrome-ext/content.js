// Installed only on the active tab after the user enables the guard.
(() => {
  if(globalThis.scamLensGuardInstalled)return;
  globalThis.scamLensGuardInstalled=true;
  let on=false,permit=null,generation=0;
  chrome.runtime.onMessage.addListener((msg,_sender,reply)=>{
    if(msg.type==="guard-toggle"){on=!on;permit=null;generation++;}
    if(msg.type==="guard-status"||msg.type==="guard-toggle")reply({on});
  });
  function intercept(e){
    if(!on||!e.isTrusted)return;
    const submitting = e.type === "submit";
    const target = submitting ? e.target : e.target.closest?.("a,button,[role=button],input[type=submit]");
    if (!target) return;
    if (!submitting && target.form && target.type === "submit") return;
    const action = submitting ? e.submitter : target;
    const label = (action?.innerText || action?.getAttribute("aria-label") || "").trim().slice(0, 240);
    const sensitiveForm = submitting && [...target.querySelectorAll("input")].some(input =>
      input.type === "password" || /one-time-code|cc-number|cc-csc/.test(input.autocomplete));
    if (!sensitiveForm && !/chuyển tiền|thanh toán|đặt cọc|transfer|pay now|gửi mã/i.test(label)) return;
    if(permit?.target===target && permit.type===e.type && Date.now()<permit.until){permit=null;return;}
    e.preventDefault();e.stopImmediatePropagation();
    const epoch=++generation;
    const text=(label || "Gửi biểu mẫu có trường bảo mật").replace(/https?:\/\/\S+|\S+@\S+|\d(?:[ .-]?\d){3,}/gi,"[ẩn]");
    if(!window.confirm("Tạm dừng thao tác. Gửi riêng nhãn sau để kiểm tra?\n"+text))return;
    const timer=setTimeout(()=>finish("Hết thời gian xác minh."),4000);
    function finish(result){
      if(epoch!==generation || !on)return;
      generation++; clearTimeout(timer);
      if(window.confirm(result+"\nCho phép bạn tự thực hiện lại thao tác này một lần trong 10 giây?")){
        permit={target,type:e.type,until:Date.now()+10000};
      }
    }
    chrome.runtime.sendMessage({type:"guard-assess",text}).then(finish,()=>finish("Chưa thể xác minh."));
  }
  for(const type of ["click","submit"])window.addEventListener(type,intercept,true);
})();
