export function mountAnalysis(root: ShadowRoot, options: {
  service: string;
  workflow?: {viewed?:string; selected?:string; run?:string; result?:object; inspect?:(id:string)=>void;
    prepare?:(key:'short_options'|'premium'|'liquidity',value:number|boolean)=>void;
    preview?:(active:boolean)=>void; start:(settings:Record<string,unknown>)=>Promise<void>};
  initial?: { rules: object; model: {status?:string} };
  active: () => boolean;
  archived: (stamp:string,active:boolean) => void;
}): () => void;
