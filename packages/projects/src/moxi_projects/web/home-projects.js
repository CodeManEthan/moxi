var Y=globalThis,Q=Y.ShadowRoot&&(Y.ShadyCSS===void 0||Y.ShadyCSS.nativeShadow)&&"adoptedStyleSheets"in Document.prototype&&"replace"in CSSStyleSheet.prototype,he=Symbol(),He=new WeakMap,F=class{constructor(t,n,r){if(this._$cssResult$=!0,r!==he)throw Error("CSSResult is not constructable. Use `unsafeCSS` or `css` instead.");this.cssText=t,this.t=n}get styleSheet(){let t=this.o,n=this.t;if(Q&&t===void 0){let r=n!==void 0&&n.length===1;r&&(t=He.get(n)),t===void 0&&((this.o=t=new CSSStyleSheet).replaceSync(this.cssText),r&&He.set(n,t))}return t}toString(){return this.cssText}},Fe=e=>new F(typeof e=="string"?e:e+"",void 0,he),R=(e,...t)=>{let n=e.length===1?e[0]:t.reduce((r,o,s)=>r+(i=>{if(i._$cssResult$===!0)return i.cssText;if(typeof i=="number")return i;throw Error("Value passed to 'css' function must be a 'css' function result: "+i+". Use 'unsafeCSS' to pass non-literal values, but take care to ensure page security.")})(o)+e[s+1],e[0]);return new F(n,e,he)},Ue=(e,t)=>{if(Q)e.adoptedStyleSheets=t.map(n=>n instanceof CSSStyleSheet?n:n.styleSheet);else for(let n of t){let r=document.createElement("style"),o=Y.litNonce;o!==void 0&&r.setAttribute("nonce",o),r.textContent=n.cssText,e.appendChild(r)}},ge=Q?e=>e:e=>e instanceof CSSStyleSheet?(t=>{let n="";for(let r of t.cssRules)n+=r.cssText;return Fe(n)})(e):e;var{is:en,defineProperty:tn,getOwnPropertyDescriptor:nn,getOwnPropertyNames:rn,getOwnPropertySymbols:on,getPrototypeOf:sn}=Object,J=globalThis,De=J.trustedTypes,ln=De?De.emptyScript:"",an=J.reactiveElementPolyfillSupport,U=(e,t)=>e,me={toAttribute(e,t){switch(t){case Boolean:e=e?ln:null;break;case Object:case Array:e=e==null?e:JSON.stringify(e)}return e},fromAttribute(e,t){let n=e;switch(t){case Boolean:n=e!==null;break;case Number:n=e===null?null:Number(e);break;case Object:case Array:try{n=JSON.parse(e)}catch{n=null}}return n}},Ke=(e,t)=>!en(e,t),Be={attribute:!0,type:String,converter:me,reflect:!1,useDefault:!1,hasChanged:Ke};Symbol.metadata??=Symbol("metadata"),J.litPropertyMetadata??=new WeakMap;var v=class extends HTMLElement{static addInitializer(t){this._$Ei(),(this.l??=[]).push(t)}static get observedAttributes(){return this.finalize(),this._$Eh&&[...this._$Eh.keys()]}static createProperty(t,n=Be){if(n.state&&(n.attribute=!1),this._$Ei(),this.prototype.hasOwnProperty(t)&&((n=Object.create(n)).wrapped=!0),this.elementProperties.set(t,n),!n.noAccessor){let r=Symbol(),o=this.getPropertyDescriptor(t,r,n);o!==void 0&&tn(this.prototype,t,o)}}static getPropertyDescriptor(t,n,r){let{get:o,set:s}=nn(this.prototype,t)??{get(){return this[n]},set(i){this[n]=i}};return{get:o,set(i){let a=o?.call(this);s?.call(this,i),this.requestUpdate(t,a,r)},configurable:!0,enumerable:!0}}static getPropertyOptions(t){return this.elementProperties.get(t)??Be}static _$Ei(){if(this.hasOwnProperty(U("elementProperties")))return;let t=sn(this);t.finalize(),t.l!==void 0&&(this.l=[...t.l]),this.elementProperties=new Map(t.elementProperties)}static finalize(){if(this.hasOwnProperty(U("finalized")))return;if(this.finalized=!0,this._$Ei(),this.hasOwnProperty(U("properties"))){let n=this.properties,r=[...rn(n),...on(n)];for(let o of r)this.createProperty(o,n[o])}let t=this[Symbol.metadata];if(t!==null){let n=litPropertyMetadata.get(t);if(n!==void 0)for(let[r,o]of n)this.elementProperties.set(r,o)}this._$Eh=new Map;for(let[n,r]of this.elementProperties){let o=this._$Eu(n,r);o!==void 0&&this._$Eh.set(o,n)}this.elementStyles=this.finalizeStyles(this.styles)}static finalizeStyles(t){let n=[];if(Array.isArray(t)){let r=new Set(t.flat(1/0).reverse());for(let o of r)n.unshift(ge(o))}else t!==void 0&&n.push(ge(t));return n}static _$Eu(t,n){let r=n.attribute;return r===!1?void 0:typeof r=="string"?r:typeof t=="string"?t.toLowerCase():void 0}constructor(){super(),this._$Ep=void 0,this.isUpdatePending=!1,this.hasUpdated=!1,this._$Em=null,this._$Ev()}_$Ev(){this._$ES=new Promise(t=>this.enableUpdating=t),this._$AL=new Map,this._$E_(),this.requestUpdate(),this.constructor.l?.forEach(t=>t(this))}addController(t){(this._$EO??=new Set).add(t),this.renderRoot!==void 0&&this.isConnected&&t.hostConnected?.()}removeController(t){this._$EO?.delete(t)}_$E_(){let t=new Map,n=this.constructor.elementProperties;for(let r of n.keys())this.hasOwnProperty(r)&&(t.set(r,this[r]),delete this[r]);t.size>0&&(this._$Ep=t)}createRenderRoot(){let t=this.shadowRoot??this.attachShadow(this.constructor.shadowRootOptions);return Ue(t,this.constructor.elementStyles),t}connectedCallback(){this.renderRoot??=this.createRenderRoot(),this.enableUpdating(!0),this._$EO?.forEach(t=>t.hostConnected?.())}enableUpdating(t){}disconnectedCallback(){this._$EO?.forEach(t=>t.hostDisconnected?.())}attributeChangedCallback(t,n,r){this._$AK(t,r)}_$ET(t,n){let r=this.constructor.elementProperties.get(t),o=this.constructor._$Eu(t,r);if(o!==void 0&&r.reflect===!0){let s=(r.converter?.toAttribute!==void 0?r.converter:me).toAttribute(n,r.type);this._$Em=t,s==null?this.removeAttribute(o):this.setAttribute(o,s),this._$Em=null}}_$AK(t,n){let r=this.constructor,o=r._$Eh.get(t);if(o!==void 0&&this._$Em!==o){let s=r.getPropertyOptions(o),i=typeof s.converter=="function"?{fromAttribute:s.converter}:s.converter?.fromAttribute!==void 0?s.converter:me;this._$Em=o;let a=i.fromAttribute(n,s.type);this[o]=a??this._$Ej?.get(o)??a,this._$Em=null}}requestUpdate(t,n,r,o=!1,s){if(t!==void 0){let i=this.constructor;if(o===!1&&(s=this[t]),r??=i.getPropertyOptions(t),!((r.hasChanged??Ke)(s,n)||r.useDefault&&r.reflect&&s===this._$Ej?.get(t)&&!this.hasAttribute(i._$Eu(t,r))))return;this.C(t,n,r)}this.isUpdatePending===!1&&(this._$ES=this._$EP())}C(t,n,{useDefault:r,reflect:o,wrapped:s},i){r&&!(this._$Ej??=new Map).has(t)&&(this._$Ej.set(t,i??n??this[t]),s!==!0||i!==void 0)||(this._$AL.has(t)||(this.hasUpdated||r||(n=void 0),this._$AL.set(t,n)),o===!0&&this._$Em!==t&&(this._$Eq??=new Set).add(t))}async _$EP(){this.isUpdatePending=!0;try{await this._$ES}catch(n){Promise.reject(n)}let t=this.scheduleUpdate();return t!=null&&await t,!this.isUpdatePending}scheduleUpdate(){return this.performUpdate()}performUpdate(){if(!this.isUpdatePending)return;if(!this.hasUpdated){if(this.renderRoot??=this.createRenderRoot(),this._$Ep){for(let[o,s]of this._$Ep)this[o]=s;this._$Ep=void 0}let r=this.constructor.elementProperties;if(r.size>0)for(let[o,s]of r){let{wrapped:i}=s,a=this[o];i!==!0||this._$AL.has(o)||a===void 0||this.C(o,void 0,s,a)}}let t=!1,n=this._$AL;try{t=this.shouldUpdate(n),t?(this.willUpdate(n),this._$EO?.forEach(r=>r.hostUpdate?.()),this.update(n)):this._$EM()}catch(r){throw t=!1,this._$EM(),r}t&&this._$AE(n)}willUpdate(t){}_$AE(t){this._$EO?.forEach(n=>n.hostUpdated?.()),this.hasUpdated||(this.hasUpdated=!0,this.firstUpdated(t)),this.updated(t)}_$EM(){this._$AL=new Map,this.isUpdatePending=!1}get updateComplete(){return this.getUpdateComplete()}getUpdateComplete(){return this._$ES}shouldUpdate(t){return!0}update(t){this._$Eq&&=this._$Eq.forEach(n=>this._$ET(n,this[n])),this._$EM()}updated(t){}firstUpdated(t){}};v.elementStyles=[],v.shadowRootOptions={mode:"open"},v[U("elementProperties")]=new Map,v[U("finalized")]=new Map,an?.({ReactiveElement:v}),(J.reactiveElementVersions??=[]).push("2.1.2");var be=globalThis,Ve=e=>e,X=be.trustedTypes,ze=X?X.createPolicy("lit-html",{createHTML:e=>e}):void 0,ye="$lit$",k=`lit$${Math.random().toFixed(9).slice(2)}$`,we="?"+k,un=`<${we}>`,T=document,B=()=>T.createComment(""),K=e=>e===null||typeof e!="object"&&typeof e!="function",ve=Array.isArray,Je=e=>ve(e)||typeof e?.[Symbol.iterator]=="function",xe=`[ 	
\f\r]`,D=/<(?:(!--|\/[^a-zA-Z])|(\/?[a-zA-Z][^>\s]*)|(\/?$))/g,We=/-->/g,Ge=/>/g,P=RegExp(`>|${xe}(?:([^\\s"'>=/]+)(${xe}*=${xe}*(?:[^ 	
\f\r"'\`<>=]|("|')|))|$)`,"g"),qe=/'/g,Ye=/"/g,Xe=/^(?:script|style|textarea|title)$/i,ke=e=>(t,...n)=>({_$litType$:e,strings:t,values:n}),p=ke(1),or=ke(2),sr=ke(3),x=Symbol.for("lit-noChange"),d=Symbol.for("lit-nothing"),Qe=new WeakMap,j=T.createTreeWalker(T,129);function Ze(e,t){if(!ve(e)||!e.hasOwnProperty("raw"))throw Error("invalid template strings array");return ze!==void 0?ze.createHTML(t):t}var et=(e,t)=>{let n=e.length-1,r=[],o,s=t===2?"<svg>":t===3?"<math>":"",i=D;for(let a=0;a<n;a++){let l=e[a],f,g,u=-1,h=0;for(;h<l.length&&(i.lastIndex=h,g=i.exec(l),g!==null);)h=i.lastIndex,i===D?g[1]==="!--"?i=We:g[1]!==void 0?i=Ge:g[2]!==void 0?(Xe.test(g[2])&&(o=RegExp("</"+g[2],"g")),i=P):g[3]!==void 0&&(i=P):i===P?g[0]===">"?(i=o??D,u=-1):g[1]===void 0?u=-2:(u=i.lastIndex-g[2].length,f=g[1],i=g[3]===void 0?P:g[3]==='"'?Ye:qe):i===Ye||i===qe?i=P:i===We||i===Ge?i=D:(i=P,o=void 0);let c=i===P&&e[a+1].startsWith("/>")?" ":"";s+=i===D?l+un:u>=0?(r.push(f),l.slice(0,u)+ye+l.slice(u)+k+c):l+k+(u===-2?a:c)}return[Ze(e,s+(e[n]||"<?>")+(t===2?"</svg>":t===3?"</math>":"")),r]},V=class e{constructor({strings:t,_$litType$:n},r){let o;this.parts=[];let s=0,i=0,a=t.length-1,l=this.parts,[f,g]=et(t,n);if(this.el=e.createElement(f,r),j.currentNode=this.el.content,n===2||n===3){let u=this.el.content.firstChild;u.replaceWith(...u.childNodes)}for(;(o=j.nextNode())!==null&&l.length<a;){if(o.nodeType===1){if(o.hasAttributes())for(let u of o.getAttributeNames())if(u.endsWith(ye)){let h=g[i++],c=o.getAttribute(u).split(k),m=/([.?@])?(.*)/.exec(h);l.push({type:1,index:s,name:m[2],strings:c,ctor:m[1]==="."?ee:m[1]==="?"?te:m[1]==="@"?ne:C}),o.removeAttribute(u)}else u.startsWith(k)&&(l.push({type:6,index:s}),o.removeAttribute(u));if(Xe.test(o.tagName)){let u=o.textContent.split(k),h=u.length-1;if(h>0){o.textContent=X?X.emptyScript:"";for(let c=0;c<h;c++)o.append(u[c],B()),j.nextNode(),l.push({type:2,index:++s});o.append(u[h],B())}}}else if(o.nodeType===8)if(o.data===we)l.push({type:2,index:s});else{let u=-1;for(;(u=o.data.indexOf(k,u+1))!==-1;)l.push({type:7,index:s}),u+=k.length-1}s++}}static createElement(t,n){let r=T.createElement("template");return r.innerHTML=t,r}};function L(e,t,n=e,r){if(t===x)return t;let o=r!==void 0?n._$Co?.[r]:n._$Cl,s=K(t)?void 0:t._$litDirective$;return o?.constructor!==s&&(o?._$AO?.(!1),s===void 0?o=void 0:(o=new s(e),o._$AT(e,n,r)),r!==void 0?(n._$Co??=[])[r]=o:n._$Cl=o),o!==void 0&&(t=L(e,o._$AS(e,t.values),o,r)),t}var Z=class{constructor(t,n){this._$AV=[],this._$AN=void 0,this._$AD=t,this._$AM=n}get parentNode(){return this._$AM.parentNode}get _$AU(){return this._$AM._$AU}u(t){let{el:{content:n},parts:r}=this._$AD,o=(t?.creationScope??T).importNode(n,!0);j.currentNode=o;let s=j.nextNode(),i=0,a=0,l=r[0];for(;l!==void 0;){if(i===l.index){let f;l.type===2?f=new O(s,s.nextSibling,this,t):l.type===1?f=new l.ctor(s,l.name,l.strings,this,t):l.type===6&&(f=new re(s,this,t)),this._$AV.push(f),l=r[++a]}i!==l?.index&&(s=j.nextNode(),i++)}return j.currentNode=T,o}p(t){let n=0;for(let r of this._$AV)r!==void 0&&(r.strings!==void 0?(r._$AI(t,r,n),n+=r.strings.length-2):r._$AI(t[n])),n++}},O=class e{get _$AU(){return this._$AM?._$AU??this._$Cv}constructor(t,n,r,o){this.type=2,this._$AH=d,this._$AN=void 0,this._$AA=t,this._$AB=n,this._$AM=r,this.options=o,this._$Cv=o?.isConnected??!0}get parentNode(){let t=this._$AA.parentNode,n=this._$AM;return n!==void 0&&t?.nodeType===11&&(t=n.parentNode),t}get startNode(){return this._$AA}get endNode(){return this._$AB}_$AI(t,n=this){t=L(this,t,n),K(t)?t===d||t==null||t===""?(this._$AH!==d&&this._$AR(),this._$AH=d):t!==this._$AH&&t!==x&&this._(t):t._$litType$!==void 0?this.$(t):t.nodeType!==void 0?this.T(t):Je(t)?this.k(t):this._(t)}O(t){return this._$AA.parentNode.insertBefore(t,this._$AB)}T(t){this._$AH!==t&&(this._$AR(),this._$AH=this.O(t))}_(t){this._$AH!==d&&K(this._$AH)?this._$AA.nextSibling.data=t:this.T(T.createTextNode(t)),this._$AH=t}$(t){let{values:n,_$litType$:r}=t,o=typeof r=="number"?this._$AC(t):(r.el===void 0&&(r.el=V.createElement(Ze(r.h,r.h[0]),this.options)),r);if(this._$AH?._$AD===o)this._$AH.p(n);else{let s=new Z(o,this),i=s.u(this.options);s.p(n),this.T(i),this._$AH=s}}_$AC(t){let n=Qe.get(t.strings);return n===void 0&&Qe.set(t.strings,n=new V(t)),n}k(t){ve(this._$AH)||(this._$AH=[],this._$AR());let n=this._$AH,r,o=0;for(let s of t)o===n.length?n.push(r=new e(this.O(B()),this.O(B()),this,this.options)):r=n[o],r._$AI(s),o++;o<n.length&&(this._$AR(r&&r._$AB.nextSibling,o),n.length=o)}_$AR(t=this._$AA.nextSibling,n){for(this._$AP?.(!1,!0,n);t!==this._$AB;){let r=Ve(t).nextSibling;Ve(t).remove(),t=r}}setConnected(t){this._$AM===void 0&&(this._$Cv=t,this._$AP?.(t))}},C=class{get tagName(){return this.element.tagName}get _$AU(){return this._$AM._$AU}constructor(t,n,r,o,s){this.type=1,this._$AH=d,this._$AN=void 0,this.element=t,this.name=n,this._$AM=o,this.options=s,r.length>2||r[0]!==""||r[1]!==""?(this._$AH=Array(r.length-1).fill(new String),this.strings=r):this._$AH=d}_$AI(t,n=this,r,o){let s=this.strings,i=!1;if(s===void 0)t=L(this,t,n,0),i=!K(t)||t!==this._$AH&&t!==x,i&&(this._$AH=t);else{let a=t,l,f;for(t=s[0],l=0;l<s.length-1;l++)f=L(this,a[r+l],n,l),f===x&&(f=this._$AH[l]),i||=!K(f)||f!==this._$AH[l],f===d?t=d:t!==d&&(t+=(f??"")+s[l+1]),this._$AH[l]=f}i&&!o&&this.j(t)}j(t){t===d?this.element.removeAttribute(this.name):this.element.setAttribute(this.name,t??"")}},ee=class extends C{constructor(){super(...arguments),this.type=3}j(t){this.element[this.name]=t===d?void 0:t}},te=class extends C{constructor(){super(...arguments),this.type=4}j(t){this.element.toggleAttribute(this.name,!!t&&t!==d)}},ne=class extends C{constructor(t,n,r,o,s){super(t,n,r,o,s),this.type=5}_$AI(t,n=this){if((t=L(this,t,n,0)??d)===x)return;let r=this._$AH,o=t===d&&r!==d||t.capture!==r.capture||t.once!==r.once||t.passive!==r.passive,s=t!==d&&(r===d||o);o&&this.element.removeEventListener(this.name,this,r),s&&this.element.addEventListener(this.name,this,t),this._$AH=t}handleEvent(t){typeof this._$AH=="function"?this._$AH.call(this.options?.host??this.element,t):this._$AH.handleEvent(t)}},re=class{constructor(t,n,r){this.element=t,this.type=6,this._$AN=void 0,this._$AM=n,this.options=r}get _$AU(){return this._$AM._$AU}_$AI(t){L(this,t)}},tt={M:ye,P:k,A:we,C:1,L:et,R:Z,D:Je,V:L,I:O,H:C,N:te,U:ne,B:ee,F:re},dn=be.litHtmlPolyfillSupport;dn?.(V,O),(be.litHtmlVersions??=[]).push("3.3.3");var nt=(e,t,n)=>{let r=n?.renderBefore??t,o=r._$litPart$;if(o===void 0){let s=n?.renderBefore??null;r._$litPart$=o=new O(t.insertBefore(B(),s),s,void 0,n??{})}return o._$AI(e),o};var $e=globalThis,y=class extends v{constructor(){super(...arguments),this.renderOptions={host:this},this._$Do=void 0}createRenderRoot(){let t=super.createRenderRoot();return this.renderOptions.renderBefore??=t.firstChild,t}update(t){let n=this.render();this.hasUpdated||(this.renderOptions.isConnected=this.isConnected),super.update(t),this._$Do=nt(n,this.renderRoot,this.renderOptions)}connectedCallback(){super.connectedCallback(),this._$Do?.setConnected(!0)}disconnectedCallback(){super.disconnectedCallback(),this._$Do?.setConnected(!1)}render(){return x}};y._$litElement$=!0,y.finalized=!0,$e.litElementHydrateSupport?.({LitElement:y});var cn=$e.litElementPolyfillSupport;cn?.({LitElement:y});($e.litElementVersions??=[]).push("4.2.2");var $={ATTRIBUTE:1,CHILD:2,PROPERTY:3,BOOLEAN_ATTRIBUTE:4,EVENT:5,ELEMENT:6},oe=e=>(...t)=>({_$litDirective$:e,values:t}),M=class{constructor(t){}get _$AU(){return this._$AM._$AU}_$AT(t,n,r){this._$Ct=t,this._$AM=n,this._$Ci=r}_$AS(t,n){return this.update(t,n)}update(t,n){return this.render(...n)}};var{I:pn}=tt,rt=e=>e;var st=e=>e.strings===void 0,ot=()=>document.createComment(""),N=(e,t,n)=>{let r=e._$AA.parentNode,o=t===void 0?e._$AB:t._$AA;if(n===void 0){let s=r.insertBefore(ot(),o),i=r.insertBefore(ot(),o);n=new pn(s,i,e,e.options)}else{let s=n._$AB.nextSibling,i=n._$AM,a=i!==e;if(a){let l;n._$AQ?.(e),n._$AM=e,n._$AP!==void 0&&(l=e._$AU)!==i._$AU&&n._$AP(l)}if(s!==o||a){let l=n._$AA;for(;l!==s;){let f=rt(l).nextSibling;rt(r).insertBefore(l,o),l=f}}}return n},E=(e,t,n=e)=>(e._$AI(t,n),e),fn={},se=(e,t=fn)=>e._$AH=t,it=e=>e._$AH,ie=e=>{e._$AR(),e._$AA.remove()};var lt=(e,t,n)=>{let r=new Map;for(let o=t;o<=n;o++)r.set(e[o],o);return r},at=oe(class extends M{constructor(e){if(super(e),e.type!==$.CHILD)throw Error("repeat() can only be used in text expressions")}dt(e,t,n){let r;n===void 0?n=t:t!==void 0&&(r=t);let o=[],s=[],i=0;for(let a of e)o[i]=r?r(a,i):i,s[i]=n(a,i),i++;return{values:s,keys:o}}render(e,t,n){return this.dt(e,t,n).values}update(e,[t,n,r]){let o=it(e),{values:s,keys:i}=this.dt(t,n,r);if(!Array.isArray(o))return this.ut=i,s;let a=this.ut??=[],l=[],f,g,u=0,h=o.length-1,c=0,m=s.length-1;for(;u<=h&&c<=m;)if(o[u]===null)u++;else if(o[h]===null)h--;else if(a[u]===i[c])l[c]=E(o[u],s[c]),u++,c++;else if(a[h]===i[m])l[m]=E(o[h],s[m]),h--,m--;else if(a[u]===i[m])l[m]=E(o[u],s[m]),N(e,l[m+1],o[u]),u++,m--;else if(a[h]===i[c])l[c]=E(o[h],s[c]),N(e,o[u],o[h]),h--,c++;else if(f===void 0&&(f=lt(i,c,m),g=lt(a,u,h)),f.has(a[u]))if(f.has(a[h])){let w=g.get(i[c]),fe=w!==void 0?o[w]:null;if(fe===null){let Ie=N(e,o[u]);E(Ie,s[c]),l[c]=Ie}else l[c]=E(fe,s[c]),N(e,o[u],fe),o[w]=null;c++}else ie(o[h]),h--;else ie(o[u]),u++;for(;c<=m;){let w=N(e,l[m+1]);E(w,s[c]),l[c++]=w}for(;u<=h;){let w=o[u++];w!==null&&ie(w)}return this.ut=i,se(e,l),x}});import{api as Jt,gateway as Vn,installed as zn,navigate as Xt,pins as Wn,times as Gn}from"/m/ui/client.js";var S=oe(class extends M{constructor(e){if(super(e),e.type!==$.PROPERTY&&e.type!==$.ATTRIBUTE&&e.type!==$.BOOLEAN_ATTRIBUTE)throw Error("The `live` directive is not allowed on child or event bindings");if(!st(e))throw Error("`live` bindings can only contain a single expression")}render(e){return e}update(e,[t]){if(t===x||t===d)return t;let n=e.element,r=e.name;if(e.type===$.PROPERTY){if(t===n[r])return x}else if(e.type===$.BOOLEAN_ATTRIBUTE){if(!!t===n.hasAttribute(r))return x}else if(e.type===$.ATTRIBUTE&&n.getAttribute(r)===t+"")return x;return se(e),t}});import{api as ce,installed as Bt,readLater as Cn}from"/m/ui/client.js";var hn=new Set(["up","gone","unknown"]),Ae=e=>typeof e=="object"&&e!==null&&!Array.isArray(e),ae=e=>typeof e=="string",le=e=>e===null||ae(e);function ut(e){if(!Array.isArray(e))return null;let t=[];for(let n of e){if(!Ae(n)||!ae(n.name)||!ae(n.path))return null;t.push({name:n.name,path:n.path})}return t}function dt(e){if(!Ae(e)||!Array.isArray(e.roots)||!le(e.note)||!le(e.path)||!le(e.root)||!le(e.problem)||typeof e.more!="number")return null;let t=[];for(let o of e.roots){if(!Ae(o)||!ae(o.path)||!hn.has(o.state))return null;t.push({path:o.path,state:o.state})}let n=ut(e.crumbs),r=ut(e.folders);return n===null||r===null?null:{roots:t,note:e.note,path:e.path,root:e.root,crumbs:n,folders:r,more:e.more,problem:e.problem}}function ct(e){return e===null?"api/browse":`api/browse?path=${encodeURIComponent(e)}`}var gn={up:"",gone:"isn't there",unknown:"can't be read"};function mn(e,t){return t>0?`${t} more ${t===1?"folder isn't":"folders aren't"} shown. Type the path to reach one.`:e===0?"No folders here.":""}function pt(e){return{roots:e.roots.length>1||e.roots.some(n=>n.state!=="up")?e.roots.map(n=>({path:n.path,words:gn[n.state],current:n.path===e.root})):[],crumbs:e.crumbs,folders:e.folders,listLine:e.problem===null&&e.path!==null?mn(e.folders.length,e.more):"",problem:e.problem,note:e.note,pick:e.problem===null?e.path:null}}var W="moxi-projects-changed";var xn=new Set(["git","dir","refuse"]),A=e=>typeof e=="object"&&e!==null&&!Array.isArray(e),b=e=>typeof e=="string",_e=e=>e===null||b(e);var z=e=>Array.isArray(e)&&e.every(b),ft=(e,t)=>Array.isArray(e)&&e.every(t);function ht(e){return A(e)&&b(e.key)&&b(e.root)&&b(e.kind)&&_e(e.lead)&&z(e.associated)&&z(e.agents)&&_e(e.notes_root)&&b(e.created)}function bn(e){return A(e)&&b(e.name)&&b(e.doc)&&b(e.module)&&b(e.mint)&&xn.has(e.mint)}function yn(e){return A(e)&&b(e.module)&&b(e.reason)}var gt=e=>({key:e.key,root:e.root,kind:e.kind,lead:e.lead,associated:[...e.associated],agents:[...e.agents],notes_root:e.notes_root,created:e.created});var wn=e=>e===null||typeof e=="boolean";function mt(e){if(!A(e)||!Array.isArray(e.projects)||!_e(e.home)||typeof e.notes_installed!="boolean")return null;let t=[];for(let n of e.projects){if(!A(n)||!ht(n)||!wn(n.exists))return null;t.push({...gt(n),exists:n.exists})}return{projects:t,home:e.home,notes_installed:e.notes_installed}}function xt(e){return!A(e)||!ft(e.found,bn)||!ft(e.broken,yn)?null:{found:e.found.map(({name:t,doc:n,module:r,mint:o})=>({name:t,doc:n,module:r,mint:o})),broken:e.broken.map(({module:t,reason:n})=>({module:t,reason:n}))}}function vn(e){return!A(e)||!ht(e.project)||!z(e.notes)?null:{project:gt(e.project),notes:[...e.notes]}}function bt(e){let t=vn(e);return t===null||!A(e)||!z(e.warnings)||!z(e.asked)?null:{...t,warnings:[...e.warnings],asked:[...e.asked]}}function G(e){if(!A(e))return null;for(let t of["refused","conflict","error"]){let n=e[t];if(b(n)&&n!=="")return n}return null}function kn(e){return e===0?"no answer from the shell":e===200?"projects' page server sent an answer that can't be read":`projects' page server answered ${e}`}var $n=e=>new Promise(t=>setTimeout(t,e)),I=class{constructor(t,n,r,{wait:o=$n}={}){this.value=null;this.failure=null;this.gone=!1;this.loading=!0;this.reading=!1;this.#t=null;this.#r=!1;this.#n=!1;this.#e=t,this.#i=n,this.#o=r,this.#s=o}#e;#i;#o;#s;#t;#r;#n;close(){this.#n=!0}refresh(){return this.#t?(this.#r=!0,this.#t):(this.reading=!0,this.#t=(async()=>{try{do this.#r=!1,await this.#l();while(this.#r&&!this.#n)}finally{this.#t=null,this.reading=!1,this.#n||this.#o()}})(),this.#t)}async#l(){let t=await this.#e();for(let r=0;t.status===503&&r<3&&!this.#n;r+=1){if(await this.#s(1e3),this.#n)return;t=await this.#e()}if(this.#n)return;this.loading=!1;let n=t.status===200?this.#i(t.data):null;n!==null?(this.value=n,this.failure=null,this.gone=!1):t.status===404?(this.gone=!0,this.failure=null):this.failure={status:t.status,why:kn(t.status),said:G(t.data)}}};var Ee="project";function kt(e){return e.said??e.why}function Se(e,t){return e.named===!0?{...e,root:t}:t.trim()===""?{...e,root:t,key:""}:{...e,root:t}}function $t(e,t){return e.named===!0?e:{...e,key:t.key??""}}function At(e,t){return{...e,key:t,named:!0}}function _t(e,t){return t!==null&&t.taken===!0&&t.key!==null&&e.key.trim().toLowerCase()===t.key.toLowerCase()?"That name is taken.":e.named!==!0&&e.key!==""?"Taken from the folder. Change it if you like.":""}function Et(e,t){let n=ue(e,t);return n===null||n.module==="projects"?null:"Leave it empty when the kind's module gives one."}function St(e,t){let n=(e?.found??[]).map(r=>r.name);return t&&n.includes(t)?t:n.includes(Ee)?Ee:n[0]??null}function ue(e,t){return e?.found.find(n=>n.name===t)??null}function Re(e,t){let n=ue(e,t);return n!==null&&n.mint!=="refuse"}function Rt(e,t){let n=ue(e,t)?.mint;return n==="git"?"Makes the directory, with any missing parents, and runs git init in it.":n==="dir"?"Makes the directory, with any missing parents; no git.":null}function Pt(e){return e.module==="projects"?e.name:`${e.name} (${e.module})`}function jt(e){return(e?.broken??[]).map(({module:t,reason:n})=>`${t}: ${n}`)}function Tt(e,{kinds:t,notes:n}){let r={key:e.key.trim()};return e.root!==""&&(r.root=e.root),e.kind!==""&&(r.kind=e.kind),e.lead.trim()!==""&&(r.lead=e.lead.trim()),n&&e.notesRoot!==""&&(r.notes_root=e.notesRoot),e.create&&Re(t,e.kind)&&(r.create=!0),r}var yt="No answer came back, so projects may have acted; the list has been read again.",_n="The directory may exist now. Adding again refuses if the first add finished, and makes the project in an empty directory left behind if it did not.",wt="projects' page server didn't get the request; nothing was done.";function vt(e){if(typeof e!="object"||e===null)return null;let t=e.error;return typeof t=="string"?t:null}function Lt(e,t,n){if(e===200){let r=n(t);return r!==null?{outcome:"done",value:r}:{outcome:"unknown",text:yt}}if(e>=400&&e<500)return{outcome:"refused",code:e,text:G(t)??`projects' page server refused it (${e})`};if(e===503)return vt(t)==="stopping"?{outcome:"refused",code:e,text:wt}:{outcome:"refused",code:e,text:"projects' page server was too busy to take it; try again"};if(e===502){let r=vt(t);if(r==="start"||r==="unreachable")return{outcome:"refused",code:e,text:wt}}return{outcome:"unknown",text:yt}}function Ct(e){return`Warning: ${e}`}function Ot(e){return`Not asked: ${e}`}function Mt(e,t){if(e.outcome==="done"){let{project:n,notes:r,warnings:o,asked:s}=e.value,i={tone:"ok",lines:[`Added ${n.key} at ${n.root}.`,...r,...s.map(Ot)]};return o.length?{...i,warnings:o.map(Ct)}:i}return e.outcome==="refused"?{tone:"error",lines:[e.text]}:{tone:"warn",lines:t?[e.text,_n]:[e.text]}}function Pe(e){return{key:"",root:"",named:!1,kind:e,lead:"",notesRoot:"",create:!1}}function je(e){return e.piece==="list"?"":e.piece==="add"?"add":`${e.piece}/${encodeURIComponent(e.key)}`}function Nt(e){return`/m/projects/${je(e)}`}function Ht(e,t){let n=e.toLowerCase().localeCompare(t.toLowerCase(),"en");return n!==0?n:e<t?-1:e>t?1:0}var Ce=250,Tn=e=>typeof e=="object"&&e!==null&&!Array.isArray(e),Te=e=>e===null||typeof e=="string",Le=e=>e===null||typeof e=="boolean",Ln=new Set(["root","inside","worktree",null]);function Ft(e){return!Tn(e)||!Te(e.path)||!Le(e.exists)||!Le(e.has_git)||!Te(e.project)||!Ln.has(e.how)||!Te(e.key)||!Le(e.taken)?null:{path:e.path,exists:e.exists,has_git:e.has_git,project:e.project,how:e.how,key:e.key,taken:e.taken}}function Ut(e){return`api/folder?path=${encodeURIComponent(e)}`}function Dt(e,t){return e!==null&&e.typed===t?e.answer:null}var de=R`
  :host { display: block; min-width: 0; color: var(--moxi-text); font-family: var(--moxi-font-sans); }
  * { box-sizing: border-box; outline-color: var(--moxi-accent); }
  p { margin: 0; overflow-wrap: anywhere; }
  code { font-family: var(--moxi-font-mono); font-size: var(--moxi-font-size-sm); overflow-wrap: anywhere; }
  .dim { color: var(--moxi-text-dim); font-size: var(--moxi-font-size-sm); }
  .ok { color: var(--moxi-ok); }
  .warn { color: var(--moxi-warn); }
  .problem { color: var(--moxi-error); }
  .placeholder { height: 1.4em; border-radius: var(--moxi-radius); background: var(--moxi-bg-sunken); }
  button, select, input { font: inherit; color: var(--moxi-text); max-width: 100%; }
  button { padding: 2px 10px; border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius);
           background: var(--moxi-bg-raised); cursor: pointer; }
  button.go { background: var(--moxi-accent); border-color: var(--moxi-accent); color: var(--moxi-bg); }
  button:hover:not(:disabled) { background: var(--moxi-bg-hover); }
  button.go:hover:not(:disabled) { background: var(--moxi-accent); }
  button:disabled, select:disabled, input:disabled { cursor: not-allowed; opacity: 0.6; }
  select, input[type=text] { min-width: 0; padding: 2px 6px; border: 1px solid var(--moxi-border-strong);
                             border-radius: var(--moxi-radius); background: var(--moxi-bg); }
  :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
