/** Browser capability client. API keys MUST stay on your application's backend. */
export class FacesignSession {
  constructor(baseURL, sessionToken) {
    this.baseURL = new URL(baseURL);
    if(this.baseURL.origin !== location.origin) throw new Error('Facesign 페이지의 동일 출처에서 실행해 주세요.');
    this.token=sessionToken;
  }
  async request(path,body) {
    const r=await fetch(new URL(path,this.baseURL),{method:body===undefined?'GET':'POST',headers:{Authorization:`Bearer ${this.token}`,'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body)});
    const result=await r.json();
    if(!r.ok) throw new Error(result.detail?.message||result.detail||'요청을 확인해 주세요.');
    return result;
  }
  info(){return this.request('/v1/flow');}
  consent(version,glasses=false){return this.request('/v1/flow/consent',{version,accepted:true,glasses});}
  image(image,sequence){return this.request('/v1/authenticate/image',{image,sequence});}
  cancel(){return this.request('/v1/flow/cancel',{});}
  live(onMessage){
    const url=new URL('/v1/authenticate/live',this.baseURL); url.protocol=url.protocol==='https:'?'wss:':'ws:';
    const socket=new WebSocket(url);
    socket.onopen=()=>socket.send(JSON.stringify({token:this.token}));
    socket.onmessage=event=>onMessage(JSON.parse(event.data));
    return socket;
  }
}
