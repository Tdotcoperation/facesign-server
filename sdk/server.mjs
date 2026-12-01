/** Node.js server-only SDK. Do not bundle this module or API key for browsers. */
export class FacesignServer {
  constructor(baseURL,apiKey){
    this.baseURL=new URL(baseURL);
    if(this.baseURL.protocol!=='https:'&&!['127.0.0.1','localhost'].includes(this.baseURL.hostname)) throw new Error('외부 서버에는 HTTPS가 필요합니다.');
    this.apiKey=apiKey;
  }
  async post(path,body){
    const response=await fetch(new URL(path,this.baseURL),{method:'POST',headers:{Authorization:`Bearer ${this.apiKey}`,'Content-Type':'application/json'},body:JSON.stringify(body),signal:AbortSignal.timeout(15000)});
    const result=await response.json();
    if(!response.ok) throw new Error(result.detail?.message||'Facesign 요청에 실패했습니다.');
    return result;
  }
  request(operation,account,options={}){
    if(!['register','reregister','delete','authenticate'].includes(operation)) throw new Error('지원하지 않는 작업입니다.');
    return this.post(`/v1/${operation}/request`,{account,...options});
  }
  managementGrant(account,fid){return this.post('/v1/management-grants',{account,fid});}
  exchange(operation,code){
    if(!['register','reregister','delete','authenticate'].includes(operation)) throw new Error('지원하지 않는 작업입니다.');
    return this.post(`/v1/${operation}/result`,{code});
  }
}
