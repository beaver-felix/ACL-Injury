/* Shared by the web demo, MV3 popup and (adapter only) service worker. */
const LOCAL_BACKEND = "http://127.0.0.1:8081";
const RISK_LABELS = {
  safe: "Thấp · vẫn cần xác minh",
  unknown: "Chưa đủ bằng chứng",
  malicious: "Cao",
  suspicious: "Trung bình",
};
const VERIFICATION_ADVICE = "Hãy xác minh qua ứng dụng hoặc số liên hệ chính thức trước khi chia sẻ mã hoặc chuyển tiền.";

function minimize(text) {
  return text.normalize("NFC").replace(/https?:\/\/\S+|[\w.+-]+@[\w.-]+\.[a-z]+|\+?\d(?:[ .-]?\d){3,}/gi, "[ẩn]").trim();
}

async function requestAssessment(base, text, blob, pageHost = "", surface = "chat") {
  const form = new FormData();
  if (blob) form.append("image", blob, "review.jpg");
  const blocks = (text.match(/[\s\S]{1,300}/gu) || []).map(chunk => ({text:chunk, bbox:[0,0,1,1]}));
  form.append("metadata", JSON.stringify({session_id:crypto.randomUUID(),tab_id:"review",frame_seq:1,
    timestamp_ms:Date.now(),surface_type:surface,locale:"vi",...(pageHost?{page_host:pageHost}:{}),dom_blocks:blocks}));
  const res = await fetch(base + "/v1/analyze", {method:"POST",body:form,signal:AbortSignal.timeout(18000),cache:"no-store"});
  if (!res.ok) throw new Error("Chưa thể phân tích (HTTP " + res.status + "). Vui lòng thử lại.");
  const r = await res.json();
  const validDirective = item => item && typeof item.human_explanation === "string" &&
    (item.ocr_text_anchor === undefined || typeof item.ocr_text_anchor === "string");
  if (!r || !Object.hasOwn(RISK_LABELS, r.verdict) || !["fixture", "model"].includes(r.mode) ||
      !Array.isArray(r.directives) || !r.directives.every(validDirective)) {
    throw new Error("Phản hồi không hợp lệ.");
  }
  return r;
}

function modelLabel(mode) {
  return mode === "fixture" ? "Mô phỏng kiểm thử" : "";
}

function formatAssessment(result) {
  const evidence = result.directives.map(item => [item.ocr_text_anchor, item.human_explanation].filter(Boolean).join(" — "));
  return [modelLabel(result.mode), "Mức rủi ro: " + RISK_LABELS[result.verdict], ...evidence, VERIFICATION_ADVICE].filter(Boolean).join("\n");
}

async function assess(base, text, blob, pageHost = "", surface = "chat") {
  return formatAssessment(await requestAssessment(base, text, blob, pageHost, surface));
}

