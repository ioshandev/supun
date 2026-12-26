export const num=v=>v===''||v==null||!Number.isFinite(+v)?null:+v;
export function zScore(x,mean,sd){x=num(x);mean=num(mean);sd=num(sd);if(x===null||mean===null||sd===null||sd<=0||x<0||x>100||mean<0||mean>100)return null;return(x-mean)/sd}
export function aggregate(zs){return zs.length===3&&zs.every(z=>z!==null&&Number.isFinite(z))?zs.reduce((a,b)=>a+b,0)/3:null}
export function paperPercent(parts){let got=0,max=0,w=0,weighted=0;for(const p of parts){const g=num(p.got),m=num(p.max);if(g===null&&m===null)continue;if(g===null||m===null||m<=0||g<0||g>m)return null;got+=g;max+=m;const k=num(p.weight);if(k!==null&&k>0){w+=k;weighted+=g/m*k}else if(k!==null)return null}if(!max)return null;const used=parts.filter(p=>num(p.max)!==null);return used.every(p=>num(p.weight)!==null)?weighted/w*100:got/max*100}
export function compare(z,cut){if(cut===null)return{state:'nqc'};if(z===null)return{state:'unknown'};return{state:z>=cut?'above':'below',gap:z-cut}}
export const needMark=(z,mean,sd)=>{z=num(z);mean=num(mean);sd=num(sd);if(z===null||mean===null||sd===null||sd<=0)return null;const x=mean+z*sd;return x>=0&&x<=100?x:null};
export function parseImport(t){const d=JSON.parse(t);if(!d||d.schema!==1||!Array.isArray(d.papers)||!d.stats||typeof d.stats!=='object')throw Error('Invalid backup file');return d}
