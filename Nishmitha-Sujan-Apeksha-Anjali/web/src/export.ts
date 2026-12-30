import type { Result } from "./api";

export function researchNote(result: Result) {
  const {answer}=result;
  const lines = ["# "+result.question, "", "Answer status — "+answer.status.replaceAll("_"," "), "", answer.text, "", "## Sources", ""];
  for(const citation of answer.citations){
    const {paper_id, page, verified, quote, title, warning, n}=citation;
    const url = "https://arxiv.org/"+(page?"pdf/":"abs/")+encodeURIComponent(paper_id)+(page?"#page="+page:"");
    lines.push("["+n+"] "+title+(page?", page "+page:""),url,verified?"Quote verified":"Quote unverified","> "+quote.replaceAll("\n","\n> "),warning,"");
  }
  if(!answer.citations.length) lines.push("No sources cited.");
  return lines.join("\n");
}

export function saveNote(result: Result) {
  downloadMarkdown(researchNote(result),"research-"+result.run_id+".md");
}

export function downloadMarkdown(text:string,filename:string){
  const url=URL.createObjectURL(new Blob([text],{type:"text/markdown;charset=utf-8"}));
  const link=document.createElement("a");
  link.href=url;
  link.download=filename;
  link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}
