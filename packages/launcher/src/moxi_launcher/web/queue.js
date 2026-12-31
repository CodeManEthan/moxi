var V=globalThis,z=V.ShadowRoot&&(V.ShadyCSS===void 0||V.ShadyCSS.nativeShadow)&&"adoptedStyleSheets"in Document.prototype&&"replace"in CSSStyleSheet.prototype,ae=Symbol(),Ee=new WeakMap,N=class{constructor(n,e,s){if(this._$cssResult$=!0,s!==ae)throw Error("CSSResult is not constructable. Use `unsafeCSS` or `css` instead.");this.cssText=n,this.t=e}get styleSheet(){let n=this.o,e=this.t;if(z&&n===void 0){let s=e!==void 0&&e.length===1;s&&(n=Ee.get(e)),n===void 0&&((this.o=n=new CSSStyleSheet).replaceSync(this.cssText),s&&Ee.set(e,n))}return n}toString(){return this.cssText}},Re=t=>new N(typeof t=="string"?t:t+"",void 0,ae),le=(t,...n)=>{let e=t.length===1?t[0]:n.reduce((s,i,r)=>s+(o=>{if(o._$cssResult$===!0)return o.cssText;if(typeof o=="number")return o;throw Error("Value passed to 'css' function must be a 'css' function result: "+o+". Use 'unsafeCSS' to pass non-literal values, but take care to ensure page security.")})(i)+t[r+1],t[0]);return new N(e,t,ae)},Ce=(t,n)=>{if(z)t.adoptedStyleSheets=n.map(e=>e instanceof CSSStyleSheet?e:e.styleSheet);else for(let e of n){let s=document.createElement("style"),i=V.litNonce;i!==void 0&&s.setAttribute("nonce",i),s.textContent=e.cssText,t.appendChild(s)}},ue=z?t=>t:t=>t instanceof CSSStyleSheet?(n=>{let e="";for(let s of n.cssRules)e+=s.cssText;return Re(e)})(t):t;var{is:_t,defineProperty:$t,getOwnPropertyDescriptor:wt,getOwnPropertyNames:yt,getOwnPropertySymbols:bt,getPrototypeOf:xt}=Object,W=globalThis,Qe=W.trustedTypes,vt=Qe?Qe.emptyScript:"",At=W.reactiveElementPolyfillSupport,U=(t,n)=>t,de={toAttribute(t,n){switch(n){case Boolean:t=t?vt:null;break;case Object:case Array:t=t==null?t:JSON.stringify(t)}return t},fromAttribute(t,n){let e=t;switch(n){case Boolean:e=t!==null;break;case Number:e=t===null?null:Number(t);break;case Object:case Array:try{e=JSON.parse(t)}catch{e=null}}return e}},Te=(t,n)=>!_t(t,n),qe={attribute:!0,type:String,converter:de,reflect:!1,useDefault:!1,hasChanged:Te};Symbol.metadata??=Symbol("metadata"),W.litPropertyMetadata??=new WeakMap;var b=class extends HTMLElement{static addInitializer(n){this._$Ei(),(this.l??=[]).push(n)}static get observedAttributes(){return this.finalize(),this._$Eh&&[...this._$Eh.keys()]}static createProperty(n,e=qe){if(e.state&&(e.attribute=!1),this._$Ei(),this.prototype.hasOwnProperty(n)&&((e=Object.create(e)).wrapped=!0),this.elementProperties.set(n,e),!e.noAccessor){let s=Symbol(),i=this.getPropertyDescriptor(n,s,e);i!==void 0&&$t(this.prototype,n,i)}}static getPropertyDescriptor(n,e,s){let{get:i,set:r}=wt(this.prototype,n)??{get(){return this[e]},set(o){this[e]=o}};return{get:i,set(o){let c=i?.call(this);r?.call(this,o),this.requestUpdate(n,c,s)},configurable:!0,enumerable:!0}}static getPropertyOptions(n){return this.elementProperties.get(n)??qe}static _$Ei(){if(this.hasOwnProperty(U("elementProperties")))return;let n=xt(this);n.finalize(),n.l!==void 0&&(this.l=[...n.l]),this.elementProperties=new Map(n.elementProperties)}static finalize(){if(this.hasOwnProperty(U("finalized")))return;if(this.finalized=!0,this._$Ei(),this.hasOwnProperty(U("properties"))){let e=this.properties,s=[...yt(e),...bt(e)];for(let i of s)this.createProperty(i,e[i])}let n=this[Symbol.metadata];if(n!==null){let e=litPropertyMetadata.get(n);if(e!==void 0)for(let[s,i]of e)this.elementProperties.set(s,i)}this._$Eh=new Map;for(let[e,s]of this.elementProperties){let i=this._$Eu(e,s);i!==void 0&&this._$Eh.set(i,e)}this.elementStyles=this.finalizeStyles(this.styles)}static finalizeStyles(n){let e=[];if(Array.isArray(n)){let s=new Set(n.flat(1/0).reverse());for(let i of s)e.unshift(ue(i))}else n!==void 0&&e.push(ue(n));return e}static _$Eu(n,e){let s=e.attribute;return s===!1?void 0:typeof s=="string"?s:typeof n=="string"?n.toLowerCase():void 0}constructor(){super(),this._$Ep=void 0,this.isUpdatePending=!1,this.hasUpdated=!1,this._$Em=null,this._$Ev()}_$Ev(){this._$ES=new Promise(n=>this.enableUpdating=n),this._$AL=new Map,this._$E_(),this.requestUpdate(),this.constructor.l?.forEach(n=>n(this))}addController(n){(this._$EO??=new Set).add(n),this.renderRoot!==void 0&&this.isConnected&&n.hostConnected?.()}removeController(n){this._$EO?.delete(n)}_$E_(){let n=new Map,e=this.constructor.elementProperties;for(let s of e.keys())this.hasOwnProperty(s)&&(n.set(s,this[s]),delete this[s]);n.size>0&&(this._$Ep=n)}createRenderRoot(){let n=this.shadowRoot??this.attachShadow(this.constructor.shadowRootOptions);return Ce(n,this.constructor.elementStyles),n}connectedCallback(){this.renderRoot??=this.createRenderRoot(),this.enableUpdating(!0),this._$EO?.forEach(n=>n.hostConnected?.())}enableUpdating(n){}disconnectedCallback(){this._$EO?.forEach(n=>n.hostDisconnected?.())}attributeChangedCallback(n,e,s){this._$AK(n,s)}_$ET(n,e){let s=this.constructor.elementProperties.get(n),i=this.constructor._$Eu(n,s);if(i!==void 0&&s.reflect===!0){let r=(s.converter?.toAttribute!==void 0?s.converter:de).toAttribute(e,s.type);this._$Em=n,r==null?this.removeAttribute(i):this.setAttribute(i,r),this._$Em=null}}_$AK(n,e){let s=this.constructor,i=s._$Eh.get(n);if(i!==void 0&&this._$Em!==i){let r=s.getPropertyOptions(i),o=typeof r.converter=="function"?{fromAttribute:r.converter}:r.converter?.fromAttribute!==void 0?r.converter:de;this._$Em=i;let c=o.fromAttribute(e,r.type);this[i]=c??this._$Ej?.get(i)??c,this._$Em=null}}requestUpdate(n,e,s,i=!1,r){if(n!==void 0){let o=this.constructor;if(i===!1&&(r=this[n]),s??=o.getPropertyOptions(n),!((s.hasChanged??Te)(r,e)||s.useDefault&&s.reflect&&r===this._$Ej?.get(n)&&!this.hasAttribute(o._$Eu(n,s))))return;this.C(n,e,s)}this.isUpdatePending===!1&&(this._$ES=this._$EP())}C(n,e,{useDefault:s,reflect:i,wrapped:r},o){s&&!(this._$Ej??=new Map).has(n)&&(this._$Ej.set(n,o??e??this[n]),r!==!0||o!==void 0)||(this._$AL.has(n)||(this.hasUpdated||s||(e=void 0),this._$AL.set(n,e)),i===!0&&this._$Em!==n&&(this._$Eq??=new Set).add(n))}async _$EP(){this.isUpdatePending=!0;try{await this._$ES}catch(e){Promise.reject(e)}let n=this.scheduleUpdate();return n!=null&&await n,!this.isUpdatePending}scheduleUpdate(){return this.performUpdate()}performUpdate(){if(!this.isUpdatePending)return;if(!this.hasUpdated){if(this.renderRoot??=this.createRenderRoot(),this._$Ep){for(let[i,r]of this._$Ep)this[i]=r;this._$Ep=void 0}let s=this.constructor.elementProperties;if(s.size>0)for(let[i,r]of s){let{wrapped:o}=r,c=this[i];o!==!0||this._$AL.has(i)||c===void 0||this.C(i,void 0,r,c)}}let n=!1,e=this._$AL;try{n=this.shouldUpdate(e),n?(this.willUpdate(e),this._$EO?.forEach(s=>s.hostUpdate?.()),this.update(e)):this._$EM()}catch(s){throw n=!1,this._$EM(),s}n&&this._$AE(e)}willUpdate(n){}_$AE(n){this._$EO?.forEach(e=>e.hostUpdated?.()),this.hasUpdated||(this.hasUpdated=!0,this.firstUpdated(n)),this.updated(n)}_$EM(){this._$AL=new Map,this.isUpdatePending=!1}get updateComplete(){return this.getUpdateComplete()}getUpdateComplete(){return this._$ES}shouldUpdate(n){return!0}update(n){this._$Eq&&=this._$Eq.forEach(e=>this._$ET(e,this[e])),this._$EM()}updated(n){}firstUpdated(n){}};b.elementStyles=[],b.shadowRootOptions={mode:"open"},b[U("elementProperties")]=new Map,b[U("finalized")]=new Map,At?.({ReactiveElement:b}),(W.reactiveElementVersions??=[]).push("2.1.2");var pe=globalThis,Pe=t=>t,F=pe.trustedTypes,Ne=F?F.createPolicy("lit-html",{createHTML:t=>t}):void 0,he="$lit$",x=`lit$${Math.random().toFixed(9).slice(2)}$`,fe="?"+x,kt=`<${fe}>`,C=document,M=()=>C.createComment(""),O=t=>t===null||typeof t!="object"&&typeof t!="function",me=Array.isArray,Je=t=>me(t)||typeof t?.[Symbol.iterator]=="function",ce=`[ 	
\f\r]`,L=/<(?:(!--|\/[^a-zA-Z])|(\/?[a-zA-Z][^>\s]*)|(\/?$))/g,Ue=/-->/g,Le=/>/g,E=RegExp(`>|${ce}(?:([^\\s"'>=/]+)(${ce}*=${ce}*(?:[^ 	
\f\r"'\`<>=]|("|')|))|$)`,"g"),Me=/'/g,Oe=/"/g,He=/^(?:script|style|textarea|title)$/i,ge=t=>(n,...e)=>({_$litType$:t,strings:n,values:e}),l=ge(1),Yt=ge(2),Gt=ge(3),v=Symbol.for("lit-noChange"),d=Symbol.for("lit-nothing"),De=new WeakMap,R=C.createTreeWalker(C,129);function Be(t,n){if(!me(t)||!t.hasOwnProperty("raw"))throw Error("invalid template strings array");return Ne!==void 0?Ne.createHTML(n):n}var Ie=(t,n)=>{let e=t.length-1,s=[],i,r=n===2?"<svg>":n===3?"<math>":"",o=L;for(let c=0;c<e;c++){let a=t[c],h,_,p=-1,m=0;for(;m<a.length&&(o.lastIndex=m,_=o.exec(a),_!==null);)m=o.lastIndex,o===L?_[1]==="!--"?o=Ue:_[1]!==void 0?o=Le:_[2]!==void 0?(He.test(_[2])&&(i=RegExp("</"+_[2],"g")),o=E):_[3]!==void 0&&(o=E):o===E?_[0]===">"?(o=i??L,p=-1):_[1]===void 0?p=-2:(p=o.lastIndex-_[2].length,h=_[1],o=_[3]===void 0?E:_[3]==='"'?Oe:Me):o===Oe||o===Me?o=E:o===Ue||o===Le?o=L:(o=E,i=void 0);let f=o===E&&t[c+1].startsWith("/>")?" ":"";r+=o===L?a+kt:p>=0?(s.push(h),a.slice(0,p)+he+a.slice(p)+x+f):a+x+(p===-2?c:f)}return[Be(t,r+(t[e]||"<?>")+(n===2?"</svg>":n===3?"</math>":"")),s]},D=class t{constructor({strings:n,_$litType$:e},s){let i;this.parts=[];let r=0,o=0,c=n.length-1,a=this.parts,[h,_]=Ie(n,e);if(this.el=t.createElement(h,s),R.currentNode=this.el.content,e===2||e===3){let p=this.el.content.firstChild;p.replaceWith(...p.childNodes)}for(;(i=R.nextNode())!==null&&a.length<c;){if(i.nodeType===1){if(i.hasAttributes())for(let p of i.getAttributeNames())if(p.endsWith(he)){let m=_[o++],f=i.getAttribute(p).split(x),$=/([.?@])?(.*)/.exec(m);a.push({type:1,index:r,name:$[2],strings:f,ctor:$[1]==="."?Y:$[1]==="?"?G:$[1]==="@"?Z:q}),i.removeAttribute(p)}else p.startsWith(x)&&(a.push({type:6,index:r}),i.removeAttribute(p));if(He.test(i.tagName)){let p=i.textContent.split(x),m=p.length-1;if(m>0){i.textContent=F?F.emptyScript:"";for(let f=0;f<m;f++)i.append(p[f],M()),R.nextNode(),a.push({type:2,index:++r});i.append(p[m],M())}}}else if(i.nodeType===8)if(i.data===fe)a.push({type:2,index:r});else{let p=-1;for(;(p=i.data.indexOf(x,p+1))!==-1;)a.push({type:7,index:r}),p+=x.length-1}r++}}static createElement(n,e){let s=C.createElement("template");return s.innerHTML=n,s}};function Q(t,n,e=t,s){if(n===v)return n;let i=s!==void 0?e._$Co?.[s]:e._$Cl,r=O(n)?void 0:n._$litDirective$;return i?.constructor!==r&&(i?._$AO?.(!1),r===void 0?i=void 0:(i=new r(t),i._$AT(t,e,s)),s!==void 0?(e._$Co??=[])[s]=i:e._$Cl=i),i!==void 0&&(n=Q(t,i._$AS(t,n.values),i,s)),n}var K=class{constructor(n,e){this._$AV=[],this._$AN=void 0,this._$AD=n,this._$AM=e}get parentNode(){return this._$AM.parentNode}get _$AU(){return this._$AM._$AU}u(n){let{el:{content:e},parts:s}=this._$AD,i=(n?.creationScope??C).importNode(e,!0);R.currentNode=i;let r=R.nextNode(),o=0,c=0,a=s[0];for(;a!==void 0;){if(o===a.index){let h;a.type===2?h=new T(r,r.nextSibling,this,n):a.type===1?h=new a.ctor(r,a.name,a.strings,this,n):a.type===6&&(h=new X(r,this,n)),this._$AV.push(h),a=s[++c]}o!==a?.index&&(r=R.nextNode(),o++)}return R.currentNode=C,i}p(n){let e=0;for(let s of this._$AV)s!==void 0&&(s.strings!==void 0?(s._$AI(n,s,e),e+=s.strings.length-2):s._$AI(n[e])),e++}},T=class t{get _$AU(){return this._$AM?._$AU??this._$Cv}constructor(n,e,s,i){this.type=2,this._$AH=d,this._$AN=void 0,this._$AA=n,this._$AB=e,this._$AM=s,this.options=i,this._$Cv=i?.isConnected??!0}get parentNode(){let n=this._$AA.parentNode,e=this._$AM;return e!==void 0&&n?.nodeType===11&&(n=e.parentNode),n}get startNode(){return this._$AA}get endNode(){return this._$AB}_$AI(n,e=this){n=Q(this,n,e),O(n)?n===d||n==null||n===""?(this._$AH!==d&&this._$AR(),this._$AH=d):n!==this._$AH&&n!==v&&this._(n):n._$litType$!==void 0?this.$(n):n.nodeType!==void 0?this.T(n):Je(n)?this.k(n):this._(n)}O(n){return this._$AA.parentNode.insertBefore(n,this._$AB)}T(n){this._$AH!==n&&(this._$AR(),this._$AH=this.O(n))}_(n){this._$AH!==d&&O(this._$AH)?this._$AA.nextSibling.data=n:this.T(C.createTextNode(n)),this._$AH=n}$(n){let{values:e,_$litType$:s}=n,i=typeof s=="number"?this._$AC(n):(s.el===void 0&&(s.el=D.createElement(Be(s.h,s.h[0]),this.options)),s);if(this._$AH?._$AD===i)this._$AH.p(e);else{let r=new K(i,this),o=r.u(this.options);r.p(e),this.T(o),this._$AH=r}}_$AC(n){let e=De.get(n.strings);return e===void 0&&De.set(n.strings,e=new D(n)),e}k(n){me(this._$AH)||(this._$AH=[],this._$AR());let e=this._$AH,s,i=0;for(let r of n)i===e.length?e.push(s=new t(this.O(M()),this.O(M()),this,this.options)):s=e[i],s._$AI(r),i++;i<e.length&&(this._$AR(s&&s._$AB.nextSibling,i),e.length=i)}_$AR(n=this._$AA.nextSibling,e){for(this._$AP?.(!1,!0,e);n!==this._$AB;){let s=Pe(n).nextSibling;Pe(n).remove(),n=s}}setConnected(n){this._$AM===void 0&&(this._$Cv=n,this._$AP?.(n))}},q=class{get tagName(){return this.element.tagName}get _$AU(){return this._$AM._$AU}constructor(n,e,s,i,r){this.type=1,this._$AH=d,this._$AN=void 0,this.element=n,this.name=e,this._$AM=i,this.options=r,s.length>2||s[0]!==""||s[1]!==""?(this._$AH=Array(s.length-1).fill(new String),this.strings=s):this._$AH=d}_$AI(n,e=this,s,i){let r=this.strings,o=!1;if(r===void 0)n=Q(this,n,e,0),o=!O(n)||n!==this._$AH&&n!==v,o&&(this._$AH=n);else{let c=n,a,h;for(n=r[0],a=0;a<r.length-1;a++)h=Q(this,c[s+a],e,a),h===v&&(h=this._$AH[a]),o||=!O(h)||h!==this._$AH[a],h===d?n=d:n!==d&&(n+=(h??"")+r[a+1]),this._$AH[a]=h}o&&!i&&this.j(n)}j(n){n===d?this.element.removeAttribute(this.name):this.element.setAttribute(this.name,n??"")}},Y=class extends q{constructor(){super(...arguments),this.type=3}j(n){this.element[this.name]=n===d?void 0:n}},G=class extends q{constructor(){super(...arguments),this.type=4}j(n){this.element.toggleAttribute(this.name,!!n&&n!==d)}},Z=class extends q{constructor(n,e,s,i,r){super(n,e,s,i,r),this.type=5}_$AI(n,e=this){if((n=Q(this,n,e,0)??d)===v)return;let s=this._$AH,i=n===d&&s!==d||n.capture!==s.capture||n.once!==s.once||n.passive!==s.passive,r=n!==d&&(s===d||i);i&&this.element.removeEventListener(this.name,this,s),r&&this.element.addEventListener(this.name,this,n),this._$AH=n}handleEvent(n){typeof this._$AH=="function"?this._$AH.call(this.options?.host??this.element,n):this._$AH.handleEvent(n)}},X=class{constructor(n,e,s){this.element=n,this.type=6,this._$AN=void 0,this._$AM=e,this.options=s}get _$AU(){return this._$AM._$AU}_$AI(n){Q(this,n)}},Ve={M:he,P:x,A:fe,C:1,L:Ie,R:K,D:Je,V:Q,I:T,H:q,N:G,U:Z,B:Y,F:X},St=pe.litHtmlPolyfillSupport;St?.(D,T),(pe.litHtmlVersions??=[]).push("3.3.3");var ze=(t,n,e)=>{let s=e?.renderBefore??n,i=s._$litPart$;if(i===void 0){let r=e?.renderBefore??null;s._$litPart$=i=new T(n.insertBefore(M(),r),r,void 0,e??{})}return i._$AI(t),i};var _e=globalThis,A=class extends b{constructor(){super(...arguments),this.renderOptions={host:this},this._$Do=void 0}createRenderRoot(){let n=super.createRenderRoot();return this.renderOptions.renderBefore??=n.firstChild,n}update(n){let e=this.render();this.hasUpdated||(this.renderOptions.isConnected=this.isConnected),super.update(n),this._$Do=ze(e,this.renderRoot,this.renderOptions)}connectedCallback(){super.connectedCallback(),this._$Do?.setConnected(!0)}disconnectedCallback(){super.disconnectedCallback(),this._$Do?.setConnected(!1)}render(){return v}};A._$litElement$=!0,A.finalized=!0,_e.litElementHydrateSupport?.({LitElement:A});var Et=_e.litElementPolyfillSupport;Et?.({LitElement:A});(_e.litElementVersions??=[]).push("4.2.2");var We={ATTRIBUTE:1,CHILD:2,PROPERTY:3,BOOLEAN_ATTRIBUTE:4,EVENT:5,ELEMENT:6},Fe=t=>(...n)=>({_$litDirective$:t,values:n}),j=class{constructor(n){}get _$AU(){return this._$AM._$AU}_$AT(n,e,s){this._$Ct=n,this._$AM=e,this._$Ci=s}_$AS(n,e){return this.update(n,e)}update(n,e){return this.render(...e)}};var{I:Rt}=Ve,Ke=t=>t;var Ye=()=>document.createComment(""),P=(t,n,e)=>{let s=t._$AA.parentNode,i=n===void 0?t._$AB:n._$AA;if(e===void 0){let r=s.insertBefore(Ye(),i),o=s.insertBefore(Ye(),i);e=new Rt(r,o,t,t.options)}else{let r=e._$AB.nextSibling,o=e._$AM,c=o!==t;if(c){let a;e._$AQ?.(t),e._$AM=t,e._$AP!==void 0&&(a=t._$AU)!==o._$AU&&e._$AP(a)}if(r!==i||c){let a=e._$AA;for(;a!==r;){let h=Ke(a).nextSibling;Ke(s).insertBefore(a,i),a=h}}}return e},k=(t,n,e=t)=>(t._$AI(n,e),t),Ct={},Ge=(t,n=Ct)=>t._$AH=n,Ze=t=>t._$AH,ee=t=>{t._$AR(),t._$AA.remove()};var Xe=(t,n,e)=>{let s=new Map;for(let i=n;i<=e;i++)s.set(t[i],i);return s},J=Fe(class extends j{constructor(t){if(super(t),t.type!==We.CHILD)throw Error("repeat() can only be used in text expressions")}dt(t,n,e){let s;e===void 0?e=n:n!==void 0&&(s=n);let i=[],r=[],o=0;for(let c of t)i[o]=s?s(c,o):o,r[o]=e(c,o),o++;return{values:r,keys:i}}render(t,n,e){return this.dt(t,n,e).values}update(t,[n,e,s]){let i=Ze(t),{values:r,keys:o}=this.dt(n,e,s);if(!Array.isArray(i))return this.ut=o,r;let c=this.ut??=[],a=[],h,_,p=0,m=i.length-1,f=0,$=r.length-1;for(;p<=m&&f<=$;)if(i[p]===null)p++;else if(i[m]===null)m--;else if(c[p]===o[f])a[f]=k(i[p],r[f]),p++,f++;else if(c[m]===o[$])a[$]=k(i[m],r[$]),m--,$--;else if(c[p]===o[$])a[$]=k(i[p],r[$]),P(t,a[$+1],i[p]),p++,$--;else if(c[m]===o[f])a[f]=k(i[m],r[f]),P(t,i[p],i[m]),m--,f++;else if(h===void 0&&(h=Xe(o,f,$),_=Xe(c,p,m)),h.has(c[p]))if(h.has(c[m])){let y=_.get(o[f]),oe=y!==void 0?i[y]:null;if(oe===null){let Se=P(t,i[p]);k(Se,r[f]),a[f]=Se}else a[f]=k(oe,r[f]),P(t,i[p],oe),i[y]=null;f++}else ee(i[m]),m--;else ee(i[p]),p++;for(;f<=$;){let y=P(t,a[$+1]);k(y,r[f]),a[f++]=y}for(;p<=m;){let y=i[p++];y!==null&&ee(y)}return this.ut=o,Ge(t,a),v}});import{api as H,gateway as te,installed as ne,navigate as se,place as je,readLater as xn,subscribe as et,times as B}from"/m/ui/client.js";function $e(t){return t==="."||t===".."?"~2E".repeat(t.length):encodeURIComponent(t).replace(/[!'()*~]/g,n=>`~${n.charCodeAt(0).toString(16).toUpperCase()}`).replace(/%/g,"~")}function tt(t,n,e=null){let s=`box/${t}/${$e(n)}`;return e?t==="preset"?`${s}:${$e(e)}`:t==="new"&&n==="helper"?`${s}/${$e(e)}`:s:s}var nt="no setup",we="setup",ye="Edit",st="Home doesn't list a setup a lane uses. To list one, set Listed to Yes in it.";function it(t){let n=t.preset??"",e=n.indexOf("."),s=e<0?"":n.slice(0,e),i=e<0?"":n.slice(e+1);return s!=="seat"&&s!=="project"||i===""?null:{where:n,route:tt(s==="seat"?"edit-seat":"edit-preset",i)}}var Qt=new Set(["done","failed","removed"]),qt=new Set(["launching","running"]);function w(t){return typeof t=="object"&&t!==null&&!Array.isArray(t)}function u(t){return typeof t=="string"?t:null}function S(t){return Array.isArray(t)?t.filter(n=>typeof n=="string"):[]}function g(t){return typeof t=="number"&&Number.isInteger(t)?t:null}function Tt(t){return typeof t=="number"&&Number.isFinite(t)?t:null}function be(t){return!w(t)||typeof t.code!="string"||typeof t.problem!="string"?null:{code:t.code,row:u(t.row),problem:t.problem,hint:u(t.hint)??""}}function Pt(t){return w(t)?{has_room:t.has_room===!0,wrap:t.wrap===!0,reason:u(t.reason)??"",why:u(t.why)??"",window:u(t.window),used_percent:Tt(t.used_percent),room_at:u(t.room_at),room_expected:u(t.room_expected),at:u(t.at)}:null}function Nt(t){return!w(t)||typeof t.name!="string"||typeof t.harness!="string"?null:{name:t.name,harness:t.harness,in_rotation:t.in_rotation!==!1,preset:u(t.preset),max_running:g(t.max_running)??1,running:g(t.running)??0,wall_clock_s:g(t.wall_clock_s)??14400,target:u(t.target)??"headless",accepts:Array.isArray(t.accepts)?S(t.accepts):null,has_rule:t.has_rule===!0,pulled:t.pulled===!0,answer:Pt(t.answer),refused:S(t.refused),warnings:S(t.warnings),wrap_marks_note:u(t.wrap_marks_note)}}function Ut(t,n){return t==="running"||t==="waiting"||t==="ended"?t:qt.has(n)?"running":Qt.has(n)?"ended":"waiting"}function Lt(t){if(!w(t)||typeof t.kind!="string"||typeof t.state!="string")return null;let n=w(t.owner)?t.owner:{},e=Array.isArray(t.copies)?t.copies:[];return{kind:t.kind,state:t.state,resolved:t.resolved===!0,owner:{name:u(n.name),state:u(n.state)},copies:e.flatMap(s=>w(s)&&typeof s.name=="string"&&typeof s.state=="string"?[{name:s.name,state:s.state}]:[])}}function Mt(t,n){return!w(t)||typeof t.job_id!="string"||typeof t.state!="string"||typeof t.harness!="string"?null:{seq:g(t.seq)??n+1,job_id:t.job_id,group:Ut(t.group,t.state),state:t.state,reason:u(t.reason),work:u(t.work)??"build",harness:t.harness,harnesses:Array.isArray(t.harnesses)?S(t.harnesses):null,summary:u(t.summary),cwd:u(t.cwd)??"",entry:u(t.entry),position:g(t.position),moved_first:t.moved_first===!0,model:u(t.model),run_harness:u(t.run_harness),since:u(t.since),ends_by:u(t.ends_by),bound_s:g(t.bound_s),bound_from:u(t.bound_from),request_id:u(t.request_id),session_id:u(t.session_id),ended_by_hand:t.ended_by_hand===!0,created_at:u(t.created_at)??"",updated_at:u(t.updated_at)??"",ended_at:u(t.ended_at),notices:Array.isArray(t.notices)?t.notices.map(Lt).filter(e=>e!==null):[],count:u(t.count),watcher:t.watcher===!0}}function Ot(t){if(!w(t))return null;let n={in_count:g(t.in_count),commands_max:g(t.commands_max),counted_waiting:g(t.counted_waiting),out:g(t.out),run_waits_max:g(t.run_waits_max),wanting_in:g(t.wanting_in),watchers:g(t.watchers),watchers_max:g(t.watchers_max)};return Object.values(n).some(e=>e===null)?null:n}function rt(t){if(!w(t))return null;let{state:n,detail:e}=t;if(e!=null&&typeof e!="string"||n!=="up"&&n!=="error")return null;if(n==="error")return{state:"error",detail:e??null,entries:[],presets_error:null,walked:0,jobs:[],counts:null};if(!Array.isArray(t.jobs))return null;let s=Array.isArray(t.entries)?t.entries.map(Nt).filter(r=>r!==null):[],i=t.jobs.map(Mt).filter(r=>r!==null);return{state:"up",detail:null,entries:s,presets_error:u(t.presets_error),walked:g(t.walked)??0,jobs:i,counts:Ot(t.counts)}}function Dt(t){return w(t)?{n:g(t.n),request_id:u(t.request_id),session_id:u(t.session_id),entry:u(t.entry),harness:u(t.harness),model:u(t.model),target:u(t.target),bound_s:g(t.bound_s),bound_from:u(t.bound_from),ends_by:u(t.ends_by),bound_words:u(t.bound_words),outcome:u(t.outcome),end_reason:u(t.end_reason),exit_status:u(t.exit_status),ended_by_hand:t.ended_by_hand===!0,run_log:u(t.run_log),handoff_path:u(t.handoff_path),handoff_first_line:u(t.handoff_first_line),handoff_note:u(t.handoff_note)}:null}function Jt(t){return!w(t)||typeof t.kind!="string"||typeof t.at!="string"?null:{id:g(t.id)??0,at:t.at,kind:t.kind,line:u(t.line)??"",detail:u(t.detail)??"{}"}}function ot(t){if(!w(t))return null;let{state:n,detail:e}=t;if(e!=null&&typeof e!="string"||n!=="up"&&n!=="error")return null;if(n==="error")return{state:"error",detail:e??null,item:null,refused:null};let s=be(t.refused),i=t.item;if(!w(i)||typeof i.job_id!="string"||typeof i.state!="string")return{state:"up",detail:null,item:null,refused:s};let r=Array.isArray(i.settings)?i.settings.filter(a=>w(a)&&typeof a.name=="string"&&typeof a.value=="string").map(a=>({name:a.name,value:a.value})):[],o=Array.isArray(i.runs)?i.runs.map(Dt).filter(a=>a!==null):[],c=Array.isArray(i.events)?i.events.map(Jt).filter(a=>a!==null):[];return{state:"up",detail:null,refused:s,item:{seq:g(i.seq)??0,job_id:i.job_id,state:i.state,reason:u(i.reason),work:u(i.work)??"build",harness:u(i.harness)??"any",harnesses:Array.isArray(i.harnesses)?S(i.harnesses):null,chain:u(i.chain)??i.job_id,notify:u(i.notify),cwd:u(i.cwd)??"",actor:u(i.actor)??"",entry:u(i.entry),created_at:u(i.created_at)??"",updated_at:u(i.updated_at)??"",ended_at:u(i.ended_at),position:g(i.position),walked:g(i.walked)??0,moved_first:i.moved_first===!0,first_rank:g(i.first_rank),wall_clock_note:u(i.wall_clock_note)??"",argv:Array.isArray(i.argv)?S(i.argv):null,settings:r,brief:u(i.brief),runs:o,events:c}}}function at(t){let n=[],e=[],s=[];for(let i of t)i.group==="running"?n.push(i):i.group==="ended"?s.push(i):e.push(i);return{running:n,waiting:e,ended:s}}function xe(t){return t>=3600&&t%3600===0?`${t/3600}h (${t} s)`:t>=60&&t%60===0?`${t/60}m (${t} s)`:`${t} s`}function lt(t,n){let e=I(t.ends_by,n),s=t.bound_s!==null?`${xe(t.bound_s)}${t.bound_from?` from ${t.bound_from}`:""}`:null;return e&&s?`ends by ${e} (${s})`:e?`ends by ${e}`:s?`wall clock ${s}`:""}function ut(t){let n=t.answer;if(n===null)return"unread";let e=n.has_room?n.why&&n.why!=="room"?`room · ${n.why}`:"room":`no room: ${n.why||n.reason}`,s=n.room_expected??n.room_at;return s&&(e+=`, room expected ${s}`,t.pulled||(e+=" (early clear shows after a run by hand)")),e}function ie(t){return t.harness==="command"?`command${t.summary?` · ${t.summary}`:""}`:t.harnesses&&t.harnesses.length>0?t.harnesses.join(", "):t.harness||"any"}function dt(t){if(t===null)return"";let n=[`${t.in_count} of ${t.commands_max} in the count`];return(t.run_waits_max>0||t.out>0)&&n.push(`${t.out} of ${t.run_waits_max} waiting runs`),(t.watchers_max>0||t.watchers>0)&&n.push(`${t.watchers} of ${t.watchers_max} watchers`),n.join(" · ")}function ct(t,n){return t.position===null?"no position":n>0?`position ${t.position} of ${n}`:`position ${t.position}`}function I(t,n){return t?n.moment(t.trim()):""}function ve(t,n){return n&&t.session_id&&t.harness&&t.harness!=="command"?{module:"sessions",route:[t.harness,t.session_id].map(encodeURIComponent).join("/"),label:"Open session"}:t.request_id?{module:"ui",route:`#launch-${encodeURIComponent(t.request_id)}`,label:"Open launch"}:null}function Ae(t){return t.route.startsWith("#")?`/m/${t.module}/${t.route}`:`/m/${t.module}/${t.route}`}function pt(t){return w(t)?{refused:be(t.refused),lines:S(t.lines)}:null}function ht(t){return!w(t)||typeof t.outcome!="string"?null:{refused:be(t.refused),outcome:t.outcome,enabled:typeof t.enabled=="boolean"?t.enabled:null,lines:S(t.lines)}}var Ht=3,Bt=1e3;function ft(t){return rt(t)}function It(t){return t===0?"no answer from the shell":t===200?"the launcher's page server sent an answer that can't be read":`the launcher's page server answered ${t}`}var Vt=t=>new Promise(n=>setTimeout(n,t)),re=class{constructor(n,e,s,{topic:i,wait:r=Vt}={}){this.value=null;this.failure=null;this.gone=!1;this.loading=!0;this.#s=null;this.#a=!1;this.#i=!1;this.#e=n,this.#r=e,this.#t=i??e,this.#n=s,this.#o=r}#e;#r;#t;#n;#o;#s;#a;#i;close(){this.#i=!0}refresh(){return this.#s?(this.#a=!0,this.#s):(this.#s=(async()=>{try{do this.#a=!1,await this.#l();while(this.#a&&!this.#i)}finally{this.#s=null}})(),this.#s)}topic(n){if(this.#i)return;let e=this.#t(n);if(e===null||this.value===null||this.failure!==null||this.gone){this.refresh();return}this.value=e,this.#n()}async#l(){let n=await this.#e();for(let s=0;n.status===503&&s<Ht&&!this.#i;s+=1){if(await this.#o(Bt),this.#i)return;n=await this.#e()}if(this.#i)return;this.loading=!1;let e=n.status===200?this.#r(n.data):null;e!==null?(this.value=e,this.failure=null,this.gone=!1):n.status===404?(this.gone=!0,this.failure=null):this.failure={status:n.status,why:It(n.status)},this.#n()}};var mt="moxi-launcher-queue";function gt(){return location.pathname.replace(/\/+$/,"")==="/m/ui/modules"}var ke=class extends A{constructor(){super(...arguments);this.open=!1;this.hasLimits=!1;this.openSeq=null;this.detail=null;this.tickBusy=!1;this.tickNote=null;this.tickError=!1;this.busySeq=null;this.actErrors=new Map;this.#e=null;this.#r=null;this.#t=!1;this.#n=0;this.#o=0;this.#s=()=>{document.visibilityState==="visible"&&this.#e?.refresh()}}static{this.styles=le`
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
  `}static{this.properties={open:{type:Boolean,reflect:!0},hasLimits:{state:!0},openSeq:{state:!0},detail:{state:!0},tickBusy:{state:!0},tickNote:{state:!0},tickError:{state:!0},busySeq:{state:!0},actErrors:{state:!0}}}#e;#r;#t;#n;#o;#s;connectedCallback(){if(super.connectedCallback(),te())return;let e=new re(()=>H("launcher","api/queue"),ft,()=>{this.requestUpdate(),this.#i()});this.#e=e,e.refresh().then(()=>{this.#e===e&&(this.#r=et("launcher","queue",s=>e.topic(s)))}),document.addEventListener("visibilitychange",this.#s)}disconnectedCallback(){super.disconnectedCallback(),this.#e?.close(),this.#e=null,this.#r?.(),this.#r=null,this.#n+=1,this.#t=!1,this.hasLimits=!1;let e=this.renderRoot.querySelector(".limits-host");e&&e.replaceChildren(),document.removeEventListener("visibilitychange",this.#s)}updated(e){if(super.updated(e),!te()){if(this.open&&!gt()&&!this.#t)this.#a();else if((!this.open||gt())&&this.#t){this.#n+=1,this.#t=!1,this.hasLimits=!1;let s=this.renderRoot.querySelector(".limits-host");s&&s.replaceChildren()}}}async#a(){let e=this.renderRoot.querySelector(".limits-host");if(e===null)return;this.#t=!0;let s=this.#n+=1;e.replaceChildren();let i=null;try{i=await je(e,"usage","limits")}catch{i=null}if(s!==this.#n||!this.isConnected){i?.remove();return}this.hasLimits=i!==null}#i(){if(this.openSeq===null)return;let s=(this.#e?.value?.state==="up"?this.#e.value.jobs:[]).find(i=>i.seq===this.openSeq);s!==void 0&&this.#p(s,{silent:!0})}#l(e){if(this.openSeq===e.seq){this.openSeq=null,this.detail=null,this.#o+=1;return}this.openSeq=e.seq,this.#p(e,{silent:!1})}async#p(e,{silent:s}){let i=this.#o+=1;(!s||this.detail?.seq!==e.seq)&&(this.detail={seq:e.seq,loading:!0,item:null,error:null});let r=`api/queue-job?job_id=${encodeURIComponent(e.job_id)}&seq=${encodeURIComponent(String(e.seq))}`,o=await H("launcher",r);if(i!==this.#o||!this.isConnected||this.openSeq!==e.seq)return;let c=o.status===200?ot(o.data):null;c===null?this.detail={seq:e.seq,loading:!1,item:null,error:`Could not read job details (${o.status||"no answer"}).`}:c.state==="error"?this.detail={seq:e.seq,loading:!1,item:null,error:c.detail??"Reading the queued job failed."}:c.refused!==null?this.detail={seq:e.seq,loading:!1,item:null,error:c.refused.problem}:this.detail={seq:e.seq,loading:!1,item:c.item,error:null}}#h(e,s){e.button!==0||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey||(e.preventDefault(),s.route.startsWith("#")?(se(s.module,""),location.hash=s.route):se(s.module,s.route))}async#f(){if(this.tickBusy)return;this.tickBusy=!0,this.tickNote=null,this.tickError=!1;let e=await H("launcher","api/queue-tick",{});if(!this.isConnected)return;this.tickBusy=!1;let s=e.status===200?ht(e.data):null;s===null?(this.tickError=!0,this.tickNote=`Tick failed (${e.status||"no answer"}).`):s.refused!==null?(this.tickError=!0,this.tickNote=s.refused.problem):(this.tickError=!1,this.tickNote=s.lines.join(" · ")||"ticked",this.#e?.refresh())}async#u(e,s){if(this.busySeq===e.seq)return;this.busySeq=e.seq;let i=new Map(this.actErrors);i.delete(e.seq),this.actErrors=i;let r=await H("launcher",`api/queue-${s}`,{job_id:e.job_id});if(!this.isConnected)return;this.busySeq=null;let o=r.status===200?pt(r.data):null;if(o===null){this.actErrors=new Map(this.actErrors).set(e.seq,`Could not ${s} ${e.job_id} (${r.status||"no answer"}).`);return}if(o.refused!==null){this.actErrors=new Map(this.actErrors).set(e.seq,o.refused.problem);return}this.#e?.refresh()}render(){if(te())return d;let e=this.#e,s=e?.value??null,i=s?.state==="up"?at(s.jobs):{running:[],waiting:[],ended:[]},r=i.running.length+i.waiting.length,o=s?.state==="up"?s.entries:[],c=s?.state==="up"?s.walked:0,a=d;e===null||e.loading&&s===null?a=l`<p class="dim">Reading the queue…</p>`:e.failure!==null?a=l`<p class="problem">The queue could not be read: ${e.failure.why}.</p>`:s?.state==="error"&&(a=l`<p class="problem">The queue could not be read: ${s.detail}</p>`);let h=s?.state==="up";return l`<div class="layout ${this.hasLimits?"with-limits":""}">
      <div class="main">
        <div class="head">
          <h2>Queue <span class="count">${r} waiting or running</span></h2>
          <button type="button" class="act" data-act="tick" ?disabled=${this.tickBusy}
              @click=${()=>{this.#f()}}>${this.tickBusy?"Ticking…":"Tick now"}</button>
        </div>
        ${this.tickNote?l`<p class="${this.tickError?"problem":"dim"} small" data-line="tick-result">${this.tickNote}</p>`:d}
        ${a}
        ${h?l`
          ${this.#m(o,s.presets_error)}
          ${this.#w(i.running,s.counts)}
          ${this.#b(i.waiting,c)}
          ${this.#v(i.ended)}
        `:d}
      </div>
      <aside class="limits" data-part="limits" ?hidden=${!this.hasLimits}>
        <div class="limits-host"></div>
      </aside>
    </div>`}#m(e,s){return l`<section class="group" data-section="entries">
      <h3>Rotation</h3>
      <p class="dim small" data-line="lanes-unlisted">${st}</p>
      ${s?l`<p class="problem" data-line="presets-error">presets.toml can't be read: ${s}</p>`:d}
      ${e.length===0?l`<p class="dim small" data-line="no-entries">No rotation entries configured.</p>`:l`<ul class="entries">${J(e,i=>i.name,i=>this.#g(i))}</ul>`}
    </section>`}#g(e){return l`<li data-entry=${e.name} data-harness=${e.harness}
        data-in-rotation=${String(e.in_rotation)}>
      <div class="entry-top">
        <span class="entry-name">${e.name}</span>
        <span class="dim">${e.harness}</span>
        <span class="badge ${e.in_rotation?"":"out"}" data-field="rotation">${e.in_rotation?"in rotation":"out of rotation"}</span>
        <span class="dim" data-field="running">running ${e.running} of ${e.max_running}</span>
        <span class="dim small" data-field="wall-clock">wall clock ${xe(e.wall_clock_s)}</span>
      </div>
      ${this.#_(e)}
      <p class="dim small" data-field="room">${ut(e)}</p>
      ${e.refused.map(s=>l`<p class="problem small" data-field="refused">refused: ${s}</p>`)}
      ${e.warnings.map(s=>l`<p class="warn small" data-field="warning">warning: ${s}</p>`)}
      ${e.wrap_marks_note?l`<p class="warn small" data-field="wrap-marks">${e.wrap_marks_note}</p>`:d}
    </li>`}#_(e){let s=it(e);return s===null?l`<p class="dim small" data-field="setup">${e.preset?`${we} ${e.preset}`:nt}</p>`:l`<p class="small" data-field="setup">${we} <span data-field="setup-name">${s.where}</span>
      <a href=${`/m/ui/${s.route}`} data-act="edit-setup" aria-label=${`${ye} ${s.where}`}
        @click=${i=>this.#$(i,s.route)}>${ye}</a></p>`}#$(e,s){e.button!==0||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey||(e.preventDefault(),se("ui",s))}#w(e,s){let i=ne("sessions"),r=dt(s);return l`<section class="group" data-section="running">
      <h3>Running${r?l`<span class="count" data-field="counts">${r}</span>`:d}</h3>
      ${e.length===0?l`<p class="dim small" data-line="no-running">No running jobs.</p>`:l`<ul>${J(e,o=>o.seq,o=>this.#y(o,i))}</ul>`}
    </section>`}#y(e,s){let i=this.openSeq===e.seq,r=ve({request_id:e.request_id,session_id:e.session_id,harness:e.run_harness??e.harness},s),o=e.harness!=="command"&&e.run_harness?e.run_harness:ie(e),c=I(e.since??e.updated_at,B),a=lt(e,B);return l`<li data-job=${e.job_id} data-seq=${String(e.seq)}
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
        ${r?l`<a data-link="session" href=${Ae(r)}
            @click=${h=>this.#h(h,r)}>${r.label}</a>`:d}
      </div>
      ${this.#d(e)}
      <code class="folder">${e.cwd}</code>
      ${i?this.#c(e,s):d}
    </li>`}#b(e,s){let i=ne("sessions");return l`<section class="group" data-section="waiting">
      <h3>Waiting</h3>
      ${e.length===0?l`<p class="dim small" data-line="no-waiting">No waiting jobs.</p>`:l`<ul>${J(e,r=>r.seq,r=>this.#x(r,s,i))}</ul>`}
    </section>`}#x(e,s,i){let r=this.openSeq===e.seq,o=ie(e),c=this.busySeq===e.seq,a=this.actErrors.get(e.seq)??null,h=e.state==="held";return l`<li data-job=${e.job_id} data-seq=${String(e.seq)}
        data-harness=${e.harness} data-state=${e.state}>
      <button type="button" class="toggle" aria-expanded=${String(r)}
          @click=${()=>this.#l(e)}>
        <span class="name">${e.job_id}</span>
        <span class="kind">${o}</span>
        <span class="state">${e.state}</span>
      </button>
      <div class="meta small dim" data-field="meta">
        ${e.moved_first?l`<span class="badge first" data-badge="first">first</span>`:d}
        <span data-field="position">${ct(e,s)}</span>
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
    </li>`}#v(e){let s=ne("sessions");return l`<section class="group" data-section="ended">
      <h3>Last ended</h3>
      ${e.length===0?l`<p class="dim small" data-line="no-ended">No ended jobs.</p>`:l`<ul>${J(e,i=>i.seq,i=>this.#A(i,s))}</ul>`}
    </section>`}#A(e,s){let i=this.openSeq===e.seq,r=ie(e),o=I(e.ended_at,B);return l`<li data-job=${e.job_id} data-seq=${String(e.seq)}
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
      ${i?this.#c(e,s):d}
    </li>`}#d(e){return e.notices.map(s=>{let i=s.owner.name?`owner ${s.owner.name} ${s.owner.state??s.state}`:`owner ${s.state}`,r=s.copies.map(o=>`${o.name} ${o.state}`).join(", ");return l`<p class="notice small" data-notice=${s.kind} data-resolved=${String(s.resolved)}>
        ${s.kind}: ${i}${r?`; copies ${r}`:""}; ${s.resolved?"resolved":"unresolved"}
      </p>`})}#c(e,s){let i=this.detail;if(i===null||i.seq!==e.seq||i.loading)return l`<div class="detail" data-detail=${e.job_id}><p class="dim">Reading job details…</p></div>`;if(i.error!==null)return l`<div class="detail" data-detail=${e.job_id}><p class="problem">${i.error}</p></div>`;let r=i.item;return r===null?l`<div class="detail" data-detail=${e.job_id}><p class="dim">Job details unavailable.</p></div>`:l`<div class="detail" data-detail=${r.job_id}>
      <div data-detail-part="settings">
        <h4>Settings</h4>
        <div class="kv">
          <div class="kv-row"><span class="kv-k">work</span><span class="kv-v">${r.work}</span></div>
          <div class="kv-row"><span class="kv-k">harness</span><span class="kv-v">${r.harnesses?r.harnesses.join(", "):r.harness}</span></div>
          <div class="kv-row"><span class="kv-k">chain</span><span class="kv-v">${r.chain}</span></div>
          <div class="kv-row"><span class="kv-k">notify</span><span class="kv-v">${r.notify??"none"}</span></div>
          <div class="kv-row"><span class="kv-k">folder</span><span class="kv-v"><code>${r.cwd}</code></span></div>
          <div class="kv-row"><span class="kv-k">added</span><span class="kv-v">${I(r.created_at,B)} by ${r.actor}</span></div>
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
        ${r.runs.length===0?l`<p class="dim small">No runs yet.</p>`:l`<ul class="sublist">${r.runs.map(o=>this.#k(o,s))}</ul>`}
      </div>
      <div data-detail-part="events">
        <h4>Events</h4>
        ${r.events.length===0?l`<p class="dim small">No events recorded.</p>`:l`<ul class="sublist">${r.events.map(o=>l`<li data-event=${o.kind}><code>${o.line}</code></li>`)}</ul>`}
      </div>
    </div>`}#k(e,s){let i=ve({request_id:e.request_id,session_id:e.session_id,harness:e.harness},s);return l`<li data-run=${e.n!==null?String(e.n):""}>
      <div class="meta small">
        <strong>run ${e.n??"?"}</strong>
        ${e.entry?l`<span>on ${e.entry}</span>`:d}
        ${e.harness?l`<span>${e.harness}</span>`:d}
        ${e.model?l`<span>model ${e.model}</span>`:d}
        ${e.outcome?l`<span>${e.outcome}${e.end_reason?` (${e.end_reason})`:""}</span>`:d}
        ${e.exit_status?l`<span>${e.exit_status}</span>`:d}
        ${i?l`<a href=${Ae(i)} @click=${r=>this.#h(r,i)}>${i.label}</a>`:d}
      </div>
      ${e.bound_words?l`<p class="dim small">${e.bound_words}</p>`:d}
      ${e.run_log?l`<p class="dim small">run log: <code>${e.run_log}</code></p>`:d}
      ${e.handoff_path?l`<p class="dim small" data-field="handoff">hand-off <code>${e.handoff_path}</code>: ${e.handoff_first_line??e.handoff_note??"none written"}</p>`:d}
    </li>`}};customElements.get(mt)||customElements.define(mt,ke);export{ke as LauncherQueue};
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
