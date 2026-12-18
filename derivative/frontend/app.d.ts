export function mountAnalysis(root: ShadowRoot, options: {
  service: string;
  initial?: { rules: object; model: {status?:string} };
  active: () => boolean;
  archived: (stamp:string,active:boolean) => void;
}): () => void;
