import {NextRequest,NextResponse} from 'next/server';
async function forward(req:NextRequest,ctx:{params:Promise<{path:string[]}>}){
 const {path}=await ctx.params;
 try{const r=await fetch(`${process.env.BUYER_MATCH_BACKEND_URL??'http://127.0.0.1:8000'}/api/v1/buyer-matching/${path.map(encodeURIComponent).join('/')}${req.nextUrl.search}`,{method:req.method,headers:{cookie:req.headers.get('cookie')??'','content-type':'application/json'},body:req.method==='GET'?undefined:await req.text(),cache:'no-store'});return new NextResponse(r.body,{status:r.status,headers:{'content-type':'application/json'}});}
 catch{return NextResponse.json({detail:'Buyer Matching backend unavailable. Check port 8000 and retry.'},{status:502});}
}
export const GET=forward;export const POST=forward;
