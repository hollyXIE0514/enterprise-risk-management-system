<script setup lang="ts">
import {computed, nextTick, onBeforeUnmount, onMounted, ref} from 'vue';
import type {PDFDocumentLoadingTask} from 'pdfjs-dist';
import type {Detail} from './desk';

const props=defineProps<{data:Detail; source:string}>();
const reader=ref<HTMLDivElement>(), paper=ref<HTMLDivElement>();
const pages=ref(0), current=ref(1), progress=ref(0), fail=ref('');
const zoom=ref(100), large=ref(false), outline=ref(true), active=ref(-1);
const anchors=ref<{page:number;top:number}[]>([]);
const chapters=computed(()=>props.data.chapters);
const chapterId=ref(-1);
let job:PDFDocumentLoadingTask|undefined, disposed=false;
let resize:ResizeObserver|undefined;

function move(page:number, top=0){
 const pane=reader.value, sheet=paper.value?.children[page-1] as HTMLElement|undefined;
 if(!pane||!sheet)return;
 pane.scrollTop=sheet.offsetTop+sheet.offsetHeight*top-12;
 update();
}
function jump(i:number){
 const point=anchors.value[i];
 if(point)move(point.page,point.top);
}
function update(){
 const pane=reader.value;
 if(!pane||!paper.value)return;
 const sheets=Array.from(paper.value.children) as HTMLElement[];
 const mark=pane.scrollTop+Math.min(100,pane.clientHeight/4);
 let index=-1;
 for(const [i,node] of sheets.entries())if(node.offsetTop<=mark)current.value=i+1;
 anchors.value.forEach((point,i)=>{
  const node=sheets[point.page-1];
  if(node&&node.offsetTop+node.offsetHeight*point.top<=mark)index=i;
 });
 active.value=index;
 chapterId.value=index;
}
async function changeSize(delta:number,full=false){
 const pane=reader.value;
 const ratio=pane?pane.scrollTop/pane.scrollHeight:0;
 if(full)large.value=!large.value;else zoom.value=delta?Math.min(200,Math.max(70,zoom.value+delta)):100;
 await nextTick();
 if(pane)pane.scrollTop=ratio*pane.scrollHeight;
}
function escape(e:KeyboardEvent){if(e.key==='Escape'&&large.value)void changeSize(0,true)}
onBeforeUnmount(()=>{
 disposed=true;
 window.removeEventListener('keydown',escape);
 resize?.disconnect();
 void job?.destroy();
});
onMounted(async()=>{
 window.addEventListener('keydown',escape);
 if(!paper.value||!window.Worker){fail.value='当前环境不支持 PDF 画布。';return}
 try{
  const [pdf,worker]=await Promise.all([import('pdfjs-dist'),import('pdfjs-dist/build/pdf.worker.min.mjs?url')]);
  if(disposed)return;
  pdf.GlobalWorkerOptions.workerSrc=worker.default;
  job=pdf.getDocument({url:props.source,isEvalSupported:false});
  const doc=await job.promise;
  if(disposed)return;
  pages.value=doc.numPages;
  const container=paper.value!;
  resize=new ResizeObserver(()=>{for(const el of Array.from(container.children) as HTMLElement[]){
   el.style.setProperty('--total-scale-factor',String(el.clientWidth/Number(el.dataset.width)));
  }});
  for(let page=1;page<=doc.numPages;page++){
   const pdfPage=await doc.getPage(page);
   if(disposed)return;
   const view=pdfPage.getViewport({scale:1});
   const sheet=document.createElement('div'), canvas=document.createElement('canvas'), layer=document.createElement('div');
   sheet.className='report-sheet';sheet.setAttribute('aria-label','第 '+page+' 页');
   sheet.style.aspectRatio=view.width+'/'+view.height;
   sheet.dataset.width=String(view.width);
   layer.className='report-text';canvas.setAttribute('aria-hidden','true');
   sheet.append(canvas,layer);container.appendChild(sheet);
   resize.observe(sheet);
   const viewport=pdfPage.getViewport({scale:Math.min(2.8,1600/view.width)});
   canvas.width=Math.ceil(viewport.width);canvas.height=Math.ceil(viewport.height);
   const text=await pdfPage.getTextContent();
   if(disposed)return;
   const content=text.items.filter(t=>'str' in t);
   const normalize=(s:string)=>s.replace(/\s+/g,'');
   const plain=normalize(content.map(x=>x.str).join(''));
   if(!plain.startsWith('目录') && !plain.includes('目录第1章')){
    chapters.value.forEach(({title},i)=>{
     const pos=plain.indexOf(normalize('第'+(i+1)+'章'+title));
     if(pos<0||anchors.value[i])return;
     let offset=0;
     const start=content.find(t=>(offset+=normalize(t.str).length)>pos);
     if(start)anchors.value[i]={page,top:Math.max(0,1-(start.transform[5]+start.height+8)/view.height)};
    });
   }
   sheet.style.setProperty('--total-scale-factor',String(sheet.clientWidth/view.width));
   const textLayer=new pdf.TextLayer({textContentSource:text,container:layer,viewport:view});
   await Promise.all([pdfPage.render({canvas,viewport}).promise,textLayer.render()]);
   progress.value=page;
   pdfPage.cleanup();
  }
  update();
 }catch{
  if(!disposed)fail.value='完整 PDF 加载失败。请打开原件，或展开下方文字版阅读。';
 }
});
</script>
<template>
<div class="reader" :class="{large}">
 <div class="tools">
  <button class="link show-index" @click="outline=!outline">{{outline?'收起目录':'展开目录'}}</button>
  <select aria-label="章节跳转" class="jump" v-model="chapterId" @change="jump(chapterId)">
   <option :value="-1" disabled>跳转到章节</option>
   <option v-for="(c,i) in chapters" :key="i" :value="i" :disabled="!anchors[i]">{{i+1}}　{{c.title}}</option>
  </select>
  <div class="group">
   <button :disabled="current<=1" aria-label="上一页" @click="move(current-1)">‹</button>
   <span>{{pages?current+' / '+pages:'载入中'}}</span>
   <button :disabled="current>=progress" aria-label="下一页" @click="move(current+1)">›</button>
  </div>
  <div class="group">
   <button :disabled="zoom<=70" aria-label="缩小" @click="changeSize(-10)">−</button>
   <button title="适应宽度" @click="changeSize(0)">{{zoom}}%</button>
   <button :disabled="zoom>=200" aria-label="放大" @click="changeSize(10)">＋</button>
  </div>
  <button v-if="current<3" :disabled="!anchors[0]" class="link" @click="jump(0)">阅读正文</button>
  <button class="link" @click="changeSize(0,true)">{{large?'退出全屏':'全屏阅读'}}</button>
 </div>
 <div v-if="fail" class="failure" role="alert">{{fail}} <a :href="source" target="_blank" rel="noopener">打开原件 ↗</a></div>
 <div v-else class="body">
  <div class="outline" v-show="outline">
   <button @click="move(1)" :aria-current="current===1">封面</button>
   <button @click="move(2)" :disabled="progress<2" :aria-current="current===2">目录</button>
   <button v-for="(c,i) in chapters" :key="i" :disabled="!anchors[i]" @click="jump(i)" :aria-current="active===i">
    <span>{{String(i+1).padStart(2,'0')}}</span>{{c.title}}
   </button>
  </div>
  <div ref="reader" class="viewport" tabindex="0" aria-label="完整归档报告" @scroll.passive="update">
   <p v-if="!progress" role="status">正在载入报告原件…</p>
   <div ref="paper" class="paper" :style="{width:zoom+'%'}"></div>
  </div>
 </div>
