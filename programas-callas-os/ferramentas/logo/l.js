import * as T from 'three';
import {perfil,frente,letra} from './d.js';
const N=1400,R=new T.WebGLRenderer({antialias:true,alpha:true,preserveDrawingBuffer:true});R.setSize(N,N);R.setClearColor(0,0);R.toneMapping=T.ACESFilmicToneMapping;document.body.append(R.domElement);
const C=x=>new T.Color(x);
function env(bs){const s=new T.Scene();s.background=C('#050608');for(const[x,y,z,w,h,c,i]of bs){const m=new T.Mesh(new T.PlaneGeometry(w,h),new T.MeshBasicMaterial({color:C(c).multiplyScalar(i),side:2}));m.position.set(x,y,z);m.lookAt(0,0,0);s.add(m)}return new T.PMREMGenerator(R).fromScene(s,.03).texture}
const E=env([[0,10,2,12,4,'#ffffff',7],[-10,2,3,2.4,12,'#dfeaff',7],[10,3,1,2,10,'#cfe0ff',5],[0,-10,3,10,1.6,'#4aa8e8',2.2],[4,5,10,3,1.2,'#ffffff',3],[-5,-3,9,1.4,4,'#9fb4c8',1.4],[0,0,12,9,9,'#8fa0b0',.16]]);
const E2=env([[0,10,1,16,9,'#ffffff',2.1],[-10,1,2,9,14,'#dbe6f2',1.25],[10,0,2,9,14,'#8fbfe2',.95],[0,-10,2,16,9,'#5a9ccc',.75],[-7,8,2,3,3,'#ffffff',7],[7,-6,3,1.5,5,'#bfe4ff',4]]);
const black=(o={})=>new T.MeshPhysicalMaterial({color:C('#3a3e44'),metalness:1,roughness:.3,clearcoat:.6,clearcoatRoughness:.15,...o});
const glow=(c,i=3)=>new T.MeshBasicMaterial({color:C(c).multiplyScalar(i),toneMapped:true});
const mesh=(g,m,p=[0,0,0],r=[0,0,0])=>{const a=new T.Mesh(g,m);a.position.set(...p);a.rotation.set(...r);return a};
const ext=(s,d,b,seg=1,cs=96)=>{const g=new T.ExtrudeGeometry(s,{depth:d,bevelEnabled:b>0,bevelSize:b,bevelThickness:b,bevelOffset:-b,bevelSegments:seg,curveSegments:cs});g.translate(0,0,-d/2);return g};
const shape=pts=>new T.Shape(pts.map(p=>new T.Vector2(...p)));
const tri=(P,F)=>{const v=[];for(const f of F){for(let i=1;i<f.length-1;i++)v.push(...P[f[0]],...P[f[i]],...P[f[i+1]])}const g=new T.BufferGeometry();g.setAttribute('position',new T.Float32BufferAttribute(v,3));g.computeVertexNormals();return g};
const D=(g,{P,F,O=[],furo,luz,SEG})=>{const sg=/^seg(\d+)$/.exec(PART||'');if(sg){const x=new T.MeshBasicMaterial({color:0,colorWrite:false,side:2,polygonOffset:true,polygonOffsetFactor:1,polygonOffsetUnits:4});g.add(mesh(tri(P,F),x),mesh(tri(P,O),x));g.add(mesh(tri(P,SEG[+sg[1]]),black({color:C('#2f9fe0'),emissive:C('#1787cf'),emissiveIntensity:.75,flatShading:true,side:2,roughness:.4,metalness:.5})));return}if(O.length)g.add(mesh(tri(P,O),black({color:C('#8a929b'),flatShading:true,side:2,roughness:.38,clearcoat:.2,metalness:.85})));if(furo)g.add(mesh(tri(P,furo),new T.MeshBasicMaterial({color:0,side:2,polygonOffset:true,polygonOffsetFactor:-2,polygonOffsetUnits:-8}),[0,0,.03]));const m=black({flatShading:true,side:2,roughness:.34,clearcoat:.2});g.add(mesh(tri(P,F),m));if(PART!='corpo')for(const[a,b,c]of luz)g.add(mesh(tri({a,b,c},[['a','b','c']]),new T.MeshBasicMaterial({color:C('#6fd0ff').multiplyScalar(2),side:2})))};
const make={
lua(g){ // lua em C, talhada como lâmina, com o pico em A
 const n=200,v=[],ix=.36,a0=.70,R0=1.45,a=R0*Math.cos(a0),b=R0*Math.sin(a0),ir=Math.hypot(a-ix,b),t0=Math.atan2(b,a-ix),O=[],I=[],M=[];
 for(let i=0;i<=n;i++){const k=i/n,A=a0+k*(2*Math.PI-2*a0),B=t0+k*(2*Math.PI-2*t0);O.push([R0*Math.cos(A),R0*Math.sin(A),0]);I.push([ix+ir*Math.cos(B),ir*Math.sin(B),0]);const o=O[i],q=I[i],w=Math.hypot(o[0]-q[0],o[1]-q[1]);M.push([(o[0]*.45+q[0]*.55),(o[1]*.45+q[1]*.55),w*.42])}
 for(const[A,B]of[[O,M],[M,I]]){const g2=new T.BufferGeometry(),p=[],x=[];for(let i=0;i<=n;i++)p.push(...A[i],...B[i]);for(let i=0;i<n;i++)x.push(2*i,2*i+2,2*i+1,2*i+1,2*i+2,2*i+3);g2.setAttribute('position',new T.Float32BufferAttribute(p,3));g2.setIndex(x);g2.computeVertexNormals();g.add(mesh(g2,black({side:2,roughness:.26})))}
 const P={t:[.44,.92,.0],l:[-.52,-.74,0],l2:[-.06,-.74,0],r:[1.4,-.74,0],r2:[.94,-.74,0],v:[.44,.02,0],mt:[.44,.5,.42],ml:[-.29,-.74,.2],mr:[1.17,-.74,.2]};
 g.add(mesh(tri(P,[['t','l','ml','mt'],['mt','ml','l2','v'],['t','mt','mr','r'],['mt','v','r2','mr']]),black({flatShading:true,side:2,roughness:.3})));g.rotation.set(-.05,-.12,0)},
lamina(g){ // C hexagonal, facetado, com corte
 const z=.34,mk=(o,m,i)=>{const P={},F=[];o.forEach((q,k)=>P['o'+k]=[...q,0]);m.forEach((q,k)=>P['m'+k]=[...q,z]);i.forEach((q,k)=>P['i'+k]=[...q,0]);for(let k=0;k<o.length-1;k++)F.push(['o'+k,'o'+(k+1),'m'+(k+1),'m'+k],['m'+k,'m'+(k+1),'i'+(k+1),'i'+k]);F.push(['o0','m0','i0'],['o'+(o.length-1),'i'+(o.length-1),'m'+(m.length-1)]);return tri(P,F)};
 const m=black({flatShading:true,side:2,roughness:.28});
 g.add(mesh(mk([[1.42,.86],[.1,1.56],[-1.3,.78],[-1.3,.1]],[[1.02,.8],[.1,1.22],[-.98,.62],[-1.0,.2]],[[.86,.52],[.1,.92],[-.7,.46],[-.7,.42]]),m));
 g.add(mesh(mk([[-1.3,-.1],[-1.3,-.78],[.1,-1.56],[1.42,-.86]],[[-1.0,.04],[-.98,-.62],[.1,-1.22],[1.02,-.8]],[[-.7,.22],[-.7,-.46],[.1,-.92],[.86,-.52]]),m));
 if(PART!='corpo')g.add(mesh(tri({a:[-.34,0,0],b:[.12,.27,0],c:[1.1,0,0],d:[.12,-.27,0],m:[.12,0,.3]},[['a','b','m'],['b','c','m'],['c','d','m'],['d','a','m']]),new T.MeshPhysicalMaterial({color:C('#3daee9'),metalness:.6,roughness:.25,flatShading:true,side:2,emissive:C('#1a7fb8'),emissiveIntensity:.7})));g.rotation.set(-.04,-.16,0)},
rugido(g){D(g,perfil());g.position.set(-.02,.12,0);g.scale.setScalar(1.02)},
chifres(g){D(g,frente(0));g.scale.setScalar(.92);g.position.y=.02},
letra(g){D(g,letra());g.position.set(-.16,-.12,0);g.scale.setScalar(.94)}
};
window.names=Object.keys(make);
window.draw=(n0)=>{const[n,part]=n0.split('_');window.PART=part;const s=new T.Scene();window.G=0;s.environment=n=='lua'||n=='lamina'?E2:E;const cam=new T.PerspectiveCamera(24,1,.1,50);cam.position.set(0,0,9.6);const g=new T.Group();make[n](g);s.add(g);if(part=='luz')g.traverse(o=>{if(o.isMesh&&!(o.material.isMeshBasicMaterial&&o.material.color.r>0||o.material.emissiveIntensity>.5&&o.material.emissive.b>.1))o.material=new T.MeshBasicMaterial({color:0,colorWrite:false})});
 const k=new T.DirectionalLight('#ffffff',2.2);k.position.set(-3,5,5);s.add(k);const r=new T.DirectionalLight('#8fd0ff',2.5);r.position.set(5,1,-1);s.add(r);if(n!='lua'&&n!='lamina'){const q=new T.DirectionalLight('#6f8fae',1.6);q.position.set(0,-4,5);s.add(q);s.add(new T.HemisphereLight('#c8d6e4','#5f7f9c',1.15));const u=new T.DirectionalLight('#dfe9f2',1.3);u.position.set(-6,0,3);s.add(u)}R.render(s,cam);return R.domElement.toDataURL()};window.ready=1;
