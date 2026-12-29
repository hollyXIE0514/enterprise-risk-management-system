<script setup lang="ts">
import {onMounted,onBeforeUnmount,onActivated,onDeactivated,ref} from 'vue';
import type {Detail} from './desk';
import markup from '../../../derivative/frontend/index.html?raw';
import styles from '../../../derivative/frontend/styles.css?raw';
import theme from './analysis.css?raw';
import {mountAnalysis} from '../../../derivative/frontend/app.js';

import {submit, type Task} from './tasks';
const props=defineProps<{source?:Detail;task?:Task;compare?:boolean;viewed?:string}>();
const emit=defineEmits<{archived:[stamp:string,active:boolean];inspect:[id:string];created:[id:string];
  preview:[active:boolean];prepare:[key:'short_options'|'premium'|'liquidity',value:number|boolean]}>();
const panel=ref<HTMLElement>();
let active=true;
let dispose:(()=>void)|undefined;
onActivated(()=>{active=true});
onDeactivated(()=>{active=false});
onBeforeUnmount(()=>dispose?.());
onMounted(()=>{
  const host=panel.value!;
  const root=host.attachShadow({mode:'open'});
  // Only the static markup is reused. The portal owns navigation and task state.
  const body=new DOMParser().parseFromString(markup,'text/html').body;
  const tabs=body.querySelector('.workspace-nav')!;
  const actions=body.querySelector('.top-actions')!;
  const main=body.querySelector('.workspace-main')!;
  main.querySelector('.topbar')!.replaceChildren(tabs,actions);
  tabs.querySelectorAll('[data-view]').forEach(b=>b.remove());
  const record=tabs.querySelector('button')!;
  record.textContent="本轮运行详情";
  if (!props.task) {
    tabs.setAttribute('hidden','');
    main.querySelector('.run-flow')?.remove();
  } else {
    main.querySelector('#policy')?.setAttribute('hidden','');
    main.querySelector('.handoff')?.setAttribute('hidden','');
    main.querySelector('.run-status')?.setAttribute('hidden','');
    if(props.compare)for(const id of ['#online-notes','.result-grid']){
      const item=main.querySelector(id);
      if(item instanceof HTMLElement)item.style.display='none';
    }
  }
  const sheet=document.createElement('style');
  sheet.textContent=styles.replace(/:root|\bbody\b/g,':host')+'\n'+theme;
  root.append(sheet,main,...Array.from(body.querySelectorAll('dialog')));
  const rules=props.source?.policy;
  dispose=mountAnalysis(root,{
    initial:rules ? {rules,model:{status:props.source?.summary.model_status}} : undefined,
    workflow:{viewed:props.viewed,selected:props.task?.selected,run:props.task?.run,result:props.task?.result,inspect:id=>emit('inspect',id),
      preview:active=>emit('preview',active),
      prepare:props.task?.phase==='plan' && props.task.status==='waiting' && !props.task.readonly
        ? (key,value)=>emit('prepare',key,value) : undefined,
      async start({online=false,...settings}){
        const id=await submit({action:'create',online,settings});
        emit('created',id);
      }},
    active:()=>active,
    service:'http://127.0.0.1:8793',
    archived:(stamp,isActive)=>emit('archived',stamp,isActive)
  });
});
</script>
<template><div ref="panel" data-view="overview" class="analysis-pane"></div></template>