async function setup() {
  const el = id => document.getElementById(id);
  const extension = location.protocol === "chrome-extension:";
  el("extension-download").hidden = extension;
  const status = (message, tone = "") => {
    el("status").dataset.tone = tone;
    el("status").textContent = message;
  };
  if (extension) {
    document.documentElement.dataset.surface = "extension";
    document.querySelector("main").classList.add("scan-popup");
    el("verification-advice").textContent = VERIFICATION_ADVICE;
    el("result-title").setAttribute("aria-describedby", "result-mode");
    el("result-reset").onclick = () => returnToForm(true);
    el("result-edit").onclick = () => returnToForm(false);
  }

  function showResult(result) {
    const title = {
      malicious: "Rủi ro cao",
      suspicious: "Rủi ro trung bình",
      safe: "Rủi ro thấp",
      unknown: RISK_LABELS.unknown,
    };
    const evidence = result.directives.map(item => {
      const row = document.createElement("li");
      if (item.ocr_text_anchor) {
        const anchor = document.createElement("strong");
        anchor.className = "evidence-anchor";
        anchor.textContent = item.ocr_text_anchor;
        row.append(anchor);
      }
      const explanation = document.createElement("p");
      explanation.textContent = item.human_explanation;
      row.append(explanation);
      return row;
    });
    el("evidence-list").replaceChildren(...evidence);
    el("result-evidence").hidden = evidence.length === 0;
    const needsMoreEvidence = result.verdict === "unknown";
    el("result-detail").textContent = needsMoreEvidence ? "Bạn có thể thử thêm nội dung liên quan hoặc chọn ảnh rõ hơn." : "";
    el("result-detail").hidden = !needsMoreEvidence;
    el("result-edit").textContent = needsMoreEvidence ? "Bổ sung nội dung" : "Sửa nội dung";
    el("result-controls").prepend(el(needsMoreEvidence ? "result-edit" : "result-reset"));
    el("result-mode").textContent = modelLabel(result.mode);
    el("result-mode").hidden = result.mode !== "fixture";
    el("result-title").textContent = title[result.verdict];
    el("result").dataset.verdict = result.verdict;
    status("");
    el("scan-title").hidden = el("scan").hidden = true;
    el("result").hidden = false;
    el("result-title").focus();
  }

  function returnToForm(reset) {
    el("result").hidden = true;
    el("evidence-list").replaceChildren();
    el("scan-title").hidden = el("scan").hidden = false;
    if (reset) el("scan").reset();
    el("consent").checked = false;
    el("message").focus();
  }

  let bitmap, capturedHost = "", revision = 0;
  const bounds = [["left","Trái",0],["top","Trên",0],["right","Phải",100],["bottom","Dưới",100]];
  for (const [id, name,initial] of bounds) {
    const label=document.createElement("label"), input=document.createElement("input");
    label.textContent=name; input.type="range"; input.id=id; input.min=0; input.max=100; input.value=initial;
    label.append(input); el("crop").append(label); input.oninput=draw;
  }
  function draw() {
    el("consent").checked=false;
    if (!bitmap) return;
    const [l,t,r,b]=bounds.map(([id])=>Number(el(id).value)/100);
    const w=(r-l)*bitmap.width,h=(b-t)*bitmap.height,canvas=el("preview");
    if(w<64||h<64){ canvas.width=0;canvas.height=0;status("Chọn vùng ít nhất 64 × 64 pixel.", "error");return; }
    const scale=Math.min(1,1600/w,1200/h);
    canvas.width=Math.round(w*scale);canvas.height=Math.round(h*scale);
    canvas.getContext("2d").drawImage(bitmap,l*bitmap.width,t*bitmap.height,w,h,0,0,canvas.width,canvas.height);
    status("");
  }
  function clearImage(){
    capturedHost="";el("host-context").hidden=true;el("include-host").checked=false;
    revision++; bitmap?.close();bitmap=null;el("file").value="";el("preview").width=0;el("review").hidden=true;el("consent").checked=false;
    for(const [id,,v] of bounds) el(id).value=v;
  }
  async function load(blob){
    const current=++revision;
    const next=await createImageBitmap(blob);
    if(current!==revision){next.close();return false;}
    bitmap?.close();bitmap=next;el("review").hidden=false;draw();
    return true;
  }
  el("file").onchange=async()=>{
    const file=el("file").files[0];clearImage();
    if(!file)return;
    try {if(file.size>8*1024*1024)throw Error();await load(file);}catch{status("Ảnh không đọc được hoặc vượt 8 MiB.", "error");}
  };
  el("remove").onclick=clearImage;
  el("message").oninput=()=>{el("consent").checked=false;};
  el("include-host").onchange=()=>{el("consent").checked=false;};
  el("scan").onreset=()=>{clearImage();status("");};
  el("scan").onsubmit=async e=>{
    e.preventDefault();
    if(!el("consent").checked)return;
    const text=minimize(el("message").value);
    if(!text&&!bitmap){status("Hãy chọn ảnh hoặc dán tin nhắn.", "error");return;}
    if(bitmap && Math.min(el("preview").width,el("preview").height)<64){status("Vùng ảnh quá nhỏ.", "error");return;}
    el("inputs").disabled=true;status("Đang phân tích…");
    try {
      const blob=bitmap?await new Promise(resolve=>el("preview").toBlob(resolve,"image/jpeg",0.83)):null;
      if(bitmap&&!blob)throw Error("Không tạo được ảnh.");
      const result = await requestAssessment(extension?LOCAL_BACKEND:"",text,blob,el("include-host").checked?capturedHost:"",capturedHost?"webpage":"chat");
      if (extension) showResult(result);
      else status(formatAssessment(result));
    }catch(error){
      status(extension ? "Chưa có kết luận. Bạn có thể thử lại sau ít phút."
        : "Chưa có kết luận. "+error.message+" Bạn có thể thử lại.", "error");
    }
    finally{el("inputs").disabled=false;}
  };
  if(extension){
    el("extension").hidden=false;
    el("capture").hidden=false;
    const [tab]=await chrome.tabs.query({active:true,currentWindow:true});
    if(!/^https?:\/\//.test(tab?.url||"")){el("capture").disabled=el("guard").disabled=true;return;}
    el("capture").onclick=async()=>{
      try{
        const image=await chrome.tabs.captureVisibleTab(tab.windowId,{format:"jpeg"});
        const [now]=await chrome.tabs.query({active:true,windowId:tab.windowId});
        if(now?.id!==tab.id || now.url!==tab.url)throw Error();
        clearImage();
        if(!await load(await (await fetch(image)).blob()))return;
        capturedHost=new URL(tab.url).hostname;
        el("host-name").textContent=capturedHost;
        el("host-context").hidden=false;
      }catch{status("Không thể chụp tab hiện tại. Bạn có thể chọn tệp hoặc dán nội dung.");}
    };
    const guard=el("guard");
    function guardState(on){guard.setAttribute("aria-pressed",String(on));guard.textContent=on?"Tắt chặn để xác minh":"Bật chặn để xác minh trên tab";}
    try{guardState((await chrome.tabs.sendMessage(tab.id,{type:"guard-status"})).on);}catch{guardState(false);}
    guard.onclick=async()=>{
      try {
        if (guard.getAttribute("aria-pressed") === "false" && !confirm("Bật bảo vệ trên tab này? ScamLens sẽ hỏi bạn trước khi gửi nhãn thao tác cần xác minh.")) return;
        await chrome.scripting.executeScript({target:{tabId:tab.id},files:["content.js"]});
        guardState((await chrome.tabs.sendMessage(tab.id,{type:"guard-toggle"})).on);
      }catch{status("Tab này không cho phép bật bảo vệ.");}
    };
  }
}
if (typeof document !== "undefined") setup();
