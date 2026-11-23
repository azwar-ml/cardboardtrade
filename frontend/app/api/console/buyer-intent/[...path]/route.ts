import {NextRequest,NextResponse} from 'next/server';
async function forward(req:NextRequest,ctx:{params:Promise<{path:string[]}>}){
 const {path}=await ctx.params;const root=process.env.BUYER_INTENT_BACKEND_URL??'http://127.0.0.1:8000';
 try{const response=await fetch(`${root}/api/v1/buyer-intent/${path.map(encodeURIComponent).join('/')}${req.nextUrl.search}`,{method:req.method,headers:{cookie:req.headers.get('cookie')??'','content-type':'application/json'},body:req.method==='GET'?undefined:await req.text(),cache:'no-store'});return new NextResponse(response.body,{status:response.status,headers:{'content-type':'application/json'}});}
 catch{return NextResponse.json({detail:'Buyer Intent backend is unavailable. Check the service on port 8000 and retry.'},{status:502});}
}
export const GET=forward;export const POST=forward;
