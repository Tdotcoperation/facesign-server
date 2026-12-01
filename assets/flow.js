'use strict';
const byId = id => document.getElementById(id);
const token = location.hash.slice(1);
history.replaceState(null, '', location.pathname);
const names = {front:'정면',up:'위쪽',up_right:'오른쪽 위',right:'오른쪽',down_right:'오른쪽 아래',down:'아래쪽',down_left:'왼쪽 아래',left:'왼쪽',up_left:'왼쪽 위'};
let info, stream, sequence = 0, busy = false, ended = false, completed = 0, scanRound = 0;
async function api(path, body) {
  const response = await fetch(path, {method:body === undefined?'GET':'POST',headers:{Authorization:`Bearer ${token}`,'Content-Type':'application/json'},body:body === undefined?undefined:JSON.stringify(body),cache:'no-store'});
  const result = await response.json();
  if (!response.ok) throw new Error(result.detail?.message || result.detail || '요청을 처리하지 못했습니다. 다시 시작해 주세요.');
  return result;
}
function status(message, error=false) { byId('status').textContent = message; byId('status').classList.toggle('error',error); }
function stop() { stream?.getTracks().forEach(track=>track.stop()); stream=null; byId('video').srcObject=null; byId('capture').hidden=true; }
function ring(count) {
  const svg = byId('ring');
  // Nine persistent sectors per pass. Never mark a sector from a timer alone.
  for(let i=0;i<72;i++) {
    let line=svg.children[i];
    if(!line) { line=document.createElementNS('http://www.w3.org/2000/svg','line'); svg.append(line); }
    const angle=(i*5-90)*Math.PI/180, done=Math.floor(i/8)<count;
    const radius=done?190:174;
    for (const [key,value] of Object.entries({x1:200+162*Math.cos(angle),y1:200+162*Math.sin(angle),x2:200+radius*Math.cos(angle),y2:200+radius*Math.sin(angle)})) line.setAttribute(key,value);
    line.classList.toggle('done',done);
  }
}
async function cancel() {
  ended=true; stop(); byId('consent').close();
  try { await api('/v1/flow/cancel',{}); } catch {}
  status('요청을 취소했습니다. 기존 등록 데이터는 유지됩니다.');
  for(const id of ['finish','remove-glasses','cancel']) byId(id).hidden=true;
}
async function start() {
  if(!byId('agree').checked) { status('동의 항목을 확인해 주세요.',true); return; }
  byId('accept').disabled=true;
  try {
    const result=await api('/v1/flow/consent',{version:info.policy_version,accepted:true,glasses:byId('glasses').checked});
    info.challenge=result.challenge;
    // Camera access is deliberately after server acknowledgement of consent.
    stream=await navigator.mediaDevices.getUserMedia({video:{width:{ideal:640},height:{ideal:480},facingMode:'user'},audio:false});
    if(ended){stop();return;}
    byId('video').srcObject=stream;
    byId('consent').close(); byId('scan').hidden=false; byId('capture').hidden=false;
    ring(0); status('먼저 정면을 바라보고 촬영해 주세요.');
  } catch(error) { stop(); status(error.message || '카메라 권한을 확인해 주세요.',true); byId('consent').close(); }
}
async function capture() {
  if(busy||ended||!stream) return;
  busy=true; byId('capture').disabled=true;
  try {
    const video=byId('video'), canvas=document.createElement('canvas');
    if(!video.videoWidth) throw new Error('카메라가 준비될 때까지 기다려 주세요.');
    canvas.width=640; canvas.height=Math.round(640*video.videoHeight/video.videoWidth);
    canvas.getContext('2d').drawImage(video,0,0,canvas.width,canvas.height);
    const image=canvas.toDataURL('image/jpeg',0.88).split(',')[1];
    const result=await api('/v1/flow/frame',{image,sequence});
    sequence=result.sequence; completed=result.completed;
    ring(Math.min(completed,9));
    if(result.ready) {
      stop(); byId('finish').hidden=false;
      status(info.operation==='authenticate'?'방향 확인을 마쳤지만 위조 탐지 미검증으로 인증을 허용할 수 없습니다.':'촬영을 마쳤습니다. 저장 내용을 최종 확인해 주세요.');
    } else if(result.remove_glasses && !scanRound) {
      byId('capture').hidden=true; byId('remove-glasses').hidden=false;
      status('안경을 벗고 추가 촬영을 진행해 주세요. 첫 촬영의 9개 방향을 모두 완료했습니다.');
    } else status(`${names[result.next_direction]}을 바라보고 촬영해 주세요. (${completed}개 방향 완료)`);
  } catch(error) { status(error.message,true); }
  finally { busy=false; byId('capture').disabled=false; }
}
async function finish() {
  if(busy||ended) return;
  if(info.operation==='delete'&&!confirm('생체정보와 동의를 철회하고 삭제하시겠습니까? 되돌릴 수 없습니다.')) return;
  busy=true; byId('finish').disabled=true;
  try {
    const result=await api('/v1/flow/complete',{confirmed:true});
    ended=true; stop(); byId('result').hidden=false;
    byId('result').textContent=`일회용 결과 코드 (60초 이내 사용해 주세요)\n${result.code}`;
    status('요청을 완료했습니다. 연결 서비스의 서버에서 결과 코드를 교환해 주세요.');
    byId('finish').hidden=true; byId('cancel').hidden=true;
  } catch(error) { status(error.message,true); }
  finally { busy=false; byId('finish').disabled=false; }
}
byId('accept').onclick=start; byId('capture').onclick=capture; byId('finish').onclick=finish;
byId('cancel').onclick=cancel; byId('decline').onclick=cancel;
byId('consent').addEventListener('cancel',event=>{event.preventDefault();cancel();});
byId('remove-glasses').onclick=()=>{scanRound=1;byId('remove-glasses').hidden=true;byId('capture').hidden=false;ring(9);status('안경 없이 정면부터 다시 촬영해 주세요. 첫 촬영 결과는 유지됩니다.');};
addEventListener('pagehide',stop); document.addEventListener('visibilitychange',()=>{if(document.hidden&&stream){stop();status('카메라가 중단되었습니다. 요청을 취소하고 다시 시작해 주세요.');}});
(async()=>{
  try {
    info=await api('/v1/flow');
    byId('title').textContent={register:'얼굴을 등록해 주세요.',reregister:'얼굴을 다시 등록해 주세요.',delete:'생체정보 삭제를 확인해 주세요.',authenticate:'얼굴을 확인해 주세요.'}[info.operation];
    if(info.operation==='delete') {byId('finish').textContent='본인 확인한 계정의 생체정보를 삭제하기';byId('finish').hidden=false;status('연결 서비스에서 본인 확인한 계정의 삭제 요청입니다. 카메라를 사용하지 않습니다.');return;}
    if(info.consented) throw new Error('진행 중인 페이지를 새로 열 수 없습니다. 새 요청으로 다시 시작해 주세요.');
    const labels={operator:'운영자',contact:'문의 연락처',purpose:'처리 목적',retention:'보유 및 파기 기준',recipients:'제공 및 위탁',withdrawal:'동의 철회 및 삭제 방법'};
    byId('policy-version').textContent=`동의서 v${info.policy_version}`;
    for(const [key,value] of Object.entries(info.policy)){const title=document.createElement('h3'),body=document.createElement('p');title.textContent=labels[key]||key;body.textContent=value;byId('policy').append(title,body);}
    byId('consent').showModal();
  }catch(error){status(error.message,true);}
})();
