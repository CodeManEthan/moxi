var $t=globalThis,wt=$t.ShadowRoot&&($t.ShadyCSS===void 0||$t.ShadyCSS.nativeShadow)&&"adoptedStyleSheets"in Document.prototype&&"replace"in CSSStyleSheet.prototype,Ft=Symbol(),Ue=new WeakMap,tt=class{constructor(e,t,n){if(this._$cssResult$=!0,n!==Ft)throw Error("CSSResult is not constructable. Use `unsafeCSS` or `css` instead.");this.cssText=e,this.t=t}get styleSheet(){let e=this.o,t=this.t;if(wt&&e===void 0){let n=t!==void 0&&t.length===1;n&&(e=Ue.get(t)),e===void 0&&((this.o=e=new CSSStyleSheet).replaceSync(this.cssText),n&&Ue.set(t,e))}return e}toString(){return this.cssText}},et=i=>new tt(typeof i=="string"?i:i+"",void 0,Ft),T=(i,...e)=>{let t=i.length===1?i[0]:e.reduce((n,s,r)=>n+(o=>{if(o._$cssResult$===!0)return o.cssText;if(typeof o=="number")return o;throw Error("Value passed to 'css' function must be a 'css' function result: "+o+". Use 'unsafeCSS' to pass non-literal values, but take care to ensure page security.")})(s)+i[r+1],i[0]);return new tt(t,i,Ft)},ze=(i,e)=>{if(wt)i.adoptedStyleSheets=e.map(t=>t instanceof CSSStyleSheet?t:t.styleSheet);else for(let t of e){let n=document.createElement("style"),s=$t.litNonce;s!==void 0&&n.setAttribute("nonce",s),n.textContent=t.cssText,i.appendChild(n)}},Vt=wt?i=>i:i=>i instanceof CSSStyleSheet?(e=>{let t="";for(let n of e.cssRules)t+=n.cssText;return et(t)})(i):i;var{is:Yi,defineProperty:Zi,getOwnPropertyDescriptor:Xi,getOwnPropertyNames:Qi,getOwnPropertySymbols:ts,getPrototypeOf:es}=Object,vt=globalThis,qe=vt.trustedTypes,ns=qe?qe.emptyScript:"",is=vt.reactiveElementPolyfillSupport,nt=(i,e)=>i,Gt={toAttribute(i,e){switch(e){case Boolean:i=i?ns:null;break;case Object:case Array:i=i==null?i:JSON.stringify(i)}return i},fromAttribute(i,e){let t=i;switch(e){case Boolean:t=i!==null;break;case Number:t=i===null?null:Number(i);break;case Object:case Array:try{t=JSON.parse(i)}catch{t=null}}return t}},Ke=(i,e)=>!Yi(i,e),je={attribute:!0,type:String,converter:Gt,reflect:!1,useDefault:!1,hasChanged:Ke};Symbol.metadata??=Symbol("metadata"),vt.litPropertyMetadata??=new WeakMap;var R=class extends HTMLElement{static addInitializer(e){this._$Ei(),(this.l??=[]).push(e)}static get observedAttributes(){return this.finalize(),this._$Eh&&[...this._$Eh.keys()]}static createProperty(e,t=je){if(t.state&&(t.attribute=!1),this._$Ei(),this.prototype.hasOwnProperty(e)&&((t=Object.create(t)).wrapped=!0),this.elementProperties.set(e,t),!t.noAccessor){let n=Symbol(),s=this.getPropertyDescriptor(e,n,t);s!==void 0&&Zi(this.prototype,e,s)}}static getPropertyDescriptor(e,t,n){let{get:s,set:r}=Xi(this.prototype,e)??{get(){return this[t]},set(o){this[t]=o}};return{get:s,set(o){let l=s?.call(this);r?.call(this,o),this.requestUpdate(e,l,n)},configurable:!0,enumerable:!0}}static getPropertyOptions(e){return this.elementProperties.get(e)??je}static _$Ei(){if(this.hasOwnProperty(nt("elementProperties")))return;let e=es(this);e.finalize(),e.l!==void 0&&(this.l=[...e.l]),this.elementProperties=new Map(e.elementProperties)}static finalize(){if(this.hasOwnProperty(nt("finalized")))return;if(this.finalized=!0,this._$Ei(),this.hasOwnProperty(nt("properties"))){let t=this.properties,n=[...Qi(t),...ts(t)];for(let s of n)this.createProperty(s,t[s])}let e=this[Symbol.metadata];if(e!==null){let t=litPropertyMetadata.get(e);if(t!==void 0)for(let[n,s]of t)this.elementProperties.set(n,s)}this._$Eh=new Map;for(let[t,n]of this.elementProperties){let s=this._$Eu(t,n);s!==void 0&&this._$Eh.set(s,t)}this.elementStyles=this.finalizeStyles(this.styles)}static finalizeStyles(e){let t=[];if(Array.isArray(e)){let n=new Set(e.flat(1/0).reverse());for(let s of n)t.unshift(Vt(s))}else e!==void 0&&t.push(Vt(e));return t}static _$Eu(e,t){let n=t.attribute;return n===!1?void 0:typeof n=="string"?n:typeof e=="string"?e.toLowerCase():void 0}constructor(){super(),this._$Ep=void 0,this.isUpdatePending=!1,this.hasUpdated=!1,this._$Em=null,this._$Ev()}_$Ev(){this._$ES=new Promise(e=>this.enableUpdating=e),this._$AL=new Map,this._$E_(),this.requestUpdate(),this.constructor.l?.forEach(e=>e(this))}addController(e){(this._$EO??=new Set).add(e),this.renderRoot!==void 0&&this.isConnected&&e.hostConnected?.()}removeController(e){this._$EO?.delete(e)}_$E_(){let e=new Map,t=this.constructor.elementProperties;for(let n of t.keys())this.hasOwnProperty(n)&&(e.set(n,this[n]),delete this[n]);e.size>0&&(this._$Ep=e)}createRenderRoot(){let e=this.shadowRoot??this.attachShadow(this.constructor.shadowRootOptions);return ze(e,this.constructor.elementStyles),e}connectedCallback(){this.renderRoot??=this.createRenderRoot(),this.enableUpdating(!0),this._$EO?.forEach(e=>e.hostConnected?.())}enableUpdating(e){}disconnectedCallback(){this._$EO?.forEach(e=>e.hostDisconnected?.())}attributeChangedCallback(e,t,n){this._$AK(e,n)}_$ET(e,t){let n=this.constructor.elementProperties.get(e),s=this.constructor._$Eu(e,n);if(s!==void 0&&n.reflect===!0){let r=(n.converter?.toAttribute!==void 0?n.converter:Gt).toAttribute(t,n.type);this._$Em=e,r==null?this.removeAttribute(s):this.setAttribute(s,r),this._$Em=null}}_$AK(e,t){let n=this.constructor,s=n._$Eh.get(e);if(s!==void 0&&this._$Em!==s){let r=n.getPropertyOptions(s),o=typeof r.converter=="function"?{fromAttribute:r.converter}:r.converter?.fromAttribute!==void 0?r.converter:Gt;this._$Em=s;let l=o.fromAttribute(t,r.type);this[s]=l??this._$Ej?.get(s)??l,this._$Em=null}}requestUpdate(e,t,n,s=!1,r){if(e!==void 0){let o=this.constructor;if(s===!1&&(r=this[e]),n??=o.getPropertyOptions(e),!((n.hasChanged??Ke)(r,t)||n.useDefault&&n.reflect&&r===this._$Ej?.get(e)&&!this.hasAttribute(o._$Eu(e,n))))return;this.C(e,t,n)}this.isUpdatePending===!1&&(this._$ES=this._$EP())}C(e,t,{useDefault:n,reflect:s,wrapped:r},o){n&&!(this._$Ej??=new Map).has(e)&&(this._$Ej.set(e,o??t??this[e]),r!==!0||o!==void 0)||(this._$AL.has(e)||(this.hasUpdated||n||(t=void 0),this._$AL.set(e,t)),s===!0&&this._$Em!==e&&(this._$Eq??=new Set).add(e))}async _$EP(){this.isUpdatePending=!0;try{await this._$ES}catch(t){Promise.reject(t)}let e=this.scheduleUpdate();return e!=null&&await e,!this.isUpdatePending}scheduleUpdate(){return this.performUpdate()}performUpdate(){if(!this.isUpdatePending)return;if(!this.hasUpdated){if(this.renderRoot??=this.createRenderRoot(),this._$Ep){for(let[s,r]of this._$Ep)this[s]=r;this._$Ep=void 0}let n=this.constructor.elementProperties;if(n.size>0)for(let[s,r]of n){let{wrapped:o}=r,l=this[s];o!==!0||this._$AL.has(s)||l===void 0||this.C(s,void 0,r,l)}}let e=!1,t=this._$AL;try{e=this.shouldUpdate(t),e?(this.willUpdate(t),this._$EO?.forEach(n=>n.hostUpdate?.()),this.update(t)):this._$EM()}catch(n){throw e=!1,this._$EM(),n}e&&this._$AE(t)}willUpdate(e){}_$AE(e){this._$EO?.forEach(t=>t.hostUpdated?.()),this.hasUpdated||(this.hasUpdated=!0,this.firstUpdated(e)),this.updated(e)}_$EM(){this._$AL=new Map,this.isUpdatePending=!1}get updateComplete(){return this.getUpdateComplete()}getUpdateComplete(){return this._$ES}shouldUpdate(e){return!0}update(e){this._$Eq&&=this._$Eq.forEach(t=>this._$ET(t,this[t])),this._$EM()}updated(e){}firstUpdated(e){}};R.elementStyles=[],R.shadowRootOptions={mode:"open"},R[nt("elementProperties")]=new Map,R[nt("finalized")]=new Map,is?.({ReactiveElement:R}),(vt.reactiveElementVersions??=[]).push("2.1.2");var Yt=globalThis,We=i=>i,kt=Yt.trustedTypes,Be=kt?kt.createPolicy("lit-html",{createHTML:i=>i}):void 0,Zt="$lit$",C=`lit$${Math.random().toFixed(9).slice(2)}$`,Xt="?"+C,ss=`<${Xt}>`,z=document,st=()=>z.createComment(""),rt=i=>i===null||typeof i!="object"&&typeof i!="function",Qt=Array.isArray,Ze=i=>Qt(i)||typeof i?.[Symbol.iterator]=="function",Jt=`[ 	
\f\r]`,it=/<(?:(!--|\/[^a-zA-Z])|(\/?[a-zA-Z][^>\s]*)|(\/?$))/g,Fe=/-->/g,Ve=/>/g,D=RegExp(`>|${Jt}(?:([^\\s"'>=/]+)(${Jt}*=${Jt}*(?:[^ 	
\f\r"'\`<>=]|("|')|))|$)`,"g"),Ge=/'/g,Je=/"/g,Xe=/^(?:script|style|textarea|title)$/i,te=i=>(e,...t)=>({_$litType$:i,strings:e,values:t}),d=te(1),Tr=te(2),Rr=te(3),w=Symbol.for("lit-noChange"),h=Symbol.for("lit-nothing"),Ye=new WeakMap,U=z.createTreeWalker(z,129);function Qe(i,e){if(!Qt(i)||!i.hasOwnProperty("raw"))throw Error("invalid template strings array");return Be!==void 0?Be.createHTML(e):e}var tn=(i,e)=>{let t=i.length-1,n=[],s,r=e===2?"<svg>":e===3?"<math>":"",o=it;for(let l=0;l<t;l++){let a=i[l],u,c,p=-1,m=0;for(;m<a.length&&(o.lastIndex=m,c=o.exec(a),c!==null);)m=o.lastIndex,o===it?c[1]==="!--"?o=Fe:c[1]!==void 0?o=Ve:c[2]!==void 0?(Xe.test(c[2])&&(s=RegExp("</"+c[2],"g")),o=D):c[3]!==void 0&&(o=D):o===D?c[0]===">"?(o=s??it,p=-1):c[1]===void 0?p=-2:(p=o.lastIndex-c[2].length,u=c[1],o=c[3]===void 0?D:c[3]==='"'?Je:Ge):o===Je||o===Ge?o=D:o===Fe||o===Ve?o=it:(o=D,s=void 0);let f=o===D&&i[l+1].startsWith("/>")?" ":"";r+=o===it?a+ss:p>=0?(n.push(u),a.slice(0,p)+Zt+a.slice(p)+C+f):a+C+(p===-2?l:f)}return[Qe(i,r+(i[t]||"<?>")+(e===2?"</svg>":e===3?"</math>":"")),n]},ot=class i{constructor({strings:e,_$litType$:t},n){let s;this.parts=[];let r=0,o=0,l=e.length-1,a=this.parts,[u,c]=tn(e,t);if(this.el=i.createElement(u,n),U.currentNode=this.el.content,t===2||t===3){let p=this.el.content.firstChild;p.replaceWith(...p.childNodes)}for(;(s=U.nextNode())!==null&&a.length<l;){if(s.nodeType===1){if(s.hasAttributes())for(let p of s.getAttributeNames())if(p.endsWith(Zt)){let m=c[o++],f=s.getAttribute(p).split(C),x=/([.?@])?(.*)/.exec(m);a.push({type:1,index:r,name:x[2],strings:f,ctor:x[1]==="."?At:x[1]==="?"?Et:x[1]==="@"?_t:j}),s.removeAttribute(p)}else p.startsWith(C)&&(a.push({type:6,index:r}),s.removeAttribute(p));if(Xe.test(s.tagName)){let p=s.textContent.split(C),m=p.length-1;if(m>0){s.textContent=kt?kt.emptyScript:"";for(let f=0;f<m;f++)s.append(p[f],st()),U.nextNode(),a.push({type:2,index:++r});s.append(p[m],st())}}}else if(s.nodeType===8)if(s.data===Xt)a.push({type:2,index:r});else{let p=-1;for(;(p=s.data.indexOf(C,p+1))!==-1;)a.push({type:7,index:r}),p+=C.length-1}r++}}static createElement(e,t){let n=z.createElement("template");return n.innerHTML=e,n}};function q(i,e,t=i,n){if(e===w)return e;let s=n!==void 0?t._$Co?.[n]:t._$Cl,r=rt(e)?void 0:e._$litDirective$;return s?.constructor!==r&&(s?._$AO?.(!1),r===void 0?s=void 0:(s=new r(i),s._$AT(i,t,n)),n!==void 0?(t._$Co??=[])[n]=s:t._$Cl=s),s!==void 0&&(e=q(i,s._$AS(i,e.values),s,n)),e}var St=class{constructor(e,t){this._$AV=[],this._$AN=void 0,this._$AD=e,this._$AM=t}get parentNode(){return this._$AM.parentNode}get _$AU(){return this._$AM._$AU}u(e){let{el:{content:t},parts:n}=this._$AD,s=(e?.creationScope??z).importNode(t,!0);U.currentNode=s;let r=U.nextNode(),o=0,l=0,a=n[0];for(;a!==void 0;){if(o===a.index){let u;a.type===2?u=new V(r,r.nextSibling,this,e):a.type===1?u=new a.ctor(r,a.name,a.strings,this,e):a.type===6&&(u=new Tt(r,this,e)),this._$AV.push(u),a=n[++l]}o!==a?.index&&(r=U.nextNode(),o++)}return U.currentNode=z,s}p(e){let t=0;for(let n of this._$AV)n!==void 0&&(n.strings!==void 0?(n._$AI(e,n,t),t+=n.strings.length-2):n._$AI(e[t])),t++}},V=class i{get _$AU(){return this._$AM?._$AU??this._$Cv}constructor(e,t,n,s){this.type=2,this._$AH=h,this._$AN=void 0,this._$AA=e,this._$AB=t,this._$AM=n,this.options=s,this._$Cv=s?.isConnected??!0}get parentNode(){let e=this._$AA.parentNode,t=this._$AM;return t!==void 0&&e?.nodeType===11&&(e=t.parentNode),e}get startNode(){return this._$AA}get endNode(){return this._$AB}_$AI(e,t=this){e=q(this,e,t),rt(e)?e===h||e==null||e===""?(this._$AH!==h&&this._$AR(),this._$AH=h):e!==this._$AH&&e!==w&&this._(e):e._$litType$!==void 0?this.$(e):e.nodeType!==void 0?this.T(e):Ze(e)?this.k(e):this._(e)}O(e){return this._$AA.parentNode.insertBefore(e,this._$AB)}T(e){this._$AH!==e&&(this._$AR(),this._$AH=this.O(e))}_(e){this._$AH!==h&&rt(this._$AH)?this._$AA.nextSibling.data=e:this.T(z.createTextNode(e)),this._$AH=e}$(e){let{values:t,_$litType$:n}=e,s=typeof n=="number"?this._$AC(e):(n.el===void 0&&(n.el=ot.createElement(Qe(n.h,n.h[0]),this.options)),n);if(this._$AH?._$AD===s)this._$AH.p(t);else{let r=new St(s,this),o=r.u(this.options);r.p(t),this.T(o),this._$AH=r}}_$AC(e){let t=Ye.get(e.strings);return t===void 0&&Ye.set(e.strings,t=new ot(e)),t}k(e){Qt(this._$AH)||(this._$AH=[],this._$AR());let t=this._$AH,n,s=0;for(let r of e)s===t.length?t.push(n=new i(this.O(st()),this.O(st()),this,this.options)):n=t[s],n._$AI(r),s++;s<t.length&&(this._$AR(n&&n._$AB.nextSibling,s),t.length=s)}_$AR(e=this._$AA.nextSibling,t){for(this._$AP?.(!1,!0,t);e!==this._$AB;){let n=We(e).nextSibling;We(e).remove(),e=n}}setConnected(e){this._$AM===void 0&&(this._$Cv=e,this._$AP?.(e))}},j=class{get tagName(){return this.element.tagName}get _$AU(){return this._$AM._$AU}constructor(e,t,n,s,r){this.type=1,this._$AH=h,this._$AN=void 0,this.element=e,this.name=t,this._$AM=s,this.options=r,n.length>2||n[0]!==""||n[1]!==""?(this._$AH=Array(n.length-1).fill(new String),this.strings=n):this._$AH=h}_$AI(e,t=this,n,s){let r=this.strings,o=!1;if(r===void 0)e=q(this,e,t,0),o=!rt(e)||e!==this._$AH&&e!==w,o&&(this._$AH=e);else{let l=e,a,u;for(e=r[0],a=0;a<r.length-1;a++)u=q(this,l[n+a],t,a),u===w&&(u=this._$AH[a]),o||=!rt(u)||u!==this._$AH[a],u===h?e=h:e!==h&&(e+=(u??"")+r[a+1]),this._$AH[a]=u}o&&!s&&this.j(e)}j(e){e===h?this.element.removeAttribute(this.name):this.element.setAttribute(this.name,e??"")}},At=class extends j{constructor(){super(...arguments),this.type=3}j(e){this.element[this.name]=e===h?void 0:e}},Et=class extends j{constructor(){super(...arguments),this.type=4}j(e){this.element.toggleAttribute(this.name,!!e&&e!==h)}},_t=class extends j{constructor(e,t,n,s,r){super(e,t,n,s,r),this.type=5}_$AI(e,t=this){if((e=q(this,e,t,0)??h)===w)return;let n=this._$AH,s=e===h&&n!==h||e.capture!==n.capture||e.once!==n.once||e.passive!==n.passive,r=e!==h&&(n===h||s);s&&this.element.removeEventListener(this.name,this,n),r&&this.element.addEventListener(this.name,this,e),this._$AH=e}handleEvent(e){typeof this._$AH=="function"?this._$AH.call(this.options?.host??this.element,e):this._$AH.handleEvent(e)}},Tt=class{constructor(e,t,n){this.element=e,this.type=6,this._$AN=void 0,this._$AM=t,this.options=n}get _$AU(){return this._$AM._$AU}_$AI(e){q(this,e)}},en={M:Zt,P:C,A:Xt,C:1,L:tn,R:St,D:Ze,V:q,I:V,H:j,N:Et,U:_t,B:At,F:Tt},rs=Yt.litHtmlPolyfillSupport;rs?.(ot,V),(Yt.litHtmlVersions??=[]).push("3.3.3");var nn=(i,e,t)=>{let n=t?.renderBefore??e,s=n._$litPart$;if(s===void 0){let r=t?.renderBefore??null;n._$litPart$=s=new V(e.insertBefore(st(),r),r,void 0,t??{})}return s._$AI(i),s};var ee=globalThis,v=class extends R{constructor(){super(...arguments),this.renderOptions={host:this},this._$Do=void 0}createRenderRoot(){let e=super.createRenderRoot();return this.renderOptions.renderBefore??=e.firstChild,e}update(e){let t=this.render();this.hasUpdated||(this.renderOptions.isConnected=this.isConnected),super.update(e),this._$Do=nn(t,this.renderRoot,this.renderOptions)}connectedCallback(){super.connectedCallback(),this._$Do?.setConnected(!0)}disconnectedCallback(){super.disconnectedCallback(),this._$Do?.setConnected(!1)}render(){return w}};v._$litElement$=!0,v.finalized=!0,ee.litElementHydrateSupport?.({LitElement:v});var os=ee.litElementPolyfillSupport;os?.({LitElement:v});(ee.litElementVersions??=[]).push("4.2.2");import{api as xr,components as Ie,gateway as He,installed as Vi,navigate as br,place as yr,subscribe as Gi}from"/m/ui/client.js";var S={ATTRIBUTE:1,CHILD:2,PROPERTY:3,BOOLEAN_ATTRIBUTE:4,EVENT:5,ELEMENT:6},K=i=>(...e)=>({_$litDirective$:i,values:e}),O=class{constructor(e){}get _$AU(){return this._$AM._$AU}_$AT(e,t,n){this._$Ct=e,this._$AM=t,this._$Ci=n}_$AS(e,t){return this.update(e,t)}update(e,t){return this.render(...t)}};var{I:as}=en,sn=i=>i;var Rt=i=>i.strings===void 0,rn=()=>document.createComment(""),G=(i,e,t)=>{let n=i._$AA.parentNode,s=e===void 0?i._$AB:e._$AA;if(t===void 0){let r=n.insertBefore(rn(),s),o=n.insertBefore(rn(),s);t=new as(r,o,i,i.options)}else{let r=t._$AB.nextSibling,o=t._$AM,l=o!==i;if(l){let a;t._$AQ?.(i),t._$AM=i,t._$AP!==void 0&&(a=i._$AU)!==o._$AU&&t._$AP(a)}if(r!==s||l){let a=t._$AA;for(;a!==r;){let u=sn(a).nextSibling;sn(n).insertBefore(a,s),a=u}}}return t},P=(i,e,t=i)=>(i._$AI(e,t),i),ls={},Ct=(i,e=ls)=>i._$AH=e,on=i=>i._$AH,Nt=i=>{i._$AR(),i._$AA.remove()};var an=(i,e,t)=>{let n=new Map;for(let s=e;s<=t;s++)n.set(i[s],s);return n},ln=K(class extends O{constructor(i){if(super(i),i.type!==S.CHILD)throw Error("repeat() can only be used in text expressions")}dt(i,e,t){let n;t===void 0?t=e:e!==void 0&&(n=e);let s=[],r=[],o=0;for(let l of i)s[o]=n?n(l,o):o,r[o]=t(l,o),o++;return{values:r,keys:s}}render(i,e,t){return this.dt(i,e,t).values}update(i,[e,t,n]){let s=on(i),{values:r,keys:o}=this.dt(e,t,n);if(!Array.isArray(s))return this.ut=o,r;let l=this.ut??=[],a=[],u,c,p=0,m=s.length-1,f=0,x=r.length-1;for(;p<=m&&f<=x;)if(s[p]===null)p++;else if(s[m]===null)m--;else if(l[p]===o[f])a[f]=P(s[p],r[f]),p++,f++;else if(l[m]===o[x])a[x]=P(s[m],r[x]),m--,x--;else if(l[p]===o[x])a[x]=P(s[p],r[x]),G(i,a[x+1],s[p]),p++,x--;else if(l[m]===o[f])a[f]=P(s[m],r[f]),G(i,s[p],s[m]),m--,f++;else if(u===void 0&&(u=an(o,f,x),c=an(l,p,m)),u.has(l[p]))if(u.has(l[m])){let g=c.get(o[f]),b=g!==void 0?s[g]:null;if(b===null){let k=G(i,s[p]);P(k,r[f]),a[f]=k}else a[f]=P(b,r[f]),G(i,s[p],b),s[g]=null;f++}else Nt(s[m]),m--;else Nt(s[p]),p++;for(;f<=x;){let g=G(i,a[x+1]);P(g,r[f]),a[f++]=g}for(;p<=m;){let g=s[p++];g!==null&&Nt(g)}return this.ut=o,Ct(i,a),w}});import{components as Tn,gateway as kn,installed as Sn,navigate as cs,place as ps,subscribe as hs}from"/m/ui/client.js";function un(i){if(typeof i!="object"||i===null)return null;let e=i;if(!Array.isArray(e.parts))return null;let t=[];for(let o of e.parts)typeof o?.text!="string"||o.text===""||t.push({text:o.text,heavy:o.heavy===!0});let n=typeof e.needs=="number"&&Number.isFinite(e.needs)&&e.needs>0?e.needs:0,s=e.opens===!0,r=s&&e.open===!0;return{parts:t,time:typeof e.time=="string"?e.time:"",needs:n,opens:s,open:r,bare:r&&e.bare===!0}}function ne(i){let e=i.filter(n=>n.report!==null),t=n=>n.report?.needs||1/0;return e.map((n,s)=>({entry:n,at:s})).sort((n,s)=>{let[r,o]=[t(n.entry),t(s.entry)];return(r===o?0:r<o?-1:1)||n.entry.order-s.entry.order||n.at-s.at}).map(n=>n.entry)}function dn(i){return[...ne(i),...i.filter(e=>e.report===null)]}function cn(i){return i.some(e=>(e.report?.needs??0)>0)}function pn(i){return i.opens?i.open?"held":"toggle":"link"}function Mt(i,e){return i===null||!i.opens?!1:i.open||e}var hn=1100,us=340;function fn(i){if(typeof i!="object"||i===null)return 0;let e=i.width;return typeof e=="number"&&Number.isFinite(e)&&e>0?e:0}function mn(i){return i>0?`calc(50% - ${us+i/2}px)`:""}function gn(i){return i.state==="present"?{tone:"ok",text:"installed"}:{tone:"fail",text:i.reason?`${i.state}: ${i.reason}`:i.state}}function xn(i){let e=[];i.page&&i.export_error?e.push({tone:"fail",text:`Its page can't be served: ${i.export_error}`}):i.page&&!i.mounted&&i.state==="present"&&e.push({tone:"warn",text:"Its page is not mounted yet."});let t=i.components.map(n=>n.title||n.name);t.length&&e.push({tone:null,text:`Components: ${t.join(", ")}`});for(let n of i.refused)e.push({tone:"warn",text:`${n.name} is not shown: ${n.reason}`});return e}function se(i){let e=t=>t.name==="ui"?0:t.state==="present"?1:2;return[...i].sort((t,n)=>e(t)-e(n)||(t.name<n.name?-1:t.name>n.name?1:0))}function bn(i){let e=[];for(let t of se(i))if(t.state==="present")for(let n of[...t.components].sort((s,r)=>s.name<r.name?-1:1))n.home&&n.place==="block"&&!n.home_as&&e.push({module:t.name,name:n.name,title:n.title});return e}var ds=500;function yn(i,e){let t=[];for(let s of i)if(s.state==="present")for(let r of s.components)!r.home||r.place!=="block"||r.home_as!==e||t.push({module:s.name,name:r.name,title:r.title,order:typeof r.order=="number"?r.order:ds});let n=(s,r)=>s<r?-1:s>r?1:0;return t.sort((s,r)=>s.order-r.order||n(s.module,r.module)||n(s.name,r.name))}function $n(i){return yn(i,"row")}function wn(i){return yn(i,"main")[0]??null}var ie={fail:0,warn:1,off:2,ok:3};function vn(i){return i.map(e=>({...e,tone:e.state in ie?e.state:"warn"})).sort((e,t)=>ie[e.tone]-ie[t.tone])}function re(i,e,t){let n=typeof t=="object"&&t!==null?t:{},s=typeof n.log=="string"&&n.log?n.log:null,r=s?[`Its log: ${s}`]:[];switch(e===0?"network":n.error){case"start":{let o=typeof n.exit=="number"?n.exit:null;return{title:`${i}'s page server did not start`,lines:[o===null?"It gave no ready line within 10 s and was stopped.":`It exited with code ${o}.`,...r,"The next try is at the first request after 10 s."]}}case"unreachable":return{title:`${i}'s page server can't be reached`,lines:["The shell started it but could not connect to it.",...r]};case"upstream":return{title:`${i}'s page server gave no answer`,lines:[...r]};case"timeout":return{title:`${i}'s page server is not answering`,lines:["No answer came within 30 s."]};case"stopping":return{title:"The shell is stopping",lines:["Run moxi ui open to start it again."]};case"network":return{title:"No answer from the shell",lines:["The shell may have stopped. Run moxi ui open to start it again."]};default:return null}}async function at(i,e,t){let n=async()=>{let l=null;try{l=await i()}catch(a){console.error(a)}if(!t()){l?.remove();return}return l},s=await n();if(s===void 0)return null;if(s!==null)return{placed:s};let r=await e();if(!t())return null;if(r!==null)return{failure:r};let o=await n();return o===void 0?null:o!==null?{placed:o}:{failure:null}}async function lt(i,e){let t;try{t=await fetch(e,{credentials:"same-origin",cache:"no-store"})}catch{return re(i,0,null)}if(t.ok)return null;let n=null;try{n=await t.json()}catch{n=null}return re(i,t.status,n)}var An="moxi-ui-home",fs="moxi-home-row",ms="moxi-home-side",oe="--moxi-home-side-margin";function ae(i){return Tn(i.module).find(e=>e.name===i.name)?.url??""}async function En(i,e,t){let n=ae(e),s=await at(()=>ps(i,e.module,e.name),async()=>n===""?"no script":await lt(e.module,n),t);return s!==null&&"placed"in s}function _n(i){let e=i.activeElement;for(;e?.shadowRoot?.activeElement;)e=e.shadowRoot.activeElement;return e}var le=class extends v{constructor(){super();this.modules=null;this.rows=[];this.main=null;this.loading=!1;this.#t=document.createElement("div");this.#c="";this.#e=0;this.#r=null;this.#u=null;this.#o=null;this.#t.addEventListener(ms,t=>{t.stopPropagation(),this.#l(t.target,fn(t.detail))}),new MutationObserver(()=>{this.#u!==null&&!this.#t.contains(this.#u)&&this.#l(null,0)}).observe(this.#t,{childList:!0,subtree:!0})}static{this.styles=T`
    :host { display: block; max-width: 680px; margin: 0 auto; padding-top: 138px; min-width: 0; }
    * { box-sizing: border-box; }
    .spot { min-height: 150px; }
    .quiet { margin: 0; font-size: 22px; line-height: 150px; text-align: center; letter-spacing: -0.005em; }
    .rows { display: flex; flex-direction: column; margin-top: 40px; border-top: 1px solid var(--moxi-border); }
    .row { display: grid; grid-template-columns: 96px 1fr auto; align-items: baseline; width: 100%;
           padding: 12px 2px; border: 0; border-bottom: 1px solid var(--moxi-border); background: none;
           color: var(--moxi-text); font: inherit; font-size: 14px; text-align: left; text-decoration: none; }
    a.row, button.row { cursor: pointer; }
    .label, .time { color: var(--moxi-text-dim); }
    .time { font-variant-numeric: tabular-nums; }
    .fact { min-width: 0; padding-right: 18px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .heavy { font-weight: 600; }
    .entry.open .row { border-bottom: 0; padding-bottom: 5px; }
    .seat { padding: 0 2px 7px 98px; border-bottom: 1px solid var(--moxi-border); }
    .seat.bare { padding: 0; border-bottom: 0; }
    :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: -2px; }
    [hidden] { display: none; }
    @media (min-width: ${et(hn)}px) {
      :host { margin-left: var(${et(oe)}, auto); }
    }
    @media (max-width: 720px) {
      :host { padding-top: 0; }
      .spot { margin-top: 10px; }
      .rows { margin-top: 10px; }
      .rows.phone { margin-top: 0; }
      .row { grid-template-columns: 1fr auto; row-gap: 2px; }
      .fact { grid-row: 2; grid-column: 1 / 3; padding-right: 0; white-space: normal; overflow-wrap: anywhere; }
      .fact:empty { display: none; }
      .time { grid-row: 1; grid-column: 2; }
      .seat { padding-left: 2px; }
    }
  `}static{this.properties={modules:{state:!0},rows:{state:!0},main:{state:!0},loading:{state:!0}}}#t;#c;#e;#r;#u;#o;connectedCallback(){super.connectedCallback(),this.#r=hs("ui","modules",t=>{this.modules=Array.isArray(t?.modules)?t.modules:[]})}disconnectedCallback(){super.disconnectedCallback(),this.#r?.(),this.#r=null}willUpdate(t){this.#o=this.#d(),!(!t.has("modules")||this.modules===null)&&(this.#f($n(this.modules).filter(n=>Sn(n.module))),kn()||this.#m(wn(this.modules.filter(n=>Sn(n.name)))))}updated(){let t=this.#o;this.#o=null,t!==null&&t.isConnected&&_n(document)!==t&&t.focus()}#d(){let t=this.renderRoot,n=t.activeElement;if(n===null||!t.querySelector(".rows")?.contains(n))return null;let s=_n(t);return s instanceof HTMLElement?s:null}#f(t){let n=new Map(this.rows.map(s=>[s.key,s]));this.rows=t.map(s=>{let r=`${s.module}.${s.name}`,o=ae(s),l=n.get(r);if(l!==void 0&&l.url===o)return Object.assign(l,s);let a=document.createElement("div");a.className="seat",a.hidden=!0;let u={...s,key:r,url:o,host:a,report:null,clicked:!1};return a.addEventListener(fs,c=>{c.stopPropagation(),this.#a(u,c.detail)}),En(a,s,()=>this.rows.includes(u)),u})}#a(t,n){t.report=un(n),(t.report===null||!t.report.opens||t.report.open)&&(t.clicked=!1),this.#n(t),this.requestUpdate()}#n(t){let n=Mt(t.report,t.clicked);t.host.hidden=!n,t.host.classList.toggle("bare",t.report?.bare===!0),t.host.firstElementChild?.toggleAttribute("open",n)}#i(t){t.clicked=!t.clicked,this.#n(t),this.requestUpdate()}#l(t,n){this.#u=n>0?t:null,n>0?this.style.setProperty(oe,mn(n)):this.style.removeProperty(oe)}async#m(t){let n=t===null?"":`${t.module}.${t.name} ${ae(t)}`;if(n===this.#c)return;this.#c=n;let s=this.#e+=1;if(this.#t.replaceChildren(),this.main=null,this.loading=t!==null,t===null)return;let r=await En(this.#t,t,()=>s===this.#e);s===this.#e&&(this.loading=!1,r&&(this.main=n))}render(){if(this.modules===null)return h;let t=ne(this.rows),n=kn();return d`
      ${n?h:d`<section class="spot">${this.#t}${this.main===null&&!this.loading&&!cn(this.rows)?d`<p class="quiet">Nothing needs you.</p>`:h}</section>`}
      <nav class=${n?"rows phone":"rows"} aria-label="Now" ?hidden=${t.length===0}>
        ${ln(dn(this.rows),s=>s.key,s=>d`<div
          class=${Mt(s.report,s.clicked)?"entry open":"entry"} data-row=${s.key}
          ?hidden=${s.report===null}>
          ${s.report===null||s.report.bare?h:this.#y(s,s.report)}${s.host}</div>`)}
      </nav>`}#y(t,n){let s=pn(n),r=Mt(n,t.clicked),o=d`<span class="label">${t.title}</span><span class="fact">${n.parts.map(a=>a.heavy?d`<span class="heavy">${a.text}</span>`:a.text)}</span><span class="time">${s==="toggle"&&r?"Hide":n.time}</span>`;if(s==="toggle")return d`<button type="button" class="row" aria-expanded=${r?"true":"false"}
        @click=${()=>this.#i(t)}>${o}</button>`;let l=t.module==="ui"?"modules":"";return s==="held"||!Tn(t.module).some(a=>a.name==="page")?d`<div class="row">${o}</div>`:d`<a class="row" href=${`/m/${t.module}/${l}`} @click=${a=>{a.button!==0||a.metaKey||a.ctrlKey||a.shiftKey||a.altKey||(a.preventDefault(),cs(t.module,l))}}>${o}</a>`}};customElements.get(An)||customElements.define(An,le);var N=K(class extends O{constructor(i){if(super(i),i.type!==S.PROPERTY&&i.type!==S.ATTRIBUTE&&i.type!==S.BOOLEAN_ATTRIBUTE)throw Error("The `live` directive is not allowed on child or event bindings");if(!Rt(i))throw Error("`live` bindings can only contain a single expression")}render(i){return i}update(i,[e]){if(e===w||e===h)return e;let t=i.element,n=i.name;if(i.type===S.PROPERTY){if(e===t[n])return w}else if(i.type===S.BOOLEAN_ATTRIBUTE){if(!!e===t.hasAttribute(n))return w}else if(i.type===S.ATTRIBUTE&&t.getAttribute(n)===e+"")return w;return Ct(i),e}});var ut=(i,e)=>{let t=i._$AN;if(t===void 0)return!1;for(let n of t)n._$AO?.(e,!1),ut(n,e);return!0},Ot=i=>{let e,t;do{if((e=i._$AM)===void 0)break;t=e._$AN,t.delete(i),i=e}while(t?.size===0)},Rn=i=>{for(let e;e=i._$AM;i=e){let t=e._$AN;if(t===void 0)e._$AN=t=new Set;else if(t.has(i))break;t.add(i),bs(e)}};function gs(i){this._$AN!==void 0?(Ot(this),this._$AM=i,Rn(this)):this._$AM=i}function xs(i,e=!1,t=0){let n=this._$AH,s=this._$AN;if(s!==void 0&&s.size!==0)if(e)if(Array.isArray(n))for(let r=t;r<n.length;r++)ut(n[r],!1),Ot(n[r]);else n!=null&&(ut(n,!1),Ot(n));else ut(this,i)}var bs=i=>{i.type==S.CHILD&&(i._$AP??=xs,i._$AQ??=gs)},Pt=class extends O{constructor(){super(...arguments),this._$AN=void 0}_$AT(e,t,n){super._$AT(e,t,n),Rn(this),this.isConnected=e._$AU}_$AO(e,t=!0){e!==this.isConnected&&(this.isConnected=e,e?this.reconnected?.():this.disconnected?.()),t&&(ut(this,e),Ot(this))}setValue(e){if(Rt(this._$Ct))this._$Ct._$AI(e,this);else{let t=[...this._$Ct._$AH];t[this._$Ci]=e,this._$Ct._$AI(t,this,0)}}disconnected(){}reconnected(){}};var ue=new WeakMap,Cn=K(class extends Pt{render(i){return h}update(i,[e]){let t=e!==this.G;return t&&this.rt(void 0),(t||this.lt!==this.ct)&&(this.G=e,this.ht=i.options?.host,this.rt(this.ct=i.element)),h}rt(i){if(this.G!==void 0)if(this.isConnected||(i=void 0),typeof this.G=="function"){let e=this.ht??globalThis,t=ue.get(e);t===void 0&&(t=new WeakMap,ue.set(e,t)),t.get(this.G)!==void 0&&this.G.call(this.ht,void 0),t.set(this.G,i),i!==void 0&&this.G.call(this.ht,i)}else this.G.value=i}get lt(){return typeof this.G=="function"?ue.get(this.ht??globalThis)?.get(this.G):this.G?.value}disconnected(){this.lt===this.ct&&this.rt(void 0)}reconnected(){this.rt(this.ct)}});import{api as xt,components as rr,holdLeave as or,installed as ar,setAddress as ji,setTheme as lr,times as Ki}from"/m/ui/client.js";var de="Phone",Nn="No phone is paired.",Mn="The pairing link is too long for a QR code; open it on the phone by hand.",On="That pairing code has expired.",Pn="The phone then asks for a name and a passkey. It will read Moxi's pages; it cannot launch, send or change a setting.",ce="Pair a phone",Ln="Copy the link instead",In="Activity",Hn="Nothing yet.";var ys=["internet","tailnet"];function dt(i){return typeof i=="string"&&i!==""?i:null}function Dn(i){if(typeof i!="object"||i===null)return null;let e=i;if(typeof e.installed!="boolean"||typeof e.switch!="boolean"||typeof e.on!="boolean")return null;let t=typeof e.port=="number"&&Number.isInteger(e.port)?e.port:null,n=typeof e.exposure=="string"&&ys.includes(e.exposure)?e.exposure:null;return{installed:e.installed,switch:e.switch,on:e.on,host:dt(e.host),port:t,exposure:n,reads_only:e.reads_only===!0,problem:dt(e.problem)}}function J(i,e,t){if(i===0)return`No answer from the shell, so ${t} failed.`;if(i===403)return"This browser is signed out.";let n=typeof e=="object"&&e!==null?e:{};return dt(n.refused)??dt(n.conflict)??dt(n.error)??`The shell answered ${i} for ${t}.`}function Un(i,e){return`The phone's state can't be read: ${J(i,e,"reading it")}`}function zn(i){if(!i.switch)return null;if(i.on){let n=[i.host!==null?`At ${i.host}${i.port!==null?`:${i.port}`:""}.`:null,i.reads_only?"Phones read only.":null].filter(s=>s!==null);return n.length>0?n.join(" "):null}let e=i.problem?.trim().replace(/\.+$/,"")??"";return e!==""?`Phones can't reach it now: ${e}.`:"Phones can't reach it now."}function pe(i){return Number.isFinite(i)&&i>0?i:null}function $s(i,e,t){let n=pe(i);return n===null?"never":t.near(n,{now:e.getTime()/1e3,sayToday:!0,words:!0})}function ws(i,e){let t=pe(i);return t===null?"":e.clock(t)}function qn(i,e,t){let n=pe(i.created),s=[`paired ${n===null?"never":t.date(n,{now:e.getTime()/1e3,words:!0})}`,`last sign-in ${$s(i.used,e,t)}`,i.passkey?"passkey":"no passkey"];return i.stale&&s.push("the address changed; pair it again"),s.join(" · ")}function jn(i){return{ask:`Revoke ${i}?`,why:"It is signed out within two seconds and must be paired again to come back.",keep:"Keep it",button:`Revoke ${i}`}}function Kn(i){return i.passkey?`Revoked ${i.name}. Its passkey stays on the phone until you remove it in the phone's settings.`:`Revoked ${i.name}.`}function Wn(i,e){return i.find(t=>!e.has(t.id))??null}function Bn(i){return`Paired: ${i}.`}function Fn(i,e,t){let n=ws(i,t),s=e==="tailnet"?", and only for a phone on your tailnet":"";return{lead:"Scan this with the phone's camera.",rest:`It works once${n?`, until ${n}`:""}${s}.`}}function Vn(i,e,t){let n=new Map(e.map(s=>[s.id,s.name]));return[...i].filter(([,s])=>s.length>0).map(([s,r])=>`${n.get(s)??s} signed in ${r.map(o=>t.moment(o,{showSeconds:!0})).join(", ")}.`)}var Lt="moxi-install-choices";import{api as It,times as Ht}from"/m/ui/client.js";var Gn=[-1,10,16,26,18,24,16,18,22,22,26,30,22,22,24,24,28,28,26,26,26,26,28,28,28,28,28,28,28,28,28,28,28,28,28,28,28,28,28,28,28],Jn=[-1,1,1,1,2,2,4,4,4,5,5,5,8,9,9,10,10,11,13,14,16,17,17,18,20,21,23,25,26,28,29,31,33,35,37,38,40,43,45,47,49],vs=0;function A(i,e){return(i>>>e&1)!==0}function Yn(i){let e=(16*i+128)*i+64;if(i>=2){let t=Math.floor(i/7)+2;e-=(25*t-10)*t-55,i>=7&&(e-=36)}return e}function ks(i){return Math.floor(Yn(i)/8)-Gn[i]*Jn[i]}function Ss(i){if(i===1)return[];let e=Math.floor(i/7)+2,t=Math.floor((i*8+e*3+5)/(e*4-4))*2,n=[6];for(let s=i*4+10;n.length<e;s-=t)n.splice(1,0,s);return n}function he(i,e){let t=0;for(let n=7;n>=0;n--)t=t<<1^(t>>>7)*285,t^=(e>>>n&1)*i;return t}function As(i){let e=new Array(i).fill(0);e[i-1]=1;let t=1;for(let n=0;n<i;n++){for(let s=0;s<e.length;s++)e[s]=he(e[s],t),s+1<e.length&&(e[s]^=e[s+1]);t=he(t,2)}return e}function Es(i,e){let t=new Array(e.length).fill(0);for(let n of i){let s=n^t.shift();t.push(0),e.forEach((r,o)=>{t[o]^=he(r,s)})}return t}function _s(i,e){let t=Jn[e],n=Gn[e],s=Math.floor(Yn(e)/8),r=t-s%t,o=Math.floor(s/t),l=As(n),a=[];for(let c=0,p=0;c<t;c++){let m=i.slice(p,p+o-n+(c<r?0:1));p+=m.length;let f=Es(m,l);c<r&&m.push(0),a.push(m.concat(f))}let u=[];for(let c=0;c<a[0].length;c++)a.forEach((p,m)=>{(c!==o-n||m>=r)&&u.push(p[c])});return u}function Ts(i,e){let t=ks(e)*8,n=[],s=(l,a)=>{for(let u=a-1;u>=0;u--)n.push(l>>>u&1)},r=e<=9?8:16;if(i.length>=2**r)return null;s(4,4),s(i.length,r);for(let l of i)s(l,8);if(n.length>t)return null;s(0,Math.min(4,t-n.length)),s(0,(8-n.length%8)%8);let o=[];for(let l=0;l<n.length;l+=8)o.push(n.slice(l,l+8).reduce((a,u)=>a<<1|u,0));for(let l=236;o.length<t/8;l^=253)o.push(l);return o}var fe=class{constructor(e){this.version=e,this.size=e*4+17,this.dark=Array.from({length:this.size},()=>new Array(this.size).fill(!1)),this.fixed=Array.from({length:this.size},()=>new Array(this.size).fill(!1))}set(e,t,n){this.dark[t][e]=n,this.fixed[t][e]=!0}patterns(){let{size:e}=this;for(let s=0;s<e;s++)this.set(6,s,s%2===0),this.set(s,6,s%2===0);for(let[s,r]of[[3,3],[e-4,3],[3,e-4]])for(let o=-4;o<=4;o++)for(let l=-4;l<=4;l++){let a=s+l,u=r+o,c=Math.max(Math.abs(l),Math.abs(o));a>=0&&a<e&&u>=0&&u<e&&this.set(a,u,c!==2&&c!==4)}let t=Ss(this.version),n=t.length-1;if(t.forEach((s,r)=>t.forEach((o,l)=>{if(!(r===0&&l===0||r===0&&l===n||r===n&&l===0))for(let a=-2;a<=2;a++)for(let u=-2;u<=2;u++)this.set(s+u,o+a,Math.max(Math.abs(u),Math.abs(a))!==1)})),this.format(0),this.version>=7){let s=this.version;for(let o=0;o<12;o++)s=s<<1^(s>>>11)*7973;let r=this.version<<12|s;for(let o=0;o<18;o++){let l=e-11+o%3,a=Math.floor(o/3);this.set(l,a,A(r,o)),this.set(a,l,A(r,o))}}}format(e){let t=vs<<3|e,n=t;for(let o=0;o<10;o++)n=n<<1^(n>>>9)*1335;let s=(t<<10|n)^21522,{size:r}=this;for(let o=0;o<=5;o++)this.set(8,o,A(s,o));this.set(8,7,A(s,6)),this.set(8,8,A(s,7)),this.set(7,8,A(s,8));for(let o=9;o<15;o++)this.set(14-o,8,A(s,o));for(let o=0;o<8;o++)this.set(r-1-o,8,A(s,o));for(let o=8;o<15;o++)this.set(8,r-15+o,A(s,o));this.set(8,r-8,!0)}place(e){let{size:t}=this,n=0;for(let s=t-1;s>=1;s-=2){s===6&&(s=5);for(let r=0;r<t;r++)for(let o=0;o<2;o++){let l=s-o,a=(s+1&2)===0?t-1-r:r;!this.fixed[a][l]&&n<e.length*8&&(this.dark[a][l]=A(e[n>>>3],7-(n&7)),n++)}}}mask(e){for(let t=0;t<this.size;t++)for(let n=0;n<this.size;n++)!this.fixed[t][n]&&Rs[e](n,t)&&(this.dark[t][n]=!this.dark[t][n])}},Rs=[(i,e)=>(i+e)%2===0,(i,e)=>e%2===0,i=>i%3===0,(i,e)=>(i+e)%3===0,(i,e)=>(Math.floor(i/3)+Math.floor(e/2))%2===0,(i,e)=>i*e%2+i*e%3===0,(i,e)=>(i*e%2+i*e%3)%2===0,(i,e)=>((i+e)%2+i*e%3)%2===0];function Cs(i){let e=i.length,t=0,n=[];for(let l=0;l<e;l++)n.push(i[l]),n.push(i.map(a=>a[l]));let s=[!0,!1,!0,!0,!0,!1,!0];for(let l of n){for(let a=0;a<e;){let u=a;for(;u<e&&l[u]===l[a];)u++;u-a>=5&&(t+=u-a-2),a=u}for(let a=0;a+7<=e;a++){if(!s.every((c,p)=>l[a+p]===c))continue;let u=(c,p)=>{for(let m=1;m<=4;m++){let f=c+p*m;if(f>=0&&f<e&&l[f])return!1}return!0};u(a,-1)&&(t+=40),u(a+6,1)&&(t+=40)}}for(let l=0;l+1<e;l++)for(let a=0;a+1<e;a++){let u=i[l][a];u===i[l][a+1]&&u===i[l+1][a]&&u===i[l+1][a+1]&&(t+=3)}let r=e*e,o=i.reduce((l,a)=>l+a.filter(Boolean).length,0);return t+=Math.max(0,Math.ceil(Math.abs(o*20-r*10)/r)-1)*10,t}function Zn(i,e){let t=new TextEncoder().encode(i);for(let n=1;n<=40;n++){let s=Ts(t,n);if(s===null)continue;let r=_s(s,n),o=e===void 0?[0,1,2,3,4,5,6,7]:[e],l=null;for(let u of o){let c=new fe(n);c.patterns(),c.place(r),c.mask(u),c.format(u);let p=o.length===1?0:Cs(c.dark);(l===null||p<l.score)&&(l={mask:u,score:p,dark:c.dark})}let a=l;return{version:n,mask:a.mask,size:n*4+17,dark:a.dark}}throw new RangeError("the text is too long for a QR code")}function Xn(i){let e=[];return i.dark.forEach((t,n)=>t.forEach((s,r)=>{s&&e.push(`M${r} ${n}h1v1h-1z`)})),e.join("")}var Qn="moxi-ui-phones",Ms=2e3,Y=null;function Os(i){return Ht.moment(i,{showSeconds:!0})}var me=class extends v{constructor(){super(...arguments);this.state=null;this.pairing=!1;this.#t=null;this.#c=null;this.#e=null;this.#r=new Set;this.#u=!1;this.#o=!1;this.#d=null;this.#f=null;this.#a=!1;this.#n=null;this.#i=null;this.#l=!1;this.#m=null;this.#y=new Map;this.#g=null;this.#h=!1;this.#x=null;this.#b=null;this.#s=null;this.#v=()=>{document.visibilityState==="visible"&&this.#$()}}static{this.styles=T`
    :host { display: block; min-width: 0; }
    * { box-sizing: border-box; }
    p { margin: 0; overflow-wrap: anywhere; }
    button { font: inherit; color: inherit; }
    :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
    .link { padding: 0; border: 0; background: none; color: var(--moxi-text-dim); cursor: pointer; }
    .link.x { color: var(--moxi-text); }
    .link:disabled { opacity: 0.6; cursor: not-allowed; }
    .dev { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: baseline; column-gap: 18px;
           font-size: 14px; line-height: 20px; padding: 7px 0; }
    .dev + .dev, .devc + .dev { border-top: 1px solid var(--moxi-border); }
    .dev .d { color: var(--moxi-text-dim); margin-left: 10px; }
    .dev > span:first-child { flex: 1 1 0; min-width: 0; }
    .dev > button { margin-left: auto; }
    .dev > button:first-child { margin-left: 0; }
    .dim { font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); padding: 0 0 9px; }
    .devc { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px 18px;
            font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); padding: 0 0 9px; }
    .devc .msg { flex: 1 1 240px; min-width: 0; }
    .devc b.w { font-weight: 600; color: var(--moxi-danger); }
    .devc .btns { display: flex; align-items: center; gap: 18px; flex: none; }
    .btn { font-weight: 600; font-size: 14px; line-height: 1; border: 1px solid var(--moxi-danger); border-radius: var(--moxi-radius);
           padding: 8px 16px; background: none; color: var(--moxi-danger); cursor: pointer; }
    .btn:disabled { opacity: 0.6; cursor: progress; }
    .pair { display: grid; grid-template-columns: 132px minmax(0, 1fr); gap: 18px; padding: 6px 0 12px; font-size: 13px;
            line-height: 18px; color: var(--moxi-text-dim); }
    .pair svg { display: block; width: 132px; height: 132px; }
    .pair p { margin-bottom: 8px; max-width: 330px; }
    .pair b { font-weight: 400; color: var(--moxi-text); }
    .pair .link { color: var(--moxi-text); }
    .pair.bare { grid-template-columns: minmax(0, 1fr); }
    .pair code { font-family: var(--moxi-font-mono); font-size: 12px; color: var(--moxi-text); overflow-wrap: anywhere; }
    .act { display: flex; flex-wrap: wrap; justify-content: space-between; column-gap: 18px; font-size: 13px; line-height: 18px;
           color: var(--moxi-text-dim); border-top: 1px solid var(--moxi-border); margin-top: 6px; padding: 11px 0 8px; }
    .log { display: grid; gap: 2px; margin: 0 0 8px; padding: 0; list-style: none; font-size: 12px; line-height: 16px;
           color: var(--moxi-text-dim); }
    .log b { font-weight: 400; color: var(--moxi-text); }
    .log code { font-family: var(--moxi-font-mono); overflow-wrap: anywhere; }
    @media (max-width: 720px) {
      .pair { grid-template-columns: minmax(0, 1fr); }
    }
  `}static{this.properties={state:{attribute:!1},pairing:{type:Boolean}}}#t;#c;#e;#r;#u;#o;#d;#f;#a;#n;#i;#l;#m;#y;#g;#h;#x;#b;#s;#v;connectedCallback(){super.connectedCallback(),document.addEventListener("visibilitychange",this.#v),Y!==null&&Y.code.until*1e3>Date.now()&&(this.#e=Y.code,this.#r=Y.known,this.#u=!0,this.#_()),Y=null,this.#s=setInterval(()=>{this.#$()},3e4),this.#$()}disconnectedCallback(){super.disconnectedCallback(),document.removeEventListener("visibilitychange",this.#v),this.#s!==null&&clearInterval(this.#s),this.#s=null,this.#x!==null&&clearTimeout(this.#x),this.#S(),Y=this.#e!==null&&this.#e.until*1e3>Date.now()?{code:this.#e,known:this.#r}:null}willUpdate(t){t.has("pairing")&&!this.pairing&&(this.#u=!1,this.#e!==null&&(this.#e=null,this.#S()))}updated(t){super.updated(t),this.pairing&&this.#e===null&&!this.#u&&!this.#o&&this.state?.on===!0&&this.#K()}render(){let t=this.#t??[];return d`<div data-part="phones">
      ${this.#c!==null?d`<p class="dim" data-line="devices-failed">${this.#c}
          <button type="button" class="link x" @click=${()=>{this.#$()}}>Try again</button></p>`:this.#t!==null&&t.length===0?d`<p class="dim" data-line="no-phone">${Nn}</p>`:t.map(n=>this.#A(n))}
      ${this.#i!==null?d`<p class="dim" role="status" data-line="revoked">${this.#i}</p>`:h}
      ${this.state?.on===!0?this.#P():h}
      ${this.#L()}
    </div>`}#A(t){let n=this.#f===t.id,s=jn(t.name);return d`<div class="dev" data-device=${t.id}>
        <span><span data-line="name">${t.name}</span><span class="d" data-line="device">${qn(t,new Date,Ht)}</span></span>
        <button type="button" class=${n?"link x":"link"} data-act="revoke" ?disabled=${this.#a}
          @click=${()=>this.#D(t.id)}>Revoke</button>
      </div>
      ${n?d`<div class="devc" data-part="revoke" data-device=${t.id}>
          <span class="msg"><b class="w">${s.ask}</b> ${s.why}
            ${this.#n!==null?d`<span data-line="revoke-failed">${this.#n}</span>`:h}</span>
          <span class="btns"><button type="button" class="link x" ?disabled=${this.#a}
              @click=${()=>this.#B()}>${s.keep}</button>
            <button type="button" class="btn" ?disabled=${this.#a} @click=${()=>{this.#C(t)}}
              >${s.button}</button></span>
        </div>`:h}`}#P(){let t=this.#e,n=this.#d!==null?d`<p class="dim" role="status" data-line="pair-note">${this.#d.text}</p>`:h;if(t===null)return d`<div class="dev"><button type="button" class="link x" data-act="pair" ?disabled=${this.#o}
          @click=${()=>this.#E()}>${ce}</button><span></span></div>${n}`;let s=Fn(t.until,this.state?.exposure??null,Ht),r=t.size+8;return d`<div class="dev"><span>${ce}</span>
        <button type="button" class="link" data-act="close" @click=${()=>this.#R(null)}>Close</button></div>
      <div class=${t.size?"pair":"pair bare"} data-part="pair">
        ${t.size?d`<svg viewBox="-4 -4 ${r} ${r}" role="img" aria-label="Pairing code"
            shape-rendering="crispEdges">
          <rect x="-4" y="-4" width=${r} height=${r} fill="#ffffff"></rect><!-- colour-fixed: scanners need dark on light -->
          <path d=${t.path} fill="#000000"></path><!-- colour-fixed: scanners need dark on light --></svg>`:h}
        <div>
          ${t.size?h:d`<p data-line="too-long">${Mn}</p><p><code>${t.url}</code></p>`}
          <p data-line="scan"><b>${s.lead}</b> ${s.rest}</p>
          <p data-line="then">${Pn}</p>
          <p>${this.#h?d`<span data-line="copied">Copied</span>`:d`<button type="button" class="link" data-act="copy-link" @click=${()=>this.#W(t.url)}
              >${Ln}</button>`}</p>
        </div>
      </div>${n}`}#L(){return d`<div class="act" data-part="activity"><span>${In}</span>
        <button type="button" class="link" aria-expanded=${String(this.#l)} @click=${()=>this.#H()}
          >${this.#l?"Hide":"Show"}</button></div>
      ${this.#g!==null?d`<p class="dim" data-line="log-failed">${this.#g}</p>`:h}
      ${this.#l&&this.#g===null&&this.#m!==null?this.#I(this.#m):h}`}#I(t){let n=Vn(this.#y,this.#t??[],Ht);return t.length===0&&n.length===0?d`<p class="dim" data-line="no-activity">${Hn}</p>`:d`<ul class="log" data-part="log">
      ${n.map(s=>d`<li data-line="signins">${s}</li>`)}
      ${t.map(s=>d`<li data-line="row">${Os(s.at)} <b>${s.kind}</b> <code>${s.detail}</code></li>`)}
    </ul>`}async#$(){let t=await It("ui","api/gateway/devices");if(t.status===200&&Array.isArray(t.data?.devices)){let n=t.data.devices;if(this.#e!==null){let s=Wn(n,this.#r);s!==null&&this.#R(Bn(s.name))}this.#t=n,this.#c=null}else this.#c=J(t.status,t.data,"reading the phones");this.requestUpdate()}async#w(){let t=await It("ui","api/gateway/log");t.status===200&&Array.isArray(t.data?.rows)&&Array.isArray(t.data?.signins)?(this.#m=t.data.rows,this.#y=new Map(t.data.signins.map(n=>[n.device,n.at])),this.#g=null):this.#g=J(t.status,t.data,"reading the activity"),this.requestUpdate()}#H(){this.#l=!this.#l,this.#l||(this.#g=null),this.requestUpdate(),this.#l&&this.#w()}#E(){this.#d=null,this.#u=!1,this.requestUpdate(),this.#k(!0)}async#K(){this.#u=!0,this.#o=!0,this.#d=null,this.requestUpdate();let t=await It("ui","api/gateway/pair",{});this.#o=!1;let n=t.data?.url;if(t.status!==200||typeof n!="string"){this.#d={text:J(t.status,t.data,"pairing"),tone:"fail"},this.requestUpdate(),this.#k(!1);return}if(!this.pairing)return;let s=typeof t.data?.until=="number"?t.data.until:Date.now()/1e3+120,r="",o=0;try{let l=Zn(n);r=Xn(l),o=l.size}catch{}this.#r=new Set((this.#t??[]).map(l=>l.id)),this.#e={url:n,path:r,size:o,until:s},this.#_(),this.requestUpdate()}#R(t){this.#e=null,this.#S(),this.#d=t!==null?{text:t,tone:""}:null,this.requestUpdate(),this.#k(!1)}#k(t){this.dispatchEvent(new CustomEvent("phone-pair",{detail:{open:t}}))}#_(){this.#S(),this.#b=setInterval(()=>{let t=this.#e;t===null?this.#S():Date.now()>t.until*1e3?this.#R(On):this.#$()},3e3)}#S(){this.#b!==null&&clearInterval(this.#b),this.#b=null}#W(t){navigator.clipboard?.writeText(t).catch(()=>{}),this.#h=!0,this.#x!==null&&clearTimeout(this.#x),this.#x=setTimeout(()=>{this.#x=null,this.#h=!1,this.requestUpdate()},Ms),this.requestUpdate()}#D(t){this.#f=t,this.#n=null,this.#i=null,this.requestUpdate()}#B(){this.#f=null,this.#n=null,this.requestUpdate()}async#C(t){this.#a=!0,this.#n=null,this.requestUpdate();let n=await It("ui","api/gateway/revoke",{id:t.id});this.#a=!1,n.status===200?(this.#f=null,this.#i=Kn(t)):this.#n=J(n.status,n.data,"revoking"),this.requestUpdate(),await this.#$(),this.#l&&await this.#w()}};customElements.get(Qn)||customElements.define(Qn,me);var E="moxi";var Ps="gateway.",Ls="applies now",Is={"applies at next start":"Applies at the next start.","turns the daemon on or off now":"Turns its daemon on or off."},be="Locked for this run of the shell.",ei="an absolute path",Hs=80,Ds=24,Us=5;function ni(i){if(typeof i=="string")try{return JSON.parse(i)}catch{return}}function $(i){return ni(i.json)}function Z(i){return ni(i.default_json)}function y(i){return typeof i=="string"&&i!==""?i:null}function pt(i,e){return i==="ui"&&e.name.startsWith(Ps)}function ye(i){return y(i.table_title)!==null}function ii(i){return y(i.table_error)!==null}function $e(i){let e=i.install;return e!==null&&typeof e=="object"&&typeof e.question=="string"}function si(i,e){return ht(i,e).filter($e)}var ri="Install choices",oi="Asked once when the module is installed. One not answered yet shows the suggested answer until you confirm it or pick the other.";function ai(i){let e=i.question.trim();return`${e.charAt(0).toUpperCase()}${e.slice(1)}?`}function li(i,e){return`Not answered yet · now ${e?"on":"off"} · suggested ${i.suggested?"on":"off"}`}function ui(i,e){if(i===0)return"Not answered: no answer from the shell, so the answer may not be written.";if(i===403)return"Not answered: this browser is signed out.";let t=e!==null&&typeof e=="object"?e:{},n=t.refused??t.conflict??t.error;return`Not answered: ${typeof n=="string"&&n!==""?n.replace(/\.$/,""):`the shell answered ${i}`}.`}function W(i){let e=Array.isArray(i.keys)?i.keys:[];return i.error===null?e:e.filter(ye)}function di(i,e){return i.readonly===!0&&!ye(e)}function L(i,e,t){return e.filter(n=>typeof n?.name=="string"&&n.needs_absent!==!0&&!y(n.elsewhere)&&!ii(n)&&(t||!pt(i,n)))}function ht(i,e){return L(i,e,!1)}function we(i,e){let t=Number.isInteger(i.count)?i.count:ht(i.module,i.keys).length;return e?t+L(i.module,i.keys,!0).filter(n=>pt(i.module,n)).length:t}function Dt(i,e){return L(i.module,W(i),e).filter(t=>t.changed===!0).length}function B(i){let e=[...new Set(i.filter(t=>t!==E&&t!=="ui"))].sort();return[E,...i.includes("ui")?["ui"]:[],...e]}function ci(i,e,t){let n=0;for(let s of new Set(i)){let r=e.get(s);if(r===void 0)return null;n+=Dt(r,t)}return n}function ct(i){return i.length<=1?i.join(""):`${i.slice(0,-1).join(", ")} and ${i[i.length-1]}`}function xe(i){if(typeof i=="string")return i;if(i!==null&&typeof i=="object"&&!Array.isArray(i)){let e=i.name;if(typeof e=="string"&&e!=="")return e}return JSON.stringify(i)??String(i)}function X(i,e){if(e==null||e==="")return"not set";if(typeof e=="boolean")return e?"on":"off";if(typeof e=="number")return String(e);if(typeof e=="string"){let t=(i.choices??[]).find(n=>n?.value===e);return t?t.words:e}if(Array.isArray(e))return e.length===0?"none":ct(e.map(xe));if(typeof e=="object"){let t=Object.entries(e);if(i.switch_table===!0){let n=t.filter(([,s])=>s===!0).map(([s])=>s);return n.length===0?"none":ct(n)}return t.length===0?"none":t.map(([n,s])=>`${n} = ${xe(s)}`).join(", ")}return String(e)}function I(i){return y(i.label)??i.name}function pi(i){if(typeof i!="string"||i===""||i===Ls)return null;let e=Is[i];if(e)return e;let t=i.replaceAll("`","");return`${t[0].toUpperCase()}${t.slice(1)}${/[.!?]$/.test(t)?"":"."}`}function ve(i){let e=i.terminal;return e&&typeof e.on=="string"&&typeof e.off=="string"?e:null}function zs(i){return i.map(e=>typeof e=="string"?e:xe(e))}function ti(i){return i!==null&&typeof i=="object"&&!Array.isArray(i)}function qs(i){let e=[];for(let t of i)for(let n of Object.keys(t))e.includes(n)||e.push(n);return e}function js(i,e){let t=Array.isArray(i.values)?i.values.filter(o=>typeof o=="string"):[],n=new Map((i.choices??[]).map(o=>[o.value,o.words])),s=t.map(o=>({value:o,words:n.get(o)??o})),r=typeof e=="string"?e:"";return r!==""&&!t.includes(r)&&s.push({value:r,words:n.get(r)??r}),{kind:i.pick===!0||t.length>=Us?"pick":"choices",options:s,selected:r}}function Ks(i,e){let t=Array.isArray(e)?e:[],n=Z(i),s=t.length>0?t:Array.isArray(n)?n:[];if(s.length>0&&s.every(ti))return{kind:"rows",columns:qs(s),rows:t.filter(ti).map(o=>({...o}))};let r=zs(t);return r.every(o=>o.length<=Ds&&!/\s/.test(o))?{kind:"names",items:r}:{kind:"lines",items:r,first:r[0]??""}}function Ws(i){let e=$(i);if(ve(i)||i.clear_only===!0)return{kind:"word",text:X(i,e)};if(i.switch_table===!0)return{kind:"switches",toggles:(Array.isArray(i.entries)?i.entries:[]).filter(n=>typeof n?.key=="string").map(n=>({key:n.key,label:n.name||n.key,on:n.value===!0,line:pi(n.mark),locked:n.locked===!0}))};switch(i.type){case"bool":return{kind:"switch",on:e===!0};case"enum":return js(i,e);case"int":case"float":return{kind:"number",text:typeof e=="number"||typeof e=="string"?String(e):"",unit:y(i.unit),whole:i.type==="int"};case"list":return Ks(i,e);case"table":return{kind:"toml",text:typeof i.value=="string"?i.value:""};default:{let t=typeof e=="string"?e:typeof i.value=="string"?i.value:"";return t.length>Hs||/[\r\n]/.test(t)?{kind:"long",text:t,first:t.split(/\r?\n/)[0]}:{kind:"text",text:t,path:i.type==="path"}}}}function ke(i){let e=[],t=y(i.label)?y(i.line):y(i.line)??y(i.doc);t&&e.push(t);let n=pi(i.mark);return n&&e.push(n),i.source==="env"&&y(i.env)&&e.push(`Set by ${i.env} in the shell's environment, which wins over the file.`),i.switch_table===!0&&i.declarations==="unavailable"&&y(i.reason)&&e.push(i.reason),i.locked===!0&&i.switch_table!==!0&&e.push(be),e}function Bs(i){return i.changed!==!0?null:{words:X(i,Z(i)),reset:i.source==="file"&&i.locked!==!0&&ve(i)===null}}function Fs(i){let e=ve(i);return e?$(i)===!0?{lead:"Turned off at the terminal:",command:e.off}:{lead:"Turned on at the terminal:",command:e.on}:null}function Se(i){return{name:i.name,label:I(i),labelled:y(i.label)!==null,control:Ws(i),lines:ke(i),terminal:Fs(i),defaults:Bs(i),locked:i.locked===!0&&i.switch_table!==!0,refused:y(i.refused),warning:y(i.warning)}}function hi(i){if(!i.some(t=>t.common===!0))return{first:[...i],more:null};let e=i.filter(t=>t.common!==!0);return{first:i.filter(t=>t.common===!0),more:e.length>0?e:null}}function fi(i){return i.filter(e=>!ye(e))}function Ut(i,e){let t=[];for(let n of i){let s=y(n.table_title);if(s===null||t.some(o=>o.title===s))continue;let r=ii(n);t.push({title:s,line:y(n.table_line),file:y(n.table_file),keys:r?[]:e.filter(o=>o.table_title===s),error:r?y(n.table_error):null,fix:r?y(n.table_fix):null})}return t}function mi(i){return i.file!==null?`${i.title} are kept in ${i.file}`:null}function gi(i){let e=[];for(let t of i){let n=y(t.group),s=e.find(r=>r.group===n);s?s.keys.push(t):e.push({group:n,keys:[t]})}return e}function xi(i){let e=[],t=[];for(let r of i){let o=y(r.group);o?e.includes(o)||e.push(o):t.push(I(r))}let n=[...e,...t].map(r=>r.toLowerCase()).join(", "),s=i.filter(r=>r.changed===!0).length;return{text:`${i.length} ${i.length===1?"setting":"settings"}: ${n}`,changed:s>0?`${s} changed`:null}}function bi(i,e,t){return B(i).map(n=>{let s=e.get(n),r=s!==void 0&&s.error!==null,o=s===void 0?0:Dt(s,t);return{module:n,changed:o>0?o:null,unreadable:r}})}function yi(i){if(i===void 0)return"reading";let e=Ut(i.keys,[]).length>0;return i.error!==null?e?"rows":"unreadable":ht(i.module,i.keys).length===0&&!e?"empty":"rows"}var $i="Nothing here can be changed on this page.",wi=400,Ae="Reading…";function vi(i,e){if(i===0)return"No answer from the shell, so the settings could not be read.";if(i===403)return"This browser is signed out.";let t=e!==null&&typeof e=="object"?e:{},n=t.refused??t.conflict??t.error;return typeof n=="string"&&n!==""?n:`The shell answered ${i} for the settings.`}function ki(i){return`${i.module}'s settings can't be read: ${i.error??""}`}var Ee=4,Ai="names, keys, descriptions and values",Ei="Search reads every installed module's settings. Pick a module at the left to see all of its settings.",ft=(i,e)=>`${i} ${e}${i===1?"":"s"}`,Vs=0,Gs=1,Js=2;function _e(i){return typeof i=="string"?i.toLowerCase():""}function Si(i,e){return _e(I(i)).includes(e)?Vs:_e(i.name).includes(e)?Gs:[...ke(i),X(i,$(i))].some(n=>_e(n).includes(e))?Js:null}function _i(i,e){let t=e.trim().toLowerCase();if(t==="")return[{text:i,hit:!1}];let n=[],s=i.toLowerCase(),r=0;for(let o=s.indexOf(t);o>=0;o=s.indexOf(t,r))o>r&&n.push({text:i.slice(r,o),hit:!1}),n.push({text:i.slice(o,o+t.length),hit:!0}),r=o+t.length;return r<i.length&&n.push({text:i.slice(r),hit:!1}),n}function Ti(i,e){let t=[...new Set(i)].filter(n=>!e.has(n)).length;return t===0?null:`still reading ${ft(t,"module")}`}function Ri(i,e,t,n,s=new Set){let r=i.trim().toLowerCase(),o=[],l=[],a=0;for(let c of B(e)){let p=t.get(c);if(!p)continue;let m=W(p);for(let g of m){let b=typeof g.elsewhere=="string"?g.elsewhere:"";b!==""&&Si(g,r)!==null&&!l.includes(b)&&l.push(b)}let f=L(c,m,n).map((g,b)=>({key:g,i:b,rank:Si(g,r)})).filter(g=>g.rank!==null).sort((g,b)=>g.rank-b.rank||g.i-b.i).map(g=>g.key);if(f.length===0)continue;a+=f.length;let x=s.has(c)||f.length<=Ee;o.push({module:c,tally:`${f.length} of ${we(p,n)}`,keys:x?f:f.slice(0,Ee),more:x?null:`${f.length-Ee} more in ${c} · Show them`})}let u=Ti(e,t);return{count:`${ft(a,"setting")} in ${ft(o.length,"module")}`,groups:o,elsewhere:l,none:a===0&&u===null?`No setting matches “${i.trim()}”`:null,reading:u}}function Ci(i,e,t,n){let s=[],r=0;for(let o of B(i)){let l=e.get(o);if(!l)continue;let a=L(o,W(l),t).filter(u=>u.changed===!0);a.length!==0&&(r+=a.length,s.push({module:o,tally:`${Dt(l,t)} of ${we(l,t)}`,keys:a,more:null}))}return{count:`${ft(r,"setting")} changed from the default, in ${ft(s.length,"module")}`,back:`Back to ${n}`,groups:s,reading:Ti(i,e)}}var Ni="changed";function Te(i,e){let t=i.replace(/^\/+|\/+$/g,"").split("/").filter(Boolean),n={view:"module",module:E,more:!1,pair:!1,missing:null};if(t[0]!=="settings"||t.length===1)return n;let s=t[1],r=t[2]??null;return e.includes(s)?{...n,module:s,more:r==="more",pair:r==="pair"&&s==="ui"}:s===Ni&&t.length===2?{...n,view:"changed"}:{...n,missing:`${s} has no settings here.`}}function zt(i){return i.view==="changed"?`settings/${Ni}`:i.module===E&&!i.more?"settings":i.pair&&i.module==="ui"?`settings/${"ui"}/pair`:`settings/${i.module}${i.more?"/more":""}`}function M(i,e){if(i===e)return!0;if(Array.isArray(i)||Array.isArray(e))return Array.isArray(i)&&Array.isArray(e)&&i.length===e.length&&i.every((t,n)=>M(t,e[n]));if(i!==null&&e!==null&&typeof i=="object"&&typeof e=="object"){let t=i,n=e,s=Object.keys(t);return s.length===Object.keys(n).length&&s.every(r=>r in n&&M(t[r],n[r]))}return!1}function Ce(i){try{return JSON.parse(i)}catch{return}}function Kt(i){let e=i.trim(),t=Number(e);return e!==""&&Number.isFinite(t)?t:i}function Q(i,e){let t=0;for(let n of i){if(n.name===e)return{key:n,entry:null,value:$(n),position:t};if(n.switch_table===!0&&e.startsWith(`${n.name}.`)){let s=Array.isArray(n.entries)?n.entries:[],r=s.findIndex(o=>o?.key===e);if(r>=0)return{key:n,entry:s[r].name,value:s[r].value===!0,position:t+r/1e3}}t+=1}return null}function mt(i,e){let t=Q(i,e);return t?t.entry===null?I(t.key):`${I(t.key)} ${t.entry}`:e}function Ne(i,e,t){let n=Q(i,e);return!n||n.entry!==null?typeof t=="boolean"?t?"on":"off":String(t):X(n.key,t)}function qt(i){return typeof i=="string"?i:JSON.stringify(i)}function Oi(i,e){let t=i.hurts;if(!t||e.name!==i.name)return[];let n=I(i),s=$(i),r={name:i.name,confirm:t.confirm,says:t.says};if(i.type==="bool"){let o=t.when==="on";if((t.when==="on"||t.when==="off")&&e.value===o&&s!==o){let l=o?"Turn on":"Turn off";return[{...r,act:l,item:null,ask:`${l} ${n}?`}]}return[]}if(i.type==="list"){let o=Array.isArray(e.value)?e.value:[],l=Array.isArray(s)?s:[];if(t.when==="add")return o.filter(a=>!l.some(u=>M(u,a))).map(a=>({...r,act:"Add",item:qt(a),ask:`Add ${qt(a)} to ${n}?`}));if(t.when==="remove")return l.filter(a=>!o.some(u=>M(u,a))).map(a=>({...r,act:"Remove",item:qt(a),ask:`Remove ${qt(a)} from ${n}?`}))}return[]}function Pi(i,e){let t=i.hurts;return!t||t.stays!==!0||i.type!=="bool"?!1:t.when==="on"&&e===!0||t.when==="off"&&e===!1}var Ys="Nothing else in this save can hurt.";function Wt(i,e){let t=e.flatMap(s=>{let r=Q(i,s.name);return r&&r.entry===null?Oi(r.key,s):[]});if(t.length===0)return null;let n=[...new Set(t.map(s=>s.act))];return{asks:t.map(s=>({ask:s.ask,confirm:s.confirm})),rest:Ys,button:n.length===1?`${n[0]} and save`:"Save anyway",back:"Go back"}}function Me(i,e,t){return Wt(i,[{name:e,value:t,reset:!1,was:""}])}var jt=class{constructor(){this.held=new Map;this.notes=new Map}module(e){let t=this.held.get(e);return t||this.held.set(e,t=new Map),t}put(e,t){this.module(e).set(t.name,t),this.notes.get(e)?.delete(t.name)}edit(e,t,n){M(n,$(t))?this.undo(e,t.name):this.put(e,{name:t.name,value:n,reset:!1,was:t.json??"null"})}editEntry(e,t,n,s){let r=(Array.isArray(t.entries)?t.entries:[]).find(a=>a?.name===n),o=r?.value===!0,l=r?.key??`${t.name}.${n}`;s===o?this.undo(e,l):this.put(e,{name:l,value:s,reset:!1,was:JSON.stringify(o)})}reset(e,t){this.put(e,{name:t.name,value:Z(t),reset:!0,was:t.json??"null"})}undo(e,t){this.held.get(e)?.delete(t),this.notes.get(e)?.delete(t)}discard(e){this.held.delete(e),this.notes.delete(e)}changeOf(e,t){return this.held.get(e)?.get(t)}noteOf(e,t){return this.notes.get(e)?.get(t)}changes(e,t=[]){let n=[...this.held.get(e)?.values()??[]],s=r=>Q(t,r)?.position??Number.MAX_SAFE_INTEGER;return n.map((r,o)=>({change:r,i:o})).sort((r,o)=>s(r.change.name)-s(o.change.name)||r.i-o.i).map(({change:r})=>r)}count(e){return this.held.get(e)?.size??0}modules(){return[...this.held].filter(([,e])=>e.size>0).map(([e])=>e)}total(){return this.modules().reduce((e,t)=>e+this.count(t),0)}body(e,t){let n=this.changes(e,t);return{module:e,keys:n.map(s=>s.name),values:n.map(s=>s.reset?"":JSON.stringify(s.value??null)),resets:n.map(s=>s.reset),was:n.map(s=>s.was)}}refresh(e,t){for(let n of[...this.held.get(e)?.values()??[]]){let s=Q(t,n.name);if(s&&!M(s.value,Ce(n.was))){if(!n.reset&&M(s.value,n.value)){this.undo(e,n.name);continue}n.was=JSON.stringify(s.value??null),this.note(e,n.name,{text:Ii(Ne(t,n.name,s.value)),copy:null,still:!1})}}}note(e,t,n){let s=this.notes.get(e);s||this.notes.set(e,s=new Map),s.set(t,n)}answer(e,t,n){for(let s of n){let r=this.changeOf(e,s.key),o=tr(e,t,s);Zs(s)?(this.held.get(e)?.delete(s.key),this.notes.get(e)?.delete(s.key)):r&&s.outcome==="moved"&&typeof s.problem=="string"&&(r.was=s.problem),o&&this.note(e,s.key,o)}}heldLine(e,t,n){let s=this.changeOf(e,n);if(!s)return null;let r=Ne(t,n,Ce(s.was));if(this.noteOf(e,n)?.still)return{text:`still ${r}`,hurts:!1};let o=Q(t,n),l=o&&o.entry===null?Oi(o.key,s):[];return l.length>0?{text:`not saved · ${l[0].says}`,hurts:!0}:{text:`not saved · was ${r}`,hurts:!1}}};function Bt(i,e,t){if(t.switch_table===!0){let r=Array.isArray(t.entries)?t.entries:[];return r.some(o=>i.changeOf(e,o?.key)!==void 0)?{...t,entries:r.map(o=>{let l=i.changeOf(e,o?.key);return l===void 0?o:{...o,value:l.value===!0}})}:t}let n=i.changeOf(e,t.name);if(n===void 0)return t;let s={...t,json:JSON.stringify(n.value??null)};return t.type==="table"&&(n.reset?s.value=t.default??"":typeof n.value=="string"&&(s.value=n.value)),s}function gt(i){return i.outcome==="saved"||i.outcome==="unchanged"||i.outcome==="failed"&&i.finished!==!1&&typeof i.warning=="string"}function Zs(i){return gt(i)||i.outcome==="failed"&&i.finished===!1}function Li(i){return i.every(e=>e.outcome==="saved"||e.outcome==="unchanged")}function Re(i){let e=i.trim().replace(/[.\s]+$/,"");return e===""?"":`${e[0].toUpperCase()}${e.slice(1)}.`}function Ii(i){return`Not saved: it changed since this page read it, to ${i}. Save again to write yours.`}var Xs="The settings file was busy. Save again.",Qs="May not be saved: moxi config did not finish. The row shows what the file holds now.";function tr(i,e,t){switch(t.outcome){case"saved":case"unchanged":{let n=(Array.isArray(t.lines)?t.lines:[]).filter(s=>s.trim()!=="");return n.length>0?{text:n.join(" "),copy:null,still:!1}:null}case"refused":return{text:["Not saved.",Re(t.problem??""),Re(t.fix??"")].filter(Boolean).join(" "),copy:null,still:!0};case"moved":{let n=typeof t.problem=="string"?Ce(t.problem):void 0;return{text:Ii(Ne(e,t.key,n)),copy:null,still:!1}}case"busy":return{text:Xs,copy:null,still:!1};default:if(t.finished===!1)return{text:Qs,copy:null,still:!1};if(typeof t.warning=="string"){let n=`moxi install ${i}`;return{text:`${mt(e,t.key)} is saved, and applying its daemons failed. Run ${n}.`,copy:n,still:!1}}return{text:["Not saved.",Re(t.problem??"")].filter(Boolean).join(" "),copy:null,still:!0}}}function er(i){let e=(i??"applies now").replaceAll("`","");if(e==="applies at next start")return["applies at the next start","apply at the next start"];if(e==="turns the daemon on or off now")return["turns its daemon on or off now","turn their daemons on or off now"];let t=e.replace(/^applies\b/,"apply").replace(/^turns\b/,"turn").replace(/^starts\b/,"start");return[e,t]}function Oe(i,e){return e.clock(i)}function Pe(i,e,t){let n=l=>mt(i,l.key),s=e.filter(l=>!gt(l));if(s.length===0){let l=new Map;for(let u of e){let c=u.mark??"applies now";l.set(c,[...l.get(c)??[],n(u)])}let a=[...l].map(([u,c])=>{let[p,m]=er(u);return`${ct(c)} ${c.length===1?p:m}`});return[`Saved ${t}`,...a].join(" · ")}let r=s.every(l=>l.outcome==="refused"),o=s.length===1?`${n(s[0])} was ${r?"refused":"not saved"}: it says why beside the field`:`${ct(s.map(n))} were ${r?"refused":"not saved"}: each says why beside its field`;return`${e.length-s.length} of ${e.length} saved at ${t} · ${o}`}function Hi(i){return i===0?"No answer from the shell; nothing may have been saved.":i===403?"This browser is signed out.":`The shell answered ${i}.`}function Di(i,e,t){return t?`Saving ${e.length}…`:e.length===0?"Nothing to save":`${e.length} not saved · ${e.map(n=>mt(i,n.name)).join(", ")}`}var Mi=(i,e)=>`${i} ${e}${i===1?"":"s"}`;function Ui(i,e,t){let n=i.modules();if(n.length===0)return null;let s=i.total();return n.length===1&&n[0]===e?{lines:[`Leave Settings with ${Mi(s,"change")} in ${e} not saved? ${t(e).join(", ")}.`],buttons:["Stay","Leave without saving","Save and leave"]}:{lines:[`Leave Settings with ${Mi(s,"change")} not saved?`,...n.map(r=>`${i.count(r)} in ${r}: ${t(r).join(", ")}.`),"Save writes one module at a time."],buttons:["Leave without saving","Stay"]}}var nr="12-hour",ir="24-hour";var sr=/^[A-Za-z0-9_+/-]{1,64}$/;function zi(i){return typeof i=="string"&&sr.test(i)?i:null}function qi(i){return i===nr||i===ir?i:null}var Wi="moxi-ui-settings",ur=2,dr=2e3,cr=["theme.mode","theme.palette"],pr=["time.zone","time.clock"],hr=["system","light","dark"];function Bi(){return{listed:null,sections:new Map,error:null,address:null,pending:new jt,said:new Map,query:"",showAll:new Set,gateway:null,gatewayError:null}}var bt=null,fr=T`
  :host { display: block; min-width: 0; max-width: 680px; margin: 0 auto; font-size: var(--moxi-font-size); }
  * { box-sizing: border-box; }
  p { margin: 0; overflow-wrap: anywhere; }
  code { font-family: var(--moxi-font-mono); }
  button { font: inherit; color: inherit; }
  :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
  .dim { color: var(--moxi-text-dim); }
  .link { padding: 0; border: 0; background: none; color: var(--moxi-text); cursor: pointer; }
  .link.dim { color: var(--moxi-text-dim); }
  .cols { display: grid; grid-template-columns: 96px minmax(0, 1fr); border-top: 1px solid var(--moxi-border);
          padding: 0 2px; }
  .mods { position: sticky; top: 8px; align-self: start; padding: 12px 12px 0 0; font-size: 14px; min-width: 0; }
  .mods a { display: flex; justify-content: space-between; align-items: baseline; gap: 6px; line-height: 28px;
            color: var(--moxi-text-dim); text-decoration: none; }
  .mods a[aria-current] { color: var(--moxi-text); }
  .mods a i { font-style: normal; font-size: 13px; color: var(--moxi-text-dim); font-variant-numeric: tabular-nums; }
  .mods .under { display: block; font-size: 12px; line-height: 16px; color: var(--moxi-text); margin: -5px 0 5px; }
  .mods .total { display: block; font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); margin-top: 10px;
                 padding-top: 10px; border-top: 1px solid var(--moxi-border); }
  .mods .error { font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); margin-top: 10px; }
  .pane { min-width: 0; padding-top: 5px; }
  .set { padding: 7px 0; }
  .set + .set { border-top: 1px solid var(--moxi-border); }
  .l1 { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; min-height: 28px;
        font-size: 14px; line-height: 20px; column-gap: 14px; row-gap: 4px; }
  .lb { min-width: 0; overflow-wrap: anywhere; }
  .key { font-size: 12px; line-height: 18px; color: var(--moxi-text-dim); margin-left: 10px; cursor: copy; }
  .key.own { font-size: 14px; line-height: 20px; color: var(--moxi-text); margin-left: 0; }
  .copied { font-size: 12px; margin-left: 8px; }
  .l2 { display: flex; flex-wrap: wrap; justify-content: space-between; column-gap: 18px; font-size: 13px;
        line-height: 18px; color: var(--moxi-text-dim); margin-top: -1px; }
  .l2 .said { max-width: 440px; flex: 0 1 auto; min-width: 0; overflow-wrap: anywhere; }
  .l2 .nt { margin-left: auto; }
  .l2 code { font-family: var(--moxi-font-mono); color: var(--moxi-text); font-size: 12px; overflow-wrap: anywhere; }
  .ctl { display: inline-flex; flex-wrap: wrap; align-items: center; gap: 8px; min-width: 0; }
  .fld { border: 1px solid var(--moxi-border); border-radius: var(--moxi-radius); padding: 3px 9px; font: inherit;
         font-size: 14px; line-height: 20px; background: none; color: var(--moxi-text); }
  .fld.num { width: 88px; text-align: right; font-variant-numeric: tabular-nums; }
  .fld.txt { width: 190px; max-width: 100%; }
  .fld:disabled, button:disabled { opacity: 0.6; cursor: not-allowed; }
  select.fld { text-align: left; }
  .pick { position: relative; display: inline-flex; align-items: center; }
  .pick select.fld { appearance: none; padding: 3px 20px 3px 9px; text-align: right;
                     text-align-last: right; cursor: pointer; }
  .pick .caret { position: absolute; right: 6px; font-size: 12px; line-height: 1; color: var(--moxi-text-dim);
                 pointer-events: none; }
  .unit { color: var(--moxi-text-dim); font-size: 13px; }
  .tri { display: inline-flex; flex-wrap: wrap; font-size: 13px; line-height: 1; }
  .tri button { padding: 5px 7px; border: 1px solid transparent; border-radius: var(--moxi-radius); background: none;
                color: var(--moxi-text-dim); cursor: pointer; }
  .tri button[aria-checked="true"] { color: var(--moxi-text); border-color: var(--moxi-border-strong); }
  .sw { display: inline-block; position: relative; width: 26px; height: 14px; padding: 0; border-radius: 7px;
        border: 1px solid var(--moxi-text-dim); background: none; cursor: pointer; vertical-align: -2px; }
  .sw::after { content: ""; position: absolute; top: 2px; left: 2px; width: 8px; height: 8px; border-radius: 50%;
               background: var(--moxi-text-dim); }
  .sw[aria-checked="true"] { background: var(--moxi-text); border-color: var(--moxi-text); }
  .sw[aria-checked="true"]::after { left: 14px; background: var(--moxi-bg); }
  .toks { display: inline-flex; flex-wrap: wrap; align-items: center; gap: 6px; font-size: 13px; }
  .tok { padding: 4px 7px; border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius); }
  .wide { display: block; border: 1px solid var(--moxi-border); border-radius: var(--moxi-radius); padding: 5px 9px;
          font-size: 13px; line-height: 18px; margin: 3px 0 2px; overflow-wrap: anywhere; }
  .entries { display: grid; gap: 0; padding: 2px 0 2px 16px; }
  .entry { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; column-gap: 14px;
           font-size: 14px; line-height: 20px; min-height: 26px; padding: 3px 0; }
  .entries .entry + .entry { border-top: 1px solid var(--moxi-border); }
  .entry .l2 { flex-basis: 100%; }
  .table { display: grid; column-gap: 8px; row-gap: 0; align-items: center; font-size: 13px; line-height: 18px;
           padding: 4px 0; overflow-x: auto; }
  .table .trow { grid-column: 1 / -1; display: grid; grid-template-columns: subgrid; align-items: center;
                 padding: 3px 0; }
  .table .trow:not(:last-child) { border-bottom: 1px solid var(--moxi-border); }
  .table .h { color: var(--moxi-text-dim); }
  .table .fld { font-size: 13px; padding: 3px 8px; min-width: 0; width: 100%; }
  .subh { font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); border-top: 1px solid var(--moxi-border);
          margin-top: 6px; padding: 11px 0 2px; }
  .pane > .subh:first-child { border-top: 0; margin-top: 0; padding-top: 7px; }
  .more { display: flex; flex-wrap: wrap; justify-content: space-between; column-gap: 14px;
          border-top: 1px solid var(--moxi-border); margin-top: 6px; padding: 11px 0 10px; font-size: 14px;
          line-height: 20px; color: var(--moxi-text-dim); }
  .more { align-items: baseline; }
  .more > span { flex: 1 1 0; min-width: 0; }
  .more b { font-weight: 400; color: var(--moxi-text); margin-right: 10px; }
  .more[data-open] + .subh { border-top: 0; margin-top: 0; padding-top: 0; }
  .note { font-size: 14px; line-height: 20px; color: var(--moxi-text-dim); padding: 12px 0; }
  .unreadable { display: grid; gap: 6px; padding: 12px 0; font-size: 14px; line-height: 20px; }
  .unreadable .fix { color: var(--moxi-text-dim); }
  .unreadable code { color: var(--moxi-text); overflow-wrap: anywhere; }
  .foot { display: flex; flex-wrap: wrap; justify-content: space-between; column-gap: 18px; font-size: 13px;
          line-height: 18px; color: var(--moxi-text-dim); border-top: 1px solid var(--moxi-border); margin-top: 6px;
          padding: 12px 0 28px; }
  .foot .files { display: grid; min-width: 0; }
  .foot .file { overflow-wrap: anywhere; min-width: 0; }
  .tblh { font-size: 14px; line-height: 20px; color: var(--moxi-text); border-top: 1px solid var(--moxi-border);
          margin-top: 6px; padding: 11px 0 2px; }
  .tbll { font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); padding-bottom: 2px; }
  .tbl .unreadable { padding-top: 6px; }
  .inst { padding-bottom: 6px; }
  .inst .tbll { padding-bottom: 4px; }
  .ask { padding: 6px 0 2px; }
  .ask + .ask { border-top: 1px solid var(--moxi-border); }
  .ask .q { margin: 0; font-size: 14px; line-height: 20px; color: var(--moxi-text); overflow-wrap: anywhere; }
  .ask .set { padding-top: 2px; }
  .ask .acts { display: inline-flex; align-items: center; column-gap: 10px; }
  .foot a { color: var(--moxi-text); text-decoration: none; }
  .foot.after { border-top: 0; margin-top: 0; }
  .set.un .lb { font-weight: 600; }
  .set.un .lb .key { font-weight: 400; }
  .set.un .fld { border-color: var(--moxi-border-strong); }
  .set.dg .lb, .l2 .w { color: var(--moxi-danger); }
  .set.dg .lb .key { color: var(--moxi-text-dim); }
  .set.dg .sw[aria-checked="true"] { background: var(--moxi-danger); border-color: var(--moxi-danger); }
  .l2 b { font-weight: 600; color: var(--moxi-text); }
  .l2 .w b { color: var(--moxi-danger); }
  .entry.un > span:first-child { font-weight: 600; }
  .mods a.u { font-weight: 600; color: var(--moxi-text); }
  .tok { display: inline-flex; align-items: center; gap: 4px; }
  .tok .link { color: var(--moxi-text-dim); font-size: 12px; line-height: 1; }
  .fld.add { width: 120px; font-size: 13px; padding: 3px 7px; text-align: left; }
  textarea.fld { display: block; width: 100%; min-height: 5rem; margin: 3px 0 2px; font-family: var(--moxi-font-mono);
                 font-size: 13px; line-height: 18px; resize: vertical; }
  .items { display: grid; gap: 4px; margin: 3px 0 2px; }
  .items .item { display: flex; align-items: center; gap: 8px; }
  .items .item + .item { border-top: 1px solid var(--moxi-border); padding-top: 4px; }
  .items .fld { flex: 1 1 auto; min-width: 0; font-size: 13px; }
  .save { position: sticky; bottom: 0; z-index: 1; display: flex; flex-wrap: wrap; justify-content: space-between;
          align-items: center; gap: 8px 18px; border-top: 1px solid var(--moxi-border); margin-top: 6px; padding: 12px 0;
          font-size: 14px; line-height: 20px; color: var(--moxi-text-dim); background: var(--moxi-bg); }
  .save.conf { align-items: flex-start; }
  .save .msg { flex: 1 1 240px; min-width: 0; overflow-wrap: anywhere; }
  .save .msg b { font-weight: 600; color: var(--moxi-text); }
  .save .msg b.w { color: var(--moxi-danger); }
  .save .msg span { display: block; }
  .save .btns { display: flex; flex-wrap: wrap; align-items: center; gap: 18px; flex: none; }
  .btn { font-weight: 600; font-size: 14px; line-height: 1; border: 1px solid var(--moxi-border);
         border-radius: var(--moxi-radius); padding: 8px 16px; background: none; color: var(--moxi-text-dim);
         cursor: pointer; }
  .btn.acc { background: var(--moxi-accent); border-color: var(--moxi-accent); color: var(--moxi-on-accent); }
  .btn.wn { color: var(--moxi-danger); border-color: var(--moxi-danger); }
  .btn.stay { color: var(--moxi-text); }
  .missing { font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); padding-bottom: 28px; }
  .failed { display: grid; gap: var(--moxi-gap); justify-items: start; padding: 12px 0; }
  .failed button { padding: 2px 10px; border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius);
                   background: none; cursor: pointer; }
  .find { display: flex; align-items: center; gap: 12px; border: 1px solid var(--moxi-border);
          border-radius: var(--moxi-radius-lg); padding: 10px 14px; margin-bottom: 16px; font-size: 15px; line-height: 22px; }
  .find:focus-within { border-color: var(--moxi-border-strong); }
  .find input { flex: 1 1 auto; min-width: 0; border: 0; padding: 0; background: none; font: inherit; color: var(--moxi-text); }
  .find input::placeholder { color: var(--moxi-text-dim); }
  .find input:focus-visible { outline: none; }
  .find .link { font-size: 14px; }
  .resh { display: flex; flex-wrap: wrap; justify-content: space-between; column-gap: 18px; margin-top: -6px;
          padding: 0 2px 10px; font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); }
  .resh a { color: var(--moxi-text); text-decoration: none; }
  .cols.res .mods { position: static; padding-top: 12px; line-height: 20px; color: var(--moxi-text-dim); }
  .cols.res .mods a { display: block; line-height: 20px; color: var(--moxi-text-dim); }
  .cols.res .mods small { display: block; font-size: 12px; line-height: 16px; }
  .cols.res .pane { padding-bottom: 5px; }
  .cols.res .ln { border-top: 1px solid var(--moxi-border); }
  .cols.res .save { margin-bottom: 6px; }
  .morein { font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); padding: 4px 0 8px; }
  .help { max-width: 440px; padding-top: 10px; font-size: 13px; line-height: 18px; }
  .aside { font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); border-top: 1px solid var(--moxi-border);
           padding: 10px 2px 0; }
  .help ~ .aside { max-width: 440px; border-top: 0; padding: 8px 0 0; }
  .hit { color: var(--moxi-text); text-decoration: underline; text-decoration-color: var(--moxi-text-dim);
         text-underline-offset: 3px; }
  /* On a wide page a row's control keeps its label's first line in any face: the label
     and key take the width left beside it and wrap there. */
  @media not all and (max-width: 720px) {
    .l1 { flex-wrap: nowrap; align-items: flex-start; }
    .lb { flex: 1 1 auto; padding-top: 4px; }
    .ctl { flex: none; max-width: 60%; min-height: 28px; }
  }
  @media (max-width: 720px) {
    .cols { grid-template-columns: minmax(0, 1fr); }
    .cols.res .mods { display: flex; column-gap: 10px; align-items: baseline; border-bottom: 0; padding: 10px 0 0; }
    .cols.res .ln + .pane { border-top: 0; }
    .mods { position: static; display: flex; flex-wrap: wrap; column-gap: 14px; padding: 8px 0;
            border-bottom: 1px solid var(--moxi-border); }
    .mods a { line-height: 24px; }
    .mods .under { margin: 0; align-self: center; }
    .mods .total, .mods .error { flex-basis: 100%; margin-top: 4px; padding-top: 4px; }
  }
`;function mr(i){let e=i.replace(/^\/+|\/+$/g,"").split("/").filter(Boolean);return e[0]==="settings"&&e[1]?e[1]:E}var Le=class extends v{constructor(){super(...arguments);this.route="settings";this.#t=Bi();this.#c=null;this.#e=!1;this.#r=null;this.#u=null;this.#o=null;this.#d="";this.#f=0;this.#a=null;this.#n=null;this.#i=null;this.#l=null;this.#m=new Set;this.#y=null;this.#g=new Map;this.#h=null;this.#x=new Map;this.#b=null;this.#s=null;this.#v=new Map;this.#A=null;this.#P=()=>{document.visibilityState==="visible"&&this.#t.listed!==null&&this.#I()}}static{this.styles=fr}static{this.properties={route:{type:String}}}#t;#c;#e;#r;#u;#o;#d;#f;#a;#n;#i;#l;#m;#y;#g;#h;#x;#b;#s;#v;#A;#P;connectedCallback(){super.connectedCallback();let t=(this.getAttribute("route")??this.route??"settings").replace(/^\/+|\/+$/g,"");this.route=t,this.#d=location.pathname,document.addEventListener("visibilitychange",this.#P),this.#A=setInterval(()=>{let s=this.#t.address;s?.view==="module"&&s.module==="ui"&&this.#t.query.trim()===""&&this.#H()},3e4);let n=bt!==null&&bt.path===location.pathname?bt.held:null;if(bt=null,n!==null&&n.listed!==null){let s=n.address!==null&&zt(n.address)===t?n.address:null;this.#t={...n,address:s??Te(t,n.listed)},this.#N(),this.#I()}else this.#L()}disconnectedCallback(){super.disconnectedCallback(),document.removeEventListener("visibilitychange",this.#P);for(let n of[this.#r,this.#o])n!==null&&clearTimeout(n);this.#A!==null&&clearInterval(this.#A),this.#A=null;let t=this.#h;this.#h=null,t?.(),bt=location.pathname===this.#d?{path:this.#d,held:this.#t}:null}async#L(){if(this.#c=null,this.#K(),!await this.#w(mr(this.route)))return;let n=this.#t.listed??[];this.#t.address=Te(this.route,n),this.requestUpdate(),!(!this.#t.sections.has(this.#t.address.module)&&!await this.#w(this.#t.address.module))&&await this.#$(B(n).filter(s=>!this.#t.sections.has(s)))}async#I(){let t=this.#t.address?.module??E;if(!await this.#w(t))return;let n=this.#t.listed??[];await this.#$(B(n).filter(s=>s!==t))}async#$(t){let n=[...t],s=async()=>{for(let r=n.shift();r!==void 0;r=n.shift())if(!await this.#w(r))return};await Promise.all(Array.from({length:ur},s))}async#w(t){this.#f+=1;let[n]=await Promise.all([xt("ui",`api/settings?module=${encodeURIComponent(t)}`),t==="ui"?this.#H():null]);this.#f-=1;let s=n.data;if(n.status!==200||!Array.isArray(s?.sections)||!Array.isArray(s?.listed))return this.#t.listed===null&&(this.#c=vi(n.status,s)),this.requestUpdate(),!1;let r=s.listed.filter(o=>typeof o=="string");this.#t.listed=r,this.#t.error=typeof s.error=="string"&&s.error!==""?s.error:null;for(let o of s.sections)typeof o?.module=="string"&&(this.#t.sections.set(o.module,o),Array.isArray(o.keys)&&this.#t.pending.refresh(o.module,W(o)));for(let o of[...this.#t.sections.keys()])r.includes(o)||this.#t.sections.delete(o);return this.#N(),this.requestUpdate(),!0}async#H(){let t=await xt("ui","api/gateway/state"),n=t.status===200?Dn(t.data):null;this.#t.gateway=n,this.#t.gatewayError=n===null?Un(t.status,t.data):null,this.requestUpdate()}#E(){return this.#t.gateway?.installed===!0}#K(){this.#e=!1,this.#r!==null&&clearTimeout(this.#r),this.#r=setTimeout(()=>{this.#r=null,this.#e=!0,this.requestUpdate()},wi)}#R(){this.#t=Bi(),this.#N(),this.requestUpdate(),this.#L()}#k(t){this.#t.address=t,this.#t.query="",this.#t.showAll.clear(),this.#n=null,this.#s=null;try{ji("ui",zt(t)),this.#d=location.pathname}catch{}this.requestUpdate()}#_(t,n){t.button!==0||t.metaKey||t.ctrlKey||t.shiftKey||t.altKey||(t.preventDefault(),this.#k({view:"module",module:n,more:!1,pair:!1,missing:null}))}#S(t){t.button!==0||t.metaKey||t.ctrlKey||t.shiftKey||t.altKey||(t.preventDefault(),this.#k({view:"changed",module:this.#t.address?.module??E,more:!1,pair:!1,missing:null}))}#W(t){this.#t.query=t,this.#n=null,this.#s=null,this.requestUpdate()}#D(){this.#t.query="",this.#t.showAll.clear(),this.requestUpdate(),this.updateComplete.then(()=>this.renderRoot.querySelector("[data-part=find] input")?.focus())}#B(){let t=this.#t.address;t!==null&&this.#k({...t,more:!t.more,missing:null})}#C(t){navigator.clipboard?.writeText(t).catch(()=>{}),this.#u=t,this.#o!==null&&clearTimeout(this.#o),this.#o=setTimeout(()=>{this.#o=null,this.#u=null,this.requestUpdate()},dr),this.requestUpdate()}#N(){let t=this.#t.pending.total()>0;if(t&&this.#h===null)this.#h=or(n=>this.#yt(n));else if(!t&&this.#h!==null){let n=this.#h;this.#h=null,this.#i=null,n()}}#T(t){this.#t.said.delete(t),this.#n===t&&(this.#n=null),this.#s?.module===t&&(this.#s=null),this.#N(),this.requestUpdate()}#p(t,n,s){this.#t.pending.edit(t,n,s),this.#T(t)}#ct(t,n,s){s===(typeof n.value=="string"?n.value:"")?this.#t.pending.undo(t,n.name):this.#t.pending.edit(t,n,s),this.#T(t)}#M(t,n){let s=$(Bt(this.#t.pending,t,n));return Array.isArray(s)?[...s]:[]}#G(t,n){return t.items==="int"||t.items==="float"?Kt(n):n}#J(t,n,s){if(this.#y=null,s.trim()===""){this.requestUpdate();return}this.#p(t,n,[...this.#M(t,n),this.#G(n,s.trim())])}#pt(t){this.#m.has(t)?this.#m.delete(t):this.#m.add(t),this.requestUpdate()}async#F(t,n=!1){let s=this.#t.sections.get(t);if(s===void 0||this.#a!==null)return null;let r=s.keys,o=this.#t.pending.changes(t,r);if(o.length===0)return null;if(!n&&Wt(r,o)!==null)return this.#n=t,this.#s=null,this.requestUpdate(),null;this.#n=null,this.#s=null,this.#a=t,this.#t.said.delete(t),this.requestUpdate();let l=await xt("ui","api/settings/save",this.#t.pending.body(t,r)),a=l.data,u=null,c=Date.now()/1e3;return l.status===200&&Array.isArray(a?.results)?(u=a.results,this.#t.pending.answer(t,r,u),typeof a.saved_at=="number"&&(c=a.saved_at),this.#t.said.set(t,Pe(r,u,Oe(c,Ki)))):this.#t.said.set(t,Hi(l.status)),this.#a=null,this.requestUpdate(),await this.#w(t),dispatchEvent(new CustomEvent(Lt)),t==="ui"&&u?.some(p=>gt(p)&&cr.includes(p.key))&&this.#ft(),t===E&&u?.some(p=>gt(p)&&pr.includes(p.key))&&await this.#mt()&&this.#t.said.set(t,Pe(r,u,Oe(c,Ki))),this.#N(),this.requestUpdate(),u}#ht(t,n){this.#x.set(t,n),this.#s!==null&&`${this.#s.module}/${this.#s.key}`===t&&(this.#s=null),this.requestUpdate()}async#Y(t,n,s,r=!1){if(this.#b!==null)return;if(!r&&Me(this.#t.sections.get(t)?.keys??[],n,s)!==null){this.#s={module:t,key:n,on:s},this.#n=null,this.requestUpdate(),this.updateComplete.then(()=>{this.renderRoot.querySelector("[data-part=save]")?.scrollIntoView({block:"nearest"})});return}this.#s=null;let o=`${t}/${n}`;this.#b=o,this.#v.delete(o),this.requestUpdate();let l=await xt("ui","api/settings/answer",{module:t,key:n,answer:s?"on":"off"}),a=l.data;l.status===200?(this.#x.delete(o),typeof a?.warning=="string"&&a.warning!==""&&this.#v.set(o,`Answered; ${a.warning}.${typeof a.fix=="string"?` Fix: ${a.fix}`:""}`)):this.#v.set(o,ui(l.status,a)),this.#b=null,this.requestUpdate(),await this.#w(t),dispatchEvent(new CustomEvent(Lt))}#ft(){let t=this.#t.sections.get("ui")?.keys??[],n=r=>{let o=t.find(a=>a.name===r),l=o===void 0?void 0:$(o)??Z(o);return typeof l=="string"?l:void 0},s=n("theme.mode");if(!(s===void 0||!hr.includes(s)))try{lr(s,n("theme.palette"))}catch{}}async#mt(){let t=await xt("ui","api/times"),n=zi(t.data?.zone),s=qi(t.data?.clock);return t.status!==200||n===null||s===null?!1:(document.documentElement.dataset.timeZone=n,document.documentElement.dataset.clock=s,!0)}async#gt(t){let n=await this.#F(t,!0);this.#Q(n)}#xt(){this.#n=null,this.#s=null,this.#l=null,this.requestUpdate()}#bt(t){this.#t.pending.discard(t),this.#T(t)}#yt(t){this.#i=t,this.#n=null,this.#s=null,this.requestUpdate(),this.updateComplete.then(()=>{this.renderRoot.querySelector("[data-part=save]")?.scrollIntoView({block:"nearest"})})}#Z(){this.#i=null,this.requestUpdate()}#X(){let t=this.#i;this.#i=null;for(let n of this.#t.pending.modules())this.#t.pending.discard(n);this.#t.said.clear(),this.#h=null,t?.()}async#$t(t){this.#l=this.#i,this.#i=null;let n=await this.#F(t);this.#Q(n)}#Q(t){if(this.#n!==null)return;let n=this.#l;this.#l=null,n!==null&&t!==null&&Li(t)&&this.#t.pending.total()===0&&n(),this.requestUpdate()}updated(t){super.updated(t),this.#t.address!==null&&this.#r!==null&&this.#t.sections.has(this.#t.address.module)&&(clearTimeout(this.#r),this.#r=null)}render(){if(this.#c!==null)return d`<div class="failed" data-part="failed">
        <p data-line="failed">${this.#c}</p>
        <button type="button" @click=${()=>this.#R()}>Try again</button></div>`;let t=this.#t.address,n=this.#t.query.trim(),s=this.#t.listed,r;return s!==null&&n!==""?r=this.#vt(n,s):s!==null&&t?.view==="changed"?r=this.#kt(s,t.module):r=d`<div class="cols">
        ${this.#it(!0)}
        <section class="pane" data-part="pane" data-module=${t?.module??h}>${this.#Et()}</section>
      </div>`,d`${this.#wt()}${r}`}#wt(){let t=this.#t.query;return d`<div class="find" data-part="find">
      <input type="text" aria-label="Find a setting" placeholder="Find a setting" autocomplete="off" spellcheck="false"
        .value=${N(t)} @input=${n=>this.#W(n.target.value)}
        @keydown=${n=>{n.key==="Escape"&&t!==""&&(n.preventDefault(),this.#D())}}>
      ${t!==""?d`<button type="button" class="link dim" data-act="clear" @click=${()=>this.#D()}>Clear</button>`:h}
    </div>`}#tt(t){return t!==null?d` · <span data-line="partial">${t}</span>`:h}#vt(t,n){let{sections:s,showAll:r}=this.#t,o=Ri(t,n,s,this.#E(),r),l=u=>d`<div class="resh" data-part="found-head">
      <span data-line="count">${u}</span><span data-line="reads">${Ai}</span></div>`,a=o.elsewhere.map(u=>d`<p class="aside" data-line="elsewhere">${u}</p>`);return o.none!==null?d`${l(o.none)}<div class="cols">
        ${this.#it(!1)}
        <section class="pane" data-part="help"><p class="note help" data-line="help">${Ei}</p>
          ${a}${this.#i!==null?this.#j(null):h}</section>
      </div>`:d`${l(d`${o.count}${this.#tt(o.reading)}`)}
      ${this.#et(o.groups,t,"found")}
      ${a}
      ${this.#nt(o.groups)}`}#kt(t,n){let s=Ci(t,this.#t.sections,this.#E(),n);return d`<div class="resh" data-part="found-head">
        <span data-line="count">${s.count}${this.#tt(s.reading)}</span>
        <a href=${`/m/ui/settings/${n}`} class="back" data-act="back"
          @click=${r=>this.#_(r,n)}>${s.back}</a></div>
      ${this.#et(s.groups,"","changed")}
      ${this.#nt(s.groups)}`}#et(t,n,s){return t.length===0?h:d`<div class="cols res" data-part=${s}>${t.map((r,o)=>{let l=this.#t.sections.get(r.module),a=this.#a===r.module,u=o>0?"ln":"";return d`<div class=${`mods ${u}`} data-group-of=${r.module}>
          <a href=${`/m/ui/settings/${r.module}`} data-open=${r.module}
            @click=${c=>this.#_(c,r.module)}>${r.module}</a>
          <small data-line="tally">${r.tally}</small></div>
        <section class=${`pane ${u}`} data-part="group" data-module=${r.module}>
          ${r.keys.map(c=>this.#z(l,c,di(l,c)||a,n))}
          ${r.more!==null?d`<p class="morein" data-line="more-in">${r.more.replace(/ · Show them$/,"")} · <button
              type="button" class="link" data-act="show-all" @click=${()=>this.#St(r.module)}>Show them</button></p>`:h}
          ${this.#At(l)}
        </section>`})}</div>`}#St(t){this.#t.showAll.add(t),this.requestUpdate()}#At(t){let n=t.module;return this.#i!==null?h:this.#t.pending.count(n)>0||this.#a===n||this.#n===n||this.#t.said.has(n)?this.#ut(t,!0):h}#nt(t){if(this.#i===null)return h;let n=this.#t.pending.modules(),s=n.length===1&&t.some(r=>r.module===n[0])?n[0]:null;return this.#j(s)}#it(t){let{listed:n,sections:s,error:r,address:o,pending:l}=this.#t;if(n===null)return d`<nav class="mods" data-part="list" aria-label="Modules" data-reading></nav>`;let a=ci(n,s,this.#E());return d`<nav class="mods" data-part="list" aria-label="Modules" ?data-reading=${a===null}>
      ${bi(n,s,this.#E()).map(u=>{let c=t&&o?.view==="module"&&o.module===u.module,p=l.count(u.module);return d`<a href=${`/m/ui/settings/${u.module}`} data-list=${u.module} class=${p>0?"u":""}
            aria-current=${c?"page":h} @click=${m=>this.#_(m,u.module)}
          >${u.module}${u.changed!==null?d`<i title=${`${u.changed} changed from the default`}>${u.changed}</i>`:h}</a>
          ${p>0?d`<span class="under" data-line="unsaved">${p} not saved</span>`:h}
          ${u.unreadable?d`<span class="under" data-line="unreadable">can't be read</span>`:h}`})}
      ${a!==null&&a>0?d`<a class="total" href="/m/ui/settings/changed" data-line="changed"
          @click=${u=>this.#S(u)}>${a} changed</a>`:h}
      ${r!==null?d`<p class="error" data-line="error">${r}</p>`:h}
    </nav>`}#Et(){let t=this.#t.address;if(t===null)return this.#e?d`<p class="note" data-line="reading">${Ae}</p>`:h;let n=this.#t.sections.get(t.module),s=t.missing!==null?d`<p class="missing" data-line="missing">${t.missing}</p>`:h,r=this.#i!==null?this.#j(t.module):h;switch(yi(n)){case"reading":return d`${this.#e?d`<p class="note" data-line="reading">${Ae}</p>`:h}${r}${s}`;case"unreadable":{let o=n;return d`${this.#st(o)}${r}${this.#V(o,r!==h)}${s}`}case"empty":return d`<p class="note" data-line="empty">${$i}</p>${r}${this.#V(n,r!==h)}${s}`;default:return d`${this.#_t(n,t)}${this.#ut(n)}${this.#V(n,!0)}${s}`}}#st(t){return d`<div class="unreadable" data-part="unreadable">
        <p data-line="unreadable">${ki(t)}</p>
        ${t.fix?d`<p class="fix" data-line="fix">Fix: <code>${t.fix}</code>
          ${this.#q(t.fix)}</p>`:h}
      </div>`}#_t(t,n){let s=ht(t.module,t.keys),{first:r,more:o}=hi(fi(s).filter(f=>!$e(f))),l=this.#a===t.module,a=t.readonly||l,u=t.module==="ui"?this.#Nt(t,n,a):h,c=d`${t.error!==null?this.#st(t):h}${this.#Tt(t,a)}`,p=this.#Ct(t,s,l);if(o===null)return d`${c}${this.#U(t,r,a)}${p}${u}`;let m=xi(o);return d`${c}${this.#U(t,r,a)}
      <div class="more" data-part="more" ?data-open=${n.more}>
        <span><b>More</b><span data-line="more">${m.text}${m.changed?` · ${m.changed}`:""}</span></span>
        <button type="button" class="link" aria-expanded=${String(n.more)} @click=${()=>this.#B()}
          >${n.more?"Hide":"Show"}</button>
      </div>
      ${n.more?this.#U(t,o,a):h}${p}${u}`}#Tt(t,n){let s=si(t.module,W(t));return s.length===0?h:d`<div class="inst" data-part="install">
      <div class="subh" data-group="install">${ri}</div>
      <p class="tbll" data-line="install-line">${oi}</p>
      ${s.map(r=>this.#Rt(t,r,n))}
    </div>`}#Rt(t,n,s){let r=n.install,o=t.module,l=`${o}/${n.name}`,a=this.#v.get(l),u=d`<p class="q" data-line="question">${ai(r)}</p>`,c=a!==void 0?d`<div class="l2"><span class="said" data-line="answer-said">${a}</span></div>`:h;if(r.answered)return d`<div class="ask" data-install=${n.name} data-answered>${u}${this.#z(t,n,s)}${c}</div>`;let p=Se(n),m=this.#x.get(l)??r.suggested,f=this.#b===l,x=s||p.locked||this.#b!==null,g=d`<code class=${p.labelled?"key":"key own"} data-line="key">${p.name}</code>`;return d`<div class="ask" data-install=${n.name} data-unanswered>
      ${u}
      <div class="set" data-key=${p.name} ?data-locked=${x}>
        <div class="l1">
          <span class="lb">${p.labelled?d`<span data-line="label">${p.label}</span><wbr>${g}`:g}</span>
          <span class="ctl acts">
            <span class="tri" role="radiogroup" aria-label=${p.label} data-control=${p.name}>${[!0,!1].map(b=>d`<button
              type="button" role="radio" data-value=${b?"on":"off"} aria-checked=${String(b===m)}
              ?disabled=${x} @click=${()=>this.#ht(l,b)}>${b?"On":"Off"}</button>`)}</span>
            <button type="button" class="link" data-act="answer" ?disabled=${x}
              @click=${()=>{this.#Y(o,n.name,m)}}>${f?"Answering…":"Confirm"}</button>
          </span>
        </div>
        <div class="l2"><span class="said">${p.lines.map((b,k)=>d`${k>0?" ":""}<span data-line="line">${b}</span>`)}</span>
          <span class="nt" data-line="unanswered">${li(r,$(n)===!0)}</span></div>
      </div>
      ${c}
    </div>`}#Ct(t,n,s){return Ut(t.keys,n).map(r=>d`<div class="tbl" data-part="table" data-table=${r.title}>
      <div class="tblh" data-line="table-title">${r.title}</div>
      ${r.line!==null?d`<p class="tbll" data-line="table-line">${r.line}</p>`:h}
      ${r.error!==null?d`<div class="unreadable" data-part="table-error">
          <p data-line="table-error">${r.error}</p>
          ${r.fix!==null?d`<p class="fix" data-line="table-fix">Fix: <code>${r.fix}</code>
            ${this.#q(r.fix)}</p>`:h}</div>`:this.#U(t,r.keys,s)}
    </div>`)}#Nt(t,n,s){let{gateway:r,gatewayError:o}=this.#t;if(r===null&&o!==null)return d`<div class="subh" data-group="phone">${de}</div>
        <p class="note" data-line="phone-failed">${o}</p>`;if(r?.installed!==!0)return h;let l=L(t.module,t.keys,!0).filter(a=>pt(t.module,a));return d`<div class="subh" data-group="phone">${de}</div>
      ${l.map(a=>this.#z(t,a,s))}
      <moxi-ui-phones .state=${r} ?pairing=${n.pair}
        @phone-pair=${a=>this.#Mt(a.detail.open)}></moxi-ui-phones>`}#Mt(t){let n=this.#t.address;if(!(n===null||n.view!=="module"||n.module!=="ui"||n.pair===t)){this.#t.address={...n,pair:t,missing:null};try{ji("ui",zt(this.#t.address)),this.#d=location.pathname}catch{}this.requestUpdate()}}#U(t,n,s){return gi(n).map(r=>d`
      ${r.group?d`<div class="subh" data-group=${r.group}>${r.group}</div>`:h}
      ${r.keys.map(o=>this.#z(t,o,s))}`)}#z(t,n,s,r=""){let o=t.module,l=this.#t.pending,a=Bt(l,o,n),u=Se(a),c=s||u.locked,p=l.heldLine(o,t.keys,u.name),m=l.noteOf(o,u.name),f=p?.hurts===!0||Pi(n,$(a)),x=this.#u===u.name?d`<span class="copied" data-line="copied">Copied</span>`:h,g=d`<code class=${u.labelled?"key":"key own"} title="Copy the key" role="button" tabindex="0"
        data-line="key" @click=${()=>this.#C(u.name)}
        @keydown=${_=>{(_.key==="Enter"||_.key===" ")&&(_.preventDefault(),this.#C(u.name))}}
      >${this.#O(u.name,r)}</code>`,b=m!==void 0||u.lines.length>0||u.defaults!==null||p!==null,k=["set",p!==null?"un":"",f?"dg":""].filter(Boolean).join(" ");return d`<div class=${k} data-key=${u.name} ?data-locked=${c} ?data-held=${p!==null}>
      <div class="l1">
        <span class="lb">${u.labelled?d`<span data-line="label">${this.#O(u.label,r)}</span><wbr>${g}`:g}${x}</span>
        <span class="ctl">${this.#Pt(o,n,u,c)}</span>
      </div>
      ${u.control.kind==="switches"?h:this.#lt(o,n,u,c)}
      ${b?d`<div class="l2">
        <span class="said">${m!==void 0?this.#rt(m.text,m.copy):u.lines.map((_,F)=>d`${F>0?" ":""}<span data-line="line">${this.#O(_,r)}</span>`)}</span>
        ${p!==null?this.#ot(o,u.name,p.text,p.hurts):u.defaults!==null?d`<span class="nt" data-line="default">default ${u.defaults.words}${u.defaults.reset?d` · <button type="button" class="link" data-act="reset" ?disabled=${c}
              @click=${()=>{l.reset(o,n),this.#T(o)}}>Reset</button>`:h}</span>`:h}
      </div>`:h}
      ${u.refused!==null||u.warning!==null?d`<div class="l2"><span class="said">${u.refused!==null?d`<span data-line="refused">${this.#O(u.refused,r)}</span>`:h}${u.refused!==null&&u.warning!==null?" ":""}${u.warning!==null?d`<span data-line="warning">${this.#O(u.warning,r)}</span>`:h}</span></div>`:h}
      ${this.#Ot(o,n)}
      ${u.terminal!==null?d`<div class="l2"><span class="said"><span data-line="terminal">${u.terminal.lead} <code>${u.terminal.command}</code></span> ${this.#q(u.terminal.command)}</span></div>`:h}
      ${u.control.kind==="switches"?this.#lt(o,n,u,c):h}
    </div>`}#Ot(t,n){let s=this.#t.gateway;if(s===null||!pt(t,n)||n.name!=="gateway.enabled")return h;let r=zn(s);return r!==null?d`<div class="l2"><span class="said" data-line="access">${r}</span></div>`:h}#O(t,n){return n===""?t:_i(t,n).map(s=>s.hit?d`<span class="hit">${s.text}</span>`:s.text)}#rt(t,n){let s=t.startsWith("Not saved.")?"Not saved.":null;return d`<span data-line="note">${s!==null?d`<b>${s}</b>${t.slice(s.length)}`:t}</span>${n?d` ${this.#q(n)}`:h}`}#ot(t,n,s,r){let[o,...l]=s.split(" · "),a=o==="not saved"?d`<b>${o}</b>${l.length>0?` · ${l.join(" · ")}`:""}`:s;return d`<span class="nt" data-line="held"><span class=${r?"w":""}>${a}</span> · <button type="button"
      class="link" data-act="undo" ?disabled=${this.#a===t}
      @click=${()=>{this.#t.pending.undo(t,n),this.#T(t)}}>Undo</button></span>`}#q(t){return this.#u===t?d`<span class="copied" data-line="copied">Copied</span>`:d`<button type="button" class="link" data-act="copy" @click=${()=>this.#C(t)}>Copy</button>`}#Pt(t,n,s,r){let o=s.control,l=s.name,a=`${t}/${l}`;switch(o.kind){case"switch":return d`<button type="button" class="sw" role="switch" aria-checked=${String(o.on)} aria-label=${s.label}
          data-control=${l} ?disabled=${r} @click=${()=>this.#p(t,n,!o.on)}></button>`;case"choices":return d`<moxi-ui-switch label=${s.label} data-control=${l} value=${o.selected} ?disabled=${r}
          @moxi-switch-change=${u=>this.#p(t,n,u.detail.value)}>
          ${o.options.map(u=>d`<moxi-ui-segment value=${u.value}>${u.words}</moxi-ui-segment>`)}
          </moxi-ui-switch>`;case"pick":return d`<span class="pick"><select class="fld" aria-label=${s.label} data-control=${l} ?disabled=${r}
          .value=${N(o.selected)} @change=${u=>this.#p(t,n,u.target.value)}>${o.options.map(u=>d`<option
            value=${u.value} ?selected=${u.value===o.selected}>${u.words}</option>`)}</select><span
            class="caret" aria-hidden="true">▾</span></span>`;case"number":return d`<input class="fld num" type="text" inputmode=${o.whole?"numeric":"decimal"}
          aria-label=${s.label} data-control=${l} ?disabled=${r}
          .value=${N(this.#at(a,Kt,$(Bt(this.#t.pending,t,n)),o.text))}
          @input=${u=>{let c=u.target.value;this.#g.set(a,c),this.#p(t,n,Kt(c))}}>
          ${o.unit?d`<span class="unit">${o.unit}</span>`:h}`;case"text":return d`<input class="fld txt" type="text" aria-label=${s.label} data-control=${l}
          placeholder=${o.path?ei:h} .value=${N(o.text)} ?disabled=${r}
          @input=${u=>this.#p(t,n,u.target.value)}>`;case"long":case"lines":case"toml":{let u=this.#m.has(a),c=d`<button type="button" class="link" data-act="edit" aria-expanded=${String(u)}
          ?disabled=${r&&!u} @click=${()=>this.#pt(a)}>${u?"Done":"Edit"}</button>`;return o.kind==="lines"?d`<span class="dim" data-control=${l}>${o.items.length}
            ${o.items.length===1?"line":"lines"} · ${c}</span>`:d`<span data-control=${l}>${c}</span>`}case"names":{let u=this.#M(t,n);return d`<span class="toks" data-control=${l}>${o.items.length===0?d`<span class="dim" data-line="none">none</span>`:o.items.map((c,p)=>d`<span class="tok" data-item=${c}>${c}<button type="button"
              class="link" aria-label=${`Remove ${c}`} data-act="remove" ?disabled=${r}
              @click=${()=>this.#p(t,n,u.filter((m,f)=>f!==p))}>×</button></span>`)}
          ${this.#y===a?d`<input class="fld add" type="text" aria-label=${`Add to ${s.label}`} data-act="item"
                @keydown=${c=>this.#It(c,t,n)}
                @blur=${c=>this.#J(t,n,c.target.value)}>`:d`<button type="button" class="link dim" data-act="add" ?disabled=${r}
                @click=${()=>this.#Lt(a)}>Add</button>`}</span>`}case"rows":return d`<button type="button" class="link dim" data-control=${l} data-act="add" ?disabled=${r}
          @click=${()=>this.#p(t,n,[...this.#M(t,n),Object.fromEntries(o.columns.map(u=>[u,""]))])}>Add a row</button>`;case"switches":return h;case"word":return d`<span data-control=${l} data-line="word">${o.text}</span>`}}#at(t,n,s,r){let o=this.#g.get(t);return o!==void 0&&M(n(o),s)?o:r}#Lt(t){this.#y=t,this.requestUpdate(),this.updateComplete.then(()=>this.renderRoot.querySelector("input[data-act=item]")?.focus())}#It(t,n,s){let r=t.target;if(t.key==="Enter"){t.preventDefault();let o=r.value;r.value="",this.#J(n,s,o)}else t.key==="Escape"&&(t.preventDefault(),r.value="",this.#y=null,this.requestUpdate())}#lt(t,n,s,r){let o=s.control,l=this.#m.has(`${t}/${s.name}`);switch(o.kind){case"long":return l?d`<textarea class="fld" aria-label=${s.label} data-field=${s.name} ?disabled=${r}
            .value=${N(o.text)} @input=${a=>this.#p(t,n,a.target.value)}></textarea>`:d`<span class="wide" data-line="first">${o.first}</span>`;case"toml":return l?d`<textarea class="fld" aria-label=${s.label} data-field=${s.name} ?disabled=${r}
            .value=${N(o.text)} @input=${a=>this.#ct(t,n,a.target.value)}></textarea>`:h;case"lines":{if(!l)return o.first?d`<span class="wide" data-line="first">${o.first}</span>`:h;let a=this.#M(t,n);return d`<div class="items" data-field=${s.name}>${o.items.map((u,c)=>d`<div class="item">
            <input class="fld" type="text" aria-label=${`${s.label}, line ${c+1}`} ?disabled=${r}
              .value=${N(u)} @input=${p=>this.#p(t,n,a.map((m,f)=>f===c?this.#G(n,p.target.value):m))}>
            <button type="button" class="link dim" data-act="remove" ?disabled=${r}
              @click=${()=>this.#p(t,n,a.filter((p,m)=>m!==c))}>Remove</button></div>`)}
          <span><button type="button" class="link dim" data-act="add" ?disabled=${r}
            @click=${()=>this.#p(t,n,[...a,""])}>Add a line</button></span></div>`}case"rows":{let a=this.#M(t,n),u=n.json!==void 0?$(n):null,c=(f,x)=>g=>{let b=Array.isArray(u)?u[f]?.[x]:void 0;if(b===void 0||typeof b=="string")return g;try{return JSON.parse(g)}catch{return g}},p=(f,x,g)=>{this.#g.set(`${t}/${s.name}/${f}.${x}`,g);let b=c(f,x)(g);this.#p(t,n,a.map((k,_)=>_===f?{...k,[x]:b}:k))},m=`repeat(${o.columns.length}, minmax(0, 1fr)) auto`;return d`<div class="table" role="table" aria-label=${s.label}
            ${Cn(f=>f?.style.setProperty("grid-template-columns",m))}>
          <div class="trow" role="row">${o.columns.map(f=>d`<span class="h" role="columnheader">${f}</span>`)}<span></span></div>
          ${o.rows.map((f,x)=>d`<div class="trow" role="row">${o.columns.map(g=>d`<input class="fld" type="text"
              aria-label=${`${g}, row ${x+1}`} data-cell=${`${x}.${g}`} ?disabled=${r}
              .value=${N(this.#at(`${t}/${s.name}/${x}.${g}`,c(x,g),f[g],gr(f[g])))}
              @input=${b=>p(x,g,b.target.value)}>`)}
            <button type="button" class="link dim" data-act="remove" ?disabled=${r}
              @click=${()=>this.#p(t,n,a.filter((g,b)=>b!==x))}>Remove</button></div>`)}
        </div>`}case"switches":return d`<div class="entries">${o.toggles.map(a=>this.#Ht(t,n,s,a,r))}</div>`;default:return h}}#Ht(t,n,s,r,o){let l=this.#t.pending,a=this.#t.sections.get(t),u=l.heldLine(t,a?.keys??[n],r.key),c=l.noteOf(t,r.key),p=(Array.isArray(n.entries)?n.entries:[]).find(f=>f?.key===r.key),m=[r.line,r.locked?be:null].filter(f=>f!==null);return d`<div class=${u!==null?"entry un":"entry"} data-entry=${r.key}>
      <span>${r.label}</span>
      <button type="button" class="sw" role="switch" aria-checked=${String(r.on)} aria-label=${`${s.label} ${r.label}`}
        data-control=${r.key} ?disabled=${o||r.locked}
        @click=${()=>{l.editEntry(t,n,p?.name??r.label,!r.on),this.#T(t)}}
      ></button>
      ${m.length>0||u!==null||c!==void 0?d`<span class="l2">
        <span class="said">${c!==void 0?this.#rt(c.text,c.copy):m.map(f=>d`<span data-line="line">${f}</span> `)}</span>
        ${u!==null?this.#ot(t,r.key,u.text,u.hurts):h}</span>`:h}
    </div>`}#ut(t,n=!1){let s=t.module;if(this.#i!==null)return this.#j(s);let r=t.keys,l=this.#t.pending.changes(s,r),a=this.#s?.module===s?this.#s:null,u=a!==null?r.find(yt=>yt.name===a.key):void 0,c=a!==null&&u?.install?.answered===!1?Me(r,a.key,a.on):null;if(a!==null&&c!==null)return this.#dt(c,()=>{this.#Y(s,a.key,a.on,!0)});if(this.#n===s){let yt=Wt(r,l);if(yt!==null)return this.#dt(yt,()=>{this.#gt(s)})}let p=this.#a===s,m=this.#t.said.get(s),f=p||m===void 0?Di(r,l,p):m,[x,...g]=f.split(" · "),b=/^\d+ (not saved|of \d+ saved)/.exec(x),k=n&&b?.[1]==="not saved"?` in ${s}`:"",_=b!==null?d`<b>${b[0]}</b>${k}${x.slice(b[0].length)}${g.length>0?` · ${g.join(" · ")}`:""}`:f,F=l.length>0&&!p;return d`<div class="save" data-part="save" data-state=${p?"saving":F?"held":"rest"}>
      <p class="msg" data-line="save">${_}</p>
      <span class="btns">${F?d`<button type="button" class="link" @click=${()=>this.#bt(s)}
          >Discard</button>`:h}
        <button type="button" class=${F?"btn acc":"btn"} ?disabled=${!F} @click=${()=>{this.#F(s)}}
          >Save</button></span>
    </div>`}#dt(t,n){return d`<div class="save conf" data-part="save" data-state="confirm">
      <p class="msg" data-line="save">${t.asks.map((s,r)=>d`${r>0?" ":""}<b class="w"
        data-line="ask">${s.ask}</b> ${s.confirm}`)} ${t.rest}</p>
      <span class="btns"><button type="button" class="link" @click=${()=>this.#xt()}>${t.back}</button>
        <button type="button" class="btn wn" @click=${n}>${t.button}</button></span>
    </div>`}#j(t){let n=this.#t.pending,r=Ui(n,t,p=>{let m=this.#t.sections.get(p)?.keys??[];return n.changes(p,m).map(f=>mt(m,f.name))});if(r===null)return h;let[o,...l]=r.lines,a=r.buttons.includes("Save and leave"),[u,...c]=a?o.split("? "):[o.replace(/\?$/,""),""];return d`<div class="save conf" data-part="save" data-state="leave">
      <p class="msg" data-line="save"><b>${u}?</b>${a?` ${c.join("? ")}`:h}
        ${l.map(p=>d`<span data-line="leave">${p}</span>`)}</p>
      <span class="btns">${a?d`<button type="button" class="link" @click=${()=>this.#Z()}>Stay</button>
          <button type="button" class="link" @click=${()=>this.#X()}>Leave without saving</button>
          <button type="button" class="btn acc" @click=${()=>{this.#$t(t)}}>Save and leave</button>`:d`<button type="button" class="link" @click=${()=>this.#X()}>Leave without saving</button>
          <button type="button" class="btn stay" @click=${()=>this.#Z()}>Stay</button>`}</span>
    </div>`}#V(t,n=!1){let s=this.#Dt(t.module),r=Ut(t.keys,[]).map(mi).filter(o=>o!==null);return d`<div class=${n?"foot after":"foot"} data-part="foot">
      <span class="files"><span class="file" data-line="file">${t.file?`Kept in ${t.file}`:""}</span>${r.map(o=>d`<span class="file" data-line="table-file">${o}</span>`)}</span>
      ${s!==null?d`<a href=${`/m/${t.module}/${s.route}`} data-module=${t.module}
        data-route=${s.route} data-line="page">${s.title}</a>`:h}
    </div>`}#Dt(t){if(t==="ui")return{route:"modules",title:"Modules"};if(!ar(t))return null;let n=rr(t).find(s=>s.name==="page");return n?{route:"",title:n.title}:null}};function gr(i){return i==null?"":typeof i=="string"?i:JSON.stringify(i)}customElements.get(Wi)||customElements.define(Wi,Le);function Fi(i){let e=i.replace(/\/+$/,"");return e===""||/^box\/(resume|name|project)\/[^/]+$/.test(e)}var Ji="moxi-ui-page",$r="ui.servers";function wr(i,e,t){if(i===0)return`No answer from the shell, so ${t} could not be read.`;if(i===403)return"This browser is signed out.";let n=e?.refused??e?.conflict??e?.error;return typeof n=="string"&&n?n:`The shell answered ${i} for ${t}.`}var vr=T`
  :host { display: block; min-width: 0; }
  * { box-sizing: border-box; }
  h1 { margin: 0 0 calc(var(--moxi-gap) * 2); font-size: 1.4em; }
  h2 { margin: 0 0 var(--moxi-gap); font-size: 1.1em; }
  h3 { margin: 0; font-size: 1em; }
  p { margin: 0; overflow-wrap: anywhere; }
  a { color: var(--moxi-accent); }
  code { font-family: var(--moxi-font-mono); font-size: var(--moxi-font-size-sm); overflow-wrap: anywhere; }
  section, .card { min-width: 0; }
  .bar { display: flex; flex-wrap: wrap; align-items: baseline; gap: var(--moxi-gap) calc(var(--moxi-gap) * 2);
         margin-bottom: calc(var(--moxi-gap) * 2); }
  .grid { display: grid; gap: calc(var(--moxi-gap) * 2); grid-template-columns: repeat(auto-fill, minmax(min(100%, 22rem), 1fr));
          margin-bottom: calc(var(--moxi-gap) * 3); }
  .list { display: grid; gap: var(--moxi-gap); margin-bottom: calc(var(--moxi-gap) * 3); }
  .card { display: grid; gap: 6px; padding: 10px 12px; border: 1px solid var(--moxi-border-strong);
          border-radius: var(--moxi-radius-lg); background: var(--moxi-bg-raised); }
  .head { display: flex; flex-wrap: wrap; align-items: baseline; gap: var(--moxi-gap); }
  .head .grow { flex: 1; }
  .dim { color: var(--moxi-text-dim); }
  .small { font-size: var(--moxi-font-size-sm); }
  .tag { padding: 0 6px; border: 1px solid var(--moxi-border); border-radius: var(--moxi-radius);
         font-size: var(--moxi-font-size-sm); }
  .ok { color: var(--moxi-ok); }
  .off { color: var(--moxi-text-dim); }
  .warn { color: var(--moxi-warn); }
  .fail { color: var(--moxi-error); }
  .tag.ok { background: var(--moxi-add-soft); }
  .tag.warn { background: var(--moxi-warn-soft); }
  .tag.fail { background: var(--moxi-error-soft); }
  .tag.off { background: var(--moxi-bg-sunken); }
  .actions { display: flex; flex-wrap: wrap; gap: var(--moxi-gap); align-items: center; }
  button { padding: 2px 10px; border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius);
           background: var(--moxi-bg); color: var(--moxi-text); font: inherit; cursor: pointer; }
  button:hover:not(:disabled) { background: var(--moxi-bg-hover); }
  button:disabled { cursor: progress; }
  :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
  ul.rows { display: grid; gap: 0; margin: 0; padding: 0; list-style: none; }
  ul.rows li { display: grid; gap: 2px; padding: 6px 8px; border-left: 3px solid var(--moxi-border); }
  ul.rows li + li { border-top: 1px solid var(--moxi-border); }
  ul.rows li.ok { border-left-color: var(--moxi-ok); }
  ul.rows li.warn { border-left-color: var(--moxi-warn); }
  ul.rows li.fail { border-left-color: var(--moxi-error); }
  ul.rows li > * { color: var(--moxi-text); }
  .problem { padding: 8px 12px; border: 1px solid var(--moxi-border); border-radius: var(--moxi-radius);
             background: var(--moxi-error-soft); color: var(--moxi-error); }
`;function kr(i){let e=document.createElement("p");e.className="small dim",e.dataset.line="reading",e.textContent="Reading…";let t=new ResizeObserver(()=>{i.offsetHeight!==0&&(t.disconnect(),e.remove())});return t.observe(i),e}var De=class extends v{constructor(){super(...arguments);this.route="";this.modules=null;this.checks=new Map;this.#t="none";this.#c="";this.#e=[];this.#r="";this.#u=0}static{this.styles=vr}static{this.properties={route:{type:String},modules:{state:!0},checks:{state:!0}}}#t;#c;#e;#r;#u;connectedCallback(){super.connectedCallback();let t=(this.getAttribute("route")??this.route??"").replace(/^\/+|\/+$/g,"");Fi(t)?this.#t="home":t==="modules"?(this.#t="modules",this.#e.push(Gi("ui","modules",n=>{this.modules=n})),this.#e.push(Gi("ui","servers",()=>{}))):t==="settings"||t.startsWith("settings/")?(this.#t="settings",this.#c=t):this.#t="none"}disconnectedCallback(){super.disconnectedCallback();for(let t of this.#e)t();this.#e=[]}render(){return this.#t==="home"?d`<moxi-ui-home></moxi-ui-home>`:this.#t==="modules"?this.#d():this.#t==="settings"?this.#l():d`<h1>Nothing is here</h1>
      <p>${this.#o("ui","modules","Open the modules view")}.</p>`}updated(t){super.updated(t),this.#t==="modules"&&t.has("modules")&&this.#i()}#o(t,n,s){return d`<a href=${`/m/${t}/${n}`} @click=${r=>{r.button!==0||r.metaKey||r.ctrlKey||r.shiftKey||r.altKey||(r.preventDefault(),br(t,n))}}>${s}</a>`}#d(){let t=this.modules,n=t===null?[]:se(t.modules);return d`
      ${He()?h:d`<div class="bar">${this.#o("ui","settings","Settings")}</div>`}
      ${t?.error?d`<p class="problem">${t.error}</p>`:h}
      <div class="grid" id="home"></div>
      <h2>Installed</h2>
      ${t===null?d`<p class="dim">Reading the modules…</p>`:h}
      ${t!==null&&n.length===0?d`<p class="dim">No module is listed.</p>`:h}
      <div class="list">${n.map(s=>this.#f(s))}</div>
      <div class="grid" id="last"></div>`}#f(t){let n=gn(t),s=this.checks.get(t.name),r=t.name!=="ui"&&Vi(t.name)&&Ie(t.name).some(o=>o.name==="page");return d`<div class="card" data-module=${t.name}>
      <div class="head">
        <h3>${t.name}</h3>
        ${t.version?d`<span class="dim small">${t.version}</span>`:h}
        <span class="grow"></span>
        <span class="tag ${n.tone}">${n.text}</span>
      </div>
      ${t.summary?d`<p class="dim">${t.summary}</p>`:h}
      ${xn(t).map(o=>d`<p class="small ${o.tone??""}">${o.text}</p>`)}
      <div class="actions">
        ${r?this.#o(t.name,"","Open its panel"):h}
        ${He()?h:d`<button type="button" ?disabled=${s?.busy===!0}
          @click=${()=>this.#n(t.name)}>${s?.busy?"Checking…":"Check"}</button>`}
      </div>
      ${s!==void 0&&!s.busy?this.#a(s):h}
    </div>`}#a(t){return t.error?d`<p class="small fail">${t.error}</p>`:t.rows.length===0?d`<p class="small dim">The doctor has no rows for it.</p>`:d`<ul class="rows">${vn(t.rows).map(n=>d`
      <li class=${n.tone}>
        <div class="head"><span class="tag ${n.tone}">${n.tone}</span><code>${n.name}</code></div>
        <p class="small">${n.detail}</p>
        ${n.fix?d`<p class="small dim">Fix: <code>${n.fix}</code></p>`:h}
      </li>`)}</ul>`}async#n(t){this.checks=new Map(this.checks).set(t,{busy:!0,rows:[],error:null});let n=await xr("ui",`api/doctor?module=${encodeURIComponent(t)}`),s;n.status===200&&Array.isArray(n.data?.rows)?s={busy:!1,rows:n.data.rows,error:n.data.error??null}:s={busy:!1,rows:[],error:wr(n.status,n.data,"the doctor")},this.checks=new Map(this.checks).set(t,s)}async#i(){let t=this.renderRoot.querySelector("#home"),n=this.renderRoot.querySelector("#last");if(t===null||n===null||this.modules===null)return;let s=bn(this.modules.modules).filter(l=>Vi(l.module)),r=JSON.stringify(s.map(l=>[l.module,l.name,Ie(l.module).find(a=>a.name===l.name)?.url??""]));if(r===this.#r)return;this.#r=r;let o=this.#u+=1;t.replaceChildren(),n.replaceChildren();for(let l of s){let a=document.createElement("section");a.className="card",a.dataset.block=`${l.module}.${l.name}`;let u=document.createElement("h2");u.textContent=l.title;let c=document.createElement("div");a.append(u,kr(c),c),(a.dataset.block===$r?n:t).append(a);let p=Ie(l.module).find(f=>f.name===l.name)?.url,m=await at(()=>yr(c,l.module,l.name),async()=>p===void 0?"no script":await lt(l.module,p),()=>o===this.#u);if(m===null)return;if(!("placed"in m)){let f=document.createElement("p");f.className="small warn",f.textContent=`${l.module}'s ${l.name} could not be shown.`,c.append(f)}}}#l(){return He()?d`<p class="dim" data-line="desk">Settings are changed at the desk, on the computer's Moxi page.</p>
        <div class="bar">${this.#o("ui","","Home")}</div>`:d`<moxi-ui-settings route=${this.#c}></moxi-ui-settings>`}};customElements.get(Ji)||customElements.define(Ji,De);export{De as UiPage};
/*! Bundled license information:

@lit/reactive-element/css-tag.js:
  (**
   * @license
   * Copyright 2019 Google LLC
   * SPDX-License-Identifier: BSD-3-Clause
   *)

@lit/reactive-element/reactive-element.js:
lit-html/lit-html.js:
lit-element/lit-element.js:
lit-html/directive.js:
lit-html/directives/repeat.js:
lit-html/async-directive.js:
  (**
   * @license
   * Copyright 2017 Google LLC
   * SPDX-License-Identifier: BSD-3-Clause
   *)

lit-html/is-server.js:
  (**
   * @license
   * Copyright 2022 Google LLC
   * SPDX-License-Identifier: BSD-3-Clause
   *)

lit-html/directive-helpers.js:
lit-html/directives/live.js:
lit-html/directives/ref.js:
  (**
   * @license
   * Copyright 2020 Google LLC
   * SPDX-License-Identifier: BSD-3-Clause
   *)
*/
