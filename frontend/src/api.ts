const API = '/api/v1'
export type Page<T> = { items:T[]; total:number; page:number; page_size:number; pages:number }
export type Customer = {id:number;name:string;contact_name:string;contact_email:string;contact_opt_out:boolean}
export type Invoice = {id:number;invoice_no:string;invoice_date:string;due_date:string;amount_inr:string|number;status:string;chasing_status:string;human_review_required:boolean;customer_id:number;chase_started_at:string|null;current_stage:number;next_action_at:string|null;promised_payment_date:string|null;promised_amount:string|number|null;dispute_reason:string|null;human_review_reason:string|null;customer:Customer}
export type Summary = {total_invoices:number;overdue_invoices:number;active_chases:number;promised_invoices:number;awaiting_confirmation:number;needs_attention:number;human_review_required:number;total_customers:number;replies_pending:number;replies_processed:number;replies_failed:number;simulated_emails:number}
export type InvoiceReference = {id:number;invoice_no:string;invoice_date:string;due_date:string;amount_inr:string|number;status:string;chasing_status:string;human_review_required:boolean}
export type Reply = {id:number;invoice_id:number;reply_text:string;source:string;received_at:string;processing_status:string;intent:string|null;analysis_json:Record<string,unknown>|null;processed_at:string|null;processing_error:string|null;invoice:InvoiceReference}
export type OutboundEmail = {id:number;invoice_id:number;recipient:string;subject:string;body:string;stage_name:string;status:string;provider_message_id:string;created_at:string;invoice:InvoiceReference}
export type AuditLog = {id:number;actor_label:string;event_type:string;entity_type:string|null;entity_id:string|null;before_state:Record<string,unknown>|null;after_state:Record<string,unknown>|null;details:Record<string,unknown>|null;ip_address:string|null;user_agent:string|null;request_id:string|null;created_at:string}
export type WorkerStatus = {pending_replies:number;failed_replies:number;processed_replies:number;active_invoices:number;due_followups:number;human_review_required:number}
export type WorkerResult = {worker:string;result:Record<string,unknown>}
async function request<T>(path:string,init?:RequestInit):Promise<T>{
 const response=await fetch(API+path,{...init,headers:{'Content-Type':'application/json',...init?.headers}})
 if(!response.ok){let message=response.statusText;try{const body=await response.json();message=body.detail??message}catch{};throw new Error(typeof message==='string'?message:JSON.stringify(message))}
 return response.json() as Promise<T>
}
const qs=(params:Record<string,string|number|boolean|undefined>)=>{const p=new URLSearchParams();Object.entries(params).forEach(([k,v])=>{if(v!==undefined&&v!=='')p.set(k,String(v))});return p.toString()}
export const api={
 summary:()=>request<Summary>('/dashboard/summary'),
 workerStatus:()=>request<WorkerStatus>('/workers/status'),
 invoices:(p:Record<string,string|number|boolean|undefined>={})=>request<Page<Invoice>>('/invoices?'+qs({page:1,page_size:50,...p})),
 reviews:(q='')=>request<Page<Invoice>>('/review-queue?'+qs({page:1,page_size:50,q})),
 replies:(p:Record<string,string|number|undefined>={})=>request<Page<Reply>>('/replies?'+qs({page:1,page_size:50,...p})),
 emails:()=>request<Page<OutboundEmail>>('/outbound-emails?'+qs({page:1,page_size:50,status:'simulated'})),
 audits:()=>request<Page<AuditLog>>('/audit-logs?'+qs({page:1,page_size:50})),
 act:(id:number,action:string,extension_date?:string,operator='assessment-operator',note?:string)=>request<{message:string;action:string;invoice:Invoice}>(`/review-queue/${id}/actions`,{method:'POST',headers:{'X-Operator-Name':operator},body:JSON.stringify({action,...(extension_date?{extension_date}:{}),...(note?{note}:{})})}),
 preview:()=>request<WorkerResult>('/workers/followups/preview',{method:'POST'}),
 runFollowups:()=>request<WorkerResult>('/workers/followups/run-once',{method:'POST'}),
 runDecisionMaker:(batch_size=5)=>request<WorkerResult>('/workers/decision-maker/run-once',{method:'POST',body:JSON.stringify({batch_size,retry_failed:false})})
}
