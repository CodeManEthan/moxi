var gt=globalThis,mt=gt.ShadowRoot&&(gt.ShadyCSS===void 0||gt.ShadyCSS.nativeShadow)&&"adoptedStyleSheets"in Document.prototype&&"replace"in CSSStyleSheet.prototype,Kt=Symbol(),Le=new WeakMap,Z=class{constructor(e,t,n){if(this._$cssResult$=!0,n!==Kt)throw Error("CSSResult is not constructable. Use `unsafeCSS` or `css` instead.");this.cssText=e,this.t=t}get styleSheet(){let e=this.o,t=this.t;if(mt&&e===void 0){let n=t!==void 0&&t.length===1;n&&(e=Le.get(t)),e===void 0&&((this.o=e=new CSSStyleSheet).replaceSync(this.cssText),n&&Le.set(t,e))}return e}toString(){return this.cssText}},tt=s=>new Z(typeof s=="string"?s:s+"",void 0,Kt),E=(s,...e)=>{let t=s.length===1?s[0]:e.reduce((n,i,r)=>n+(o=>{if(o._$cssResult$===!0)return o.cssText;if(typeof o=="number")return o;throw Error("Value passed to 'css' function must be a 'css' function result: "+o+". Use 'unsafeCSS' to pass non-literal values, but take care to ensure page security.")})(i)+s[r+1],s[0]);return new Z(t,s,Kt)},He=(s,e)=>{if(mt)s.adoptedStyleSheets=e.map(t=>t instanceof CSSStyleSheet?t:t.styleSheet);else for(let t of e){let n=document.createElement("style"),i=gt.litNonce;i!==void 0&&n.setAttribute("nonce",i),n.textContent=t.cssText,s.appendChild(n)}},Wt=mt?s=>s:s=>s instanceof CSSStyleSheet?(e=>{let t="";for(let n of e.cssRules)t+=n.cssText;return tt(t)})(s):s;var{is:Gs,defineProperty:Ys,getOwnPropertyDescriptor:Js,getOwnPropertyNames:Xs,getOwnPropertySymbols:Qs,getPrototypeOf:Zs}=Object,xt=globalThis,Ie=xt.trustedTypes,ti=Ie?Ie.emptyScript:"",ei=xt.reactiveElementPolyfillSupport,et=(s,e)=>s,Bt={toAttribute(s,e){switch(e){case Boolean:s=s?ti:null;break;case Object:case Array:s=s==null?s:JSON.stringify(s)}return s},fromAttribute(s,e){let t=s;switch(e){case Boolean:t=s!==null;break;case Number:t=s===null?null:Number(s);break;case Object:case Array:try{t=JSON.parse(s)}catch{t=null}}return t}},Ue=(s,e)=>!Gs(s,e),De={attribute:!0,type:String,converter:Bt,reflect:!1,useDefault:!1,hasChanged:Ue};Symbol.metadata??=Symbol("metadata"),xt.litPropertyMetadata??=new WeakMap;var R=class extends HTMLElement{static addInitializer(e){this._$Ei(),(this.l??=[]).push(e)}static get observedAttributes(){return this.finalize(),this._$Eh&&[...this._$Eh.keys()]}static createProperty(e,t=De){if(t.state&&(t.attribute=!1),this._$Ei(),this.prototype.hasOwnProperty(e)&&((t=Object.create(t)).wrapped=!0),this.elementProperties.set(e,t),!t.noAccessor){let n=Symbol(),i=this.getPropertyDescriptor(e,n,t);i!==void 0&&Ys(this.prototype,e,i)}}static getPropertyDescriptor(e,t,n){let{get:i,set:r}=Js(this.prototype,e)??{get(){return this[t]},set(o){this[t]=o}};return{get:i,set(o){let l=i?.call(this);r?.call(this,o),this.requestUpdate(e,l,n)},configurable:!0,enumerable:!0}}static getPropertyOptions(e){return this.elementProperties.get(e)??De}static _$Ei(){if(this.hasOwnProperty(et("elementProperties")))return;let e=Zs(this);e.finalize(),e.l!==void 0&&(this.l=[...e.l]),this.elementProperties=new Map(e.elementProperties)}static finalize(){if(this.hasOwnProperty(et("finalized")))return;if(this.finalized=!0,this._$Ei(),this.hasOwnProperty(et("properties"))){let t=this.properties,n=[...Xs(t),...Qs(t)];for(let i of n)this.createProperty(i,t[i])}let e=this[Symbol.metadata];if(e!==null){let t=litPropertyMetadata.get(e);if(t!==void 0)for(let[n,i]of t)this.elementProperties.set(n,i)}this._$Eh=new Map;for(let[t,n]of this.elementProperties){let i=this._$Eu(t,n);i!==void 0&&this._$Eh.set(i,t)}this.elementStyles=this.finalizeStyles(this.styles)}static finalizeStyles(e){let t=[];if(Array.isArray(e)){let n=new Set(e.flat(1/0).reverse());for(let i of n)t.unshift(Wt(i))}else e!==void 0&&t.push(Wt(e));return t}static _$Eu(e,t){let n=t.attribute;return n===!1?void 0:typeof n=="string"?n:typeof e=="string"?e.toLowerCase():void 0}constructor(){super(),this._$Ep=void 0,this.isUpdatePending=!1,this.hasUpdated=!1,this._$Em=null,this._$Ev()}_$Ev(){this._$ES=new Promise(e=>this.enableUpdating=e),this._$AL=new Map,this._$E_(),this.requestUpdate(),this.constructor.l?.forEach(e=>e(this))}addController(e){(this._$EO??=new Set).add(e),this.renderRoot!==void 0&&this.isConnected&&e.hostConnected?.()}removeController(e){this._$EO?.delete(e)}_$E_(){let e=new Map,t=this.constructor.elementProperties;for(let n of t.keys())this.hasOwnProperty(n)&&(e.set(n,this[n]),delete this[n]);e.size>0&&(this._$Ep=e)}createRenderRoot(){let e=this.shadowRoot??this.attachShadow(this.constructor.shadowRootOptions);return He(e,this.constructor.elementStyles),e}connectedCallback(){this.renderRoot??=this.createRenderRoot(),this.enableUpdating(!0),this._$EO?.forEach(e=>e.hostConnected?.())}enableUpdating(e){}disconnectedCallback(){this._$EO?.forEach(e=>e.hostDisconnected?.())}attributeChangedCallback(e,t,n){this._$AK(e,n)}_$ET(e,t){let n=this.constructor.elementProperties.get(e),i=this.constructor._$Eu(e,n);if(i!==void 0&&n.reflect===!0){let r=(n.converter?.toAttribute!==void 0?n.converter:Bt).toAttribute(t,n.type);this._$Em=e,r==null?this.removeAttribute(i):this.setAttribute(i,r),this._$Em=null}}_$AK(e,t){let n=this.constructor,i=n._$Eh.get(e);if(i!==void 0&&this._$Em!==i){let r=n.getPropertyOptions(i),o=typeof r.converter=="function"?{fromAttribute:r.converter}:r.converter?.fromAttribute!==void 0?r.converter:Bt;this._$Em=i;let l=o.fromAttribute(t,r.type);this[i]=l??this._$Ej?.get(i)??l,this._$Em=null}}requestUpdate(e,t,n,i=!1,r){if(e!==void 0){let o=this.constructor;if(i===!1&&(r=this[e]),n??=o.getPropertyOptions(e),!((n.hasChanged??Ue)(r,t)||n.useDefault&&n.reflect&&r===this._$Ej?.get(e)&&!this.hasAttribute(o._$Eu(e,n))))return;this.C(e,t,n)}this.isUpdatePending===!1&&(this._$ES=this._$EP())}C(e,t,{useDefault:n,reflect:i,wrapped:r},o){n&&!(this._$Ej??=new Map).has(e)&&(this._$Ej.set(e,o??t??this[e]),r!==!0||o!==void 0)||(this._$AL.has(e)||(this.hasUpdated||n||(t=void 0),this._$AL.set(e,t)),i===!0&&this._$Em!==e&&(this._$Eq??=new Set).add(e))}async _$EP(){this.isUpdatePending=!0;try{await this._$ES}catch(t){Promise.reject(t)}let e=this.scheduleUpdate();return e!=null&&await e,!this.isUpdatePending}scheduleUpdate(){return this.performUpdate()}performUpdate(){if(!this.isUpdatePending)return;if(!this.hasUpdated){if(this.renderRoot??=this.createRenderRoot(),this._$Ep){for(let[i,r]of this._$Ep)this[i]=r;this._$Ep=void 0}let n=this.constructor.elementProperties;if(n.size>0)for(let[i,r]of n){let{wrapped:o}=r,l=this[i];o!==!0||this._$AL.has(i)||l===void 0||this.C(i,void 0,r,l)}}let e=!1,t=this._$AL;try{e=this.shouldUpdate(t),e?(this.willUpdate(t),this._$EO?.forEach(n=>n.hostUpdate?.()),this.update(t)):this._$EM()}catch(n){throw e=!1,this._$EM(),n}e&&this._$AE(t)}willUpdate(e){}_$AE(e){this._$EO?.forEach(t=>t.hostUpdated?.()),this.hasUpdated||(this.hasUpdated=!0,this.firstUpdated(e)),this.updated(e)}_$EM(){this._$AL=new Map,this.isUpdatePending=!1}get updateComplete(){return this.getUpdateComplete()}getUpdateComplete(){return this._$ES}shouldUpdate(e){return!0}update(e){this._$Eq&&=this._$Eq.forEach(t=>this._$ET(t,this[t])),this._$EM()}updated(e){}firstUpdated(e){}};R.elementStyles=[],R.shadowRootOptions={mode:"open"},R[et("elementProperties")]=new Map,R[et("finalized")]=new Map,ei?.({ReactiveElement:R}),(xt.reactiveElementVersions??=[]).push("2.1.2");var Gt=globalThis,ze=s=>s,bt=Gt.trustedTypes,je=bt?bt.createPolicy("lit-html",{createHTML:s=>s}):void 0,Yt="$lit$",T=`lit$${Math.random().toFixed(9).slice(2)}$`,Jt="?"+T,ni=`<${Jt}>`,z=document,st=()=>z.createComment(""),it=s=>s===null||typeof s!="object"&&typeof s!="function",Xt=Array.isArray,Fe=s=>Xt(s)||typeof s?.[Symbol.iterator]=="function",Ft=`[ 	
\f\r]`,nt=/<(?:(!--|\/[^a-zA-Z])|(\/?[a-zA-Z][^>\s]*)|(\/?$))/g,qe=/-->/g,Ve=/>/g,D=RegExp(`>|${Ft}(?:([^\\s"'>=/]+)(${Ft}*=${Ft}*(?:[^ 	
\f\r"'\`<>=]|("|')|))|$)`,"g"),Ke=/'/g,We=/"/g,Ge=/^(?:script|style|textarea|title)$/i,Qt=s=>(e,...t)=>({_$litType$:s,strings:e,values:t}),u=Qt(1),kr=Qt(2),Sr=Qt(3),w=Symbol.for("lit-noChange"),h=Symbol.for("lit-nothing"),Be=new WeakMap,U=z.createTreeWalker(z,129);function Ye(s,e){if(!Xt(s)||!s.hasOwnProperty("raw"))throw Error("invalid template strings array");return je!==void 0?je.createHTML(e):e}var Je=(s,e)=>{let t=s.length-1,n=[],i,r=e===2?"<svg>":e===3?"<math>":"",o=nt;for(let l=0;l<t;l++){let a=s[l],d,c,p=-1,g=0;for(;g<a.length&&(o.lastIndex=g,c=o.exec(a),c!==null);)g=o.lastIndex,o===nt?c[1]==="!--"?o=qe:c[1]!==void 0?o=Ve:c[2]!==void 0?(Ge.test(c[2])&&(i=RegExp("</"+c[2],"g")),o=D):c[3]!==void 0&&(o=D):o===D?c[0]===">"?(o=i??nt,p=-1):c[1]===void 0?p=-2:(p=o.lastIndex-c[2].length,d=c[1],o=c[3]===void 0?D:c[3]==='"'?We:Ke):o===We||o===Ke?o=D:o===qe||o===Ve?o=nt:(o=D,i=void 0);let f=o===D&&s[l+1].startsWith("/>")?" ":"";r+=o===nt?a+ni:p>=0?(n.push(d),a.slice(0,p)+Yt+a.slice(p)+T+f):a+T+(p===-2?l:f)}return[Ye(s,r+(s[t]||"<?>")+(e===2?"</svg>":e===3?"</math>":"")),n]},rt=class s{constructor({strings:e,_$litType$:t},n){let i;this.parts=[];let r=0,o=0,l=e.length-1,a=this.parts,[d,c]=Je(e,t);if(this.el=s.createElement(d,n),U.currentNode=this.el.content,t===2||t===3){let p=this.el.content.firstChild;p.replaceWith(...p.childNodes)}for(;(i=U.nextNode())!==null&&a.length<l;){if(i.nodeType===1){if(i.hasAttributes())for(let p of i.getAttributeNames())if(p.endsWith(Yt)){let g=c[o++],f=i.getAttribute(p).split(T),x=/([.?@])?(.*)/.exec(g);a.push({type:1,index:r,name:x[2],strings:f,ctor:x[1]==="."?vt:x[1]==="?"?yt:x[1]==="@"?wt:q}),i.removeAttribute(p)}else p.startsWith(T)&&(a.push({type:6,index:r}),i.removeAttribute(p));if(Ge.test(i.tagName)){let p=i.textContent.split(T),g=p.length-1;if(g>0){i.textContent=bt?bt.emptyScript:"";for(let f=0;f<g;f++)i.append(p[f],st()),U.nextNode(),a.push({type:2,index:++r});i.append(p[g],st())}}}else if(i.nodeType===8)if(i.data===Jt)a.push({type:2,index:r});else{let p=-1;for(;(p=i.data.indexOf(T,p+1))!==-1;)a.push({type:7,index:r}),p+=T.length-1}r++}}static createElement(e,t){let n=z.createElement("template");return n.innerHTML=e,n}};function j(s,e,t=s,n){if(e===w)return e;let i=n!==void 0?t._$Co?.[n]:t._$Cl,r=it(e)?void 0:e._$litDirective$;return i?.constructor!==r&&(i?._$AO?.(!1),r===void 0?i=void 0:(i=new r(s),i._$AT(s,t,n)),n!==void 0?(t._$Co??=[])[n]=i:t._$Cl=i),i!==void 0&&(e=j(s,i._$AS(s,e.values),i,n)),e}var $t=class{constructor(e,t){this._$AV=[],this._$AN=void 0,this._$AD=e,this._$AM=t}get parentNode(){return this._$AM.parentNode}get _$AU(){return this._$AM._$AU}u(e){let{el:{content:t},parts:n}=this._$AD,i=(e?.creationScope??z).importNode(t,!0);U.currentNode=i;let r=U.nextNode(),o=0,l=0,a=n[0];for(;a!==void 0;){if(o===a.index){let d;a.type===2?d=new B(r,r.nextSibling,this,e):a.type===1?d=new a.ctor(r,a.name,a.strings,this,e):a.type===6&&(d=new kt(r,this,e)),this._$AV.push(d),a=n[++l]}o!==a?.index&&(r=U.nextNode(),o++)}return U.currentNode=z,i}p(e){let t=0;for(let n of this._$AV)n!==void 0&&(n.strings!==void 0?(n._$AI(e,n,t),t+=n.strings.length-2):n._$AI(e[t])),t++}},B=class s{get _$AU(){return this._$AM?._$AU??this._$Cv}constructor(e,t,n,i){this.type=2,this._$AH=h,this._$AN=void 0,this._$AA=e,this._$AB=t,this._$AM=n,this.options=i,this._$Cv=i?.isConnected??!0}get parentNode(){let e=this._$AA.parentNode,t=this._$AM;return t!==void 0&&e?.nodeType===11&&(e=t.parentNode),e}get startNode(){return this._$AA}get endNode(){return this._$AB}_$AI(e,t=this){e=j(this,e,t),it(e)?e===h||e==null||e===""?(this._$AH!==h&&this._$AR(),this._$AH=h):e!==this._$AH&&e!==w&&this._(e):e._$litType$!==void 0?this.$(e):e.nodeType!==void 0?this.T(e):Fe(e)?this.k(e):this._(e)}O(e){return this._$AA.parentNode.insertBefore(e,this._$AB)}T(e){this._$AH!==e&&(this._$AR(),this._$AH=this.O(e))}_(e){this._$AH!==h&&it(this._$AH)?this._$AA.nextSibling.data=e:this.T(z.createTextNode(e)),this._$AH=e}$(e){let{values:t,_$litType$:n}=e,i=typeof n=="number"?this._$AC(e):(n.el===void 0&&(n.el=rt.createElement(Ye(n.h,n.h[0]),this.options)),n);if(this._$AH?._$AD===i)this._$AH.p(t);else{let r=new $t(i,this),o=r.u(this.options);r.p(t),this.T(o),this._$AH=r}}_$AC(e){let t=Be.get(e.strings);return t===void 0&&Be.set(e.strings,t=new rt(e)),t}k(e){Xt(this._$AH)||(this._$AH=[],this._$AR());let t=this._$AH,n,i=0;for(let r of e)i===t.length?t.push(n=new s(this.O(st()),this.O(st()),this,this.options)):n=t[i],n._$AI(r),i++;i<t.length&&(this._$AR(n&&n._$AB.nextSibling,i),t.length=i)}_$AR(e=this._$AA.nextSibling,t){for(this._$AP?.(!1,!0,t);e!==this._$AB;){let n=ze(e).nextSibling;ze(e).remove(),e=n}}setConnected(e){this._$AM===void 0&&(this._$Cv=e,this._$AP?.(e))}},q=class{get tagName(){return this.element.tagName}get _$AU(){return this._$AM._$AU}constructor(e,t,n,i,r){this.type=1,this._$AH=h,this._$AN=void 0,this.element=e,this.name=t,this._$AM=i,this.options=r,n.length>2||n[0]!==""||n[1]!==""?(this._$AH=Array(n.length-1).fill(new String),this.strings=n):this._$AH=h}_$AI(e,t=this,n,i){let r=this.strings,o=!1;if(r===void 0)e=j(this,e,t,0),o=!it(e)||e!==this._$AH&&e!==w,o&&(this._$AH=e);else{let l=e,a,d;for(e=r[0],a=0;a<r.length-1;a++)d=j(this,l[n+a],t,a),d===w&&(d=this._$AH[a]),o||=!it(d)||d!==this._$AH[a],d===h?e=h:e!==h&&(e+=(d??"")+r[a+1]),this._$AH[a]=d}o&&!i&&this.j(e)}j(e){e===h?this.element.removeAttribute(this.name):this.element.setAttribute(this.name,e??"")}},vt=class extends q{constructor(){super(...arguments),this.type=3}j(e){this.element[this.name]=e===h?void 0:e}},yt=class extends q{constructor(){super(...arguments),this.type=4}j(e){this.element.toggleAttribute(this.name,!!e&&e!==h)}},wt=class extends q{constructor(e,t,n,i,r){super(e,t,n,i,r),this.type=5}_$AI(e,t=this){if((e=j(this,e,t,0)??h)===w)return;let n=this._$AH,i=e===h&&n!==h||e.capture!==n.capture||e.once!==n.once||e.passive!==n.passive,r=e!==h&&(n===h||i);i&&this.element.removeEventListener(this.name,this,n),r&&this.element.addEventListener(this.name,this,e),this._$AH=e}handleEvent(e){typeof this._$AH=="function"?this._$AH.call(this.options?.host??this.element,e):this._$AH.handleEvent(e)}},kt=class{constructor(e,t,n){this.element=e,this.type=6,this._$AN=void 0,this._$AM=t,this.options=n}get _$AU(){return this._$AM._$AU}_$AI(e){j(this,e)}},Xe={M:Yt,P:T,A:Jt,C:1,L:Je,R:$t,D:Fe,V:j,I:B,H:q,N:yt,U:wt,B:vt,F:kt},si=Gt.litHtmlPolyfillSupport;si?.(rt,B),(Gt.litHtmlVersions??=[]).push("3.3.3");var Qe=(s,e,t)=>{let n=t?.renderBefore??e,i=n._$litPart$;if(i===void 0){let r=t?.renderBefore??null;n._$litPart$=i=new B(e.insertBefore(st(),r),r,void 0,t??{})}return i._$AI(s),i};var Zt=globalThis,k=class extends R{constructor(){super(...arguments),this.renderOptions={host:this},this._$Do=void 0}createRenderRoot(){let e=super.createRenderRoot();return this.renderOptions.renderBefore??=e.firstChild,e}update(e){let t=this.render();this.hasUpdated||(this.renderOptions.isConnected=this.isConnected),super.update(e),this._$Do=Qe(t,this.renderRoot,this.renderOptions)}connectedCallback(){super.connectedCallback(),this._$Do?.setConnected(!0)}disconnectedCallback(){super.disconnectedCallback(),this._$Do?.setConnected(!1)}render(){return w}};k._$litElement$=!0,k.finalized=!0,Zt.litElementHydrateSupport?.({LitElement:k});var ii=Zt.litElementPolyfillSupport;ii?.({LitElement:k});(Zt.litElementVersions??=[]).push("4.2.2");import{api as pr,components as Oe,gateway as Ne,installed as Ws,navigate as hr,place as fr,subscribe as Bs}from"/m/ui/client.js";var S={ATTRIBUTE:1,CHILD:2,PROPERTY:3,BOOLEAN_ATTRIBUTE:4,EVENT:5,ELEMENT:6},V=s=>(...e)=>({_$litDirective$:s,values:e}),N=class{constructor(e){}get _$AU(){return this._$AM._$AU}_$AT(e,t,n){this._$Ct=e,this._$AM=t,this._$Ci=n}_$AS(e,t){return this.update(e,t)}update(e,t){return this.render(...t)}};var{I:ri}=Xe,Ze=s=>s;var St=s=>s.strings===void 0,tn=()=>document.createComment(""),F=(s,e,t)=>{let n=s._$AA.parentNode,i=e===void 0?s._$AB:e._$AA;if(t===void 0){let r=n.insertBefore(tn(),i),o=n.insertBefore(tn(),i);t=new ri(r,o,s,s.options)}else{let r=t._$AB.nextSibling,o=t._$AM,l=o!==s;if(l){let a;t._$AQ?.(s),t._$AM=s,t._$AP!==void 0&&(a=s._$AU)!==o._$AU&&t._$AP(a)}if(r!==i||l){let a=t._$AA;for(;a!==r;){let d=Ze(a).nextSibling;Ze(n).insertBefore(a,i),a=d}}}return t},P=(s,e,t=s)=>(s._$AI(e,t),s),oi={},At=(s,e=oi)=>s._$AH=e,en=s=>s._$AH,_t=s=>{s._$AR(),s._$AA.remove()};var nn=(s,e,t)=>{let n=new Map;for(let i=e;i<=t;i++)n.set(s[i],i);return n},sn=V(class extends N{constructor(s){if(super(s),s.type!==S.CHILD)throw Error("repeat() can only be used in text expressions")}dt(s,e,t){let n;t===void 0?t=e:e!==void 0&&(n=e);let i=[],r=[],o=0;for(let l of s)i[o]=n?n(l,o):o,r[o]=t(l,o),o++;return{values:r,keys:i}}render(s,e,t){return this.dt(s,e,t).values}update(s,[e,t,n]){let i=en(s),{values:r,keys:o}=this.dt(e,t,n);if(!Array.isArray(i))return this.ut=o,r;let l=this.ut??=[],a=[],d,c,p=0,g=i.length-1,f=0,x=r.length-1;for(;p<=g&&f<=x;)if(i[p]===null)p++;else if(i[g]===null)g--;else if(l[p]===o[f])a[f]=P(i[p],r[f]),p++,f++;else if(l[g]===o[x])a[x]=P(i[g],r[x]),g--,x--;else if(l[p]===o[x])a[x]=P(i[p],r[x]),F(s,a[x+1],i[p]),p++,x--;else if(l[g]===o[f])a[f]=P(i[g],r[f]),F(s,i[p],i[g]),g--,f++;else if(d===void 0&&(d=nn(o,f,x),c=nn(l,p,g)),d.has(l[p]))if(d.has(l[g])){let m=c.get(o[f]),b=m!==void 0?i[m]:null;if(b===null){let v=F(s,i[p]);P(v,r[f]),a[f]=v}else a[f]=P(b,r[f]),F(s,i[p],b),i[m]=null;f++}else _t(i[g]),g--;else _t(i[p]),p++;for(;f<=x;){let m=F(s,a[x+1]);P(m,r[f]),a[f++]=m}for(;p<=g;){let m=i[p++];m!==null&&_t(m)}return this.ut=o,At(s,a),w}});import{components as Sn,gateway as $n,installed as vn,navigate as di,place as ui,subscribe as ci}from"/m/ui/client.js";function rn(s){if(typeof s!="object"||s===null)return null;let e=s;if(!Array.isArray(e.parts))return null;let t=[];for(let r of e.parts)typeof r?.text!="string"||r.text===""||t.push({text:r.text,heavy:r.heavy===!0});let n=typeof e.needs=="number"&&Number.isFinite(e.needs)&&e.needs>0?e.needs:0,i=e.opens===!0;return{parts:t,time:typeof e.time=="string"?e.time:"",needs:n,opens:i,open:i&&e.open===!0}}function te(s){let e=s.filter(n=>n.report!==null),t=n=>n.report?.needs||1/0;return e.map((n,i)=>({entry:n,at:i})).sort((n,i)=>{let[r,o]=[t(n.entry),t(i.entry)];return(r===o?0:r<o?-1:1)||n.entry.order-i.entry.order||n.at-i.at}).map(n=>n.entry)}function on(s){return[...te(s),...s.filter(e=>e.report===null)]}function an(s){return s.some(e=>(e.report?.needs??0)>0)}function ln(s){return s.opens?s.open?"held":"toggle":"link"}function Et(s,e){return s===null||!s.opens?!1:s.open||e}var dn=1100,ai=340;function un(s){if(typeof s!="object"||s===null)return 0;let e=s.width;return typeof e=="number"&&Number.isFinite(e)&&e>0?e:0}function cn(s){return s>0?`calc(50% - ${ai+s/2}px)`:""}function pn(s){return s.state==="present"?{tone:"ok",text:"installed"}:{tone:"fail",text:s.reason?`${s.state}: ${s.reason}`:s.state}}function hn(s){let e=[];s.page&&s.export_error?e.push({tone:"fail",text:`Its page can't be served: ${s.export_error}`}):s.page&&!s.mounted&&s.state==="present"&&e.push({tone:"warn",text:"Its page is not mounted yet."});let t=s.components.map(n=>n.title||n.name);t.length&&e.push({tone:null,text:`Components: ${t.join(", ")}`});for(let n of s.refused)e.push({tone:"warn",text:`${n.name} is not shown: ${n.reason}`});return e}function ne(s){let e=t=>t.name==="ui"?0:t.state==="present"?1:2;return[...s].sort((t,n)=>e(t)-e(n)||(t.name<n.name?-1:t.name>n.name?1:0))}function fn(s){let e=[];for(let t of ne(s))if(t.state==="present")for(let n of[...t.components].sort((i,r)=>i.name<r.name?-1:1))n.home&&n.place==="block"&&!n.home_as&&e.push({module:t.name,name:n.name,title:n.title});return e}var li=500;function gn(s,e){let t=[];for(let i of s)if(i.state==="present")for(let r of i.components)!r.home||r.place!=="block"||r.home_as!==e||t.push({module:i.name,name:r.name,title:r.title,order:typeof r.order=="number"?r.order:li});let n=(i,r)=>i<r?-1:i>r?1:0;return t.sort((i,r)=>i.order-r.order||n(i.module,r.module)||n(i.name,r.name))}function mn(s){return gn(s,"row")}function xn(s){return gn(s,"main")[0]??null}var ee={fail:0,warn:1,off:2,ok:3};function bn(s){return s.map(e=>({...e,tone:e.state in ee?e.state:"warn"})).sort((e,t)=>ee[e.tone]-ee[t.tone])}function se(s,e,t){let n=typeof t=="object"&&t!==null?t:{},i=typeof n.log=="string"&&n.log?n.log:null,r=i?[`Its log: ${i}`]:[];switch(e===0?"network":n.error){case"start":{let o=typeof n.exit=="number"?n.exit:null;return{title:`${s}'s page server did not start`,lines:[o===null?"It gave no ready line within 10 s and was stopped.":`It exited with code ${o}.`,...r,"The next try is at the first request after 10 s."]}}case"unreachable":return{title:`${s}'s page server can't be reached`,lines:["The shell started it but could not connect to it.",...r]};case"upstream":return{title:`${s}'s page server gave no answer`,lines:[...r]};case"timeout":return{title:`${s}'s page server is not answering`,lines:["No answer came within 30 s."]};case"stopping":return{title:"The shell is stopping",lines:["Run moxi ui open to start it again."]};case"network":return{title:"No answer from the shell",lines:["The shell may have stopped. Run moxi ui open to start it again."]};default:return null}}async function Rt(s,e,t){let n=async()=>{let l=null;try{l=await s()}catch(a){console.error(a)}if(!t()){l?.remove();return}return l},i=await n();if(i===void 0)return null;if(i!==null)return{placed:i};let r=await e();if(!t())return null;if(r!==null)return{failure:r};let o=await n();return o===void 0?null:o!==null?{placed:o}:{failure:null}}async function Tt(s,e){let t;try{t=await fetch(e,{credentials:"same-origin",cache:"no-store"})}catch{return se(s,0,null)}if(t.ok)return null;let n=null;try{n=await t.json()}catch{n=null}return se(s,t.status,n)}var yn="moxi-ui-home",pi="moxi-home-row",hi="moxi-home-side",ie="--moxi-home-side-margin";function re(s){return Sn(s.module).find(e=>e.name===s.name)?.url??""}async function wn(s,e,t){let n=re(e),i=await Rt(()=>ui(s,e.module,e.name),async()=>n===""?"no script":await Tt(e.module,n),t);return i!==null&&"placed"in i}function kn(s){let e=s.activeElement;for(;e?.shadowRoot?.activeElement;)e=e.shadowRoot.activeElement;return e}var oe=class extends k{constructor(){super();this.modules=null;this.rows=[];this.main=null;this.loading=!1;this.#t=document.createElement("div");this.#u="";this.#e=0;this.#i=null;this.#l=null;this.#r=null;this.#t.addEventListener(hi,t=>{t.stopPropagation(),this.#a(t.target,un(t.detail))}),new MutationObserver(()=>{this.#l!==null&&!this.#t.contains(this.#l)&&this.#a(null,0)}).observe(this.#t,{childList:!0,subtree:!0})}static{this.styles=E`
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
    :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: -2px; }
    [hidden] { display: none; }
    @media (min-width: ${tt(dn)}px) {
      :host { margin-left: var(${tt(ie)}, auto); }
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
  `}static{this.properties={modules:{state:!0},rows:{state:!0},main:{state:!0},loading:{state:!0}}}#t;#u;#e;#i;#l;#r;connectedCallback(){super.connectedCallback(),this.#i=ci("ui","modules",t=>{this.modules=Array.isArray(t?.modules)?t.modules:[]})}disconnectedCallback(){super.disconnectedCallback(),this.#i?.(),this.#i=null}willUpdate(t){this.#r=this.#d(),!(!t.has("modules")||this.modules===null)&&(this.#f(mn(this.modules).filter(n=>vn(n.module))),$n()||this.#g(xn(this.modules.filter(n=>vn(n.name)))))}updated(){let t=this.#r;this.#r=null,t!==null&&t.isConnected&&kn(document)!==t&&t.focus()}#d(){let t=this.renderRoot,n=t.activeElement;if(n===null||!t.querySelector(".rows")?.contains(n))return null;let i=kn(t);return i instanceof HTMLElement?i:null}#f(t){let n=new Map(this.rows.map(i=>[i.key,i]));this.rows=t.map(i=>{let r=`${i.module}.${i.name}`,o=re(i),l=n.get(r);if(l!==void 0&&l.url===o)return Object.assign(l,i);let a=document.createElement("div");a.className="seat",a.hidden=!0;let d={...i,key:r,url:o,host:a,report:null,clicked:!1};return a.addEventListener(pi,c=>{c.stopPropagation(),this.#o(d,c.detail)}),wn(a,i,()=>this.rows.includes(d)),d})}#o(t,n){t.report=rn(n),(t.report===null||!t.report.opens||t.report.open)&&(t.clicked=!1),this.#n(t),this.requestUpdate()}#n(t){let n=Et(t.report,t.clicked);t.host.hidden=!n,t.host.firstElementChild?.toggleAttribute("open",n)}#s(t){t.clicked=!t.clicked,this.#n(t),this.requestUpdate()}#a(t,n){this.#l=n>0?t:null,n>0?this.style.setProperty(ie,cn(n)):this.style.removeProperty(ie)}async#g(t){let n=t===null?"":`${t.module}.${t.name} ${re(t)}`;if(n===this.#u)return;this.#u=n;let i=this.#e+=1;if(this.#t.replaceChildren(),this.main=null,this.loading=t!==null,t===null)return;let r=await wn(this.#t,t,()=>i===this.#e);i===this.#e&&(this.loading=!1,r&&(this.main=n))}render(){if(this.modules===null)return h;let t=te(this.rows),n=$n();return u`
      ${n?h:u`<section class="spot">${this.#t}${this.main===null&&!this.loading&&!an(this.rows)?u`<p class="quiet">Nothing needs you.</p>`:h}</section>`}
      <nav class=${n?"rows phone":"rows"} aria-label="Now" ?hidden=${t.length===0}>
        ${sn(on(this.rows),i=>i.key,i=>u`<div
          class=${Et(i.report,i.clicked)?"entry open":"entry"} data-row=${i.key}
          ?hidden=${i.report===null}>
          ${i.report===null?h:this.#$(i,i.report)}${i.host}</div>`)}
      </nav>`}#$(t,n){let i=ln(n),r=Et(n,t.clicked),o=u`<span class="label">${t.title}</span><span class="fact">${n.parts.map(a=>a.heavy?u`<span class="heavy">${a.text}</span>`:a.text)}</span><span class="time">${i==="toggle"&&r?"Hide":n.time}</span>`;if(i==="toggle")return u`<button type="button" class="row" aria-expanded=${r?"true":"false"}
        @click=${()=>this.#s(t)}>${o}</button>`;let l=t.module==="ui"?"modules":"";return i==="held"||!Sn(t.module).some(a=>a.name==="page")?u`<div class="row">${o}</div>`:u`<a class="row" href=${`/m/${t.module}/${l}`} @click=${a=>{a.button!==0||a.metaKey||a.ctrlKey||a.shiftKey||a.altKey||(a.preventDefault(),di(t.module,l))}}>${o}</a>`}};customElements.get(yn)||customElements.define(yn,oe);var C=V(class extends N{constructor(s){if(super(s),s.type!==S.PROPERTY&&s.type!==S.ATTRIBUTE&&s.type!==S.BOOLEAN_ATTRIBUTE)throw Error("The `live` directive is not allowed on child or event bindings");if(!St(s))throw Error("`live` bindings can only contain a single expression")}render(s){return s}update(s,[e]){if(e===w||e===h)return e;let t=s.element,n=s.name;if(s.type===S.PROPERTY){if(e===t[n])return w}else if(s.type===S.BOOLEAN_ATTRIBUTE){if(!!e===t.hasAttribute(n))return w}else if(s.type===S.ATTRIBUTE&&t.getAttribute(n)===e+"")return w;return At(s),e}});var ot=(s,e)=>{let t=s._$AN;if(t===void 0)return!1;for(let n of t)n._$AO?.(e,!1),ot(n,e);return!0},Ct=s=>{let e,t;do{if((e=s._$AM)===void 0)break;t=e._$AN,t.delete(s),s=e}while(t?.size===0)},An=s=>{for(let e;e=s._$AM;s=e){let t=e._$AN;if(t===void 0)e._$AN=t=new Set;else if(t.has(s))break;t.add(s),mi(e)}};function fi(s){this._$AN!==void 0?(Ct(this),this._$AM=s,An(this)):this._$AM=s}function gi(s,e=!1,t=0){let n=this._$AH,i=this._$AN;if(i!==void 0&&i.size!==0)if(e)if(Array.isArray(n))for(let r=t;r<n.length;r++)ot(n[r],!1),Ct(n[r]);else n!=null&&(ot(n,!1),Ct(n));else ot(this,s)}var mi=s=>{s.type==S.CHILD&&(s._$AP??=gi,s._$AQ??=fi)},Mt=class extends N{constructor(){super(...arguments),this._$AN=void 0}_$AT(e,t,n){super._$AT(e,t,n),An(this),this.isConnected=e._$AU}_$AO(e,t=!0){e!==this.isConnected&&(this.isConnected=e,e?this.reconnected?.():this.disconnected?.()),t&&(ot(this,e),Ct(this))}setValue(e){if(St(this._$Ct))this._$Ct._$AI(e,this);else{let t=[...this._$Ct._$AH];t[this._$Ci]=e,this._$Ct._$AI(t,this,0)}}disconnected(){}reconnected(){}};var ae=new WeakMap,_n=V(class extends Mt{render(s){return h}update(s,[e]){let t=e!==this.G;return t&&this.rt(void 0),(t||this.lt!==this.ct)&&(this.G=e,this.ht=s.options?.host,this.rt(this.ct=s.element)),h}rt(s){if(this.G!==void 0)if(this.isConnected||(s=void 0),typeof this.G=="function"){let e=this.ht??globalThis,t=ae.get(e);t===void 0&&(t=new WeakMap,ae.set(e,t)),t.get(this.G)!==void 0&&this.G.call(this.ht,void 0),t.set(this.G,s),s!==void 0&&this.G.call(this.ht,s)}else this.G.value=s}get lt(){return typeof this.G=="function"?ae.get(this.ht??globalThis)?.get(this.G):this.G?.value}disconnected(){this.lt===this.ct&&this.rt(void 0)}reconnected(){this.rt(this.ct)}});import{api as qt,components as er,holdLeave as nr,installed as sr,setAddress as qs,setTheme as ir}from"/m/ui/client.js";function at(s){let e=s===null?NaN:Date.parse(s);return Number.isNaN(e)?"":new Date(e).toLocaleTimeString([],{hour:"2-digit",minute:"2-digit"})}var le="Phone",Rn="No phone is paired.",Tn="The pairing link is too long for a QR code; open it on the phone by hand.",Cn="That pairing code has expired.",Mn="The phone then asks for a name and a passkey. It will read Moxi's pages; it cannot launch, send or change a setting.",de="Pair a phone",On="Copy the link instead",Nn="Activity",Pn="Nothing yet.",Ln=3e3,Ot=3e4,xi=["internet","tailnet"];function lt(s){return typeof s=="string"&&s!==""?s:null}function Hn(s){if(typeof s!="object"||s===null)return null;let e=s;if(typeof e.installed!="boolean"||typeof e.switch!="boolean"||typeof e.on!="boolean")return null;let t=typeof e.port=="number"&&Number.isInteger(e.port)?e.port:null,n=typeof e.exposure=="string"&&xi.includes(e.exposure)?e.exposure:null;return{installed:e.installed,switch:e.switch,on:e.on,host:lt(e.host),port:t,exposure:n,reads_only:e.reads_only===!0,problem:lt(e.problem)}}function G(s,e,t){if(s===0)return`No answer from the shell, so ${t} failed.`;if(s===403)return"This browser is signed out.";let n=typeof e=="object"&&e!==null?e:{};return lt(n.refused)??lt(n.conflict)??lt(n.error)??`The shell answered ${s} for ${t}.`}function In(s,e){return`The phone's state can't be read: ${G(s,e,"reading it")}`}function Dn(s){if(!s.switch)return null;if(s.on){let n=[s.host!==null?`At ${s.host}${s.port!==null?`:${s.port}`:""}.`:null,s.reads_only?"Phones read only.":null].filter(i=>i!==null);return n.length>0?n.join(" "):null}let e=s.problem?.trim().replace(/\.+$/,"")??"";return e!==""?`Phones can't reach it now: ${e}.`:"Phones can't reach it now."}var bi=["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"],$i=["Sun","Mon","Tue","Wed","Thu","Fri","Sat"],vi=864e5;function En(s){return Math.round(Date.UTC(s.getFullYear(),s.getMonth(),s.getDate())/vi)}function Un(s,e){let t=En(s)-En(e);return t===0?"today":t===-1?"yesterday":t===1?"tomorrow":Math.abs(t)<=6?$i[s.getDay()]:`${bi[s.getMonth()]} ${s.getDate()}`}function ue(s){return Number.isFinite(s)&&s>0?new Date(s*1e3):null}function yi(s,e){let t=ue(s);return t===null?"never":`${Un(t,e)} ${at(t.toISOString())}`}function wi(s){let e=ue(s);return e===null?"":at(e.toISOString())}function zn(s,e){let t=ue(s.created),n=[`paired ${t===null?"never":Un(t,e)}`,`last sign-in ${yi(s.used,e)}`,s.passkey?"passkey":"no passkey"];return s.stale&&n.push("the address changed; pair it again"),n.join(" · ")}function jn(s){return{ask:`Revoke ${s}?`,why:"It is signed out within two seconds and must be paired again to come back.",keep:"Keep it",button:`Revoke ${s}`}}function qn(s){return s.passkey?`Revoked ${s.name}. Its passkey stays on the phone until you remove it in the phone's settings.`:`Revoked ${s.name}.`}function Vn(s,e){return s.find(t=>!e.has(t.id))??null}function Kn(s){return`Paired: ${s}.`}function Wn(s,e){let t=wi(s),n=e==="tailnet"?", and only for a phone on your tailnet":"";return{lead:"Scan this with the phone's camera.",rest:`It works once${t?`, until ${t}`:""}${n}.`}}function Bn(s,e,t){let n=new Map(e.map(i=>[i.id,i.name]));return[...s].filter(([,i])=>i.length>0).map(([i,r])=>`${n.get(i)??i} signed in ${r.map(t).join(", ")}.`)}var ce="moxi-install-choices";import{api as Nt}from"/m/ui/client.js";var Fn=[-1,10,16,26,18,24,16,18,22,22,26,30,22,22,24,24,28,28,26,26,26,26,28,28,28,28,28,28,28,28,28,28,28,28,28,28,28,28,28,28,28],Gn=[-1,1,1,1,2,2,4,4,4,5,5,5,8,9,9,10,10,11,13,14,16,17,17,18,20,21,23,25,26,28,29,31,33,35,37,38,40,43,45,47,49],ki=0;function _(s,e){return(s>>>e&1)!==0}function Yn(s){let e=(16*s+128)*s+64;if(s>=2){let t=Math.floor(s/7)+2;e-=(25*t-10)*t-55,s>=7&&(e-=36)}return e}function Si(s){return Math.floor(Yn(s)/8)-Fn[s]*Gn[s]}function Ai(s){if(s===1)return[];let e=Math.floor(s/7)+2,t=Math.floor((s*8+e*3+5)/(e*4-4))*2,n=[6];for(let i=s*4+10;n.length<e;i-=t)n.splice(1,0,i);return n}function pe(s,e){let t=0;for(let n=7;n>=0;n--)t=t<<1^(t>>>7)*285,t^=(e>>>n&1)*s;return t}function _i(s){let e=new Array(s).fill(0);e[s-1]=1;let t=1;for(let n=0;n<s;n++){for(let i=0;i<e.length;i++)e[i]=pe(e[i],t),i+1<e.length&&(e[i]^=e[i+1]);t=pe(t,2)}return e}function Ei(s,e){let t=new Array(e.length).fill(0);for(let n of s){let i=n^t.shift();t.push(0),e.forEach((r,o)=>{t[o]^=pe(r,i)})}return t}function Ri(s,e){let t=Gn[e],n=Fn[e],i=Math.floor(Yn(e)/8),r=t-i%t,o=Math.floor(i/t),l=_i(n),a=[];for(let c=0,p=0;c<t;c++){let g=s.slice(p,p+o-n+(c<r?0:1));p+=g.length;let f=Ei(g,l);c<r&&g.push(0),a.push(g.concat(f))}let d=[];for(let c=0;c<a[0].length;c++)a.forEach((p,g)=>{(c!==o-n||g>=r)&&d.push(p[c])});return d}function Ti(s,e){let t=Si(e)*8,n=[],i=(l,a)=>{for(let d=a-1;d>=0;d--)n.push(l>>>d&1)},r=e<=9?8:16;if(s.length>=2**r)return null;i(4,4),i(s.length,r);for(let l of s)i(l,8);if(n.length>t)return null;i(0,Math.min(4,t-n.length)),i(0,(8-n.length%8)%8);let o=[];for(let l=0;l<n.length;l+=8)o.push(n.slice(l,l+8).reduce((a,d)=>a<<1|d,0));for(let l=236;o.length<t/8;l^=253)o.push(l);return o}var he=class{constructor(e){this.version=e,this.size=e*4+17,this.dark=Array.from({length:this.size},()=>new Array(this.size).fill(!1)),this.fixed=Array.from({length:this.size},()=>new Array(this.size).fill(!1))}set(e,t,n){this.dark[t][e]=n,this.fixed[t][e]=!0}patterns(){let{size:e}=this;for(let i=0;i<e;i++)this.set(6,i,i%2===0),this.set(i,6,i%2===0);for(let[i,r]of[[3,3],[e-4,3],[3,e-4]])for(let o=-4;o<=4;o++)for(let l=-4;l<=4;l++){let a=i+l,d=r+o,c=Math.max(Math.abs(l),Math.abs(o));a>=0&&a<e&&d>=0&&d<e&&this.set(a,d,c!==2&&c!==4)}let t=Ai(this.version),n=t.length-1;if(t.forEach((i,r)=>t.forEach((o,l)=>{if(!(r===0&&l===0||r===0&&l===n||r===n&&l===0))for(let a=-2;a<=2;a++)for(let d=-2;d<=2;d++)this.set(i+d,o+a,Math.max(Math.abs(d),Math.abs(a))!==1)})),this.format(0),this.version>=7){let i=this.version;for(let o=0;o<12;o++)i=i<<1^(i>>>11)*7973;let r=this.version<<12|i;for(let o=0;o<18;o++){let l=e-11+o%3,a=Math.floor(o/3);this.set(l,a,_(r,o)),this.set(a,l,_(r,o))}}}format(e){let t=ki<<3|e,n=t;for(let o=0;o<10;o++)n=n<<1^(n>>>9)*1335;let i=(t<<10|n)^21522,{size:r}=this;for(let o=0;o<=5;o++)this.set(8,o,_(i,o));this.set(8,7,_(i,6)),this.set(8,8,_(i,7)),this.set(7,8,_(i,8));for(let o=9;o<15;o++)this.set(14-o,8,_(i,o));for(let o=0;o<8;o++)this.set(r-1-o,8,_(i,o));for(let o=8;o<15;o++)this.set(8,r-15+o,_(i,o));this.set(8,r-8,!0)}place(e){let{size:t}=this,n=0;for(let i=t-1;i>=1;i-=2){i===6&&(i=5);for(let r=0;r<t;r++)for(let o=0;o<2;o++){let l=i-o,a=(i+1&2)===0?t-1-r:r;!this.fixed[a][l]&&n<e.length*8&&(this.dark[a][l]=_(e[n>>>3],7-(n&7)),n++)}}}mask(e){for(let t=0;t<this.size;t++)for(let n=0;n<this.size;n++)!this.fixed[t][n]&&Ci[e](n,t)&&(this.dark[t][n]=!this.dark[t][n])}},Ci=[(s,e)=>(s+e)%2===0,(s,e)=>e%2===0,s=>s%3===0,(s,e)=>(s+e)%3===0,(s,e)=>(Math.floor(s/3)+Math.floor(e/2))%2===0,(s,e)=>s*e%2+s*e%3===0,(s,e)=>(s*e%2+s*e%3)%2===0,(s,e)=>((s+e)%2+s*e%3)%2===0];function Mi(s){let e=s.length,t=0,n=[];for(let l=0;l<e;l++)n.push(s[l]),n.push(s.map(a=>a[l]));let i=[!0,!1,!0,!0,!0,!1,!0];for(let l of n){for(let a=0;a<e;){let d=a;for(;d<e&&l[d]===l[a];)d++;d-a>=5&&(t+=d-a-2),a=d}for(let a=0;a+7<=e;a++){if(!i.every((c,p)=>l[a+p]===c))continue;let d=(c,p)=>{for(let g=1;g<=4;g++){let f=c+p*g;if(f>=0&&f<e&&l[f])return!1}return!0};d(a,-1)&&(t+=40),d(a+6,1)&&(t+=40)}}for(let l=0;l+1<e;l++)for(let a=0;a+1<e;a++){let d=s[l][a];d===s[l][a+1]&&d===s[l+1][a]&&d===s[l+1][a+1]&&(t+=3)}let r=e*e,o=s.reduce((l,a)=>l+a.filter(Boolean).length,0);return t+=Math.max(0,Math.ceil(Math.abs(o*20-r*10)/r)-1)*10,t}function Jn(s,e){let t=new TextEncoder().encode(s);for(let n=1;n<=40;n++){let i=Ti(t,n);if(i===null)continue;let r=Ri(i,n),o=e===void 0?[0,1,2,3,4,5,6,7]:[e],l=null;for(let d of o){let c=new he(n);c.patterns(),c.place(r),c.mask(d),c.format(d);let p=o.length===1?0:Mi(c.dark);(l===null||p<l.score)&&(l={mask:d,score:p,dark:c.dark})}let a=l;return{version:n,mask:a.mask,size:n*4+17,dark:a.dark}}throw new RangeError("the text is too long for a QR code")}function Xn(s){let e=[];return s.dark.forEach((t,n)=>t.forEach((i,r)=>{i&&e.push(`M${r} ${n}h1v1h-1z`)})),e.join("")}var Qn="moxi-ui-phones",Oi=2e3,Y=null;function Zn(s){let e=Date.parse(s);return Number.isFinite(e)?new Date(e).toLocaleString([],{dateStyle:"medium",timeStyle:"medium"}):s}var fe=class extends k{constructor(){super(...arguments);this.state=null;this.pairing=!1;this.#t=null;this.#u=null;this.#e=null;this.#i=new Set;this.#l=!1;this.#r=!1;this.#d=null;this.#f=null;this.#o=!1;this.#n=null;this.#s=null;this.#a=!1;this.#g=null;this.#$=new Map;this.#m=null;this.#h=!1;this.#x=null;this.#b=null;this.#v=null;this.#y=()=>{document.visibilityState==="visible"&&this.#p()}}static{this.styles=E`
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
  `}static{this.properties={state:{attribute:!1},pairing:{type:Boolean}}}#t;#u;#e;#i;#l;#r;#d;#f;#o;#n;#s;#a;#g;#$;#m;#h;#x;#b;#v;#y;connectedCallback(){super.connectedCallback(),document.addEventListener("visibilitychange",this.#y),Y!==null&&Y.code.until*1e3>Date.now()&&(this.#e=Y.code,this.#i=Y.known,this.#l=!0,this.#H()),Y=null,this.#v=setInterval(()=>{this.#p()},Ot),this.#p()}disconnectedCallback(){super.disconnectedCallback(),document.removeEventListener("visibilitychange",this.#y),this.#v!==null&&clearInterval(this.#v),this.#v=null,this.#x!==null&&clearTimeout(this.#x),this.#S(),Y=this.#e!==null&&this.#e.until*1e3>Date.now()?{code:this.#e,known:this.#i}:null}willUpdate(t){t.has("pairing")&&!this.pairing&&(this.#l=!1,this.#e!==null&&(this.#e=null,this.#S()))}updated(t){super.updated(t),this.pairing&&this.#e===null&&!this.#l&&!this.#r&&this.state?.on===!0&&this.#V()}render(){let t=this.#t??[];return u`<div data-part="phones">
      ${this.#u!==null?u`<p class="dim" data-line="devices-failed">${this.#u}
          <button type="button" class="link x" @click=${()=>{this.#p()}}>Try again</button></p>`:this.#t!==null&&t.length===0?u`<p class="dim" data-line="no-phone">${Rn}</p>`:t.map(n=>this.#O(n))}
      ${this.#s!==null?u`<p class="dim" role="status" data-line="revoked">${this.#s}</p>`:h}
      ${this.state?.on===!0?this.#N():h}
      ${this.#P()}
    </div>`}#O(t){let n=this.#f===t.id,i=jn(t.name);return u`<div class="dev" data-device=${t.id}>
        <span><span data-line="name">${t.name}</span><span class="d" data-line="device">${zn(t,new Date)}</span></span>
        <button type="button" class=${n?"link x":"link"} data-act="revoke" ?disabled=${this.#o}
          @click=${()=>this.#K(t.id)}>Revoke</button>
      </div>
      ${n?u`<div class="devc" data-part="revoke" data-device=${t.id}>
          <span class="msg"><b class="w">${i.ask}</b> ${i.why}
            ${this.#n!==null?u`<span data-line="revoke-failed">${this.#n}</span>`:h}</span>
          <span class="btns"><button type="button" class="link x" ?disabled=${this.#o}
              @click=${()=>this.#T()}>${i.keep}</button>
            <button type="button" class="btn" ?disabled=${this.#o} @click=${()=>{this.#A(t)}}
              >${i.button}</button></span>
        </div>`:h}`}#N(){let t=this.#e,n=this.#d!==null?u`<p class="dim" role="status" data-line="pair-note">${this.#d.text}</p>`:h;if(t===null)return u`<div class="dev"><button type="button" class="link x" data-act="pair" ?disabled=${this.#r}
          @click=${()=>this.#q()}>${de}</button><span></span></div>${n}`;let i=Wn(t.until,this.state?.exposure??null),r=t.size+8;return u`<div class="dev"><span>${de}</span>
        <button type="button" class="link" data-act="close" @click=${()=>this.#w(null)}>Close</button></div>
      <div class=${t.size?"pair":"pair bare"} data-part="pair">
        ${t.size?u`<svg viewBox="-4 -4 ${r} ${r}" role="img" aria-label="Pairing code"
            shape-rendering="crispEdges">
          <rect x="-4" y="-4" width=${r} height=${r} fill="#ffffff"></rect><!-- colour-fixed: scanners need dark on light -->
          <path d=${t.path} fill="#000000"></path><!-- colour-fixed: scanners need dark on light --></svg>`:h}
        <div>
          ${t.size?h:u`<p data-line="too-long">${Tn}</p><p><code>${t.url}</code></p>`}
          <p data-line="scan"><b>${i.lead}</b> ${i.rest}</p>
          <p data-line="then">${Mn}</p>
          <p>${this.#h?u`<span data-line="copied">Copied</span>`:u`<button type="button" class="link" data-act="copy-link" @click=${()=>this.#I(t.url)}
              >${On}</button>`}</p>
        </div>
      </div>${n}`}#P(){return u`<div class="act" data-part="activity"><span>${Nn}</span>
        <button type="button" class="link" aria-expanded=${String(this.#a)} @click=${()=>this.#_()}
          >${this.#a?"Hide":"Show"}</button></div>
      ${this.#m!==null?u`<p class="dim" data-line="log-failed">${this.#m}</p>`:h}
      ${this.#a&&this.#m===null&&this.#g!==null?this.#L(this.#g):h}`}#L(t){let n=Bn(this.#$,this.#t??[],Zn);return t.length===0&&n.length===0?u`<p class="dim" data-line="no-activity">${Pn}</p>`:u`<ul class="log" data-part="log">
      ${n.map(i=>u`<li data-line="signins">${i}</li>`)}
      ${t.map(i=>u`<li data-line="row">${Zn(i.at)} <b>${i.kind}</b> <code>${i.detail}</code></li>`)}
    </ul>`}async#p(){let t=await Nt("ui","api/gateway/devices");if(t.status===200&&Array.isArray(t.data?.devices)){let n=t.data.devices;if(this.#e!==null){let i=Vn(n,this.#i);i!==null&&this.#w(Kn(i.name))}this.#t=n,this.#u=null}else this.#u=G(t.status,t.data,"reading the phones");this.requestUpdate()}async#R(){let t=await Nt("ui","api/gateway/log");t.status===200&&Array.isArray(t.data?.rows)&&Array.isArray(t.data?.signins)?(this.#g=t.data.rows,this.#$=new Map(t.data.signins.map(n=>[n.device,n.at])),this.#m=null):this.#m=G(t.status,t.data,"reading the activity"),this.requestUpdate()}#_(){this.#a=!this.#a,this.#a||(this.#m=null),this.requestUpdate(),this.#a&&this.#R()}#q(){this.#d=null,this.#l=!1,this.requestUpdate(),this.#k(!0)}async#V(){this.#l=!0,this.#r=!0,this.#d=null,this.requestUpdate();let t=await Nt("ui","api/gateway/pair",{});this.#r=!1;let n=t.data?.url;if(t.status!==200||typeof n!="string"){this.#d={text:G(t.status,t.data,"pairing"),tone:"fail"},this.requestUpdate(),this.#k(!1);return}if(!this.pairing)return;let i=typeof t.data?.until=="number"?t.data.until:Date.now()/1e3+120,r="",o=0;try{let l=Jn(n);r=Xn(l),o=l.size}catch{}this.#i=new Set((this.#t??[]).map(l=>l.id)),this.#e={url:n,path:r,size:o,until:i},this.#H(),this.requestUpdate()}#w(t){this.#e=null,this.#S(),this.#d=t!==null?{text:t,tone:""}:null,this.requestUpdate(),this.#k(!1)}#k(t){this.dispatchEvent(new CustomEvent("phone-pair",{detail:{open:t}}))}#H(){this.#S(),this.#b=setInterval(()=>{let t=this.#e;t===null?this.#S():Date.now()>t.until*1e3?this.#w(Cn):this.#p()},Ln)}#S(){this.#b!==null&&clearInterval(this.#b),this.#b=null}#I(t){navigator.clipboard?.writeText(t).catch(()=>{}),this.#h=!0,this.#x!==null&&clearTimeout(this.#x),this.#x=setTimeout(()=>{this.#x=null,this.#h=!1,this.requestUpdate()},Oi),this.requestUpdate()}#K(t){this.#f=t,this.#n=null,this.#s=null,this.requestUpdate()}#T(){this.#f=null,this.#n=null,this.requestUpdate()}async#A(t){this.#o=!0,this.#n=null,this.requestUpdate();let n=await Nt("ui","api/gateway/revoke",{id:t.id});this.#o=!1,n.status===200?(this.#f=null,this.#s=qn(t)):this.#n=G(n.status,n.data,"revoking"),this.requestUpdate(),await this.#p(),this.#a&&await this.#R()}};customElements.get(Qn)||customElements.define(Qn,fe);var M="moxi";var Ni="gateway.",Pi="applies now",Li={"applies at next start":"Applies at the next start.","turns the daemon on or off now":"Turns its daemon on or off."},me="Locked for this run of the shell.",es="an absolute path",Hi=80,Ii=24,Di=5;function ns(s){if(typeof s=="string")try{return JSON.parse(s)}catch{return}}function y(s){return ns(s.json)}function J(s){return ns(s.default_json)}function $(s){return typeof s=="string"&&s!==""?s:null}function ut(s,e){return s==="ui"&&e.name.startsWith(Ni)}function xe(s){return $(s.table_title)!==null}function ss(s){return $(s.table_error)!==null}function be(s){let e=s.install;return e!==null&&typeof e=="object"&&typeof e.question=="string"}function is(s,e){return ct(s,e).filter(be)}var rs="Install choices",os="Asked once when the module is installed. One not answered yet shows the suggested answer until you confirm it or pick the other.";function as(s){let e=s.question.trim();return`${e.charAt(0).toUpperCase()}${e.slice(1)}?`}function ls(s,e){return`Not answered yet · now ${e?"on":"off"} · suggested ${s.suggested?"on":"off"}`}function ds(s,e){if(s===0)return"Not answered: no answer from the shell, so the answer may not be written.";if(s===403)return"Not answered: this browser is signed out.";let t=e!==null&&typeof e=="object"?e:{},n=t.refused??t.conflict??t.error;return`Not answered: ${typeof n=="string"&&n!==""?n.replace(/\.$/,""):`the shell answered ${s}`}.`}function K(s){let e=Array.isArray(s.keys)?s.keys:[];return s.error===null?e:e.filter(xe)}function us(s,e){return s.readonly===!0&&!xe(e)}function L(s,e,t){return e.filter(n=>typeof n?.name=="string"&&n.needs_absent!==!0&&!$(n.elsewhere)&&!ss(n)&&(t||!ut(s,n)))}function ct(s,e){return L(s,e,!1)}function $e(s,e){let t=Number.isInteger(s.count)?s.count:ct(s.module,s.keys).length;return e?t+L(s.module,s.keys,!0).filter(n=>ut(s.module,n)).length:t}function Pt(s,e){return L(s.module,K(s),e).filter(t=>t.changed===!0).length}function W(s){let e=[...new Set(s.filter(t=>t!==M&&t!=="ui"))].sort();return[M,...s.includes("ui")?["ui"]:[],...e]}function cs(s,e,t){let n=0;for(let i of new Set(s)){let r=e.get(i);if(r===void 0)return null;n+=Pt(r,t)}return n}function dt(s){return s.length<=1?s.join(""):`${s.slice(0,-1).join(", ")} and ${s[s.length-1]}`}function ge(s){if(typeof s=="string")return s;if(s!==null&&typeof s=="object"&&!Array.isArray(s)){let e=s.name;if(typeof e=="string"&&e!=="")return e}return JSON.stringify(s)??String(s)}function X(s,e){if(e==null||e==="")return"not set";if(typeof e=="boolean")return e?"on":"off";if(typeof e=="number")return String(e);if(typeof e=="string"){let t=(s.choices??[]).find(n=>n?.value===e);return t?t.words:e}if(Array.isArray(e))return e.length===0?"none":dt(e.map(ge));if(typeof e=="object"){let t=Object.entries(e);if(s.switch_table===!0){let n=t.filter(([,i])=>i===!0).map(([i])=>i);return n.length===0?"none":dt(n)}return t.length===0?"none":t.map(([n,i])=>`${n} = ${ge(i)}`).join(", ")}return String(e)}function H(s){return $(s.label)??s.name}function ps(s){if(typeof s!="string"||s===""||s===Pi)return null;let e=Li[s];if(e)return e;let t=s.replaceAll("`","");return`${t[0].toUpperCase()}${t.slice(1)}${/[.!?]$/.test(t)?"":"."}`}function ve(s){let e=s.terminal;return e&&typeof e.on=="string"&&typeof e.off=="string"?e:null}function Ui(s){return s.map(e=>typeof e=="string"?e:ge(e))}function ts(s){return s!==null&&typeof s=="object"&&!Array.isArray(s)}function zi(s){let e=[];for(let t of s)for(let n of Object.keys(t))e.includes(n)||e.push(n);return e}function ji(s,e){let t=Array.isArray(s.values)?s.values.filter(o=>typeof o=="string"):[],n=new Map((s.choices??[]).map(o=>[o.value,o.words])),i=t.map(o=>({value:o,words:n.get(o)??o})),r=typeof e=="string"?e:"";return r!==""&&!t.includes(r)&&i.push({value:r,words:n.get(r)??r}),{kind:s.pick===!0||t.length>=Di?"pick":"choices",options:i,selected:r}}function qi(s,e){let t=Array.isArray(e)?e:[],n=J(s),i=t.length>0?t:Array.isArray(n)?n:[];if(i.length>0&&i.every(ts))return{kind:"rows",columns:zi(i),rows:t.filter(ts).map(o=>({...o}))};let r=Ui(t);return r.every(o=>o.length<=Ii&&!/\s/.test(o))?{kind:"names",items:r}:{kind:"lines",items:r,first:r[0]??""}}function Vi(s){let e=y(s);if(ve(s)||s.clear_only===!0)return{kind:"word",text:X(s,e)};if(s.switch_table===!0)return{kind:"switches",toggles:(Array.isArray(s.entries)?s.entries:[]).filter(n=>typeof n?.key=="string").map(n=>({key:n.key,label:n.name||n.key,on:n.value===!0,line:ps(n.mark),locked:n.locked===!0}))};switch(s.type){case"bool":return{kind:"switch",on:e===!0};case"enum":return ji(s,e);case"int":case"float":return{kind:"number",text:typeof e=="number"||typeof e=="string"?String(e):"",unit:$(s.unit),whole:s.type==="int"};case"list":return qi(s,e);case"table":return{kind:"toml",text:typeof s.value=="string"?s.value:""};default:{let t=typeof e=="string"?e:typeof s.value=="string"?s.value:"";return t.length>Hi||/[\r\n]/.test(t)?{kind:"long",text:t,first:t.split(/\r?\n/)[0]}:{kind:"text",text:t,path:s.type==="path"}}}}function ye(s){let e=[],t=$(s.label)?$(s.line):$(s.line)??$(s.doc);t&&e.push(t);let n=ps(s.mark);return n&&e.push(n),s.source==="env"&&$(s.env)&&e.push(`Set by ${s.env} in the shell's environment, which wins over the file.`),s.switch_table===!0&&s.declarations==="unavailable"&&$(s.reason)&&e.push(s.reason),s.locked===!0&&s.switch_table!==!0&&e.push(me),e}function Ki(s){return s.changed!==!0?null:{words:X(s,J(s)),reset:s.source==="file"&&s.locked!==!0&&ve(s)===null}}function Wi(s){let e=ve(s);return e?y(s)===!0?{lead:"Turned off at the terminal:",command:e.off}:{lead:"Turned on at the terminal:",command:e.on}:null}function we(s){return{name:s.name,label:H(s),labelled:$(s.label)!==null,control:Vi(s),lines:ye(s),terminal:Wi(s),defaults:Ki(s),locked:s.locked===!0&&s.switch_table!==!0,refused:$(s.refused),warning:$(s.warning)}}function hs(s){if(!s.some(t=>t.common===!0))return{first:[...s],more:null};let e=s.filter(t=>t.common!==!0);return{first:s.filter(t=>t.common===!0),more:e.length>0?e:null}}function fs(s){return s.filter(e=>!xe(e))}function Lt(s,e){let t=[];for(let n of s){let i=$(n.table_title);if(i===null||t.some(o=>o.title===i))continue;let r=ss(n);t.push({title:i,line:$(n.table_line),file:$(n.table_file),keys:r?[]:e.filter(o=>o.table_title===i),error:r?$(n.table_error):null,fix:r?$(n.table_fix):null})}return t}function gs(s){return s.file!==null?`${s.title} are kept in ${s.file}`:null}function ms(s){let e=[];for(let t of s){let n=$(t.group),i=e.find(r=>r.group===n);i?i.keys.push(t):e.push({group:n,keys:[t]})}return e}function xs(s){let e=[],t=[];for(let r of s){let o=$(r.group);o?e.includes(o)||e.push(o):t.push(H(r))}let n=[...e,...t].map(r=>r.toLowerCase()).join(", "),i=s.filter(r=>r.changed===!0).length;return{text:`${s.length} ${s.length===1?"setting":"settings"}: ${n}`,changed:i>0?`${i} changed`:null}}function bs(s,e,t){return W(s).map(n=>{let i=e.get(n),r=i!==void 0&&i.error!==null,o=i===void 0?0:Pt(i,t);return{module:n,changed:o>0?o:null,unreadable:r}})}function $s(s){if(s===void 0)return"reading";let e=Lt(s.keys,[]).length>0;return s.error!==null?e?"rows":"unreadable":ct(s.module,s.keys).length===0&&!e?"empty":"rows"}var vs="Nothing here can be changed on this page.",ys=400,ke="Reading…";function ws(s,e){if(s===0)return"No answer from the shell, so the settings could not be read.";if(s===403)return"This browser is signed out.";let t=e!==null&&typeof e=="object"?e:{},n=t.refused??t.conflict??t.error;return typeof n=="string"&&n!==""?n:`The shell answered ${s} for the settings.`}function ks(s){return`${s.module}'s settings can't be read: ${s.error??""}`}var Se=4,As="names, keys, descriptions and values",_s="Search reads every installed module's settings. Pick a module at the left to see all of its settings.",pt=(s,e)=>`${s} ${e}${s===1?"":"s"}`,Bi=0,Fi=1,Gi=2;function Ae(s){return typeof s=="string"?s.toLowerCase():""}function Ss(s,e){return Ae(H(s)).includes(e)?Bi:Ae(s.name).includes(e)?Fi:[...ye(s),X(s,y(s))].some(n=>Ae(n).includes(e))?Gi:null}function Es(s,e){let t=e.trim().toLowerCase();if(t==="")return[{text:s,hit:!1}];let n=[],i=s.toLowerCase(),r=0;for(let o=i.indexOf(t);o>=0;o=i.indexOf(t,r))o>r&&n.push({text:s.slice(r,o),hit:!1}),n.push({text:s.slice(o,o+t.length),hit:!0}),r=o+t.length;return r<s.length&&n.push({text:s.slice(r),hit:!1}),n}function Rs(s,e){let t=[...new Set(s)].filter(n=>!e.has(n)).length;return t===0?null:`still reading ${pt(t,"module")}`}function Ts(s,e,t,n,i=new Set){let r=s.trim().toLowerCase(),o=[],l=[],a=0;for(let c of W(e)){let p=t.get(c);if(!p)continue;let g=K(p);for(let m of g){let b=typeof m.elsewhere=="string"?m.elsewhere:"";b!==""&&Ss(m,r)!==null&&!l.includes(b)&&l.push(b)}let f=L(c,g,n).map((m,b)=>({key:m,i:b,rank:Ss(m,r)})).filter(m=>m.rank!==null).sort((m,b)=>m.rank-b.rank||m.i-b.i).map(m=>m.key);if(f.length===0)continue;a+=f.length;let x=i.has(c)||f.length<=Se;o.push({module:c,tally:`${f.length} of ${$e(p,n)}`,keys:x?f:f.slice(0,Se),more:x?null:`${f.length-Se} more in ${c} · Show them`})}let d=Rs(e,t);return{count:`${pt(a,"setting")} in ${pt(o.length,"module")}`,groups:o,elsewhere:l,none:a===0&&d===null?`No setting matches “${s.trim()}”`:null,reading:d}}function Cs(s,e,t,n){let i=[],r=0;for(let o of W(s)){let l=e.get(o);if(!l)continue;let a=L(o,K(l),t).filter(d=>d.changed===!0);a.length!==0&&(r+=a.length,i.push({module:o,tally:`${Pt(l,t)} of ${$e(l,t)}`,keys:a,more:null}))}return{count:`${pt(r,"setting")} changed from the default, in ${pt(i.length,"module")}`,back:`Back to ${n}`,groups:i,reading:Rs(s,e)}}var Ms="changed";function _e(s,e){let t=s.replace(/^\/+|\/+$/g,"").split("/").filter(Boolean),n={view:"module",module:M,more:!1,pair:!1,missing:null};if(t[0]!=="settings"||t.length===1)return n;let i=t[1],r=t[2]??null;return e.includes(i)?{...n,module:i,more:r==="more",pair:r==="pair"&&i==="ui"}:i===Ms&&t.length===2?{...n,view:"changed"}:{...n,missing:`${i} has no settings here.`}}function Ht(s){return s.view==="changed"?`settings/${Ms}`:s.module===M&&!s.more?"settings":s.pair&&s.module==="ui"?`settings/${"ui"}/pair`:`settings/${s.module}${s.more?"/more":""}`}function O(s,e){if(s===e)return!0;if(Array.isArray(s)||Array.isArray(e))return Array.isArray(s)&&Array.isArray(e)&&s.length===e.length&&s.every((t,n)=>O(t,e[n]));if(s!==null&&e!==null&&typeof s=="object"&&typeof e=="object"){let t=s,n=e,i=Object.keys(t);return i.length===Object.keys(n).length&&i.every(r=>r in n&&O(t[r],n[r]))}return!1}function Re(s){try{return JSON.parse(s)}catch{return}}function Ut(s){let e=s.trim(),t=Number(e);return e!==""&&Number.isFinite(t)?t:s}function Q(s,e){let t=0;for(let n of s){if(n.name===e)return{key:n,entry:null,value:y(n),position:t};if(n.switch_table===!0&&e.startsWith(`${n.name}.`)){let i=Array.isArray(n.entries)?n.entries:[],r=i.findIndex(o=>o?.key===e);if(r>=0)return{key:n,entry:i[r].name,value:i[r].value===!0,position:t+r/1e3}}t+=1}return null}function ht(s,e){let t=Q(s,e);return t?t.entry===null?H(t.key):`${H(t.key)} ${t.entry}`:e}function Te(s,e,t){let n=Q(s,e);return!n||n.entry!==null?typeof t=="boolean"?t?"on":"off":String(t):X(n.key,t)}function It(s){return typeof s=="string"?s:JSON.stringify(s)}function Ns(s,e){let t=s.hurts;if(!t||e.name!==s.name)return[];let n=H(s),i=y(s),r={name:s.name,confirm:t.confirm,says:t.says};if(s.type==="bool"){let o=t.when==="on";if((t.when==="on"||t.when==="off")&&e.value===o&&i!==o){let l=o?"Turn on":"Turn off";return[{...r,act:l,item:null,ask:`${l} ${n}?`}]}return[]}if(s.type==="list"){let o=Array.isArray(e.value)?e.value:[],l=Array.isArray(i)?i:[];if(t.when==="add")return o.filter(a=>!l.some(d=>O(d,a))).map(a=>({...r,act:"Add",item:It(a),ask:`Add ${It(a)} to ${n}?`}));if(t.when==="remove")return l.filter(a=>!o.some(d=>O(d,a))).map(a=>({...r,act:"Remove",item:It(a),ask:`Remove ${It(a)} from ${n}?`}))}return[]}function Ps(s,e){let t=s.hurts;return!t||t.stays!==!0||s.type!=="bool"?!1:t.when==="on"&&e===!0||t.when==="off"&&e===!1}var Yi="Nothing else in this save can hurt.";function Ce(s,e){let t=e.flatMap(i=>{let r=Q(s,i.name);return r&&r.entry===null?Ns(r.key,i):[]});if(t.length===0)return null;let n=[...new Set(t.map(i=>i.act))];return{asks:t.map(i=>({ask:i.ask,confirm:i.confirm})),rest:Yi,button:n.length===1?`${n[0]} and save`:"Save anyway",back:"Go back"}}var Dt=class{constructor(){this.held=new Map;this.notes=new Map}module(e){let t=this.held.get(e);return t||this.held.set(e,t=new Map),t}put(e,t){this.module(e).set(t.name,t),this.notes.get(e)?.delete(t.name)}edit(e,t,n){O(n,y(t))?this.undo(e,t.name):this.put(e,{name:t.name,value:n,reset:!1,was:t.json??"null"})}editEntry(e,t,n,i){let r=(Array.isArray(t.entries)?t.entries:[]).find(a=>a?.name===n),o=r?.value===!0,l=r?.key??`${t.name}.${n}`;i===o?this.undo(e,l):this.put(e,{name:l,value:i,reset:!1,was:JSON.stringify(o)})}reset(e,t){this.put(e,{name:t.name,value:J(t),reset:!0,was:t.json??"null"})}undo(e,t){this.held.get(e)?.delete(t),this.notes.get(e)?.delete(t)}discard(e){this.held.delete(e),this.notes.delete(e)}changeOf(e,t){return this.held.get(e)?.get(t)}noteOf(e,t){return this.notes.get(e)?.get(t)}changes(e,t=[]){let n=[...this.held.get(e)?.values()??[]],i=r=>Q(t,r)?.position??Number.MAX_SAFE_INTEGER;return n.map((r,o)=>({change:r,i:o})).sort((r,o)=>i(r.change.name)-i(o.change.name)||r.i-o.i).map(({change:r})=>r)}count(e){return this.held.get(e)?.size??0}modules(){return[...this.held].filter(([,e])=>e.size>0).map(([e])=>e)}total(){return this.modules().reduce((e,t)=>e+this.count(t),0)}body(e,t){let n=this.changes(e,t);return{module:e,keys:n.map(i=>i.name),values:n.map(i=>i.reset?"":JSON.stringify(i.value??null)),resets:n.map(i=>i.reset),was:n.map(i=>i.was)}}refresh(e,t){for(let n of[...this.held.get(e)?.values()??[]]){let i=Q(t,n.name);if(i&&!O(i.value,Re(n.was))){if(!n.reset&&O(i.value,n.value)){this.undo(e,n.name);continue}n.was=JSON.stringify(i.value??null),this.note(e,n.name,{text:Hs(Te(t,n.name,i.value)),copy:null,still:!1})}}}note(e,t,n){let i=this.notes.get(e);i||this.notes.set(e,i=new Map),i.set(t,n)}answer(e,t,n){for(let i of n){let r=this.changeOf(e,i.key),o=Zi(e,t,i);Ji(i)?(this.held.get(e)?.delete(i.key),this.notes.get(e)?.delete(i.key)):r&&i.outcome==="moved"&&typeof i.problem=="string"&&(r.was=i.problem),o&&this.note(e,i.key,o)}}heldLine(e,t,n){let i=this.changeOf(e,n);if(!i)return null;let r=Te(t,n,Re(i.was));if(this.noteOf(e,n)?.still)return{text:`still ${r}`,hurts:!1};let o=Q(t,n),l=o&&o.entry===null?Ns(o.key,i):[];return l.length>0?{text:`not saved · ${l[0].says}`,hurts:!0}:{text:`not saved · was ${r}`,hurts:!1}}};function zt(s,e,t){if(t.switch_table===!0){let r=Array.isArray(t.entries)?t.entries:[];return r.some(o=>s.changeOf(e,o?.key)!==void 0)?{...t,entries:r.map(o=>{let l=s.changeOf(e,o?.key);return l===void 0?o:{...o,value:l.value===!0}})}:t}let n=s.changeOf(e,t.name);if(n===void 0)return t;let i={...t,json:JSON.stringify(n.value??null)};return t.type==="table"&&(n.reset?i.value=t.default??"":typeof n.value=="string"&&(i.value=n.value)),i}function jt(s){return s.outcome==="saved"||s.outcome==="unchanged"||s.outcome==="failed"&&s.finished!==!1&&typeof s.warning=="string"}function Ji(s){return jt(s)||s.outcome==="failed"&&s.finished===!1}function Ls(s){return s.every(e=>e.outcome==="saved"||e.outcome==="unchanged")}function Ee(s){let e=s.trim().replace(/[.\s]+$/,"");return e===""?"":`${e[0].toUpperCase()}${e.slice(1)}.`}function Hs(s){return`Not saved: it changed since this page read it, to ${s}. Save again to write yours.`}var Xi="The settings file was busy. Save again.",Qi="May not be saved: moxi config did not finish. The row shows what the file holds now.";function Zi(s,e,t){switch(t.outcome){case"saved":case"unchanged":return null;case"refused":return{text:["Not saved.",Ee(t.problem??""),Ee(t.fix??"")].filter(Boolean).join(" "),copy:null,still:!0};case"moved":{let n=typeof t.problem=="string"?Re(t.problem):void 0;return{text:Hs(Te(e,t.key,n)),copy:null,still:!1}}case"busy":return{text:Xi,copy:null,still:!1};default:if(t.finished===!1)return{text:Qi,copy:null,still:!1};if(typeof t.warning=="string"){let n=`moxi install ${s}`;return{text:`${ht(e,t.key)} is saved, and applying its daemons failed. Run ${n}.`,copy:n,still:!1}}return{text:["Not saved.",Ee(t.problem??"")].filter(Boolean).join(" "),copy:null,still:!0}}}function tr(s){let e=(s??"applies now").replaceAll("`","");if(e==="applies at next start")return["applies at the next start","apply at the next start"];if(e==="turns the daemon on or off now")return["turns its daemon on or off now","turn their daemons on or off now"];let t=e.replace(/^applies\b/,"apply").replace(/^turns\b/,"turn").replace(/^starts\b/,"start");return[e,t]}function Is(s){return at(new Date(s*1e3).toISOString())}function Ds(s,e,t){let n=l=>ht(s,l.key),i=e.filter(l=>!jt(l));if(i.length===0){let l=new Map;for(let d of e){let c=d.mark??"applies now";l.set(c,[...l.get(c)??[],n(d)])}let a=[...l].map(([d,c])=>{let[p,g]=tr(d);return`${dt(c)} ${c.length===1?p:g}`});return[`Saved ${t}`,...a].join(" · ")}let r=i.every(l=>l.outcome==="refused"),o=i.length===1?`${n(i[0])} was ${r?"refused":"not saved"}: it says why beside the field`:`${dt(i.map(n))} were ${r?"refused":"not saved"}: each says why beside its field`;return`${e.length-i.length} of ${e.length} saved at ${t} · ${o}`}function Us(s){return s===0?"No answer from the shell; nothing may have been saved.":s===403?"This browser is signed out.":`The shell answered ${s}.`}function zs(s,e,t){return t?`Saving ${e.length}…`:e.length===0?"Nothing to save":`${e.length} not saved · ${e.map(n=>ht(s,n.name)).join(", ")}`}var Os=(s,e)=>`${s} ${e}${s===1?"":"s"}`;function js(s,e,t){let n=s.modules();if(n.length===0)return null;let i=s.total();return n.length===1&&n[0]===e?{lines:[`Leave Settings with ${Os(i,"change")} in ${e} not saved? ${t(e).join(", ")}.`],buttons:["Stay","Leave without saving","Save and leave"]}:{lines:[`Leave Settings with ${Os(i,"change")} not saved?`,...n.map(r=>`${s.count(r)} in ${r}: ${t(r).join(", ")}.`),"Save writes one module at a time."],buttons:["Leave without saving","Stay"]}}var Vs="moxi-ui-settings",rr=2,or=2e3,ar=["theme.mode","theme.palette"],lr=["system","light","dark"];function Ks(){return{listed:null,sections:new Map,error:null,address:null,pending:new Dt,said:new Map,query:"",showAll:new Set,gateway:null,gatewayError:null}}var ft=null,dr=E`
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
  .pick select.fld { appearance: none; border-color: transparent; padding: 3px 18px 3px 9px; text-align: right;
                     text-align-last: right; cursor: pointer; }
  .pick .caret { position: absolute; right: 2px; font-size: 12px; line-height: 1; color: var(--moxi-text-dim);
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
  .entries { display: grid; gap: 2px; padding: 2px 0 2px 16px; }
  .entry { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; column-gap: 14px;
           font-size: 14px; line-height: 20px; min-height: 26px; }
  .entry .l2 { flex-basis: 100%; }
  .table { display: grid; column-gap: 8px; row-gap: 6px; align-items: center; font-size: 13px; line-height: 18px;
           padding: 4px 0; overflow-x: auto; }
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
`;function ur(s){let e=s.replace(/^\/+|\/+$/g,"").split("/").filter(Boolean);return e[0]==="settings"&&e[1]?e[1]:M}var Me=class extends k{constructor(){super(...arguments);this.route="settings";this.#t=Ks();this.#u=null;this.#e=!1;this.#i=null;this.#l=null;this.#r=null;this.#d="";this.#f=0;this.#o=null;this.#n=null;this.#s=null;this.#a=null;this.#g=new Set;this.#$=null;this.#m=new Map;this.#h=null;this.#x=new Map;this.#b=null;this.#v=new Map;this.#y=null;this.#O=()=>{document.visibilityState==="visible"&&this.#t.listed!==null&&this.#P()}}static{this.styles=dr}static{this.properties={route:{type:String}}}#t;#u;#e;#i;#l;#r;#d;#f;#o;#n;#s;#a;#g;#$;#m;#h;#x;#b;#v;#y;#O;connectedCallback(){super.connectedCallback();let t=(this.getAttribute("route")??this.route??"settings").replace(/^\/+|\/+$/g,"");this.route=t,this.#d=location.pathname,document.addEventListener("visibilitychange",this.#O),this.#y=setInterval(()=>{let i=this.#t.address;i?.view==="module"&&i.module==="ui"&&this.#t.query.trim()===""&&this.#R()},Ot);let n=ft!==null&&ft.path===location.pathname?ft.held:null;if(ft=null,n!==null&&n.listed!==null){let i=n.address!==null&&Ht(n.address)===t?n.address:null;this.#t={...n,address:i??_e(t,n.listed)},this.#A(),this.#P()}else this.#N()}disconnectedCallback(){super.disconnectedCallback(),document.removeEventListener("visibilitychange",this.#O);for(let n of[this.#i,this.#r])n!==null&&clearTimeout(n);this.#y!==null&&clearInterval(this.#y),this.#y=null;let t=this.#h;this.#h=null,t?.(),ft=location.pathname===this.#d?{path:this.#d,held:this.#t}:null}async#N(){if(this.#u=null,this.#q(),!await this.#p(ur(this.route)))return;let n=this.#t.listed??[];this.#t.address=_e(this.route,n),this.requestUpdate(),!(!this.#t.sections.has(this.#t.address.module)&&!await this.#p(this.#t.address.module))&&await this.#L(W(n).filter(i=>!this.#t.sections.has(i)))}async#P(){let t=this.#t.address?.module??M;if(!await this.#p(t))return;let n=this.#t.listed??[];await this.#L(W(n).filter(i=>i!==t))}async#L(t){let n=[...t],i=async()=>{for(let r=n.shift();r!==void 0;r=n.shift())if(!await this.#p(r))return};await Promise.all(Array.from({length:rr},i))}async#p(t){this.#f+=1;let[n]=await Promise.all([qt("ui",`api/settings?module=${encodeURIComponent(t)}`),t==="ui"?this.#R():null]);this.#f-=1;let i=n.data;if(n.status!==200||!Array.isArray(i?.sections)||!Array.isArray(i?.listed))return this.#t.listed===null&&(this.#u=ws(n.status,i)),this.requestUpdate(),!1;let r=i.listed.filter(o=>typeof o=="string");this.#t.listed=r,this.#t.error=typeof i.error=="string"&&i.error!==""?i.error:null;for(let o of i.sections)typeof o?.module=="string"&&(this.#t.sections.set(o.module,o),Array.isArray(o.keys)&&this.#t.pending.refresh(o.module,K(o)));for(let o of[...this.#t.sections.keys()])r.includes(o)||this.#t.sections.delete(o);return this.#A(),this.requestUpdate(),!0}async#R(){let t=await qt("ui","api/gateway/state"),n=t.status===200?Hn(t.data):null;this.#t.gateway=n,this.#t.gatewayError=n===null?In(t.status,t.data):null,this.requestUpdate()}#_(){return this.#t.gateway?.installed===!0}#q(){this.#e=!1,this.#i!==null&&clearTimeout(this.#i),this.#i=setTimeout(()=>{this.#i=null,this.#e=!0,this.requestUpdate()},ys)}#V(){this.#t=Ks(),this.#A(),this.requestUpdate(),this.#N()}#w(t){this.#t.address=t,this.#t.query="",this.#t.showAll.clear(),this.#n=null;try{qs("ui",Ht(t)),this.#d=location.pathname}catch{}this.requestUpdate()}#k(t,n){t.button!==0||t.metaKey||t.ctrlKey||t.shiftKey||t.altKey||(t.preventDefault(),this.#w({view:"module",module:n,more:!1,pair:!1,missing:null}))}#H(t){t.button!==0||t.metaKey||t.ctrlKey||t.shiftKey||t.altKey||(t.preventDefault(),this.#w({view:"changed",module:this.#t.address?.module??M,more:!1,pair:!1,missing:null}))}#S(t){this.#t.query=t,this.#n=null,this.requestUpdate()}#I(){this.#t.query="",this.#t.showAll.clear(),this.requestUpdate(),this.updateComplete.then(()=>this.renderRoot.querySelector("[data-part=find] input")?.focus())}#K(){let t=this.#t.address;t!==null&&this.#w({...t,more:!t.more,missing:null})}#T(t){navigator.clipboard?.writeText(t).catch(()=>{}),this.#l=t,this.#r!==null&&clearTimeout(this.#r),this.#r=setTimeout(()=>{this.#r=null,this.#l=null,this.requestUpdate()},or),this.requestUpdate()}#A(){let t=this.#t.pending.total()>0;if(t&&this.#h===null)this.#h=nr(n=>this.#mt(n));else if(!t&&this.#h!==null){let n=this.#h;this.#h=null,this.#s=null,n()}}#E(t){this.#t.said.delete(t),this.#n===t&&(this.#n=null),this.#A(),this.requestUpdate()}#c(t,n,i){this.#t.pending.edit(t,n,i),this.#E(t)}#lt(t,n,i){i===(typeof n.value=="string"?n.value:"")?this.#t.pending.undo(t,n.name):this.#t.pending.edit(t,n,i),this.#E(t)}#C(t,n){let i=y(zt(this.#t.pending,t,n));return Array.isArray(i)?[...i]:[]}#F(t,n){return t.items==="int"||t.items==="float"?Ut(n):n}#G(t,n,i){if(this.#$=null,i.trim()===""){this.requestUpdate();return}this.#c(t,n,[...this.#C(t,n),this.#F(n,i.trim())])}#dt(t){this.#g.has(t)?this.#g.delete(t):this.#g.add(t),this.requestUpdate()}async#W(t,n=!1){let i=this.#t.sections.get(t);if(i===void 0||this.#o!==null)return null;let r=i.keys,o=this.#t.pending.changes(t,r);if(o.length===0)return null;if(!n&&Ce(r,o)!==null)return this.#n=t,this.requestUpdate(),null;this.#n=null,this.#o=t,this.#t.said.delete(t),this.requestUpdate();let l=await qt("ui","api/settings/save",this.#t.pending.body(t,r)),a=l.data,d=null;if(l.status===200&&Array.isArray(a?.results)){d=a.results,this.#t.pending.answer(t,r,d);let c=typeof a.saved_at=="number"?a.saved_at:Date.now()/1e3;this.#t.said.set(t,Ds(r,d,Is(c)))}else this.#t.said.set(t,Us(l.status));return this.#o=null,this.requestUpdate(),await this.#p(t),dispatchEvent(new CustomEvent(ce)),t==="ui"&&d?.some(c=>jt(c)&&ar.includes(c.key))&&this.#pt(),this.#A(),this.requestUpdate(),d}#ut(t,n){this.#x.set(t,n),this.requestUpdate()}async#ct(t,n,i){if(this.#b!==null)return;let r=`${t}/${n}`;this.#b=r,this.#v.delete(r),this.requestUpdate();let o=await qt("ui","api/settings/answer",{module:t,key:n,answer:i?"on":"off"}),l=o.data;o.status===200?(this.#x.delete(r),typeof l?.warning=="string"&&l.warning!==""&&this.#v.set(r,`Answered; ${l.warning}.${typeof l.fix=="string"?` Fix: ${l.fix}`:""}`)):this.#v.set(r,ds(o.status,l)),this.#b=null,this.requestUpdate(),await this.#p(t),dispatchEvent(new CustomEvent(ce))}#pt(){let t=this.#t.sections.get("ui")?.keys??[],n=r=>{let o=t.find(a=>a.name===r),l=o===void 0?void 0:y(o)??J(o);return typeof l=="string"?l:void 0},i=n("theme.mode");if(!(i===void 0||!lr.includes(i)))try{ir(i,n("theme.palette"))}catch{}}async#ht(t){let n=await this.#W(t,!0);this.#X(n)}#ft(){this.#n=null,this.#a=null,this.requestUpdate()}#gt(t){this.#t.pending.discard(t),this.#E(t)}#mt(t){this.#s=t,this.#n=null,this.requestUpdate(),this.updateComplete.then(()=>{this.renderRoot.querySelector("[data-part=save]")?.scrollIntoView({block:"nearest"})})}#Y(){this.#s=null,this.requestUpdate()}#J(){let t=this.#s;this.#s=null;for(let n of this.#t.pending.modules())this.#t.pending.discard(n);this.#t.said.clear(),this.#h=null,t?.()}async#xt(t){this.#a=this.#s,this.#s=null;let n=await this.#W(t);this.#X(n)}#X(t){if(this.#n!==null)return;let n=this.#a;this.#a=null,n!==null&&t!==null&&Ls(t)&&this.#t.pending.total()===0&&n(),this.requestUpdate()}updated(t){super.updated(t),this.#t.address!==null&&this.#i!==null&&this.#t.sections.has(this.#t.address.module)&&(clearTimeout(this.#i),this.#i=null)}render(){if(this.#u!==null)return u`<div class="failed" data-part="failed">
        <p data-line="failed">${this.#u}</p>
        <button type="button" @click=${()=>this.#V()}>Try again</button></div>`;let t=this.#t.address,n=this.#t.query.trim(),i=this.#t.listed,r;return i!==null&&n!==""?r=this.#$t(n,i):i!==null&&t?.view==="changed"?r=this.#vt(i,t.module):r=u`<div class="cols">
        ${this.#et(!0)}
        <section class="pane" data-part="pane" data-module=${t?.module??h}>${this.#kt()}</section>
      </div>`,u`${this.#bt()}${r}`}#bt(){let t=this.#t.query;return u`<div class="find" data-part="find">
      <input type="text" aria-label="Find a setting" placeholder="Find a setting" autocomplete="off" spellcheck="false"
        .value=${C(t)} @input=${n=>this.#S(n.target.value)}
        @keydown=${n=>{n.key==="Escape"&&t!==""&&(n.preventDefault(),this.#I())}}>
      ${t!==""?u`<button type="button" class="link dim" data-act="clear" @click=${()=>this.#I()}>Clear</button>`:h}
    </div>`}#Q(t){return t!==null?u` · <span data-line="partial">${t}</span>`:h}#$t(t,n){let{sections:i,showAll:r}=this.#t,o=Ts(t,n,i,this.#_(),r),l=d=>u`<div class="resh" data-part="found-head">
      <span data-line="count">${d}</span><span data-line="reads">${As}</span></div>`,a=o.elsewhere.map(d=>u`<p class="aside" data-line="elsewhere">${d}</p>`);return o.none!==null?u`${l(o.none)}<div class="cols">
        ${this.#et(!1)}
        <section class="pane" data-part="help"><p class="note help" data-line="help">${_s}</p>
          ${a}${this.#s!==null?this.#j(null):h}</section>
      </div>`:u`${l(u`${o.count}${this.#Q(o.reading)}`)}
      ${this.#Z(o.groups,t,"found")}
      ${a}
      ${this.#tt(o.groups)}`}#vt(t,n){let i=Cs(t,this.#t.sections,this.#_(),n);return u`<div class="resh" data-part="found-head">
        <span data-line="count">${i.count}${this.#Q(i.reading)}</span>
        <a href=${`/m/ui/settings/${n}`} class="back" data-act="back"
          @click=${r=>this.#k(r,n)}>${i.back}</a></div>
      ${this.#Z(i.groups,"","changed")}
      ${this.#tt(i.groups)}`}#Z(t,n,i){return t.length===0?h:u`<div class="cols res" data-part=${i}>${t.map((r,o)=>{let l=this.#t.sections.get(r.module),a=this.#o===r.module,d=o>0?"ln":"";return u`<div class=${`mods ${d}`} data-group-of=${r.module}>
          <a href=${`/m/ui/settings/${r.module}`} data-open=${r.module}
            @click=${c=>this.#k(c,r.module)}>${r.module}</a>
          <small data-line="tally">${r.tally}</small></div>
        <section class=${`pane ${d}`} data-part="group" data-module=${r.module}>
          ${r.keys.map(c=>this.#U(l,c,us(l,c)||a,n))}
          ${r.more!==null?u`<p class="morein" data-line="more-in">${r.more.replace(/ · Show them$/,"")} · <button
              type="button" class="link" data-act="show-all" @click=${()=>this.#yt(r.module)}>Show them</button></p>`:h}
          ${this.#wt(l)}
        </section>`})}</div>`}#yt(t){this.#t.showAll.add(t),this.requestUpdate()}#wt(t){let n=t.module;return this.#s!==null?h:this.#t.pending.count(n)>0||this.#o===n||this.#n===n||this.#t.said.has(n)?this.#at(t,!0):h}#tt(t){if(this.#s===null)return h;let n=this.#t.pending.modules(),i=n.length===1&&t.some(r=>r.module===n[0])?n[0]:null;return this.#j(i)}#et(t){let{listed:n,sections:i,error:r,address:o,pending:l}=this.#t;if(n===null)return u`<nav class="mods" data-part="list" aria-label="Modules" data-reading></nav>`;let a=cs(n,i,this.#_());return u`<nav class="mods" data-part="list" aria-label="Modules" ?data-reading=${a===null}>
      ${bs(n,i,this.#_()).map(d=>{let c=t&&o?.view==="module"&&o.module===d.module,p=l.count(d.module);return u`<a href=${`/m/ui/settings/${d.module}`} data-list=${d.module} class=${p>0?"u":""}
            aria-current=${c?"page":h} @click=${g=>this.#k(g,d.module)}
          >${d.module}${d.changed!==null?u`<i title=${`${d.changed} changed from the default`}>${d.changed}</i>`:h}</a>
          ${p>0?u`<span class="under" data-line="unsaved">${p} not saved</span>`:h}
          ${d.unreadable?u`<span class="under" data-line="unreadable">can't be read</span>`:h}`})}
      ${a!==null&&a>0?u`<a class="total" href="/m/ui/settings/changed" data-line="changed"
          @click=${d=>this.#H(d)}>${a} changed</a>`:h}
      ${r!==null?u`<p class="error" data-line="error">${r}</p>`:h}
    </nav>`}#kt(){let t=this.#t.address;if(t===null)return this.#e?u`<p class="note" data-line="reading">${ke}</p>`:h;let n=this.#t.sections.get(t.module),i=t.missing!==null?u`<p class="missing" data-line="missing">${t.missing}</p>`:h,r=this.#s!==null?this.#j(t.module):h;switch($s(n)){case"reading":return u`${this.#e?u`<p class="note" data-line="reading">${ke}</p>`:h}${r}${i}`;case"unreadable":{let o=n;return u`${this.#nt(o)}${r}${this.#B(o,r!==h)}${i}`}case"empty":return u`<p class="note" data-line="empty">${vs}</p>${r}${this.#B(n,r!==h)}${i}`;default:return u`${this.#St(n,t)}${this.#at(n)}${this.#B(n,!0)}${i}`}}#nt(t){return u`<div class="unreadable" data-part="unreadable">
        <p data-line="unreadable">${ks(t)}</p>
        ${t.fix?u`<p class="fix" data-line="fix">Fix: <code>${t.fix}</code>
          ${this.#z(t.fix)}</p>`:h}
      </div>`}#St(t,n){let i=ct(t.module,t.keys),{first:r,more:o}=hs(fs(i).filter(f=>!be(f))),l=this.#o===t.module,a=t.readonly||l,d=t.module==="ui"?this.#Rt(t,n,a):h,c=u`${t.error!==null?this.#nt(t):h}${this.#At(t,a)}`,p=this.#Et(t,i,l);if(o===null)return u`${c}${this.#D(t,r,a)}${p}${d}`;let g=xs(o);return u`${c}${this.#D(t,r,a)}
      <div class="more" data-part="more" ?data-open=${n.more}>
        <span><b>More</b><span data-line="more">${g.text}${g.changed?` · ${g.changed}`:""}</span></span>
        <button type="button" class="link" aria-expanded=${String(n.more)} @click=${()=>this.#K()}
          >${n.more?"Hide":"Show"}</button>
      </div>
      ${n.more?this.#D(t,o,a):h}${p}${d}`}#At(t,n){let i=is(t.module,K(t));return i.length===0?h:u`<div class="inst" data-part="install">
      <div class="subh" data-group="install">${rs}</div>
      <p class="tbll" data-line="install-line">${os}</p>
      ${i.map(r=>this.#_t(t,r,n))}
    </div>`}#_t(t,n,i){let r=n.install,o=t.module,l=`${o}/${n.name}`,a=this.#v.get(l),d=u`<p class="q" data-line="question">${as(r)}</p>`,c=a!==void 0?u`<div class="l2"><span class="said" data-line="answer-said">${a}</span></div>`:h;if(r.answered)return u`<div class="ask" data-install=${n.name} data-answered>${d}${this.#U(t,n,i)}${c}</div>`;let p=we(n),g=this.#x.get(l)??r.suggested,f=this.#b===l,x=i||p.locked||this.#b!==null,m=u`<code class=${p.labelled?"key":"key own"} data-line="key">${p.name}</code>`;return u`<div class="ask" data-install=${n.name} data-unanswered>
      ${d}
      <div class="set" data-key=${p.name} ?data-locked=${x}>
        <div class="l1">
          <span class="lb">${p.labelled?u`<span data-line="label">${p.label}</span><wbr>${m}`:m}</span>
          <span class="ctl acts">
            <span class="tri" role="radiogroup" aria-label=${p.label} data-control=${p.name}>${[!0,!1].map(b=>u`<button
              type="button" role="radio" data-value=${b?"on":"off"} aria-checked=${String(b===g)}
              ?disabled=${x} @click=${()=>this.#ut(l,b)}>${b?"On":"Off"}</button>`)}</span>
            <button type="button" class="link" data-act="answer" ?disabled=${x}
              @click=${()=>{this.#ct(o,n.name,g)}}>${f?"Answering…":"Confirm"}</button>
          </span>
        </div>
        <div class="l2"><span class="said">${p.lines.map((b,v)=>u`${v>0?" ":""}<span data-line="line">${b}</span>`)}</span>
          <span class="nt" data-line="unanswered">${ls(r,y(n)===!0)}</span></div>
      </div>
      ${c}
    </div>`}#Et(t,n,i){return Lt(t.keys,n).map(r=>u`<div class="tbl" data-part="table" data-table=${r.title}>
      <div class="tblh" data-line="table-title">${r.title}</div>
      ${r.line!==null?u`<p class="tbll" data-line="table-line">${r.line}</p>`:h}
      ${r.error!==null?u`<div class="unreadable" data-part="table-error">
          <p data-line="table-error">${r.error}</p>
          ${r.fix!==null?u`<p class="fix" data-line="table-fix">Fix: <code>${r.fix}</code>
            ${this.#z(r.fix)}</p>`:h}</div>`:this.#D(t,r.keys,i)}
    </div>`)}#Rt(t,n,i){let{gateway:r,gatewayError:o}=this.#t;if(r===null&&o!==null)return u`<div class="subh" data-group="phone">${le}</div>
        <p class="note" data-line="phone-failed">${o}</p>`;if(r?.installed!==!0)return h;let l=L(t.module,t.keys,!0).filter(a=>ut(t.module,a));return u`<div class="subh" data-group="phone">${le}</div>
      ${l.map(a=>this.#U(t,a,i))}
      <moxi-ui-phones .state=${r} ?pairing=${n.pair}
        @phone-pair=${a=>this.#Tt(a.detail.open)}></moxi-ui-phones>`}#Tt(t){let n=this.#t.address;if(!(n===null||n.view!=="module"||n.module!=="ui"||n.pair===t)){this.#t.address={...n,pair:t,missing:null};try{qs("ui",Ht(this.#t.address)),this.#d=location.pathname}catch{}this.requestUpdate()}}#D(t,n,i){return ms(n).map(r=>u`
      ${r.group?u`<div class="subh" data-group=${r.group}>${r.group}</div>`:h}
      ${r.keys.map(o=>this.#U(t,o,i))}`)}#U(t,n,i,r=""){let o=t.module,l=this.#t.pending,a=zt(l,o,n),d=we(a),c=i||d.locked,p=l.heldLine(o,t.keys,d.name),g=l.noteOf(o,d.name),f=p?.hurts===!0||Ps(n,y(a)),x=this.#l===d.name?u`<span class="copied" data-line="copied">Copied</span>`:h,m=u`<code class=${d.labelled?"key":"key own"} title="Copy the key" role="button" tabindex="0"
        data-line="key" @click=${()=>this.#T(d.name)}
        @keydown=${A=>{(A.key==="Enter"||A.key===" ")&&(A.preventDefault(),this.#T(d.name))}}
      >${this.#M(d.name,r)}</code>`,b=g!==void 0||d.lines.length>0||d.defaults!==null||p!==null,v=["set",p!==null?"un":"",f?"dg":""].filter(Boolean).join(" ");return u`<div class=${v} data-key=${d.name} ?data-locked=${c} ?data-held=${p!==null}>
      <div class="l1">
        <span class="lb">${d.labelled?u`<span data-line="label">${this.#M(d.label,r)}</span><wbr>${m}`:m}${x}</span>
        <span class="ctl">${this.#Mt(o,n,d,c)}</span>
      </div>
      ${d.control.kind==="switches"?h:this.#ot(o,n,d,c)}
      ${b?u`<div class="l2">
        <span class="said">${g!==void 0?this.#st(g.text,g.copy):d.lines.map((A,Vt)=>u`${Vt>0?" ":""}<span data-line="line">${this.#M(A,r)}</span>`)}</span>
        ${p!==null?this.#it(o,d.name,p.text,p.hurts):d.defaults!==null?u`<span class="nt" data-line="default">default ${d.defaults.words}${d.defaults.reset?u` · <button type="button" class="link" data-act="reset" ?disabled=${c}
              @click=${()=>{l.reset(o,n),this.#E(o)}}>Reset</button>`:h}</span>`:h}
      </div>`:h}
      ${d.refused!==null||d.warning!==null?u`<div class="l2"><span class="said">${d.refused!==null?u`<span data-line="refused">${this.#M(d.refused,r)}</span>`:h}${d.refused!==null&&d.warning!==null?" ":""}${d.warning!==null?u`<span data-line="warning">${this.#M(d.warning,r)}</span>`:h}</span></div>`:h}
      ${this.#Ct(o,n)}
      ${d.terminal!==null?u`<div class="l2"><span class="said"><span data-line="terminal">${d.terminal.lead} <code>${d.terminal.command}</code></span> ${this.#z(d.terminal.command)}</span></div>`:h}
      ${d.control.kind==="switches"?this.#ot(o,n,d,c):h}
    </div>`}#Ct(t,n){let i=this.#t.gateway;if(i===null||!ut(t,n)||n.name!=="gateway.enabled")return h;let r=Dn(i);return r!==null?u`<div class="l2"><span class="said" data-line="access">${r}</span></div>`:h}#M(t,n){return n===""?t:Es(t,n).map(i=>i.hit?u`<span class="hit">${i.text}</span>`:i.text)}#st(t,n){let i=t.startsWith("Not saved.")?"Not saved.":null;return u`<span data-line="note">${i!==null?u`<b>${i}</b>${t.slice(i.length)}`:t}</span>${n?u` ${this.#z(n)}`:h}`}#it(t,n,i,r){let[o,...l]=i.split(" · "),a=o==="not saved"?u`<b>${o}</b>${l.length>0?` · ${l.join(" · ")}`:""}`:i;return u`<span class="nt" data-line="held"><span class=${r?"w":""}>${a}</span> · <button type="button"
      class="link" data-act="undo" ?disabled=${this.#o===t}
      @click=${()=>{this.#t.pending.undo(t,n),this.#E(t)}}>Undo</button></span>`}#z(t){return this.#l===t?u`<span class="copied" data-line="copied">Copied</span>`:u`<button type="button" class="link" data-act="copy" @click=${()=>this.#T(t)}>Copy</button>`}#Mt(t,n,i,r){let o=i.control,l=i.name,a=`${t}/${l}`;switch(o.kind){case"switch":return u`<button type="button" class="sw" role="switch" aria-checked=${String(o.on)} aria-label=${i.label}
          data-control=${l} ?disabled=${r} @click=${()=>this.#c(t,n,!o.on)}></button>`;case"choices":return u`<span class="tri" role="radiogroup" aria-label=${i.label} data-control=${l}>
          ${o.options.map(d=>u`<button type="button" role="radio" data-value=${d.value}
            aria-checked=${String(d.value===o.selected)} ?disabled=${r}
            @click=${()=>this.#c(t,n,d.value)}>${d.words}</button>`)}</span>`;case"pick":return u`<span class="pick"><select class="fld" aria-label=${i.label} data-control=${l} ?disabled=${r}
          .value=${C(o.selected)} @change=${d=>this.#c(t,n,d.target.value)}>${o.options.map(d=>u`<option
            value=${d.value} ?selected=${d.value===o.selected}>${d.words}</option>`)}</select><span
            class="caret" aria-hidden="true">▾</span></span>`;case"number":return u`<input class="fld num" type="text" inputmode=${o.whole?"numeric":"decimal"}
          aria-label=${i.label} data-control=${l} ?disabled=${r}
          .value=${C(this.#rt(a,Ut,y(zt(this.#t.pending,t,n)),o.text))}
          @input=${d=>{let c=d.target.value;this.#m.set(a,c),this.#c(t,n,Ut(c))}}>
          ${o.unit?u`<span class="unit">${o.unit}</span>`:h}`;case"text":return u`<input class="fld txt" type="text" aria-label=${i.label} data-control=${l}
          placeholder=${o.path?es:h} .value=${C(o.text)} ?disabled=${r}
          @input=${d=>this.#c(t,n,d.target.value)}>`;case"long":case"lines":case"toml":{let d=this.#g.has(a),c=u`<button type="button" class="link" data-act="edit" aria-expanded=${String(d)}
          ?disabled=${r&&!d} @click=${()=>this.#dt(a)}>${d?"Done":"Edit"}</button>`;return o.kind==="lines"?u`<span class="dim" data-control=${l}>${o.items.length}
            ${o.items.length===1?"line":"lines"} · ${c}</span>`:u`<span data-control=${l}>${c}</span>`}case"names":{let d=this.#C(t,n);return u`<span class="toks" data-control=${l}>${o.items.length===0?u`<span class="dim" data-line="none">none</span>`:o.items.map((c,p)=>u`<span class="tok" data-item=${c}>${c}<button type="button"
              class="link" aria-label=${`Remove ${c}`} data-act="remove" ?disabled=${r}
              @click=${()=>this.#c(t,n,d.filter((g,f)=>f!==p))}>×</button></span>`)}
          ${this.#$===a?u`<input class="fld add" type="text" aria-label=${`Add to ${i.label}`} data-act="item"
                @keydown=${c=>this.#Nt(c,t,n)}
                @blur=${c=>this.#G(t,n,c.target.value)}>`:u`<button type="button" class="link dim" data-act="add" ?disabled=${r}
                @click=${()=>this.#Ot(a)}>Add</button>`}</span>`}case"rows":return u`<button type="button" class="link dim" data-control=${l} data-act="add" ?disabled=${r}
          @click=${()=>this.#c(t,n,[...this.#C(t,n),Object.fromEntries(o.columns.map(d=>[d,""]))])}>Add a row</button>`;case"switches":return h;case"word":return u`<span data-control=${l} data-line="word">${o.text}</span>`}}#rt(t,n,i,r){let o=this.#m.get(t);return o!==void 0&&O(n(o),i)?o:r}#Ot(t){this.#$=t,this.requestUpdate(),this.updateComplete.then(()=>this.renderRoot.querySelector("input[data-act=item]")?.focus())}#Nt(t,n,i){let r=t.target;if(t.key==="Enter"){t.preventDefault();let o=r.value;r.value="",this.#G(n,i,o)}else t.key==="Escape"&&(t.preventDefault(),r.value="",this.#$=null,this.requestUpdate())}#ot(t,n,i,r){let o=i.control,l=this.#g.has(`${t}/${i.name}`);switch(o.kind){case"long":return l?u`<textarea class="fld" aria-label=${i.label} data-field=${i.name} ?disabled=${r}
            .value=${C(o.text)} @input=${a=>this.#c(t,n,a.target.value)}></textarea>`:u`<span class="wide" data-line="first">${o.first}</span>`;case"toml":return l?u`<textarea class="fld" aria-label=${i.label} data-field=${i.name} ?disabled=${r}
            .value=${C(o.text)} @input=${a=>this.#lt(t,n,a.target.value)}></textarea>`:h;case"lines":{if(!l)return o.first?u`<span class="wide" data-line="first">${o.first}</span>`:h;let a=this.#C(t,n);return u`<div class="items" data-field=${i.name}>${o.items.map((d,c)=>u`<div class="item">
            <input class="fld" type="text" aria-label=${`${i.label}, line ${c+1}`} ?disabled=${r}
              .value=${C(d)} @input=${p=>this.#c(t,n,a.map((g,f)=>f===c?this.#F(n,p.target.value):g))}>
            <button type="button" class="link dim" data-act="remove" ?disabled=${r}
              @click=${()=>this.#c(t,n,a.filter((p,g)=>g!==c))}>Remove</button></div>`)}
          <span><button type="button" class="link dim" data-act="add" ?disabled=${r}
            @click=${()=>this.#c(t,n,[...a,""])}>Add a line</button></span></div>`}case"rows":{let a=this.#C(t,n),d=n.json!==void 0?y(n):null,c=(f,x)=>m=>{let b=Array.isArray(d)?d[f]?.[x]:void 0;if(b===void 0||typeof b=="string")return m;try{return JSON.parse(m)}catch{return m}},p=(f,x,m)=>{this.#m.set(`${t}/${i.name}/${f}.${x}`,m);let b=c(f,x)(m);this.#c(t,n,a.map((v,A)=>A===f?{...v,[x]:b}:v))},g=`repeat(${o.columns.length}, minmax(0, 1fr)) auto`;return u`<div class="table" role="table" aria-label=${i.label}
            ${_n(f=>f?.style.setProperty("grid-template-columns",g))}>
          ${o.columns.map(f=>u`<span class="h" role="columnheader">${f}</span>`)}<span></span>
          ${o.rows.map((f,x)=>u`${o.columns.map(m=>u`<input class="fld" type="text"
              aria-label=${`${m}, row ${x+1}`} data-cell=${`${x}.${m}`} ?disabled=${r}
              .value=${C(this.#rt(`${t}/${i.name}/${x}.${m}`,c(x,m),f[m],cr(f[m])))}
              @input=${b=>p(x,m,b.target.value)}>`)}
            <button type="button" class="link dim" data-act="remove" ?disabled=${r}
              @click=${()=>this.#c(t,n,a.filter((m,b)=>b!==x))}>Remove</button>`)}
        </div>`}case"switches":return u`<div class="entries">${o.toggles.map(a=>this.#Pt(t,n,i,a,r))}</div>`;default:return h}}#Pt(t,n,i,r,o){let l=this.#t.pending,a=this.#t.sections.get(t),d=l.heldLine(t,a?.keys??[n],r.key),c=l.noteOf(t,r.key),p=(Array.isArray(n.entries)?n.entries:[]).find(f=>f?.key===r.key),g=[r.line,r.locked?me:null].filter(f=>f!==null);return u`<div class=${d!==null?"entry un":"entry"} data-entry=${r.key}>
      <span>${r.label}</span>
      <button type="button" class="sw" role="switch" aria-checked=${String(r.on)} aria-label=${`${i.label} ${r.label}`}
        data-control=${r.key} ?disabled=${o||r.locked}
        @click=${()=>{l.editEntry(t,n,p?.name??r.label,!r.on),this.#E(t)}}
      ></button>
      ${g.length>0||d!==null||c!==void 0?u`<span class="l2">
        <span class="said">${c!==void 0?this.#st(c.text,c.copy):g.map(f=>u`<span data-line="line">${f}</span> `)}</span>
        ${d!==null?this.#it(t,r.key,d.text,d.hurts):h}</span>`:h}
    </div>`}#at(t,n=!1){let i=t.module;if(this.#s!==null)return this.#j(i);let r=t.keys,l=this.#t.pending.changes(i,r);if(this.#n===i){let v=Ce(r,l);if(v!==null)return u`<div class="save conf" data-part="save" data-state="confirm">
          <p class="msg" data-line="save">${v.asks.map((A,Vt)=>u`${Vt>0?" ":""}<b class="w"
            data-line="ask">${A.ask}</b> ${A.confirm}`)} ${v.rest}</p>
          <span class="btns"><button type="button" class="link" @click=${()=>this.#ft()}>${v.back}</button>
            <button type="button" class="btn wn" @click=${()=>{this.#ht(i)}}>${v.button}</button></span>
        </div>`}let a=this.#o===i,d=this.#t.said.get(i),c=a||d===void 0?zs(r,l,a):d,[p,...g]=c.split(" · "),f=/^\d+ (not saved|of \d+ saved)/.exec(p),x=n&&f?.[1]==="not saved"?` in ${i}`:"",m=f!==null?u`<b>${f[0]}</b>${x}${p.slice(f[0].length)}${g.length>0?` · ${g.join(" · ")}`:""}`:c,b=l.length>0&&!a;return u`<div class="save" data-part="save" data-state=${a?"saving":b?"held":"rest"}>
      <p class="msg" data-line="save">${m}</p>
      <span class="btns">${b?u`<button type="button" class="link" @click=${()=>this.#gt(i)}
          >Discard</button>`:h}
        <button type="button" class=${b?"btn acc":"btn"} ?disabled=${!b} @click=${()=>{this.#W(i)}}
          >Save</button></span>
    </div>`}#j(t){let n=this.#t.pending,r=js(n,t,p=>{let g=this.#t.sections.get(p)?.keys??[];return n.changes(p,g).map(f=>ht(g,f.name))});if(r===null)return h;let[o,...l]=r.lines,a=r.buttons.includes("Save and leave"),[d,...c]=a?o.split("? "):[o.replace(/\?$/,""),""];return u`<div class="save conf" data-part="save" data-state="leave">
      <p class="msg" data-line="save"><b>${d}?</b>${a?` ${c.join("? ")}`:h}
        ${l.map(p=>u`<span data-line="leave">${p}</span>`)}</p>
      <span class="btns">${a?u`<button type="button" class="link" @click=${()=>this.#Y()}>Stay</button>
          <button type="button" class="link" @click=${()=>this.#J()}>Leave without saving</button>
          <button type="button" class="btn acc" @click=${()=>{this.#xt(t)}}>Save and leave</button>`:u`<button type="button" class="link" @click=${()=>this.#J()}>Leave without saving</button>
          <button type="button" class="btn stay" @click=${()=>this.#Y()}>Stay</button>`}</span>
    </div>`}#B(t,n=!1){let i=this.#Lt(t.module),r=Lt(t.keys,[]).map(gs).filter(o=>o!==null);return u`<div class=${n?"foot after":"foot"} data-part="foot">
      <span class="files"><span class="file" data-line="file">${t.file?`Kept in ${t.file}`:""}</span>${r.map(o=>u`<span class="file" data-line="table-file">${o}</span>`)}</span>
      ${i!==null?u`<a href=${`/m/${t.module}/${i.route}`} data-module=${t.module}
        data-route=${i.route} data-line="page">${i.title}</a>`:h}
    </div>`}#Lt(t){if(t==="ui")return{route:"modules",title:"Modules"};if(!sr(t))return null;let n=er(t).find(i=>i.name==="page");return n?{route:"",title:n.title}:null}};function cr(s){return s==null?"":typeof s=="string"?s:JSON.stringify(s)}customElements.get(Vs)||customElements.define(Vs,Me);var Fs="moxi-ui-page",gr="ui.servers";function mr(s,e,t){if(s===0)return`No answer from the shell, so ${t} could not be read.`;if(s===403)return"This browser is signed out.";let n=e?.refused??e?.conflict??e?.error;return typeof n=="string"&&n?n:`The shell answered ${s} for ${t}.`}var xr=E`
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
  .card { display: grid; gap: 6px; padding: 10px 12px; border: 1px solid var(--moxi-border);
          border-radius: var(--moxi-radius-lg); background: var(--moxi-bg-raised); }
  .head { display: flex; flex-wrap: wrap; align-items: baseline; gap: var(--moxi-gap); }
  .head .grow { flex: 1; }
  .dim { color: var(--moxi-text-dim); }
  .small { font-size: var(--moxi-font-size-sm); }
  .tag { padding: 0 6px; border-radius: var(--moxi-radius); font-size: var(--moxi-font-size-sm); }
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
  ul.rows { display: grid; gap: 4px; margin: 0; padding: 0; list-style: none; }
  ul.rows li { display: grid; gap: 2px; padding: 4px 8px; border-left: 3px solid var(--moxi-border); }
  ul.rows li.ok { border-left-color: var(--moxi-ok); }
  ul.rows li.warn { border-left-color: var(--moxi-warn); }
  ul.rows li.fail { border-left-color: var(--moxi-error); }
  ul.rows li > * { color: var(--moxi-text); }
  .problem { padding: 8px 12px; border-radius: var(--moxi-radius); background: var(--moxi-error-soft); color: var(--moxi-error); }
`;function br(s){let e=document.createElement("p");e.className="small dim",e.dataset.line="reading",e.textContent="Reading…";let t=new ResizeObserver(()=>{s.offsetHeight!==0&&(t.disconnect(),e.remove())});return t.observe(s),e}var Pe=class extends k{constructor(){super(...arguments);this.route="";this.modules=null;this.checks=new Map;this.#t="none";this.#u="";this.#e=[];this.#i="";this.#l=0}static{this.styles=xr}static{this.properties={route:{type:String},modules:{state:!0},checks:{state:!0}}}#t;#u;#e;#i;#l;connectedCallback(){super.connectedCallback();let t=(this.getAttribute("route")??this.route??"").replace(/^\/+|\/+$/g,"");t===""?this.#t="home":t==="modules"?(this.#t="modules",this.#e.push(Bs("ui","modules",n=>{this.modules=n})),this.#e.push(Bs("ui","servers",()=>{}))):t==="settings"||t.startsWith("settings/")?(this.#t="settings",this.#u=t):this.#t="none"}disconnectedCallback(){super.disconnectedCallback();for(let t of this.#e)t();this.#e=[]}render(){return this.#t==="home"?u`<moxi-ui-home></moxi-ui-home>`:this.#t==="modules"?this.#d():this.#t==="settings"?this.#a():u`<h1>Nothing is here</h1>
      <p>${this.#r("ui","modules","Open the modules view")}.</p>`}updated(t){super.updated(t),this.#t==="modules"&&t.has("modules")&&this.#s()}#r(t,n,i){return u`<a href=${`/m/${t}/${n}`} @click=${r=>{r.button!==0||r.metaKey||r.ctrlKey||r.shiftKey||r.altKey||(r.preventDefault(),hr(t,n))}}>${i}</a>`}#d(){let t=this.modules,n=t===null?[]:ne(t.modules);return u`
      ${Ne()?h:u`<div class="bar">${this.#r("ui","settings","Settings")}</div>`}
      ${t?.error?u`<p class="problem">${t.error}</p>`:h}
      <div class="grid" id="home"></div>
      <h2>Installed</h2>
      ${t===null?u`<p class="dim">Reading the modules…</p>`:h}
      ${t!==null&&n.length===0?u`<p class="dim">No module is listed.</p>`:h}
      <div class="list">${n.map(i=>this.#f(i))}</div>
      <div class="grid" id="last"></div>`}#f(t){let n=pn(t),i=this.checks.get(t.name),r=t.name!=="ui"&&Ws(t.name)&&Oe(t.name).some(o=>o.name==="page");return u`<div class="card" data-module=${t.name}>
      <div class="head">
        <h3>${t.name}</h3>
        ${t.version?u`<span class="dim small">${t.version}</span>`:h}
        <span class="grow"></span>
        <span class="tag ${n.tone}">${n.text}</span>
      </div>
      ${t.summary?u`<p class="dim">${t.summary}</p>`:h}
      ${hn(t).map(o=>u`<p class="small ${o.tone??""}">${o.text}</p>`)}
      <div class="actions">
        ${r?this.#r(t.name,"","Open its panel"):h}
        ${Ne()?h:u`<button type="button" ?disabled=${i?.busy===!0}
          @click=${()=>this.#n(t.name)}>${i?.busy?"Checking…":"Check"}</button>`}
      </div>
      ${i!==void 0&&!i.busy?this.#o(i):h}
    </div>`}#o(t){return t.error?u`<p class="small fail">${t.error}</p>`:t.rows.length===0?u`<p class="small dim">The doctor has no rows for it.</p>`:u`<ul class="rows">${bn(t.rows).map(n=>u`
      <li class=${n.tone}>
        <div class="head"><span class="tag ${n.tone}">${n.tone}</span><code>${n.name}</code></div>
        <p class="small">${n.detail}</p>
        ${n.fix?u`<p class="small dim">Fix: <code>${n.fix}</code></p>`:h}
      </li>`)}</ul>`}async#n(t){this.checks=new Map(this.checks).set(t,{busy:!0,rows:[],error:null});let n=await pr("ui",`api/doctor?module=${encodeURIComponent(t)}`),i;n.status===200&&Array.isArray(n.data?.rows)?i={busy:!1,rows:n.data.rows,error:n.data.error??null}:i={busy:!1,rows:[],error:mr(n.status,n.data,"the doctor")},this.checks=new Map(this.checks).set(t,i)}async#s(){let t=this.renderRoot.querySelector("#home"),n=this.renderRoot.querySelector("#last");if(t===null||n===null||this.modules===null)return;let i=fn(this.modules.modules).filter(l=>Ws(l.module)),r=JSON.stringify(i.map(l=>[l.module,l.name,Oe(l.module).find(a=>a.name===l.name)?.url??""]));if(r===this.#i)return;this.#i=r;let o=this.#l+=1;t.replaceChildren(),n.replaceChildren();for(let l of i){let a=document.createElement("section");a.className="card",a.dataset.block=`${l.module}.${l.name}`;let d=document.createElement("h2");d.textContent=l.title;let c=document.createElement("div");a.append(d,br(c),c),(a.dataset.block===gr?n:t).append(a);let p=Oe(l.module).find(f=>f.name===l.name)?.url,g=await Rt(()=>fr(c,l.module,l.name),async()=>p===void 0?"no script":await Tt(l.module,p),()=>o===this.#l);if(g===null)return;if(!("placed"in g)){let f=document.createElement("p");f.className="small warn",f.textContent=`${l.module}'s ${l.name} could not be shown.`,c.append(f)}}}#a(){return Ne()?u`<p class="dim" data-line="desk">Settings are changed at the desk, on the computer's Moxi page.</p>
        <div class="bar">${this.#r("ui","","Home")}</div>`:u`<moxi-ui-settings route=${this.#u}></moxi-ui-settings>`}};customElements.get(Fs)||customElements.define(Fs,Pe);export{Pe as UiPage};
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
