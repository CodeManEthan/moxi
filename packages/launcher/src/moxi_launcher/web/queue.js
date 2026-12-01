var V=globalThis,B=V.ShadowRoot&&(V.ShadyCSS===void 0||V.ShadyCSS.nativeShadow)&&"adoptedStyleSheets"in Document.prototype&&"replace"in CSSStyleSheet.prototype,ie=Symbol(),xe=new WeakMap,U=class{constructor(t,e,i){if(this._$cssResult$=!0,i!==ie)throw Error("CSSResult is not constructable. Use `unsafeCSS` or `css` instead.");this.cssText=t,this.t=e}get styleSheet(){let t=this.o,e=this.t;if(B&&t===void 0){let i=e!==void 0&&e.length===1;i&&(t=xe.get(e)),t===void 0&&((this.o=t=new CSSStyleSheet).replaceSync(this.cssText),i&&xe.set(e,t))}return t}toString(){return this.cssText}},ve=s=>new U(typeof s=="string"?s:s+"",void 0,ie),re=(s,...t)=>{let e=s.length===1?s[0]:t.reduce((i,n,r)=>i+(o=>{if(o._$cssResult$===!0)return o.cssText;if(typeof o=="number")return o;throw Error("Value passed to 'css' function must be a 'css' function result: "+o+". Use 'unsafeCSS' to pass non-literal values, but take care to ensure page security.")})(n)+s[r+1],s[0]);return new U(e,s,ie)},Ae=(s,t)=>{if(B)s.adoptedStyleSheets=t.map(e=>e instanceof CSSStyleSheet?e:e.styleSheet);else for(let e of t){let i=document.createElement("style"),n=V.litNonce;n!==void 0&&i.setAttribute("nonce",n),i.textContent=e.cssText,s.appendChild(i)}},oe=B?s=>s:s=>s instanceof CSSStyleSheet?(t=>{let e="";for(let i of t.cssRules)e+=i.cssText;return ve(e)})(s):s;var{is:it,defineProperty:rt,getOwnPropertyDescriptor:ot,getOwnPropertyNames:at,getOwnPropertySymbols:lt,getPrototypeOf:ut}=Object,z=globalThis,ke=z.trustedTypes,dt=ke?ke.emptyScript:"",pt=z.reactiveElementPolyfillSupport,L=(s,t)=>s,ae={toAttribute(s,t){switch(t){case Boolean:s=s?dt:null;break;case Object:case Array:s=s==null?s:JSON.stringify(s)}return s},fromAttribute(s,t){let e=s;switch(t){case Boolean:e=s!==null;break;case Number:e=s===null?null:Number(s);break;case Object:case Array:try{e=JSON.parse(s)}catch{e=null}}return e}},Ee=(s,t)=>!it(s,t),Se={attribute:!0,type:String,converter:ae,reflect:!1,useDefault:!1,hasChanged:Ee};Symbol.metadata??=Symbol("metadata"),z.litPropertyMetadata??=new WeakMap;var b=class extends HTMLElement{static addInitializer(t){this._$Ei(),(this.l??=[]).push(t)}static get observedAttributes(){return this.finalize(),this._$Eh&&[...this._$Eh.keys()]}static createProperty(t,e=Se){if(e.state&&(e.attribute=!1),this._$Ei(),this.prototype.hasOwnProperty(t)&&((e=Object.create(e)).wrapped=!0),this.elementProperties.set(t,e),!e.noAccessor){let i=Symbol(),n=this.getPropertyDescriptor(t,i,e);n!==void 0&&rt(this.prototype,t,n)}}static getPropertyDescriptor(t,e,i){let{get:n,set:r}=ot(this.prototype,t)??{get(){return this[e]},set(o){this[e]=o}};return{get:n,set(o){let p=n?.call(this);r?.call(this,o),this.requestUpdate(t,p,i)},configurable:!0,enumerable:!0}}static getPropertyOptions(t){return this.elementProperties.get(t)??Se}static _$Ei(){if(this.hasOwnProperty(L("elementProperties")))return;let t=ut(this);t.finalize(),t.l!==void 0&&(this.l=[...t.l]),this.elementProperties=new Map(t.elementProperties)}static finalize(){if(this.hasOwnProperty(L("finalized")))return;if(this.finalized=!0,this._$Ei(),this.hasOwnProperty(L("properties"))){let e=this.properties,i=[...at(e),...lt(e)];for(let n of i)this.createProperty(n,e[n])}let t=this[Symbol.metadata];if(t!==null){let e=litPropertyMetadata.get(t);if(e!==void 0)for(let[i,n]of e)this.elementProperties.set(i,n)}this._$Eh=new Map;for(let[e,i]of this.elementProperties){let n=this._$Eu(e,i);n!==void 0&&this._$Eh.set(n,e)}this.elementStyles=this.finalizeStyles(this.styles)}static finalizeStyles(t){let e=[];if(Array.isArray(t)){let i=new Set(t.flat(1/0).reverse());for(let n of i)e.unshift(oe(n))}else t!==void 0&&e.push(oe(t));return e}static _$Eu(t,e){let i=e.attribute;return i===!1?void 0:typeof i=="string"?i:typeof t=="string"?t.toLowerCase():void 0}constructor(){super(),this._$Ep=void 0,this.isUpdatePending=!1,this.hasUpdated=!1,this._$Em=null,this._$Ev()}_$Ev(){this._$ES=new Promise(t=>this.enableUpdating=t),this._$AL=new Map,this._$E_(),this.requestUpdate(),this.constructor.l?.forEach(t=>t(this))}addController(t){(this._$EO??=new Set).add(t),this.renderRoot!==void 0&&this.isConnected&&t.hostConnected?.()}removeController(t){this._$EO?.delete(t)}_$E_(){let t=new Map,e=this.constructor.elementProperties;for(let i of e.keys())this.hasOwnProperty(i)&&(t.set(i,this[i]),delete this[i]);t.size>0&&(this._$Ep=t)}createRenderRoot(){let t=this.shadowRoot??this.attachShadow(this.constructor.shadowRootOptions);return Ae(t,this.constructor.elementStyles),t}connectedCallback(){this.renderRoot??=this.createRenderRoot(),this.enableUpdating(!0),this._$EO?.forEach(t=>t.hostConnected?.())}enableUpdating(t){}disconnectedCallback(){this._$EO?.forEach(t=>t.hostDisconnected?.())}attributeChangedCallback(t,e,i){this._$AK(t,i)}_$ET(t,e){let i=this.constructor.elementProperties.get(t),n=this.constructor._$Eu(t,i);if(n!==void 0&&i.reflect===!0){let r=(i.converter?.toAttribute!==void 0?i.converter:ae).toAttribute(e,i.type);this._$Em=t,r==null?this.removeAttribute(n):this.setAttribute(n,r),this._$Em=null}}_$AK(t,e){let i=this.constructor,n=i._$Eh.get(t);if(n!==void 0&&this._$Em!==n){let r=i.getPropertyOptions(n),o=typeof r.converter=="function"?{fromAttribute:r.converter}:r.converter?.fromAttribute!==void 0?r.converter:ae;this._$Em=n;let p=o.fromAttribute(e,r.type);this[n]=p??this._$Ej?.get(n)??p,this._$Em=null}}requestUpdate(t,e,i,n=!1,r){if(t!==void 0){let o=this.constructor;if(n===!1&&(r=this[t]),i??=o.getPropertyOptions(t),!((i.hasChanged??Ee)(r,e)||i.useDefault&&i.reflect&&r===this._$Ej?.get(t)&&!this.hasAttribute(o._$Eu(t,i))))return;this.C(t,e,i)}this.isUpdatePending===!1&&(this._$ES=this._$EP())}C(t,e,{useDefault:i,reflect:n,wrapped:r},o){i&&!(this._$Ej??=new Map).has(t)&&(this._$Ej.set(t,o??e??this[t]),r!==!0||o!==void 0)||(this._$AL.has(t)||(this.hasUpdated||i||(e=void 0),this._$AL.set(t,e)),n===!0&&this._$Em!==t&&(this._$Eq??=new Set).add(t))}async _$EP(){this.isUpdatePending=!0;try{await this._$ES}catch(e){Promise.reject(e)}let t=this.scheduleUpdate();return t!=null&&await t,!this.isUpdatePending}scheduleUpdate(){return this.performUpdate()}performUpdate(){if(!this.isUpdatePending)return;if(!this.hasUpdated){if(this.renderRoot??=this.createRenderRoot(),this._$Ep){for(let[n,r]of this._$Ep)this[n]=r;this._$Ep=void 0}let i=this.constructor.elementProperties;if(i.size>0)for(let[n,r]of i){let{wrapped:o}=r,p=this[n];o!==!0||this._$AL.has(n)||p===void 0||this.C(n,void 0,r,p)}}let t=!1,e=this._$AL;try{t=this.shouldUpdate(e),t?(this.willUpdate(e),this._$EO?.forEach(i=>i.hostUpdate?.()),this.update(e)):this._$EM()}catch(i){throw t=!1,this._$EM(),i}t&&this._$AE(e)}willUpdate(t){}_$AE(t){this._$EO?.forEach(e=>e.hostUpdated?.()),this.hasUpdated||(this.hasUpdated=!0,this.firstUpdated(t)),this.updated(t)}_$EM(){this._$AL=new Map,this.isUpdatePending=!1}get updateComplete(){return this.getUpdateComplete()}getUpdateComplete(){return this._$ES}shouldUpdate(t){return!0}update(t){this._$Eq&&=this._$Eq.forEach(e=>this._$ET(e,this[e])),this._$EM()}updated(t){}firstUpdated(t){}};b.elementStyles=[],b.shadowRootOptions={mode:"open"},b[L("elementProperties")]=new Map,b[L("finalized")]=new Map,pt?.({ReactiveElement:b}),(z.reactiveElementVersions??=[]).push("2.1.2");var ue=globalThis,Re=s=>s,I=ue.trustedTypes,Ce=I?I.createPolicy("lit-html",{createHTML:s=>s}):void 0,de="$lit$",x=`lit$${Math.random().toFixed(9).slice(2)}$`,pe="?"+x,ct=`<${pe}>`,R=document,M=()=>R.createComment(""),O=s=>s===null||typeof s!="object"&&typeof s!="function",ce=Array.isArray,Le=s=>ce(s)||typeof s?.[Symbol.iterator]=="function",le=`[ 	
\f\r]`,N=/<(?:(!--|\/[^a-zA-Z])|(\/?[a-zA-Z][^>\s]*)|(\/?$))/g,qe=/-->/g,Pe=/>/g,S=RegExp(`>|${le}(?:([^\\s"'>=/]+)(${le}*=${le}*(?:[^ 	
\f\r"'\`<>=]|("|')|))|$)`,"g"),Qe=/'/g,Te=/"/g,Ne=/^(?:script|style|textarea|title)$/i,he=s=>(t,...e)=>({_$litType$:s,strings:t,values:e}),l=he(1),Lt=he(2),Nt=he(3),v=Symbol.for("lit-noChange"),d=Symbol.for("lit-nothing"),Ue=new WeakMap,E=R.createTreeWalker(R,129);function Me(s,t){if(!ce(s)||!s.hasOwnProperty("raw"))throw Error("invalid template strings array");return Ce!==void 0?Ce.createHTML(t):t}var Oe=(s,t)=>{let e=s.length-1,i=[],n,r=t===2?"<svg>":t===3?"<math>":"",o=N;for(let p=0;p<e;p++){let a=s[p],h,g,c=-1,m=0;for(;m<a.length&&(o.lastIndex=m,g=o.exec(a),g!==null);)m=o.lastIndex,o===N?g[1]==="!--"?o=qe:g[1]!==void 0?o=Pe:g[2]!==void 0?(Ne.test(g[2])&&(n=RegExp("</"+g[2],"g")),o=S):g[3]!==void 0&&(o=S):o===S?g[0]===">"?(o=n??N,c=-1):g[1]===void 0?c=-2:(c=o.lastIndex-g[2].length,h=g[1],o=g[3]===void 0?S:g[3]==='"'?Te:Qe):o===Te||o===Qe?o=S:o===qe||o===Pe?o=N:(o=S,n=void 0);let f=o===S&&s[p+1].startsWith("/>")?" ":"";r+=o===N?a+ct:c>=0?(i.push(h),a.slice(0,c)+de+a.slice(c)+x+f):a+x+(c===-2?p:f)}return[Me(s,r+(s[e]||"<?>")+(t===2?"</svg>":t===3?"</math>":"")),i]},J=class s{constructor({strings:t,_$litType$:e},i){let n;this.parts=[];let r=0,o=0,p=t.length-1,a=this.parts,[h,g]=Oe(t,e);if(this.el=s.createElement(h,i),E.currentNode=this.el.content,e===2||e===3){let c=this.el.content.firstChild;c.replaceWith(...c.childNodes)}for(;(n=E.nextNode())!==null&&a.length<p;){if(n.nodeType===1){if(n.hasAttributes())for(let c of n.getAttributeNames())if(c.endsWith(de)){let m=g[o++],f=n.getAttribute(c).split(x),_=/([.?@])?(.*)/.exec(m);a.push({type:1,index:r,name:_[2],strings:f,ctor:_[1]==="."?F:_[1]==="?"?K:_[1]==="@"?Y:q}),n.removeAttribute(c)}else c.startsWith(x)&&(a.push({type:6,index:r}),n.removeAttribute(c));if(Ne.test(n.tagName)){let c=n.textContent.split(x),m=c.length-1;if(m>0){n.textContent=I?I.emptyScript:"";for(let f=0;f<m;f++)n.append(c[f],M()),E.nextNode(),a.push({type:2,index:++r});n.append(c[m],M())}}}else if(n.nodeType===8)if(n.data===pe)a.push({type:2,index:r});else{let c=-1;for(;(c=n.data.indexOf(x,c+1))!==-1;)a.push({type:7,index:r}),c+=x.length-1}r++}}static createElement(t,e){let i=R.createElement("template");return i.innerHTML=t,i}};function C(s,t,e=s,i){if(t===v)return t;let n=i!==void 0?e._$Co?.[i]:e._$Cl,r=O(t)?void 0:t._$litDirective$;return n?.constructor!==r&&(n?._$AO?.(!1),r===void 0?n=void 0:(n=new r(s),n._$AT(s,e,i)),i!==void 0?(e._$Co??=[])[i]=n:e._$Cl=n),n!==void 0&&(t=C(s,n._$AS(s,t.values),n,i)),t}var W=class{constructor(t,e){this._$AV=[],this._$AN=void 0,this._$AD=t,this._$AM=e}get parentNode(){return this._$AM.parentNode}get _$AU(){return this._$AM._$AU}u(t){let{el:{content:e},parts:i}=this._$AD,n=(t?.creationScope??R).importNode(e,!0);E.currentNode=n;let r=E.nextNode(),o=0,p=0,a=i[0];for(;a!==void 0;){if(o===a.index){let h;a.type===2?h=new P(r,r.nextSibling,this,t):a.type===1?h=new a.ctor(r,a.name,a.strings,this,t):a.type===6&&(h=new Z(r,this,t)),this._$AV.push(h),a=i[++p]}o!==a?.index&&(r=E.nextNode(),o++)}return E.currentNode=R,n}p(t){let e=0;for(let i of this._$AV)i!==void 0&&(i.strings!==void 0?(i._$AI(t,i,e),e+=i.strings.length-2):i._$AI(t[e])),e++}},P=class s{get _$AU(){return this._$AM?._$AU??this._$Cv}constructor(t,e,i,n){this.type=2,this._$AH=d,this._$AN=void 0,this._$AA=t,this._$AB=e,this._$AM=i,this.options=n,this._$Cv=n?.isConnected??!0}get parentNode(){let t=this._$AA.parentNode,e=this._$AM;return e!==void 0&&t?.nodeType===11&&(t=e.parentNode),t}get startNode(){return this._$AA}get endNode(){return this._$AB}_$AI(t,e=this){t=C(this,t,e),O(t)?t===d||t==null||t===""?(this._$AH!==d&&this._$AR(),this._$AH=d):t!==this._$AH&&t!==v&&this._(t):t._$litType$!==void 0?this.$(t):t.nodeType!==void 0?this.T(t):Le(t)?this.k(t):this._(t)}O(t){return this._$AA.parentNode.insertBefore(t,this._$AB)}T(t){this._$AH!==t&&(this._$AR(),this._$AH=this.O(t))}_(t){this._$AH!==d&&O(this._$AH)?this._$AA.nextSibling.data=t:this.T(R.createTextNode(t)),this._$AH=t}$(t){let{values:e,_$litType$:i}=t,n=typeof i=="number"?this._$AC(t):(i.el===void 0&&(i.el=J.createElement(Me(i.h,i.h[0]),this.options)),i);if(this._$AH?._$AD===n)this._$AH.p(e);else{let r=new W(n,this),o=r.u(this.options);r.p(e),this.T(o),this._$AH=r}}_$AC(t){let e=Ue.get(t.strings);return e===void 0&&Ue.set(t.strings,e=new J(t)),e}k(t){ce(this._$AH)||(this._$AH=[],this._$AR());let e=this._$AH,i,n=0;for(let r of t)n===e.length?e.push(i=new s(this.O(M()),this.O(M()),this,this.options)):i=e[n],i._$AI(r),n++;n<e.length&&(this._$AR(i&&i._$AB.nextSibling,n),e.length=n)}_$AR(t=this._$AA.nextSibling,e){for(this._$AP?.(!1,!0,e);t!==this._$AB;){let i=Re(t).nextSibling;Re(t).remove(),t=i}}setConnected(t){this._$AM===void 0&&(this._$Cv=t,this._$AP?.(t))}},q=class{get tagName(){return this.element.tagName}get _$AU(){return this._$AM._$AU}constructor(t,e,i,n,r){this.type=1,this._$AH=d,this._$AN=void 0,this.element=t,this.name=e,this._$AM=n,this.options=r,i.length>2||i[0]!==""||i[1]!==""?(this._$AH=Array(i.length-1).fill(new String),this.strings=i):this._$AH=d}_$AI(t,e=this,i,n){let r=this.strings,o=!1;if(r===void 0)t=C(this,t,e,0),o=!O(t)||t!==this._$AH&&t!==v,o&&(this._$AH=t);else{let p=t,a,h;for(t=r[0],a=0;a<r.length-1;a++)h=C(this,p[i+a],e,a),h===v&&(h=this._$AH[a]),o||=!O(h)||h!==this._$AH[a],h===d?t=d:t!==d&&(t+=(h??"")+r[a+1]),this._$AH[a]=h}o&&!n&&this.j(t)}j(t){t===d?this.element.removeAttribute(this.name):this.element.setAttribute(this.name,t??"")}},F=class extends q{constructor(){super(...arguments),this.type=3}j(t){this.element[this.name]=t===d?void 0:t}},K=class extends q{constructor(){super(...arguments),this.type=4}j(t){this.element.toggleAttribute(this.name,!!t&&t!==d)}},Y=class extends q{constructor(t,e,i,n,r){super(t,e,i,n,r),this.type=5}_$AI(t,e=this){if((t=C(this,t,e,0)??d)===v)return;let i=this._$AH,n=t===d&&i!==d||t.capture!==i.capture||t.once!==i.once||t.passive!==i.passive,r=t!==d&&(i===d||n);n&&this.element.removeEventListener(this.name,this,i),r&&this.element.addEventListener(this.name,this,t),this._$AH=t}handleEvent(t){typeof this._$AH=="function"?this._$AH.call(this.options?.host??this.element,t):this._$AH.handleEvent(t)}},Z=class{constructor(t,e,i){this.element=t,this.type=6,this._$AN=void 0,this._$AM=e,this.options=i}get _$AU(){return this._$AM._$AU}_$AI(t){C(this,t)}},Je={M:de,P:x,A:pe,C:1,L:Oe,R:W,D:Le,V:C,I:P,H:q,N:K,U:Y,B:F,F:Z},ht=ue.litHtmlPolyfillSupport;ht?.(J,P),(ue.litHtmlVersions??=[]).push("3.3.3");var De=(s,t,e)=>{let i=e?.renderBefore??t,n=i._$litPart$;if(n===void 0){let r=e?.renderBefore??null;i._$litPart$=n=new P(t.insertBefore(M(),r),r,void 0,e??{})}return n._$AI(s),n};var fe=globalThis,A=class extends b{constructor(){super(...arguments),this.renderOptions={host:this},this._$Do=void 0}createRenderRoot(){let t=super.createRenderRoot();return this.renderOptions.renderBefore??=t.firstChild,t}update(t){let e=this.render();this.hasUpdated||(this.renderOptions.isConnected=this.isConnected),super.update(t),this._$Do=De(e,this.renderRoot,this.renderOptions)}connectedCallback(){super.connectedCallback(),this._$Do?.setConnected(!0)}disconnectedCallback(){super.disconnectedCallback(),this._$Do?.setConnected(!1)}render(){return v}};A._$litElement$=!0,A.finalized=!0,fe.litElementHydrateSupport?.({LitElement:A});var ft=fe.litElementPolyfillSupport;ft?.({LitElement:A});(fe.litElementVersions??=[]).push("4.2.2");var He={ATTRIBUTE:1,CHILD:2,PROPERTY:3,BOOLEAN_ATTRIBUTE:4,EVENT:5,ELEMENT:6},Ve=s=>(...t)=>({_$litDirective$:s,values:t}),G=class{constructor(t){}get _$AU(){return this._$AM._$AU}_$AT(t,e,i){this._$Ct=t,this._$AM=e,this._$Ci=i}_$AS(t,e){return this.update(t,e)}update(t,e){return this.render(...e)}};var{I:mt}=Je,Be=s=>s;var ze=()=>document.createComment(""),Q=(s,t,e)=>{let i=s._$AA.parentNode,n=t===void 0?s._$AB:t._$AA;if(e===void 0){let r=i.insertBefore(ze(),n),o=i.insertBefore(ze(),n);e=new mt(r,o,s,s.options)}else{let r=e._$AB.nextSibling,o=e._$AM,p=o!==s;if(p){let a;e._$AQ?.(s),e._$AM=s,e._$AP!==void 0&&(a=s._$AU)!==o._$AU&&e._$AP(a)}if(r!==n||p){let a=e._$AA;for(;a!==r;){let h=Be(a).nextSibling;Be(i).insertBefore(a,n),a=h}}}return e},k=(s,t,e=s)=>(s._$AI(t,e),s),gt={},Ie=(s,t=gt)=>s._$AH=t,We=s=>s._$AH,X=s=>{s._$AR(),s._$AA.remove()};var Fe=(s,t,e)=>{let i=new Map;for(let n=t;n<=e;n++)i.set(s[n],n);return i},D=Ve(class extends G{constructor(s){if(super(s),s.type!==He.CHILD)throw Error("repeat() can only be used in text expressions")}dt(s,t,e){let i;e===void 0?e=t:t!==void 0&&(i=t);let n=[],r=[],o=0;for(let p of s)n[o]=i?i(p,o):o,r[o]=e(p,o),o++;return{values:r,keys:n}}render(s,t,e){return this.dt(s,t,e).values}update(s,[t,e,i]){let n=We(s),{values:r,keys:o}=this.dt(t,e,i);if(!Array.isArray(n))return this.ut=o,r;let p=this.ut??=[],a=[],h,g,c=0,m=n.length-1,f=0,_=r.length-1;for(;c<=m&&f<=_;)if(n[c]===null)c++;else if(n[m]===null)m--;else if(p[c]===o[f])a[f]=k(n[c],r[f]),c++,f++;else if(p[m]===o[_])a[_]=k(n[m],r[_]),m--,_--;else if(p[c]===o[_])a[_]=k(n[c],r[_]),Q(s,a[_+1],n[c]),c++,_--;else if(p[m]===o[f])a[f]=k(n[m],r[f]),Q(s,n[c],n[m]),m--,f++;else if(h===void 0&&(h=Fe(o,f,_),g=Fe(p,c,m)),h.has(p[c]))if(h.has(p[m])){let w=g.get(o[f]),ne=w!==void 0?n[w]:null;if(ne===null){let be=Q(s,n[c]);k(be,r[f]),a[f]=be}else a[f]=k(ne,r[f]),Q(s,n[c],ne),n[w]=null;f++}else X(n[m]),m--;else X(n[c]),c++;for(;f<=_;){let w=Q(s,a[_+1]);k(w,r[f]),a[f++]=w}for(;c<=m;){let w=n[c++];w!==null&&X(w)}return this.ut=o,Ie(s,a),v}});import{api as me,gateway as j,installed as ee,navigate as ge,place as Ke,readLater as as,subscribe as Ye}from"/m/ui/client.js";var _t=new Set(["done","failed","removed"]),$t=new Set(["launching","running"]);function y(s){return typeof s=="object"&&s!==null&&!Array.isArray(s)}function u(s){return typeof s=="string"?s:null}function T(s){return Array.isArray(s)?s.filter(t=>typeof t=="string"):[]}function $(s){return typeof s=="number"&&Number.isInteger(s)?s:null}function yt(s){return typeof s=="number"&&Number.isFinite(s)?s:null}function wt(s){return!y(s)||typeof s.code!="string"||typeof s.problem!="string"?null:{code:s.code,row:u(s.row),problem:s.problem,hint:u(s.hint)??""}}function bt(s){return y(s)?{has_room:s.has_room===!0,wrap:s.wrap===!0,reason:u(s.reason)??"",why:u(s.why)??"",window:u(s.window),used_percent:yt(s.used_percent),room_at:u(s.room_at),room_expected:u(s.room_expected),at:u(s.at)}:null}function xt(s){return!y(s)||typeof s.name!="string"||typeof s.harness!="string"?null:{name:s.name,harness:s.harness,in_rotation:s.in_rotation!==!1,preset:u(s.preset),max_running:$(s.max_running)??1,running:$(s.running)??0,wall_clock_s:$(s.wall_clock_s)??14400,target:u(s.target)??"headless",accepts:Array.isArray(s.accepts)?T(s.accepts):null,has_rule:s.has_rule===!0,pulled:s.pulled===!0,answer:bt(s.answer),refused:T(s.refused),warnings:T(s.warnings),wrap_marks_note:u(s.wrap_marks_note)}}function vt(s,t){return s==="running"||s==="waiting"||s==="ended"?s:$t.has(t)?"running":_t.has(t)?"ended":"waiting"}function At(s,t){return!y(s)||typeof s.job_id!="string"||typeof s.state!="string"||typeof s.harness!="string"?null:{seq:$(s.seq)??t+1,job_id:s.job_id,group:vt(s.group,s.state),state:s.state,reason:u(s.reason),work:u(s.work)??"build",harness:s.harness,harnesses:Array.isArray(s.harnesses)?T(s.harnesses):null,summary:u(s.summary),cwd:u(s.cwd)??"",entry:u(s.entry),position:$(s.position),moved_first:s.moved_first===!0,model:u(s.model),run_harness:u(s.run_harness),since:u(s.since),ends_by:u(s.ends_by),bound_s:$(s.bound_s),bound_from:u(s.bound_from),request_id:u(s.request_id),session_id:u(s.session_id),ended_by_hand:s.ended_by_hand===!0,created_at:u(s.created_at)??"",updated_at:u(s.updated_at)??"",ended_at:u(s.ended_at)}}function Ze(s){if(!y(s))return null;let{state:t,detail:e}=s;if(e!=null&&typeof e!="string"||t!=="up"&&t!=="error")return null;if(t==="error")return{state:"error",detail:e??null,entries:[],presets_error:null,walked:0,jobs:[]};if(!Array.isArray(s.jobs))return null;let i=Array.isArray(s.entries)?s.entries.map(xt).filter(r=>r!==null):[],n=s.jobs.map(At).filter(r=>r!==null);return{state:"up",detail:null,entries:i,presets_error:u(s.presets_error),walked:$(s.walked)??0,jobs:n}}function kt(s){return y(s)?{n:$(s.n),request_id:u(s.request_id),session_id:u(s.session_id),entry:u(s.entry),harness:u(s.harness),model:u(s.model),target:u(s.target),bound_s:$(s.bound_s),bound_from:u(s.bound_from),ends_by:u(s.ends_by),bound_words:u(s.bound_words),outcome:u(s.outcome),end_reason:u(s.end_reason),exit_status:u(s.exit_status),ended_by_hand:s.ended_by_hand===!0,run_log:u(s.run_log),handoff_path:u(s.handoff_path),handoff_first_line:u(s.handoff_first_line),handoff_note:u(s.handoff_note)}:null}function St(s){return!y(s)||typeof s.kind!="string"||typeof s.at!="string"?null:{id:$(s.id)??0,at:s.at,kind:s.kind,line:u(s.line)??"",detail:u(s.detail)??"{}"}}function Ge(s){if(!y(s))return null;let{state:t,detail:e}=s;if(e!=null&&typeof e!="string"||t!=="up"&&t!=="error")return null;if(t==="error")return{state:"error",detail:e??null,item:null,refused:null};let i=wt(s.refused),n=s.item;if(!y(n)||typeof n.job_id!="string"||typeof n.state!="string")return{state:"up",detail:null,item:null,refused:i};let r=Array.isArray(n.settings)?n.settings.filter(a=>y(a)&&typeof a.name=="string"&&typeof a.value=="string").map(a=>({name:a.name,value:a.value})):[],o=Array.isArray(n.runs)?n.runs.map(kt).filter(a=>a!==null):[],p=Array.isArray(n.events)?n.events.map(St).filter(a=>a!==null):[];return{state:"up",detail:null,refused:i,item:{seq:$(n.seq)??0,job_id:n.job_id,state:n.state,reason:u(n.reason),work:u(n.work)??"build",harness:u(n.harness)??"any",harnesses:Array.isArray(n.harnesses)?T(n.harnesses):null,chain:u(n.chain)??n.job_id,notify:u(n.notify),cwd:u(n.cwd)??"",actor:u(n.actor)??"",entry:u(n.entry),created_at:u(n.created_at)??"",updated_at:u(n.updated_at)??"",ended_at:u(n.ended_at),position:$(n.position),walked:$(n.walked)??0,moved_first:n.moved_first===!0,first_rank:$(n.first_rank),wall_clock_note:u(n.wall_clock_note)??"",argv:Array.isArray(n.argv)?T(n.argv):null,settings:r,prompt:u(n.prompt),runs:o,events:p}}}function Xe(s){let t=[],e=[],i=[];for(let n of s)n.group==="running"?t.push(n):n.group==="ended"?i.push(n):e.push(n);return{running:t,waiting:e,ended:i}}function _e(s){return s>=3600&&s%3600===0?`${s/3600}h (${s} s)`:s>=60&&s%60===0?`${s/60}m (${s} s)`:`${s} s`}function je(s){let t=s.answer;if(t===null)return"unread";let e=t.has_room?t.why&&t.why!=="room"?`room · ${t.why}`:"room":`no room: ${t.why||t.reason}`,i=t.room_expected??t.room_at;return i&&(e+=`, room expected ${i}`,s.pulled||(e+=" (early clear shows after a run by hand)")),e}function te(s){return s.harness==="command"?`command${s.summary?` · ${s.summary}`:""}`:s.harnesses&&s.harnesses.length>0?s.harnesses.join(", "):s.harness||"any"}function et(s,t){return s.position===null?"no position":t>0?`position ${s.position} of ${t}`:`position ${s.position}`}function H(s){if(!s)return"";let t=s.trim(),e=/^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})/.exec(t);return e?`${e[1]} ${e[2]}Z`:t}function $e(s,t){return t&&s.session_id&&s.harness&&s.harness!=="command"?{module:"sessions",route:[s.harness,s.session_id].map(encodeURIComponent).join("/"),label:"Open session"}:s.request_id?{module:"ui",route:`#launch-${encodeURIComponent(s.request_id)}`,label:"Open launch"}:null}function ye(s){return s.route.startsWith("#")?`/m/${s.module}/${s.route}`:`/m/${s.module}/${s.route}`}var Et=3,Rt=1e3;function tt(s){return Ze(s)}function Ct(s){return s===0?"no answer from the shell":s===200?"the launcher's page server sent an answer that can't be read":`the launcher's page server answered ${s}`}var qt=s=>new Promise(t=>setTimeout(t,s)),se=class{constructor(t,e,i,{topic:n,wait:r=qt}={}){this.value=null;this.failure=null;this.gone=!1;this.loading=!0;this.#n=null;this.#a=!1;this.#i=!1;this.#e=t,this.#r=e,this.#t=n??e,this.#s=i,this.#o=r}#e;#r;#t;#s;#o;#n;#a;#i;close(){this.#i=!0}refresh(){return this.#n?(this.#a=!0,this.#n):(this.#n=(async()=>{try{do this.#a=!1,await this.#l();while(this.#a&&!this.#i)}finally{this.#n=null}})(),this.#n)}topic(t){if(this.#i)return;let e=this.#t(t);if(e===null||this.value===null||this.failure!==null||this.gone){this.refresh();return}this.value=e,this.#s()}async#l(){let t=await this.#e();for(let i=0;t.status===503&&i<Et&&!this.#i;i+=1){if(await this.#o(Rt),this.#i)return;t=await this.#e()}if(this.#i)return;this.loading=!1;let e=t.status===200?this.#r(t.data):null;e!==null?(this.value=e,this.failure=null,this.gone=!1):t.status===404?(this.gone=!0,this.failure=null):this.failure={status:t.status,why:Ct(t.status)},this.#s()}};var st="moxi-launcher-queue";function nt(){return location.pathname.replace(/\/+$/,"")==="/m/ui/modules"}var we=class extends A{constructor(){super(...arguments);this.open=!1;this.hasLimits=!1;this.openSeq=null;this.detail=null;this.#e=null;this.#r=null;this.#t=!1;this.#s=0;this.#o=0;this.#n=()=>{document.visibilityState==="visible"&&this.#e?.refresh()}}static{this.styles=re`
    :host { display: block; min-width: 0; font-size: 14px; color: var(--moxi-text); }
    * { box-sizing: border-box; }
    .layout { display: grid; gap: 16px; grid-template-columns: minmax(0, 1fr); min-width: 0; }
    .layout.with-limits { grid-template-columns: minmax(0, 1fr) minmax(16rem, 22rem); align-items: start; }
    .main, .limits, .group { min-width: 0; }
    .limits { padding: 10px 12px; border: 1px solid var(--moxi-border);
              border-radius: var(--moxi-radius-lg, 8px); background: var(--moxi-bg-raised); }
    .limits[hidden] { display: none; }
    .head { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between;
            gap: 8px 12px; padding-left: 8px; border-left: 3px solid var(--moxi-accent); }
    h2 { margin: 0; font-size: 15px; font-weight: 600; }
    h3 { margin: 14px 0 6px; font-size: 12px; font-weight: 600; letter-spacing: 0.03em;
         text-transform: uppercase; color: var(--moxi-text-dim); }
    .count, .dim { color: var(--moxi-text-dim); }
    .count { margin-left: 8px; font-weight: 400; font-size: 13px; }
    p { margin: 4px 0 0; overflow-wrap: anywhere; }
    a { color: var(--moxi-accent); text-decoration: none; overflow-wrap: anywhere; }
    a:hover { text-decoration: underline; }
    :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
    ul { display: grid; gap: 0; margin: 4px 0 0; padding: 0; list-style: none; min-width: 0; }
    li { display: grid; gap: 3px; min-width: 0; padding: 8px 2px; border-top: 1px solid var(--moxi-border); }
    .entry-top, .meta { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 10px; min-width: 0; }
    .entry-name, .name { font-weight: 600; min-width: 0; overflow-wrap: anywhere; }
    .kind { flex: 1 1 8em; min-width: 0; overflow-wrap: anywhere; color: var(--moxi-text-dim); }
    .state { flex: none; color: var(--moxi-text-dim); font-size: 13px; }
    .toggle { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 8px; width: 100%;
              padding: 0; border: 0; background: none; color: inherit; font: inherit;
              text-align: left; cursor: pointer; min-width: 0; }
    .toggle:hover .name { text-decoration: underline; }
    .badge { display: inline-block; padding: 0 6px; border-radius: var(--moxi-radius, 4px);
             font-size: 12px; line-height: 1.5; background: var(--moxi-bg-sunken);
             color: var(--moxi-text-dim); }
    .badge.first { color: var(--moxi-accent); font-weight: 600; }
    .badge.out { color: var(--moxi-text-dim); }
    li[data-state="failed"] .state, .problem { color: var(--moxi-error); }
    .warn { color: var(--moxi-warn, var(--moxi-text-dim)); }
    .small { font-size: 12px; }
    code { font-family: var(--moxi-font-mono); font-size: 12px; overflow-wrap: anywhere; }
    .folder { color: var(--moxi-text-dim); }
    .detail { margin-top: 6px; padding: 8px 10px; border: 1px solid var(--moxi-border);
              border-radius: var(--moxi-radius, 4px); background: var(--moxi-bg-sunken);
              display: grid; gap: 8px; min-width: 0; font-size: 13px; }
    .detail h4 { margin: 0 0 3px; font-size: 12px; font-weight: 600; color: var(--moxi-text-dim);
                 text-transform: uppercase; letter-spacing: 0.03em; }
    .kv { display: grid; gap: 2px; margin: 0; }
    .kv-row { display: flex; flex-wrap: wrap; gap: 2px 8px; min-width: 0; }
    .kv-k { color: var(--moxi-text-dim); flex: none; }
    .kv-v { min-width: 0; overflow-wrap: anywhere; }
    pre.brief { margin: 0; padding: 6px 8px; border-radius: var(--moxi-radius, 4px);
                background: var(--moxi-bg-raised); font-family: var(--moxi-font-mono);
                font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere;
                max-height: 18em; overflow-y: auto; }
    .sublist { display: grid; gap: 6px; margin: 0; padding: 0; list-style: none; min-width: 0; }
    .sublist li { padding: 4px 0 0; border-top: 1px solid var(--moxi-border); }
    .sublist li:first-child { padding-top: 0; border-top: 0; }
    @media (max-width: 720px) {
      .layout.with-limits { grid-template-columns: minmax(0, 1fr); }
    }
  `}static{this.properties={open:{type:Boolean,reflect:!0},hasLimits:{state:!0},openSeq:{state:!0},detail:{state:!0}}}#e;#r;#t;#s;#o;#n;connectedCallback(){if(super.connectedCallback(),j())return;let e=new se(()=>me("launcher","api/queue"),tt,()=>{this.requestUpdate(),this.#i()});this.#e=e,e.refresh().then(()=>{this.#e===e&&(this.#r=Ye("launcher","queue",i=>e.topic(i)))}),document.addEventListener("visibilitychange",this.#n)}disconnectedCallback(){super.disconnectedCallback(),this.#e?.close(),this.#e=null,this.#r?.(),this.#r=null,this.#s+=1,this.#t=!1,this.hasLimits=!1;let e=this.renderRoot.querySelector(".limits-host");e&&e.replaceChildren(),document.removeEventListener("visibilitychange",this.#n)}updated(e){if(super.updated(e),!j()){if(this.open&&!nt()&&!this.#t)this.#a();else if((!this.open||nt())&&this.#t){this.#s+=1,this.#t=!1,this.hasLimits=!1;let i=this.renderRoot.querySelector(".limits-host");i&&i.replaceChildren()}}}async#a(){let e=this.renderRoot.querySelector(".limits-host");if(e===null)return;this.#t=!0;let i=this.#s+=1;e.replaceChildren();let n=null;try{n=await Ke(e,"usage","limits")}catch{n=null}if(i!==this.#s||!this.isConnected){n?.remove();return}this.hasLimits=n!==null}#i(){if(this.openSeq===null)return;let i=(this.#e?.value?.state==="up"?this.#e.value.jobs:[]).find(n=>n.seq===this.openSeq);i!==void 0&&this.#d(i,{silent:!0})}#l(e){if(this.openSeq===e.seq){this.openSeq=null,this.detail=null,this.#o+=1;return}this.openSeq=e.seq,this.#d(e,{silent:!1})}async#d(e,{silent:i}){let n=this.#o+=1;(!i||this.detail?.seq!==e.seq)&&(this.detail={seq:e.seq,loading:!0,item:null,error:null});let r=`api/queue-job?job_id=${encodeURIComponent(e.job_id)}&seq=${encodeURIComponent(String(e.seq))}`,o=await me("launcher",r);if(n!==this.#o||!this.isConnected||this.openSeq!==e.seq)return;let p=o.status===200?Ge(o.data):null;p===null?this.detail={seq:e.seq,loading:!1,item:null,error:`Could not read job details (${o.status||"no answer"}).`}:p.state==="error"?this.detail={seq:e.seq,loading:!1,item:null,error:p.detail??"Reading the queued job failed."}:p.refused!==null?this.detail={seq:e.seq,loading:!1,item:null,error:p.refused.problem}:this.detail={seq:e.seq,loading:!1,item:p.item,error:null}}#p(e,i){e.button!==0||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey||(e.preventDefault(),i.route.startsWith("#")?(ge(i.module,""),location.hash=i.route):ge(i.module,i.route))}render(){if(j())return d;let e=this.#e,i=e?.value??null,n=i?.state==="up"?Xe(i.jobs):{running:[],waiting:[],ended:[]},r=n.running.length+n.waiting.length,o=i?.state==="up"?i.entries:[],p=i?.state==="up"?i.walked:0,a=d;e===null||e.loading&&i===null?a=l`<p class="dim">Reading the queue…</p>`:e.failure!==null?a=l`<p class="problem">The queue could not be read: ${e.failure.why}.</p>`:i?.state==="error"&&(a=l`<p class="problem">The queue could not be read: ${i.detail}</p>`);let h=i?.state==="up";return l`<div class="layout ${this.hasLimits?"with-limits":""}">
      <div class="main">
        <div class="head">
          <h2>Queue <span class="count">${r} waiting or running</span></h2>
        </div>
        ${a}
        ${h?l`
          ${this.#c(o,i.presets_error)}
          ${this.#f(n.running)}
          ${this.#g(n.waiting,p)}
          ${this.#$(n.ended)}
        `:d}
      </div>
      <aside class="limits" data-part="limits" ?hidden=${!this.hasLimits}>
        <div class="limits-host"></div>
      </aside>
    </div>`}#c(e,i){return l`<section class="group" data-section="entries">
      <h3>Rotation</h3>
      ${i?l`<p class="problem" data-line="presets-error">presets.toml can't be read: ${i}</p>`:d}
      ${e.length===0?l`<p class="dim small" data-line="no-entries">No rotation entries configured.</p>`:l`<ul class="entries">${D(e,n=>n.name,n=>this.#h(n))}</ul>`}
    </section>`}#h(e){return l`<li data-entry=${e.name} data-harness=${e.harness}
        data-in-rotation=${String(e.in_rotation)}>
      <div class="entry-top">
        <span class="entry-name">${e.name}</span>
        <span class="dim">${e.harness}</span>
        <span class="badge ${e.in_rotation?"":"out"}" data-field="rotation">${e.in_rotation?"in rotation":"out of rotation"}</span>
        <span class="dim" data-field="running">running ${e.running} of ${e.max_running}</span>
        <span class="dim small" data-field="wall-clock">wall clock ${_e(e.wall_clock_s)}</span>
      </div>
      <p class="dim small" data-field="room">${je(e)}</p>
      ${e.refused.map(i=>l`<p class="problem small" data-field="refused">refused: ${i}</p>`)}
      ${e.warnings.map(i=>l`<p class="warn small" data-field="warning">warning: ${i}</p>`)}
      ${e.wrap_marks_note?l`<p class="warn small" data-field="wrap-marks">${e.wrap_marks_note}</p>`:d}
    </li>`}#f(e){let i=ee("sessions");return l`<section class="group" data-section="running">
      <h3>Running</h3>
      ${e.length===0?l`<p class="dim small" data-line="no-running">No running jobs.</p>`:l`<ul>${D(e,n=>n.seq,n=>this.#m(n,i))}</ul>`}
    </section>`}#m(e,i){let n=this.openSeq===e.seq,r=$e({request_id:e.request_id,session_id:e.session_id,harness:e.run_harness??e.harness},i),o=te(e),p=H(e.since??e.updated_at),a=H(e.ends_by);return l`<li data-job=${e.job_id} data-seq=${String(e.seq)}
        data-harness=${e.harness} data-state=${e.state}>
      <button type="button" class="toggle" aria-expanded=${String(n)}
          @click=${()=>this.#l(e)}>
        <span class="name">${e.job_id}</span>
        <span class="kind">${o}</span>
        <span class="state">${e.ended_by_hand?"ending":e.state}</span>
      </button>
      <div class="meta small dim" data-field="meta">
        ${e.entry?l`<span>on ${e.entry}</span>`:d}
        ${e.model?l`<span>model ${e.model}</span>`:d}
        ${p?l`<span>since ${p}</span>`:d}
        ${a?l`<span data-field="ends-by">ends by ${a}${e.bound_s?` (${_e(e.bound_s)})`:""}</span>`:d}
        ${e.ended_by_hand?l`<span class="warn">ended by hand; session still runs</span>`:d}
        ${r?l`<a data-link="session" href=${ye(r)}
            @click=${h=>this.#p(h,r)}>${r.label}</a>`:d}
      </div>
      <code class="folder">${e.cwd}</code>
      ${n?this.#u(e,i):d}
    </li>`}#g(e,i){let n=ee("sessions");return l`<section class="group" data-section="waiting">
      <h3>Waiting</h3>
      ${e.length===0?l`<p class="dim small" data-line="no-waiting">No waiting jobs.</p>`:l`<ul>${D(e,r=>r.seq,r=>this.#_(r,i,n))}</ul>`}
    </section>`}#_(e,i,n){let r=this.openSeq===e.seq,o=te(e);return l`<li data-job=${e.job_id} data-seq=${String(e.seq)}
        data-harness=${e.harness} data-state=${e.state}>
      <button type="button" class="toggle" aria-expanded=${String(r)}
          @click=${()=>this.#l(e)}>
        <span class="name">${e.job_id}</span>
        <span class="kind">${o}</span>
        <span class="state">${e.state}</span>
      </button>
      <div class="meta small dim" data-field="meta">
        ${e.moved_first?l`<span class="badge first" data-badge="first">first</span>`:d}
        <span data-field="position">${et(e,i)}</span>
        <span>work ${e.work}</span>
      </div>
      ${e.reason?l`<p class="dim small" data-field="reason">${e.reason}</p>`:d}
      <code class="folder">${e.cwd}</code>
      ${r?this.#u(e,n):d}
    </li>`}#$(e){let i=ee("sessions");return l`<section class="group" data-section="ended">
      <h3>Last ended</h3>
      ${e.length===0?l`<p class="dim small" data-line="no-ended">No ended jobs.</p>`:l`<ul>${D(e,n=>n.seq,n=>this.#y(n,i))}</ul>`}
    </section>`}#y(e,i){let n=this.openSeq===e.seq,r=te(e),o=H(e.ended_at);return l`<li data-job=${e.job_id} data-seq=${String(e.seq)}
        data-harness=${e.harness} data-state=${e.state}>
      <button type="button" class="toggle" aria-expanded=${String(n)}
          @click=${()=>this.#l(e)}>
        <span class="name">${e.job_id}</span>
        <span class="kind">${r}</span>
        <span class="state">${e.state}</span>
      </button>
      <div class="meta small dim" data-field="meta">
        <span>work ${e.work}</span>
        ${e.entry?l`<span>on ${e.entry}</span>`:d}
        ${o?l`<span>ended ${o}</span>`:d}
      </div>
      ${e.reason?l`<p class="${e.state==="failed"?"problem":"dim"} small" data-field="reason">${e.reason}</p>`:d}
      ${n?this.#u(e,i):d}
    </li>`}#u(e,i){let n=this.detail;if(n===null||n.seq!==e.seq||n.loading)return l`<div class="detail" data-detail=${e.job_id}><p class="dim">Reading job details…</p></div>`;if(n.error!==null)return l`<div class="detail" data-detail=${e.job_id}><p class="problem">${n.error}</p></div>`;let r=n.item;return r===null?l`<div class="detail" data-detail=${e.job_id}><p class="dim">Job details unavailable.</p></div>`:l`<div class="detail" data-detail=${r.job_id}>
      <div data-detail-part="settings">
        <h4>Settings</h4>
        <div class="kv">
          <div class="kv-row"><span class="kv-k">work</span><span class="kv-v">${r.work}</span></div>
          <div class="kv-row"><span class="kv-k">harness</span><span class="kv-v">${r.harnesses?r.harnesses.join(", "):r.harness}</span></div>
          <div class="kv-row"><span class="kv-k">chain</span><span class="kv-v">${r.chain}</span></div>
          <div class="kv-row"><span class="kv-k">notify</span><span class="kv-v">${r.notify??"none"}</span></div>
          <div class="kv-row"><span class="kv-k">folder</span><span class="kv-v"><code>${r.cwd}</code></span></div>
          <div class="kv-row"><span class="kv-k">added</span><span class="kv-v">${H(r.created_at)} by ${r.actor}</span></div>
          <div class="kv-row"><span class="kv-k">wall clock</span><span class="kv-v">${r.wall_clock_note}</span></div>
          ${r.argv?l`<div class="kv-row"><span class="kv-k">argv</span><span class="kv-v"><code>${r.argv.join(" ")}</code></span></div>`:d}
          ${r.settings.map(o=>l`<div class="kv-row"><span class="kv-k">${o.name}</span><span class="kv-v">${o.value}</span></div>`)}
        </div>
      </div>
      ${r.prompt!==null?l`<div data-detail-part="brief">
        <h4>Brief</h4>
        <pre class="brief">${r.prompt||"(empty)"}</pre>
      </div>`:d}
      <div data-detail-part="runs">
        <h4>Runs &amp; hand-offs</h4>
        ${r.runs.length===0?l`<p class="dim small">No runs yet.</p>`:l`<ul class="sublist">${r.runs.map(o=>this.#w(o,i))}</ul>`}
      </div>
      <div data-detail-part="events">
        <h4>Events</h4>
        ${r.events.length===0?l`<p class="dim small">No events recorded.</p>`:l`<ul class="sublist">${r.events.map(o=>l`<li data-event=${o.kind}><code>${o.line}</code></li>`)}</ul>`}
      </div>
    </div>`}#w(e,i){let n=$e({request_id:e.request_id,session_id:e.session_id,harness:e.harness},i);return l`<li data-run=${e.n!==null?String(e.n):""}>
      <div class="meta small">
        <strong>run ${e.n??"?"}</strong>
        ${e.entry?l`<span>on ${e.entry}</span>`:d}
        ${e.harness?l`<span>${e.harness}</span>`:d}
        ${e.model?l`<span>model ${e.model}</span>`:d}
        ${e.outcome?l`<span>${e.outcome}${e.end_reason?` (${e.end_reason})`:""}</span>`:d}
        ${e.exit_status?l`<span>${e.exit_status}</span>`:d}
        ${n?l`<a href=${ye(n)} @click=${r=>this.#p(r,n)}>${n.label}</a>`:d}
      </div>
      ${e.bound_words?l`<p class="dim small">${e.bound_words}</p>`:d}
      ${e.run_log?l`<p class="dim small">run log: <code>${e.run_log}</code></p>`:d}
      ${e.handoff_path?l`<p class="dim small" data-field="handoff">hand-off <code>${e.handoff_path}</code>: ${e.handoff_first_line??e.handoff_note??"none written"}</p>`:d}
    </li>`}};customElements.get(st)||customElements.define(st,we);export{we as LauncherQueue};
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
  (**
   * @license
   * Copyright 2020 Google LLC
   * SPDX-License-Identifier: BSD-3-Clause
   *)
*/