</div>
<details class="plain" :open="!!fail"><summary>展开连续文字版 · 共 {{chapters.length}} 章</summary>
 <p class="sub">按章节连续阅读归档正文。表格、图形与完整排版请查看上方原件。</p>
 <div v-for="(c,i) in chapters" :key="i"><h3>第 {{i+1}} 章　{{c.title}}</h3>
 <p v-for="(b,j) in c.body" :key="j">{{b}}</p></div>
</details>
</template>
<style scoped>
.reader{border:1px solid var(--line);border-radius:8px;overflow:hidden;background:white;margin-top:14px;display:flex;flex-direction:column}
.reader.large{position:fixed;inset:0;z-index:50;margin:0;height:100dvh;border-radius:0}
.tools,.group,.body{display:flex;align-items:center}
.tools{gap:12px;padding:8px 14px;flex-wrap:wrap;border-bottom:1px solid var(--line)}
.group{gap:4px;font-size:13px;font-variant-numeric:tabular-nums}
.group button{min-width:28px;padding:3px 6px;background:#f2f5f8;border-radius:4px}
.tools .link:last-child{margin-left:auto}
.body{align-items:stretch;height:max(510px,calc(100dvh - 280px));min-height:0}
.large .body{flex:1}
.outline{width:220px;flex-shrink:0;overflow:auto;padding:10px 8px}
.outline button{display:flex;width:100%;justify-content:flex-start;text-align:left;font-size:13px;border-radius:5px;padding:8px 9px}
.outline span{color:var(--muted);font-size:12px}
.outline button:hover,.outline button[aria-current=true]{background:var(--soft);color:var(--accent);font-weight:600}
.reader button:disabled{opacity:.45;cursor:default}
.viewport{flex:1;min-width:0;position:relative;overflow:auto;overscroll-behavior:contain;background:#e2e8ef;padding:14px}
.paper{margin:auto}
.paper :deep(.report-sheet){position:relative;margin:auto auto 14px;box-shadow:0 2px 8px #19334f26;background:white}
.paper :deep(canvas){width:100%;height:100%;display:block}
.paper :deep(.report-text){position:absolute;inset:0;overflow:hidden;line-height:1;--min-font-size:1;--text-scale-factor:calc(var(--total-scale-factor) * var(--min-font-size));--min-font-size-inv:calc(1 / var(--min-font-size))}
.paper :deep(.report-text :is(span,br)){color:transparent;position:absolute;white-space:pre;cursor:text;transform-origin:0 0;font-size:calc(var(--text-scale-factor) * var(--font-height,0px));transform:rotate(var(--rotate,0deg)) scaleX(var(--scale-x,1)) scale(var(--min-font-size-inv))}
.paper :deep(.report-text ::selection){background:#179fba44}
.failure{padding:16px}
.plain{margin-top:14px}
.plain summary{cursor:pointer;color:var(--accent);font-size:14px}
.plain p{line-height:2;max-width:860px}.plain h3{margin-top:22px}
.jump{display:none}
@media(max-width:940px){
 .show-index,.outline{display:none}
 .jump{display:block;max-width:175px;border:1px solid var(--line);padding:5px;background:white;color:var(--ink)}
 .tools{padding:6px;gap:6px}
 .viewport{padding:6px}
}
</style>
