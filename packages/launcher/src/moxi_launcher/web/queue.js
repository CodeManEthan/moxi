var z=globalThis,I=z.ShadowRoot&&(z.ShadyCSS===void 0||z.ShadyCSS.nativeShadow)&&"adoptedStyleSheets"in Document.prototype&&"replace"in CSSStyleSheet.prototype,oe=Symbol(),Ae=new WeakMap,N=class{constructor(s,e,i){if(this._$cssResult$=!0,i!==oe)throw Error("CSSResult is not constructable. Use `unsafeCSS` or `css` instead.");this.cssText=s,this.t=e}get styleSheet(){let s=this.o,e=this.t;if(I&&s===void 0){let i=e!==void 0&&e.length===1;i&&(s=Ae.get(e)),s===void 0&&((this.o=s=new CSSStyleSheet).replaceSync(this.cssText),i&&Ae.set(e,s))}return s}toString(){return this.cssText}},ke=t=>new N(typeof t=="string"?t:t+"",void 0,oe),ae=(t,...s)=>{let e=t.length===1?t[0]:s.reduce((i,n,r)=>i+(o=>{if(o._$cssResult$===!0)return o.cssText;if(typeof o=="number")return o;throw Error("Value passed to 'css' function must be a 'css' function result: "+o+". Use 'unsafeCSS' to pass non-literal values, but take care to ensure page security.")})(n)+t[r+1],t[0]);return new N(e,t,oe)},Se=(t,s)=>{if(I)t.adoptedStyleSheets=s.map(e=>e instanceof CSSStyleSheet?e:e.styleSheet);else for(let e of s){let i=document.createElement("style"),n=z.litNonce;n!==void 0&&i.setAttribute("nonce",n),i.textContent=e.cssText,t.appendChild(i)}},le=I?t=>t:t=>t instanceof CSSStyleSheet?(s=>{let e="";for(let i of s.cssRules)e+=i.cssText;return ke(e)})(t):t;var{is:ut,defineProperty:dt,getOwnPropertyDescriptor:ct,getOwnPropertyNames:pt,getOwnPropertySymbols:ht,getPrototypeOf:ft}=Object,W=globalThis,Ee=W.trustedTypes,mt=Ee?Ee.emptyScript:"",gt=W.reactiveElementPolyfillSupport,U=(t,s)=>t,ue={toAttribute(t,s){switch(s){case Boolean:t=t?mt:null;break;case Object:case Array:t=t==null?t:JSON.stringify(t)}return t},fromAttribute(t,s){let e=t;switch(s){case Boolean:e=t!==null;break;case Number:e=t===null?null:Number(t);break;case Object:case Array:try{e=JSON.parse(t)}catch{e=null}}return e}},Re=(t,s)=>!ut(t,s),qe={attribute:!0,type:String,converter:ue,reflect:!1,useDefault:!1,hasChanged:Re};Symbol.metadata??=Symbol("metadata"),W.litPropertyMetadata??=new WeakMap;var w=class extends HTMLElement{static addInitializer(s){this._$Ei(),(this.l??=[]).push(s)}static get observedAttributes(){return this.finalize(),this._$Eh&&[...this._$Eh.keys()]}static createProperty(s,e=qe){if(e.state&&(e.attribute=!1),this._$Ei(),this.prototype.hasOwnProperty(s)&&((e=Object.create(e)).wrapped=!0),this.elementProperties.set(s,e),!e.noAccessor){let i=Symbol(),n=this.getPropertyDescriptor(s,i,e);n!==void 0&&dt(this.prototype,s,n)}}static getPropertyDescriptor(s,e,i){let{get:n,set:r}=ct(this.prototype,s)??{get(){return this[e]},set(o){this[e]=o}};return{get:n,set(o){let d=n?.call(this);r?.call(this,o),this.requestUpdate(s,d,i)},configurable:!0,enumerable:!0}}static getPropertyOptions(s){return this.elementProperties.get(s)??qe}static _$Ei(){if(this.hasOwnProperty(U("elementProperties")))return;let s=ft(this);s.finalize(),s.l!==void 0&&(this.l=[...s.l]),this.elementProperties=new Map(s.elementProperties)}static finalize(){if(this.hasOwnProperty(U("finalized")))return;if(this.finalized=!0,this._$Ei(),this.hasOwnProperty(U("properties"))){let e=this.properties,i=[...pt(e),...ht(e)];for(let n of i)this.createProperty(n,e[n])}let s=this[Symbol.metadata];if(s!==null){let e=litPropertyMetadata.get(s);if(e!==void 0)for(let[i,n]of e)this.elementProperties.set(i,n)}this._$Eh=new Map;for(let[e,i]of this.elementProperties){let n=this._$Eu(e,i);n!==void 0&&this._$Eh.set(n,e)}this.elementStyles=this.finalizeStyles(this.styles)}static finalizeStyles(s){let e=[];if(Array.isArray(s)){let i=new Set(s.flat(1/0).reverse());for(let n of i)e.unshift(le(n))}else s!==void 0&&e.push(le(s));return e}static _$Eu(s,e){let i=e.attribute;return i===!1?void 0:typeof i=="string"?i:typeof s=="string"?s.toLowerCase():void 0}constructor(){super(),this._$Ep=void 0,this.isUpdatePending=!1,this.hasUpdated=!1,this._$Em=null,this._$Ev()}_$Ev(){this._$ES=new Promise(s=>this.enableUpdating=s),this._$AL=new Map,this._$E_(),this.requestUpdate(),this.constructor.l?.forEach(s=>s(this))}addController(s){(this._$EO??=new Set).add(s),this.renderRoot!==void 0&&this.isConnected&&s.hostConnected?.()}removeController(s){this._$EO?.delete(s)}_$E_(){let s=new Map,e=this.constructor.elementProperties;for(let i of e.keys())this.hasOwnProperty(i)&&(s.set(i,this[i]),delete this[i]);s.size>0&&(this._$Ep=s)}createRenderRoot(){let s=this.shadowRoot??this.attachShadow(this.constructor.shadowRootOptions);return Se(s,this.constructor.elementStyles),s}connectedCallback(){this.renderRoot??=this.createRenderRoot(),this.enableUpdating(!0),this._$EO?.forEach(s=>s.hostConnected?.())}enableUpdating(s){}disconnectedCallback(){this._$EO?.forEach(s=>s.hostDisconnected?.())}attributeChangedCallback(s,e,i){this._$AK(s,i)}_$ET(s,e){let i=this.constructor.elementProperties.get(s),n=this.constructor._$Eu(s,i);if(n!==void 0&&i.reflect===!0){let r=(i.converter?.toAttribute!==void 0?i.converter:ue).toAttribute(e,i.type);this._$Em=s,r==null?this.removeAttribute(n):this.setAttribute(n,r),this._$Em=null}}_$AK(s,e){let i=this.constructor,n=i._$Eh.get(s);if(n!==void 0&&this._$Em!==n){let r=i.getPropertyOptions(n),o=typeof r.converter=="function"?{fromAttribute:r.converter}:r.converter?.fromAttribute!==void 0?r.converter:ue;this._$Em=n;let d=o.fromAttribute(e,r.type);this[n]=d??this._$Ej?.get(n)??d,this._$Em=null}}requestUpdate(s,e,i,n=!1,r){if(s!==void 0){let o=this.constructor;if(n===!1&&(r=this[s]),i??=o.getPropertyOptions(s),!((i.hasChanged??Re)(r,e)||i.useDefault&&i.reflect&&r===this._$Ej?.get(s)&&!this.hasAttribute(o._$Eu(s,i))))return;this.C(s,e,i)}this.isUpdatePending===!1&&(this._$ES=this._$EP())}C(s,e,{useDefault:i,reflect:n,wrapped:r},o){i&&!(this._$Ej??=new Map).has(s)&&(this._$Ej.set(s,o??e??this[s]),r!==!0||o!==void 0)||(this._$AL.has(s)||(this.hasUpdated||i||(e=void 0),this._$AL.set(s,e)),n===!0&&this._$Em!==s&&(this._$Eq??=new Set).add(s))}async _$EP(){this.isUpdatePending=!0;try{await this._$ES}catch(e){Promise.reject(e)}let s=this.scheduleUpdate();return s!=null&&await s,!this.isUpdatePending}scheduleUpdate(){return this.performUpdate()}performUpdate(){if(!this.isUpdatePending)return;if(!this.hasUpdated){if(this.renderRoot??=this.createRenderRoot(),this._$Ep){for(let[n,r]of this._$Ep)this[n]=r;this._$Ep=void 0}let i=this.constructor.elementProperties;if(i.size>0)for(let[n,r]of i){let{wrapped:o}=r,d=this[n];o!==!0||this._$AL.has(n)||d===void 0||this.C(n,void 0,r,d)}}let s=!1,e=this._$AL;try{s=this.shouldUpdate(e),s?(this.willUpdate(e),this._$EO?.forEach(i=>i.hostUpdate?.()),this.update(e)):this._$EM()}catch(i){throw s=!1,this._$EM(),i}s&&this._$AE(e)}willUpdate(s){}_$AE(s){this._$EO?.forEach(e=>e.hostUpdated?.()),this.hasUpdated||(this.hasUpdated=!0,this.firstUpdated(s)),this.updated(s)}_$EM(){this._$AL=new Map,this.isUpdatePending=!1}get updateComplete(){return this.getUpdateComplete()}getUpdateComplete(){return this._$ES}shouldUpdate(s){return!0}update(s){this._$Eq&&=this._$Eq.forEach(e=>this._$ET(e,this[e])),this._$EM()}updated(s){}firstUpdated(s){}};w.elementStyles=[],w.shadowRootOptions={mode:"open"},w[U("elementProperties")]=new Map,w[U("finalized")]=new Map,gt?.({ReactiveElement:w}),(W.reactiveElementVersions??=[]).push("2.1.2");var ce=globalThis,Ce=t=>t,F=ce.trustedTypes,Pe=F?F.createPolicy("lit-html",{createHTML:t=>t}):void 0,pe="$lit$",x=`lit$${Math.random().toFixed(9).slice(2)}$`,he="?"+x,_t=`<${he}>`,R=document,L=()=>R.createComment(""),J=t=>t===null||typeof t!="object"&&typeof t!="function",fe=Array.isArray,Le=t=>fe(t)||typeof t?.[Symbol.iterator]=="function",de=`[ 	
\f\r]`,M=/<(?:(!--|\/[^a-zA-Z])|(\/?[a-zA-Z][^>\s]*)|(\/?$))/g,Qe=/-->/g,Te=/>/g,E=RegExp(`>|${de}(?:([^\\s"'>=/]+)(${de}*=${de}*(?:[^ 	
\f\r"'\`<>=]|("|')|))|$)`,"g"),Ne=/'/g,Ue=/"/g,Je=/^(?:script|style|textarea|title)$/i,me=t=>(s,...e)=>({_$litType$:t,strings:s,values:e}),l=me(1),Ot=me(2),Dt=me(3),v=Symbol.for("lit-noChange"),c=Symbol.for("lit-nothing"),Me=new WeakMap,q=R.createTreeWalker(R,129);function Oe(t,s){if(!fe(t)||!t.hasOwnProperty("raw"))throw Error("invalid template strings array");return Pe!==void 0?Pe.createHTML(s):s}var De=(t,s)=>{let e=t.length-1,i=[],n,r=s===2?"<svg>":s===3?"<math>":"",o=M;for(let d=0;d<e;d++){let a=t[d],h,g,p=-1,m=0;for(;m<a.length&&(o.lastIndex=m,g=o.exec(a),g!==null);)m=o.lastIndex,o===M?g[1]==="!--"?o=Qe:g[1]!==void 0?o=Te:g[2]!==void 0?(Je.test(g[2])&&(n=RegExp("</"+g[2],"g")),o=E):g[3]!==void 0&&(o=E):o===E?g[0]===">"?(o=n??M,p=-1):g[1]===void 0?p=-2:(p=o.lastIndex-g[2].length,h=g[1],o=g[3]===void 0?E:g[3]==='"'?Ue:Ne):o===Ue||o===Ne?o=E:o===Qe||o===Te?o=M:(o=E,n=void 0);let f=o===E&&t[d+1].startsWith("/>")?" ":"";r+=o===M?a+_t:p>=0?(i.push(h),a.slice(0,p)+pe+a.slice(p)+x+f):a+x+(p===-2?d:f)}return[Oe(t,r+(t[e]||"<?>")+(s===2?"</svg>":s===3?"</math>":"")),i]},O=class t{constructor({strings:s,_$litType$:e},i){let n;this.parts=[];let r=0,o=0,d=s.length-1,a=this.parts,[h,g]=De(s,e);if(this.el=t.createElement(h,i),q.currentNode=this.el.content,e===2||e===3){let p=this.el.content.firstChild;p.replaceWith(...p.childNodes)}for(;(n=q.nextNode())!==null&&a.length<d;){if(n.nodeType===1){if(n.hasAttributes())for(let p of n.getAttributeNames())if(p.endsWith(pe)){let m=g[o++],f=n.getAttribute(p).split(x),_=/([.?@])?(.*)/.exec(m);a.push({type:1,index:r,name:_[2],strings:f,ctor:_[1]==="."?Y:_[1]==="?"?G:_[1]==="@"?Z:P}),n.removeAttribute(p)}else p.startsWith(x)&&(a.push({type:6,index:r}),n.removeAttribute(p));if(Je.test(n.tagName)){let p=n.textContent.split(x),m=p.length-1;if(m>0){n.textContent=F?F.emptyScript:"";for(let f=0;f<m;f++)n.append(p[f],L()),q.nextNode(),a.push({type:2,index:++r});n.append(p[m],L())}}}else if(n.nodeType===8)if(n.data===he)a.push({type:2,index:r});else{let p=-1;for(;(p=n.data.indexOf(x,p+1))!==-1;)a.push({type:7,index:r}),p+=x.length-1}r++}}static createElement(s,e){let i=R.createElement("template");return i.innerHTML=s,i}};function C(t,s,e=t,i){if(s===v)return s;let n=i!==void 0?e._$Co?.[i]:e._$Cl,r=J(s)?void 0:s._$litDirective$;return n?.constructor!==r&&(n?._$AO?.(!1),r===void 0?n=void 0:(n=new r(t),n._$AT(t,e,i)),i!==void 0?(e._$Co??=[])[i]=n:e._$Cl=n),n!==void 0&&(s=C(t,n._$AS(t,s.values),n,i)),s}var K=class{constructor(s,e){this._$AV=[],this._$AN=void 0,this._$AD=s,this._$AM=e}get parentNode(){return this._$AM.parentNode}get _$AU(){return this._$AM._$AU}u(s){let{el:{content:e},parts:i}=this._$AD,n=(s?.creationScope??R).importNode(e,!0);q.currentNode=n;let r=q.nextNode(),o=0,d=0,a=i[0];for(;a!==void 0;){if(o===a.index){let h;a.type===2?h=new Q(r,r.nextSibling,this,s):a.type===1?h=new a.ctor(r,a.name,a.strings,this,s):a.type===6&&(h=new X(r,this,s)),this._$AV.push(h),a=i[++d]}o!==a?.index&&(r=q.nextNode(),o++)}return q.currentNode=R,n}p(s){let e=0;for(let i of this._$AV)i!==void 0&&(i.strings!==void 0?(i._$AI(s,i,e),e+=i.strings.length-2):i._$AI(s[e])),e++}},Q=class t{get _$AU(){return this._$AM?._$AU??this._$Cv}constructor(s,e,i,n){this.type=2,this._$AH=c,this._$AN=void 0,this._$AA=s,this._$AB=e,this._$AM=i,this.options=n,this._$Cv=n?.isConnected??!0}get parentNode(){let s=this._$AA.parentNode,e=this._$AM;return e!==void 0&&s?.nodeType===11&&(s=e.parentNode),s}get startNode(){return this._$AA}get endNode(){return this._$AB}_$AI(s,e=this){s=C(this,s,e),J(s)?s===c||s==null||s===""?(this._$AH!==c&&this._$AR(),this._$AH=c):s!==this._$AH&&s!==v&&this._(s):s._$litType$!==void 0?this.$(s):s.nodeType!==void 0?this.T(s):Le(s)?this.k(s):this._(s)}O(s){return this._$AA.parentNode.insertBefore(s,this._$AB)}T(s){this._$AH!==s&&(this._$AR(),this._$AH=this.O(s))}_(s){this._$AH!==c&&J(this._$AH)?this._$AA.nextSibling.data=s:this.T(R.createTextNode(s)),this._$AH=s}$(s){let{values:e,_$litType$:i}=s,n=typeof i=="number"?this._$AC(s):(i.el===void 0&&(i.el=O.createElement(Oe(i.h,i.h[0]),this.options)),i);if(this._$AH?._$AD===n)this._$AH.p(e);else{let r=new K(n,this),o=r.u(this.options);r.p(e),this.T(o),this._$AH=r}}_$AC(s){let e=Me.get(s.strings);return e===void 0&&Me.set(s.strings,e=new O(s)),e}k(s){fe(this._$AH)||(this._$AH=[],this._$AR());let e=this._$AH,i,n=0;for(let r of s)n===e.length?e.push(i=new t(this.O(L()),this.O(L()),this,this.options)):i=e[n],i._$AI(r),n++;n<e.length&&(this._$AR(i&&i._$AB.nextSibling,n),e.length=n)}_$AR(s=this._$AA.nextSibling,e){for(this._$AP?.(!1,!0,e);s!==this._$AB;){let i=Ce(s).nextSibling;Ce(s).remove(),s=i}}setConnected(s){this._$AM===void 0&&(this._$Cv=s,this._$AP?.(s))}},P=class{get tagName(){return this.element.tagName}get _$AU(){return this._$AM._$AU}constructor(s,e,i,n,r){this.type=1,this._$AH=c,this._$AN=void 0,this.element=s,this.name=e,this._$AM=n,this.options=r,i.length>2||i[0]!==""||i[1]!==""?(this._$AH=Array(i.length-1).fill(new String),this.strings=i):this._$AH=c}_$AI(s,e=this,i,n){let r=this.strings,o=!1;if(r===void 0)s=C(this,s,e,0),o=!J(s)||s!==this._$AH&&s!==v,o&&(this._$AH=s);else{let d=s,a,h;for(s=r[0],a=0;a<r.length-1;a++)h=C(this,d[i+a],e,a),h===v&&(h=this._$AH[a]),o||=!J(h)||h!==this._$AH[a],h===c?s=c:s!==c&&(s+=(h??"")+r[a+1]),this._$AH[a]=h}o&&!n&&this.j(s)}j(s){s===c?this.element.removeAttribute(this.name):this.element.setAttribute(this.name,s??"")}},Y=class extends P{constructor(){super(...arguments),this.type=3}j(s){this.element[this.name]=s===c?void 0:s}},G=class extends P{constructor(){super(...arguments),this.type=4}j(s){this.element.toggleAttribute(this.name,!!s&&s!==c)}},Z=class extends P{constructor(s,e,i,n,r){super(s,e,i,n,r),this.type=5}_$AI(s,e=this){if((s=C(this,s,e,0)??c)===v)return;let i=this._$AH,n=s===c&&i!==c||s.capture!==i.capture||s.once!==i.once||s.passive!==i.passive,r=s!==c&&(i===c||n);n&&this.element.removeEventListener(this.name,this,i),r&&this.element.addEventListener(this.name,this,s),this._$AH=s}handleEvent(s){typeof this._$AH=="function"?this._$AH.call(this.options?.host??this.element,s):this._$AH.handleEvent(s)}},X=class{constructor(s,e,i){this.element=s,this.type=6,this._$AN=void 0,this._$AM=e,this.options=i}get _$AU(){return this._$AM._$AU}_$AI(s){C(this,s)}},He={M:pe,P:x,A:he,C:1,L:De,R:K,D:Le,V:C,I:Q,H:P,N:G,U:Z,B:Y,F:X},$t=ce.litHtmlPolyfillSupport;$t?.(O,Q),(ce.litHtmlVersions??=[]).push("3.3.3");var Be=(t,s,e)=>{let i=e?.renderBefore??s,n=i._$litPart$;if(n===void 0){let r=e?.renderBefore??null;i._$litPart$=n=new Q(s.insertBefore(L(),r),r,void 0,e??{})}return n._$AI(t),n};var ge=globalThis,A=class extends w{constructor(){super(...arguments),this.renderOptions={host:this},this._$Do=void 0}createRenderRoot(){let s=super.createRenderRoot();return this.renderOptions.renderBefore??=s.firstChild,s}update(s){let e=this.render();this.hasUpdated||(this.renderOptions.isConnected=this.isConnected),super.update(s),this._$Do=Be(e,this.renderRoot,this.renderOptions)}connectedCallback(){super.connectedCallback(),this._$Do?.setConnected(!0)}disconnectedCallback(){super.disconnectedCallback(),this._$Do?.setConnected(!1)}render(){return v}};A._$litElement$=!0,A.finalized=!0,ge.litElementHydrateSupport?.({LitElement:A});var yt=ge.litElementPolyfillSupport;yt?.({LitElement:A});(ge.litElementVersions??=[]).push("4.2.2");var Ve={ATTRIBUTE:1,CHILD:2,PROPERTY:3,BOOLEAN_ATTRIBUTE:4,EVENT:5,ELEMENT:6},ze=t=>(...s)=>({_$litDirective$:t,values:s}),j=class{constructor(s){}get _$AU(){return this._$AM._$AU}_$AT(s,e,i){this._$Ct=s,this._$AM=e,this._$Ci=i}_$AS(s,e){return this.update(s,e)}update(s,e){return this.render(...e)}};var{I:bt}=He,Ie=t=>t;var We=()=>document.createComment(""),T=(t,s,e)=>{let i=t._$AA.parentNode,n=s===void 0?t._$AB:s._$AA;if(e===void 0){let r=i.insertBefore(We(),n),o=i.insertBefore(We(),n);e=new bt(r,o,t,t.options)}else{let r=e._$AB.nextSibling,o=e._$AM,d=o!==t;if(d){let a;e._$AQ?.(t),e._$AM=t,e._$AP!==void 0&&(a=t._$AU)!==o._$AU&&e._$AP(a)}if(r!==n||d){let a=e._$AA;for(;a!==r;){let h=Ie(a).nextSibling;Ie(i).insertBefore(a,n),a=h}}}return e},k=(t,s,e=t)=>(t._$AI(s,e),t),wt={},Fe=(t,s=wt)=>t._$AH=s,Ke=t=>t._$AH,ee=t=>{t._$AR(),t._$AA.remove()};var Ye=(t,s,e)=>{let i=new Map;for(let n=s;n<=e;n++)i.set(t[n],n);return i},D=ze(class extends j{constructor(t){if(super(t),t.type!==Ve.CHILD)throw Error("repeat() can only be used in text expressions")}dt(t,s,e){let i;e===void 0?e=s:s!==void 0&&(i=s);let n=[],r=[],o=0;for(let d of t)n[o]=i?i(d,o):o,r[o]=e(d,o),o++;return{values:r,keys:n}}render(t,s,e){return this.dt(t,s,e).values}update(t,[s,e,i]){let n=Ke(t),{values:r,keys:o}=this.dt(s,e,i);if(!Array.isArray(n))return this.ut=o,r;let d=this.ut??=[],a=[],h,g,p=0,m=n.length-1,f=0,_=r.length-1;for(;p<=m&&f<=_;)if(n[p]===null)p++;else if(n[m]===null)m--;else if(d[p]===o[f])a[f]=k(n[p],r[f]),p++,f++;else if(d[m]===o[_])a[_]=k(n[m],r[_]),m--,_--;else if(d[p]===o[_])a[_]=k(n[p],r[_]),T(t,a[_+1],n[p]),p++,_--;else if(d[m]===o[f])a[f]=k(n[m],r[f]),T(t,n[p],n[m]),m--,f++;else if(h===void 0&&(h=Ye(o,f,_),g=Ye(d,p,m)),h.has(d[p]))if(h.has(d[m])){let b=g.get(o[f]),re=b!==void 0?n[b]:null;if(re===null){let ve=T(t,n[p]);k(ve,r[f]),a[f]=ve}else a[f]=k(re,r[f]),T(t,n[p],re),n[b]=null;f++}else ee(n[m]),m--;else ee(n[p]),p++;for(;f<=_;){let b=T(t,a[_+1]);k(b,r[f]),a[f++]=b}for(;p<=m;){let b=n[p++];b!==null&&ee(b)}return this.ut=o,Fe(t,a),v}});import{api as H,gateway as te,installed as se,navigate as _e,place as Ge,readLater as cs,subscribe as Ze,times as B}from"/m/ui/client.js";var xt=new Set(["done","failed","removed"]),vt=new Set(["launching","running"]);function y(t){return typeof t=="object"&&t!==null&&!Array.isArray(t)}function u(t){return typeof t=="string"?t:null}function S(t){return Array.isArray(t)?t.filter(s=>typeof s=="string"):[]}function $(t){return typeof t=="number"&&Number.isInteger(t)?t:null}function At(t){return typeof t=="number"&&Number.isFinite(t)?t:null}function $e(t){return!y(t)||typeof t.code!="string"||typeof t.problem!="string"?null:{code:t.code,row:u(t.row),problem:t.problem,hint:u(t.hint)??""}}function kt(t){return y(t)?{has_room:t.has_room===!0,wrap:t.wrap===!0,reason:u(t.reason)??"",why:u(t.why)??"",window:u(t.window),used_percent:At(t.used_percent),room_at:u(t.room_at),room_expected:u(t.room_expected),at:u(t.at)}:null}function St(t){return!y(t)||typeof t.name!="string"||typeof t.harness!="string"?null:{name:t.name,harness:t.harness,in_rotation:t.in_rotation!==!1,preset:u(t.preset),max_running:$(t.max_running)??1,running:$(t.running)??0,wall_clock_s:$(t.wall_clock_s)??14400,target:u(t.target)??"headless",accepts:Array.isArray(t.accepts)?S(t.accepts):null,has_rule:t.has_rule===!0,pulled:t.pulled===!0,answer:kt(t.answer),refused:S(t.refused),warnings:S(t.warnings),wrap_marks_note:u(t.wrap_marks_note)}}function Et(t,s){return t==="running"||t==="waiting"||t==="ended"?t:vt.has(s)?"running":xt.has(s)?"ended":"waiting"}function qt(t,s){return!y(t)||typeof t.job_id!="string"||typeof t.state!="string"||typeof t.harness!="string"?null:{seq:$(t.seq)??s+1,job_id:t.job_id,group:Et(t.group,t.state),state:t.state,reason:u(t.reason),work:u(t.work)??"build",harness:t.harness,harnesses:Array.isArray(t.harnesses)?S(t.harnesses):null,summary:u(t.summary),cwd:u(t.cwd)??"",entry:u(t.entry),position:$(t.position),moved_first:t.moved_first===!0,model:u(t.model),run_harness:u(t.run_harness),since:u(t.since),ends_by:u(t.ends_by),bound_s:$(t.bound_s),bound_from:u(t.bound_from),request_id:u(t.request_id),session_id:u(t.session_id),ended_by_hand:t.ended_by_hand===!0,created_at:u(t.created_at)??"",updated_at:u(t.updated_at)??"",ended_at:u(t.ended_at)}}function Xe(t){if(!y(t))return null;let{state:s,detail:e}=t;if(e!=null&&typeof e!="string"||s!=="up"&&s!=="error")return null;if(s==="error")return{state:"error",detail:e??null,entries:[],presets_error:null,walked:0,jobs:[]};if(!Array.isArray(t.jobs))return null;let i=Array.isArray(t.entries)?t.entries.map(St).filter(r=>r!==null):[],n=t.jobs.map(qt).filter(r=>r!==null);return{state:"up",detail:null,entries:i,presets_error:u(t.presets_error),walked:$(t.walked)??0,jobs:n}}function Rt(t){return y(t)?{n:$(t.n),request_id:u(t.request_id),session_id:u(t.session_id),entry:u(t.entry),harness:u(t.harness),model:u(t.model),target:u(t.target),bound_s:$(t.bound_s),bound_from:u(t.bound_from),ends_by:u(t.ends_by),bound_words:u(t.bound_words),outcome:u(t.outcome),end_reason:u(t.end_reason),exit_status:u(t.exit_status),ended_by_hand:t.ended_by_hand===!0,run_log:u(t.run_log),handoff_path:u(t.handoff_path),handoff_first_line:u(t.handoff_first_line),handoff_note:u(t.handoff_note)}:null}function Ct(t){return!y(t)||typeof t.kind!="string"||typeof t.at!="string"?null:{id:$(t.id)??0,at:t.at,kind:t.kind,line:u(t.line)??"",detail:u(t.detail)??"{}"}}function je(t){if(!y(t))return null;let{state:s,detail:e}=t;if(e!=null&&typeof e!="string"||s!=="up"&&s!=="error")return null;if(s==="error")return{state:"error",detail:e??null,item:null,refused:null};let i=$e(t.refused),n=t.item;if(!y(n)||typeof n.job_id!="string"||typeof n.state!="string")return{state:"up",detail:null,item:null,refused:i};let r=Array.isArray(n.settings)?n.settings.filter(a=>y(a)&&typeof a.name=="string"&&typeof a.value=="string").map(a=>({name:a.name,value:a.value})):[],o=Array.isArray(n.runs)?n.runs.map(Rt).filter(a=>a!==null):[],d=Array.isArray(n.events)?n.events.map(Ct).filter(a=>a!==null):[];return{state:"up",detail:null,refused:i,item:{seq:$(n.seq)??0,job_id:n.job_id,state:n.state,reason:u(n.reason),work:u(n.work)??"build",harness:u(n.harness)??"any",harnesses:Array.isArray(n.harnesses)?S(n.harnesses):null,chain:u(n.chain)??n.job_id,notify:u(n.notify),cwd:u(n.cwd)??"",actor:u(n.actor)??"",entry:u(n.entry),created_at:u(n.created_at)??"",updated_at:u(n.updated_at)??"",ended_at:u(n.ended_at),position:$(n.position),walked:$(n.walked)??0,moved_first:n.moved_first===!0,first_rank:$(n.first_rank),wall_clock_note:u(n.wall_clock_note)??"",argv:Array.isArray(n.argv)?S(n.argv):null,settings:r,brief:u(n.brief),runs:o,events:d}}}function et(t){let s=[],e=[],i=[];for(let n of t)n.group==="running"?s.push(n):n.group==="ended"?i.push(n):e.push(n);return{running:s,waiting:e,ended:i}}function ye(t){return t>=3600&&t%3600===0?`${t/3600}h (${t} s)`:t>=60&&t%60===0?`${t/60}m (${t} s)`:`${t} s`}function tt(t,s){let e=V(t.ends_by,s),i=t.bound_s!==null?`${ye(t.bound_s)}${t.bound_from?` from ${t.bound_from}`:""}`:null;return e&&i?`ends by ${e} (${i})`:e?`ends by ${e}`:i?`wall clock ${i}`:""}function st(t){let s=t.answer;if(s===null)return"unread";let e=s.has_room?s.why&&s.why!=="room"?`room · ${s.why}`:"room":`no room: ${s.why||s.reason}`,i=s.room_expected??s.room_at;return i&&(e+=`, room expected ${i}`,t.pulled||(e+=" (early clear shows after a run by hand)")),e}function ne(t){return t.harness==="command"?`command${t.summary?` · ${t.summary}`:""}`:t.harnesses&&t.harnesses.length>0?t.harnesses.join(", "):t.harness||"any"}function nt(t,s){return t.position===null?"no position":s>0?`position ${t.position} of ${s}`:`position ${t.position}`}function V(t,s){return t?s.moment(t.trim()):""}function be(t,s){return s&&t.session_id&&t.harness&&t.harness!=="command"?{module:"sessions",route:[t.harness,t.session_id].map(encodeURIComponent).join("/"),label:"Open session"}:t.request_id?{module:"ui",route:`#launch-${encodeURIComponent(t.request_id)}`,label:"Open launch"}:null}function we(t){return t.route.startsWith("#")?`/m/${t.module}/${t.route}`:`/m/${t.module}/${t.route}`}function it(t){return y(t)?{refused:$e(t.refused),lines:S(t.lines)}:null}function rt(t){return!y(t)||typeof t.outcome!="string"?null:{refused:$e(t.refused),outcome:t.outcome,enabled:typeof t.enabled=="boolean"?t.enabled:null,lines:S(t.lines)}}var Pt=3,Qt=1e3;function ot(t){return Xe(t)}function Tt(t){return t===0?"no answer from the shell":t===200?"the launcher's page server sent an answer that can't be read":`the launcher's page server answered ${t}`}var Nt=t=>new Promise(s=>setTimeout(s,t)),ie=class{constructor(s,e,i,{topic:n,wait:r=Nt}={}){this.value=null;this.failure=null;this.gone=!1;this.loading=!0;this.#n=null;this.#a=!1;this.#i=!1;this.#e=s,this.#r=e,this.#t=n??e,this.#s=i,this.#o=r}#e;#r;#t;#s;#o;#n;#a;#i;close(){this.#i=!0}refresh(){return this.#n?(this.#a=!0,this.#n):(this.#n=(async()=>{try{do this.#a=!1,await this.#l();while(this.#a&&!this.#i)}finally{this.#n=null}})(),this.#n)}topic(s){if(this.#i)return;let e=this.#t(s);if(e===null||this.value===null||this.failure!==null||this.gone){this.refresh();return}this.value=e,this.#s()}async#l(){let s=await this.#e();for(let i=0;s.status===503&&i<Pt&&!this.#i;i+=1){if(await this.#o(Qt),this.#i)return;s=await this.#e()}if(this.#i)return;this.loading=!1;let e=s.status===200?this.#r(s.data):null;e!==null?(this.value=e,this.failure=null,this.gone=!1):s.status===404?(this.gone=!0,this.failure=null):this.failure={status:s.status,why:Tt(s.status)},this.#s()}};var at="moxi-launcher-queue";function lt(){return location.pathname.replace(/\/+$/,"")==="/m/ui/modules"}var xe=class extends A{constructor(){super(...arguments);this.open=!1;this.hasLimits=!1;this.openSeq=null;this.detail=null;this.tickBusy=!1;this.tickNote=null;this.tickError=!1;this.busySeq=null;this.actErrors=new Map;this.#e=null;this.#r=null;this.#t=!1;this.#s=0;this.#o=0;this.#n=()=>{document.visibilityState==="visible"&&this.#e?.refresh()}}static{this.styles=ae`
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
    .acts { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-top: 2px; min-width: 0; }
    button.act { padding: 2px 9px; border: 1px solid var(--moxi-border-strong, var(--moxi-border));
                 border-radius: var(--moxi-radius, 4px); background: var(--moxi-bg, transparent);
                 color: var(--moxi-text); font: inherit; font-size: 12px; line-height: 1.5;
                 cursor: pointer; }
    button.act:hover:not(:disabled) { background: var(--moxi-bg-hover, var(--moxi-bg-sunken)); }
    button.act:disabled { opacity: 0.6; cursor: progress; }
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
  `}static{this.properties={open:{type:Boolean,reflect:!0},hasLimits:{state:!0},openSeq:{state:!0},detail:{state:!0},tickBusy:{state:!0},tickNote:{state:!0},tickError:{state:!0},busySeq:{state:!0},actErrors:{state:!0}}}#e;#r;#t;#s;#o;#n;connectedCallback(){if(super.connectedCallback(),te())return;let e=new ie(()=>H("launcher","api/queue"),ot,()=>{this.requestUpdate(),this.#i()});this.#e=e,e.refresh().then(()=>{this.#e===e&&(this.#r=Ze("launcher","queue",i=>e.topic(i)))}),document.addEventListener("visibilitychange",this.#n)}disconnectedCallback(){super.disconnectedCallback(),this.#e?.close(),this.#e=null,this.#r?.(),this.#r=null,this.#s+=1,this.#t=!1,this.hasLimits=!1;let e=this.renderRoot.querySelector(".limits-host");e&&e.replaceChildren(),document.removeEventListener("visibilitychange",this.#n)}updated(e){if(super.updated(e),!te()){if(this.open&&!lt()&&!this.#t)this.#a();else if((!this.open||lt())&&this.#t){this.#s+=1,this.#t=!1,this.hasLimits=!1;let i=this.renderRoot.querySelector(".limits-host");i&&i.replaceChildren()}}}async#a(){let e=this.renderRoot.querySelector(".limits-host");if(e===null)return;this.#t=!0;let i=this.#s+=1;e.replaceChildren();let n=null;try{n=await Ge(e,"usage","limits")}catch{n=null}if(i!==this.#s||!this.isConnected){n?.remove();return}this.hasLimits=n!==null}#i(){if(this.openSeq===null)return;let i=(this.#e?.value?.state==="up"?this.#e.value.jobs:[]).find(n=>n.seq===this.openSeq);i!==void 0&&this.#c(i,{silent:!0})}#l(e){if(this.openSeq===e.seq){this.openSeq=null,this.detail=null,this.#o+=1;return}this.openSeq=e.seq,this.#c(e,{silent:!1})}async#c(e,{silent:i}){let n=this.#o+=1;(!i||this.detail?.seq!==e.seq)&&(this.detail={seq:e.seq,loading:!0,item:null,error:null});let r=`api/queue-job?job_id=${encodeURIComponent(e.job_id)}&seq=${encodeURIComponent(String(e.seq))}`,o=await H("launcher",r);if(n!==this.#o||!this.isConnected||this.openSeq!==e.seq)return;let d=o.status===200?je(o.data):null;d===null?this.detail={seq:e.seq,loading:!1,item:null,error:`Could not read job details (${o.status||"no answer"}).`}:d.state==="error"?this.detail={seq:e.seq,loading:!1,item:null,error:d.detail??"Reading the queued job failed."}:d.refused!==null?this.detail={seq:e.seq,loading:!1,item:null,error:d.refused.problem}:this.detail={seq:e.seq,loading:!1,item:d.item,error:null}}#p(e,i){e.button!==0||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey||(e.preventDefault(),i.route.startsWith("#")?(_e(i.module,""),location.hash=i.route):_e(i.module,i.route))}async#h(){if(this.tickBusy)return;this.tickBusy=!0,this.tickNote=null,this.tickError=!1;let e=await H("launcher","api/queue-tick",{});if(!this.isConnected)return;this.tickBusy=!1;let i=e.status===200?rt(e.data):null;i===null?(this.tickError=!0,this.tickNote=`Tick failed (${e.status||"no answer"}).`):i.refused!==null?(this.tickError=!0,this.tickNote=i.refused.problem):(this.tickError=!1,this.tickNote=i.lines.join(" · ")||"ticked",this.#e?.refresh())}async#u(e,i){if(this.busySeq===e.seq)return;this.busySeq=e.seq;let n=new Map(this.actErrors);n.delete(e.seq),this.actErrors=n;let r=await H("launcher",`api/queue-${i}`,{job_id:e.job_id});if(!this.isConnected)return;this.busySeq=null;let o=r.status===200?it(r.data):null;if(o===null){this.actErrors=new Map(this.actErrors).set(e.seq,`Could not ${i} ${e.job_id} (${r.status||"no answer"}).`);return}if(o.refused!==null){this.actErrors=new Map(this.actErrors).set(e.seq,o.refused.problem);return}this.#e?.refresh()}render(){if(te())return c;let e=this.#e,i=e?.value??null,n=i?.state==="up"?et(i.jobs):{running:[],waiting:[],ended:[]},r=n.running.length+n.waiting.length,o=i?.state==="up"?i.entries:[],d=i?.state==="up"?i.walked:0,a=c;e===null||e.loading&&i===null?a=l`<p class="dim">Reading the queue…</p>`:e.failure!==null?a=l`<p class="problem">The queue could not be read: ${e.failure.why}.</p>`:i?.state==="error"&&(a=l`<p class="problem">The queue could not be read: ${i.detail}</p>`);let h=i?.state==="up";return l`<div class="layout ${this.hasLimits?"with-limits":""}">
      <div class="main">
        <div class="head">
          <h2>Queue <span class="count">${r} waiting or running</span></h2>
          <button type="button" class="act" data-act="tick" ?disabled=${this.tickBusy}
              @click=${()=>{this.#h()}}>${this.tickBusy?"Ticking…":"Tick now"}</button>
        </div>
        ${this.tickNote?l`<p class="${this.tickError?"problem":"dim"} small" data-line="tick-result">${this.tickNote}</p>`:c}
        ${a}
        ${h?l`
          ${this.#f(o,i.presets_error)}
          ${this.#g(n.running)}
          ${this.#$(n.waiting,d)}
          ${this.#b(n.ended)}
        `:c}
      </div>
      <aside class="limits" data-part="limits" ?hidden=${!this.hasLimits}>
        <div class="limits-host"></div>
      </aside>
    </div>`}#f(e,i){return l`<section class="group" data-section="entries">
      <h3>Rotation</h3>
      ${i?l`<p class="problem" data-line="presets-error">presets.toml can't be read: ${i}</p>`:c}
      ${e.length===0?l`<p class="dim small" data-line="no-entries">No rotation entries configured.</p>`:l`<ul class="entries">${D(e,n=>n.name,n=>this.#m(n))}</ul>`}
    </section>`}#m(e){return l`<li data-entry=${e.name} data-harness=${e.harness}
        data-in-rotation=${String(e.in_rotation)}>
      <div class="entry-top">
        <span class="entry-name">${e.name}</span>
        <span class="dim">${e.harness}</span>
        <span class="badge ${e.in_rotation?"":"out"}" data-field="rotation">${e.in_rotation?"in rotation":"out of rotation"}</span>
        <span class="dim" data-field="running">running ${e.running} of ${e.max_running}</span>
        <span class="dim small" data-field="wall-clock">wall clock ${ye(e.wall_clock_s)}</span>
      </div>
      <p class="dim small" data-field="room">${st(e)}</p>
      ${e.refused.map(i=>l`<p class="problem small" data-field="refused">refused: ${i}</p>`)}
      ${e.warnings.map(i=>l`<p class="warn small" data-field="warning">warning: ${i}</p>`)}
      ${e.wrap_marks_note?l`<p class="warn small" data-field="wrap-marks">${e.wrap_marks_note}</p>`:c}
    </li>`}#g(e){let i=se("sessions");return l`<section class="group" data-section="running">
      <h3>Running</h3>
      ${e.length===0?l`<p class="dim small" data-line="no-running">No running jobs.</p>`:l`<ul>${D(e,n=>n.seq,n=>this.#_(n,i))}</ul>`}
    </section>`}#_(e,i){let n=this.openSeq===e.seq,r=be({request_id:e.request_id,session_id:e.session_id,harness:e.run_harness??e.harness},i),o=e.harness!=="command"&&e.run_harness?e.run_harness:ne(e),d=V(e.since??e.updated_at,B),a=tt(e,B);return l`<li data-job=${e.job_id} data-seq=${String(e.seq)}
        data-harness=${e.harness} data-state=${e.state}>
      <button type="button" class="toggle" aria-expanded=${String(n)}
          @click=${()=>this.#l(e)}>
        <span class="name">${e.job_id}</span>
        <span class="kind">${o}</span>
        <span class="state">${e.ended_by_hand?"ending":e.state}</span>
      </button>
      <div class="meta small dim" data-field="meta">
        ${e.entry?l`<span>on ${e.entry}</span>`:c}
        ${e.model?l`<span>model ${e.model}</span>`:c}
        ${d?l`<span>since ${d}</span>`:c}
        ${a?l`<span data-field="ends-by">${a}</span>`:c}
        ${e.ended_by_hand?l`<span class="warn">ended by hand; session still runs</span>`:c}
        ${r?l`<a data-link="session" href=${we(r)}
            @click=${h=>this.#p(h,r)}>${r.label}</a>`:c}
      </div>
      <code class="folder">${e.cwd}</code>
      ${n?this.#d(e,i):c}
    </li>`}#$(e,i){let n=se("sessions");return l`<section class="group" data-section="waiting">
      <h3>Waiting</h3>
      ${e.length===0?l`<p class="dim small" data-line="no-waiting">No waiting jobs.</p>`:l`<ul>${D(e,r=>r.seq,r=>this.#y(r,i,n))}</ul>`}
    </section>`}#y(e,i,n){let r=this.openSeq===e.seq,o=ne(e),d=this.busySeq===e.seq,a=this.actErrors.get(e.seq)??null,h=e.state==="held";return l`<li data-job=${e.job_id} data-seq=${String(e.seq)}
        data-harness=${e.harness} data-state=${e.state}>
      <button type="button" class="toggle" aria-expanded=${String(r)}
          @click=${()=>this.#l(e)}>
        <span class="name">${e.job_id}</span>
        <span class="kind">${o}</span>
        <span class="state">${e.state}</span>
      </button>
      <div class="meta small dim" data-field="meta">
        ${e.moved_first?l`<span class="badge first" data-badge="first">first</span>`:c}
        <span data-field="position">${nt(e,i)}</span>
        <span>work ${e.work}</span>
      </div>
      ${e.reason?l`<p class="dim small" data-field="reason">${e.reason}</p>`:c}
      <code class="folder">${e.cwd}</code>
      <div class="acts" data-field="acts">
        ${h?l`<button type="button" class="act" data-act="release" ?disabled=${d}
              @click=${()=>{this.#u(e,"release")}}>Release</button>`:l`<button type="button" class="act" data-act="hold" ?disabled=${d}
              @click=${()=>{this.#u(e,"hold")}}>Hold</button>`}
        <button type="button" class="act" data-act="remove" ?disabled=${d}
            @click=${()=>{this.#u(e,"remove")}}>Remove</button>
      </div>
      ${a?l`<p class="problem small" data-field="act-error">${a}</p>`:c}
      ${r?this.#d(e,n):c}
    </li>`}#b(e){let i=se("sessions");return l`<section class="group" data-section="ended">
      <h3>Last ended</h3>
      ${e.length===0?l`<p class="dim small" data-line="no-ended">No ended jobs.</p>`:l`<ul>${D(e,n=>n.seq,n=>this.#w(n,i))}</ul>`}
    </section>`}#w(e,i){let n=this.openSeq===e.seq,r=ne(e),o=V(e.ended_at,B);return l`<li data-job=${e.job_id} data-seq=${String(e.seq)}
        data-harness=${e.harness} data-state=${e.state}>
      <button type="button" class="toggle" aria-expanded=${String(n)}
          @click=${()=>this.#l(e)}>
        <span class="name">${e.job_id}</span>
        <span class="kind">${r}</span>
        <span class="state">${e.state}</span>
      </button>
      <div class="meta small dim" data-field="meta">
        <span>work ${e.work}</span>
        ${e.entry?l`<span>on ${e.entry}</span>`:c}
        ${o?l`<span>ended ${o}</span>`:c}
      </div>
      ${e.reason?l`<p class="${e.state==="failed"?"problem":"dim"} small" data-field="reason">${e.reason}</p>`:c}
      ${n?this.#d(e,i):c}
    </li>`}#d(e,i){let n=this.detail;if(n===null||n.seq!==e.seq||n.loading)return l`<div class="detail" data-detail=${e.job_id}><p class="dim">Reading job details…</p></div>`;if(n.error!==null)return l`<div class="detail" data-detail=${e.job_id}><p class="problem">${n.error}</p></div>`;let r=n.item;return r===null?l`<div class="detail" data-detail=${e.job_id}><p class="dim">Job details unavailable.</p></div>`:l`<div class="detail" data-detail=${r.job_id}>
      <div data-detail-part="settings">
        <h4>Settings</h4>
        <div class="kv">
          <div class="kv-row"><span class="kv-k">work</span><span class="kv-v">${r.work}</span></div>
          <div class="kv-row"><span class="kv-k">harness</span><span class="kv-v">${r.harnesses?r.harnesses.join(", "):r.harness}</span></div>
          <div class="kv-row"><span class="kv-k">chain</span><span class="kv-v">${r.chain}</span></div>
          <div class="kv-row"><span class="kv-k">notify</span><span class="kv-v">${r.notify??"none"}</span></div>
          <div class="kv-row"><span class="kv-k">folder</span><span class="kv-v"><code>${r.cwd}</code></span></div>
          <div class="kv-row"><span class="kv-k">added</span><span class="kv-v">${V(r.created_at,B)} by ${r.actor}</span></div>
          <div class="kv-row"><span class="kv-k">wall clock</span><span class="kv-v">${r.wall_clock_note}</span></div>
          ${r.argv?l`<div class="kv-row"><span class="kv-k">argv</span><span class="kv-v"><code>${r.argv.join(" ")}</code></span></div>`:c}
          ${r.settings.map(o=>l`<div class="kv-row"><span class="kv-k">${o.name}</span><span class="kv-v">${o.value}</span></div>`)}
        </div>
      </div>
      ${r.brief!==null?l`<div data-detail-part="brief">
        <h4>Brief</h4>
        <pre class="brief">${r.brief||"(empty)"}</pre>
      </div>`:c}
      <div data-detail-part="runs">
        <h4>Runs &amp; hand-offs</h4>
        ${r.runs.length===0?l`<p class="dim small">No runs yet.</p>`:l`<ul class="sublist">${r.runs.map(o=>this.#x(o,i))}</ul>`}
      </div>
      <div data-detail-part="events">
        <h4>Events</h4>
        ${r.events.length===0?l`<p class="dim small">No events recorded.</p>`:l`<ul class="sublist">${r.events.map(o=>l`<li data-event=${o.kind}><code>${o.line}</code></li>`)}</ul>`}
      </div>
    </div>`}#x(e,i){let n=be({request_id:e.request_id,session_id:e.session_id,harness:e.harness},i);return l`<li data-run=${e.n!==null?String(e.n):""}>
      <div class="meta small">
        <strong>run ${e.n??"?"}</strong>
        ${e.entry?l`<span>on ${e.entry}</span>`:c}
        ${e.harness?l`<span>${e.harness}</span>`:c}
        ${e.model?l`<span>model ${e.model}</span>`:c}
        ${e.outcome?l`<span>${e.outcome}${e.end_reason?` (${e.end_reason})`:""}</span>`:c}
        ${e.exit_status?l`<span>${e.exit_status}</span>`:c}
        ${n?l`<a href=${we(n)} @click=${r=>this.#p(r,n)}>${n.label}</a>`:c}
      </div>
      ${e.bound_words?l`<p class="dim small">${e.bound_words}</p>`:c}
      ${e.run_log?l`<p class="dim small">run log: <code>${e.run_log}</code></p>`:c}
      ${e.handoff_path?l`<p class="dim small" data-field="handoff">hand-off <code>${e.handoff_path}</code>: ${e.handoff_first_line??e.handoff_note??"none written"}</p>`:c}
    </li>`}};customElements.get(at)||customElements.define(at,xe);export{xe as LauncherQueue};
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
