import { parse, prompt } from "./generation.mjs";
import { selectEvidence, fingerprint } from "../../frontend/src/pages-evidence.ts";

const site = "https://yara-p.github.io";
const model = "@cf/google/gemma-4-26b-a4b-it";
const route = /^\/v1\/(\d{10})\/(en|zh)\/([a-f0-9]{64})$/;
const versions = {en:4,zh:3};

function reply(status, data = {}) {
  return Response.json(data, {status, headers:{
    "Access-Control-Allow-Origin":site,
    "Cache-Control":status===200 ? "private, max-age=3600" : "no-store",
    "X-Content-Type-Options":"nosniff"
  }});
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const match = route.exec(url.pathname);
    if(request.method!=="GET" || !match || url.search || request.headers.get("Origin")!==site)return reply(403);
    try {
      const key = request.headers.get("CF-Connecting-IP");
      if(!key || !(await env.REQUESTS.limit({key})).success)return reply(429);
      const id = env.PROFILES.idFromName(match[1]);
      return await env.PROFILES.get(id).fetch(request);
    } catch { return reply(503); }
  }
};

// One SQLite-backed object per CIK. Keep only the latest version per language.
// A visitor cannot supply any text, model, source URL or generation settings.
export class ProfileCache {
  constructor(ctx, env) {
    this.storage = ctx.storage;
    this.env = env;
    this.pending = new Map();
  }

  async fetch(request) {
    const [,cik,lang,hash] = route.exec(new URL(request.url).pathname);
    const key = lang+":"+hash;
    if(!this.pending.has(key)){
      const work = this.resolve(cik,lang,hash,request.headers.get("CF-Connecting-IP"))
        .catch(()=>({status:503})).finally(()=>this.pending.delete(key));
      this.pending.set(key,work);
    }
    const {status, data} = await this.pending.get(key);
    return reply(status,data);
  }

  async resolve(cik, lang, hash, key) {
    const version = versions[lang];
    const saved = await this.storage.get(lang);
    if(saved?.version===version && saved.hash===hash)return {status:200,data:saved};
    if((await this.storage.get("retry:"+version+lang))>Date.now())return {status:429};

    const url = site+"/FirmScope/reports/"+cik+".bin";
    const raw = await fetch(url,{redirect:"manual",signal:AbortSignal.timeout(10000)});
    if(!raw.ok || !raw.body)return {status:raw.status===404?404:503};
    const report = await new Response(raw.body.pipeThrough(new DecompressionStream("gzip"))).json();
    const evidence = selectEvidence(report);
    if(!evidence.length || await fingerprint(evidence)!==hash)return {status:409};
    if(!(await this.env.GENERATIONS.limit({key})).success)return {status:429};

    // Throttle failed/empty model responses as well as successful generations.
    await this.storage.put("retry:"+version+lang, Date.now()+120000);
    const result = await this.env.AI.run(model,prompt(evidence,lang));
    const rows = parse(result,evidence,lang);
    if(!rows.length)return {status:503};
    const data = {version,cik,hash,lang,rows};
    await this.storage.put(lang,data);
    await this.storage.delete("retry:"+version+lang);
    return {status:200,data};
  }
}
