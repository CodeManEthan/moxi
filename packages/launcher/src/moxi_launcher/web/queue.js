var z=globalThis,I=z.ShadowRoot&&(z.ShadyCSS===void 0||z.ShadyCSS.nativeShadow)&&"adoptedStyleSheets"in Document.prototype&&"replace"in CSSStyleSheet.prototype,oe=Symbol(),ke=new WeakMap,N=class{constructor(s,e,n){if(this._$cssResult$=!0,n!==oe)throw Error("CSSResult is not constructable. Use `unsafeCSS` or `css` instead.");this.cssText=s,this.t=e}get styleSheet(){let s=this.o,e=this.t;if(I&&s===void 0){let n=e!==void 0&&e.length===1;n&&(s=ke.get(e)),s===void 0&&((this.o=s=new CSSStyleSheet).replaceSync(this.cssText),n&&ke.set(e,s))}return s}toString(){return this.cssText}},Ae=t=>new N(typeof t=="string"?t:t+"",void 0,oe),ae=(t,...s)=>{let e=t.length===1?t[0]:s.reduce((n,i,r)=>n+(o=>{if(o._$cssResult$===!0)return o.cssText;if(typeof o=="number")return o;throw Error("Value passed to 'css' function must be a 'css' function result: "+o+". Use 'unsafeCSS' to pass non-literal values, but take care to ensure page security.")})(i)+t[r+1],t[0]);return new N(e,t,oe)},Se=(t,s)=>{if(I)t.adoptedStyleSheets=s.map(e=>e instanceof CSSStyleSheet?e:e.styleSheet);else for(let e of s){let n=document.createElement("style"),i=z.litNonce;i!==void 0&&n.setAttribute("nonce",i),n.textContent=e.cssText,t.appendChild(n)}},le=I?t=>t:t=>t instanceof CSSStyleSheet?(s=>{let e="";for(let n of s.cssRules)e+=n.cssText;return Ae(e)})(t):t;var{is:dt,defineProperty:ct,getOwnPropertyDescriptor:pt,getOwnPropertyNames:ht,getOwnPropertySymbols:ft,getPrototypeOf:mt}=Object,F=globalThis,Ee=F.trustedTypes,gt=Ee?Ee.emptyScript:"",_t=F.reactiveElementPolyfillSupport,M=(t,s)=>t,ue={toAttribute(t,s){switch(s){case Boolean:t=t?gt:null;break;case Object:case Array:t=t==null?t:JSON.stringify(t)}return t},fromAttribute(t,s){let e=t;switch(s){case Boolean:e=t!==null;break;case Number:e=t===null?null:Number(t);break;case Object:case Array:try{e=JSON.parse(t)}catch{e=null}}return e}},Ce=(t,s)=>!dt(t,s),qe={attribute:!0,type:String,converter:ue,reflect:!1,useDefault:!1,hasChanged:Ce};Symbol.metadata??=Symbol("metadata"),F.litPropertyMetadata??=new WeakMap;var b=class extends HTMLElement{static addInitializer(s){this._$Ei(),(this.l??=[]).push(s)}static get observedAttributes(){return this.finalize(),this._$Eh&&[...this._$Eh.keys()]}static createProperty(s,e=qe){if(e.state&&(e.attribute=!1),this._$Ei(),this.prototype.hasOwnProperty(s)&&((e=Object.create(e)).wrapped=!0),this.elementProperties.set(s,e),!e.noAccessor){let n=Symbol(),i=this.getPropertyDescriptor(s,n,e);i!==void 0&&ct(this.prototype,s,i)}}static getPropertyDescriptor(s,e,n){let{get:i,set:r}=pt(this.prototype,s)??{get(){return this[e]},set(o){this[e]=o}};return{get:i,set(o){let c=i?.call(this);r?.call(this,o),this.requestUpdate(s,c,n)},configurable:!0,enumerable:!0}}static getPropertyOptions(s){return this.elementProperties.get(s)??qe}static _$Ei(){if(this.hasOwnProperty(M("elementProperties")))return;let s=mt(this);s.finalize(),s.l!==void 0&&(this.l=[...s.l]),this.elementProperties=new Map(s.elementProperties)}static finalize(){if(this.hasOwnProperty(M("finalized")))return;if(this.finalized=!0,this._$Ei(),this.hasOwnProperty(M("properties"))){let e=this.properties,n=[...ht(e),...ft(e)];for(let i of n)this.createProperty(i,e[i])}let s=this[Symbol.metadata];if(s!==null){let e=litPropertyMetadata.get(s);if(e!==void 0)for(let[n,i]of e)this.elementProperties.set(n,i)}this._$Eh=new Map;for(let[e,n]of this.elementProperties){let i=this._$Eu(e,n);i!==void 0&&this._$Eh.set(i,e)}this.elementStyles=this.finalizeStyles(this.styles)}static finalizeStyles(s){let e=[];if(Array.isArray(s)){let n=new Set(s.flat(1/0).reverse());for(let i of n)e.unshift(le(i))}else s!==void 0&&e.push(le(s));return e}static _$Eu(s,e){let n=e.attribute;return n===!1?void 0:typeof n=="string"?n:typeof s=="string"?s.toLowerCase():void 0}constructor(){super(),this._$Ep=void 0,this.isUpdatePending=!1,this.hasUpdated=!1,this._$Em=null,this._$Ev()}_$Ev(){this._$ES=new Promise(s=>this.enableUpdating=s),this._$AL=new Map,this._$E_(),this.requestUpdate(),this.constructor.l?.forEach(s=>s(this))}addController(s){(this._$EO??=new Set).add(s),this.renderRoot!==void 0&&this.isConnected&&s.hostConnected?.()}removeController(s){this._$EO?.delete(s)}_$E_(){let s=new Map,e=this.constructor.elementProperties;for(let n of e.keys())this.hasOwnProperty(n)&&(s.set(n,this[n]),delete this[n]);s.size>0&&(this._$Ep=s)}createRenderRoot(){let s=this.shadowRoot??this.attachShadow(this.constructor.shadowRootOptions);return Se(s,this.constructor.elementStyles),s}connectedCallback(){this.renderRoot??=this.createRenderRoot(),this.enableUpdating(!0),this._$EO?.forEach(s=>s.hostConnected?.())}enableUpdating(s){}disconnectedCallback(){this._$EO?.forEach(s=>s.hostDisconnected?.())}attributeChangedCallback(s,e,n){this._$AK(s,n)}_$ET(s,e){let n=this.constructor.elementProperties.get(s),i=this.constructor._$Eu(s,n);if(i!==void 0&&n.reflect===!0){let r=(n.converter?.toAttribute!==void 0?n.converter:ue).toAttribute(e,n.type);this._$Em=s,r==null?this.removeAttribute(i):this.setAttribute(i,r),this._$Em=null}}_$AK(s,e){let n=this.constructor,i=n._$Eh.get(s);if(i!==void 0&&this._$Em!==i){let r=n.getPropertyOptions(i),o=typeof r.converter=="function"?{fromAttribute:r.converter}:r.converter?.fromAttribute!==void 0?r.converter:ue;this._$Em=i;let c=o.fromAttribute(e,r.type);this[i]=c??this._$Ej?.get(i)??c,this._$Em=null}}requestUpdate(s,e,n,i=!1,r){if(s!==void 0){let o=this.constructor;if(i===!1&&(r=this[s]),n??=o.getPropertyOptions(s),!((n.hasChanged??Ce)(r,e)||n.useDefault&&n.reflect&&r===this._$Ej?.get(s)&&!this.hasAttribute(o._$Eu(s,n))))return;this.C(s,e,n)}this.isUpdatePending===!1&&(this._$ES=this._$EP())}C(s,e,{useDefault:n,reflect:i,wrapped:r},o){n&&!(this._$Ej??=new Map).has(s)&&(this._$Ej.set(s,o??e??this[s]),r!==!0||o!==void 0)||(this._$AL.has(s)||(this.hasUpdated||n||(e=void 0),this._$AL.set(s,e)),i===!0&&this._$Em!==s&&(this._$Eq??=new Set).add(s))}async _$EP(){this.isUpdatePending=!0;try{await this._$ES}catch(e){Promise.reject(e)}let s=this.scheduleUpdate();return s!=null&&await s,!this.isUpdatePending}scheduleUpdate(){return this.performUpdate()}performUpdate(){if(!this.isUpdatePending)return;if(!this.hasUpdated){if(this.renderRoot??=this.createRenderRoot(),this._$Ep){for(let[i,r]of this._$Ep)this[i]=r;this._$Ep=void 0}let n=this.constructor.elementProperties;if(n.size>0)for(let[i,r]of n){let{wrapped:o}=r,c=this[i];o!==!0||this._$AL.has(i)||c===void 0||this.C(i,void 0,r,c)}}let s=!1,e=this._$AL;try{s=this.shouldUpdate(e),s?(this.willUpdate(e),this._$EO?.forEach(n=>n.hostUpdate?.()),this.update(e)):this._$EM()}catch(n){throw s=!1,this._$EM(),n}s&&this._$AE(e)}willUpdate(s){}_$AE(s){this._$EO?.forEach(e=>e.hostUpdated?.()),this.hasUpdated||(this.hasUpdated=!0,this.firstUpdated(s)),this.updated(s)}_$EM(){this._$AL=new Map,this.isUpdatePending=!1}get updateComplete(){return this.getUpdateComplete()}getUpdateComplete(){return this._$ES}shouldUpdate(s){return!0}update(s){this._$Eq&&=this._$Eq.forEach(e=>this._$ET(e,this[e])),this._$EM()}updated(s){}firstUpdated(s){}};b.elementStyles=[],b.shadowRootOptions={mode:"open"},b[M("elementProperties")]=new Map,b[M("finalized")]=new Map,_t?.({ReactiveElement:b}),(F.reactiveElementVersions??=[]).push("2.1.2");var ce=globalThis,Qe=t=>t,W=ce.trustedTypes,Re=W?W.createPolicy("lit-html",{createHTML:t=>t}):void 0,pe="$lit$",x=`lit$${Math.random().toFixed(9).slice(2)}$`,he="?"+x,$t=`<${he}>`,C=document,L=()=>C.createComment(""),J=t=>t===null||typeof t!="object"&&typeof t!="function",fe=Array.isArray,Le=t=>fe(t)||typeof t?.[Symbol.iterator]=="function",de=`[ 	
\f\r]`,U=/<(?:(!--|\/[^a-zA-Z])|(\/?[a-zA-Z][^>\s]*)|(\/?$))/g,Pe=/-->/g,Te=/>/g,E=RegExp(`>|${de}(?:([^\\s"'>=/]+)(${de}*=${de}*(?:[^ 	
\f\r"'\`<>=]|("|')|))|$)`,"g"),Ne=/'/g,Me=/"/g,Je=/^(?:script|style|textarea|title)$/i,me=t=>(s,...e)=>({_$litType$:t,strings:s,values:e}),l=me(1),Bt=me(2),Vt=me(3),v=Symbol.for("lit-noChange"),d=Symbol.for("lit-nothing"),Ue=new WeakMap,q=C.createTreeWalker(C,129);function Oe(t,s){if(!fe(t)||!t.hasOwnProperty("raw"))throw Error("invalid template strings array");return Re!==void 0?Re.createHTML(s):s}var De=(t,s)=>{let e=t.length-1,n=[],i,r=s===2?"<svg>":s===3?"<math>":"",o=U;for(let c=0;c<e;c++){let a=t[c],h,_,p=-1,m=0;for(;m<a.length&&(o.lastIndex=m,_=o.exec(a),_!==null);)m=o.lastIndex,o===U?_[1]==="!--"?o=Pe:_[1]!==void 0?o=Te:_[2]!==void 0?(Je.test(_[2])&&(i=RegExp("</"+_[2],"g")),o=E):_[3]!==void 0&&(o=E):o===E?_[0]===">"?(o=i??U,p=-1):_[1]===void 0?p=-2:(p=o.lastIndex-_[2].length,h=_[1],o=_[3]===void 0?E:_[3]==='"'?Me:Ne):o===Me||o===Ne?o=E:o===Pe||o===Te?o=U:(o=E,i=void 0);let f=o===E&&t[c+1].startsWith("/>")?" ":"";r+=o===U?a+$t:p>=0?(n.push(h),a.slice(0,p)+pe+a.slice(p)+x+f):a+x+(p===-2?c:f)}return[Oe(t,r+(t[e]||"<?>")+(s===2?"</svg>":s===3?"</math>":"")),n]},O=class t{constructor({strings:s,_$litType$:e},n){let i;this.parts=[];let r=0,o=0,c=s.length-1,a=this.parts,[h,_]=De(s,e);if(this.el=t.createElement(h,n),q.currentNode=this.el.content,e===2||e===3){let p=this.el.content.firstChild;p.replaceWith(...p.childNodes)}for(;(i=q.nextNode())!==null&&a.length<c;){if(i.nodeType===1){if(i.hasAttributes())for(let p of i.getAttributeNames())if(p.endsWith(pe)){let m=_[o++],f=i.getAttribute(p).split(x),$=/([.?@])?(.*)/.exec(m);a.push({type:1,index:r,name:$[2],strings:f,ctor:$[1]==="."?Y:$[1]==="?"?G:$[1]==="@"?Z:R}),i.removeAttribute(p)}else p.startsWith(x)&&(a.push({type:6,index:r}),i.removeAttribute(p));if(Je.test(i.tagName)){let p=i.textContent.split(x),m=p.length-1;if(m>0){i.textContent=W?W.emptyScript:"";for(let f=0;f<m;f++)i.append(p[f],L()),q.nextNode(),a.push({type:2,index:++r});i.append(p[m],L())}}}else if(i.nodeType===8)if(i.data===he)a.push({type:2,index:r});else{let p=-1;for(;(p=i.data.indexOf(x,p+1))!==-1;)a.push({type:7,index:r}),p+=x.length-1}r++}}static createElement(s,e){let n=C.createElement("template");return n.innerHTML=s,n}};function Q(t,s,e=t,n){if(s===v)return s;let i=n!==void 0?e._$Co?.[n]:e._$Cl,r=J(s)?void 0:s._$litDirective$;return i?.constructor!==r&&(i?._$AO?.(!1),r===void 0?i=void 0:(i=new r(t),i._$AT(t,e,n)),n!==void 0?(e._$Co??=[])[n]=i:e._$Cl=i),i!==void 0&&(s=Q(t,i._$AS(t,s.values),i,n)),s}var K=class{constructor(s,e){this._$AV=[],this._$AN=void 0,this._$AD=s,this._$AM=e}get parentNode(){return this._$AM.parentNode}get _$AU(){return this._$AM._$AU}u(s){let{el:{content:e},parts:n}=this._$AD,i=(s?.creationScope??C).importNode(e,!0);q.currentNode=i;let r=q.nextNode(),o=0,c=0,a=n[0];for(;a!==void 0;){if(o===a.index){let h;a.type===2?h=new P(r,r.nextSibling,this,s):a.type===1?h=new a.ctor(r,a.name,a.strings,this,s):a.type===6&&(h=new X(r,this,s)),this._$AV.push(h),a=n[++c]}o!==a?.index&&(r=q.nextNode(),o++)}return q.currentNode=C,i}p(s){let e=0;for(let n of this._$AV)n!==void 0&&(n.strings!==void 0?(n._$AI(s,n,e),e+=n.strings.length-2):n._$AI(s[e])),e++}},P=class t{get _$AU(){return this._$AM?._$AU??this._$Cv}constructor(s,e,n,i){this.type=2,this._$AH=d,this._$AN=void 0,this._$AA=s,this._$AB=e,this._$AM=n,this.options=i,this._$Cv=i?.isConnected??!0}get parentNode(){let s=this._$AA.parentNode,e=this._$AM;return e!==void 0&&s?.nodeType===11&&(s=e.parentNode),s}get startNode(){return this._$AA}get endNode(){return this._$AB}_$AI(s,e=this){s=Q(this,s,e),J(s)?s===d||s==null||s===""?(this._$AH!==d&&this._$AR(),this._$AH=d):s!==this._$AH&&s!==v&&this._(s):s._$litType$!==void 0?this.$(s):s.nodeType!==void 0?this.T(s):Le(s)?this.k(s):this._(s)}O(s){return this._$AA.parentNode.insertBefore(s,this._$AB)}T(s){this._$AH!==s&&(this._$AR(),this._$AH=this.O(s))}_(s){this._$AH!==d&&J(this._$AH)?this._$AA.nextSibling.data=s:this.T(C.createTextNode(s)),this._$AH=s}$(s){let{values:e,_$litType$:n}=s,i=typeof n=="number"?this._$AC(s):(n.el===void 0&&(n.el=O.createElement(Oe(n.h,n.h[0]),this.options)),n);if(this._$AH?._$AD===i)this._$AH.p(e);else{let r=new K(i,this),o=r.u(this.options);r.p(e),this.T(o),this._$AH=r}}_$AC(s){let e=Ue.get(s.strings);return e===void 0&&Ue.set(s.strings,e=new O(s)),e}k(s){fe(this._$AH)||(this._$AH=[],this._$AR());let e=this._$AH,n,i=0;for(let r of s)i===e.length?e.push(n=new t(this.O(L()),this.O(L()),this,this.options)):n=e[i],n._$AI(r),i++;i<e.length&&(this._$AR(n&&n._$AB.nextSibling,i),e.length=i)}_$AR(s=this._$AA.nextSibling,e){for(this._$AP?.(!1,!0,e);s!==this._$AB;){let n=Qe(s).nextSibling;Qe(s).remove(),s=n}}setConnected(s){this._$AM===void 0&&(this._$Cv=s,this._$AP?.(s))}},R=class{get tagName(){return this.element.tagName}get _$AU(){return this._$AM._$AU}constructor(s,e,n,i,r){this.type=1,this._$AH=d,this._$AN=void 0,this.element=s,this.name=e,this._$AM=i,this.options=r,n.length>2||n[0]!==""||n[1]!==""?(this._$AH=Array(n.length-1).fill(new String),this.strings=n):this._$AH=d}_$AI(s,e=this,n,i){let r=this.strings,o=!1;if(r===void 0)s=Q(this,s,e,0),o=!J(s)||s!==this._$AH&&s!==v,o&&(this._$AH=s);else{let c=s,a,h;for(s=r[0],a=0;a<r.length-1;a++)h=Q(this,c[n+a],e,a),h===v&&(h=this._$AH[a]),o||=!J(h)||h!==this._$AH[a],h===d?s=d:s!==d&&(s+=(h??"")+r[a+1]),this._$AH[a]=h}o&&!i&&this.j(s)}j(s){s===d?this.element.removeAttribute(this.name):this.element.setAttribute(this.name,s??"")}},Y=class extends R{constructor(){super(...arguments),this.type=3}j(s){this.element[this.name]=s===d?void 0:s}},G=class extends R{constructor(){super(...arguments),this.type=4}j(s){this.element.toggleAttribute(this.name,!!s&&s!==d)}},Z=class extends R{constructor(s,e,n,i,r){super(s,e,n,i,r),this.type=5}_$AI(s,e=this){if((s=Q(this,s,e,0)??d)===v)return;let n=this._$AH,i=s===d&&n!==d||s.capture!==n.capture||s.once!==n.once||s.passive!==n.passive,r=s!==d&&(n===d||i);i&&this.element.removeEventListener(this.name,this,n),r&&this.element.addEventListener(this.name,this,s),this._$AH=s}handleEvent(s){typeof this._$AH=="function"?this._$AH.call(this.options?.host??this.element,s):this._$AH.handleEvent(s)}},X=class{constructor(s,e,n){this.element=s,this.type=6,this._$AN=void 0,this._$AM=e,this.options=n}get _$AU(){return this._$AM._$AU}_$AI(s){Q(this,s)}},He={M:pe,P:x,A:he,C:1,L:De,R:K,D:Le,V:Q,I:P,H:R,N:G,U:Z,B:Y,F:X},wt=ce.litHtmlPolyfillSupport;wt?.(O,P),(ce.litHtmlVersions??=[]).push("3.3.3");var Be=(t,s,e)=>{let n=e?.renderBefore??s,i=n._$litPart$;if(i===void 0){let r=e?.renderBefore??null;n._$litPart$=i=new P(s.insertBefore(L(),r),r,void 0,e??{})}return i._$AI(t),i};var ge=globalThis,k=class extends b{constructor(){super(...arguments),this.renderOptions={host:this},this._$Do=void 0}createRenderRoot(){let s=super.createRenderRoot();return this.renderOptions.renderBefore??=s.firstChild,s}update(s){let e=this.render();this.hasUpdated||(this.renderOptions.isConnected=this.isConnected),super.update(s),this._$Do=Be(e,this.renderRoot,this.renderOptions)}connectedCallback(){super.connectedCallback(),this._$Do?.setConnected(!0)}disconnectedCallback(){super.disconnectedCallback(),this._$Do?.setConnected(!1)}render(){return v}};k._$litElement$=!0,k.finalized=!0,ge.litElementHydrateSupport?.({LitElement:k});var yt=ge.litElementPolyfillSupport;yt?.({LitElement:k});(ge.litElementVersions??=[]).push("4.2.2");var Ve={ATTRIBUTE:1,CHILD:2,PROPERTY:3,BOOLEAN_ATTRIBUTE:4,EVENT:5,ELEMENT:6},ze=t=>(...s)=>({_$litDirective$:t,values:s}),j=class{constructor(s){}get _$AU(){return this._$AM._$AU}_$AT(s,e,n){this._$Ct=s,this._$AM=e,this._$Ci=n}_$AS(s,e){return this.update(s,e)}update(s,e){return this.render(...e)}};var{I:bt}=He,Ie=t=>t;var Fe=()=>document.createComment(""),T=(t,s,e)=>{let n=t._$AA.parentNode,i=s===void 0?t._$AB:s._$AA;if(e===void 0){let r=n.insertBefore(Fe(),i),o=n.insertBefore(Fe(),i);e=new bt(r,o,t,t.options)}else{let r=e._$AB.nextSibling,o=e._$AM,c=o!==t;if(c){let a;e._$AQ?.(t),e._$AM=t,e._$AP!==void 0&&(a=t._$AU)!==o._$AU&&e._$AP(a)}if(r!==i||c){let a=e._$AA;for(;a!==r;){let h=Ie(a).nextSibling;Ie(n).insertBefore(a,i),a=h}}}return e},A=(t,s,e=t)=>(t._$AI(s,e),t),xt={},We=(t,s=xt)=>t._$AH=s,Ke=t=>t._$AH,ee=t=>{t._$AR(),t._$AA.remove()};var Ye=(t,s,e)=>{let n=new Map;for(let i=s;i<=e;i++)n.set(t[i],i);return n},D=ze(class extends j{constructor(t){if(super(t),t.type!==Ve.CHILD)throw Error("repeat() can only be used in text expressions")}dt(t,s,e){let n;e===void 0?e=s:s!==void 0&&(n=s);let i=[],r=[],o=0;for(let c of t)i[o]=n?n(c,o):o,r[o]=e(c,o),o++;return{values:r,keys:i}}render(t,s,e){return this.dt(t,s,e).values}update(t,[s,e,n]){let i=Ke(t),{values:r,keys:o}=this.dt(s,e,n);if(!Array.isArray(i))return this.ut=o,r;let c=this.ut??=[],a=[],h,_,p=0,m=i.length-1,f=0,$=r.length-1;for(;p<=m&&f<=$;)if(i[p]===null)p++;else if(i[m]===null)m--;else if(c[p]===o[f])a[f]=A(i[p],r[f]),p++,f++;else if(c[m]===o[$])a[$]=A(i[m],r[$]),m--,$--;else if(c[p]===o[$])a[$]=A(i[p],r[$]),T(t,a[$+1],i[p]),p++,$--;else if(c[m]===o[f])a[f]=A(i[m],r[f]),T(t,i[p],i[m]),m--,f++;else if(h===void 0&&(h=Ye(o,f,$),_=Ye(c,p,m)),h.has(c[p]))if(h.has(c[m])){let y=_.get(o[f]),re=y!==void 0?i[y]:null;if(re===null){let ve=T(t,i[p]);A(ve,r[f]),a[f]=ve}else a[f]=A(re,r[f]),T(t,i[p],re),i[y]=null;f++}else ee(i[m]),m--;else ee(i[p]),p++;for(;f<=$;){let y=T(t,a[$+1]);A(y,r[f]),a[f++]=y}for(;p<=m;){let y=i[p++];y!==null&&ee(y)}return this.ut=o,We(t,a),v}});import{api as H,gateway as te,installed as se,navigate as _e,place as Ge,readLater as fs,subscribe as Ze,times as B}from"/m/ui/client.js";var vt=new Set(["done","failed","removed"]),kt=new Set(["launching","running"]);function w(t){return typeof t=="object"&&t!==null&&!Array.isArray(t)}function u(t){return typeof t=="string"?t:null}function S(t){return Array.isArray(t)?t.filter(s=>typeof s=="string"):[]}function g(t){return typeof t=="number"&&Number.isInteger(t)?t:null}function At(t){return typeof t=="number"&&Number.isFinite(t)?t:null}function $e(t){return!w(t)||typeof t.code!="string"||typeof t.problem!="string"?null:{code:t.code,row:u(t.row),problem:t.problem,hint:u(t.hint)??""}}function St(t){return w(t)?{has_room:t.has_room===!0,wrap:t.wrap===!0,reason:u(t.reason)??"",why:u(t.why)??"",window:u(t.window),used_percent:At(t.used_percent),room_at:u(t.room_at),room_expected:u(t.room_expected),at:u(t.at)}:null}function Et(t){return!w(t)||typeof t.name!="string"||typeof t.harness!="string"?null:{name:t.name,harness:t.harness,in_rotation:t.in_rotation!==!1,preset:u(t.preset),max_running:g(t.max_running)??1,running:g(t.running)??0,wall_clock_s:g(t.wall_clock_s)??14400,target:u(t.target)??"headless",accepts:Array.isArray(t.accepts)?S(t.accepts):null,has_rule:t.has_rule===!0,pulled:t.pulled===!0,answer:St(t.answer),refused:S(t.refused),warnings:S(t.warnings),wrap_marks_note:u(t.wrap_marks_note)}}function qt(t,s){return t==="running"||t==="waiting"||t==="ended"?t:kt.has(s)?"running":vt.has(s)?"ended":"waiting"}function Ct(t){if(!w(t)||typeof t.kind!="string"||typeof t.state!="string")return null;let s=w(t.owner)?t.owner:{},e=Array.isArray(t.copies)?t.copies:[];return{kind:t.kind,state:t.state,resolved:t.resolved===!0,owner:{name:u(s.name),state:u(s.state)},copies:e.flatMap(n=>w(n)&&typeof n.name=="string"&&typeof n.state=="string"?[{name:n.name,state:n.state}]:[])}}function Qt(t,s){return!w(t)||typeof t.job_id!="string"||typeof t.state!="string"||typeof t.harness!="string"?null:{seq:g(t.seq)??s+1,job_id:t.job_id,group:qt(t.group,t.state),state:t.state,reason:u(t.reason),work:u(t.work)??"build",harness:t.harness,harnesses:Array.isArray(t.harnesses)?S(t.harnesses):null,summary:u(t.summary),cwd:u(t.cwd)??"",entry:u(t.entry),position:g(t.position),moved_first:t.moved_first===!0,model:u(t.model),run_harness:u(t.run_harness),since:u(t.since),ends_by:u(t.ends_by),bound_s:g(t.bound_s),bound_from:u(t.bound_from),request_id:u(t.request_id),session_id:u(t.session_id),ended_by_hand:t.ended_by_hand===!0,created_at:u(t.created_at)??"",updated_at:u(t.updated_at)??"",ended_at:u(t.ended_at),notices:Array.isArray(t.notices)?t.notices.map(Ct).filter(e=>e!==null):[],count:u(t.count),watcher:t.watcher===!0}}function Rt(t){if(!w(t))return null;let s={in_count:g(t.in_count),commands_max:g(t.commands_max),counted_waiting:g(t.counted_waiting),out:g(t.out),run_waits_max:g(t.run_waits_max),wanting_in:g(t.wanting_in),watchers:g(t.watchers),watchers_max:g(t.watchers_max)};return Object.values(s).some(e=>e===null)?null:s}function Xe(t){if(!w(t))return null;let{state:s,detail:e}=t;if(e!=null&&typeof e!="string"||s!=="up"&&s!=="error")return null;if(s==="error")return{state:"error",detail:e??null,entries:[],presets_error:null,walked:0,jobs:[],counts:null};if(!Array.isArray(t.jobs))return null;let n=Array.isArray(t.entries)?t.entries.map(Et).filter(r=>r!==null):[],i=t.jobs.map(Qt).filter(r=>r!==null);return{state:"up",detail:null,entries:n,presets_error:u(t.presets_error),walked:g(t.walked)??0,jobs:i,counts:Rt(t.counts)}}function Pt(t){return w(t)?{n:g(t.n),request_id:u(t.request_id),session_id:u(t.session_id),entry:u(t.entry),harness:u(t.harness),model:u(t.model),target:u(t.target),bound_s:g(t.bound_s),bound_from:u(t.bound_from),ends_by:u(t.ends_by),bound_words:u(t.bound_words),outcome:u(t.outcome),end_reason:u(t.end_reason),exit_status:u(t.exit_status),ended_by_hand:t.ended_by_hand===!0,run_log:u(t.run_log),handoff_path:u(t.handoff_path),handoff_first_line:u(t.handoff_first_line),handoff_note:u(t.handoff_note)}:null}function Tt(t){return!w(t)||typeof t.kind!="string"||typeof t.at!="string"?null:{id:g(t.id)??0,at:t.at,kind:t.kind,line:u(t.line)??"",detail:u(t.detail)??"{}"}}function je(t){if(!w(t))return null;let{state:s,detail:e}=t;if(e!=null&&typeof e!="string"||s!=="up"&&s!=="error")return null;if(s==="error")return{state:"error",detail:e??null,item:null,refused:null};let n=$e(t.refused),i=t.item;if(!w(i)||typeof i.job_id!="string"||typeof i.state!="string")return{state:"up",detail:null,item:null,refused:n};let r=Array.isArray(i.settings)?i.settings.filter(a=>w(a)&&typeof a.name=="string"&&typeof a.value=="string").map(a=>({name:a.name,value:a.value})):[],o=Array.isArray(i.runs)?i.runs.map(Pt).filter(a=>a!==null):[],c=Array.isArray(i.events)?i.events.map(Tt).filter(a=>a!==null):[];return{state:"up",detail:null,refused:n,item:{seq:g(i.seq)??0,job_id:i.job_id,state:i.state,reason:u(i.reason),work:u(i.work)??"build",harness:u(i.harness)??"any",harnesses:Array.isArray(i.harnesses)?S(i.harnesses):null,chain:u(i.chain)??i.job_id,notify:u(i.notify),cwd:u(i.cwd)??"",actor:u(i.actor)??"",entry:u(i.entry),created_at:u(i.created_at)??"",updated_at:u(i.updated_at)??"",ended_at:u(i.ended_at),position:g(i.position),walked:g(i.walked)??0,moved_first:i.moved_first===!0,first_rank:g(i.first_rank),wall_clock_note:u(i.wall_clock_note)??"",argv:Array.isArray(i.argv)?S(i.argv):null,settings:r,brief:u(i.brief),runs:o,events:c}}}function et(t){let s=[],e=[],n=[];for(let i of t)i.group==="running"?s.push(i):i.group==="ended"?n.push(i):e.push(i);return{running:s,waiting:e,ended:n}}function we(t){return t>=3600&&t%3600===0?`${t/3600}h (${t} s)`:t>=60&&t%60===0?`${t/60}m (${t} s)`:`${t} s`}function tt(t,s){let e=V(t.ends_by,s),n=t.bound_s!==null?`${we(t.bound_s)}${t.bound_from?` from ${t.bound_from}`:""}`:null;return e&&n?`ends by ${e} (${n})`:e?`ends by ${e}`:n?`wall clock ${n}`:""}function st(t){let s=t.answer;if(s===null)return"unread";let e=s.has_room?s.why&&s.why!=="room"?`room · ${s.why}`:"room":`no room: ${s.why||s.reason}`,n=s.room_expected??s.room_at;return n&&(e+=`, room expected ${n}`,t.pulled||(e+=" (early clear shows after a run by hand)")),e}function ne(t){return t.harness==="command"?`command${t.summary?` · ${t.summary}`:""}`:t.harnesses&&t.harnesses.length>0?t.harnesses.join(", "):t.harness||"any"}function nt(t){if(t===null)return"";let s=[`${t.in_count} of ${t.commands_max} in the count`];return(t.run_waits_max>0||t.out>0)&&s.push(`${t.out} of ${t.run_waits_max} waiting runs`),(t.watchers_max>0||t.watchers>0)&&s.push(`${t.watchers} of ${t.watchers_max} watchers`),s.join(" · ")}function it(t,s){return t.position===null?"no position":s>0?`position ${t.position} of ${s}`:`position ${t.position}`}function V(t,s){return t?s.moment(t.trim()):""}function ye(t,s){return s&&t.session_id&&t.harness&&t.harness!=="command"?{module:"sessions",route:[t.harness,t.session_id].map(encodeURIComponent).join("/"),label:"Open session"}:t.request_id?{module:"ui",route:`#launch-${encodeURIComponent(t.request_id)}`,label:"Open launch"}:null}function be(t){return t.route.startsWith("#")?`/m/${t.module}/${t.route}`:`/m/${t.module}/${t.route}`}function rt(t){return w(t)?{refused:$e(t.refused),lines:S(t.lines)}:null}function ot(t){return!w(t)||typeof t.outcome!="string"?null:{refused:$e(t.refused),outcome:t.outcome,enabled:typeof t.enabled=="boolean"?t.enabled:null,lines:S(t.lines)}}var Nt=3,Mt=1e3;function at(t){return Xe(t)}function Ut(t){return t===0?"no answer from the shell":t===200?"the launcher's page server sent an answer that can't be read":`the launcher's page server answered ${t}`}var Lt=t=>new Promise(s=>setTimeout(s,t)),ie=class{constructor(s,e,n,{topic:i,wait:r=Lt}={}){this.value=null;this.failure=null;this.gone=!1;this.loading=!0;this.#n=null;this.#a=!1;this.#i=!1;this.#e=s,this.#r=e,this.#t=i??e,this.#s=n,this.#o=r}#e;#r;#t;#s;#o;#n;#a;#i;close(){this.#i=!0}refresh(){return this.#n?(this.#a=!0,this.#n):(this.#n=(async()=>{try{do this.#a=!1,await this.#l();while(this.#a&&!this.#i)}finally{this.#n=null}})(),this.#n)}topic(s){if(this.#i)return;let e=this.#t(s);if(e===null||this.value===null||this.failure!==null||this.gone){this.refresh();return}this.value=e,this.#s()}async#l(){let s=await this.#e();for(let n=0;s.status===503&&n<Nt&&!this.#i;n+=1){if(await this.#o(Mt),this.#i)return;s=await this.#e()}if(this.#i)return;this.loading=!1;let e=s.status===200?this.#r(s.data):null;e!==null?(this.value=e,this.failure=null,this.gone=!1):s.status===404?(this.gone=!0,this.failure=null):this.failure={status:s.status,why:Ut(s.status)},this.#s()}};var lt="moxi-launcher-queue";function ut(){return location.pathname.replace(/\/+$/,"")==="/m/ui/modules"}var xe=class extends k{constructor(){super(...arguments);this.open=!1;this.hasLimits=!1;this.openSeq=null;this.detail=null;this.tickBusy=!1;this.tickNote=null;this.tickError=!1;this.busySeq=null;this.actErrors=new Map;this.#e=null;this.#r=null;this.#t=!1;this.#s=0;this.#o=0;this.#n=()=>{document.visibilityState==="visible"&&this.#e?.refresh()}}static{this.styles=ae`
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
    h3 .count { letter-spacing: normal; text-transform: none; overflow-wrap: anywhere; }
    .meta [data-field="count"] { min-width: 0; overflow-wrap: anywhere; }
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
    .notice { color: var(--moxi-text-dim); }
    .notice[data-resolved="false"] { color: var(--moxi-error); }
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
  `}static{this.properties={open:{type:Boolean,reflect:!0},hasLimits:{state:!0},openSeq:{state:!0},detail:{state:!0},tickBusy:{state:!0},tickNote:{state:!0},tickError:{state:!0},busySeq:{state:!0},actErrors:{state:!0}}}#e;#r;#t;#s;#o;#n;connectedCallback(){if(super.connectedCallback(),te())return;let e=new ie(()=>H("launcher","api/queue"),at,()=>{this.requestUpdate(),this.#i()});this.#e=e,e.refresh().then(()=>{this.#e===e&&(this.#r=Ze("launcher","queue",n=>e.topic(n)))}),document.addEventListener("visibilitychange",this.#n)}disconnectedCallback(){super.disconnectedCallback(),this.#e?.close(),this.#e=null,this.#r?.(),this.#r=null,this.#s+=1,this.#t=!1,this.hasLimits=!1;let e=this.renderRoot.querySelector(".limits-host");e&&e.replaceChildren(),document.removeEventListener("visibilitychange",this.#n)}updated(e){if(super.updated(e),!te()){if(this.open&&!ut()&&!this.#t)this.#a();else if((!this.open||ut())&&this.#t){this.#s+=1,this.#t=!1,this.hasLimits=!1;let n=this.renderRoot.querySelector(".limits-host");n&&n.replaceChildren()}}}async#a(){let e=this.renderRoot.querySelector(".limits-host");if(e===null)return;this.#t=!0;let n=this.#s+=1;e.replaceChildren();let i=null;try{i=await Ge(e,"usage","limits")}catch{i=null}if(n!==this.#s||!this.isConnected){i?.remove();return}this.hasLimits=i!==null}#i(){if(this.openSeq===null)return;let n=(this.#e?.value?.state==="up"?this.#e.value.jobs:[]).find(i=>i.seq===this.openSeq);n!==void 0&&this.#p(n,{silent:!0})}#l(e){if(this.openSeq===e.seq){this.openSeq=null,this.detail=null,this.#o+=1;return}this.openSeq=e.seq,this.#p(e,{silent:!1})}async#p(e,{silent:n}){let i=this.#o+=1;(!n||this.detail?.seq!==e.seq)&&(this.detail={seq:e.seq,loading:!0,item:null,error:null});let r=`api/queue-job?job_id=${encodeURIComponent(e.job_id)}&seq=${encodeURIComponent(String(e.seq))}`,o=await H("launcher",r);if(i!==this.#o||!this.isConnected||this.openSeq!==e.seq)return;let c=o.status===200?je(o.data):null;c===null?this.detail={seq:e.seq,loading:!1,item:null,error:`Could not read job details (${o.status||"no answer"}).`}:c.state==="error"?this.detail={seq:e.seq,loading:!1,item:null,error:c.detail??"Reading the queued job failed."}:c.refused!==null?this.detail={seq:e.seq,loading:!1,item:null,error:c.refused.problem}:this.detail={seq:e.seq,loading:!1,item:c.item,error:null}}#h(e,n){e.button!==0||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey||(e.preventDefault(),n.route.startsWith("#")?(_e(n.module,""),location.hash=n.route):_e(n.module,n.route))}async#f(){if(this.tickBusy)return;this.tickBusy=!0,this.tickNote=null,this.tickError=!1;let e=await H("launcher","api/queue-tick",{});if(!this.isConnected)return;this.tickBusy=!1;let n=e.status===200?ot(e.data):null;n===null?(this.tickError=!0,this.tickNote=`Tick failed (${e.status||"no answer"}).`):n.refused!==null?(this.tickError=!0,this.tickNote=n.refused.problem):(this.tickError=!1,this.tickNote=n.lines.join(" · ")||"ticked",this.#e?.refresh())}async#u(e,n){if(this.busySeq===e.seq)return;this.busySeq=e.seq;let i=new Map(this.actErrors);i.delete(e.seq),this.actErrors=i;let r=await H("launcher",`api/queue-${n}`,{job_id:e.job_id});if(!this.isConnected)return;this.busySeq=null;let o=r.status===200?rt(r.data):null;if(o===null){this.actErrors=new Map(this.actErrors).set(e.seq,`Could not ${n} ${e.job_id} (${r.status||"no answer"}).`);return}if(o.refused!==null){this.actErrors=new Map(this.actErrors).set(e.seq,o.refused.problem);return}this.#e?.refresh()}render(){if(te())return d;let e=this.#e,n=e?.value??null,i=n?.state==="up"?et(n.jobs):{running:[],waiting:[],ended:[]},r=i.running.length+i.waiting.length,o=n?.state==="up"?n.entries:[],c=n?.state==="up"?n.walked:0,a=d;e===null||e.loading&&n===null?a=l`<p class="dim">Reading the queue…</p>`:e.failure!==null?a=l`<p class="problem">The queue could not be read: ${e.failure.why}.</p>`:n?.state==="error"&&(a=l`<p class="problem">The queue could not be read: ${n.detail}</p>`);let h=n?.state==="up";return l`<div class="layout ${this.hasLimits?"with-limits":""}">
      <div class="main">
        <div class="head">
          <h2>Queue <span class="count">${r} waiting or running</span></h2>
          <button type="button" class="act" data-act="tick" ?disabled=${this.tickBusy}
              @click=${()=>{this.#f()}}>${this.tickBusy?"Ticking…":"Tick now"}</button>
        </div>
        ${this.tickNote?l`<p class="${this.tickError?"problem":"dim"} small" data-line="tick-result">${this.tickNote}</p>`:d}
        ${a}
        ${h?l`
          ${this.#m(o,n.presets_error)}
          ${this.#_(i.running,n.counts)}
          ${this.#w(i.waiting,c)}
          ${this.#b(i.ended)}
        `:d}
      </div>
      <aside class="limits" data-part="limits" ?hidden=${!this.hasLimits}>
        <div class="limits-host"></div>
      </aside>
    </div>`}#m(e,n){return l`<section class="group" data-section="entries">
      <h3>Rotation</h3>
      ${n?l`<p class="problem" data-line="presets-error">presets.toml can't be read: ${n}</p>`:d}
      ${e.length===0?l`<p class="dim small" data-line="no-entries">No rotation entries configured.</p>`:l`<ul class="entries">${D(e,i=>i.name,i=>this.#g(i))}</ul>`}
    </section>`}#g(e){return l`<li data-entry=${e.name} data-harness=${e.harness}
        data-in-rotation=${String(e.in_rotation)}>
      <div class="entry-top">
        <span class="entry-name">${e.name}</span>
        <span class="dim">${e.harness}</span>
        <span class="badge ${e.in_rotation?"":"out"}" data-field="rotation">${e.in_rotation?"in rotation":"out of rotation"}</span>
        <span class="dim" data-field="running">running ${e.running} of ${e.max_running}</span>
        <span class="dim small" data-field="wall-clock">wall clock ${we(e.wall_clock_s)}</span>
      </div>
      <p class="dim small" data-field="room">${st(e)}</p>
      ${e.refused.map(n=>l`<p class="problem small" data-field="refused">refused: ${n}</p>`)}
      ${e.warnings.map(n=>l`<p class="warn small" data-field="warning">warning: ${n}</p>`)}
      ${e.wrap_marks_note?l`<p class="warn small" data-field="wrap-marks">${e.wrap_marks_note}</p>`:d}
    </li>`}#_(e,n){let i=se("sessions"),r=nt(n);return l`<section class="group" data-section="running">
      <h3>Running${r?l`<span class="count" data-field="counts">${r}</span>`:d}</h3>
      ${e.length===0?l`<p class="dim small" data-line="no-running">No running jobs.</p>`:l`<ul>${D(e,o=>o.seq,o=>this.#$(o,i))}</ul>`}
    </section>`}#$(e,n){let i=this.openSeq===e.seq,r=ye({request_id:e.request_id,session_id:e.session_id,harness:e.run_harness??e.harness},n),o=e.harness!=="command"&&e.run_harness?e.run_harness:ne(e),c=V(e.since??e.updated_at,B),a=tt(e,B);return l`<li data-job=${e.job_id} data-seq=${String(e.seq)}
        data-harness=${e.harness} data-state=${e.state}>
      <button type="button" class="toggle" aria-expanded=${String(i)}
          @click=${()=>this.#l(e)}>
        <span class="name">${e.job_id}</span>
        <span class="kind">${o}</span>
        <span class="state">${e.ended_by_hand?"ending":e.state}</span>
      </button>
      <div class="meta small dim" data-field="meta">
        ${e.watcher?l`<span class="badge" data-badge="watcher">watcher</span>`:d}
        ${e.entry?l`<span>on ${e.entry}</span>`:d}
        ${e.model?l`<span>model ${e.model}</span>`:d}
        ${c?l`<span>since ${c}</span>`:d}
        ${a?l`<span data-field="ends-by">${a}</span>`:d}
        ${e.ended_by_hand?l`<span class="warn">ended by hand; session still runs</span>`:d}
        ${e.count?l`<span data-field="count">${e.count}</span>`:d}
        ${r?l`<a data-link="session" href=${be(r)}
            @click=${h=>this.#h(h,r)}>${r.label}</a>`:d}
      </div>
      ${this.#d(e)}
      <code class="folder">${e.cwd}</code>
      ${i?this.#c(e,n):d}
    </li>`}#w(e,n){let i=se("sessions");return l`<section class="group" data-section="waiting">
      <h3>Waiting</h3>
      ${e.length===0?l`<p class="dim small" data-line="no-waiting">No waiting jobs.</p>`:l`<ul>${D(e,r=>r.seq,r=>this.#y(r,n,i))}</ul>`}
    </section>`}#y(e,n,i){let r=this.openSeq===e.seq,o=ne(e),c=this.busySeq===e.seq,a=this.actErrors.get(e.seq)??null,h=e.state==="held";return l`<li data-job=${e.job_id} data-seq=${String(e.seq)}
        data-harness=${e.harness} data-state=${e.state}>
      <button type="button" class="toggle" aria-expanded=${String(r)}
          @click=${()=>this.#l(e)}>
        <span class="name">${e.job_id}</span>
        <span class="kind">${o}</span>
        <span class="state">${e.state}</span>
      </button>
      <div class="meta small dim" data-field="meta">
        ${e.moved_first?l`<span class="badge first" data-badge="first">first</span>`:d}
        <span data-field="position">${it(e,n)}</span>
        <span>work ${e.work}</span>
      </div>
      ${e.reason?l`<p class="dim small" data-field="reason">${e.reason}</p>`:d}
      ${this.#d(e)}
      <code class="folder">${e.cwd}</code>
      <div class="acts" data-field="acts">
        ${h?l`<button type="button" class="act" data-act="release" ?disabled=${c}
              @click=${()=>{this.#u(e,"release")}}>Release</button>`:l`<button type="button" class="act" data-act="hold" ?disabled=${c}
              @click=${()=>{this.#u(e,"hold")}}>Hold</button>`}
        <button type="button" class="act" data-act="remove" ?disabled=${c}
            @click=${()=>{this.#u(e,"remove")}}>Remove</button>
      </div>
      ${a?l`<p class="problem small" data-field="act-error">${a}</p>`:d}
      ${r?this.#c(e,i):d}
    </li>`}#b(e){let n=se("sessions");return l`<section class="group" data-section="ended">
      <h3>Last ended</h3>
      ${e.length===0?l`<p class="dim small" data-line="no-ended">No ended jobs.</p>`:l`<ul>${D(e,i=>i.seq,i=>this.#x(i,n))}</ul>`}
    </section>`}#x(e,n){let i=this.openSeq===e.seq,r=ne(e),o=V(e.ended_at,B);return l`<li data-job=${e.job_id} data-seq=${String(e.seq)}
        data-harness=${e.harness} data-state=${e.state}>
      <button type="button" class="toggle" aria-expanded=${String(i)}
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
      ${this.#d(e)}
      ${i?this.#c(e,n):d}
    </li>`}#d(e){return e.notices.map(n=>{let i=n.owner.name?`owner ${n.owner.name} ${n.owner.state??n.state}`:`owner ${n.state}`,r=n.copies.map(o=>`${o.name} ${o.state}`).join(", ");return l`<p class="notice small" data-notice=${n.kind} data-resolved=${String(n.resolved)}>
        ${n.kind}: ${i}${r?`; copies ${r}`:""}; ${n.resolved?"resolved":"unresolved"}
      </p>`})}#c(e,n){let i=this.detail;if(i===null||i.seq!==e.seq||i.loading)return l`<div class="detail" data-detail=${e.job_id}><p class="dim">Reading job details…</p></div>`;if(i.error!==null)return l`<div class="detail" data-detail=${e.job_id}><p class="problem">${i.error}</p></div>`;let r=i.item;return r===null?l`<div class="detail" data-detail=${e.job_id}><p class="dim">Job details unavailable.</p></div>`:l`<div class="detail" data-detail=${r.job_id}>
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
          ${r.argv?l`<div class="kv-row"><span class="kv-k">argv</span><span class="kv-v"><code>${r.argv.join(" ")}</code></span></div>`:d}
          ${r.settings.map(o=>l`<div class="kv-row"><span class="kv-k">${o.name}</span><span class="kv-v">${o.value}</span></div>`)}
        </div>
      </div>
      ${r.brief!==null?l`<div data-detail-part="brief">
        <h4>Brief</h4>
        <pre class="brief">${r.brief||"(empty)"}</pre>
      </div>`:d}
      <div data-detail-part="runs">
        <h4>Runs &amp; hand-offs</h4>
        ${r.runs.length===0?l`<p class="dim small">No runs yet.</p>`:l`<ul class="sublist">${r.runs.map(o=>this.#v(o,n))}</ul>`}
      </div>
      <div data-detail-part="events">
        <h4>Events</h4>
        ${r.events.length===0?l`<p class="dim small">No events recorded.</p>`:l`<ul class="sublist">${r.events.map(o=>l`<li data-event=${o.kind}><code>${o.line}</code></li>`)}</ul>`}
      </div>
    </div>`}#v(e,n){let i=ye({request_id:e.request_id,session_id:e.session_id,harness:e.harness},n);return l`<li data-run=${e.n!==null?String(e.n):""}>
      <div class="meta small">
        <strong>run ${e.n??"?"}</strong>
        ${e.entry?l`<span>on ${e.entry}</span>`:d}
        ${e.harness?l`<span>${e.harness}</span>`:d}
        ${e.model?l`<span>model ${e.model}</span>`:d}
        ${e.outcome?l`<span>${e.outcome}${e.end_reason?` (${e.end_reason})`:""}</span>`:d}
        ${e.exit_status?l`<span>${e.exit_status}</span>`:d}
        ${i?l`<a href=${be(i)} @click=${r=>this.#h(r,i)}>${i.label}</a>`:d}
      </div>
      ${e.bound_words?l`<p class="dim small">${e.bound_words}</p>`:d}
      ${e.run_log?l`<p class="dim small">run log: <code>${e.run_log}</code></p>`:d}
      ${e.handoff_path?l`<p class="dim small" data-field="handoff">hand-off <code>${e.handoff_path}</code>: ${e.handoff_first_line??e.handoff_note??"none written"}</p>`:d}
    </li>`}};customElements.get(lt)||customElements.define(lt,xe);export{xe as LauncherQueue};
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
