<script setup lang="ts">
import {onMounted,onBeforeUnmount,onActivated,onDeactivated,ref} from 'vue';
import type {Detail} from './desk';
import markup from '../../../derivative/frontend/index.html?raw';
import styles from '../../../derivative/frontend/styles.css?raw';
import theme from './analysis.css?raw';
import {mountAnalysis} from '../../../derivative/frontend/app.js';

const props=defineProps<{source?:Detail}>();
const emit=defineEmits<{archived:[stamp:string,active:boolean]}>();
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
  const sheet=document.createElement('style');
  sheet.textContent=styles.replace(/:root|\bbody\b/g,':host')+'\n'+theme;
  root.append(sheet,main,...Array.from(body.querySelectorAll('dialog')));
  const rules=props.source?.policy;
  dispose=mountAnalysis(root,{
    initial:rules ? {rules,model:{status:props.source?.summary.model_status}} : undefined,
    active:()=>active,
    service:'http://127.0.0.1:8793',
    archived:(stamp,isActive)=>emit('archived',stamp,isActive)
  });
});
</script>
<template><div ref="panel" data-view="overview" class="analysis-pane"></div></template>