`;var Kt="moxi-projects-add",On="moxi-projects-added",Mn="moxi-projects-add-cancel",Nn=[de,R`
  form { display: grid; gap: 14px; min-width: 0; padding: 16px 18px; border: 1px solid var(--moxi-border-strong);
         border-radius: var(--moxi-radius-lg); background: var(--moxi-bg); font-size: 14px; line-height: 1.45; }
  :host([bare]) form { padding: 0; border: 0; border-radius: 0; background: none; }
  h2 { margin: 0; font-size: 18px; font-weight: 600; }
  .fd { display: grid; gap: 6px; min-width: 0; }
  .lb { font-weight: 600; color: var(--moxi-text); }
  label.fld { display: grid; gap: 4px; min-width: 0; }
  label.fld > span { color: var(--moxi-text-dim); font-size: var(--moxi-font-size-sm); }
  .two { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
  @media (max-width: 520px) { .two { grid-template-columns: minmax(0, 1fr); } }
  label.rad { display: grid; grid-template-columns: 16px minmax(0, 1fr); gap: 2px 8px; align-content: start;
              padding: 10px 12px; border: 1px solid var(--moxi-border); border-radius: 8px;
              background: var(--moxi-bg-raised); cursor: pointer; min-width: 0; }
  label.rad.on { border-color: var(--moxi-accent); box-shadow: 0 0 0 1px var(--moxi-accent); }
  label.rad input { margin: 3px 0 0; accent-color: var(--moxi-accent); }
  label.rad b { font-weight: 600; }
  label.rad .sub { grid-column: 2; color: var(--moxi-text-dim); font-size: var(--moxi-font-size-sm);
                   overflow-wrap: anywhere; }
  input[type=text], select { width: 100%; min-height: 34px; padding: 6px 10px; }
  button.fold { display: flex; align-items: flex-start; gap: 10px; width: 100%; padding: 10px 0;
                border: 0; border-top: 1px solid var(--moxi-border); border-bottom: 1px solid var(--moxi-border);
                border-radius: 0; background: none; text-align: left; }
  button.fold:hover:not(:disabled) { background: none; }
  button.fold .chev { margin-top: 2px; color: var(--moxi-text-dim); transform: rotate(-90deg); }
  button.fold .chev.open { transform: none; }
  button.fold .ft { display: grid; gap: 2px; min-width: 0; }
  button.fold b { font-weight: 600; }
  .more { display: grid; gap: 10px; min-width: 0; }
  .bar { display: flex; flex-wrap: wrap; justify-content: flex-end; align-items: center; gap: 10px; }
  .bar button { min-height: 32px; padding: 4px 14px; font-weight: 600; }
  .bar button.go { color: var(--moxi-on-accent, var(--moxi-bg)); }
  .broken { padding-left: 8px; border-left: 3px solid var(--moxi-error); font-size: var(--moxi-font-size-sm); }
  .said { display: grid; gap: 2px; padding-left: 8px; border-left: 3px solid var(--moxi-border-strong); }
  .said.ok { border-left-color: var(--moxi-ok); color: var(--moxi-text); }
  .said.error { border-left-color: var(--moxi-error); color: var(--moxi-error); }
  .said.warn { border-left-color: var(--moxi-warn); color: var(--moxi-text); }
  .pick { display: flex; gap: 8px; min-width: 0; }
  .pick input { flex: 1 1 auto; min-width: 0; }
  .pick button { flex: none; min-height: 34px; padding: 4px 12px; }
  .browse { display: grid; gap: 8px; min-width: 0; padding: 10px 12px; border: 1px solid var(--moxi-border);
            border-radius: 8px; background: var(--moxi-bg-raised); }
  .browse .roots, .browse .crumbs { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 6px; min-width: 0; }
  .browse .roots button { padding: 2px 8px; font-size: var(--moxi-font-size-sm); overflow-wrap: anywhere; text-align: left; }
  .browse .roots button[aria-pressed="true"] { border-color: var(--moxi-selected); }
  .browse .crumbs button { padding: 0 4px; border: 0; background: none; color: var(--moxi-accent);
                           overflow-wrap: anywhere; text-align: left; }
  .browse .crumbs [aria-current] { font-weight: 600; overflow-wrap: anywhere; }
  .browse .crumbs .sep { color: var(--moxi-text-dim); }
  .browse ul { display: grid; gap: 2px; max-height: 240px; margin: 0; padding: 0; overflow-y: auto; list-style: none; }
  .browse li button { width: 100%; padding: 4px 8px; border-color: transparent; background: none; text-align: left;
                      overflow-wrap: anywhere; }
  .browse li button:hover:not(:disabled) { border-color: var(--moxi-border); }
  .browse p { margin: 0; }
`],Oe=class extends y{constructor(){super(...arguments);this.cancelable=!1;this.form=Pe("");this.moreOpen=!1;this.sending=!1;this.said=null;this.browseOpen=!1;this.browse=null;this.browseSaid=null;this.#e=0;this.#i=null;this.#o=null;this.#s=null;this.#t=null;this.#r=()=>{};this.#n=0;this.#l=()=>{document.visibilityState==="visible"&&this.#o?.refresh()};this.#p=()=>{if(this.browseOpen){this.#a();return}this.browseOpen=!0,this.browse=null,this.browseSaid=null,this.#c(null)};this.#y=n=>{n.key==="Escape"&&(n.preventDefault(),n.stopPropagation(),this.#a())};this.#m=n=>{let r=n.target.value;this.form=Se(this.form,r),this.#u(r,Ce)};this.#d=n=>{this.form=At(this.form,n.target.value)};this.#w=()=>{this.dispatchEvent(new Event(Mn,{bubbles:!0,composed:!0}))};this.#v=async n=>{if(n.preventDefault(),this.sending)return;let r=this.#o?.value??null,o=Tt(this.form,{kinds:r,notes:Bt("notes")}),s=o.create===!0;this.sending=!0,this.said=null;try{let i=await ce("projects","api/add",o),a=Lt(i.status,i.data,bt);this.said=Mt(a,s),a.outcome==="done"&&(this.#r(),this.#t=null,this.#s=null,this.form=Pe(this.form.kind),this.moreOpen=!1,this.dispatchEvent(new CustomEvent(On,{bubbles:!0,composed:!0,detail:{project:a.value.project,hasNotices:a.value.warnings.length>0||a.value.asked.length>0}}))),a.outcome!=="refused"&&document.dispatchEvent(new Event(W))}finally{this.sending=!1}}}static{this.styles=Nn}static{this.properties={cancelable:{type:Boolean},form:{state:!0},moreOpen:{state:!0},sending:{state:!0},said:{state:!0},browseOpen:{state:!0},browse:{state:!0},browseSaid:{state:!0}}}#e;#i;#o;#s;#t;#r;#n;#l;connectedCallback(){super.connectedCallback(),this.#n+=1,this.#i=this.getAttribute("kind")||null;let n=new I(()=>ce("projects","api/kinds"),xt,()=>{(this.form.kind===""||!n.value?.found.some(r=>r.name===this.form.kind))&&(this.form={...this.form,kind:St(n.value,this.#i)??""}),this.requestUpdate()});this.#o=n,n.refresh(),document.addEventListener("visibilitychange",this.#l)}disconnectedCallback(){super.disconnectedCallback(),this.#n+=1,this.#e+=1,this.#r(),this.#o?.close(),this.#o=null,document.removeEventListener("visibilitychange",this.#l)}focus(){this.renderRoot.querySelector('input[name="root"]')?.focus()}#u(n,r=Ce){if(this.#r(),n.trim()===""){this.#t=null,this.#s=null;return}this.#t=n,this.#r=Cn(()=>this.#h(n),r)}async#h(n){let r=this.#n,o;try{o=await ce("projects",Ut(n))}catch{o={status:0,data:null}}if(r!==this.#n||this.form.root!==n)return;this.#t=null;let s=o.status===200?Ft(o.data):null;s!==null&&(this.#s={typed:n,answer:s},this.form=$t(this.form,s)),this.requestUpdate()}render(){let n=this.#o;if(n===null||n.gone)return d;let r=n.value,o=this.form,s=Re(r,o.kind),i=Bt("notes"),a=jt(r),l=n.loading?"loading":r===null?"failed":"up",f=Dt(this.#s,o.root),g=_t(o,f),u=Et(r,o.kind),h=o.named!==!0&&this.#t!==null;return p`<form data-state=${l} @submit=${this.#v} aria-busy=${this.sending?"true":"false"}>
      <h2>Add a project</h2>
      ${l==="loading"?p`<div class="placeholder"></div>`:d}
      ${n.failure!==null?p`<p class="problem" data-line="failed">${kt(n.failure)}</p>`:d}
      ${a.map(c=>p`<p class="broken" data-line="broken">${c}</p>`)}
      <div class="fd">
        <label class="lb" for="add-root">Its folder</label>
        ${s?p`<div class="two" role="radiogroup" aria-label="Folder choice" data-part="create">
          <label class=${o.create?"rad":"rad on"}>
            <input type="radio" name="mode" value="existing" .checked=${S(!o.create)}
              @change=${()=>this.#x(!1)}>
            <b>One I already have</b>
            <span class="sub">Type its path.</span>
          </label>
          <label class=${o.create?"rad on":"rad"}>
            <input type="radio" name="mode" value="new" .checked=${S(o.create)}
              @change=${()=>this.#x(!0)}>
            <b>A new folder</b>
            <span class="sub">${Rt(r,o.kind)}</span>
          </label>
        </div>`:d}
        <div class="pick">
          <input id="add-root" type="text" name="root" autocomplete="off" spellcheck="false"
            .value=${S(o.root)} @input=${this.#m}>
          <button type="button" data-action="browse" aria-expanded=${this.browseOpen?"true":"false"}
            aria-controls="add-browse" @click=${this.#p}>Browse</button>
        </div>
        ${this.browseOpen?this.#g():d}
        ${u!==null?p`<p class="dim" data-line="folder-hint">${u}</p>`:d}
      </div>
      <div class="fd">
        <label class="lb" for="add-key">Name</label>
        <input id="add-key" type="text" name="key" required autocomplete="off" spellcheck="false"
          .value=${S(o.key)} @input=${this.#d}>
        ${g!==""?p`<p class="dim" data-line="name">${g}</p>`:d}
      </div>
      <button type="button" class="fold" data-action="more" aria-expanded=${this.moreOpen?"true":"false"}
        @click=${()=>{this.moreOpen=!this.moreOpen}}>
        <moxi-ui-icon name="chevron" class=${this.moreOpen?"chev open":"chev"}></moxi-ui-icon>
        <span class="ft">
          <b>More settings</b>
          <span class="dim">${i?"All optional: kind of project, lead agent, notes folder":"All optional: kind of project, lead agent"}</span>
        </span>
      </button>
      ${this.moreOpen?p`<div class="more" data-part="more">
        <label class="fld"><span>Kind</span>
          <select name="kind" .value=${S(o.kind)} @change=${this.#f("kind")} ?disabled=${r===null}>
            ${(r?.found??[]).map(c=>p`<option value=${c.name} title=${c.doc}
              ?selected=${c.name===o.kind}>${Pt(c)}</option>`)}
          </select></label>
        <label class="fld"><span>Lead agent (optional)</span>
          <input type="text" name="lead" autocomplete="off" spellcheck="false"
            .value=${S(o.lead)} @input=${this.#f("lead")}></label>
        ${i?p`<label class="fld"><span>Notes folder (optional)</span>
          <input type="text" name="notes_root" autocomplete="off" spellcheck="false"
            .value=${S(o.notesRoot)} @input=${this.#f("notesRoot")}></label>`:d}
      </div>`:d}
      <div class="bar">
        ${this.cancelable?p`<button type="button" data-action="cancel" ?disabled=${this.sending}
          @click=${this.#w}>Cancel</button>`:d}
        <button type="submit" class="go" ?disabled=${this.sending||r===null||h}>Add project</button>
      </div>
      ${this.said?p`<div class="said ${this.said.tone}" data-line="said" data-tone=${this.said.tone}
        role="status">${this.said.lines.map(c=>p`<p>${c}</p>`)}</div>`:d}
      ${this.said?.warnings?.length?p`<div class="said warn" data-line="warning" role="status">
        ${this.said.warnings.map(c=>p`<p>${c}</p>`)}</div>`:d}
    </form>`}#g(){let n=this.browse===null?null:pt(this.browse),r=n?.crumbs??[],o=r.length-1;return p`<div class="browse" id="add-browse" role="group" aria-label="Browse folders" data-part="browse"
      data-state=${n===null?this.browseSaid===null?"loading":"failed":"up"}
      @keydown=${this.#y}>
      ${n===null&&this.browseSaid===null?p`<p class="dim" data-line="reading">Reading…</p>`:d}
      ${n!==null&&n.roots.length?p`<div class="roots" data-part="roots" role="group" aria-label="Folders Browse lists">
        ${n.roots.map(s=>p`<button type="button" data-root=${s.path}
          aria-pressed=${s.current?"true":"false"} @click=${()=>this.#c(s.path)}>${s.path}${s.words!==""?p` <span class="dim">${s.words}</span>`:d}</button>`)}
      </div>`:d}
      ${r.length?p`<nav class="crumbs" aria-label="Folder path" data-part="crumbs">
        ${r.map((s,i)=>i===o?p`<span aria-current="location">${s.name}</span>`:p`<button type="button" data-path=${s.path} @click=${()=>this.#c(s.path)}>${s.name}</button>
            <span class="sep" aria-hidden="true">›</span>`)}
      </nav>`:d}
      ${n!==null&&n.folders.length?p`<ul aria-label="Folders" data-part="folders">
        ${n.folders.map(s=>p`<li><button type="button" data-folder=${s.path}
          @click=${()=>this.#c(s.path)}>${s.name}</button></li>`)}
      </ul>`:d}
      ${n!==null&&n.listLine!==""?p`<p class="dim" data-line="list">${n.listLine}</p>`:d}
      ${n?.problem?p`<p class="problem" data-line="problem" role="status">${n.problem}</p>`:d}
      ${this.browseSaid!==null?p`<p class="problem" data-line="refused" role="status">${this.browseSaid}</p>`:d}
      ${n?.note?p`<p class="dim" data-line="note">${n.note}</p>`:d}
      <div class="bar">
        <button type="button" data-action="browse-close" @click=${()=>this.#a()}>Close</button>
        ${n?.pick?p`<button type="button" class="go" data-action="use"
          @click=${s=>this.#b(s,n.pick)}>Use this folder</button>`:d}
      </div>
    </div>`}#p;async#c(n){let r=++this.#e,o;try{o=await ce("projects",ct(n))}catch{o={status:0,data:null}}if(r!==this.#e||!this.browseOpen)return;let s=o.status===200?dt(o.data):null;s!==null?(this.browse=s,this.browseSaid=null):this.browseSaid=o.status>=400&&o.status<500?G(o.data)??`projects' page server refused it (${o.status})`:"Browse couldn't read the folders right now.",await this.updateComplete;let i=this.renderRoot.querySelector('[data-part="browse"]');(i?.querySelector('[data-part="folders"] button')??i?.querySelector('[data-action="use"]')??i?.querySelector("button"))?.focus()}#a(){this.#e+=1,this.browseOpen=!1,this.updateComplete.then(()=>{this.renderRoot.querySelector('[data-action="browse"]')?.focus()})}#b(n,r){n.preventDefault(),this.form={...Se(this.form,r),create:!1},this.#u(r,0),this.#a()}#y;#m;#d;#f(n){return r=>{let o=r.target.value;this.form={...this.form,[n]:o}}}#x(n){this.form={...this.form,create:n}}#w;#v};customElements.get(Kt)||customElements.define(Kt,Oe);var In=220,Vt=10,Hn=4,Fn=6,zt="api/running",Wt="api/launches?limit=200",H=e=>typeof e=="object"&&e!==null&&!Array.isArray(e);function pe(e){if(!Number.isFinite(e)||e<=0)return Hn;let t=Math.floor((e+Vt)/(In+Vt));return Math.max(1,Math.min(Fn,t))}function _(e){if(typeof e!="string"||e.trim()==="")return null;let t=Date.parse(e);return Number.isFinite(t)?t/1e3:null}function q(e,t){let n=_(e),r=_(t);return n!==null&&r!==null?r>n?t:e:n!==null?e:r!==null?t:null}function Gt(e){if(!H(e)||e.state!=="up"||!Array.isArray(e.sessions))return null;let t=new Map;for(let n of e.sessions){if(!H(n)||!H(n.where))continue;let r=n.where.project_key;if(typeof r!="string"||r.trim()==="")continue;let o=r.toLowerCase(),s=H(n.activity)&&typeof n.activity.at=="string"?n.activity.at:null,i=typeof n.started_at=="string"?n.started_at:null,a=q(s,i),l=t.get(o);l===void 0?t.set(o,{running:1,lastUsed:a}):t.set(o,{running:l.running+1,lastUsed:q(l.lastUsed,a)})}return t}function qt(e){if(!H(e)||e.state!=="up"||!Array.isArray(e.launches))return null;let t=new Map;for(let n of e.launches){if(!H(n)||n.state==="failed")continue;let r=n.project_key,o=n.created_at;if(typeof r!="string"||r.trim()===""||typeof o!="string"||_(o)===null)continue;let s=r.toLowerCase(),i=q(t.get(s),o);i!==null&&t.set(s,i)}return t}function Yt(e,t,n){return t===null&&n===null?[...e]:e.map(r=>{let o=r.key.toLowerCase(),s=t?.get(o),i=n?.get(o)??null,a=q(q(s?.lastUsed,i),r.lastUsed),l=s?.running??r.running;return{...r,...a!==null?{lastUsed:a}:{},...l!==void 0?{running:l}:{}}})}function Un(e){let t=[_(e.lastUsed),_(e.updated),_(e.created)].filter(n=>n!==null);return t.length>0?Math.max(...t):null}function Dn(e){return`All ${e} ${e===1?"project":"projects"}`}function Bn(e,{now:t,times:n}){let r=e.map(o=>{let s=typeof o.running=="number"&&o.running>0?Math.floor(o.running):0,i=_(o.lastUsed),a=_(o.updated),l=_(o.created),f=a!==null&&l!==null?Math.max(a,l):a??l,g=Un(o),u="";s>0?u=`${s} running`:i!==null&&(f===null||i>=f)?u=`last used ${n.date(i,{now:t})}`:f!==null&&(u=a!==null&&(l===null||a>l&&n.day(a)!==n.day(l))?`changed ${n.date(a,{now:t})}`:`added ${n.date(l,{now:t})}`);let h={piece:"open",key:o.key};return{key:o.key,route:je(h),href:Nt(h),meta:u,running:s,epoch:g}});return r.sort((o,s)=>o.running!==s.running?s.running-o.running:o.epoch!==null&&s.epoch!==null&&o.epoch!==s.epoch?s.epoch-o.epoch:o.epoch===null!=(s.epoch===null)?o.epoch===null?1:-1:Ht(o.key,s.key)),r}var Me="project";function Kn(e,t){let n=new Map(e.map(i=>[i.key,i])),o=[...new Set(t.filter(i=>i.kind===Me).map(i=>i.key))].flatMap(i=>{let a=n.get(i);return a===void 0?[]:[a]}),s=new Set(o);return[...o,...e.filter(i=>!s.has(i))]}function Qt(e,t,n,r=[]){let o=pe(t),s=Kn(Bn(e,n),r);return{total:e.length,columns:o,tiles:s.slice(0,o),allLabel:Dn(e.length)}}var Zt="moxi-projects-home-projects",qn="moxi-home-row",Yn=500,Qn=[de,R`
  :host { display: block; min-width: 0; font-size: 14px; line-height: 1.45; }
  .sh { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 12px; margin: 0 0 8px; min-height: 30px; }
  .sh h2 { margin: 0; font-size: 15px; font-weight: 600; }
  .sp { flex: 1 1 auto; }
  a.lk { color: var(--moxi-accent); font-size: 13px; font-weight: 600; text-decoration: none; white-space: nowrap; }
  a.lk:hover { text-decoration: underline; }
  button.bt { display: inline-flex; align-items: center; justify-content: center; gap: 6px; min-height: 30px;
              padding: 3px 12px; border: 1px solid var(--moxi-border-strong); border-radius: 6px;
              background: var(--moxi-bg-raised); color: var(--moxi-text); font-size: 13px; font-weight: 600;
              white-space: nowrap; flex: none; }
  button.bt:hover:not(:disabled) { background: var(--moxi-bg-hover); }
  .pjs { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; }
  .pjs[data-cols="1"] { grid-template-columns: repeat(1, minmax(0, 1fr)); }
  .pjs[data-cols="2"] { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .pjs[data-cols="3"] { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .pjs[data-cols="4"] { grid-template-columns: repeat(4, minmax(0, 1fr)); }
  .pjs[data-cols="5"] { grid-template-columns: repeat(5, minmax(0, 1fr)); }
  .pjs[data-cols="6"] { grid-template-columns: repeat(6, minmax(0, 1fr)); }
  a.pj { display: flex; align-items: center; flex-wrap: wrap; gap: 4px 10px; min-width: 0; min-height: 44px;
         padding: 10px 12px; border: 1px solid var(--moxi-border); border-radius: 10px;
         background: var(--moxi-bg-raised); color: var(--moxi-text); text-decoration: none; }
  a.pj:hover { border-color: var(--moxi-border-strong); background: var(--moxi-bg-hover); }
  a.pj moxi-ui-icon { color: var(--moxi-text-dim); flex: none; }
  a.pj .name { font-size: 14.5px; font-weight: 600; min-width: 0; overflow-wrap: anywhere; }
  a.pj .meta { margin-left: auto; color: var(--moxi-text-dim); font-size: 13px; overflow-wrap: anywhere; }
  .empty { display: flex; align-items: center; flex-wrap: wrap; gap: 12px 14px; padding: 16px 18px;
           border-radius: 10px; background: var(--moxi-bg-sunken); }
  .empty .ri { display: grid; place-items: center; width: 40px; height: 40px; flex: none;
               border: 1px solid var(--moxi-border); border-radius: 50%; color: var(--moxi-text-dim); }
  .empty p { flex: 1 1 200px; min-width: 0; margin: 0; }
  .empty p b { font-weight: 600; }
  dialog.dlg { margin: 72px auto auto; padding: 0; border: 0; background: transparent;
               width: 560px; max-width: calc(100vw - 24px); max-height: calc(100vh - 96px);
               overflow: visible; color: var(--moxi-text); }
  dialog.dlg::backdrop { background: rgb(0 0 0 / 0.42); /* colour-fixed: it darkens whatever lies beneath */ }
  .dlg-box { background: var(--moxi-bg); border: 1px solid var(--moxi-border-strong);
             border-radius: 12px; max-height: calc(100vh - 96px); overflow: auto;
             box-shadow: 0 24px 60px rgb(0 0 0 / 0.35); /* colour-fixed: dialog elevation shadow */
             padding: 20px 22px 18px; }
`];function Jn(e){return e.tabIndex<0?!1:e instanceof HTMLButtonElement||e instanceof HTMLInputElement||e instanceof HTMLSelectElement||e instanceof HTMLTextAreaElement?!e.disabled&&(e instanceof HTMLInputElement?e.type!=="hidden":!0):e instanceof HTMLAnchorElement?e.hasAttribute("href"):e.hasAttribute("tabindex")}function Xn(e){let t=[],n=new Map,r=o=>{for(let s of o.children){let i=s;if(i.hasAttribute("hidden")||i.getAttribute("aria-hidden")==="true")continue;let a=getComputedStyle(i);if(!(a.display==="none"||a.visibility==="hidden")){if(i.shadowRoot!==null&&r(i.shadowRoot),i instanceof HTMLInputElement&&i.type==="radio"&&i.name!==""){if(!i.disabled&&i.tabIndex>=0){let l=n.get(i.name);l===void 0?(n.set(i.name,[i]),t.push(i)):l.push(i)}continue}Jn(i)&&t.push(i),r(i)}}};return r(e),t.map(o=>o instanceof HTMLInputElement&&o.type==="radio"&&o.name!==""?n.get(o.name)?.find(i=>i.checked)??o:o)}function Zn(){let e=document.activeElement;for(;e!==null&&e.shadowRoot!==null&&e.shadowRoot.activeElement!==null;)e=e.shadowRoot.activeElement;return e}var Ne=class extends y{constructor(){super(...arguments);this.dialogOpen=!1;this.widthPx=0;this.pinned=null;this.drawn=!1;this.#e=null;this.#i=null;this.#o=null;this.#s=!1;this.#t=!1;this.#r=null;this.#n=null;this.#l=null;this.#h=()=>{this.#e?.refresh(),this.#p()};this.#g=()=>{document.visibilityState==="visible"&&(this.#e?.refresh(),this.#p())};this.#b=n=>{n.button!==0||n.metaKey||n.ctrlKey||n.shiftKey||n.altKey||(n.preventDefault(),Xt("projects",""))};this.#m=n=>{this.#n=n.currentTarget,this.dialogOpen=!0,this.updateComplete.then(()=>{let r=this.renderRoot.querySelector("dialog.dlg");r!==null&&!r.open&&r.showModal(),this.renderRoot.querySelector("moxi-projects-add")?.focus()})};this.#d=()=>{let n=this.renderRoot.querySelector("dialog.dlg");n!==null&&n.open&&n.close(),this.dialogOpen=!1;let r=this.#n;this.#n=null,r!==null&&r.isConnected&&r.focus()};this.#f=n=>{n.detail?.hasNotices!==!0&&this.#d()};this.#x=n=>{n.target===n.currentTarget&&this.#d()};this.#w=n=>{n.preventDefault(),this.#d()};this.#v=n=>{if(n.key==="Escape"){n.preventDefault(),n.stopPropagation(),this.#d();return}if(n.key!=="Tab"||n.altKey||n.ctrlKey||n.metaKey)return;let r=n.currentTarget,o=Xn(r);if(o.length===0)return;let s=Zn(),i=s instanceof HTMLElement?o.indexOf(s):-1;n.shiftKey?i<=0&&(n.preventDefault(),o[o.length-1].focus()):(i===-1||i>=o.length-1)&&(n.preventDefault(),o[0].focus())}}static{this.styles=Qn}static{this.properties={dialogOpen:{state:!0},widthPx:{state:!0},pinned:{state:!0},drawn:{state:!0}}}#e;#i;#o;#s;#t;#r;#n;#l;#u;#h;#g;connectedCallback(){super.connectedCallback(),this.#e=new I(()=>Jt("projects","api/projects"),mt,()=>this.#c()),this.#e.refresh(),this.#p(),this.#l=Wn(n=>{this.pinned=n.filter(r=>r.kind===Me),this.drawn=!0}),document.addEventListener(W,this.#h),document.addEventListener("visibilitychange",this.#g),typeof ResizeObserver<"u"&&(this.#r=new ResizeObserver(n=>{let r=n[0]?.contentRect.width??0;r>0&&pe(r)!==pe(this.widthPx)?this.widthPx=r:this.widthPx===0&&r>0&&(this.widthPx=r)}),this.#r.observe(this))}disconnectedCallback(){super.disconnectedCallback(),this.#e?.close(),this.#e=null,this.#l?.(),this.#l=null,clearTimeout(this.#u),this.#u=void 0,this.#r?.disconnect(),this.#r=null,document.removeEventListener(W,this.#h),document.removeEventListener("visibilitychange",this.#g)}async#p(){if(zn("launcher")){if(this.#s){this.#t=!0;return}this.#s=!0;try{do{this.#t=!1;let n=s=>Jt("launcher",s).catch(()=>({status:0,data:null})),[r,o]=await Promise.all([n(zt),Vn()?Promise.resolve(null):n(Wt)]);if(!this.isConnected)return;this.#i=r.status===200?Gt(r.data):null,this.#o=o!==null&&o.status===200?qt(o.data):null,this.requestUpdate()}while(this.#t)}finally{this.#s=!1}}}#c(){let n=this.#e;n!==null&&(n.gone?this.#a(null):n.failure!==null?this.#a({parts:[],unread:!0}):n.value!==null&&this.#a({parts:[]}),n.value!==null&&!this.drawn&&this.#u===void 0&&(this.#u=setTimeout(()=>{this.drawn=!0},Yn)),this.requestUpdate())}update(n){let r=this.renderRoot,o=r?.activeElement instanceof HTMLElement?r.activeElement:null;super.update(n),o!==null&&o.isConnected&&r?.activeElement!==o&&o.focus({preventScroll:!0})}#a(n){this.dispatchEvent(new CustomEvent(qn,{bubbles:!0,composed:!0,detail:n}))}#b;#y(n,r){n.button!==0||n.metaKey||n.ctrlKey||n.shiftKey||n.altKey||(n.preventDefault(),Xt("projects",r))}#m;#d;#f;#x;#w;#v;render(){let n=this.#e;if(n===null||n.gone)return d;if(n.loading&&n.value===null)return d;if(n.value!==null&&!this.drawn)return d;if(n.value===null)return p`<div class="sh"><h2>Projects</h2></div>
        <p class="dim" data-line="failed">Projects couldn't be read right now.</p>`;let r=Yt(n.value.projects,this.#i,this.#o),o=this.widthPx>0?this.widthPx:this.getBoundingClientRect().width,s=Qt(r,o,{now:Date.now()/1e3,times:Gn},this.pinned??[]);return p`${r.length===0?this.#k():this.#$(s)}
      ${this.dialogOpen?this.#A():d}`}#k(){return p`<div class="sh"><h2>Projects</h2></div>
      <div class="empty" data-part="empty">
        <span class="ri"><moxi-ui-icon name="project"></moxi-ui-icon></span>
        <p><b>No projects yet</b><br>
          <span class="dim">Add a folder you work in, and you can start sessions in it from here.</span></p>
        <button type="button" class="bt" data-action="add" @click=${this.#m}>
          <moxi-ui-icon name="add"></moxi-ui-icon>Add project
        </button>
      </div>`}#$(n){return p`<div class="sh">
        <h2>Projects</h2>
        <a class="lk" data-action="all" href="/m/projects/" @click=${this.#b}>${n.allLabel}</a>
        <span class="sp"></span>
        <button type="button" class="bt" data-action="add" @click=${this.#m}>
          <moxi-ui-icon name="add"></moxi-ui-icon>Add project
        </button>
      </div>
      <div class="pjs" data-part="tiles" data-cols=${String(n.columns)}>
        ${at(n.tiles,r=>r.key,r=>p`<a class="pj" data-project=${r.key} href=${r.href}
          @click=${o=>this.#y(o,r.route)}>
          <moxi-ui-icon name="project"></moxi-ui-icon>
          <span class="name">${r.key}</span>
          ${r.meta!==""?p`<span class="meta">${r.meta}</span>`:d}
        </a>`)}
      </div>`}#A(){return p`<dialog class="dlg" data-part="add-dialog" aria-label="Add a project"
      @click=${this.#x} @cancel=${this.#w} @keydown=${this.#v}>
      <div class="dlg-box">
        <moxi-projects-add bare cancelable @moxi-projects-add-cancel=${this.#d}
          @moxi-projects-added=${this.#f}></moxi-projects-add>
      </div>
    </dialog>`}};customElements.get(Zt)||customElements.define(Zt,Ne);export{Ne as HomeProjects};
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
lit-html/directives/live.js:
  (**
   * @license
   * Copyright 2020 Google LLC
   * SPDX-License-Identifier: BSD-3-Clause
   *)
*/
