var Q=globalThis,Y=Q.ShadowRoot&&(Q.ShadyCSS===void 0||Q.ShadyCSS.nativeShadow)&&"adoptedStyleSheets"in Document.prototype&&"replace"in CSSStyleSheet.prototype,fe=Symbol(),He=new WeakMap,F=class{constructor(n,t,r){if(this._$cssResult$=!0,r!==fe)throw Error("CSSResult is not constructable. Use `unsafeCSS` or `css` instead.");this.cssText=n,this.t=t}get styleSheet(){let n=this.o,t=this.t;if(Y&&n===void 0){let r=t!==void 0&&t.length===1;r&&(n=He.get(t)),n===void 0&&((this.o=n=new CSSStyleSheet).replaceSync(this.cssText),r&&He.set(t,n))}return n}toString(){return this.cssText}},Fe=e=>new F(typeof e=="string"?e:e+"",void 0,fe),S=(e,...n)=>{let t=e.length===1?e[0]:n.reduce((r,o,s)=>r+(i=>{if(i._$cssResult$===!0)return i.cssText;if(typeof i=="number")return i;throw Error("Value passed to 'css' function must be a 'css' function result: "+i+". Use 'unsafeCSS' to pass non-literal values, but take care to ensure page security.")})(o)+e[s+1],e[0]);return new F(t,e,fe)},Ue=(e,n)=>{if(Y)e.adoptedStyleSheets=n.map(t=>t instanceof CSSStyleSheet?t:t.styleSheet);else for(let t of n){let r=document.createElement("style"),o=Q.litNonce;o!==void 0&&r.setAttribute("nonce",o),r.textContent=t.cssText,e.appendChild(r)}},ge=Y?e=>e:e=>e instanceof CSSStyleSheet?(n=>{let t="";for(let r of n.cssRules)t+=r.cssText;return Fe(t)})(e):e;var{is:en,defineProperty:tn,getOwnPropertyDescriptor:nn,getOwnPropertyNames:rn,getOwnPropertySymbols:on,getPrototypeOf:sn}=Object,J=globalThis,De=J.trustedTypes,ln=De?De.emptyScript:"",an=J.reactiveElementPolyfillSupport,U=(e,n)=>e,me={toAttribute(e,n){switch(n){case Boolean:e=e?ln:null;break;case Object:case Array:e=e==null?e:JSON.stringify(e)}return e},fromAttribute(e,n){let t=e;switch(n){case Boolean:t=e!==null;break;case Number:t=e===null?null:Number(e);break;case Object:case Array:try{t=JSON.parse(e)}catch{t=null}}return t}},Ke=(e,n)=>!en(e,n),Be={attribute:!0,type:String,converter:me,reflect:!1,useDefault:!1,hasChanged:Ke};Symbol.metadata??=Symbol("metadata"),J.litPropertyMetadata??=new WeakMap;var v=class extends HTMLElement{static addInitializer(n){this._$Ei(),(this.l??=[]).push(n)}static get observedAttributes(){return this.finalize(),this._$Eh&&[...this._$Eh.keys()]}static createProperty(n,t=Be){if(t.state&&(t.attribute=!1),this._$Ei(),this.prototype.hasOwnProperty(n)&&((t=Object.create(t)).wrapped=!0),this.elementProperties.set(n,t),!t.noAccessor){let r=Symbol(),o=this.getPropertyDescriptor(n,r,t);o!==void 0&&tn(this.prototype,n,o)}}static getPropertyDescriptor(n,t,r){let{get:o,set:s}=nn(this.prototype,n)??{get(){return this[t]},set(i){this[t]=i}};return{get:o,set(i){let a=o?.call(this);s?.call(this,i),this.requestUpdate(n,a,r)},configurable:!0,enumerable:!0}}static getPropertyOptions(n){return this.elementProperties.get(n)??Be}static _$Ei(){if(this.hasOwnProperty(U("elementProperties")))return;let n=sn(this);n.finalize(),n.l!==void 0&&(this.l=[...n.l]),this.elementProperties=new Map(n.elementProperties)}static finalize(){if(this.hasOwnProperty(U("finalized")))return;if(this.finalized=!0,this._$Ei(),this.hasOwnProperty(U("properties"))){let t=this.properties,r=[...rn(t),...on(t)];for(let o of r)this.createProperty(o,t[o])}let n=this[Symbol.metadata];if(n!==null){let t=litPropertyMetadata.get(n);if(t!==void 0)for(let[r,o]of t)this.elementProperties.set(r,o)}this._$Eh=new Map;for(let[t,r]of this.elementProperties){let o=this._$Eu(t,r);o!==void 0&&this._$Eh.set(o,t)}this.elementStyles=this.finalizeStyles(this.styles)}static finalizeStyles(n){let t=[];if(Array.isArray(n)){let r=new Set(n.flat(1/0).reverse());for(let o of r)t.unshift(ge(o))}else n!==void 0&&t.push(ge(n));return t}static _$Eu(n,t){let r=t.attribute;return r===!1?void 0:typeof r=="string"?r:typeof n=="string"?n.toLowerCase():void 0}constructor(){super(),this._$Ep=void 0,this.isUpdatePending=!1,this.hasUpdated=!1,this._$Em=null,this._$Ev()}_$Ev(){this._$ES=new Promise(n=>this.enableUpdating=n),this._$AL=new Map,this._$E_(),this.requestUpdate(),this.constructor.l?.forEach(n=>n(this))}addController(n){(this._$EO??=new Set).add(n),this.renderRoot!==void 0&&this.isConnected&&n.hostConnected?.()}removeController(n){this._$EO?.delete(n)}_$E_(){let n=new Map,t=this.constructor.elementProperties;for(let r of t.keys())this.hasOwnProperty(r)&&(n.set(r,this[r]),delete this[r]);n.size>0&&(this._$Ep=n)}createRenderRoot(){let n=this.shadowRoot??this.attachShadow(this.constructor.shadowRootOptions);return Ue(n,this.constructor.elementStyles),n}connectedCallback(){this.renderRoot??=this.createRenderRoot(),this.enableUpdating(!0),this._$EO?.forEach(n=>n.hostConnected?.())}enableUpdating(n){}disconnectedCallback(){this._$EO?.forEach(n=>n.hostDisconnected?.())}attributeChangedCallback(n,t,r){this._$AK(n,r)}_$ET(n,t){let r=this.constructor.elementProperties.get(n),o=this.constructor._$Eu(n,r);if(o!==void 0&&r.reflect===!0){let s=(r.converter?.toAttribute!==void 0?r.converter:me).toAttribute(t,r.type);this._$Em=n,s==null?this.removeAttribute(o):this.setAttribute(o,s),this._$Em=null}}_$AK(n,t){let r=this.constructor,o=r._$Eh.get(n);if(o!==void 0&&this._$Em!==o){let s=r.getPropertyOptions(o),i=typeof s.converter=="function"?{fromAttribute:s.converter}:s.converter?.fromAttribute!==void 0?s.converter:me;this._$Em=o;let a=i.fromAttribute(t,s.type);this[o]=a??this._$Ej?.get(o)??a,this._$Em=null}}requestUpdate(n,t,r,o=!1,s){if(n!==void 0){let i=this.constructor;if(o===!1&&(s=this[n]),r??=i.getPropertyOptions(n),!((r.hasChanged??Ke)(s,t)||r.useDefault&&r.reflect&&s===this._$Ej?.get(n)&&!this.hasAttribute(i._$Eu(n,r))))return;this.C(n,t,r)}this.isUpdatePending===!1&&(this._$ES=this._$EP())}C(n,t,{useDefault:r,reflect:o,wrapped:s},i){r&&!(this._$Ej??=new Map).has(n)&&(this._$Ej.set(n,i??t??this[n]),s!==!0||i!==void 0)||(this._$AL.has(n)||(this.hasUpdated||r||(t=void 0),this._$AL.set(n,t)),o===!0&&this._$Em!==n&&(this._$Eq??=new Set).add(n))}async _$EP(){this.isUpdatePending=!0;try{await this._$ES}catch(t){Promise.reject(t)}let n=this.scheduleUpdate();return n!=null&&await n,!this.isUpdatePending}scheduleUpdate(){return this.performUpdate()}performUpdate(){if(!this.isUpdatePending)return;if(!this.hasUpdated){if(this.renderRoot??=this.createRenderRoot(),this._$Ep){for(let[o,s]of this._$Ep)this[o]=s;this._$Ep=void 0}let r=this.constructor.elementProperties;if(r.size>0)for(let[o,s]of r){let{wrapped:i}=s,a=this[o];i!==!0||this._$AL.has(o)||a===void 0||this.C(o,void 0,s,a)}}let n=!1,t=this._$AL;try{n=this.shouldUpdate(t),n?(this.willUpdate(t),this._$EO?.forEach(r=>r.hostUpdate?.()),this.update(t)):this._$EM()}catch(r){throw n=!1,this._$EM(),r}n&&this._$AE(t)}willUpdate(n){}_$AE(n){this._$EO?.forEach(t=>t.hostUpdated?.()),this.hasUpdated||(this.hasUpdated=!0,this.firstUpdated(n)),this.updated(n)}_$EM(){this._$AL=new Map,this.isUpdatePending=!1}get updateComplete(){return this.getUpdateComplete()}getUpdateComplete(){return this._$ES}shouldUpdate(n){return!0}update(n){this._$Eq&&=this._$Eq.forEach(t=>this._$ET(t,this[t])),this._$EM()}updated(n){}firstUpdated(n){}};v.elementStyles=[],v.shadowRootOptions={mode:"open"},v[U("elementProperties")]=new Map,v[U("finalized")]=new Map,an?.({ReactiveElement:v}),(J.reactiveElementVersions??=[]).push("2.1.2");var be=globalThis,Ve=e=>e,X=be.trustedTypes,ze=X?X.createPolicy("lit-html",{createHTML:e=>e}):void 0,ye="$lit$",k=`lit$${Math.random().toFixed(9).slice(2)}$`,we="?"+k,un=`<${we}>`,T=document,B=()=>T.createComment(""),K=e=>e===null||typeof e!="object"&&typeof e!="function",ve=Array.isArray,Je=e=>ve(e)||typeof e?.[Symbol.iterator]=="function",xe=`[ 	
\f\r]`,D=/<(?:(!--|\/[^a-zA-Z])|(\/?[a-zA-Z][^>\s]*)|(\/?$))/g,We=/-->/g,Ge=/>/g,P=RegExp(`>|${xe}(?:([^\\s"'>=/]+)(${xe}*=${xe}*(?:[^ 	
\f\r"'\`<>=]|("|')|))|$)`,"g"),qe=/'/g,Qe=/"/g,Xe=/^(?:script|style|textarea|title)$/i,ke=e=>(n,...t)=>({_$litType$:e,strings:n,values:t}),p=ke(1),or=ke(2),sr=ke(3),x=Symbol.for("lit-noChange"),d=Symbol.for("lit-nothing"),Ye=new WeakMap,j=T.createTreeWalker(T,129);function Ze(e,n){if(!ve(e)||!e.hasOwnProperty("raw"))throw Error("invalid template strings array");return ze!==void 0?ze.createHTML(n):n}var et=(e,n)=>{let t=e.length-1,r=[],o,s=n===2?"<svg>":n===3?"<math>":"",i=D;for(let a=0;a<t;a++){let l=e[a],h,g,u=-1,f=0;for(;f<l.length&&(i.lastIndex=f,g=i.exec(l),g!==null);)f=i.lastIndex,i===D?g[1]==="!--"?i=We:g[1]!==void 0?i=Ge:g[2]!==void 0?(Xe.test(g[2])&&(o=RegExp("</"+g[2],"g")),i=P):g[3]!==void 0&&(i=P):i===P?g[0]===">"?(i=o??D,u=-1):g[1]===void 0?u=-2:(u=i.lastIndex-g[2].length,h=g[1],i=g[3]===void 0?P:g[3]==='"'?Qe:qe):i===Qe||i===qe?i=P:i===We||i===Ge?i=D:(i=P,o=void 0);let c=i===P&&e[a+1].startsWith("/>")?" ":"";s+=i===D?l+un:u>=0?(r.push(h),l.slice(0,u)+ye+l.slice(u)+k+c):l+k+(u===-2?a:c)}return[Ze(e,s+(e[t]||"<?>")+(n===2?"</svg>":n===3?"</math>":"")),r]},V=class e{constructor({strings:n,_$litType$:t},r){let o;this.parts=[];let s=0,i=0,a=n.length-1,l=this.parts,[h,g]=et(n,t);if(this.el=e.createElement(h,r),j.currentNode=this.el.content,t===2||t===3){let u=this.el.content.firstChild;u.replaceWith(...u.childNodes)}for(;(o=j.nextNode())!==null&&l.length<a;){if(o.nodeType===1){if(o.hasAttributes())for(let u of o.getAttributeNames())if(u.endsWith(ye)){let f=g[i++],c=o.getAttribute(u).split(k),m=/([.?@])?(.*)/.exec(f);l.push({type:1,index:s,name:m[2],strings:c,ctor:m[1]==="."?ee:m[1]==="?"?te:m[1]==="@"?ne:C}),o.removeAttribute(u)}else u.startsWith(k)&&(l.push({type:6,index:s}),o.removeAttribute(u));if(Xe.test(o.tagName)){let u=o.textContent.split(k),f=u.length-1;if(f>0){o.textContent=X?X.emptyScript:"";for(let c=0;c<f;c++)o.append(u[c],B()),j.nextNode(),l.push({type:2,index:++s});o.append(u[f],B())}}}else if(o.nodeType===8)if(o.data===we)l.push({type:2,index:s});else{let u=-1;for(;(u=o.data.indexOf(k,u+1))!==-1;)l.push({type:7,index:s}),u+=k.length-1}s++}}static createElement(n,t){let r=T.createElement("template");return r.innerHTML=n,r}};function L(e,n,t=e,r){if(n===x)return n;let o=r!==void 0?t._$Co?.[r]:t._$Cl,s=K(n)?void 0:n._$litDirective$;return o?.constructor!==s&&(o?._$AO?.(!1),s===void 0?o=void 0:(o=new s(e),o._$AT(e,t,r)),r!==void 0?(t._$Co??=[])[r]=o:t._$Cl=o),o!==void 0&&(n=L(e,o._$AS(e,n.values),o,r)),n}var Z=class{constructor(n,t){this._$AV=[],this._$AN=void 0,this._$AD=n,this._$AM=t}get parentNode(){return this._$AM.parentNode}get _$AU(){return this._$AM._$AU}u(n){let{el:{content:t},parts:r}=this._$AD,o=(n?.creationScope??T).importNode(t,!0);j.currentNode=o;let s=j.nextNode(),i=0,a=0,l=r[0];for(;l!==void 0;){if(i===l.index){let h;l.type===2?h=new O(s,s.nextSibling,this,n):l.type===1?h=new l.ctor(s,l.name,l.strings,this,n):l.type===6&&(h=new re(s,this,n)),this._$AV.push(h),l=r[++a]}i!==l?.index&&(s=j.nextNode(),i++)}return j.currentNode=T,o}p(n){let t=0;for(let r of this._$AV)r!==void 0&&(r.strings!==void 0?(r._$AI(n,r,t),t+=r.strings.length-2):r._$AI(n[t])),t++}},O=class e{get _$AU(){return this._$AM?._$AU??this._$Cv}constructor(n,t,r,o){this.type=2,this._$AH=d,this._$AN=void 0,this._$AA=n,this._$AB=t,this._$AM=r,this.options=o,this._$Cv=o?.isConnected??!0}get parentNode(){let n=this._$AA.parentNode,t=this._$AM;return t!==void 0&&n?.nodeType===11&&(n=t.parentNode),n}get startNode(){return this._$AA}get endNode(){return this._$AB}_$AI(n,t=this){n=L(this,n,t),K(n)?n===d||n==null||n===""?(this._$AH!==d&&this._$AR(),this._$AH=d):n!==this._$AH&&n!==x&&this._(n):n._$litType$!==void 0?this.$(n):n.nodeType!==void 0?this.T(n):Je(n)?this.k(n):this._(n)}O(n){return this._$AA.parentNode.insertBefore(n,this._$AB)}T(n){this._$AH!==n&&(this._$AR(),this._$AH=this.O(n))}_(n){this._$AH!==d&&K(this._$AH)?this._$AA.nextSibling.data=n:this.T(T.createTextNode(n)),this._$AH=n}$(n){let{values:t,_$litType$:r}=n,o=typeof r=="number"?this._$AC(n):(r.el===void 0&&(r.el=V.createElement(Ze(r.h,r.h[0]),this.options)),r);if(this._$AH?._$AD===o)this._$AH.p(t);else{let s=new Z(o,this),i=s.u(this.options);s.p(t),this.T(i),this._$AH=s}}_$AC(n){let t=Ye.get(n.strings);return t===void 0&&Ye.set(n.strings,t=new V(n)),t}k(n){ve(this._$AH)||(this._$AH=[],this._$AR());let t=this._$AH,r,o=0;for(let s of n)o===t.length?t.push(r=new e(this.O(B()),this.O(B()),this,this.options)):r=t[o],r._$AI(s),o++;o<t.length&&(this._$AR(r&&r._$AB.nextSibling,o),t.length=o)}_$AR(n=this._$AA.nextSibling,t){for(this._$AP?.(!1,!0,t);n!==this._$AB;){let r=Ve(n).nextSibling;Ve(n).remove(),n=r}}setConnected(n){this._$AM===void 0&&(this._$Cv=n,this._$AP?.(n))}},C=class{get tagName(){return this.element.tagName}get _$AU(){return this._$AM._$AU}constructor(n,t,r,o,s){this.type=1,this._$AH=d,this._$AN=void 0,this.element=n,this.name=t,this._$AM=o,this.options=s,r.length>2||r[0]!==""||r[1]!==""?(this._$AH=Array(r.length-1).fill(new String),this.strings=r):this._$AH=d}_$AI(n,t=this,r,o){let s=this.strings,i=!1;if(s===void 0)n=L(this,n,t,0),i=!K(n)||n!==this._$AH&&n!==x,i&&(this._$AH=n);else{let a=n,l,h;for(n=s[0],l=0;l<s.length-1;l++)h=L(this,a[r+l],t,l),h===x&&(h=this._$AH[l]),i||=!K(h)||h!==this._$AH[l],h===d?n=d:n!==d&&(n+=(h??"")+s[l+1]),this._$AH[l]=h}i&&!o&&this.j(n)}j(n){n===d?this.element.removeAttribute(this.name):this.element.setAttribute(this.name,n??"")}},ee=class extends C{constructor(){super(...arguments),this.type=3}j(n){this.element[this.name]=n===d?void 0:n}},te=class extends C{constructor(){super(...arguments),this.type=4}j(n){this.element.toggleAttribute(this.name,!!n&&n!==d)}},ne=class extends C{constructor(n,t,r,o,s){super(n,t,r,o,s),this.type=5}_$AI(n,t=this){if((n=L(this,n,t,0)??d)===x)return;let r=this._$AH,o=n===d&&r!==d||n.capture!==r.capture||n.once!==r.once||n.passive!==r.passive,s=n!==d&&(r===d||o);o&&this.element.removeEventListener(this.name,this,r),s&&this.element.addEventListener(this.name,this,n),this._$AH=n}handleEvent(n){typeof this._$AH=="function"?this._$AH.call(this.options?.host??this.element,n):this._$AH.handleEvent(n)}},re=class{constructor(n,t,r){this.element=n,this.type=6,this._$AN=void 0,this._$AM=t,this.options=r}get _$AU(){return this._$AM._$AU}_$AI(n){L(this,n)}},tt={M:ye,P:k,A:we,C:1,L:et,R:Z,D:Je,V:L,I:O,H:C,N:te,U:ne,B:ee,F:re},dn=be.litHtmlPolyfillSupport;dn?.(V,O),(be.litHtmlVersions??=[]).push("3.3.3");var nt=(e,n,t)=>{let r=t?.renderBefore??n,o=r._$litPart$;if(o===void 0){let s=t?.renderBefore??null;r._$litPart$=o=new O(n.insertBefore(B(),s),s,void 0,t??{})}return o._$AI(e),o};var $e=globalThis,y=class extends v{constructor(){super(...arguments),this.renderOptions={host:this},this._$Do=void 0}createRenderRoot(){let n=super.createRenderRoot();return this.renderOptions.renderBefore??=n.firstChild,n}update(n){let t=this.render();this.hasUpdated||(this.renderOptions.isConnected=this.isConnected),super.update(n),this._$Do=nt(t,this.renderRoot,this.renderOptions)}connectedCallback(){super.connectedCallback(),this._$Do?.setConnected(!0)}disconnectedCallback(){super.disconnectedCallback(),this._$Do?.setConnected(!1)}render(){return x}};y._$litElement$=!0,y.finalized=!0,$e.litElementHydrateSupport?.({LitElement:y});var cn=$e.litElementPolyfillSupport;cn?.({LitElement:y});($e.litElementVersions??=[]).push("4.2.2");var $={ATTRIBUTE:1,CHILD:2,PROPERTY:3,BOOLEAN_ATTRIBUTE:4,EVENT:5,ELEMENT:6},oe=e=>(...n)=>({_$litDirective$:e,values:n}),M=class{constructor(n){}get _$AU(){return this._$AM._$AU}_$AT(n,t,r){this._$Ct=n,this._$AM=t,this._$Ci=r}_$AS(n,t){return this.update(n,t)}update(n,t){return this.render(...t)}};var{I:pn}=tt,rt=e=>e;var st=e=>e.strings===void 0,ot=()=>document.createComment(""),N=(e,n,t)=>{let r=e._$AA.parentNode,o=n===void 0?e._$AB:n._$AA;if(t===void 0){let s=r.insertBefore(ot(),o),i=r.insertBefore(ot(),o);t=new pn(s,i,e,e.options)}else{let s=t._$AB.nextSibling,i=t._$AM,a=i!==e;if(a){let l;t._$AQ?.(e),t._$AM=e,t._$AP!==void 0&&(l=e._$AU)!==i._$AU&&t._$AP(l)}if(s!==o||a){let l=t._$AA;for(;l!==s;){let h=rt(l).nextSibling;rt(r).insertBefore(l,o),l=h}}}return t},E=(e,n,t=e)=>(e._$AI(n,t),e),hn={},se=(e,n=hn)=>e._$AH=n,it=e=>e._$AH,ie=e=>{e._$AR(),e._$AA.remove()};var lt=(e,n,t)=>{let r=new Map;for(let o=n;o<=t;o++)r.set(e[o],o);return r},at=oe(class extends M{constructor(e){if(super(e),e.type!==$.CHILD)throw Error("repeat() can only be used in text expressions")}dt(e,n,t){let r;t===void 0?t=n:n!==void 0&&(r=n);let o=[],s=[],i=0;for(let a of e)o[i]=r?r(a,i):i,s[i]=t(a,i),i++;return{values:s,keys:o}}render(e,n,t){return this.dt(e,n,t).values}update(e,[n,t,r]){let o=it(e),{values:s,keys:i}=this.dt(n,t,r);if(!Array.isArray(o))return this.ut=i,s;let a=this.ut??=[],l=[],h,g,u=0,f=o.length-1,c=0,m=s.length-1;for(;u<=f&&c<=m;)if(o[u]===null)u++;else if(o[f]===null)f--;else if(a[u]===i[c])l[c]=E(o[u],s[c]),u++,c++;else if(a[f]===i[m])l[m]=E(o[f],s[m]),f--,m--;else if(a[u]===i[m])l[m]=E(o[u],s[m]),N(e,l[m+1],o[u]),u++,m--;else if(a[f]===i[c])l[c]=E(o[f],s[c]),N(e,o[u],o[f]),f--,c++;else if(h===void 0&&(h=lt(i,c,m),g=lt(a,u,f)),h.has(a[u]))if(h.has(a[f])){let w=g.get(i[c]),he=w!==void 0?o[w]:null;if(he===null){let Ie=N(e,o[u]);E(Ie,s[c]),l[c]=Ie}else l[c]=E(he,s[c]),N(e,o[u],he),o[w]=null;c++}else ie(o[f]),f--;else ie(o[u]),u++;for(;c<=m;){let w=N(e,l[m+1]);E(w,s[c]),l[c++]=w}for(;u<=f;){let w=o[u++];w!==null&&ie(w)}return this.ut=i,se(e,l),x}});import{api as Jt,gateway as Vn,installed as zn,navigate as Xt,pins as Wn,times as Gn}from"/m/ui/client.js";var R=oe(class extends M{constructor(e){if(super(e),e.type!==$.PROPERTY&&e.type!==$.ATTRIBUTE&&e.type!==$.BOOLEAN_ATTRIBUTE)throw Error("The `live` directive is not allowed on child or event bindings");if(!st(e))throw Error("`live` bindings can only contain a single expression")}render(e){return e}update(e,[n]){if(n===x||n===d)return n;let t=e.element,r=e.name;if(e.type===$.PROPERTY){if(n===t[r])return x}else if(e.type===$.BOOLEAN_ATTRIBUTE){if(!!n===t.hasAttribute(r))return x}else if(e.type===$.ATTRIBUTE&&t.getAttribute(r)===n+"")return x;return se(e),n}});import{api as ce,installed as Bt,readLater as Cn}from"/m/ui/client.js";var fn=new Set(["up","gone","unknown"]),Ae=e=>typeof e=="object"&&e!==null&&!Array.isArray(e),ae=e=>typeof e=="string",le=e=>e===null||ae(e);function ut(e){if(!Array.isArray(e))return null;let n=[];for(let t of e){if(!Ae(t)||!ae(t.name)||!ae(t.path))return null;n.push({name:t.name,path:t.path})}return n}function dt(e){if(!Ae(e)||!Array.isArray(e.roots)||!le(e.note)||!le(e.path)||!le(e.root)||!le(e.problem)||typeof e.more!="number")return null;let n=[];for(let o of e.roots){if(!Ae(o)||!ae(o.path)||!fn.has(o.state))return null;n.push({path:o.path,state:o.state})}let t=ut(e.crumbs),r=ut(e.folders);return t===null||r===null?null:{roots:n,note:e.note,path:e.path,root:e.root,crumbs:t,folders:r,more:e.more,problem:e.problem}}function ct(e){return e===null?"api/browse":`api/browse?path=${encodeURIComponent(e)}`}var gn={up:"",gone:"isn't there",unknown:"can't be read"};function mn(e,n){return n>0?`${n} more ${n===1?"folder isn't":"folders aren't"} shown. Type the path to reach one.`:e===0?"No folders here.":""}function pt(e){return{roots:e.roots.length>1||e.roots.some(t=>t.state!=="up")?e.roots.map(t=>({path:t.path,words:gn[t.state],current:t.path===e.root})):[],crumbs:e.crumbs,folders:e.folders,listLine:e.problem===null&&e.path!==null?mn(e.folders.length,e.more):"",problem:e.problem,note:e.note,pick:e.problem===null?e.path:null}}var W="moxi-projects-changed";var xn=new Set(["git","dir","refuse"]),A=e=>typeof e=="object"&&e!==null&&!Array.isArray(e),b=e=>typeof e=="string",_e=e=>e===null||b(e);var z=e=>Array.isArray(e)&&e.every(b),ht=(e,n)=>Array.isArray(e)&&e.every(n);function ft(e){return A(e)&&b(e.key)&&b(e.root)&&b(e.kind)&&_e(e.lead)&&z(e.associated)&&z(e.agents)&&_e(e.notes_root)&&b(e.created)}function bn(e){return A(e)&&b(e.name)&&b(e.doc)&&b(e.module)&&b(e.mint)&&xn.has(e.mint)}function yn(e){return A(e)&&b(e.module)&&b(e.reason)}var gt=e=>({key:e.key,root:e.root,kind:e.kind,lead:e.lead,associated:[...e.associated],agents:[...e.agents],notes_root:e.notes_root,created:e.created});var wn=e=>e===null||typeof e=="boolean";function mt(e){if(!A(e)||!Array.isArray(e.projects)||!_e(e.home)||typeof e.notes_installed!="boolean")return null;let n=[];for(let t of e.projects){if(!A(t)||!ft(t)||!wn(t.exists))return null;n.push({...gt(t),exists:t.exists})}return{projects:n,home:e.home,notes_installed:e.notes_installed}}function xt(e){return!A(e)||!ht(e.found,bn)||!ht(e.broken,yn)?null:{found:e.found.map(({name:n,doc:t,module:r,mint:o})=>({name:n,doc:t,module:r,mint:o})),broken:e.broken.map(({module:n,reason:t})=>({module:n,reason:t}))}}function vn(e){return!A(e)||!ft(e.project)||!z(e.notes)?null:{project:gt(e.project),notes:[...e.notes]}}function bt(e){let n=vn(e);return n===null||!A(e)||!z(e.warnings)||!z(e.asked)?null:{...n,warnings:[...e.warnings],asked:[...e.asked]}}function G(e){if(!A(e))return null;for(let n of["refused","conflict","error"]){let t=e[n];if(b(t)&&t!=="")return t}return null}function kn(e){return e===0?"no answer from the shell":e===200?"projects' page server sent an answer that can't be read":`projects' page server answered ${e}`}var $n=e=>new Promise(n=>setTimeout(n,e)),I=class{constructor(n,t,r,{wait:o=$n}={}){this.value=null;this.failure=null;this.gone=!1;this.loading=!0;this.reading=!1;this.#t=null;this.#r=!1;this.#n=!1;this.#e=n,this.#i=t,this.#o=r,this.#s=o}#e;#i;#o;#s;#t;#r;#n;close(){this.#n=!0}refresh(){return this.#t?(this.#r=!0,this.#t):(this.reading=!0,this.#t=(async()=>{try{do this.#r=!1,await this.#l();while(this.#r&&!this.#n)}finally{this.#t=null,this.reading=!1,this.#n||this.#o()}})(),this.#t)}async#l(){let n=await this.#e();for(let r=0;n.status===503&&r<3&&!this.#n;r+=1){if(await this.#s(1e3),this.#n)return;n=await this.#e()}if(this.#n)return;this.loading=!1;let t=n.status===200?this.#i(n.data):null;t!==null?(this.value=t,this.failure=null,this.gone=!1):n.status===404?(this.gone=!0,this.failure=null):this.failure={status:n.status,why:kn(n.status),said:G(n.data)}}};var Ee="project";function kt(e){return e.said??e.why}function Re(e,n){return e.named===!0?{...e,root:n}:n.trim()===""?{...e,root:n,key:""}:{...e,root:n}}function $t(e,n){return e.named===!0?e:{...e,key:n.key??""}}function At(e,n){return{...e,key:n,named:!0}}function _t(e,n){return n!==null&&n.taken===!0&&n.key!==null&&e.key.trim().toLowerCase()===n.key.toLowerCase()?"That name is taken.":e.named!==!0&&e.key!==""?"Taken from the folder. Change it if you like.":""}function Et(e,n){let t=ue(e,n);return t===null||t.module==="projects"?null:"Leave it empty when the kind's module gives one."}function Rt(e,n){let t=(e?.found??[]).map(r=>r.name);return n&&t.includes(n)?n:t.includes(Ee)?Ee:t[0]??null}function ue(e,n){return e?.found.find(t=>t.name===n)??null}function Se(e,n){let t=ue(e,n);return t!==null&&t.mint!=="refuse"}function St(e,n){let t=ue(e,n)?.mint;return t==="git"?"Makes the directory, with any missing parents, and runs git init in it.":t==="dir"?"Makes the directory, with any missing parents; no git.":null}function Pt(e){return e.module==="projects"?e.name:`${e.name} (${e.module})`}function jt(e){return(e?.broken??[]).map(({module:n,reason:t})=>`${n}: ${t}`)}function Tt(e,{kinds:n,notes:t}){let r={key:e.key.trim()};return e.root!==""&&(r.root=e.root),e.kind!==""&&(r.kind=e.kind),e.lead.trim()!==""&&(r.lead=e.lead.trim()),t&&e.notesRoot!==""&&(r.notes_root=e.notesRoot),e.create&&Se(n,e.kind)&&(r.create=!0),r}var yt="No answer came back, so projects may have acted; the list has been read again.",_n="The directory may exist now. Adding again refuses if the first add finished, and makes the project in an empty directory left behind if it did not.",wt="projects' page server didn't get the request; nothing was done.";function vt(e){if(typeof e!="object"||e===null)return null;let n=e.error;return typeof n=="string"?n:null}function Lt(e,n,t){if(e===200){let r=t(n);return r!==null?{outcome:"done",value:r}:{outcome:"unknown",text:yt}}if(e>=400&&e<500)return{outcome:"refused",code:e,text:G(n)??`projects' page server refused it (${e})`};if(e===503)return vt(n)==="stopping"?{outcome:"refused",code:e,text:wt}:{outcome:"refused",code:e,text:"projects' page server was too busy to take it; try again"};if(e===502){let r=vt(n);if(r==="start"||r==="unreachable")return{outcome:"refused",code:e,text:wt}}return{outcome:"unknown",text:yt}}function Ct(e){return`Warning: ${e}`}function Ot(e){return`Not asked: ${e}`}function Mt(e,n){if(e.outcome==="done"){let{project:t,notes:r,warnings:o,asked:s}=e.value,i={tone:"ok",lines:[`Added ${t.key} at ${t.root}.`,...r,...s.map(Ot)]};return o.length?{...i,warnings:o.map(Ct)}:i}return e.outcome==="refused"?{tone:"error",lines:[e.text]}:{tone:"warn",lines:n?[e.text,_n]:[e.text]}}function Pe(e){return{key:"",root:"",named:!1,kind:e,lead:"",notesRoot:"",create:!1}}function je(e){return e.piece==="list"?"":e.piece==="add"?"add":`${e.piece}/${encodeURIComponent(e.key)}`}function Nt(e){return`/m/projects/${je(e)}`}function Ht(e,n){let t=e.toLowerCase().localeCompare(n.toLowerCase(),"en");return t!==0?t:e<n?-1:e>n?1:0}var Ce=250,Tn=e=>typeof e=="object"&&e!==null&&!Array.isArray(e),Te=e=>e===null||typeof e=="string",Le=e=>e===null||typeof e=="boolean",Ln=new Set(["root","inside","worktree",null]);function Ft(e){return!Tn(e)||!Te(e.path)||!Le(e.exists)||!Le(e.has_git)||!Te(e.project)||!Ln.has(e.how)||!Te(e.key)||!Le(e.taken)?null:{path:e.path,exists:e.exists,has_git:e.has_git,project:e.project,how:e.how,key:e.key,taken:e.taken}}function Ut(e){return`api/folder?path=${encodeURIComponent(e)}`}function Dt(e,n){return e!==null&&e.typed===n?e.answer:null}var de=S`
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
`;var Kt="moxi-projects-add",On="moxi-projects-added",Mn="moxi-projects-add-cancel",Nn=[de,S`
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
`],Oe=class extends y{constructor(){super(...arguments);this.cancelable=!1;this.form=Pe("");this.moreOpen=!1;this.sending=!1;this.said=null;this.browseOpen=!1;this.browse=null;this.browseSaid=null;this.#e=0;this.#i=null;this.#o=null;this.#s=null;this.#t=null;this.#r=()=>{};this.#n=0;this.#l=()=>{document.visibilityState==="visible"&&this.#o?.refresh()};this.#p=()=>{if(this.browseOpen){this.#a();return}this.browseOpen=!0,this.browse=null,this.browseSaid=null,this.#c(null)};this.#y=t=>{t.key==="Escape"&&(t.preventDefault(),t.stopPropagation(),this.#a())};this.#m=t=>{let r=t.target.value;this.form=Re(this.form,r),this.#u(r,Ce)};this.#d=t=>{this.form=At(this.form,t.target.value)};this.#w=()=>{this.dispatchEvent(new Event(Mn,{bubbles:!0,composed:!0}))};this.#v=async t=>{if(t.preventDefault(),this.sending)return;let r=this.#o?.value??null,o=Tt(this.form,{kinds:r,notes:Bt("notes")}),s=o.create===!0;this.sending=!0,this.said=null;try{let i=await ce("projects","api/add",o),a=Lt(i.status,i.data,bt);this.said=Mt(a,s),a.outcome==="done"&&(this.#r(),this.#t=null,this.#s=null,this.form=Pe(this.form.kind),this.moreOpen=!1,this.dispatchEvent(new CustomEvent(On,{bubbles:!0,composed:!0,detail:{project:a.value.project,hasNotices:a.value.warnings.length>0||a.value.asked.length>0}}))),a.outcome!=="refused"&&document.dispatchEvent(new Event(W))}finally{this.sending=!1}}}static{this.styles=Nn}static{this.properties={cancelable:{type:Boolean},form:{state:!0},moreOpen:{state:!0},sending:{state:!0},said:{state:!0},browseOpen:{state:!0},browse:{state:!0},browseSaid:{state:!0}}}#e;#i;#o;#s;#t;#r;#n;#l;connectedCallback(){super.connectedCallback(),this.#n+=1,this.#i=this.getAttribute("kind")||null;let t=new I(()=>ce("projects","api/kinds"),xt,()=>{(this.form.kind===""||!t.value?.found.some(r=>r.name===this.form.kind))&&(this.form={...this.form,kind:Rt(t.value,this.#i)??""}),this.requestUpdate()});this.#o=t,t.refresh(),document.addEventListener("visibilitychange",this.#l)}disconnectedCallback(){super.disconnectedCallback(),this.#n+=1,this.#e+=1,this.#r(),this.#o?.close(),this.#o=null,document.removeEventListener("visibilitychange",this.#l)}focus(){this.renderRoot.querySelector('input[name="root"]')?.focus()}#u(t,r=Ce){if(this.#r(),t.trim()===""){this.#t=null,this.#s=null;return}this.#t=t,this.#r=Cn(()=>this.#f(t),r)}async#f(t){let r=this.#n,o;try{o=await ce("projects",Ut(t))}catch{o={status:0,data:null}}if(r!==this.#n||this.form.root!==t)return;this.#t=null;let s=o.status===200?Ft(o.data):null;s!==null&&(this.#s={typed:t,answer:s},this.form=$t(this.form,s)),this.requestUpdate()}render(){let t=this.#o;if(t===null||t.gone)return d;let r=t.value,o=this.form,s=Se(r,o.kind),i=Bt("notes"),a=jt(r),l=t.loading?"loading":r===null?"failed":"up",h=Dt(this.#s,o.root),g=_t(o,h),u=Et(r,o.kind),f=o.named!==!0&&this.#t!==null;return p`<form data-state=${l} @submit=${this.#v} aria-busy=${this.sending?"true":"false"}>
      <h2>Add a project</h2>
      ${l==="loading"?p`<div class="placeholder"></div>`:d}
      ${t.failure!==null?p`<p class="problem" data-line="failed">${kt(t.failure)}</p>`:d}
      ${a.map(c=>p`<p class="broken" data-line="broken">${c}</p>`)}
      <div class="fd">
        <label class="lb" for="add-root">Its folder</label>
        ${s?p`<div class="two" role="radiogroup" aria-label="Folder choice" data-part="create">
          <label class=${o.create?"rad":"rad on"}>
            <input type="radio" name="mode" value="existing" .checked=${R(!o.create)}
              @change=${()=>this.#x(!1)}>
            <b>One I already have</b>
            <span class="sub">Type its path.</span>
          </label>
          <label class=${o.create?"rad on":"rad"}>
            <input type="radio" name="mode" value="new" .checked=${R(o.create)}
              @change=${()=>this.#x(!0)}>
            <b>A new folder</b>
            <span class="sub">${St(r,o.kind)}</span>
          </label>
        </div>`:d}
        <div class="pick">
          <input id="add-root" type="text" name="root" autocomplete="off" spellcheck="false"
            .value=${R(o.root)} @input=${this.#m}>
          <button type="button" data-action="browse" aria-expanded=${this.browseOpen?"true":"false"}
            aria-controls="add-browse" @click=${this.#p}>Browse</button>
        </div>
        ${this.browseOpen?this.#g():d}
        ${u!==null?p`<p class="dim" data-line="folder-hint">${u}</p>`:d}
      </div>
      <div class="fd">
        <label class="lb" for="add-key">Name</label>
        <input id="add-key" type="text" name="key" required autocomplete="off" spellcheck="false"
          .value=${R(o.key)} @input=${this.#d}>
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
          <select name="kind" .value=${R(o.kind)} @change=${this.#h("kind")} ?disabled=${r===null}>
            ${(r?.found??[]).map(c=>p`<option value=${c.name} title=${c.doc}
              ?selected=${c.name===o.kind}>${Pt(c)}</option>`)}
          </select></label>
        <label class="fld"><span>Lead agent (optional)</span>
          <input type="text" name="lead" autocomplete="off" spellcheck="false"
            .value=${R(o.lead)} @input=${this.#h("lead")}></label>
        ${i?p`<label class="fld"><span>Notes folder (optional)</span>
          <input type="text" name="notes_root" autocomplete="off" spellcheck="false"
            .value=${R(o.notesRoot)} @input=${this.#h("notesRoot")}></label>`:d}
      </div>`:d}
      <div class="bar">
        ${this.cancelable?p`<button type="button" data-action="cancel" ?disabled=${this.sending}
          @click=${this.#w}>Cancel</button>`:d}
        <button type="submit" class="go" ?disabled=${this.sending||r===null||f}>Add project</button>
      </div>
      ${this.said?p`<div class="said ${this.said.tone}" data-line="said" data-tone=${this.said.tone}
        role="status">${this.said.lines.map(c=>p`<p>${c}</p>`)}</div>`:d}
      ${this.said?.warnings?.length?p`<div class="said warn" data-line="warning" role="status">
        ${this.said.warnings.map(c=>p`<p>${c}</p>`)}</div>`:d}
    </form>`}#g(){let t=this.browse===null?null:pt(this.browse),r=t?.crumbs??[],o=r.length-1;return p`<div class="browse" id="add-browse" role="group" aria-label="Browse folders" data-part="browse"
      data-state=${t===null?this.browseSaid===null?"loading":"failed":"up"}
      @keydown=${this.#y}>
      ${t===null&&this.browseSaid===null?p`<p class="dim" data-line="reading">Reading…</p>`:d}
      ${t!==null&&t.roots.length?p`<div class="roots" data-part="roots" role="group" aria-label="Folders Browse lists">
        ${t.roots.map(s=>p`<button type="button" data-root=${s.path}
          aria-pressed=${s.current?"true":"false"} @click=${()=>this.#c(s.path)}>${s.path}${s.words!==""?p` <span class="dim">${s.words}</span>`:d}</button>`)}
      </div>`:d}
      ${r.length?p`<nav class="crumbs" aria-label="Folder path" data-part="crumbs">
        ${r.map((s,i)=>i===o?p`<span aria-current="location">${s.name}</span>`:p`<button type="button" data-path=${s.path} @click=${()=>this.#c(s.path)}>${s.name}</button>
            <span class="sep" aria-hidden="true">›</span>`)}
      </nav>`:d}
      ${t!==null&&t.folders.length?p`<ul aria-label="Folders" data-part="folders">
        ${t.folders.map(s=>p`<li><button type="button" data-folder=${s.path}
          @click=${()=>this.#c(s.path)}>${s.name}</button></li>`)}
      </ul>`:d}
      ${t!==null&&t.listLine!==""?p`<p class="dim" data-line="list">${t.listLine}</p>`:d}
      ${t?.problem?p`<p class="problem" data-line="problem" role="status">${t.problem}</p>`:d}
      ${this.browseSaid!==null?p`<p class="problem" data-line="refused" role="status">${this.browseSaid}</p>`:d}
      ${t?.note?p`<p class="dim" data-line="note">${t.note}</p>`:d}
      <div class="bar">
        <button type="button" data-action="browse-close" @click=${()=>this.#a()}>Close</button>
        ${t?.pick?p`<button type="button" class="go" data-action="use"
          @click=${s=>this.#b(s,t.pick)}>Use this folder</button>`:d}
      </div>
    </div>`}#p;async#c(t){let r=++this.#e,o;try{o=await ce("projects",ct(t))}catch{o={status:0,data:null}}if(r!==this.#e||!this.browseOpen)return;let s=o.status===200?dt(o.data):null;s!==null?(this.browse=s,this.browseSaid=null):this.browseSaid=o.status>=400&&o.status<500?G(o.data)??`projects' page server refused it (${o.status})`:"Browse couldn't read the folders right now.",await this.updateComplete;let i=this.renderRoot.querySelector('[data-part="browse"]');(i?.querySelector('[data-part="folders"] button')??i?.querySelector('[data-action="use"]')??i?.querySelector("button"))?.focus()}#a(){this.#e+=1,this.browseOpen=!1,this.updateComplete.then(()=>{this.renderRoot.querySelector('[data-action="browse"]')?.focus()})}#b(t,r){t.preventDefault(),this.form={...Re(this.form,r),create:!1},this.#u(r,0),this.#a()}#y;#m;#d;#h(t){return r=>{let o=r.target.value;this.form={...this.form,[t]:o}}}#x(t){this.form={...this.form,create:t}}#w;#v};customElements.get(Kt)||customElements.define(Kt,Oe);var In=220,Vt=10,Hn=4,Fn=6,zt="api/running",Wt="api/launches?limit=200",H=e=>typeof e=="object"&&e!==null&&!Array.isArray(e);function pe(e){if(!Number.isFinite(e)||e<=0)return Hn;let n=Math.floor((e+Vt)/(In+Vt));return Math.max(1,Math.min(Fn,n))}function _(e){if(typeof e!="string"||e.trim()==="")return null;let n=Date.parse(e);return Number.isFinite(n)?n/1e3:null}function q(e,n){let t=_(e),r=_(n);return t!==null&&r!==null?r>t?n:e:t!==null?e:r!==null?n:null}function Gt(e){if(!H(e)||e.state!=="up"||!Array.isArray(e.sessions))return null;let n=new Map;for(let t of e.sessions){if(!H(t)||!H(t.where))continue;let r=t.where.project_key;if(typeof r!="string"||r.trim()==="")continue;let o=r.toLowerCase(),s=H(t.activity)&&typeof t.activity.at=="string"?t.activity.at:null,i=typeof t.started_at=="string"?t.started_at:null,a=q(s,i),l=n.get(o);l===void 0?n.set(o,{running:1,lastUsed:a}):n.set(o,{running:l.running+1,lastUsed:q(l.lastUsed,a)})}return n}function qt(e){if(!H(e)||e.state!=="up"||!Array.isArray(e.launches))return null;let n=new Map;for(let t of e.launches){if(!H(t)||t.state==="failed")continue;let r=t.project_key,o=t.created_at;if(typeof r!="string"||r.trim()===""||typeof o!="string"||_(o)===null)continue;let s=r.toLowerCase(),i=q(n.get(s),o);i!==null&&n.set(s,i)}return n}function Qt(e,n,t){return n===null&&t===null?[...e]:e.map(r=>{let o=r.key.toLowerCase(),s=n?.get(o),i=t?.get(o)??null,a=q(q(s?.lastUsed,i),r.lastUsed),l=s?.running??r.running;return{...r,...a!==null?{lastUsed:a}:{},...l!==void 0?{running:l}:{}}})}function Un(e){let n=[_(e.lastUsed),_(e.updated),_(e.created)].filter(t=>t!==null);return n.length>0?Math.max(...n):null}function Dn(e){return`All ${e} ${e===1?"project":"projects"}`}function Bn(e,{now:n,times:t}){let r=e.map(o=>{let s=typeof o.running=="number"&&o.running>0?Math.floor(o.running):0,i=_(o.lastUsed),a=_(o.updated),l=_(o.created),h=a!==null&&l!==null?Math.max(a,l):a??l,g=Un(o),u="";s>0?u=`${s} running`:i!==null&&(h===null||i>=h)?u=`last used ${t.date(i,{now:n})}`:h!==null&&(u=a!==null&&(l===null||a>l&&t.day(a)!==t.day(l))?`changed ${t.date(a,{now:n})}`:`added ${t.date(l,{now:n})}`);let f={piece:"open",key:o.key};return{key:o.key,route:je(f),href:Nt(f),meta:u,running:s,epoch:g}});return r.sort((o,s)=>o.running!==s.running?s.running-o.running:o.epoch!==null&&s.epoch!==null&&o.epoch!==s.epoch?s.epoch-o.epoch:o.epoch===null!=(s.epoch===null)?o.epoch===null?1:-1:Ht(o.key,s.key)),r}var Me="project";function Kn(e,n){let t=new Map(e.map(i=>[i.key,i])),o=[...new Set(n.filter(i=>i.kind===Me).map(i=>i.key))].flatMap(i=>{let a=t.get(i);return a===void 0?[]:[a]}),s=new Set(o);return[...o,...e.filter(i=>!s.has(i))]}function Yt(e,n,t,r=[]){let o=pe(n),s=Kn(Bn(e,t),r);return{total:e.length,columns:o,tiles:s.slice(0,o),allLabel:Dn(e.length)}}var Zt="moxi-projects-home-projects",qn="moxi-home-row",Qn=500,Yn=[de,S`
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
`];function Jn(e){return e.tabIndex<0?!1:e instanceof HTMLButtonElement||e instanceof HTMLInputElement||e instanceof HTMLSelectElement||e instanceof HTMLTextAreaElement?!e.disabled&&(e instanceof HTMLInputElement?e.type!=="hidden":!0):e instanceof HTMLAnchorElement?e.hasAttribute("href"):e.hasAttribute("tabindex")}function Xn(e){let n=[],t=new Map,r=o=>{for(let s of o.children){let i=s;if(i.hasAttribute("hidden")||i.getAttribute("aria-hidden")==="true")continue;let a=getComputedStyle(i);if(!(a.display==="none"||a.visibility==="hidden")){if(i.shadowRoot!==null&&r(i.shadowRoot),i instanceof HTMLInputElement&&i.type==="radio"&&i.name!==""){if(!i.disabled&&i.tabIndex>=0){let l=t.get(i.name);l===void 0?(t.set(i.name,[i]),n.push(i)):l.push(i)}continue}Jn(i)&&n.push(i),r(i)}}};return r(e),n.map(o=>o instanceof HTMLInputElement&&o.type==="radio"&&o.name!==""?t.get(o.name)?.find(i=>i.checked)??o:o)}function Zn(){let e=document.activeElement;for(;e!==null&&e.shadowRoot!==null&&e.shadowRoot.activeElement!==null;)e=e.shadowRoot.activeElement;return e}var Ne=class extends y{constructor(){super(...arguments);this.dialogOpen=!1;this.widthPx=0;this.pinned=null;this.drawn=!1;this.#e=null;this.#i=null;this.#o=null;this.#s=!1;this.#t=!1;this.#r=null;this.#n=null;this.#l=null;this.#f=()=>{this.#e?.refresh(),this.#p()};this.#g=()=>{document.visibilityState==="visible"&&(this.#e?.refresh(),this.#p())};this.#b=t=>{t.button!==0||t.metaKey||t.ctrlKey||t.shiftKey||t.altKey||(t.preventDefault(),Xt("projects",""))};this.#m=t=>{this.#n=t.currentTarget,this.dialogOpen=!0,this.updateComplete.then(()=>{let r=this.renderRoot.querySelector("dialog.dlg");r!==null&&!r.open&&r.showModal(),this.renderRoot.querySelector("moxi-projects-add")?.focus()})};this.#d=()=>{let t=this.renderRoot.querySelector("dialog.dlg");t!==null&&t.open&&t.close(),this.dialogOpen=!1;let r=this.#n;this.#n=null,r!==null&&r.isConnected&&r.focus()};this.#h=t=>{t.detail?.hasNotices!==!0&&this.#d()};this.#x=t=>{t.target===t.currentTarget&&this.#d()};this.#w=t=>{t.preventDefault(),this.#d()};this.#v=t=>{if(t.key==="Escape"){t.preventDefault(),t.stopPropagation(),this.#d();return}if(t.key!=="Tab"||t.altKey||t.ctrlKey||t.metaKey)return;let r=t.currentTarget,o=Xn(r);if(o.length===0)return;let s=Zn(),i=s instanceof HTMLElement?o.indexOf(s):-1;t.shiftKey?i<=0&&(t.preventDefault(),o[o.length-1].focus()):(i===-1||i>=o.length-1)&&(t.preventDefault(),o[0].focus())}}static{this.styles=Yn}static{this.properties={dialogOpen:{state:!0},widthPx:{state:!0},pinned:{state:!0},drawn:{state:!0}}}#e;#i;#o;#s;#t;#r;#n;#l;#u;#f;#g;connectedCallback(){super.connectedCallback();let t=this.#e,r=new I(()=>Jt("projects","api/projects"),mt,()=>this.#c());t!==null&&(r.value=t.value,r.failure=t.failure,r.gone=t.gone,r.loading=t.loading,r.value!==null&&(this.drawn=!0)),this.#e=r,r.refresh(),this.#p(),this.#l=Wn(o=>{this.pinned=o.filter(s=>s.kind===Me),this.drawn=!0}),document.addEventListener(W,this.#f),document.addEventListener("visibilitychange",this.#g),typeof ResizeObserver<"u"&&(this.#r=new ResizeObserver(o=>{let s=o[0]?.contentRect.width??0;s>0&&pe(s)!==pe(this.widthPx)?this.widthPx=s:this.widthPx===0&&s>0&&(this.widthPx=s)}),this.#r.observe(this))}disconnectedCallback(){super.disconnectedCallback(),this.#e?.close(),this.#s=!1,this.#t=!1,this.#l?.(),this.#l=null,clearTimeout(this.#u),this.#u=void 0,this.#r?.disconnect(),this.#r=null,document.removeEventListener(W,this.#f),document.removeEventListener("visibilitychange",this.#g)}async#p(){let t=this.#e;if(!(t===null||!zn("launcher"))){if(this.#s){this.#t=!0;return}this.#s=!0;try{do{this.#t=!1;let r=i=>Jt("launcher",i).catch(()=>({status:0,data:null})),[o,s]=await Promise.all([r(zt),Vn()?Promise.resolve(null):r(Wt)]);if(!this.isConnected||this.#e!==t)return;this.#i=o.status===200?Gt(o.data):null,this.#o=s!==null&&s.status===200?qt(s.data):null,this.requestUpdate()}while(this.#t)}finally{this.#e===t&&(this.#s=!1)}}}#c(){let t=this.#e;t!==null&&(t.gone?this.#a(null):t.failure!==null?this.#a({parts:[],unread:!0}):t.value!==null&&this.#a({parts:[]}),t.value!==null&&!this.drawn&&this.#u===void 0&&(this.#u=setTimeout(()=>{this.drawn=!0},Qn)),this.requestUpdate())}update(t){let r=this.renderRoot,o=r?.activeElement instanceof HTMLElement?r.activeElement:null;super.update(t),o!==null&&o.isConnected&&r?.activeElement!==o&&o.focus({preventScroll:!0})}#a(t){this.dispatchEvent(new CustomEvent(qn,{bubbles:!0,composed:!0,detail:t}))}#b;#y(t,r){t.button!==0||t.metaKey||t.ctrlKey||t.shiftKey||t.altKey||(t.preventDefault(),Xt("projects",r))}#m;#d;#h;#x;#w;#v;render(){let t=this.#e;if(t===null||t.gone)return d;if(t.loading&&t.value===null)return d;if(t.value!==null&&!this.drawn)return d;if(t.value===null)return p`<div class="sh"><h2>Projects</h2></div>
        <p class="dim" data-line="failed">Projects couldn't be read right now.</p>`;let r=Qt(t.value.projects,this.#i,this.#o),o=this.widthPx>0?this.widthPx:this.getBoundingClientRect().width,s=Yt(r,o,{now:Date.now()/1e3,times:Gn},this.pinned??[]);return p`${r.length===0?this.#k():this.#$(s)}
      ${this.dialogOpen?this.#A():d}`}#k(){return p`<div class="sh"><h2>Projects</h2></div>
      <div class="empty" data-part="empty">
        <span class="ri"><moxi-ui-icon name="project"></moxi-ui-icon></span>
        <p><b>No projects yet</b><br>
          <span class="dim">Add a folder you work in, and you can start sessions in it from here.</span></p>
        <button type="button" class="bt" data-action="add" @click=${this.#m}>
          <moxi-ui-icon name="add"></moxi-ui-icon>Add project
        </button>
      </div>`}#$(t){return p`<div class="sh">
        <h2>Projects</h2>
        <a class="lk" data-action="all" href="/m/projects/" @click=${this.#b}>${t.allLabel}</a>
        <span class="sp"></span>
        <button type="button" class="bt" data-action="add" @click=${this.#m}>
          <moxi-ui-icon name="add"></moxi-ui-icon>Add project
        </button>
      </div>
      <div class="pjs" data-part="tiles" data-cols=${String(t.columns)}>
        ${at(t.tiles,r=>r.key,r=>p`<a class="pj" data-project=${r.key} href=${r.href}
          @click=${o=>this.#y(o,r.route)}>
          <moxi-ui-icon name="project"></moxi-ui-icon>
          <span class="name">${r.key}</span>
          ${r.meta!==""?p`<span class="meta">${r.meta}</span>`:d}
        </a>`)}
      </div>`}#A(){return p`<dialog class="dlg" data-part="add-dialog" aria-label="Add a project"
      @click=${this.#x} @cancel=${this.#w} @keydown=${this.#v}>
      <div class="dlg-box">
        <moxi-projects-add bare cancelable @moxi-projects-add-cancel=${this.#d}
          @moxi-projects-added=${this.#h}></moxi-projects-add>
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
