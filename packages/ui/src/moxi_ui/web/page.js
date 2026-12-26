var De=globalThis,Ke=De.ShadowRoot&&(De.ShadyCSS===void 0||De.ShadyCSS.nativeShadow)&&"adoptedStyleSheets"in Document.prototype&&"replace"in CSSStyleSheet.prototype,wt=Symbol(),Rn=new WeakMap,me=class{constructor(i,e,t){if(this._$cssResult$=!0,t!==wt)throw Error("CSSResult is not constructable. Use `unsafeCSS` or `css` instead.");this.cssText=i,this.t=e}get styleSheet(){let i=this.o,e=this.t;if(Ke&&i===void 0){let t=e!==void 0&&e.length===1;t&&(i=Rn.get(e)),i===void 0&&((this.o=i=new CSSStyleSheet).replaceSync(this.cssText),t&&Rn.set(e,i))}return i}toString(){return this.cssText}},D=n=>new me(typeof n=="string"?n:n+"",void 0,wt),E=(n,...i)=>{let e=n.length===1?n[0]:i.reduce((t,s,o)=>t+(r=>{if(r._$cssResult$===!0)return r.cssText;if(typeof r=="number")return r;throw Error("Value passed to 'css' function must be a 'css' function result: "+r+". Use 'unsafeCSS' to pass non-literal values, but take care to ensure page security.")})(s)+n[o+1],n[0]);return new me(e,n,wt)},Cn=(n,i)=>{if(Ke)n.adoptedStyleSheets=i.map(e=>e instanceof CSSStyleSheet?e:e.styleSheet);else for(let e of i){let t=document.createElement("style"),s=De.litNonce;s!==void 0&&t.setAttribute("nonce",s),t.textContent=e.cssText,n.appendChild(t)}},yt=Ke?n=>n:n=>n instanceof CSSStyleSheet?(i=>{let e="";for(let t of i.cssRules)e+=t.cssText;return D(e)})(n):n;var{is:No,defineProperty:Lo,getOwnPropertyDescriptor:Oo,getOwnPropertyNames:Io,getOwnPropertySymbols:Fo,getPrototypeOf:Ho}=Object,Ue=globalThis,Pn=Ue.trustedTypes,Do=Pn?Pn.emptyScript:"",Ko=Ue.reactiveElementPolyfillSupport,fe=(n,i)=>n,vt={toAttribute(n,i){switch(i){case Boolean:n=n?Do:null;break;case Object:case Array:n=n==null?n:JSON.stringify(n)}return n},fromAttribute(n,i){let e=n;switch(i){case Boolean:e=n!==null;break;case Number:e=n===null?null:Number(n);break;case Object:case Array:try{e=JSON.parse(n)}catch{e=null}}return e}},Ln=(n,i)=>!No(n,i),Nn={attribute:!0,type:String,converter:vt,reflect:!1,useDefault:!1,hasChanged:Ln};Symbol.metadata??=Symbol("metadata"),Ue.litPropertyMetadata??=new WeakMap;var C=class extends HTMLElement{static addInitializer(i){this._$Ei(),(this.l??=[]).push(i)}static get observedAttributes(){return this.finalize(),this._$Eh&&[...this._$Eh.keys()]}static createProperty(i,e=Nn){if(e.state&&(e.attribute=!1),this._$Ei(),this.prototype.hasOwnProperty(i)&&((e=Object.create(e)).wrapped=!0),this.elementProperties.set(i,e),!e.noAccessor){let t=Symbol(),s=this.getPropertyDescriptor(i,t,e);s!==void 0&&Lo(this.prototype,i,s)}}static getPropertyDescriptor(i,e,t){let{get:s,set:o}=Oo(this.prototype,i)??{get(){return this[e]},set(r){this[e]=r}};return{get:s,set(r){let a=s?.call(this);o?.call(this,r),this.requestUpdate(i,a,t)},configurable:!0,enumerable:!0}}static getPropertyOptions(i){return this.elementProperties.get(i)??Nn}static _$Ei(){if(this.hasOwnProperty(fe("elementProperties")))return;let i=Ho(this);i.finalize(),i.l!==void 0&&(this.l=[...i.l]),this.elementProperties=new Map(i.elementProperties)}static finalize(){if(this.hasOwnProperty(fe("finalized")))return;if(this.finalized=!0,this._$Ei(),this.hasOwnProperty(fe("properties"))){let e=this.properties,t=[...Io(e),...Fo(e)];for(let s of t)this.createProperty(s,e[s])}let i=this[Symbol.metadata];if(i!==null){let e=litPropertyMetadata.get(i);if(e!==void 0)for(let[t,s]of e)this.elementProperties.set(t,s)}this._$Eh=new Map;for(let[e,t]of this.elementProperties){let s=this._$Eu(e,t);s!==void 0&&this._$Eh.set(s,e)}this.elementStyles=this.finalizeStyles(this.styles)}static finalizeStyles(i){let e=[];if(Array.isArray(i)){let t=new Set(i.flat(1/0).reverse());for(let s of t)e.unshift(yt(s))}else i!==void 0&&e.push(yt(i));return e}static _$Eu(i,e){let t=e.attribute;return t===!1?void 0:typeof t=="string"?t:typeof i=="string"?i.toLowerCase():void 0}constructor(){super(),this._$Ep=void 0,this.isUpdatePending=!1,this.hasUpdated=!1,this._$Em=null,this._$Ev()}_$Ev(){this._$ES=new Promise(i=>this.enableUpdating=i),this._$AL=new Map,this._$E_(),this.requestUpdate(),this.constructor.l?.forEach(i=>i(this))}addController(i){(this._$EO??=new Set).add(i),this.renderRoot!==void 0&&this.isConnected&&i.hostConnected?.()}removeController(i){this._$EO?.delete(i)}_$E_(){let i=new Map,e=this.constructor.elementProperties;for(let t of e.keys())this.hasOwnProperty(t)&&(i.set(t,this[t]),delete this[t]);i.size>0&&(this._$Ep=i)}createRenderRoot(){let i=this.shadowRoot??this.attachShadow(this.constructor.shadowRootOptions);return Cn(i,this.constructor.elementStyles),i}connectedCallback(){this.renderRoot??=this.createRenderRoot(),this.enableUpdating(!0),this._$EO?.forEach(i=>i.hostConnected?.())}enableUpdating(i){}disconnectedCallback(){this._$EO?.forEach(i=>i.hostDisconnected?.())}attributeChangedCallback(i,e,t){this._$AK(i,t)}_$ET(i,e){let t=this.constructor.elementProperties.get(i),s=this.constructor._$Eu(i,t);if(s!==void 0&&t.reflect===!0){let o=(t.converter?.toAttribute!==void 0?t.converter:vt).toAttribute(e,t.type);this._$Em=i,o==null?this.removeAttribute(s):this.setAttribute(s,o),this._$Em=null}}_$AK(i,e){let t=this.constructor,s=t._$Eh.get(i);if(s!==void 0&&this._$Em!==s){let o=t.getPropertyOptions(s),r=typeof o.converter=="function"?{fromAttribute:o.converter}:o.converter?.fromAttribute!==void 0?o.converter:vt;this._$Em=s;let a=r.fromAttribute(e,o.type);this[s]=a??this._$Ej?.get(s)??a,this._$Em=null}}requestUpdate(i,e,t,s=!1,o){if(i!==void 0){let r=this.constructor;if(s===!1&&(o=this[i]),t??=r.getPropertyOptions(i),!((t.hasChanged??Ln)(o,e)||t.useDefault&&t.reflect&&o===this._$Ej?.get(i)&&!this.hasAttribute(r._$Eu(i,t))))return;this.C(i,e,t)}this.isUpdatePending===!1&&(this._$ES=this._$EP())}C(i,e,{useDefault:t,reflect:s,wrapped:o},r){t&&!(this._$Ej??=new Map).has(i)&&(this._$Ej.set(i,r??e??this[i]),o!==!0||r!==void 0)||(this._$AL.has(i)||(this.hasUpdated||t||(e=void 0),this._$AL.set(i,e)),s===!0&&this._$Em!==i&&(this._$Eq??=new Set).add(i))}async _$EP(){this.isUpdatePending=!0;try{await this._$ES}catch(e){Promise.reject(e)}let i=this.scheduleUpdate();return i!=null&&await i,!this.isUpdatePending}scheduleUpdate(){return this.performUpdate()}performUpdate(){if(!this.isUpdatePending)return;if(!this.hasUpdated){if(this.renderRoot??=this.createRenderRoot(),this._$Ep){for(let[s,o]of this._$Ep)this[s]=o;this._$Ep=void 0}let t=this.constructor.elementProperties;if(t.size>0)for(let[s,o]of t){let{wrapped:r}=o,a=this[s];r!==!0||this._$AL.has(s)||a===void 0||this.C(s,void 0,o,a)}}let i=!1,e=this._$AL;try{i=this.shouldUpdate(e),i?(this.willUpdate(e),this._$EO?.forEach(t=>t.hostUpdate?.()),this.update(e)):this._$EM()}catch(t){throw i=!1,this._$EM(),t}i&&this._$AE(e)}willUpdate(i){}_$AE(i){this._$EO?.forEach(e=>e.hostUpdated?.()),this.hasUpdated||(this.hasUpdated=!0,this.firstUpdated(i)),this.updated(i)}_$EM(){this._$AL=new Map,this.isUpdatePending=!1}get updateComplete(){return this.getUpdateComplete()}getUpdateComplete(){return this._$ES}shouldUpdate(i){return!0}update(i){this._$Eq&&=this._$Eq.forEach(e=>this._$ET(e,this[e])),this._$EM()}updated(i){}firstUpdated(i){}};C.elementStyles=[],C.shadowRootOptions={mode:"open"},C[fe("elementProperties")]=new Map,C[fe("finalized")]=new Map,Ko?.({ReactiveElement:C}),(Ue.reactiveElementVersions??=[]).push("2.1.2");var kt=globalThis,On=n=>n,ze=kt.trustedTypes,In=ze?ze.createPolicy("lit-html",{createHTML:n=>n}):void 0,St="$lit$",P=`lit$${Math.random().toFixed(9).slice(2)}$`,Et="?"+P,Uo=`<${Et}>`,G=document,xe=()=>G.createComment(""),be=n=>n===null||typeof n!="object"&&typeof n!="function",At=Array.isArray,zn=n=>At(n)||typeof n?.[Symbol.iterator]=="function",$t=`[ 	
\f\r]`,ge=/<(?:(!--|\/[^a-zA-Z])|(\/?[a-zA-Z][^>\s]*)|(\/?$))/g,Fn=/-->/g,Hn=/>/g,W=RegExp(`>|${$t}(?:([^\\s"'>=/]+)(${$t}*=${$t}*(?:[^ 	
\f\r"'\`<>=]|("|')|))|$)`,"g"),Dn=/'/g,Kn=/"/g,jn=/^(?:script|style|textarea|title)$/i,Tt=n=>(i,...e)=>({_$litType$:n,strings:i,values:e}),d=Tt(1),el=Tt(2),tl=Tt(3),S=Symbol.for("lit-noChange"),h=Symbol.for("lit-nothing"),Un=new WeakMap,q=G.createTreeWalker(G,129);function Vn(n,i){if(!At(n)||!n.hasOwnProperty("raw"))throw Error("invalid template strings array");return In!==void 0?In.createHTML(i):i}var Bn=(n,i)=>{let e=n.length-1,t=[],s,o=i===2?"<svg>":i===3?"<math>":"",r=ge;for(let a=0;a<e;a++){let l=n[a],u,p,c=-1,m=0;for(;m<l.length&&(r.lastIndex=m,p=r.exec(l),p!==null);)m=r.lastIndex,r===ge?p[1]==="!--"?r=Fn:p[1]!==void 0?r=Hn:p[2]!==void 0?(jn.test(p[2])&&(s=RegExp("</"+p[2],"g")),r=W):p[3]!==void 0&&(r=W):r===W?p[0]===">"?(r=s??ge,c=-1):p[1]===void 0?c=-2:(c=r.lastIndex-p[2].length,u=p[1],r=p[3]===void 0?W:p[3]==='"'?Kn:Dn):r===Kn||r===Dn?r=W:r===Fn||r===Hn?r=ge:(r=W,s=void 0);let f=r===W&&n[a+1].startsWith("/>")?" ":"";o+=r===ge?l+Uo:c>=0?(t.push(u),l.slice(0,c)+St+l.slice(c)+P+f):l+P+(c===-2?a:f)}return[Vn(n,o+(n[e]||"<?>")+(i===2?"</svg>":i===3?"</math>":"")),t]},we=class n{constructor({strings:i,_$litType$:e},t){let s;this.parts=[];let o=0,r=0,a=i.length-1,l=this.parts,[u,p]=Bn(i,e);if(this.el=n.createElement(u,t),q.currentNode=this.el.content,e===2||e===3){let c=this.el.content.firstChild;c.replaceWith(...c.childNodes)}for(;(s=q.nextNode())!==null&&l.length<a;){if(s.nodeType===1){if(s.hasAttributes())for(let c of s.getAttributeNames())if(c.endsWith(St)){let m=p[r++],f=s.getAttribute(c).split(P),g=/([.?@])?(.*)/.exec(m);l.push({type:1,index:o,name:g[2],strings:f,ctor:g[1]==="."?Ve:g[1]==="?"?Be:g[1]==="@"?We:J}),s.removeAttribute(c)}else c.startsWith(P)&&(l.push({type:6,index:o}),s.removeAttribute(c));if(jn.test(s.tagName)){let c=s.textContent.split(P),m=c.length-1;if(m>0){s.textContent=ze?ze.emptyScript:"";for(let f=0;f<m;f++)s.append(c[f],xe()),q.nextNode(),l.push({type:2,index:++o});s.append(c[m],xe())}}}else if(s.nodeType===8)if(s.data===Et)l.push({type:2,index:o});else{let c=-1;for(;(c=s.data.indexOf(P,c+1))!==-1;)l.push({type:7,index:o}),c+=P.length-1}o++}}static createElement(i,e){let t=G.createElement("template");return t.innerHTML=i,t}};function X(n,i,e=n,t){if(i===S)return i;let s=t!==void 0?e._$Co?.[t]:e._$Cl,o=be(i)?void 0:i._$litDirective$;return s?.constructor!==o&&(s?._$AO?.(!1),o===void 0?s=void 0:(s=new o(n),s._$AT(n,e,t)),t!==void 0?(e._$Co??=[])[t]=s:e._$Cl=s),s!==void 0&&(i=X(n,s._$AS(n,i.values),s,t)),i}var je=class{constructor(i,e){this._$AV=[],this._$AN=void 0,this._$AD=i,this._$AM=e}get parentNode(){return this._$AM.parentNode}get _$AU(){return this._$AM._$AU}u(i){let{el:{content:e},parts:t}=this._$AD,s=(i?.creationScope??G).importNode(e,!0);q.currentNode=s;let o=q.nextNode(),r=0,a=0,l=t[0];for(;l!==void 0;){if(r===l.index){let u;l.type===2?u=new oe(o,o.nextSibling,this,i):l.type===1?u=new l.ctor(o,l.name,l.strings,this,i):l.type===6&&(u=new qe(o,this,i)),this._$AV.push(u),l=t[++a]}r!==l?.index&&(o=q.nextNode(),r++)}return q.currentNode=G,s}p(i){let e=0;for(let t of this._$AV)t!==void 0&&(t.strings!==void 0?(t._$AI(i,t,e),e+=t.strings.length-2):t._$AI(i[e])),e++}},oe=class n{get _$AU(){return this._$AM?._$AU??this._$Cv}constructor(i,e,t,s){this.type=2,this._$AH=h,this._$AN=void 0,this._$AA=i,this._$AB=e,this._$AM=t,this.options=s,this._$Cv=s?.isConnected??!0}get parentNode(){let i=this._$AA.parentNode,e=this._$AM;return e!==void 0&&i?.nodeType===11&&(i=e.parentNode),i}get startNode(){return this._$AA}get endNode(){return this._$AB}_$AI(i,e=this){i=X(this,i,e),be(i)?i===h||i==null||i===""?(this._$AH!==h&&this._$AR(),this._$AH=h):i!==this._$AH&&i!==S&&this._(i):i._$litType$!==void 0?this.$(i):i.nodeType!==void 0?this.T(i):zn(i)?this.k(i):this._(i)}O(i){return this._$AA.parentNode.insertBefore(i,this._$AB)}T(i){this._$AH!==i&&(this._$AR(),this._$AH=this.O(i))}_(i){this._$AH!==h&&be(this._$AH)?this._$AA.nextSibling.data=i:this.T(G.createTextNode(i)),this._$AH=i}$(i){let{values:e,_$litType$:t}=i,s=typeof t=="number"?this._$AC(i):(t.el===void 0&&(t.el=we.createElement(Vn(t.h,t.h[0]),this.options)),t);if(this._$AH?._$AD===s)this._$AH.p(e);else{let o=new je(s,this),r=o.u(this.options);o.p(e),this.T(r),this._$AH=o}}_$AC(i){let e=Un.get(i.strings);return e===void 0&&Un.set(i.strings,e=new we(i)),e}k(i){At(this._$AH)||(this._$AH=[],this._$AR());let e=this._$AH,t,s=0;for(let o of i)s===e.length?e.push(t=new n(this.O(xe()),this.O(xe()),this,this.options)):t=e[s],t._$AI(o),s++;s<e.length&&(this._$AR(t&&t._$AB.nextSibling,s),e.length=s)}_$AR(i=this._$AA.nextSibling,e){for(this._$AP?.(!1,!0,e);i!==this._$AB;){let t=On(i).nextSibling;On(i).remove(),i=t}}setConnected(i){this._$AM===void 0&&(this._$Cv=i,this._$AP?.(i))}},J=class{get tagName(){return this.element.tagName}get _$AU(){return this._$AM._$AU}constructor(i,e,t,s,o){this.type=1,this._$AH=h,this._$AN=void 0,this.element=i,this.name=e,this._$AM=s,this.options=o,t.length>2||t[0]!==""||t[1]!==""?(this._$AH=Array(t.length-1).fill(new String),this.strings=t):this._$AH=h}_$AI(i,e=this,t,s){let o=this.strings,r=!1;if(o===void 0)i=X(this,i,e,0),r=!be(i)||i!==this._$AH&&i!==S,r&&(this._$AH=i);else{let a=i,l,u;for(i=o[0],l=0;l<o.length-1;l++)u=X(this,a[t+l],e,l),u===S&&(u=this._$AH[l]),r||=!be(u)||u!==this._$AH[l],u===h?i=h:i!==h&&(i+=(u??"")+o[l+1]),this._$AH[l]=u}r&&!s&&this.j(i)}j(i){i===h?this.element.removeAttribute(this.name):this.element.setAttribute(this.name,i??"")}},Ve=class extends J{constructor(){super(...arguments),this.type=3}j(i){this.element[this.name]=i===h?void 0:i}},Be=class extends J{constructor(){super(...arguments),this.type=4}j(i){this.element.toggleAttribute(this.name,!!i&&i!==h)}},We=class extends J{constructor(i,e,t,s,o){super(i,e,t,s,o),this.type=5}_$AI(i,e=this){if((i=X(this,i,e,0)??h)===S)return;let t=this._$AH,s=i===h&&t!==h||i.capture!==t.capture||i.once!==t.once||i.passive!==t.passive,o=i!==h&&(t===h||s);s&&this.element.removeEventListener(this.name,this,t),o&&this.element.addEventListener(this.name,this,i),this._$AH=i}handleEvent(i){typeof this._$AH=="function"?this._$AH.call(this.options?.host??this.element,i):this._$AH.handleEvent(i)}},qe=class{constructor(i,e,t){this.element=i,this.type=6,this._$AN=void 0,this._$AM=e,this.options=t}get _$AU(){return this._$AM._$AU}_$AI(i){X(this,i)}},Wn={M:St,P,A:Et,C:1,L:Bn,R:je,D:zn,V:X,I:oe,H:J,N:Be,U:We,B:Ve,F:qe},zo=kt.litHtmlPolyfillSupport;zo?.(we,oe),(kt.litHtmlVersions??=[]).push("3.3.3");var qn=(n,i,e)=>{let t=e?.renderBefore??i,s=t._$litPart$;if(s===void 0){let o=e?.renderBefore??null;t._$litPart$=s=new oe(i.insertBefore(xe(),o),o,void 0,e??{})}return s._$AI(n),s};var Mt=globalThis,$=class extends C{constructor(){super(...arguments),this.renderOptions={host:this},this._$Do=void 0}createRenderRoot(){let i=super.createRenderRoot();return this.renderOptions.renderBefore??=i.firstChild,i}update(i){let e=this.render();this.hasUpdated||(this.renderOptions.isConnected=this.isConnected),super.update(i),this._$Do=qn(e,this.renderRoot,this.renderOptions)}connectedCallback(){super.connectedCallback(),this._$Do?.setConnected(!0)}disconnectedCallback(){super.disconnectedCallback(),this._$Do?.setConnected(!1)}render(){return S}};$._$litElement$=!0,$.finalized=!0,Mt.litElementHydrateSupport?.({LitElement:$});var jo=Mt.litElementPolyfillSupport;jo?.({LitElement:$});(Mt.litElementVersions??=[]).push("4.2.2");import{gateway as qa,navigate as Ga}from"/m/ui/client.js";var T={ATTRIBUTE:1,CHILD:2,PROPERTY:3,BOOLEAN_ATTRIBUTE:4,EVENT:5,ELEMENT:6},Y=n=>(...i)=>({_$litDirective$:n,values:i}),K=class{constructor(i){}get _$AU(){return this._$AM._$AU}_$AT(i,e,t){this._$Ct=i,this._$AM=e,this._$Ci=t}_$AS(i,e){return this.update(i,e)}update(i,e){return this.render(...e)}};var{I:Vo}=Wn,Gn=n=>n;var Ge=n=>n.strings===void 0,Xn=()=>document.createComment(""),re=(n,i,e)=>{let t=n._$AA.parentNode,s=i===void 0?n._$AB:i._$AA;if(e===void 0){let o=t.insertBefore(Xn(),s),r=t.insertBefore(Xn(),s);e=new Vo(o,r,n,n.options)}else{let o=e._$AB.nextSibling,r=e._$AM,a=r!==n;if(a){let l;e._$AQ?.(n),e._$AM=n,e._$AP!==void 0&&(l=n._$AU)!==r._$AU&&e._$AP(l)}if(o!==s||a){let l=e._$AA;for(;l!==o;){let u=Gn(l).nextSibling;Gn(t).insertBefore(l,s),l=u}}}return e},U=(n,i,e=n)=>(n._$AI(i,e),n),Bo={},Xe=(n,i=Bo)=>n._$AH=i,Jn=n=>n._$AH,Je=n=>{n._$AR(),n._$AA.remove()};var Yn=(n,i,e)=>{let t=new Map;for(let s=i;s<=e;s++)t.set(n[s],s);return t},ye=Y(class extends K{constructor(n){if(super(n),n.type!==T.CHILD)throw Error("repeat() can only be used in text expressions")}dt(n,i,e){let t;e===void 0?e=i:i!==void 0&&(t=i);let s=[],o=[],r=0;for(let a of n)s[r]=t?t(a,r):r,o[r]=e(a,r),r++;return{values:o,keys:s}}render(n,i,e){return this.dt(n,i,e).values}update(n,[i,e,t]){let s=Jn(n),{values:o,keys:r}=this.dt(i,e,t);if(!Array.isArray(s))return this.ut=r,o;let a=this.ut??=[],l=[],u,p,c=0,m=s.length-1,f=0,g=o.length-1;for(;c<=m&&f<=g;)if(s[c]===null)c++;else if(s[m]===null)m--;else if(a[c]===r[f])l[f]=U(s[c],o[f]),c++,f++;else if(a[m]===r[g])l[g]=U(s[m],o[g]),m--,g--;else if(a[c]===r[g])l[g]=U(s[c],o[g]),re(n,l[g+1],s[c]),c++,g--;else if(a[m]===r[f])l[f]=U(s[m],o[f]),re(n,s[c],s[m]),m--,f++;else if(u===void 0&&(u=Yn(r,f,g),p=Yn(a,c,m)),u.has(a[c]))if(u.has(a[m])){let x=p.get(r[f]),b=x!==void 0?s[x]:null;if(b===null){let v=re(n,s[c]);U(v,o[f]),l[f]=v}else l[f]=U(b,o[f]),re(n,s[c],b),s[x]=null;f++}else Je(s[m]),m--;else Je(s[c]),c++;for(;f<=g;){let x=re(n,l[g+1]);U(x,o[f]),l[f++]=x}for(;c<=m;){let x=s[c++];x!==null&&Je(x)}return this.ut=r,Xe(n,l),S}});import{components as Bt,gateway as Ae,installed as et,navigate as pr,place as hr,subscribe as mr}from"/m/ui/client.js";import{navigate as Qo}from"/m/ui/client.js";function Z(n){return typeof n=="string"&&n.trim()!==""&&!/[\r\n]/.test(n)}function ve(n){return typeof n=="number"&&Number.isFinite(n)}function N(n){return typeof n=="string"&&n!==""?n:null}function _t(n){if(typeof n!="string"||n==="")return null;try{let{protocol:i}=new URL(n,"http://home.invalid/");return i==="http:"||i==="https:"?n:null}catch{return null}}function Wo(n,i){if(i===0||!Array.isArray(n))return[];let e=[],t=new Set;for(let s of n){if(typeof s!="object"||s===null)continue;let{key:o,title:r,words:a}=s;if(typeof o!="string"||o===""||t.has(o)||!Z(r)||N(a)===null)continue;let l=s;t.add(o),e.push({key:o,title:r,words:a,needs:ve(l.needs)&&l.needs>0?l.needs:i,harness:N(l.harness),harness_label:N(l.harness_label),model:N(l.model),detail:N(l.detail),href:_t(l.href),noun:qo(l.noun)})}return e}function qo(n){if(typeof n!="object"||n===null)return null;let{one:i,many:e}=n;return Z(i)&&Z(e)?{one:i,many:e}:null}function Zn(n,i=6){if(!Array.isArray(n))return[];let e=[];for(let t of n){if(e.length===i)break;if(typeof t!="object"||t===null)continue;let s=t;if(!Z(s.label)||!ve(s.value))continue;let o=ve(s.max)&&s.max>0?s.max:null;e.push({label:s.label,value:s.value,unit:N(s.unit),max:o,tick:o!==null&&ve(s.tick)?s.tick:null,harness:N(s.harness),harness_label:N(s.harness_label)})}return e}function Qn(n){if(typeof n!="object"||n===null)return null;let i=n;if(!Array.isArray(i.parts))return null;let e=[];for(let r of i.parts)typeof r?.text!="string"||r.text===""||e.push({text:r.text,heavy:r.heavy===!0});let t=ve(i.needs)&&i.needs>0?i.needs:0,s=i.opens===!0,o=s&&i.open===!0;return{parts:e,time:typeof i.time=="string"?i.time:"",needs:t,opens:s,open:o,bare:o&&i.bare===!0,items:Wo(i.items,t),figures:Zn(i.figures,12),also:Go(i.also),unread:i.unread===!0}}function Go(n){if(typeof n!="object"||n===null)return null;let{text:i,href:e}=n,t=_t(e);return Z(i)&&t!==null?{text:i,href:t}:null}function Rt(n){let i=n.filter(t=>t.report!==null),e=t=>t.report?.needs||1/0;return i.map((t,s)=>({entry:t,at:s})).sort((t,s)=>{let[o,r]=[e(t.entry),e(s.entry)];return(o===r?0:o<r?-1:1)||t.entry.order-s.entry.order||t.at-s.at}).map(t=>t.entry)}function ei(n){return[...Rt(n),...n.filter(i=>i.report===null)]}function ti(n){return n.some(i=>(i.report?.needs??0)>0)}function ni(n){return n.opens?n.open?"held":"toggle":"link"}function Ye(n,i){return n===null||!n.opens?!1:n.open||i}var ii=1100,si=680,Ze=700,Xo=si/2,Ct=1120,Pt=600;function Nt(n){if(typeof n!="object"||n===null)return 0;let i=n.width;return typeof i=="number"&&Number.isFinite(i)&&i>0?i:0}function Lt(n,i=Xo){return n>0?`calc(50% - ${i+n/2}px)`:""}function oi(n,i,e=Ze){return n-i>=e}function Jo(n,i,e=si){let t=n-i-64;return{room:t,width:Math.max(0,Math.min(e,t))}}function ri(n,i){if(i<=0||!oi(n,i,Pt))return null;let{width:e}=Jo(n,i,Ct);return{width:e,margin:Lt(i,e/2)}}var Ot=40;function ai(n){if(typeof n!="object"||n===null)return null;let i=n.facts;if(!Array.isArray(i))return null;let e=[],t=new Set;for(let s of i){if(typeof s!="object"||s===null)continue;let{key:o,name:r,mark:a,words:l,yours:u,figures:p,work:c,since:m}=s;if(typeof o!="string"||o===""||t.has(o))continue;let f={key:o};Z(r)&&(f.name=r),(a==="working"||a==="idle")&&(f.mark=a),N(l)!==null&&(f.words=l,u===!0&&(f.yours=!0));let g=Zn(p);if(g.length>0&&(f.figures=g),typeof c=="object"&&c!==null){let{text:x,href:b}=c,v=_t(b);Z(x)&&(f.work=v===null?{text:x}:{text:x,href:v})}typeof m=="string"&&Number.isFinite(Date.parse(m))&&(f.since=m),Object.keys(f).length!==1&&(t.add(o),e.push(f))}return e}function li(n,i,e){let t=new Map,s=r=>{let a=t.get(r);return a===void 0&&t.set(r,a={}),a},o=n.map((r,a)=>({source:r,place:a})).filter(r=>r.source.about.includes(i)).sort((r,a)=>r.source.order-a.source.order||r.place-a.place);for(let{source:r}of o)for(let{key:a,...l}of r.facts??[]){let u=s(a);l.name!==void 0&&u.name===void 0&&(u.name=l.name),l.mark!==void 0&&u.mark===void 0&&(u.mark=l.mark),l.words!==void 0&&u.words===void 0&&(u.words=l.words,l.yours===!0&&(u.yours=!0)),l.figures!==void 0&&u.figures===void 0&&(u.figures=[...l.figures]),l.work!==void 0&&u.work===void 0&&(u.work=l.work),l.since!==void 0&&u.since===void 0&&(u.since=l.since)}if(i==="harness")for(let r of e){for(let a of r?.figures??[]){if(a.harness===null)continue;let l=s(a.harness);(l.figures??=[]).push(a)}for(let a of r?.items??[])a.harness===null||a.needs<Ot||(s(a.harness).notes??=[]).push(a)}return Object.assign(Object.create(null),Object.fromEntries(t))}var ui=30,It=10;function ci(n){return n.parts.map(i=>i.text).join("").trim()}var Ft="moxi-home-senders";function di(n){return n>0&&n<ui}function Ht(n){return n>=ui&&n<Ot}function Yo(n){let i=n.report;if(i===null)return[];if(i.items.length>0)return i.items.filter(t=>di(t.needs));if(!di(i.needs))return[];let e=ci(i);return e===""?[]:[{key:"line",title:n.title,words:e,needs:i.needs,harness:null,harness_label:null,model:null,detail:null,href:n.page,noun:null}]}function Zo(n){let i=n.parts.filter(e=>e.heavy);return i.length>0?i.map(e=>e.text).join(" ").trim():ci(n)}function pi(n){let i=n.map((u,p)=>({sender:u,at:p})).sort((u,p)=>u.sender.order-p.sender.order||u.at-p.at).map(u=>u.sender),e=0,t=[],s=[],o=[],r=[],a=[];for(let u of i){let p=u.report;if((u.failed||p?.unread)&&a.push(u.title),p===null)continue;if(u.tools)for(let m of p.figures)m.max===null&&(m.harness!==null?e+=m.value:m.value!==0&&t.push(`${m.value} ${m.label}`));let c=Yo(u);if(c.length>0&&s.push({key:u.key,title:u.title,page:u.page,items:c}),Ht(p.needs)){let m=Zo(p);m!==""&&o.push({key:u.key,words:m,opens:p.opens&&!u.section,page:u.page})}p.also!==null&&r.push(p.also)}let l=s.reduce((u,p)=>u+p.items.length,0);return{running:e,jobs:t.join(", "),needs:l,groups:s,failing:o,also:r,unread:a}}function hi(n){return n<=0?"":n===1?"1 needs you":`${n} need you`}function mi(n){return n>0?`${n} running`:"Nothing running"}function fi(n){return n.running===0&&n.needs===0&&n.jobs===""&&n.failing.length===0&&n.unread.length===0}function Dt(n){return n.length===0?"":`couldn't read ${n.join(", ")}`}function gi(n,i){return i||n.items.length<=It?{items:n.items,left:0}:{items:n.items.slice(0,It),left:n.items.length-It}}var xi="moxi-ui-home-count",er="moxi-home-failing",tr=/^\/m\/([a-z0-9]+(?:-[a-z0-9]+)*)\/([^?#]*)$/;function $e(n){if(n.button!==0||n.metaKey||n.ctrlKey||n.shiftKey||n.altKey)return;let i=n.currentTarget.getAttribute("href")??"",e=tr.exec(i);e!==null&&(n.preventDefault(),Qo(e[1],e[2]))}var Kt=class extends ${constructor(){super(...arguments);this.count=null;this.showing=null;this.expanded=!1;this.more=new Set}static{this.styles=E`
    :host { display: block; }
    * { box-sizing: border-box; }
    .hd { display: flex; align-items: baseline; flex-wrap: wrap; gap: 4px 18px; margin-bottom: 16px; }
    h1 { margin: 0; font-size: 24px; line-height: 1.2; font-weight: 600; }
    .cnt { display: flex; flex-wrap: wrap; gap: 2px 8px; color: var(--moxi-text-dim); font-size: 14px; }
    .cnt b { color: var(--moxi-text); font-weight: 600; }
    a { color: var(--moxi-accent); text-decoration: none; }
    a:hover { text-decoration: underline; }
    .cnt a { color: inherit; }
    .say { padding: 0; border: 0; background: none; color: var(--moxi-text); font: inherit; font-weight: 600;
           cursor: pointer; }
    .say:hover { text-decoration: underline; }
    .needs { display: inline-flex; gap: 7px; align-items: center; }
    .mk { width: 9px; height: 9px; flex: none; background: var(--moxi-state-yours);
          clip-path: polygon(50% 0, 100% 50%, 50% 100%, 0 50%); }
    .list { margin: 0 0 18px; }
    .group { margin: 0 0 12px; border: 1px solid var(--moxi-border-strong); border-radius: 10px;
             background: var(--moxi-bg-raised); overflow: clip; }
    .gh { display: flex; gap: 8px; align-items: baseline; padding: 8px 14px; color: var(--moxi-text-dim);
          font-size: 13px; }
    .gh a, .gh span.t { color: var(--moxi-text); font-weight: 600; }
    .item { display: grid; grid-template-columns: 12px 1fr auto; gap: 0 9px; align-items: baseline;
            padding: 10px 14px; border-top: 1px solid var(--moxi-border); font-size: 14px; }
    .item .mk { align-self: center; }
    .title { font-weight: 600; }
    .words { color: var(--moxi-text); }
    .detail { grid-column: 2 / -1; margin: 0; font-size: 13px; color: var(--moxi-text-dim); }
    .more { margin: 0; padding: 8px 14px; border: 0; border-top: 1px solid var(--moxi-border); width: 100%;
            background: none; color: var(--moxi-accent); font: inherit; font-size: 13px; text-align: left;
            cursor: pointer; }
    .also { margin: 0 0 6px; padding: 0 2px; font-size: 13px; }
    :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
  `}static{this.properties={count:{attribute:!1},showing:{attribute:!1},expanded:{state:!0},more:{state:!0}}}willUpdate(e){e.has("count")&&(this.count?.needs??0)===0&&(this.expanded=!1)}render(){let e=this.count;if(e===null)return h;let t=d`<span aria-hidden="true">·</span>`,s=hi(e.needs),o=Dt(e.unread);return d`<div class="hd"><h1>Home</h1><div class="cnt" data-testid="count">
        <span>${e.running>0?d`<b>${e.running}</b> running`:mi(0)}</span>
        ${s===""?h:d`${t}<button type="button" class="say needs" aria-expanded=${this.expanded}
          aria-controls="needs" @click=${()=>{this.expanded=!this.expanded}}><span class="mk"></span>${s}</button>`}
        ${e.jobs===""?h:d`${t}<span>${e.jobs}</span>`}
        ${e.failing.map(r=>d`${t}${r.opens?d`<button type="button" class="say" aria-expanded=${this.showing===r.key}
              @click=${()=>this.#e(r.key)}>${r.words}</button>`:r.page===null?d`<b>${r.words}</b>`:d`<a href=${r.page} @click=${$e}><b>${r.words}</b></a>`}`)}
        ${o===""?h:d`${t}<a href="/m/ui/modules" @click=${$e}>${o}</a>`}
        ${fi(e)?d`${t}<span>Nothing needs you</span>`:h}
      </div></div>
      ${this.expanded&&e.needs>0?this.#i(e):h}
      <slot></slot>`}#e(e){this.dispatchEvent(new CustomEvent(er,{detail:{key:e}}))}#i(e){return d`<div class="list" id="needs" data-testid="needs">
      ${e.groups.map(t=>this.#t(t))}
      ${e.also.map(t=>d`<p class="also"><a href=${t.href} @click=${$e}>${t.text}</a></p>`)}
    </div>`}#t(e){let{items:t,left:s}=gi(e,this.more.has(e.key));return d`<section class="group" data-group=${e.key} aria-label=${e.title}>
      <div class="gh">${e.page===null?d`<span class="t">${e.title}</span>`:d`<a href=${e.page} @click=${$e}>${e.title}</a>`}<span>${e.items.length}</span></div>
      ${t.map(o=>this.#n(o))}
      ${s===0?h:d`<button type="button" class="more" @click=${()=>{this.more=new Set([...this.more,e.key])}}>Show ${s} more</button>`}
    </section>`}#n(e){return d`<div class="item" data-item=${e.key}><span class="mk"></span>
      <span><span class="title">${e.title}</span> <span class="words">${e.words}</span></span>
      ${e.href===null?d`<span></span>`:d`<a href=${e.href} @click=${$e}>Open</a>`}
      ${e.detail===null?h:d`<p class="detail">${e.detail}</p>`}</div>`}};customElements.get(xi)||customElements.define(xi,Kt);var w=n=>["path",{d:n}],z=(n,i,e)=>["circle",{cx:String(n),cy:String(i),r:String(e)}],ke=(n,i,e,t,s)=>["rect",{x:String(n),y:String(i),width:String(e),height:String(t),rx:String(s)}],Cl=Object.freeze({viewBox:"0 0 16 16",fill:"none",stroke:"currentColor","stroke-width":"1.6","stroke-linecap":"round","stroke-linejoin":"round","aria-hidden":"true",focusable:"false"}),nr=w("M4 6l4 4 4-4"),ir=new Map([["home",[w("M2.5 7.5L8 3l5.5 4.5V13.5h-11z"),w("M6.5 13.5V10h3v3.5")]],["session",[ke(1.75,2.75,12.5,10.5,1.5),w("M4.5 6.5l2 1.75-2 1.75M8 10h3.5")]],["round",[w("M13 8a5 5 0 1 1-1.5-3.55"),w("M13 2.5v3h-3")]],["project",[w("M1.75 4.25a1 1 0 0 1 1-1h3.2l1.5 1.5h5.8a1 1 0 0 1 1 1v6.5a1 1 0 0 1-1 1H2.75a1 1 0 0 1-1-1z")]],["service",[ke(2,2.5,12,4.5,1),ke(2,9,12,4.5,1),w("M4.5 4.75h.01M4.5 11.25h.01")]],["hook",[z(4.5,3.5,1.5),z(4.5,12.5,1.5),z(11.5,5.5,1.5),w("M4.5 5v6M11.5 7c0 2.5-3 2.5-6 4")]],["mail",[ke(1.75,3.25,12.5,9.5,1.25),w("M2.25 4l5.75 4.5L13.75 4")]],["cache",[w("M9 1.75L3.5 9h4l-1 5.25L12.5 7h-4z")]],["usage",[w("M2 13.5h12M4 11V7M8 11V3.5M12 11V8")]],["time",[z(8,8,6),w("M8 4.5V8l2.5 1.5")]],["settings",[z(8,8,2.25),w("M8 1.75v2M8 12.25v2M1.75 8h2M12.25 8h2M3.6 3.6L5 5M11 11l1.4 1.4M3.6 12.4L5 11M11 5l1.4-1.4")]],["secret",[z(5.5,10.5,3),w("M7.7 8.3L13.5 2.5M11.5 4.5l1.5 1.5")]],["find",[z(7,7,4.5),w("M10.5 10.5L14 14")]],["add",[w("M8 3v10M3 8h10")]],["open",[nr]],["elsewhere",[w("M9 3h4v4M13 3L7.5 8.5M11 9.5V13H3V5h3.5")]],["copy",[ke(5,5,8.5,8.5,1.25),w("M11 5V3.25a1 1 0 0 0-1-1H3.25a1 1 0 0 0-1 1V10a1 1 0 0 0 1 1H5")]],["reset",[w("M5.5 3.5L2.5 6.5l3 3"),w("M2.5 6.5h7a4 4 0 0 1 0 8H7")]],["problem",[w("M8 2l6.5 11.5h-13z"),w("M8 6.5v3M8 11.5h.01")]],["about",[z(8,8,6),w("M8 7.25v4M8 5h.01")]],["done",[w("M3 8.5l3 3L13 4.5")]],["remove",[w("M4 4l8 8M12 4l-8 8")]],["start",[w("M5 3.5l7 4.5-7 4.5z")]],["hold",[w("M5.5 4v8M10.5 4v8")]],["pin",[w("M6 2.5h4l-.6 4 2.1 2.1v1H4.5v-1l2.1-2.1z"),w("M8 9.6V14")]]]),sr=Object.freeze([...ir.keys()]);var or=[...sr,"chevron"].map(n=>`[name="${n}"]`).join(", "),Pl=`
:host { display: inline-flex; flex: none; vertical-align: -3px; line-height: 0; }
:host([hidden]), :host(:not(${or})) { display: none; }
svg { width: var(--moxi-icon-size, 16px); height: var(--moxi-icon-size, 16px); overflow: visible; }
`;var Ut=3;function bi(n){let i=[];for(let e of n)if(e.state==="present")for(let t of[...e.components].sort((s,o)=>s.name<o.name?-1:1))t.home&&t.place==="block"&&!t.home_as&&!t.panel&&!t.pin_kind&&i.push({module:e.name,name:t.name,title:t.title});return i}var ae=["agents","projects","tools","log"],ar=500;function lr(n){let i=Array.isArray(n)?n:[n];return i.filter((e,t)=>(e==="session"||e==="harness")&&i.indexOf(e)===t)}function Qe(n,i){let e=[];for(let s of n)if(s.state==="present")for(let o of s.components){let r=o.home_as;if(!o.home||o.place!=="block"||r==null||!i.includes(r))continue;let a=r==="main"?[]:lr(o.about);r==="facts"&&a.length===0||e.push({module:s.name,name:o.name,title:o.title,order:typeof o.order=="number"?o.order:ar,as:r,about:a})}let t=(s,o)=>s<o?-1:s>o?1:0;return e.sort((s,o)=>s.order-o.order||t(s.module,o.module)||t(s.name,o.name))}function wi(n){return Qe(n,["row"])}function yi(n){return Qe(n,ae)}function vi(n){return n.filter(i=>i.state==="present").flatMap(i=>i.refused.filter(e=>e.home_as==="row"||ae.includes(e.home_as)).map(e=>({key:`${i.name}.${e.name}`,module:i.name,title:e.title||i.name})))}function $i(n){return Qe(n,["facts"])}function ki(n){return Qe(n,["main"])[0]??null}function zt(n,i,e){let t=typeof e=="object"&&e!==null?e:{},s=typeof t.log=="string"&&t.log?t.log:null,o=s?[`Its log: ${s}`]:[];switch(i===0?"network":t.error){case"start":{let r=typeof t.exit=="number"?t.exit:null;return{title:`${n}'s page server did not start`,lines:[r===null?"It gave no ready line within 10 s and was stopped.":`It exited with code ${r}.`,...o,"The next try is at the first request after 10 s."]}}case"unreachable":return{title:`${n}'s page server can't be reached`,lines:["The shell started it but could not connect to it.",...o]};case"upstream":return{title:`${n}'s page server gave no answer`,lines:[...o]};case"timeout":return{title:`${n}'s page server is not answering`,lines:["No answer came within 30 s."]};case"stopping":return{title:"The shell is stopping",lines:["Run moxi ui open to start it again."]};case"network":return{title:"No answer from the shell",lines:["The shell may have stopped. Run moxi ui open to start it again."]};default:return null}}async function Se(n,i,e){let t=async()=>{let l=null;try{l=await n()}catch(u){console.error(u)}if(!e()){l?.remove();return}return l},s=await t();if(s===void 0)return null;if(s!==null)return{placed:s};let o=await i();if(!e())return null;if(o!==null&&!dr(o))return{failure:o};let r=await t();if(r===void 0)return null;if(r!==null)return{placed:r};if(o===null)return{failure:null};let a=await i();return e()?{failure:a}:null}var Si=new WeakSet;function dr(n){return typeof n=="object"&&n!==null&&Si.has(n)}async function Ee(n,i){let e;try{e=await fetch(i,{credentials:"same-origin",cache:"no-store"})}catch{let s=zt(n,0,null);return s!==null&&Si.add(s),s}if(e.ok)return null;let t=null;try{t=await e.json()}catch{t=null}return zt(n,e.status,t)}function ur(n){return n.composedPath().find(e=>e instanceof HTMLElement&&e.matches("a[href], button"))??null}function cr(n,i){if(!n.control.isConnected||i.composedPath().includes(n.control)||Math.hypot(i.clientX-n.x,i.clientY-n.y)>8)return!1;let e=n.control.getBoundingClientRect();return e.left!==n.left||e.top!==n.top}function Ei(n){let i=null;n.addEventListener("pointerdown",e=>{if(i?.abort(),!e.isPrimary||e.button!==0||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;let t=ur(e);if(t===null)return;let{left:s,top:o}=t.getBoundingClientRect(),r={control:t,x:e.clientX,y:e.clientY,left:s,top:o},a=new AbortController;i=a,addEventListener("pointerup",l=>{a.abort(),cr(r,l)&&setTimeout(()=>t.click())},{signal:a.signal}),addEventListener("pointercancel",()=>a.abort(),{signal:a.signal})})}var Ai="moxi-ui-home",fr="moxi-home-row",gr="moxi-home-facts",xr=["session","harness"],br="moxi-home-side",jt="--moxi-home-side-margin",Ti="--moxi-home-side-column",Mi=1e3;function tt(n){return Bt(n.module).find(i=>i.name===n.name)?.url??""}async function Vt(n,i,e){let t=tt(i),s=await Se(()=>hr(n,i.module,i.name),async()=>t===""?"no script":await Ee(i.module,t),e);return s!==null&&"placed"in s}function wr(n){let i=n;for(;i!==null;){if(i instanceof Element&&i.id==="moxi-shell")return i.hasAttribute("data-panels");let e=i.getRootNode();i=e instanceof ShadowRoot?e.host:i.parentElement}return!1}function _i(n){let i=n.activeElement;for(;i?.shadowRoot?.activeElement;)i=i.shadowRoot.activeElement;return i}var Wt=class extends ${constructor(){super();this.modules=null;this.rows=[];this.sources=[];this.#e=new Map;this.#i=new Map;this.#t=[];this.#n=0;this.#o=document.createElement("div");this.main=null;this.loading=!1;this.#c=document.createElement("div");this.#p="";this.#b=0;this.#l=null;this.#s=null;this.#u=()=>{this.#y()};this.#a=!1;this.#w=new Map;this.#m=null;this.#o.className="facts",this.#o.hidden=!0,this.#c.addEventListener(br,e=>{e.stopPropagation(),this.#g(e.target,Nt(e.detail))}),new MutationObserver(()=>{this.#s!==null&&!this.#c.contains(this.#s)&&this.#g(null,0)}).observe(this.#c,{childList:!0,subtree:!0}),Ae()||Ei(this)}static{this.styles=E`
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
    :host([desk]) { max-width: var(${D(Ti)}, ${D(Ct)}px); padding: 32px 0 48px;
                    margin-left: var(${D(jt)}, auto); }
    .part { display: block; margin-top: 28px; }
    .section.waiting { visibility: hidden; }
    .spot.desk { min-height: 0; }
    :host([desk]) .seat { padding: 0 0 10px; margin-bottom: 18px; }
    [hidden] { display: none; }
    @media (min-width: ${D(ii)}px) {
      :host { margin-left: var(${D(jt)}, auto); }
    }
    :host-context(#moxi-shell[data-panels]) { margin-left: auto; margin-right: auto; }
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
  `}static{this.properties={modules:{state:!0},rows:{state:!0},main:{state:!0},loading:{state:!0}}}#e;#i;#t;#n;#o;#c;#p;#b;#l;#s;#u;#a;#h;#w;#m;connectedCallback(){super.connectedCallback(),addEventListener("moxi-page-frame",this.#u),this.#l=mr("ui","modules",e=>{this.modules=Array.isArray(e?.modules)?e.modules:[]})}disconnectedCallback(){super.disconnectedCallback(),removeEventListener("moxi-page-frame",this.#u),this.#l?.(),this.#l=null}willUpdate(e){if(this.#m=this.#f(),!e.has("modules")||this.modules===null)return;let t=yi(this.modules),s=Ae()?t.filter(o=>o.as==="log").map(o=>({...o,as:"row"})):t;this.#v([...wi(this.modules),...s].filter(o=>et(o.module))),this.#t=vi(this.modules.filter(o=>et(o.name))),this.#r($i(this.modules).filter(o=>et(o.module))),this.#$(),Ae()||this.#T(ki(this.modules.filter(o=>et(o.name))))}#d(){return!Ae()&&this.rows.some(e=>e.as==="tools")}updated(){let e=this.#m;this.#m=null,e!==null&&e.isConnected&&_i(document)!==e&&e.focus()}#f(){let e=this.renderRoot,t=e.activeElement;if(t===null||!e.querySelector(".rows")?.contains(t))return null;let s=_i(e);return s instanceof HTMLElement?s:null}#v(e){let t=new Map(this.rows.map(s=>[s.key,s]));this.rows=e.map(s=>{let o=`${s.module}.${s.name}`,r=tt(s),a=t.get(o);if(a!==void 0&&a.url===r&&a.as===s.as)return Object.assign(a,s);let l=document.createElement("div");l.className=s.as==="row"?"seat":"part";let u=ae.find(c=>c===s.as);l.hidden=s.as==="row"||this.#a&&u!==void 0,u!==void 0&&this.#a&&!this.#w.has(u)&&this.#w.set(u,setTimeout(()=>this.#E(u),Mi));let p={...s,key:o,url:r,host:l,report:null,clicked:!1,failed:!1,heard:!1};return l.addEventListener(fr,c=>{c.stopPropagation(),this.#_(p,c.detail)}),Vt(l,s,()=>this.rows.includes(p)).then(c=>{this.rows.includes(p)&&(c?(this.#k(p),p.as!=="row"&&this.#d()&&this.#M()):(p.failed=!0,this.requestUpdate()))}),p})}#r(e){let t=new Map(this.sources.map(s=>[s.key,s]));this.sources=e.flatMap(s=>{if(s.about.length===0)return[];let o=`${s.module}.${s.name}`,r=tt(s),a=t.get(o);if(a!==void 0&&a.url===r)return t.delete(o),[Object.assign(a,s)];let l=document.createElement("div"),u={...s,key:o,url:r,host:l,facts:null};return l.addEventListener(gr,p=>{p.stopPropagation(),u.facts=ai(p.detail),this.#$()}),Vt(l,s,()=>this.sources.includes(u)),[u]});for(let s of t.values())s.host.remove();this.#o.replaceChildren(...this.sources.map(s=>s.host))}#$(){let e=this.rows.map(t=>t.report);for(let t of xr){let s=li(this.sources,t,e),o=JSON.stringify(s);this.#e.get(t)?.json!==o&&(this.#e.set(t,{json:o,facts:s}),this.#i.clear())}for(let t of this.rows)this.#k(t)}#k(e){let t=e.host.firstElementChild;if(e.about.length===0||t===null)return;let s=e.about.join(" "),o=this.#i.get(s);if(o===void 0){let r=e.about.map(a=>this.#e.get(a)?.facts??{});o=r.length===1&&r[0]!==void 0?r[0]:r.reduce((a,l)=>Object.assign(a,l),Object.create(null)),this.#i.set(s,o)}t.facts!==o&&(t.facts=o)}#_(e,t){e.report=Qn(t),e.heard=!0,this.#$(),(e.report===null||!e.report.opens||e.report.open||this.#d()&&!Ht(e.report.needs))&&(e.clicked=!1),e.as==="row"&&this.#C(e),this.requestUpdate()}#C(e){let t=Ye(e.report,e.clicked);e.host.hidden=!t,e.host.classList.toggle("bare",e.report?.bare===!0),e.host.firstElementChild?.toggleAttribute("open",t)}#P(e){e.clicked=!e.clicked,this.#C(e),this.requestUpdate()}#g(e,t){this.#s=t>0?e:null,this.#n=t,this.#y()}#y(){let e=this.#d();if(wr(this)){this.#R("",""),this.dispatchEvent(new CustomEvent("moxi-panels-options",{detail:{width:this.#n,clear:e?Pt:Ze},bubbles:!0,composed:!0}));return}if(e){let t=ri(document.documentElement.clientWidth,this.#n);this.#R(t?.margin??"",t===null?"":`${t.width}px`)}else this.#R(Lt(this.#n),"")}#R(e,t){this.style.setProperty(jt,e),this.style.setProperty(Ti,t)}async#T(e){let t=e===null?"":`${e.module}.${e.name} ${tt(e)}`;if(t===this.#p)return;this.#p=t;let s=this.#b+=1;if(this.#c.replaceChildren(),this.main=null,this.loading=e!==null,e===null)return;let o=await Vt(this.#c,e,()=>s===this.#b);s===this.#b&&(this.loading=!1,o&&(this.main=t))}render(){if(this.modules===null)return h;let e=this.#d();this.toggleAttribute("desk",e),this.#y();let t=this.#S();if(e)return this.#F(t);let s=this.rows.filter(a=>a.as==="row"),o=Rt(s),r=Ae();return d`
      ${r?h:d`<section class="spot">${this.#c}${this.main===null&&!this.loading&&!ti(this.rows)?d`<p class="quiet">Nothing needs you.</p>`:h}</section>`}
      <nav class=${r?"rows phone":"rows"} aria-label="Now" ?hidden=${o.length===0}>
        ${ye(ei(s),a=>a.key,a=>d`<div
          class=${Ye(a.report,a.clicked)?"entry open":"entry"} data-row=${a.key}
          ?hidden=${a.report===null}>
          ${a.report===null||a.report.bare?h:this.#N(a,a.report)}${a.host}</div>`)}
      </nav><div class="held" hidden>${this.rows.filter(a=>a.as!=="row").map(a=>a.host)}</div>${this.#o}`}#L(){let e=t=>Bt(t).some(s=>s.name==="page")?`/m/${t}/${t==="ui"?"modules":""}`:null;return[...this.rows.map(t=>({key:t.key,title:t.title,order:t.order,page:e(t.module),tools:t.as==="tools",section:t.as!=="row",failed:t.failed,report:t.report,heard:t.heard||t.failed})),...this.#t.map(t=>({key:t.key,title:t.title,order:1/0,page:null,tools:!1,section:!1,failed:!0,report:null,heard:!0}))]}#S(){let e=this.#L(),t={senders:e,count:null};return dispatchEvent(new CustomEvent(Ft,{detail:t})),t.count??pi(e)}#M(){this.#a||(this.#h??=setTimeout(()=>{this.#h=void 0,this.#d()&&(this.#a=!0,this.requestUpdate())},Mi))}#E(e){clearTimeout(this.#w.get(e)),this.#w.delete(e);for(let t of this.rows)t.as===e&&(t.host.hidden=!1)}#A(){let e=new Set;if(this.#a)return e;let t=this.loading;for(let s of ae){let o=this.rows.filter(r=>r.as===s);t&&o.length>0&&e.add(s),t||=o.some(r=>!r.heard&&!r.failed)}return t||(this.#a=!0,clearTimeout(this.#h),this.#h=void 0),e}#F(e){let t=this.rows.find(r=>r.clicked&&e.failing.some(a=>a.key===r.key&&a.opens)),s=r=>{let a=this.rows.find(l=>l.key===r.detail?.key);a!==void 0&&this.#P(a)},o=this.#A();return d`<moxi-ui-home-count .count=${e} .showing=${t?.key??null} @moxi-home-failing=${s}>${t?.host??h}</moxi-ui-home-count>
      <section class="spot desk">${this.#c}</section>
      ${ae.map(r=>{let a=this.rows.filter(l=>l.as===r);return this.#w.has(r)&&a.every(l=>!l.host.hidden||l.heard||l.failed)&&this.#E(r),a.length===0?h:d`<section class=${o.has(r)?"section waiting":"section"}
          data-section=${r}>${ye(a,l=>l.key,l=>l.host)}</section>`})}
      <div class="held" hidden>${this.rows.filter(r=>r.as==="row"&&r!==t).map(r=>r.host)}</div>${this.#o}`}#N(e,t){let s=ni(t),o=Ye(t,e.clicked),r=d`<span class="label">${e.title}</span><span class="fact">${t.parts.map(l=>l.heavy?d`<span class="heavy">${l.text}</span>`:l.text)}</span><span class="time">${s==="toggle"&&o?"Hide":t.time}</span>`;if(s==="toggle")return d`<button type="button" class="row" aria-expanded=${o?"true":"false"}
        @click=${()=>this.#P(e)}>${r}</button>`;let a=e.module==="ui"?"modules":"";return s==="held"||!Bt(e.module).some(l=>l.name==="page")?d`<div class="row">${r}</div>`:d`<a class="row" href=${`/m/${e.module}/${a}`} @click=${l=>{l.button!==0||l.metaKey||l.ctrlKey||l.shiftKey||l.altKey||(l.preventDefault(),pr(e.module,a))}}>${r}</a>`}};customElements.get(Ai)||customElements.define(Ai,Wt);import{api as ot,gateway as Mr,kitStyles as _r,navigate as Rr,setAddress as Cr,subscribe as Yt,times as Zt,WaitClock as ts}from"/m/ui/client.js";import{components as yr,place as vr,readLater as $r}from"/m/ui/client.js";function Ri(n,i,e){return new Promise(t=>{$r(async()=>{let s=!1;try{s=await kr(n,i,e)}finally{t(s)}},0)})}async function kr(n,i,e){for(let t of i){if(!e.current())return!1;let s=document.createElement("div");n.append(e.card(t,s));let o=yr(t.module).find(a=>a.name===t.name)?.url,r=await Se(()=>vr(s,t.module,t.name),async()=>o===void 0?"no script":await Ee(t.module,o),e.current);if(r===null)return!1;if(!("placed"in r)){let a=document.createElement("p");a.className="small warn",a.textContent=`${t.module}'s ${t.name} could not be shown.`,s.append(a)}e.ended?.(t)}return!0}function Ci(n,i,e){return`${n} ${n===1?i:e}`}function Q(n){let i=[];for(let e of[!0,!1])for(let t of n?.rows??[])t.state==="ok"||t.state==="off"||ee(t)||t.state==="fail"!==e||i.push({module:t.module,name:t.name,failing:e,detail:t.detail||null,fix:t.fix||null});return i}function qt(n){return n!==null&&n.at!==null&&n.rows.length===0}function ee(n){return n.needs!==null&&n.needs!==void 0}function Pi(n){if(n===null||n.at===null)return[{text:"Checking…"}];if(qt(n))return[{text:"The checks could not run"},...n.error?[{text:` · ${n.error}`}]:[]];let i=Q(n),e=i.filter(o=>o.failing).length,t=i.length-e;if(i.length===0)return[{text:"All checks pass"}];let s=Ci(t,"warning","warnings");return e===0?[{text:s}]:[{text:Ci(e,"check failing","checks failing"),heavy:!0},...t?[{text:`, ${s}`}]:[]]}function Ni(n,i={}){return(n?.rows??[]).filter(s=>i.leaveOutMarked!==!0||!ee(s)).length-Q(n).length>0?"Every other check passes":""}var O="moxi",Sr=5;function Te(n){return n===O?"the core":n}function te(n){return n.length<=1?n.join(""):`${n.slice(0,-1).join(", ")} and ${n[n.length-1]}`}function M(n,i,e){return`${n} ${n===1?i:e}`}function Gt(n){return`modules/${n}`}function Jt(n,i,e){let t=n!==null&&n.at!==null,s=n?.running===!0,o=t?s?"Checking again…":`checked ${e.near(n.at)}`:"",a=Q(n).map(c=>({...c,who:Te(c.module),link:i!==null&&(c.module===O||i.has(c.module))?Gt(c.module):null})),l=null,u=a;if(a.length>Sr){let c=a.filter(m=>!m.failing);if(c.length>0){u=a.filter(f=>f.failing);let m=[...new Set(c.map(f=>f.module))].sort().map(Te);l={text:`${M(c.length,"warning","warnings")}, in ${te(m)}`,problems:c}}}let p="";return a.length>0&&Ni(n,{leaveOutMarked:!0})!==""&&(p=s?`Every other check passed at ${e.near(n?.at)}`:"Every other check passes"),{parts:Pi(n),right:o,checkAgain:!s,problems:u,folded:l,foot:p}}function Li(n,i){if(n===null)return[];let e=[{figure:n.modules.length+(n.core?1:0),text:" installed"}],t=Q(i),s=t.filter(r=>r.failing).length,o=t.length-s;return s>0&&e.push({figure:s,text:" failing"}),o>0&&e.push({figure:o,text:o===1?" warning":" warnings"}),e}function Oi(n){if(n===null||n.at===null)return null;if(qt(n))return"failed";let i=Q(n);return i.some(e=>e.failing)?"failed":i.length>0?"yours":"done"}function Ii(n){return n.failing?"failure":"waiting"}function Fi(n){return n===0?"No answer from the shell.":n===403?"This browser is signed out.":`The shell answered ${n}.`}function it(n){return n!=="ok"&&n!=="off"&&n!=="fail"}function Xt(n,i){if(i===null||i.at===null||i.rows.length===0)return null;let e=i.rows.filter(l=>l.module===n);if(e.length===0)return{text:"not checked yet",weight:"dim"};let t=e.filter(l=>!ee(l));if(t.length===0)return null;let s=t.filter(l=>l.state==="fail").length,o=t.filter(l=>it(l.state)).length,r=t.filter(l=>l.state==="ok").length,a=M(o,"warning","warnings");return s>0?{text:`${M(s,"check failing","checks failing")}${o?`, ${a}`:""}`,weight:"heavy"}:o>0?{text:a,weight:"text"}:r>0?{text:M(r,"check passes","checks pass"),weight:"dim"}:{text:`${t.length} not in use`,weight:"dim"}}function Hi(n,i){if(Xt(n,i)===null)return null;let e=i.rows.filter(t=>t.module===n&&!ee(t));return e.some(t=>t.state==="fail")?"failed":e.some(t=>it(t.state))?"yours":e.some(t=>t.state==="ok")?"done":"idle"}function L(n,i){return n<i?-1:n>i?1:0}function Di(n,i){if(n===null)return[];let e=[];n.core&&e.push({name:O,summary:"",version:n.core.version,verdict:Xt(O,i)});for(let s of n.modules)e.push({name:s.name,summary:s.summary,version:s.version,verdict:Xt(s.name,i)});let t=s=>{let o=(i?.rows??[]).filter(r=>r.module===s.name&&!ee(r));return o.some(r=>r.state==="fail")?0:o.some(r=>it(r.state))?1:2};return e.sort((s,o)=>t(s)-t(o)||L(s.name,o.name))}function Ki(n,i){return n!==null&&!n.busy&&n.at===(i?.at??null)}function Ui(n,i){if(n===0)return"No answer from the shell, so the doctor could not be read.";if(n===403)return"This browser is signed out.";let e=typeof i=="object"&&i!==null?i:{},t=e.refused??e.conflict??e.error;return typeof t=="string"&&t?t:`The shell answered ${n} for the doctor.`}var Er=8;function zi(n,i,e){return(Ki(e,i)?e.rows:i?.rows??[]).filter(s=>s.module===n&&!ee(s))}function ji(n,i,e,t){let s=Ki(e,i),o=!t||n===O?null:e?.busy?"Checking…":`Check ${n}`;if(s&&e.error)return{heading:"Checked on its own",error:e.error,problems:[],passing:[],notInUse:[],folded:null,act:o};let r=zi(n,i,e),a=Q({at:null,running:!1,rows:r,error:null}).map(m=>({...m,who:Te(m.module),link:null})),l=m=>({name:m.name,detail:m.detail||null}),u=r.filter(m=>m.state==="ok").map(l),p=r.filter(m=>m.state==="off").map(l),c=null;if(u.length>Er){let m=a.length>0?" more":"",f=p.length===0?"":`, ${p.length} ${p.length===1?"is":"are"} not in use`;c=`${u.length}${m} checks pass${f}`}return{heading:s?"Checked on its own":null,error:null,problems:a,passing:u,notInUse:p,folded:c,act:o}}function Vi(n,i){let e=zi(n,i,null),t=e.filter(l=>l.state==="fail").length,s=e.filter(l=>it(l.state)).length,o=e.filter(l=>l.state==="ok").length,r=e.filter(l=>l.state==="off").length,a=[];return t&&a.push({text:M(t,"check failing","checks failing"),weight:"heavy"}),s&&a.push({text:M(s,"warning","warnings"),weight:"text"}),o&&a.push({text:M(o,"check passes","checks pass"),weight:"dim"}),r&&a.push({text:`${r} not in use`,weight:"dim"}),a}function Bi(n,i){let e=n?.servers;if(!Array.isArray(e))return null;let t=e.filter(c=>typeof c?.module=="string"&&typeof c?.state=="string").sort((c,m)=>L(c.module,m.module));if(t.length===0)return null;let s=t.filter(c=>(c.failed_in_row??0)>=Ut),o=t.filter(c=>(c.failed_in_row??0)<Ut),r=o.filter(c=>c.state==="running"||c.state==="starting"||c.state==="draining"),a=o.filter(c=>!r.includes(c)),l=c=>typeof c=="string"&&c?i.near(c):null,u=[];for(let[c,m]of[[r.length,"running"],[a.length,"idle"],[s.length,"won't start"]])c!==0&&u.push(u.length===0?`${M(c,"page server","page servers")} ${m}`:`${c} ${m}`);let p=s.map(c=>{let m=l(c.last_exit_at);return{label:"won't start",heavy:!0,text:`${c.module} · ${M(c.failed_in_row??0,"failed start","failed starts")}${m?`, last at ${m}`:""}`}});return r.length&&p.push({label:"running",heavy:!1,text:te(r.map(c=>c.module))}),a.length&&p.push({label:"idle",heavy:!1,text:a.map(c=>{let m=l(c.last_exit_at);return m?`${c.module} since ${m}`:c.module}).join(", ")}),{line:u.join(", "),lines:p}}function Wi(n,i,e){let t=i?.modules.find(r=>r.name===n);if(n===O||t===void 0)return null;let s=(e?.rows??[]).filter(r=>r.module===n);if(e?.at==null||s.length===0||s.some(r=>r.state==="fail"))return null;let o=[...t.requires??[]].sort(L);return o.length?te(o):"the core only"}function qi(n){return n.state==="present"&&n.components.some(i=>i.name==="page")}function Gi(n,i){if(n===O||i===null||!i.modules.some(a=>a.name===n))return null;let e=i.modules.filter(a=>a.name!==n),t=e.filter(a=>(a.requires??[]).includes(n)).map(a=>a.name).sort(L),s=n==="ui"?e.filter(qi).map(a=>a.name).sort(L):[],o=e.filter(a=>!s.includes(a.name)&&(a.optional??[]).some(l=>l.extra===n&&l.installed===!0)).map(a=>a.name).sort(L),r=[];return t.length&&r.push(`${te(t)} ${t.length===1?"needs":"need"} it`),s.length&&r.push(`${te(s)} ${s.length===1?"shows its page":"show their pages"} in it`),o.length&&r.push(`${te(o)} ${o.length===1?"uses":"use"} it when it's there`),r.length?r.join(" · "):n==="ui"?"no installed module shows a page in it yet":null}function Xi(n,i){let e=[],t=i?.modules.find(s=>s.name===n);if(t!==void 0&&n!=="ui")if(t.page&&t.export_error)e.push({text:`Its page can't be served: ${t.export_error}`});else if(t.page&&!t.mounted&&t.state==="present")e.push({text:"Its page is not mounted yet."});else if(qi(t)){let s=t.components.find(o=>o.name==="page")?.title||n;e.push({text:`${s} page`,module:n,route:""})}else t.page||e.push({text:"No page of its own."});return(n===O||t?.has_settings===!0)&&e.push({text:`Settings › ${n}`,module:"ui",route:`settings/${n}`}),e}function st(n,i){let e=i?.modules.find(s=>s.name===n);if(e===void 0||e.components.length===0&&e.refused.length===0)return null;let t=bi([e]);return{titles:e.components.map(s=>s.title||s.name).join(", "),refused:e.refused.map(s=>`${s.name} is not shown: ${s.reason}`),blocks:t}}var Ar=3e3,nt=class{constructor(i,e,t,s){this.held=!0;this.#i=1;this.#e=i,this.#i=e,this.#t=t,s(()=>this.#o("cap"),Ar)}#e;#i;#t;ended(){this.#e=Math.max(0,this.#e-1),this.#n()}reading(i){this.#i=i,this.#n()}stop(){this.#o("stopped")}#n(){this.#e===0&&this.#i===0&&this.#o("ready")}#o(i){this.held&&(this.held=!1,this.#t(i))}},Tr="testing";function Ji(n,i){if(n===null||i===null||n.error)return null;let e=new Set(n.modules.map(u=>u.name)),t=n.modules.filter(u=>u.state==="absent").sort((u,p)=>L(u.name,p.name)).map(u=>({name:u.name,summary:u.summary,install:u.install,with:[...i.modules].sort((p,c)=>L(p.name,c.name)).flatMap(p=>(p.optional??[]).filter(c=>c.extra===u.name).map(c=>`With ${p.name}: ${c.sentence}`))})),s=[];for(let u of[...i.modules].sort((p,c)=>L(p.name,c.name)))for(let p of u.optional??[])p.installed||p.extra===Tr||e.has(p.extra)||s.push({module:u.name,extra:p.extra,title:`${p.extra}, an extra for ${u.name}`,sentence:p.sentence,install:`moxi install ${u.name} --with ${p.extra}`});if(t.length===0&&s.length===0)return null;let o=te([...new Set(s.map(u=>u.module))]),r=s.length?`${M(s.length,"extra","extras")} for ${o}`:"",a=t.length?M(t.length,"more module","more modules"):"";return{line:a&&r?`${a}, and ${r}`:a||r,modules:t,extras:s}}function Yi(n){return n?.error?`Could add can't be shown: ${n.error}`:""}function Zi(n,i){let e={wait:!1,open:null,shown:null,add:!1,missing:null},t=n.replace(/^\/+|\/+$/g,"").split("/");if(t[0]!=="modules"||t.length<2||t[1]==="")return e;let s=t[1];if(i===null)return{...e,wait:!0};if(s==="add"&&t.length===2&&!i.has(s))return{...e,add:!0};if(s!==O&&!i.has(s))return{...e,missing:s};let o=t[2]??"";return{...e,open:s,shown:o==="checks"||o==="components"?o:o==="servers"&&s==="ui"?"servers":null}}function Qi(n,i,e){return n===null?e?"modules/add":"modules":i===null?Gt(n):`${Gt(n)}/${i}`}function es(n){return`${n} isn't installed here.`}var ns="moxi-ui-modules",rt=400,Pr=2e3,ss="data-reading";function Nr(n){return typeof n=="object"&&n!==null&&Array.isArray(n.rows)}function Lr(n){return typeof n=="object"&&n!==null&&Array.isArray(n.modules)}function Or(n){return typeof n=="object"&&n!==null&&Array.isArray(n.modules)}function os(){return document.getElementById("moxi-panel")??document.documentElement}function Qt(){return Number(os().getAttribute(ss)??"0")||0}function is(n){return n.button===0&&!n.metaKey&&!n.ctrlKey&&!n.shiftKey&&!n.altKey}function Ir(n,i){let e=document.createElement("section");e.className="block",e.dataset.block=`${n.module}.${n.name}`;let t=document.createElement("p");return t.className="bt",t.textContent=n.title,e.append(t,i),e}var Fr=E`
  :host { display: block; min-width: 0; color: var(--moxi-text); }
  * { box-sizing: border-box; }
  /* The shell's panel already gives the page its sides and its top. */
  .moxi-page { padding: 0; }
  p { margin: 0; overflow-wrap: anywhere; }
  code { font: 12px/18px var(--moxi-font-mono); color: var(--moxi-text); overflow-wrap: anywhere; }
  a { color: var(--moxi-text); text-decoration: none; }
  a:hover { text-decoration: underline; }
  button.text { padding: 0; margin: 0; border: 0; background: none; color: var(--moxi-text); font: inherit;
                cursor: pointer; }
  button.text:hover:not(:disabled) { text-decoration: underline; }
  .moxi-button moxi-ui-icon[name="chevron"] { transition: none; }
  .moxi-button[aria-expanded="true"] moxi-ui-icon[name="chevron"] { transform: rotate(180deg); }
  :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
  .d { color: var(--moxi-text-dim); }
  .heavy { font-weight: 600; }
  .sep { margin: 0 8px; color: var(--moxi-text-dim); }
  p.state { padding: 7px 0; color: var(--moxi-text-dim); }
  .moxi-header-acts { color: var(--moxi-text-dim); font-size: var(--moxi-font-size-sm); }
  .moxi-header-acts .sep { margin: 0 2px; }
  /* A line in a box: Health's counts, Could add's offer. */
  .line { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 8px; min-height: var(--moxi-row-height);
          padding: 8px 16px; line-height: 20px; }
  .line > span { min-width: 0; overflow-wrap: anywhere; }
  .line .moxi-button { margin-left: auto; }
  /* A failing check is a failure notice, a warning a waiting notice: one neutral box, the
     problem icon in the failed state's colour or the amber diamond, the detail at 600. */
  .notices { display: grid; gap: 8px; margin-top: 8px; }
  .notice { display: grid; grid-template-columns: auto minmax(0, 1fr); column-gap: 10px; padding: 12px 16px;
            border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius-lg);
            background: var(--moxi-bg-raised); font-size: 14px; }
  .notice > .mk { display: inline-flex; align-items: center; height: 20px; }
  .notice[data-kind="failure"] > .mk { color: var(--moxi-state-failed); }
  .notice > .words { min-width: 0; overflow-wrap: anywhere; }
  .notice .sum { font-weight: 600; line-height: 20px; }
  .notice .more { margin-top: 2px; font-size: var(--moxi-font-size-sm); line-height: 18px; color: var(--moxi-text-dim); }
  .notice .more a { color: var(--moxi-text-dim); }
  .cmd { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 10px; margin-top: 6px; }
  .folded, .rest { padding: 8px 2px 0; font-size: var(--moxi-font-size-sm); line-height: 18px; color: var(--moxi-text-dim); }
  .folded { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 8px; }
  /* Installed: one table, the name first in the text colour, the rest dim. Columns are
     never sized by their content; a narrow box drops What it is, then Version, and the
     opened row says what they said. The card at 720 px and under shows every cell. */
  .mods { --moxi-row-columns: minmax(0, 1.4fr) minmax(0, 3fr) minmax(0, 1.8fr) minmax(0, 1fr); }
  .mods [slot="cell"].c-name { color: var(--moxi-text); }
  .mods .c-ver code { color: var(--moxi-text-dim); }
  .mods moxi-ui-row.stale [slot="cell"] { color: var(--moxi-text-dim); }
  .notices + .moxi-box { margin-top: 8px; }
  .det .r.if-what, .det .r.if-ver { display: none; }
  @media (min-width: 721px) {
    @container (max-width: 959px) {
      .mods { --moxi-row-columns: minmax(0, 1.4fr) minmax(0, 1.8fr) minmax(0, 1fr); }
      .mods .c-what { display: none; }
      .det .r.if-what { display: grid; }
    }
    @container (max-width: 599px) {
      .mods { --moxi-row-columns: minmax(0, 1fr) minmax(0, 1fr); }
      .mods .c-ver { display: none; }
      .det .r.if-ver { display: grid; }
    }
  }
  .verdict.failing { color: var(--moxi-text); font-weight: 600; }
  .check { padding: 5px 0; }
  .check .l { display: flex; justify-content: space-between; align-items: baseline; gap: 18px; }
  .check .l > :first-child { min-width: 0; overflow-wrap: anywhere; }
  .check .l > :last-child { flex: none; }
  .check .l .moxi-state { align-items: flex-start; }
  .check .l .mk { display: inline-flex; flex: none; align-items: center; height: 20px; }
  .check .more { padding-left: 18px; font-size: var(--moxi-font-size-sm); line-height: 18px; color: var(--moxi-text-dim); }
  .check .more a { color: var(--moxi-text-dim); }
  .check .more button.text { font-size: var(--moxi-font-size-sm); }
  /* An opened row: a dim label at the left of each line, its words kept whole. */
  .det { padding: 4px 0 0; font-size: 14px; }
  .det .r { display: grid; grid-template-columns: 88px minmax(0, 1fr); gap: 0 8px; padding: 2px 0; }
  .det .k { color: var(--moxi-text-dim); font-size: var(--moxi-font-size-sm); line-height: 20px; overflow-wrap: normal; }
  .det .f { min-width: 0; color: var(--moxi-text); }
  .det .f > .top { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: baseline; gap: 2px 18px; }
  .det .f > .top > .right { margin-left: auto; font-size: var(--moxi-font-size-sm); }
  .det .pair { display: grid; grid-template-columns: minmax(6em, max-content) minmax(0, 1fr); gap: 0 14px; }
  .det .pair > :first-child { overflow-wrap: anywhere; }
  .det .links { display: flex; flex-wrap: wrap; gap: 2px 18px; padding: 6px 0 0 96px; font-size: var(--moxi-font-size-sm); }
  .det .blocks { padding: 6px 0 0; }
  .det .blocks .placed { display: grid; gap: 10px; }
  .det .blocks[data-held] { min-height: 100vh; }
  .det .blocks[data-held] .placed { visibility: hidden; }
  .det .blocks .bt { color: var(--moxi-text-dim); font-size: var(--moxi-font-size-sm); line-height: 18px; margin-bottom: 4px; }
  .det .blocks p.reading { color: var(--moxi-text-dim); }
  /* Could add, opened: each module or extra a line of the box. */
  .add { padding: 10px 16px; border-top: 1px solid var(--moxi-border); font-size: 14px; }
  .add .nm { font-weight: 600; }
  .add .more { font-size: var(--moxi-font-size-sm); line-height: 18px; color: var(--moxi-text-dim); }
  p.tail { padding: 0 2px; color: var(--moxi-text-dim); }
`,en=class extends ${constructor(){super(...arguments);this.route="modules";this.value=null;this.checks=null;this.checksIn=!1;this.catalogue=null;this.servers=null;this.serversIn=!1;this.open=null;this.allChecks=!1;this.allServers=!1;this.add=!1;this.missing=null;this.own=null;this.asking=!1;this.pressed="";this.warningsShown=!1;this.copied=null;this.showing=null;this.#e=!Mr();this.#i=new ts(rt);this.#t=[];this.#n=null;this.#o=null;this.#c=void 0;this.#p=null;this.#l=null;this.#s=()=>{document.visibilityState==="visible"&&this.#h()}}static{this.styles=[_r,Fr]}static{this.properties={route:{type:String},value:{state:!0},checks:{state:!0},checksIn:{state:!0},catalogue:{state:!0},servers:{state:!0},serversIn:{state:!0},open:{state:!0},allChecks:{state:!0},allServers:{state:!0},add:{state:!0},missing:{state:!0},own:{state:!0},asking:{state:!0},pressed:{state:!0},warningsShown:{state:!0},copied:{state:!0},showing:{state:!0}}}#e;#i;#t;#n;#o;#c;#p;#b;#l;#s;connectedCallback(){super.connectedCallback(),this.#o=(this.getAttribute("route")??this.route??"modules").replace(/^\/+|\/+$/g,""),this.#i.start(()=>this.requestUpdate()),this.#t.push(Yt("ui","modules",e=>this.#u(e))),this.#t.push(Yt("ui","checks",e=>this.#a(e))),document.addEventListener("visibilitychange",this.#s),this.#l=new MutationObserver(()=>this.showing?.hold.reading(Qt())),this.#l.observe(os(),{attributes:!0,attributeFilter:[ss]}),this.#h()}disconnectedCallback(){super.disconnectedCallback();for(let e of this.#t)e();this.#t=[],this.#d(),this.#S(),this.#i.stop(),this.#l?.disconnect(),this.#l=null,document.removeEventListener("visibilitychange",this.#s),clearTimeout(this.#b)}#u(e){if(!Lr(e))return;if(this.value=e,this.#o!==null){let s=this.#o;this.#o=null;let o=Zi(s,this.#f());this.missing=o.missing,o.add&&this.#e&&(this.add=!0),o.open!==null&&this.#_(o.open,o.shown,!1)}let t=e.at??null;this.#e&&t!==this.#c&&(this.#c=t,this.#w())}#a(e){Nr(e)&&(this.checks=e,this.checksIn=!0)}async#h(){let e=await ot("ui","api/checks");e.status===200&&this.isConnected&&this.#a(e.data)}async#w(){let e=await ot("ui","api/catalogue");this.isConnected&&e.status===200&&Or(e.data)&&(this.catalogue=e.data)}#m(){this.#n===null&&(this.serversIn=!1,this.#n=Yt("ui","servers",e=>{this.servers=e,this.serversIn=!0}))}#d(){this.#n?.(),this.#n=null,this.servers=null,this.serversIn=!1}#f(){return this.value===null?null:new Set(this.value.modules.map(e=>e.name))}async#v(){this.asking=!0,this.pressed="";let e=await ot("ui","api/checks/run",{});this.asking=!1,e.status===200?this.#a(e.data):this.pressed=Fi(e.status)}async#r(e){let t=this.checks?.at??null;this.own={busy:!0,at:t,rows:[],error:null};let s=await ot("ui",`api/doctor?module=${encodeURIComponent(e)}`);if(this.open!==e||this.own?.busy!==!0)return;let o=s.data;s.status===200&&Array.isArray(o?.rows)?this.own={busy:!1,at:t,rows:o.rows,error:typeof o.error=="string"&&o.error?o.error:null}:this.own={busy:!1,at:t,rows:[],error:Ui(s.status,s.data)}}async#$(e){try{await navigator.clipboard.writeText(e)}catch{return}this.copied=e,clearTimeout(this.#b),this.#b=setTimeout(()=>{this.copied=null},Pr)}#k(){try{Cr("ui",Qi(this.open,this.open===null?null:this.#p,this.add))}catch{}}#_(e,t,s=!0){this.#S(),this.open!==e&&(this.own=null),this.open=e,this.add=!1,this.missing=null,this.allChecks=t==="checks",this.allServers=t==="servers",this.#p=t,e==="ui"?this.#m():this.#d(),t==="components"&&this.#L(e),s&&this.#k()}#C(){this.#S(),this.#d(),this.open=null,this.own=null,this.#k()}#P(e){this.open===e?this.#C():this.#_(e,null)}#g(e){if(this.open===null)return;let t;e==="components"?(t=this.showing===null,t?this.#L(this.open):this.#S()):e==="checks"?t=this.allChecks=!this.allChecks:t=this.allServers=!this.allServers,t?this.#p=e:this.#p===e&&(this.#p=this.showing!==null?"components":this.allServers?"servers":this.allChecks?"checks":null),this.#k()}#y(){this.add?this.add=!1:(this.#S(),this.#d(),this.open=null,this.own=null,this.add=!0),this.missing=null,this.#k()}#R(e,t){return s=>{is(s)&&(s.preventDefault(),Rr(e,t))}}#T(e){return t=>{is(t)&&(t.preventDefault(),this.#_(e,null))}}#L(e){this.#S();let t=st(e,this.value)?.blocks??[],s=new ts(rt),o={module:e,waited:s,current:!0,placed:!1,hold:new nt(t.length,Math.max(1,Qt()),()=>{o.waited.stop(),this.requestUpdate()},(r,a)=>setTimeout(r,a))};s.start(()=>this.requestUpdate()),this.showing=o}#S(){let e=this.showing;e!==null&&(e.current=!1,e.hold.stop(),e.waited.stop(),this.showing=null)}updated(){let e=this.showing;if(e===null||e.placed)return;let t=this.renderRoot.querySelector(".blocks > .placed");if(t===null)return;e.placed=!0;let s=st(e.module,this.value)?.blocks??[];Ri(t,s,{current:()=>e.current,card:Ir,ended:()=>e.hold.ended()}),e.hold.reading(Qt())}render(){if(this.value===null||!this.checksIn)return this.#i.waitedMs()>=rt?d`<div class="moxi-page"><p class="state" data-line="reading">Reading…</p></div>`:h;let e=[this.missing!==null?es(this.missing):"",this.#e?Yi(this.catalogue):""].filter(Boolean);return d`<div class="moxi-page">
        ${this.#M()}
        ${this.#F()}
        ${this.#I()}
        ${this.#e?this.#Y():h}
        ${e.map(t=>d`<p class="tail" data-line="tail">${t}</p>`)}
      </div>`}#M(){let e=Jt(this.checks,this.#f(),Zt),t=this.asking||this.checks?.running===!0,s=this.#e&&e.checkAgain&&!t,o=[e.right?d`<span data-line="checked">${e.right}</span>`:h,s?d`<button type="button" class="moxi-button moxi-small" data-action="check-again"
          @click=${()=>{this.#v()}}>Check again</button>`:h,this.pressed?d`<span data-line="pressed">${this.pressed}</span>`:h],r=Li(this.value,this.checks);return d`<header class="moxi-header">
      <div>
        <h1 class="moxi-title">Modules</h1>
        <p class="moxi-summary" data-line="summary">${r.map((a,l)=>d`${l?" · ":""}<b>${a.figure}</b>${a.text}`)}</p>
      </div>
      <div class="moxi-header-acts">${o}</div>
    </header>`}#E(e,t,s,o=null){return d`<div class="moxi-section-head"><h2 id=${e}><moxi-ui-icon name=${t}></moxi-ui-icon>${s}</h2>${o!==null?d`<span class="moxi-chip moxi-count" data-line="count">${o}</span>`:h}</div>`}#A(e){return e===null?h:d`<moxi-ui-mark plain state=${e}></moxi-ui-mark>`}#F(){let e=Jt(this.checks,this.#f(),Zt);return d`<section class="moxi-section" data-group="health" aria-labelledby="modules-health">
      ${this.#E("modules-health","about","Health")}
      <div class="moxi-box line" data-line="health">${this.#A(Oi(this.checks))}<span>${e.parts.map(t=>t.heavy?d`<span class="heavy">${t.text}</span>`:t.text)}</span></div>
      ${e.problems.length>0?d`<div class="notices">${e.problems.map(t=>this.#O(t))}</div>`:h}
      ${e.folded!==null?d`<div class="folded" data-line="folded"><span>${e.folded.text}</span><button type="button"
          class="moxi-button moxi-quiet moxi-small" data-action="show-warnings" aria-expanded=${this.warningsShown?"true":"false"}
          @click=${()=>{this.warningsShown=!this.warningsShown}}>${this.warningsShown?"Hide":"Show"}<moxi-ui-icon
          name="chevron"></moxi-ui-icon></button></div>
        ${this.warningsShown?d`<div class="notices">${e.folded.problems.map(t=>this.#O(t))}</div>`:h}`:h}
      ${e.foot?d`<p class="rest" data-line="rest">${e.foot}</p>`:h}
    </section>`}#N(e){return e.link!==null?d`<a href=${`/m/ui/${e.link}`} data-line="module" @click=${this.#T(e.module)}>${e.who}</a>`:d`<span data-line="module">${e.who}</span>`}#K(e){let t=e.fix;return t?d`<p class="cmd"><code>${t}</code><button type="button" class="moxi-button moxi-quiet moxi-small"
      data-action="copy" aria-label=${`Copy the fix for ${e.name}`} @click=${()=>{this.#$(t)}}>${this.copied===t?"Copied":"Copy"}</button></p>`:h}#O(e){let t=Ii(e),s=d`<span class=${e.failing?"heavy":""} data-line="state">${e.failing?"failing":"warning"}</span>`,o=t==="failure"?d`<moxi-ui-icon name="problem"></moxi-ui-icon>`:d`<moxi-ui-mark plain state="yours"></moxi-ui-mark>`,r=`${e.module}.${e.name}`;return!this.#e||e.detail===null?d`<div class="notice" data-check=${r} data-kind=${t}><span class="mk">${o}</span><div class="words">
        <p class="sum">${this.#N(e)}<span class="sep">·</span>${e.name}</p>
        <p class="more">${s}</p></div></div>`:d`<div class="notice" data-check=${r} data-kind=${t}><span class="mk">${o}</span><div class="words">
      <p class="sum">${e.detail}</p>
      <p class="more">${this.#N(e)}<span class="sep">·</span>${e.name}<span class="sep">·</span>${s}</p>
      ${this.#K(e)}
    </div></div>`}#H(e){let t=d`<span class=${e.failing?"heavy":"moxi-need"}>${e.failing?"failing":"warning"}</span>`,s=`${e.module}.${e.name}`,o=d`<span class="mk">${this.#A(e.failing?"failed":"yours")}</span>`;return!this.#e||e.detail===null?d`<div class="check" data-check=${s}><div class="l"><span class="moxi-state">${o}<span>${e.name}</span></span>${t}</div></div>`:d`<div class="check" data-check=${s}>
      <div class="l"><span class="moxi-state">${o}<span>${e.detail}</span></span>${t}</div>
      <div class="l more"><span>${e.name}</span><span></span></div>
      ${e.fix?d`<div class="more">${this.#K(e)}</div>`:h}
    </div>`}#I(){let e=this.value,t=Di(e,this.checks),s=!!e.error,o=e.modules.length+(e.core?1:0);return d`<section class="moxi-section" data-group="installed" aria-labelledby="modules-installed">
      ${this.#E("modules-installed","project","Installed",String(o))}
      ${e.error?d`<div class="notices failed"><div class="notice" data-kind="failure" data-line="error"><span class="mk"><moxi-ui-icon
          name="problem"></moxi-ui-icon></span><div class="words"><p class="sum">${e.error}</p></div></div></div>`:h}
      ${t.length===0?d`<moxi-ui-empty icon="project" line="No module is listed."></moxi-ui-empty>`:d`<div
        class="moxi-box">
        <div class="moxi-table mods" role="table" aria-labelledby="modules-installed">
          <div class="moxi-labels" role="row">
            <div role="columnheader" class="c-name">Module</div>
            <div role="columnheader" class="c-what">What it is</div>
            <div role="columnheader" class="c-state">State</div>
            <div role="columnheader" class="c-ver">Version</div>
            <div role="columnheader"><span class="moxi-visually-hidden">Open</span></div>
          </div>
          ${ye(t,r=>r.name,r=>this.#x(r,s))}
        </div></div>`}
    </section>`}#x(e,t){let s=this.open===e.name,o=e.verdict,r=o===null?h:d`<span class="moxi-state">${this.#A(Hi(e.name,this.checks))}<span
      class=${o.weight==="heavy"?"verdict failing":o.weight==="text"?"verdict moxi-need":"verdict"}
      data-line="verdict">${o.text}</span></span>`;return d`<moxi-ui-row class=${t?"item stale":"item"} layout="table" toggles name=${Te(e.name)}
        data-module=${e.name} data-open=${s?"true":"false"} ?open=${s}
        @moxi-row-toggle=${()=>this.#P(e.name)}>
      <div slot="cell" role="cell" class="c-name" data-line="name">${e.name}</div>
      <div slot="cell" role="cell" class="c-what" data-line="summary">${e.summary}</div>
      <div slot="cell" role="cell" class="c-state">${r}</div>
      <div slot="cell" role="cell" class="c-ver" data-label="Version">${e.version?d`<code data-line="version">${e.version}</code>`:h}</div>
      ${s?this.#X(e):h}
    </moxi-ui-row>`}#X(e){let t=e.name;if(t==="ui"&&!this.serversIn)return d`<div class="det" data-part="opened" data-waiting></div>`;let s=t==="ui"?Bi(this.servers,Zt):null,o=Wi(t,this.value,this.checks),r=Gi(t,this.value),a=st(t,this.value),l=this.#e?Xi(t,this.value):[];return d`<div class="det" data-part="opened">
      ${e.summary?d`<div class="r if-what" data-line="What it is"><span class="k">What it is</span><div class="f">
        <p>${e.summary}</p></div></div>`:h}
      ${e.version?d`<div class="r if-ver" data-line="Version"><span class="k">Version</span><div class="f">
        <p><code>${e.version}</code></p></div></div>`:h}
      ${this.#e?this.#B(t):this.#J(t)}
      ${s!==null?d`<div class="r" data-line="Servers"><span class="k">Servers</span><div class="f">
          <div class="top"><span>${s.line}<span class="sep">·</span><button type="button" class="text" data-action="show-servers"
            aria-expanded=${this.allServers?"true":"false"}
            @click=${()=>this.#g("servers")}>${this.allServers?"Hide":"Show"}</button></span></div>
          ${this.allServers?s.lines.map(u=>d`<div class="pair" data-server=${u.label}>
            <span class=${u.heavy?"heavy":"d"}>${u.label}</span><span class=${u.heavy?"heavy":""}>${u.text}</span>
          </div>`):h}
        </div></div>`:h}
      ${o!==null?d`<div class="r" data-line="Requires"><span class="k">Requires</span><div class="f">
        <p>${o}</p></div></div>`:h}
      ${r!==null?d`<div class="r" data-line="Used by"><span class="k">Used by</span><div class="f">
        <p>${r}</p></div></div>`:h}
      ${l.length?d`<div class="links" data-part="foot">${l.map(u=>this.#D(u))}</div>`:h}
      ${a!==null?this.#z(t,a):h}
    </div>`}#D(e){if(e.module===void 0)return d`<span class="d" data-line="foot">${e.text}</span>`;let t=e.module,s=e.route??"";return d`<a href=${`/m/${t}/${s}`} data-line="foot" @click=${this.#R(t,s)}>${e.text}</a>`}#B(e){let t=ji(e,this.checks,this.own,!0),s=this.allChecks,o=t.act===null?h:this.own?.busy?d`<span class="right d" role="status">${t.act}</span>`:d`<button type="button" class="right moxi-button moxi-small" data-action="check-one"
          @click=${()=>{this.#r(e)}}>${t.act}</button>`,r=t.folded===null||s;if(!(t.heading!==null||t.problems.length>0||t.passing.length>0||t.notInUse.length>0)&&t.act===null)return h;let l=r&&t.notInUse.length>0?d`<div class="r" data-line="Not in use"><span
        class="k">Not in use</span><div class="f">${this.#U(t.notInUse)}</div></div>`:h;return d`<div class="r" data-line="Checks"><span class="k">Checks</span><div class="f">
        <div class="top">${t.heading!==null?d`<span class="d" data-line="own">${t.heading}</span>`:d`<span></span>`}${o}</div>
        ${t.error!==null?d`<p class="d" data-line="own-error">${t.error}</p>`:h}
        ${t.problems.map(u=>this.#H(u))}
        ${t.folded!==null?d`<p class="d" data-line="passing">${t.folded}<span class="sep">·</span><button type="button"
            class="text" data-action="show-checks" aria-expanded=${s?"true":"false"}
            @click=${()=>this.#g("checks")}>${s?"Hide":"Show"}</button></p>`:h}
        ${r?this.#U(t.passing):h}
      </div></div>
      ${l}`}#U(e){return e.map(t=>d`<div class="pair" data-row=${t.name}><span>${t.name}</span><span
      class="d">${t.detail??""}</span></div>`)}#J(e){let t=Vi(e,this.checks);return t.length===0?h:d`<div class="r" data-line="Checks"><span class="k">Checks</span><div class="f"><p>${t.map((s,o)=>d`${o?", ":""}<span class=${s.weight==="heavy"?"heavy":s.weight==="dim"?"d":""}>${s.text}</span>`)}</p></div></div>`}#z(e,t){let s=this.showing!==null&&this.showing.module===e?this.showing:null,o=s!==null&&s.hold.held;return d`<div class="r" data-line="Components"><span class="k">Components</span><div class="f">
        <div class="top"><span>${t.titles}</span>${t.blocks.length?d`<button type="button" class="right text"
          data-action="show-components" aria-expanded=${s!==null?"true":"false"}
          @click=${()=>this.#g("components")}>${s!==null?"Hide":"Show"}</button>`:h}</div>
        ${t.refused.map(r=>d`<p class="d">${r}</p>`)}
      </div></div>
      ${s!==null?d`<div class="blocks" ?data-held=${o}>${o&&s.waited.waitedMs()>=rt?d`<p class="reading" data-line="reading">Reading…</p>`:h}<div class="placed"></div></div>`:h}`}#Y(){let e=Ji(this.catalogue,this.value);return e===null?h:d`<section class="moxi-section" data-group="add" aria-labelledby="modules-add">
      ${this.#E("modules-add","add","Could add")}
      <div class="moxi-box">
        <div class="line" data-line="add"><span>${e.line}</span><button type="button" class="moxi-button moxi-quiet moxi-small"
          data-action="show-add" aria-expanded=${this.add?"true":"false"} @click=${()=>this.#y()}
          >${this.add?"Hide":"Show"}<moxi-ui-icon name="chevron"></moxi-ui-icon></button></div>
        ${this.add?d`
          ${e.modules.map(t=>d`<div class="add" data-add=${t.name}>
            <p class="nm">${t.name}</p>
            ${t.summary?d`<p class="more">${t.summary}</p>`:h}
            ${t.with.map(s=>d`<p class="more">${s}</p>`)}
            ${this.#j(t.install)}
          </div>`)}
          ${e.extras.map(t=>d`<div class="add" data-add=${`${t.module}[${t.extra}]`}>
            <p class="nm">${t.title}</p>
            ${t.sentence?d`<p class="more">${t.sentence}</p>`:h}
            ${this.#j(t.install)}
          </div>`)}`:h}
      </div>
    </section>`}#j(e){return e?d`<p class="cmd"><code>${e}</code><button type="button" class="moxi-button moxi-quiet moxi-small" data-action="copy"
      aria-label=${`Copy ${e}`} @click=${()=>{this.#$(e)}}>${this.copied===e?"Copied":"Copy"}</button></p>`:h}};customElements.get(ns)||customElements.define(ns,en);var I=Y(class extends K{constructor(n){if(super(n),n.type!==T.PROPERTY&&n.type!==T.ATTRIBUTE&&n.type!==T.BOOLEAN_ATTRIBUTE)throw Error("The `live` directive is not allowed on child or event bindings");if(!Ge(n))throw Error("`live` bindings can only contain a single expression")}render(n){return n}update(n,[i]){if(i===S||i===h)return i;let e=n.element,t=n.name;if(n.type===T.PROPERTY){if(i===e[t])return S}else if(n.type===T.BOOLEAN_ATTRIBUTE){if(!!i===e.hasAttribute(t))return S}else if(n.type===T.ATTRIBUTE&&e.getAttribute(t)===i+"")return S;return Xe(n),i}});var Me=(n,i)=>{let e=n._$AN;if(e===void 0)return!1;for(let t of e)t._$AO?.(i,!1),Me(t,i);return!0},at=n=>{let i,e;do{if((i=n._$AM)===void 0)break;e=i._$AN,e.delete(n),n=i}while(e?.size===0)},rs=n=>{for(let i;i=n._$AM;n=i){let e=i._$AN;if(e===void 0)i._$AN=e=new Set;else if(e.has(n))break;e.add(n),Kr(i)}};function Hr(n){this._$AN!==void 0?(at(this),this._$AM=n,rs(this)):this._$AM=n}function Dr(n,i=!1,e=0){let t=this._$AH,s=this._$AN;if(s!==void 0&&s.size!==0)if(i)if(Array.isArray(t))for(let o=e;o<t.length;o++)Me(t[o],!1),at(t[o]);else t!=null&&(Me(t,!1),at(t));else Me(this,n)}var Kr=n=>{n.type==T.CHILD&&(n._$AP??=Dr,n._$AQ??=Hr)},lt=class extends K{constructor(){super(...arguments),this._$AN=void 0}_$AT(i,e,t){super._$AT(i,e,t),rs(this),this.isConnected=i._$AU}_$AO(i,e=!0){i!==this.isConnected&&(this.isConnected=i,i?this.reconnected?.():this.disconnected?.()),e&&(Me(this,i),at(this))}setValue(i){if(Ge(this._$Ct))this._$Ct._$AI(i,this);else{let e=[...this._$Ct._$AH];e[this._$Ci]=i,this._$Ct._$AI(e,this,0)}}disconnected(){}reconnected(){}};var tn=new WeakMap,as=Y(class extends lt{render(n){return h}update(n,[i]){let e=i!==this.G;return e&&this.rt(void 0),(e||this.lt!==this.ct)&&(this.G=i,this.ht=n.options?.host,this.rt(this.ct=n.element)),h}rt(n){if(this.G!==void 0)if(this.isConnected||(n=void 0),typeof this.G=="function"){let i=this.ht??globalThis,e=tn.get(i);e===void 0&&(e=new WeakMap,tn.set(i,e)),e.get(this.G)!==void 0&&this.G.call(this.ht,void 0),e.set(this.G,n),n!==void 0&&this.G.call(this.ht,n)}else this.G.value=n}get lt(){return typeof this.G=="function"?tn.get(this.ht??globalThis)?.get(this.G):this.G?.value}disconnected(){this.lt===this.ct&&this.rt(void 0)}reconnected(){this.rt(this.ct)}});import{api as Ie,components as Ta,holdLeave as Ma,installed as _a,kitStyles as Ra,setAddress as ko,setTheme as Ca,times as So}from"/m/ui/client.js";var ls="Phone",ds="No phone is paired.",us="The pairing link is too long for a QR code; open it on the phone by hand.",cs="That pairing code has expired.",ps="The phone then asks for a name and a passkey. It will read Moxi's pages; it cannot launch, send or change a setting.",nn="Pair a phone",hs="Copy the link instead",ms="Activity",fs="Nothing yet.";var Ur=["internet","tailnet"];function _e(n){return typeof n=="string"&&n!==""?n:null}function gs(n){if(typeof n!="object"||n===null)return null;let i=n;if(typeof i.installed!="boolean"||typeof i.switch!="boolean"||typeof i.on!="boolean")return null;let e=typeof i.port=="number"&&Number.isInteger(i.port)?i.port:null,t=typeof i.exposure=="string"&&Ur.includes(i.exposure)?i.exposure:null;return{installed:i.installed,switch:i.switch,on:i.on,host:_e(i.host),port:e,exposure:t,reads_only:i.reads_only===!0,problem:_e(i.problem)}}function le(n,i,e){if(n===0)return`No answer from the shell, so ${e} failed.`;if(n===403)return"This browser is signed out.";let t=typeof i=="object"&&i!==null?i:{};return _e(t.refused)??_e(t.conflict)??_e(t.error)??`The shell answered ${n} for ${e}.`}function xs(n,i){return`The phone's state can't be read: ${le(n,i,"reading it")}`}function bs(n){if(!n.switch)return null;if(n.on){let t=[n.host!==null?`At ${n.host}${n.port!==null?`:${n.port}`:""}.`:null,n.reads_only?"Phones read only.":null].filter(s=>s!==null);return t.length>0?t.join(" "):null}let i=n.problem?.trim().replace(/\.+$/,"")??"";return i!==""?`Phones can't reach it now: ${i}.`:"Phones can't reach it now."}function sn(n){return Number.isFinite(n)&&n>0?n:null}function zr(n,i,e){let t=sn(n);return t===null?"never":e.near(t,{now:i.getTime()/1e3,sayToday:!0,words:!0})}function jr(n,i){let e=sn(n);return e===null?"":i.clock(e)}function ws(n,i,e){let t=sn(n.created),s=[`paired ${t===null?"never":e.date(t,{now:i.getTime()/1e3,words:!0})}`,`last sign-in ${zr(n.used,i,e)}`,n.passkey?"passkey":"no passkey"];return n.stale&&s.push("the address changed; pair it again"),s.join(" · ")}function ys(n){return{ask:`Revoke ${n}?`,why:"It is signed out within two seconds and must be paired again to come back.",keep:"Keep it",button:`Revoke ${n}`}}function vs(n){return n.passkey?`Revoked ${n.name}. Its passkey stays on the phone until you remove it in the phone's settings.`:`Revoked ${n.name}.`}function $s(n,i){return n.find(e=>!i.has(e.id))??null}function ks(n){return`Paired: ${n}.`}function Ss(n,i,e){let t=jr(n,e),s=i==="tailnet"?", and only for a phone on your tailnet":"";return{lead:"Scan this with the phone's camera.",rest:`It works once${t?`, until ${t}`:""}${s}.`}}function Es(n,i,e){let t=new Map(i.map(s=>[s.id,s.name]));return[...n].filter(([,s])=>s.length>0).map(([s,o])=>`${t.get(s)??s} signed in ${o.map(r=>e.moment(r,{showSeconds:!0})).join(", ")}.`)}var dt="moxi-install-choices";import{api as ut,times as ct}from"/m/ui/client.js";var As=[-1,10,16,26,18,24,16,18,22,22,26,30,22,22,24,24,28,28,26,26,26,26,28,28,28,28,28,28,28,28,28,28,28,28,28,28,28,28,28,28,28],Ts=[-1,1,1,1,2,2,4,4,4,5,5,5,8,9,9,10,10,11,13,14,16,17,17,18,20,21,23,25,26,28,29,31,33,35,37,38,40,43,45,47,49],Vr=0;function R(n,i){return(n>>>i&1)!==0}function Ms(n){let i=(16*n+128)*n+64;if(n>=2){let e=Math.floor(n/7)+2;i-=(25*e-10)*e-55,n>=7&&(i-=36)}return i}function Br(n){return Math.floor(Ms(n)/8)-As[n]*Ts[n]}function Wr(n){if(n===1)return[];let i=Math.floor(n/7)+2,e=Math.floor((n*8+i*3+5)/(i*4-4))*2,t=[6];for(let s=n*4+10;t.length<i;s-=e)t.splice(1,0,s);return t}function on(n,i){let e=0;for(let t=7;t>=0;t--)e=e<<1^(e>>>7)*285,e^=(i>>>t&1)*n;return e}function qr(n){let i=new Array(n).fill(0);i[n-1]=1;let e=1;for(let t=0;t<n;t++){for(let s=0;s<i.length;s++)i[s]=on(i[s],e),s+1<i.length&&(i[s]^=i[s+1]);e=on(e,2)}return i}function Gr(n,i){let e=new Array(i.length).fill(0);for(let t of n){let s=t^e.shift();e.push(0),i.forEach((o,r)=>{e[r]^=on(o,s)})}return e}function Xr(n,i){let e=Ts[i],t=As[i],s=Math.floor(Ms(i)/8),o=e-s%e,r=Math.floor(s/e),a=qr(t),l=[];for(let p=0,c=0;p<e;p++){let m=n.slice(c,c+r-t+(p<o?0:1));c+=m.length;let f=Gr(m,a);p<o&&m.push(0),l.push(m.concat(f))}let u=[];for(let p=0;p<l[0].length;p++)l.forEach((c,m)=>{(p!==r-t||m>=o)&&u.push(c[p])});return u}function Jr(n,i){let e=Br(i)*8,t=[],s=(a,l)=>{for(let u=l-1;u>=0;u--)t.push(a>>>u&1)},o=i<=9?8:16;if(n.length>=2**o)return null;s(4,4),s(n.length,o);for(let a of n)s(a,8);if(t.length>e)return null;s(0,Math.min(4,e-t.length)),s(0,(8-t.length%8)%8);let r=[];for(let a=0;a<t.length;a+=8)r.push(t.slice(a,a+8).reduce((l,u)=>l<<1|u,0));for(let a=236;r.length<e/8;a^=253)r.push(a);return r}var rn=class{constructor(i){this.version=i,this.size=i*4+17,this.dark=Array.from({length:this.size},()=>new Array(this.size).fill(!1)),this.fixed=Array.from({length:this.size},()=>new Array(this.size).fill(!1))}set(i,e,t){this.dark[e][i]=t,this.fixed[e][i]=!0}patterns(){let{size:i}=this;for(let s=0;s<i;s++)this.set(6,s,s%2===0),this.set(s,6,s%2===0);for(let[s,o]of[[3,3],[i-4,3],[3,i-4]])for(let r=-4;r<=4;r++)for(let a=-4;a<=4;a++){let l=s+a,u=o+r,p=Math.max(Math.abs(a),Math.abs(r));l>=0&&l<i&&u>=0&&u<i&&this.set(l,u,p!==2&&p!==4)}let e=Wr(this.version),t=e.length-1;if(e.forEach((s,o)=>e.forEach((r,a)=>{if(!(o===0&&a===0||o===0&&a===t||o===t&&a===0))for(let l=-2;l<=2;l++)for(let u=-2;u<=2;u++)this.set(s+u,r+l,Math.max(Math.abs(u),Math.abs(l))!==1)})),this.format(0),this.version>=7){let s=this.version;for(let r=0;r<12;r++)s=s<<1^(s>>>11)*7973;let o=this.version<<12|s;for(let r=0;r<18;r++){let a=i-11+r%3,l=Math.floor(r/3);this.set(a,l,R(o,r)),this.set(l,a,R(o,r))}}}format(i){let e=Vr<<3|i,t=e;for(let r=0;r<10;r++)t=t<<1^(t>>>9)*1335;let s=(e<<10|t)^21522,{size:o}=this;for(let r=0;r<=5;r++)this.set(8,r,R(s,r));this.set(8,7,R(s,6)),this.set(8,8,R(s,7)),this.set(7,8,R(s,8));for(let r=9;r<15;r++)this.set(14-r,8,R(s,r));for(let r=0;r<8;r++)this.set(o-1-r,8,R(s,r));for(let r=8;r<15;r++)this.set(8,o-15+r,R(s,r));this.set(8,o-8,!0)}place(i){let{size:e}=this,t=0;for(let s=e-1;s>=1;s-=2){s===6&&(s=5);for(let o=0;o<e;o++)for(let r=0;r<2;r++){let a=s-r,l=(s+1&2)===0?e-1-o:o;!this.fixed[l][a]&&t<i.length*8&&(this.dark[l][a]=R(i[t>>>3],7-(t&7)),t++)}}}mask(i){for(let e=0;e<this.size;e++)for(let t=0;t<this.size;t++)!this.fixed[e][t]&&Yr[i](t,e)&&(this.dark[e][t]=!this.dark[e][t])}},Yr=[(n,i)=>(n+i)%2===0,(n,i)=>i%2===0,n=>n%3===0,(n,i)=>(n+i)%3===0,(n,i)=>(Math.floor(n/3)+Math.floor(i/2))%2===0,(n,i)=>n*i%2+n*i%3===0,(n,i)=>(n*i%2+n*i%3)%2===0,(n,i)=>((n+i)%2+n*i%3)%2===0];function Zr(n){let i=n.length,e=0,t=[];for(let a=0;a<i;a++)t.push(n[a]),t.push(n.map(l=>l[a]));let s=[!0,!1,!0,!0,!0,!1,!0];for(let a of t){for(let l=0;l<i;){let u=l;for(;u<i&&a[u]===a[l];)u++;u-l>=5&&(e+=u-l-2),l=u}for(let l=0;l+7<=i;l++){if(!s.every((p,c)=>a[l+c]===p))continue;let u=(p,c)=>{for(let m=1;m<=4;m++){let f=p+c*m;if(f>=0&&f<i&&a[f])return!1}return!0};u(l,-1)&&(e+=40),u(l+6,1)&&(e+=40)}}for(let a=0;a+1<i;a++)for(let l=0;l+1<i;l++){let u=n[a][l];u===n[a][l+1]&&u===n[a+1][l]&&u===n[a+1][l+1]&&(e+=3)}let o=i*i,r=n.reduce((a,l)=>a+l.filter(Boolean).length,0);return e+=Math.max(0,Math.ceil(Math.abs(r*20-o*10)/o)-1)*10,e}function _s(n,i){let e=new TextEncoder().encode(n);for(let t=1;t<=40;t++){let s=Jr(e,t);if(s===null)continue;let o=Xr(s,t),r=i===void 0?[0,1,2,3,4,5,6,7]:[i],a=null;for(let u of r){let p=new rn(t);p.patterns(),p.place(o),p.mask(u),p.format(u);let c=r.length===1?0:Zr(p.dark);(a===null||c<a.score)&&(a={mask:u,score:c,dark:p.dark})}let l=a;return{version:t,mask:l.mask,size:t*4+17,dark:l.dark}}throw new RangeError("the text is too long for a QR code")}function Rs(n){let i=[];return n.dark.forEach((e,t)=>e.forEach((s,o)=>{s&&i.push(`M${o} ${t}h1v1h-1z`)})),i.join("")}var Cs="moxi-ui-phones",ea=2e3,de=null;function ta(n){return ct.moment(n,{showSeconds:!0})}var an=class extends ${constructor(){super(...arguments);this.state=null;this.pairing=!1;this.#e=null;this.#i=null;this.#t=null;this.#n=new Set;this.#o=!1;this.#c=!1;this.#p=null;this.#b=null;this.#l=!1;this.#s=null;this.#u=null;this.#a=!1;this.#h=null;this.#w=new Map;this.#m=null;this.#d=!1;this.#f=null;this.#v=null;this.#r=null;this.#$=()=>{document.visibilityState==="visible"&&this.#g()}}static{this.styles=E`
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
  `}static{this.properties={state:{attribute:!1},pairing:{type:Boolean}}}#e;#i;#t;#n;#o;#c;#p;#b;#l;#s;#u;#a;#h;#w;#m;#d;#f;#v;#r;#$;connectedCallback(){super.connectedCallback(),document.addEventListener("visibilitychange",this.#$),de!==null&&de.code.until*1e3>Date.now()&&(this.#t=de.code,this.#n=de.known,this.#o=!0,this.#E()),de=null,this.#r=setInterval(()=>{this.#g()},3e4),this.#g()}disconnectedCallback(){super.disconnectedCallback(),document.removeEventListener("visibilitychange",this.#$),this.#r!==null&&clearInterval(this.#r),this.#r=null,this.#f!==null&&clearTimeout(this.#f),this.#A(),de=this.#t!==null&&this.#t.until*1e3>Date.now()?{code:this.#t,known:this.#n}:null}willUpdate(e){e.has("pairing")&&!this.pairing&&(this.#o=!1,this.#t!==null&&(this.#t=null,this.#A()))}updated(e){super.updated(e),this.pairing&&this.#t===null&&!this.#o&&!this.#c&&this.state?.on===!0&&this.#L()}render(){let e=this.#e??[];return d`<div data-part="phones">
      ${this.#i!==null?d`<p class="dim" data-line="devices-failed">${this.#i}
          <button type="button" class="link x" @click=${()=>{this.#g()}}>Try again</button></p>`:this.#e!==null&&e.length===0?d`<p class="dim" data-line="no-phone">${ds}</p>`:e.map(t=>this.#k(t))}
      ${this.#u!==null?d`<p class="dim" role="status" data-line="revoked">${this.#u}</p>`:h}
      ${this.state?.on===!0?this.#_():h}
      ${this.#C()}
    </div>`}#k(e){let t=this.#b===e.id,s=ys(e.name);return d`<div class="dev" data-device=${e.id}>
        <span><span data-line="name">${e.name}</span><span class="d" data-line="device">${ws(e,new Date,ct)}</span></span>
        <button type="button" class=${t?"link x":"link"} data-act="revoke" ?disabled=${this.#l}
          @click=${()=>this.#N(e.id)}>Revoke</button>
      </div>
      ${t?d`<div class="devc" data-part="revoke" data-device=${e.id}>
          <span class="msg"><b class="w">${s.ask}</b> ${s.why}
            ${this.#s!==null?d`<span data-line="revoke-failed">${this.#s}</span>`:h}</span>
          <span class="btns"><button type="button" class="link x" ?disabled=${this.#l}
              @click=${()=>this.#K()}>${s.keep}</button>
            <button type="button" class="btn" ?disabled=${this.#l} @click=${()=>{this.#O(e)}}
              >${s.button}</button></span>
        </div>`:h}`}#_(){let e=this.#t,t=this.#p!==null?d`<p class="dim" role="status" data-line="pair-note">${this.#p.text}</p>`:h;if(e===null)return d`<div class="dev"><button type="button" class="link x" data-act="pair" ?disabled=${this.#c}
          @click=${()=>this.#T()}>${nn}</button><span></span></div>${t}`;let s=Ss(e.until,this.state?.exposure??null,ct),o=e.size+8;return d`<div class="dev"><span>${nn}</span>
        <button type="button" class="link" data-act="close" @click=${()=>this.#S(null)}>Close</button></div>
      <div class=${e.size?"pair":"pair bare"} data-part="pair">
        ${e.size?d`<svg viewBox="-4 -4 ${o} ${o}" role="img" aria-label="Pairing code"
            shape-rendering="crispEdges">
          <rect x="-4" y="-4" width=${o} height=${o} fill="#ffffff"></rect><!-- colour-fixed: scanners need dark on light -->
          <path d=${e.path} fill="#000000"></path><!-- colour-fixed: scanners need dark on light --></svg>`:h}
        <div>
          ${e.size?h:d`<p data-line="too-long">${us}</p><p><code>${e.url}</code></p>`}
          <p data-line="scan"><b>${s.lead}</b> ${s.rest}</p>
          <p data-line="then">${ps}</p>
          <p>${this.#d?d`<span data-line="copied">Copied</span>`:d`<button type="button" class="link" data-act="copy-link" @click=${()=>this.#F(e.url)}
              >${hs}</button>`}</p>
        </div>
      </div>${t}`}#C(){return d`<div class="act" data-part="activity"><span>${ms}</span>
        <button type="button" class="link" aria-expanded=${String(this.#a)} @click=${()=>this.#R()}
          >${this.#a?"Hide":"Show"}</button></div>
      ${this.#m!==null?d`<p class="dim" data-line="log-failed">${this.#m}</p>`:h}
      ${this.#a&&this.#m===null&&this.#h!==null?this.#P(this.#h):h}`}#P(e){let t=Es(this.#w,this.#e??[],ct);return e.length===0&&t.length===0?d`<p class="dim" data-line="no-activity">${fs}</p>`:d`<ul class="log" data-part="log">
      ${t.map(s=>d`<li data-line="signins">${s}</li>`)}
      ${e.map(s=>d`<li data-line="row">${ta(s.at)} <b>${s.kind}</b> <code>${s.detail}</code></li>`)}
    </ul>`}async#g(){let e=await ut("ui","api/gateway/devices");if(e.status===200&&Array.isArray(e.data?.devices)){let t=e.data.devices;if(this.#t!==null){let s=$s(t,this.#n);s!==null&&this.#S(ks(s.name))}this.#e=t,this.#i=null}else this.#i=le(e.status,e.data,"reading the phones");this.requestUpdate()}async#y(){let e=await ut("ui","api/gateway/log");e.status===200&&Array.isArray(e.data?.rows)&&Array.isArray(e.data?.signins)?(this.#h=e.data.rows,this.#w=new Map(e.data.signins.map(t=>[t.device,t.at])),this.#m=null):this.#m=le(e.status,e.data,"reading the activity"),this.requestUpdate()}#R(){this.#a=!this.#a,this.#a||(this.#m=null),this.requestUpdate(),this.#a&&this.#y()}#T(){this.#p=null,this.#o=!1,this.requestUpdate(),this.#M(!0)}async#L(){this.#o=!0,this.#c=!0,this.#p=null,this.requestUpdate();let e=await ut("ui","api/gateway/pair",{});this.#c=!1;let t=e.data?.url;if(e.status!==200||typeof t!="string"){this.#p={text:le(e.status,e.data,"pairing"),tone:"fail"},this.requestUpdate(),this.#M(!1);return}if(!this.pairing)return;let s=typeof e.data?.until=="number"?e.data.until:Date.now()/1e3+120,o="",r=0;try{let a=_s(t);o=Rs(a),r=a.size}catch{}this.#n=new Set((this.#e??[]).map(a=>a.id)),this.#t={url:t,path:o,size:r,until:s},this.#E(),this.requestUpdate()}#S(e){this.#t=null,this.#A(),this.#p=e!==null?{text:e,tone:""}:null,this.requestUpdate(),this.#M(!1)}#M(e){this.dispatchEvent(new CustomEvent("phone-pair",{detail:{open:e}}))}#E(){this.#A(),this.#v=setInterval(()=>{let e=this.#t;e===null?this.#A():Date.now()>e.until*1e3?this.#S(cs):this.#g()},3e3)}#A(){this.#v!==null&&clearInterval(this.#v),this.#v=null}#F(e){navigator.clipboard?.writeText(e).catch(()=>{}),this.#d=!0,this.#f!==null&&clearTimeout(this.#f),this.#f=setTimeout(()=>{this.#f=null,this.#d=!1,this.requestUpdate()},ea),this.requestUpdate()}#N(e){this.#b=e,this.#s=null,this.#u=null,this.requestUpdate()}#K(){this.#b=null,this.#s=null,this.requestUpdate()}async#O(e){this.#l=!0,this.#s=null,this.requestUpdate();let t=await ut("ui","api/gateway/revoke",{id:e.id});this.#l=!1,t.status===200?(this.#b=null,this.#u=vs(e)):this.#s=le(t.status,t.data,"revoking"),this.requestUpdate(),await this.#g(),this.#a&&await this.#y()}};customElements.get(Cs)||customElements.define(Cs,an);var A="moxi";var na="gateway.",ia="applies now",sa={"applies at next start":"Applies at the next start.","turns the daemon on or off now":"Turns its daemon on or off."},un="Locked for this run of the shell.",Ns="an absolute path",oa=80,ra=24,aa=5;function Ls(n){if(typeof n=="string")try{return JSON.parse(n)}catch{return}}function k(n){return Ls(n.json)}function ue(n){return Ls(n.default_json)}function y(n){return typeof n=="string"&&n!==""?n:null}function Ce(n,i){return n==="ui"&&i.name.startsWith(na)}function cn(n){return y(n.table_title)!==null}function Os(n){return y(n.table_error)!==null}function pn(n){let i=n.install;return i!==null&&typeof i=="object"&&typeof i.question=="string"}function Is(n,i){return Pe(n,i).filter(pn)}var Fs="Install choices",Hs="Asked once when the module is installed. One not answered yet shows the suggested answer until you confirm it or pick the other.";function Ds(n){let i=n.question.trim();return`${i.charAt(0).toUpperCase()}${i.slice(1)}?`}function Ks(n,i){return`Not answered yet · now ${i?"on":"off"} · suggested ${n.suggested?"on":"off"}`}function Us(n,i){if(n===0)return"Not answered: no answer from the shell, so the answer may not be written.";if(n===403)return"Not answered: this browser is signed out.";let e=i!==null&&typeof i=="object"?i:{},t=e.refused??e.conflict??e.error;return`Not answered: ${typeof t=="string"&&t!==""?t.replace(/\.$/,""):`the shell answered ${n}`}.`}function ne(n){let i=Array.isArray(n.keys)?n.keys:[];return n.error===null?i:i.filter(cn)}function zs(n,i){return n.readonly===!0&&!cn(i)}function j(n,i,e){return i.filter(t=>typeof t?.name=="string"&&t.needs_absent!==!0&&!y(t.elsewhere)&&!Os(t)&&(e||!Ce(n,t)))}function Pe(n,i){return j(n,i,!1)}function hn(n,i){let e=Number.isInteger(n.count)?n.count:Pe(n.module,n.keys).length;return i?e+j(n.module,n.keys,!0).filter(t=>Ce(n.module,t)).length:e}function ce(n,i){return j(n.module,ne(n),i).filter(e=>e.changed===!0).length}function ie(n){let i=[...new Set(n.filter(e=>e!==A&&e!=="ui"))].sort();return[A,...n.includes("ui")?["ui"]:[],...i]}function mn(n,i,e){let t=0;for(let s of new Set(n)){let o=i.get(s);if(o===void 0)return null;t+=ce(o,e)}return t}function Re(n){return n.length<=1?n.join(""):`${n.slice(0,-1).join(", ")} and ${n[n.length-1]}`}function dn(n){if(typeof n=="string")return n;if(n!==null&&typeof n=="object"&&!Array.isArray(n)){let i=n.name;if(typeof i=="string"&&i!=="")return i}return JSON.stringify(n)??String(n)}function pe(n,i){if(i==null||i==="")return"not set";if(typeof i=="boolean")return i?"on":"off";if(typeof i=="number")return String(i);if(typeof i=="string"){let e=(n.choices??[]).find(t=>t?.value===i);return e?e.words:i}if(Array.isArray(i))return i.length===0?"none":Re(i.map(dn));if(typeof i=="object"){let e=Object.entries(i);if(n.switch_table===!0){let t=e.filter(([,s])=>s===!0).map(([s])=>s);return t.length===0?"none":Re(t)}return e.length===0?"none":e.map(([t,s])=>`${t} = ${dn(s)}`).join(", ")}return String(i)}function V(n){return y(n.label)??n.name}function js(n){if(typeof n!="string"||n===""||n===ia)return null;let i=sa[n];if(i)return i;let e=n.replaceAll("`","");return`${e[0].toUpperCase()}${e.slice(1)}${/[.!?]$/.test(e)?"":"."}`}function fn(n){let i=n.terminal;return i&&typeof i.on=="string"&&typeof i.off=="string"?i:null}function la(n){return n.map(i=>typeof i=="string"?i:dn(i))}function Ps(n){return n!==null&&typeof n=="object"&&!Array.isArray(n)}function da(n){let i=[];for(let e of n)for(let t of Object.keys(e))i.includes(t)||i.push(t);return i}function ua(n,i){let e=Array.isArray(n.values)?n.values.filter(r=>typeof r=="string"):[],t=new Map((n.choices??[]).map(r=>[r.value,r.words])),s=e.map(r=>({value:r,words:t.get(r)??r})),o=typeof i=="string"?i:"";return o!==""&&!e.includes(o)&&s.push({value:o,words:t.get(o)??o}),{kind:n.pick===!0||e.length>=aa?"pick":"choices",options:s,selected:o}}function ca(n,i){let e=Array.isArray(i)?i:[],t=ue(n),s=e.length>0?e:Array.isArray(t)?t:[];if(s.length>0&&s.every(Ps))return{kind:"rows",columns:da(s),rows:e.filter(Ps).map(r=>({...r}))};let o=la(e);return o.every(r=>r.length<=ra&&!/\s/.test(r))?{kind:"names",items:o}:{kind:"lines",items:o,first:o[0]??""}}function pa(n){let i=k(n);if(fn(n)||n.clear_only===!0)return{kind:"word",text:pe(n,i)};if(n.switch_table===!0)return{kind:"switches",toggles:(Array.isArray(n.entries)?n.entries:[]).filter(t=>typeof t?.key=="string").map(t=>({key:t.key,label:t.name||t.key,on:t.value===!0,line:js(t.mark),locked:t.locked===!0}))};switch(n.type){case"bool":return{kind:"switch",on:i===!0};case"enum":return ua(n,i);case"int":case"float":return{kind:"number",text:typeof i=="number"||typeof i=="string"?String(i):"",unit:y(n.unit),whole:n.type==="int"};case"list":return ca(n,i);case"table":return{kind:"toml",text:typeof n.value=="string"?n.value:""};default:{let e=typeof i=="string"?i:typeof n.value=="string"?n.value:"";return e.length>oa||/[\r\n]/.test(e)?{kind:"long",text:e,first:e.split(/\r?\n/)[0]}:{kind:"text",text:e,path:n.type==="path"}}}}function gn(n){let i=[],e=y(n.label)?y(n.line):y(n.line)??y(n.doc);e&&i.push(e);let t=js(n.mark);return t&&i.push(t),n.source==="env"&&y(n.env)&&i.push(`Set by ${n.env} in the shell's environment, which wins over the file.`),n.switch_table===!0&&n.declarations==="unavailable"&&y(n.reason)&&i.push(n.reason),n.locked===!0&&n.switch_table!==!0&&i.push(un),i}function ha(n){return n.changed!==!0?null:{words:pe(n,ue(n)),reset:n.source==="file"&&n.locked!==!0&&fn(n)===null}}function ma(n){let i=fn(n);return i?k(n)===!0?{lead:"Turned off at the terminal:",command:i.off}:{lead:"Turned on at the terminal:",command:i.on}:null}function xn(n){return{name:n.name,label:V(n),labelled:y(n.label)!==null,control:pa(n),lines:gn(n),terminal:ma(n),defaults:ha(n),locked:n.locked===!0&&n.switch_table!==!0,refused:y(n.refused),warning:y(n.warning)}}function Vs(n){if(!n.some(e=>e.common===!0))return{first:[...n],more:null};let i=n.filter(e=>e.common!==!0);return{first:n.filter(e=>e.common===!0),more:i.length>0?i:null}}function Bs(n){return n.filter(i=>!cn(i))}function pt(n,i){let e=[];for(let t of n){let s=y(t.table_title);if(s===null||e.some(r=>r.title===s))continue;let o=Os(t);e.push({title:s,line:y(t.table_line),file:y(t.table_file),keys:o?[]:i.filter(r=>r.table_title===s),error:o?y(t.table_error):null,fix:o?y(t.table_fix):null})}return e}function Ws(n){return n.file!==null?`${n.title} are kept in ${n.file}`:null}function qs(n){let i=[];for(let e of n){let t=y(e.group),s=i.find(o=>o.group===t);s?s.keys.push(e):i.push({group:t,keys:[e]})}return i}function Gs(n){let i=[],e=[];for(let o of n){let r=y(o.group);r?i.includes(r)||i.push(r):e.push(V(o))}let t=[...i,...e].map(o=>o.toLowerCase()).join(", "),s=n.filter(o=>o.changed===!0).length;return{text:`${n.length} ${n.length===1?"setting":"settings"}: ${t}`,changed:s>0?`${s} changed`:null}}function Xs(n,i,e){return ie(n).map(t=>{let s=i.get(t),o=s!==void 0&&s.error!==null,r=s===void 0?0:ce(s,e);return{module:t,changed:r>0?r:null,unreadable:o}})}function Js(n){let i=n.filter(t=>t.module===A||t.module==="ui"),e=n.filter(t=>t.module!==A&&t.module!=="ui");return[{label:"Core and shell",entries:i},{label:"Modules",entries:e}].filter(t=>t.entries.length>0)}function Ys(n,i,e){if(n===null)return[];let t=new Set(n).size,s=[{figure:t,text:t===1?" module":" modules"}],o=mn(n,i,e);return o!==null&&s.push({figure:o,text:` ${o===1?"setting":"settings"} changed from their defaults`}),s.push({figure:null,text:"read and written through ",code:"moxi config"}),s}function Zs(n){return n.changed===!0}function Qs(n){if(n===void 0)return"reading";let i=pt(n.keys,[]).length>0;return n.error!==null?i?"rows":"unreadable":Pe(n.module,n.keys).length===0&&!i?"empty":"rows"}var eo="Nothing here can be changed on this page.",to=400,bn="Reading…";function no(n,i){if(n===0)return"No answer from the shell, so the settings could not be read.";if(n===403)return"This browser is signed out.";let e=i!==null&&typeof i=="object"?i:{},t=e.refused??e.conflict??e.error;return typeof t=="string"&&t!==""?t:`The shell answered ${n} for the settings.`}function io(n){return`${n.module}'s settings can't be read: ${n.error??""}`}var wn=4,oo="names, keys, descriptions and values",ro="Search reads every installed module's settings. Pick a module at the left to see all of its settings.",Ne=(n,i)=>`${n} ${i}${n===1?"":"s"}`,fa=0,ga=1,xa=2;function yn(n){return typeof n=="string"?n.toLowerCase():""}function so(n,i){return yn(V(n)).includes(i)?fa:yn(n.name).includes(i)?ga:[...gn(n),pe(n,k(n))].some(t=>yn(t).includes(i))?xa:null}function ao(n,i){let e=i.trim().toLowerCase();if(e==="")return[{text:n,hit:!1}];let t=[],s=n.toLowerCase(),o=0;for(let r=s.indexOf(e);r>=0;r=s.indexOf(e,o))r>o&&t.push({text:n.slice(o,r),hit:!1}),t.push({text:n.slice(r,r+e.length),hit:!0}),o=r+e.length;return o<n.length&&t.push({text:n.slice(o),hit:!1}),t}function lo(n,i){let e=[...new Set(n)].filter(t=>!i.has(t)).length;return e===0?null:`still reading ${Ne(e,"module")}`}function uo(n,i,e,t,s=new Set){let o=n.trim().toLowerCase(),r=[],a=[],l=0;for(let p of ie(i)){let c=e.get(p);if(!c)continue;let m=ne(c);for(let x of m){let b=typeof x.elsewhere=="string"?x.elsewhere:"";b!==""&&so(x,o)!==null&&!a.includes(b)&&a.push(b)}let f=j(p,m,t).map((x,b)=>({key:x,i:b,rank:so(x,o)})).filter(x=>x.rank!==null).sort((x,b)=>x.rank-b.rank||x.i-b.i).map(x=>x.key);if(f.length===0)continue;l+=f.length;let g=s.has(p)||f.length<=wn;r.push({module:p,tally:`${f.length} of ${hn(c,t)}`,keys:g?f:f.slice(0,wn),more:g?null:`${f.length-wn} more in ${p} · Show them`})}let u=lo(i,e);return{count:`${Ne(l,"setting")} in ${Ne(r.length,"module")}`,groups:r,elsewhere:a,none:l===0&&u===null?`No setting matches “${n.trim()}”`:null,reading:u}}function co(n,i,e,t){let s=[],o=0;for(let r of ie(n)){let a=i.get(r);if(!a)continue;let l=j(r,ne(a),e).filter(u=>u.changed===!0);l.length!==0&&(o+=l.length,s.push({module:r,tally:`${ce(a,e)} of ${hn(a,e)}`,keys:l,more:null}))}return{count:`${Ne(o,"setting")} changed from the default, in ${Ne(s.length,"module")}`,back:`Back to ${t}`,groups:s,reading:lo(n,i)}}var po="changed";function vn(n,i){let e=n.replace(/^\/+|\/+$/g,"").split("/").filter(Boolean),t={view:"module",module:A,more:!1,pair:!1,missing:null};if(e[0]!=="settings"||e.length===1)return t;let s=e[1],o=e[2]??null;return i.includes(s)?{...t,module:s,more:o==="more",pair:o==="pair"&&s==="ui"}:s===po&&e.length===2?{...t,view:"changed"}:{...t,missing:`${s} has no settings here.`}}function ht(n){return n.view==="changed"?`settings/${po}`:n.module===A&&!n.more?"settings":n.pair&&n.module==="ui"?`settings/${"ui"}/pair`:`settings/${n.module}${n.more?"/more":""}`}function F(n,i){if(n===i)return!0;if(Array.isArray(n)||Array.isArray(i))return Array.isArray(n)&&Array.isArray(i)&&n.length===i.length&&n.every((e,t)=>F(e,i[t]));if(n!==null&&i!==null&&typeof n=="object"&&typeof i=="object"){let e=n,t=i,s=Object.keys(e);return s.length===Object.keys(t).length&&s.every(o=>o in t&&F(e[o],t[o]))}return!1}function kn(n){try{return JSON.parse(n)}catch{return}}function gt(n){let i=n.trim(),e=Number(i);return i!==""&&Number.isFinite(e)?e:n}function he(n,i){let e=0;for(let t of n){if(t.name===i)return{key:t,entry:null,value:k(t),position:e};if(t.switch_table===!0&&i.startsWith(`${t.name}.`)){let s=Array.isArray(t.entries)?t.entries:[],o=s.findIndex(r=>r?.key===i);if(o>=0)return{key:t,entry:s[o].name,value:s[o].value===!0,position:e+o/1e3}}e+=1}return null}function Le(n,i){let e=he(n,i);return e?e.entry===null?V(e.key):`${V(e.key)} ${e.entry}`:i}function Sn(n,i,e){let t=he(n,i);return!t||t.entry!==null?typeof e=="boolean"?e?"on":"off":String(e):pe(t.key,e)}function mt(n){return typeof n=="string"?n:JSON.stringify(n)}function mo(n,i){let e=n.hurts;if(!e||i.name!==n.name)return[];let t=V(n),s=k(n),o={name:n.name,confirm:e.confirm,says:e.says};if(n.type==="bool"){let r=e.when==="on";if((e.when==="on"||e.when==="off")&&i.value===r&&s!==r){let a=r?"Turn on":"Turn off";return[{...o,act:a,item:null,ask:`${a} ${t}?`}]}return[]}if(n.type==="list"){let r=Array.isArray(i.value)?i.value:[],a=Array.isArray(s)?s:[];if(e.when==="add")return r.filter(l=>!a.some(u=>F(u,l))).map(l=>({...o,act:"Add",item:mt(l),ask:`Add ${mt(l)} to ${t}?`}));if(e.when==="remove")return a.filter(l=>!r.some(u=>F(u,l))).map(l=>({...o,act:"Remove",item:mt(l),ask:`Remove ${mt(l)} from ${t}?`}))}return[]}function fo(n,i){let e=n.hurts;return!e||e.stays!==!0||n.type!=="bool"?!1:e.when==="on"&&i===!0||e.when==="off"&&i===!1}var ba="Nothing else in this save can hurt.";function xt(n,i){let e=i.flatMap(s=>{let o=he(n,s.name);return o&&o.entry===null?mo(o.key,s):[]});if(e.length===0)return null;let t=[...new Set(e.map(s=>s.act))];return{asks:e.map(s=>({ask:s.ask,confirm:s.confirm})),rest:ba,button:t.length===1?`${t[0]} and save`:"Save anyway",back:"Go back"}}function En(n,i,e){return xt(n,[{name:i,value:e,reset:!1,was:""}])}var ft=class{constructor(){this.held=new Map;this.notes=new Map}module(i){let e=this.held.get(i);return e||this.held.set(i,e=new Map),e}put(i,e){this.module(i).set(e.name,e),this.notes.get(i)?.delete(e.name)}edit(i,e,t){F(t,k(e))?this.undo(i,e.name):this.put(i,{name:e.name,value:t,reset:!1,was:e.json??"null"})}editEntry(i,e,t,s){let o=(Array.isArray(e.entries)?e.entries:[]).find(l=>l?.name===t),r=o?.value===!0,a=o?.key??`${e.name}.${t}`;s===r?this.undo(i,a):this.put(i,{name:a,value:s,reset:!1,was:JSON.stringify(r)})}reset(i,e){this.put(i,{name:e.name,value:ue(e),reset:!0,was:e.json??"null"})}undo(i,e){this.held.get(i)?.delete(e),this.notes.get(i)?.delete(e)}discard(i){this.held.delete(i),this.notes.delete(i)}changeOf(i,e){return this.held.get(i)?.get(e)}noteOf(i,e){return this.notes.get(i)?.get(e)}changes(i,e=[]){let t=[...this.held.get(i)?.values()??[]],s=o=>he(e,o)?.position??Number.MAX_SAFE_INTEGER;return t.map((o,r)=>({change:o,i:r})).sort((o,r)=>s(o.change.name)-s(r.change.name)||o.i-r.i).map(({change:o})=>o)}count(i){return this.held.get(i)?.size??0}modules(){return[...this.held].filter(([,i])=>i.size>0).map(([i])=>i)}total(){return this.modules().reduce((i,e)=>i+this.count(e),0)}body(i,e){let t=this.changes(i,e);return{module:i,keys:t.map(s=>s.name),values:t.map(s=>s.reset?"":JSON.stringify(s.value??null)),resets:t.map(s=>s.reset),was:t.map(s=>s.was)}}refresh(i,e){for(let t of[...this.held.get(i)?.values()??[]]){let s=he(e,t.name);if(s&&!F(s.value,kn(t.was))){if(!t.reset&&F(s.value,t.value)){this.undo(i,t.name);continue}t.was=JSON.stringify(s.value??null),this.note(i,t.name,{text:xo(Sn(e,t.name,s.value)),copy:null,still:!1})}}}note(i,e,t){let s=this.notes.get(i);s||this.notes.set(i,s=new Map),s.set(e,t)}answer(i,e,t){for(let s of t){let o=this.changeOf(i,s.key),r=$a(i,e,s);wa(s)?(this.held.get(i)?.delete(s.key),this.notes.get(i)?.delete(s.key)):o&&s.outcome==="moved"&&typeof s.problem=="string"&&(o.was=s.problem),r&&this.note(i,s.key,r)}}heldLine(i,e,t){let s=this.changeOf(i,t);if(!s)return null;let o=Sn(e,t,kn(s.was));if(this.noteOf(i,t)?.still)return{text:`still ${o}`,hurts:!1};let r=he(e,t),a=r&&r.entry===null?mo(r.key,s):[];return a.length>0?{text:`not saved · ${a[0].says}`,hurts:!0}:{text:`not saved · was ${o}`,hurts:!1}}};function bt(n,i,e){if(e.switch_table===!0){let o=Array.isArray(e.entries)?e.entries:[];return o.some(r=>n.changeOf(i,r?.key)!==void 0)?{...e,entries:o.map(r=>{let a=n.changeOf(i,r?.key);return a===void 0?r:{...r,value:a.value===!0}})}:e}let t=n.changeOf(i,e.name);if(t===void 0)return e;let s={...e,json:JSON.stringify(t.value??null)};return e.type==="table"&&(t.reset?s.value=e.default??"":typeof t.value=="string"&&(s.value=t.value)),s}function Oe(n){return n.outcome==="saved"||n.outcome==="unchanged"||n.outcome==="failed"&&n.finished!==!1&&typeof n.warning=="string"}function wa(n){return Oe(n)||n.outcome==="failed"&&n.finished===!1}function go(n){return n.every(i=>i.outcome==="saved"||i.outcome==="unchanged")}function $n(n){let i=n.trim().replace(/[.\s]+$/,"");return i===""?"":`${i[0].toUpperCase()}${i.slice(1)}.`}function xo(n){return`Not saved: it changed since this page read it, to ${n}. Save again to write yours.`}var ya="The settings file was busy. Save again.",va="May not be saved: moxi config did not finish. The row shows what the file holds now.";function $a(n,i,e){switch(e.outcome){case"saved":case"unchanged":{let t=(Array.isArray(e.lines)?e.lines:[]).filter(s=>s.trim()!=="");return t.length>0?{text:t.join(" "),copy:null,still:!1}:null}case"refused":return{text:["Not saved.",$n(e.problem??""),$n(e.fix??"")].filter(Boolean).join(" "),copy:null,still:!0};case"moved":{let t=typeof e.problem=="string"?kn(e.problem):void 0;return{text:xo(Sn(i,e.key,t)),copy:null,still:!1}}case"busy":return{text:ya,copy:null,still:!1};default:if(e.finished===!1)return{text:va,copy:null,still:!1};if(typeof e.warning=="string"){let t=`moxi install ${n}`;return{text:`${Le(i,e.key)} is saved, and applying its daemons failed. Run ${t}.`,copy:t,still:!1}}return{text:["Not saved.",$n(e.problem??"")].filter(Boolean).join(" "),copy:null,still:!0}}}function ka(n){let i=(n??"applies now").replaceAll("`","");if(i==="applies at next start")return["applies at the next start","apply at the next start"];if(i==="turns the daemon on or off now")return["turns its daemon on or off now","turn their daemons on or off now"];let e=i.replace(/^applies\b/,"apply").replace(/^turns\b/,"turn").replace(/^starts\b/,"start");return[i,e]}function An(n,i){return i.clock(n)}function Tn(n,i,e){let t=a=>Le(n,a.key),s=i.filter(a=>!Oe(a));if(s.length===0){let a=new Map;for(let u of i){let p=u.mark??"applies now";a.set(p,[...a.get(p)??[],t(u)])}let l=[...a].map(([u,p])=>{let[c,m]=ka(u);return`${Re(p)} ${p.length===1?c:m}`});return[`Saved ${e}`,...l].join(" · ")}let o=s.every(a=>a.outcome==="refused"),r=s.length===1?`${t(s[0])} was ${o?"refused":"not saved"}: it says why beside the field`:`${Re(s.map(t))} were ${o?"refused":"not saved"}: each says why beside its field`;return`${i.length-s.length} of ${i.length} saved at ${e} · ${r}`}function bo(n){return n===0?"No answer from the shell; nothing may have been saved.":n===403?"This browser is signed out.":`The shell answered ${n}.`}function wo(n,i,e){return e?`Saving ${i.length}…`:i.length===0?"Nothing to save":`${i.length} not saved · ${i.map(t=>Le(n,t.name)).join(", ")}`}var ho=(n,i)=>`${n} ${i}${n===1?"":"s"}`;function yo(n,i,e){let t=n.modules();if(t.length===0)return null;let s=n.total();return t.length===1&&t[0]===i?{lines:[`Leave Settings with ${ho(s,"change")} in ${i} not saved? ${e(i).join(", ")}.`],buttons:["Stay","Leave without saving","Save and leave"]}:{lines:[`Leave Settings with ${ho(s,"change")} not saved?`,...t.map(o=>`${n.count(o)} in ${o}: ${e(o).join(", ")}.`),"Save writes one module at a time."],buttons:["Leave without saving","Stay"]}}var Sa="12-hour",Ea="24-hour";var Aa=/^[A-Za-z0-9_+/-]{1,64}$/;function vo(n){return typeof n=="string"&&Aa.test(n)?n:null}function $o(n){return n===Sa||n===Ea?n:null}var Eo="moxi-ui-settings",Pa=4,Na=2e3,La=["theme.mode","theme.palette"],Oa=["time.zone","time.clock"],Ia=["system","light","dark"];function Ao(){return{listed:null,sections:new Map,error:null,address:null,pending:new ft,said:new Map,query:"",showAll:new Set,gateway:null,gatewayError:null}}var Fe=null,Fa=E`
  :host { display: block; min-width: 0; font-size: var(--moxi-font-size); }
  * { box-sizing: border-box; }
  /* The shell's panel already gives the page its sides and its top. */
  .moxi-page { padding: 0; }
  p { margin: 0; overflow-wrap: anywhere; }
  code { font-family: var(--moxi-font-mono); }
  button { font: inherit; color: inherit; }
  :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
  .dim { color: var(--moxi-text-dim); }
  .link { padding: 0; border: 0; background: none; color: var(--moxi-text); cursor: pointer; }
  .link.dim { color: var(--moxi-text-dim); }
  .moxi-summary code { font-size: 13px; color: var(--moxi-text-dim); }
  .moxi-button[aria-expanded="true"] moxi-ui-icon[name="chevron"] { transform: rotate(180deg); }
  .moxi-button:disabled { opacity: 0.6; cursor: not-allowed; }
  .moxi-button.wn { border-color: var(--moxi-danger); color: var(--moxi-danger); }
  /* The find field: 36 px, at most 560 px, the find icon before it. */
  .find { display: flex; align-items: center; gap: 8px; box-sizing: border-box; width: 100%; max-width: 560px;
          height: 36px; padding: 0 12px; border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius);
          background: var(--moxi-bg-raised); color: var(--moxi-text-dim); }
  .find:focus-within { outline: 2px solid var(--moxi-accent); outline-offset: 1px; }
  .find input { flex: 1 1 auto; min-width: 0; height: auto; border: 0; padding: 0; background: none; font: inherit;
                color: var(--moxi-text); }
  .find input::placeholder { color: var(--moxi-text-dim); }
  .find input:focus-visible { outline: none; }
  .find .link { font-size: 14px; }
  /* The module list at the left, 220 px, and the pane, 32 px apart. */
  .cols { display: grid; grid-template-columns: 220px minmax(0, 1fr); column-gap: 32px; align-items: start; }
  .mods { position: sticky; top: 16px; align-self: start; min-width: 0; font-size: 14px; }
  .mods .glabel { margin: 0 0 4px; padding: 0 10px; color: var(--moxi-text-dim); font-size: var(--moxi-font-size-xs);
                  font-weight: 600; letter-spacing: 0.04em; line-height: 18px; text-transform: uppercase; }
  .mods .glabel + a { margin-top: 0; }
  .mods a + .glabel, .mods .under + .glabel { margin-top: 16px; }
  .mods a { display: flex; justify-content: space-between; align-items: center; gap: 6px; min-height: 32px;
            padding: 0 10px; border-radius: var(--moxi-radius); color: var(--moxi-text-dim); text-decoration: none;
            overflow-wrap: anywhere; }
  .mods a:hover { background: var(--moxi-bg-hover); }
  .mods a[aria-current] { background: var(--moxi-selected-soft); color: var(--moxi-text); font-weight: 600; }
  .mods a.u { color: var(--moxi-text); }
  .mods a .moxi-chip { flex: none; font-weight: 400; }
  .mods .under { display: block; padding: 0 10px; font-size: 12px; line-height: 16px; color: var(--moxi-text);
                 margin: -4px 0 6px; }
  .mods .total { margin-top: 12px; padding-top: 0; border-top: 0; font-size: 14px; position: relative; }
  .mods .total::before { content: ""; position: absolute; left: 0; right: 0; top: -7px; border-top: 1px solid var(--moxi-border); }
  .mods .error { font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); margin-top: 10px; padding: 0 10px; }
  .pane { min-width: 0; }
  /* The pane's head: the module's name, how many are changed, and its file at the right. */
  .phead { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 12px; margin-bottom: 12px; }
  .phead h2 { margin: 0; font-size: var(--moxi-font-size-lg); font-weight: 600; line-height: 24px; overflow-wrap: anywhere; }
  .phead .file { margin-left: auto; color: var(--moxi-text-dim); font-size: 13px; line-height: 18px; overflow-wrap: anywhere;
                 min-width: 0; }
  .phead .file code { font-size: 12px; color: var(--moxi-text-dim); }
  /* A section of the pane (install choices, a module's table, ui's Phone group): its
     heading and its line over a box of its own. */
  .psec { margin-top: 24px; }
  .psec:first-child { margin-top: 0; }
  .sech { display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px 12px; margin-bottom: 8px; }
  .sech h3 { margin: 0; font-size: 15px; font-weight: 600; line-height: 20px; color: var(--moxi-text); }
  .sech .tbll { color: var(--moxi-text-dim); font-size: 13px; line-height: 18px; flex-basis: 100%; }
  .psec + .rows, .rows + .psec, .notice + .rows, .notice + .psec, .psec + .notice { margin-top: 24px; }
  .rows + .rows { margin-top: 16px; }
  /* The rows of one box, a hairline between each two; a group's sub-head a heading row. */
  .rows > * + * { border-top: 1px solid var(--moxi-border); }
  .rows > :first-child { border-top-left-radius: calc(var(--moxi-radius-lg) - 1px);
                         border-top-right-radius: calc(var(--moxi-radius-lg) - 1px); }
  .rows > :last-child { border-bottom-left-radius: calc(var(--moxi-radius-lg) - 1px);
                        border-bottom-right-radius: calc(var(--moxi-radius-lg) - 1px); }
  .rows > .subh { display: flex; align-items: center; min-height: 34px; padding: 0 20px; background: var(--moxi-bg);
                  color: var(--moxi-text-dim); font-size: 13px; line-height: 18px; }
  /* A row: the text at the left, 340 px for its control at the right, 32 px apart. A
     control that needs the width goes under the text across the row. */
  .set { position: relative; display: grid; grid-template-columns: minmax(0, 1fr) 340px; column-gap: 32px;
         align-items: start; padding: 16px 20px; }
  .set > .l1 { display: contents; }
  .set > * { grid-column: 1; min-width: 0; }
  .set .lb { grid-column: 1; min-width: 0; overflow-wrap: anywhere; font-size: 15px; font-weight: 600; line-height: 22px; }
  /* The control's 36 px are centred on the label's first line, 22 px tall. */
  .set .ctl { grid-column: 2; grid-row: 1 / span 8; display: flex; flex-wrap: wrap; justify-content: flex-end;
              align-items: center; gap: 8px; min-width: 0; min-height: 36px; margin-top: -7px; }
  .set > .wide, .set > textarea, .set > .items, .set > .table, .set > .entries { grid-column: 1 / -1; }
  /* A setting that differs from its default: a 3 px edge in the text colour at the box's
     left side. */
  .set[data-changed]::before { content: ""; position: absolute; left: 0; top: 12px; bottom: 12px; width: 3px;
                               background: var(--moxi-text); }
  .key { font-family: var(--moxi-font-mono); font-size: 12px; font-weight: 400; line-height: 18px;
         color: var(--moxi-text-dim); margin-left: 10px; cursor: copy; }
  .key.own { font-size: 14px; line-height: 22px; color: var(--moxi-text); margin-left: 0; font-weight: 600; }
  .copied { font-size: 12px; font-weight: 400; margin-left: 8px; }
  .l2 { font-size: 14px; line-height: 20px; color: var(--moxi-text-dim); margin-top: 2px; overflow-wrap: anywhere; }
  .l2.dl { font-size: 13px; line-height: 18px; margin-top: 6px; }
  .l2 .said { display: block; min-width: 0; overflow-wrap: anywhere; }
  .l2 code { font-family: var(--moxi-font-mono); color: var(--moxi-text); font-size: 12px; overflow-wrap: anywhere; }
  .l2 .nt { display: inline; }
  .l2.prob { display: flex; align-items: flex-start; gap: 8px; color: var(--moxi-text); font-weight: 600; margin-top: 6px; }
  .l2.prob moxi-ui-icon { flex: none; margin-top: 2px; }
  .small { display: inline-flex; align-items: center; gap: 4px; height: 22px; padding: 0 6px; margin-left: 2px;
           border: 0; border-radius: var(--moxi-radius); background: none; color: var(--moxi-text-dim); cursor: pointer;
           font-size: 13px; }
  .small:hover:not(:disabled) { background: var(--moxi-bg-hover); color: var(--moxi-text); }
  /* Controls: 32 px for a button, 36 px for a field or a pick, 26 px inside a list. */
  .fld { box-sizing: border-box; height: 36px; border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius);
         padding: 0 10px; font: inherit; font-size: 14px; line-height: 20px; background: var(--moxi-bg-raised);
         color: var(--moxi-text); min-width: 0; }
  .fld.num { width: 96px; text-align: right; font-variant-numeric: tabular-nums; }
  .fld.txt { width: 100%; }
  .fld:disabled, button:disabled { opacity: 0.6; cursor: not-allowed; }
  .fld:focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 1px; }
  select.fld { text-align: left; }
  .pick { position: relative; display: inline-flex; align-items: center; width: 100%; }
  .pick select.fld { width: 100%; appearance: none; padding: 0 28px 0 10px; cursor: pointer; }
  .pick .caret { position: absolute; right: 7px; font-size: 12px; line-height: 1; color: var(--moxi-text-dim);
                 pointer-events: none; }
  .unit { color: var(--moxi-text-dim); font-size: 13px; }
  .tri { display: inline-flex; flex-wrap: wrap; gap: 4px; font-size: 13px; line-height: 1; }
  .tri button { height: 32px; padding: 0 12px; border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius);
                background: var(--moxi-bg-raised); color: var(--moxi-text-dim); cursor: pointer; }
  .tri button[aria-checked="true"] { color: var(--moxi-text); font-weight: 600; border-color: var(--moxi-text); }
  .toks { display: inline-flex; flex-wrap: wrap; justify-content: flex-end; align-items: center; gap: 6px; font-size: 13px; }
  .tok { display: inline-flex; align-items: center; gap: 6px; height: 26px; padding: 0 4px 0 8px;
         border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius); background: var(--moxi-bg-raised);
         overflow-wrap: anywhere; }
  .tok .link { display: inline-flex; align-items: center; justify-content: center; width: 18px; height: 18px;
               color: var(--moxi-text-dim); font-size: 13px; line-height: 1; border-radius: 4px; }
  .tok .link:hover { background: var(--moxi-bg-hover); color: var(--moxi-text); }
  .ctl .link, .ctl .link.dim { min-height: 32px; padding: 0 12px; border: 1px solid var(--moxi-border-strong);
                               border-radius: var(--moxi-radius); background: var(--moxi-bg-raised); font-size: 13px; }
  .ctl .toks .link.dim { min-height: 26px; padding: 0 8px; }
  .ctl .tok .link { min-height: 0; padding: 0; border: 0; background: none; }
  .ctl > span.dim { font-size: 13px; }
  .ctl > span.dim .link { margin-left: 4px; }
  .wide { display: block; border: 1px solid var(--moxi-border); border-radius: var(--moxi-radius); padding: 6px 10px;
          font-size: 13px; line-height: 18px; margin-top: 10px; overflow-wrap: anywhere; background: var(--moxi-bg-sunken); }
  .entries { display: grid; gap: 0; margin-top: 10px; padding: 0 0 0 16px; }
  .entry { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; column-gap: 14px;
           font-size: 14px; line-height: 20px; min-height: 26px; padding: 6px 0; }
  .entries .entry + .entry { border-top: 1px solid var(--moxi-border); }
  .entry .l2 { flex-basis: 100%; margin-top: 0; font-size: 13px; line-height: 18px; }
  .entry .l2 .said { display: inline; }
  .entry .l2 .nt { margin-left: 8px; }
  .table { display: grid; column-gap: 8px; row-gap: 0; align-items: center; font-size: 13px; line-height: 18px;
           margin-top: 10px; }
  .table .trow { grid-column: 1 / -1; display: grid; grid-template-columns: subgrid; align-items: center;
                 padding: 4px 0; }
  .table .trow:not(:last-child) { border-bottom: 1px solid var(--moxi-border); }
  .table .h { color: var(--moxi-text-dim); overflow-wrap: anywhere; }
  .table .fld { height: 26px; font-size: 13px; padding: 0 8px; min-width: 0; width: 100%; }
  /* More, the box's foot: its words wrap beside Show, which keeps to their first line. */
  .more { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; column-gap: 14px; row-gap: 4px;
          padding: 10px 20px; background: var(--moxi-bg-sunken); font-size: 14px; line-height: 20px; color: var(--moxi-text-dim); }
  .rows > .more { border-top-color: var(--moxi-border-strong); }
  .more > span { flex: 1 1 0; min-width: 12em; }
  .more b { font-weight: 600; color: var(--moxi-text); margin-right: 10px; }
  .more > .moxi-button { margin: -3px 0; }
  .note { font-size: 14px; line-height: 20px; color: var(--moxi-text-dim); padding: 12px 0; }
  /* A failure notice: the neutral box, the problem icon in the failed state's colour, its
     words at 600, its fix as code with Copy, and Try again where it has one. */
  .notice { display: grid; grid-template-columns: auto minmax(0, 1fr); column-gap: 10px; padding: 12px 16px;
            border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius-lg);
            background: var(--moxi-bg-raised); font-size: 14px; line-height: 20px; }
  .notice > .mk { display: inline-flex; align-items: center; height: 20px; color: var(--moxi-state-failed); }
  .notice > .words { display: grid; gap: 6px; justify-items: start; min-width: 0; overflow-wrap: anywhere; }
  .notice .sum { font-weight: 600; }
  .notice .fix { color: var(--moxi-text-dim); font-size: 13px; }
  .notice code { color: var(--moxi-text); overflow-wrap: anywhere; }
  .notice + .notice { margin-top: 8px; }
  .foot { display: flex; flex-wrap: wrap; justify-content: space-between; column-gap: 18px; font-size: 13px;
          line-height: 18px; color: var(--moxi-text-dim); margin-top: 12px; padding: 0 2px 28px; }
  .foot .files { display: grid; min-width: 0; }
  .foot .file { overflow-wrap: anywhere; min-width: 0; }
  .foot a { color: var(--moxi-text); text-decoration: none; }
  .inst .ask { padding: 16px 20px; position: relative; }
  .ask .q { margin: 0; font-size: 14px; line-height: 20px; color: var(--moxi-text); overflow-wrap: anywhere; }
  .ask .set { position: static; padding: 10px 0 0; }
  .ask .acts { display: inline-flex; align-items: center; column-gap: 10px; }
  .set.un .lb { font-weight: 600; }
  .set.un .fld { border-color: var(--moxi-text-dim); }
  .set.dg .lb, .l2 .w { color: var(--moxi-danger); }
  .set.dg .lb .key { color: var(--moxi-text-dim); }
  .l2 b { font-weight: 600; color: var(--moxi-text); }
  .l2 .w b { color: var(--moxi-danger); }
  .entry.un > span:first-child { font-weight: 600; }
  .fld.add { width: 140px; height: 26px; font-size: 13px; padding: 0 8px; text-align: left; }
  textarea.fld { display: block; width: 100%; height: auto; min-height: 5rem; margin-top: 10px; padding: 6px 10px;
                 font-family: var(--moxi-font-mono); font-size: 13px; line-height: 18px; resize: vertical; }
  .items { display: grid; gap: 4px; margin-top: 10px; }
  .items .item { display: flex; align-items: center; gap: 8px; }
  .items .item + .item { border-top: 1px solid var(--moxi-border); padding-top: 4px; }
  .items .fld { flex: 1 1 auto; height: 26px; min-width: 0; font-size: 13px; }
  /* The Save line: a box of its own 16 px under the rows, held at the window's foot over
     what scrolls under it. With nothing held it is drawn quietly. */
  .savebar { position: sticky; bottom: 0; z-index: 1; padding: 16px 0; background: var(--moxi-bg); }
  .save { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px 18px;
          padding: 12px 16px; border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius-lg);
          background: var(--moxi-bg-raised); font-size: 14px; line-height: 20px; color: var(--moxi-text-dim); }
  .save[data-state="rest"] { padding: 4px 16px; border-color: transparent; background: var(--moxi-bg); }
  .save.conf { align-items: flex-start; }
  .save .msg { flex: 1 1 240px; min-width: 0; overflow-wrap: anywhere; }
  .save .msg b { font-weight: 600; color: var(--moxi-text); }
  .save .msg b.w { color: var(--moxi-danger); }
  .save .msg span { display: block; }
  .save .btns { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; flex: none; }
  .missing { font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); padding-bottom: 28px; }
  .resh { display: flex; flex-wrap: wrap; justify-content: space-between; column-gap: 18px; margin-bottom: 16px;
          padding: 0 2px; font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); }
  .resh a { color: var(--moxi-text); text-decoration: none; }
  .res .moxi-section { margin-bottom: 24px; }
  .res .moxi-section-head h2 a { color: var(--moxi-text); text-decoration: none; }
  .res .moxi-section-head h2 a:hover { text-decoration: underline; }
  .res .savebar { padding-bottom: 0; }
  .morein { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 8px; padding: 10px 20px;
            background: var(--moxi-bg-sunken); font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); }
  .rows > .morein { border-top-color: var(--moxi-border-strong); }
  .help { max-width: 440px; padding-top: 6px; font-size: 13px; line-height: 18px; }
  .aside { font-size: 13px; line-height: 18px; color: var(--moxi-text-dim); border-top: 1px solid var(--moxi-border);
           padding: 10px 2px 0; }
  .help ~ .aside { max-width: 440px; border-top: 0; padding: 8px 0 0; }
  .hit { color: var(--moxi-text); text-decoration: underline; text-decoration-color: var(--moxi-text-dim);
         text-underline-offset: 3px; }
  /* Where the text and the control don't fit side by side, the control goes under the
     text, at the row's full width. */
  @container (max-width: 659px) {
    .set { grid-template-columns: minmax(0, 1fr); }
    .set .ctl { grid-column: 1; grid-row: auto; order: 1; justify-content: flex-start; margin-top: 10px; }
    .set > .wide, .set > textarea, .set > .items, .set > .table, .set > .entries { order: 2; }
    .set .ctl .pick, .set .ctl .fld.txt { width: 100%; }
    .toks { justify-content: flex-start; }
  }
  @media (max-width: 720px) {
    .cols { grid-template-columns: minmax(0, 1fr); row-gap: 16px; }
    .mods { position: static; display: flex; flex-wrap: wrap; align-items: center; column-gap: 4px; row-gap: 2px;
            padding-bottom: 12px; border-bottom: 1px solid var(--moxi-border); }
    .mods .glabel { flex-basis: 100%; margin: 6px 0 2px; }
    .mods a + .glabel, .mods .under + .glabel { margin-top: 8px; }
    .mods .under { margin: 0 6px 0 -4px; padding: 0; align-self: center; }
    .mods .total { margin-top: 0; }
    .mods .total::before { content: none; }
    .mods .error { flex-basis: 100%; margin-top: 4px; }
    .set { padding: 14px 16px; }
    .rows > .subh, .more, .morein { padding-left: 16px; padding-right: 16px; }
  }
`;function Ha(n){let i=n.replace(/^\/+|\/+$/g,"").split("/").filter(Boolean);return i[0]==="settings"&&i[1]?i[1]:A}var Mn=class extends ${constructor(){super(...arguments);this.route="settings";this.#e=Ao();this.#i=null;this.#t=!1;this.#n=null;this.#o=null;this.#c=null;this.#p="";this.#b=0;this.#l=null;this.#s=null;this.#u=null;this.#a=null;this.#h=new Set;this.#w=null;this.#m=new Map;this.#d=null;this.#f=new Map;this.#v=null;this.#r=null;this.#$=new Map;this.#k=null;this.#_=()=>{document.visibilityState==="visible"&&this.#e.listed!==null&&this.#P()}}static{this.styles=[Ra,Fa]}static{this.properties={route:{type:String}}}#e;#i;#t;#n;#o;#c;#p;#b;#l;#s;#u;#a;#h;#w;#m;#d;#f;#v;#r;#$;#k;#_;connectedCallback(){super.connectedCallback();let e=(this.getAttribute("route")??this.route??"settings").replace(/^\/+|\/+$/g,"");this.route=e,this.#p=location.pathname,document.addEventListener("visibilitychange",this.#_),this.#k=setInterval(()=>{let s=this.#e.address;s?.view==="module"&&s.module==="ui"&&this.#e.query.trim()===""&&this.#R()},3e4);let t=Fe!==null&&Fe.path===location.pathname?Fe.held:null;if(Fe=null,t!==null&&t.listed!==null){let s=t.address!==null&&ht(t.address)===e?t.address:null;this.#e={...t,address:s??vn(e,t.listed)},this.#H(),this.#P()}else this.#C()}disconnectedCallback(){super.disconnectedCallback(),document.removeEventListener("visibilitychange",this.#_);for(let t of[this.#n,this.#c])t!==null&&clearTimeout(t);this.#k!==null&&clearInterval(this.#k),this.#k=null;let e=this.#d;this.#d=null,e?.(),Fe=location.pathname===this.#p?{path:this.#p,held:this.#e}:null}async#C(){if(this.#i=null,this.#L(),!await this.#y(Ha(this.route)))return;let t=this.#e.listed??[];this.#e.address=vn(this.route,t),this.requestUpdate(),!(!this.#e.sections.has(this.#e.address.module)&&!await this.#y(this.#e.address.module))&&await this.#g(ie(t).filter(s=>!this.#e.sections.has(s)))}async#P(){let e=this.#e.address?.module??A;if(!await this.#y(e))return;let t=this.#e.listed??[];await this.#g(ie(t).filter(s=>s!==e))}async#g(e){let t=[...e],s=async()=>{for(let o=t.shift();o!==void 0;o=t.shift())if(!await this.#y(o))return};await Promise.all(Array.from({length:Pa},s))}async#y(e){this.#b+=1;let[t]=await Promise.all([Ie("ui",`api/settings?module=${encodeURIComponent(e)}`),e==="ui"?this.#R():null]);this.#b-=1;let s=t.data;if(t.status!==200||!Array.isArray(s?.sections)||!Array.isArray(s?.listed))return this.#e.listed===null&&(this.#i=no(t.status,s)),this.requestUpdate(),!1;let o=s.listed.filter(r=>typeof r=="string");this.#e.listed=o,this.#e.error=typeof s.error=="string"&&s.error!==""?s.error:null;for(let r of s.sections)typeof r?.module=="string"&&(this.#e.sections.set(r.module,r),Array.isArray(r.keys)&&this.#e.pending.refresh(r.module,ne(r)));for(let r of[...this.#e.sections.keys()])o.includes(r)||this.#e.sections.delete(r);return this.#H(),this.requestUpdate(),!0}async#R(){let e=await Ie("ui","api/gateway/state"),t=e.status===200?gs(e.data):null;this.#e.gateway=t,this.#e.gatewayError=t===null?xs(e.status,e.data):null,this.requestUpdate()}#T(){return this.#e.gateway?.installed===!0}#L(){this.#t=!1,this.#n!==null&&clearTimeout(this.#n),this.#n=setTimeout(()=>{this.#n=null,this.#t=!0,this.requestUpdate()},to)}#S(){this.#e=Ao(),this.#H(),this.requestUpdate(),this.#C()}#M(e){this.#e.address=e,this.#e.query="",this.#e.showAll.clear(),this.#s=null,this.#r=null;try{ko("ui",ht(e)),this.#p=location.pathname}catch{}this.requestUpdate()}#E(e,t){e.button!==0||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey||(e.preventDefault(),this.#M({view:"module",module:t,more:!1,pair:!1,missing:null}))}#A(e){e.button!==0||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey||(e.preventDefault(),this.#M({view:"changed",module:this.#e.address?.module??A,more:!1,pair:!1,missing:null}))}#F(e){this.#e.query=e,this.#s=null,this.#r=null,this.requestUpdate()}#N(){this.#e.query="",this.#e.showAll.clear(),this.requestUpdate(),this.updateComplete.then(()=>this.renderRoot.querySelector("[data-part=find] input")?.focus())}#K(){let e=this.#e.address;e!==null&&this.#M({...e,more:!e.more,missing:null})}#O(e){navigator.clipboard?.writeText(e).catch(()=>{}),this.#o=e,this.#c!==null&&clearTimeout(this.#c),this.#c=setTimeout(()=>{this.#c=null,this.#o=null,this.requestUpdate()},Na),this.requestUpdate()}#H(){let e=this.#e.pending.total()>0;if(e&&this.#d===null)this.#d=Ma(t=>this.#$e(t));else if(!e&&this.#d!==null){let t=this.#d;this.#d=null,this.#u=null,t()}}#I(e){this.#e.said.delete(e),this.#s===e&&(this.#s=null),this.#r?.module===e&&(this.#r=null),this.#H(),this.requestUpdate()}#x(e,t,s){this.#e.pending.edit(e,t,s),this.#I(e)}#X(e,t,s){s===(typeof t.value=="string"?t.value:"")?this.#e.pending.undo(e,t.name):this.#e.pending.edit(e,t,s),this.#I(e)}#D(e,t){let s=k(bt(this.#e.pending,e,t));return Array.isArray(s)?[...s]:[]}#B(e,t){return e.items==="int"||e.items==="float"?gt(t):t}#U(e,t,s){if(this.#w=null,s.trim()===""){this.requestUpdate();return}this.#x(e,t,[...this.#D(e,t),this.#B(t,s.trim())])}#J(e){this.#h.has(e)?this.#h.delete(e):this.#h.add(e),this.requestUpdate()}async#z(e,t=!1){let s=this.#e.sections.get(e);if(s===void 0||this.#l!==null)return null;let o=s.keys,r=this.#e.pending.changes(e,o);if(r.length===0)return null;if(!t&&xt(o,r)!==null)return this.#s=e,this.#r=null,this.requestUpdate(),null;this.#s=null,this.#r=null,this.#l=e,this.#e.said.delete(e),this.requestUpdate();let a=await Ie("ui","api/settings/save",this.#e.pending.body(e,o)),l=a.data,u=null,p=Date.now()/1e3;return a.status===200&&Array.isArray(l?.results)?(u=l.results,this.#e.pending.answer(e,o,u),typeof l.saved_at=="number"&&(p=l.saved_at),this.#e.said.set(e,Tn(o,u,An(p,So)))):this.#e.said.set(e,bo(a.status)),this.#l=null,this.requestUpdate(),await this.#y(e),dispatchEvent(new CustomEvent(dt)),e==="ui"&&u?.some(c=>Oe(c)&&La.includes(c.key))&&this.#xe(),e===A&&u?.some(c=>Oe(c)&&Oa.includes(c.key))&&await this.#be()&&this.#e.said.set(e,Tn(o,u,An(p,So))),this.#H(),this.requestUpdate(),u}#Y(e,t){this.#f.set(e,t),this.#r!==null&&`${this.#r.module}/${this.#r.key}`===e&&(this.#r=null),this.requestUpdate()}async#j(e,t,s,o=!1){if(this.#v!==null)return;if(!o&&En(this.#e.sections.get(e)?.keys??[],t,s)!==null){this.#r={module:e,key:t,on:s},this.#s=null,this.requestUpdate(),this.updateComplete.then(()=>{this.renderRoot.querySelector("[data-part=save]")?.scrollIntoView({block:"nearest"})});return}this.#r=null;let r=`${e}/${t}`;this.#v=r,this.#$.delete(r),this.requestUpdate();let a=await Ie("ui","api/settings/answer",{module:e,key:t,answer:s?"on":"off"}),l=a.data;a.status===200?(this.#f.delete(r),typeof l?.warning=="string"&&l.warning!==""&&this.#$.set(r,`Answered; ${l.warning}.${typeof l.fix=="string"?` Fix: ${l.fix}`:""}`)):this.#$.set(r,Us(a.status,l)),this.#v=null,this.requestUpdate(),await this.#y(e),dispatchEvent(new CustomEvent(dt))}#xe(){let e=this.#e.sections.get("ui")?.keys??[],t=o=>{let r=e.find(l=>l.name===o),a=r===void 0?void 0:k(r)??ue(r);return typeof a=="string"?a:void 0},s=t("theme.mode");if(!(s===void 0||!Ia.includes(s)))try{Ca(s,t("theme.palette"))}catch{}}async#be(){let e=await Ie("ui","api/times"),t=vo(e.data?.zone),s=$o(e.data?.clock);return e.status!==200||t===null||s===null?!1:(document.documentElement.dataset.timeZone=t,document.documentElement.dataset.clock=s,!0)}async#we(e){let t=await this.#z(e,!0);this.#se(t)}#ye(){this.#s=null,this.#r=null,this.#a=null,this.requestUpdate()}#ve(e){this.#e.pending.discard(e),this.#I(e)}#$e(e){this.#u=e,this.#s=null,this.#r=null,this.requestUpdate(),this.updateComplete.then(()=>{this.renderRoot.querySelector("[data-part=save]")?.scrollIntoView({block:"nearest"})})}#ne(){this.#u=null,this.requestUpdate()}#ie(){let e=this.#u;this.#u=null;for(let t of this.#e.pending.modules())this.#e.pending.discard(t);this.#e.said.clear(),this.#d=null,e?.()}async#ke(e){this.#a=this.#u,this.#u=null;let t=await this.#z(e);this.#se(t)}#se(e){if(this.#s!==null)return;let t=this.#a;this.#a=null,t!==null&&e!==null&&go(e)&&this.#e.pending.total()===0&&t(),this.requestUpdate()}updated(e){super.updated(e),this.#e.address!==null&&this.#n!==null&&this.#e.sections.has(this.#e.address.module)&&(clearTimeout(this.#n),this.#n=null)}render(){if(this.#i!==null)return d`<div class="moxi-page">${this.#oe()}<div class="notice failed" data-part="failed"><span class="mk"><moxi-ui-icon
          name="problem"></moxi-ui-icon></span><div class="words"><p class="sum" data-line="failed">${this.#i}</p>
        <button type="button" class="moxi-button moxi-small" @click=${()=>this.#S()}>Try again</button></div></div></div>`;let e=this.#e.address,t=this.#e.query.trim(),s=this.#e.listed,o;return s!==null&&t!==""?o=this.#Ee(t,s):s!==null&&e?.view==="changed"?o=this.#Ae(s,e.module):o=d`<div class="cols">
        ${this.#de(!0)}
        <section class="pane" data-part="pane" data-module=${e?.module??h}>${this.#_e()}</section>
      </div>`,d`<div class="moxi-page">${this.#oe()}${this.#Se()}${o}</div>`}#oe(){let e=Ys(this.#e.listed,this.#e.sections,this.#T());return d`<header class="moxi-header"><div>
      <h1 class="moxi-title">Settings</h1>
      ${e.length>0?d`<p class="moxi-summary" data-line="summary">${e.map((t,s)=>d`${s>0?" · ":""}${t.figure!==null?d`<b>${t.figure}</b>`:h}${t.text}${t.code?d`<code>${t.code}</code>`:h}`)}</p>`:h}
    </div></header>`}#Se(){let e=this.#e.query;return d`<div class="moxi-toolbar"><div class="find" data-part="find"><moxi-ui-icon name="find"></moxi-ui-icon>
      <input type="text" aria-label="Find a setting" placeholder="Find a setting" autocomplete="off" spellcheck="false"
        .value=${I(e)} @input=${t=>this.#F(t.target.value)}
        @keydown=${t=>{t.key==="Escape"&&e!==""&&(t.preventDefault(),this.#N())}}>
      ${e!==""?d`<button type="button" class="link dim" data-act="clear" @click=${()=>this.#N()}>Clear</button>`:h}
    </div></div>`}#re(e){return e!==null?d` · <span data-line="partial">${e}</span>`:h}#Ee(e,t){let{sections:s,showAll:o}=this.#e,r=uo(e,t,s,this.#T(),o),a=u=>d`<div class="resh" data-part="found-head">
      <span data-line="count">${u}</span><span data-line="reads">${oo}</span></div>`,l=r.elsewhere.map(u=>d`<p class="aside" data-line="elsewhere">${u}</p>`);return r.none!==null?d`${a(r.none)}<div class="cols">
        ${this.#de(!1)}
        <section class="pane" data-part="help"><p class="note help" data-line="help">${ro}</p>
          ${l}${this.#u!==null?this.#G(null):h}</section>
      </div>`:d`${a(d`${r.count}${this.#re(r.reading)}`)}
      ${this.#ae(r.groups,e,"found")}
      ${l}
      ${this.#le(r.groups)}`}#Ae(e,t){let s=co(e,this.#e.sections,this.#T(),t);return d`<div class="resh" data-part="found-head">
        <span data-line="count">${s.count}${this.#re(s.reading)}</span>
        <a href=${`/m/ui/settings/${t}`} class="back" data-act="back"
          @click=${o=>this.#E(o,t)}>${s.back}</a></div>
      ${this.#ae(s.groups,"","changed")}
      ${this.#le(s.groups)}`}#ae(e,t,s){return e.length===0?h:d`<div class="res" data-part=${s}>${e.map(o=>{let r=this.#e.sections.get(o.module),a=this.#l===o.module;return d`<section class="moxi-section" data-group-of=${o.module}>
        <div class="moxi-section-head"><h2><a href=${`/m/ui/settings/${o.module}`} data-open=${o.module}
            @click=${l=>this.#E(l,o.module)}>${o.module}</a></h2>
          <span class="moxi-note" data-line="tally">${o.tally}</span></div>
        <div class="pane" data-part="group" data-module=${o.module}>
          <div class="moxi-box rows">
            ${o.keys.map(l=>this.#q(r,l,zs(r,l)||a,t))}
            ${o.more!==null?d`<p class="morein" data-line="more-in">${o.more.replace(/ · Show them$/,"")} · <button
                type="button" class="moxi-button moxi-quiet moxi-small" data-act="show-all"
                @click=${()=>this.#Te(o.module)}>Show them</button></p>`:h}
          </div>
          ${this.#Me(r)}
        </div>
      </section>`})}</div>`}#Te(e){this.#e.showAll.add(e),this.requestUpdate()}#Me(e){let t=e.module;return this.#u!==null?h:this.#e.pending.count(t)>0||this.#l===t||this.#s===t||this.#e.said.has(t)?this.#fe(e,!0):h}#le(e){if(this.#u===null)return h;let t=this.#e.pending.modules(),s=t.length===1&&e.some(o=>o.module===t[0])?t[0]:null;return this.#G(s)}#de(e){let{listed:t,sections:s,error:o,address:r,pending:a}=this.#e;if(t===null)return d`<nav class="mods" data-part="list" aria-label="Modules" data-reading></nav>`;let l=mn(t,s,this.#T());return d`<nav class="mods" data-part="list" aria-label="Modules" ?data-reading=${l===null}>
      ${Js(Xs(t,s,this.#T())).map(u=>d`<p class="glabel" data-line="group">${u.label}</p>
        ${u.entries.map(p=>{let c=e&&r?.view==="module"&&r.module===p.module,m=a.count(p.module);return d`<a href=${`/m/ui/settings/${p.module}`} data-list=${p.module} class=${m>0?"u":""}
              aria-current=${c?"page":h} @click=${f=>this.#E(f,p.module)}
            >${p.module}${p.changed!==null?d`<span class="moxi-chip moxi-count" data-line="count"
              title=${`${p.changed} changed from the default`}>${p.changed}</span>`:h}</a>
            ${m>0?d`<span class="under" data-line="unsaved">${m} not saved</span>`:h}
            ${p.unreadable?d`<span class="under" data-line="unreadable">can't be read</span>`:h}`})}`)}
      ${l!==null&&l>0?d`<a class="total" href="/m/ui/settings/changed" data-line="changed"
          @click=${u=>this.#A(u)}>All changed<span class="moxi-chip moxi-count"
          >${l}</span></a>`:h}
      ${o!==null?d`<p class="error" data-line="error">${o}</p>`:h}
    </nav>`}#_e(){let e=this.#e.address;if(e===null)return this.#t?d`<p class="note" data-line="reading">${bn}</p>`:h;let t=this.#e.sections.get(e.module),s=e.missing!==null?d`<p class="missing" data-line="missing">${e.missing}</p>`:h,o=this.#u!==null?this.#G(e.module):h;switch(Qs(t)){case"reading":return d`${this.#t?d`<p class="note" data-line="reading">${bn}</p>`:h}${o}${s}`;case"unreadable":{let r=t;return d`${this.#Z(r)}${this.#ue(r)}${o}${this.#te(r)}${s}`}case"empty":return d`${this.#Z(t)}<moxi-ui-empty icon="settings" line=${eo}
          data-line="empty"></moxi-ui-empty>${o}${this.#te(t)}${s}`;default:return d`${this.#Z(t)}${this.#Re(t,e)}${this.#fe(t)}${this.#te(t)}${s}`}}#Z(e){let t=ce(e,this.#T());return d`<div class="phead" data-part="pane-head">
      <h2 data-line="name">${e.module}</h2>
      ${t>0?d`<span class="dim" data-line="changed-count">${t} changed</span>`:h}
      ${e.file?d`<span class="file" data-line="file">Kept in <code>${e.file}</code></span>`:h}
    </div>`}#Q(e,t,s,o,r){return d`<div class="notice" data-part=${e}><span class="mk"><moxi-ui-icon name="problem"></moxi-ui-icon></span>
      <div class="words"><p class="sum" data-line=${t}>${s}</p>
        ${r?d`<p class="fix" data-line=${o}>Fix: <code>${r}</code>
          ${this.#ee(r)}</p>`:h}</div></div>`}#ue(e){return this.#Q("unreadable","unreadable",io(e),"fix",e.fix||null)}#Re(e,t){let s=Pe(e.module,e.keys),{first:o,more:r}=Vs(Bs(s).filter(f=>!pn(f))),a=this.#l===e.module,l=e.readonly||a,u=e.module==="ui"?this.#Le(e,t,l):h,p=d`${e.error!==null?this.#ue(e):h}${this.#Ce(e,l)}`,c=this.#Ne(e,s,a);if(r===null){let f=o.length>0?d`<div class="moxi-box rows" data-part="rows">${this.#W(e,o,l)}</div>`:h;return d`${p}${f}${c}${u}`}let m=Gs(r);return d`${p}<div class="moxi-box rows" data-part="rows">${this.#W(e,o,l)}
      <div class="more" data-part="more" ?data-open=${t.more}>
        <span><b>More</b><span data-line="more">${m.text}${m.changed?` · ${m.changed}`:""}</span></span>
        <button type="button" class="moxi-button moxi-quiet moxi-small" aria-expanded=${String(t.more)}
          @click=${()=>this.#K()}>${t.more?"Hide":"Show"}<moxi-ui-icon name="chevron"></moxi-ui-icon></button>
      </div>
      ${t.more?this.#W(e,r,l):h}</div>${c}${u}`}#Ce(e,t){let s=Is(e.module,ne(e));return s.length===0?h:d`<section class="psec inst" data-part="install">
      <div class="sech"><h3 class="subh" data-group="install">${Fs}</h3>
        <p class="tbll" data-line="install-line">${Hs}</p></div>
      <div class="moxi-box rows">${s.map(o=>this.#Pe(e,o,t))}</div>
    </section>`}#Pe(e,t,s){let o=t.install,r=e.module,a=`${r}/${t.name}`,l=this.#$.get(a),u=d`<p class="q" data-line="question">${Ds(o)}</p>`,p=l!==void 0?d`<div class="l2 dl"><span class="said" data-line="answer-said">${l}</span></div>`:h;if(o.answered)return d`<div class="ask" data-install=${t.name} data-answered>${u}${this.#q(e,t,s)}${p}</div>`;let c=xn(t),m=this.#f.get(a)??o.suggested,f=this.#v===a,g=s||c.locked||this.#v!==null,x=d`<code class=${c.labelled?"key":"key own"} data-line="key">${c.name}</code>`;return d`<div class="ask" data-install=${t.name} data-unanswered>
      ${u}
      <div class="set" data-key=${c.name} ?data-locked=${g}>
        <div class="l1">
          <span class="lb">${c.labelled?d`<span data-line="label">${c.label}</span><wbr>${x}`:x}</span>
          <span class="ctl acts">
            <span class="tri" role="radiogroup" aria-label=${c.label} data-control=${c.name}>${[!0,!1].map(b=>d`<button
              type="button" role="radio" data-value=${b?"on":"off"} aria-checked=${String(b===m)}
              ?disabled=${g} @click=${()=>this.#Y(a,b)}>${b?"On":"Off"}</button>`)}</span>
            <button type="button" class="moxi-button" data-act="answer" ?disabled=${g}
              @click=${()=>{this.#j(r,t.name,m)}}>${f?"Answering…":"Confirm"}</button>
          </span>
        </div>
        <div class="l2"><span class="said">${c.lines.map((b,v)=>d`${v>0?" ":""}<span data-line="line">${b}</span>`)}</span></div>
        <div class="l2 dl"><span class="nt" data-line="unanswered">${Ks(o,k(t)===!0)}</span></div>
      </div>
      ${p}
    </div>`}#Ne(e,t,s){return pt(e.keys,t).map(o=>d`<section class="psec tbl" data-part="table" data-table=${o.title}>
      <div class="sech"><h3 class="tblh" data-line="table-title">${o.title}</h3>
        ${o.line!==null?d`<p class="tbll" data-line="table-line">${o.line}</p>`:h}</div>
      ${o.error!==null?this.#Q("table-error","table-error",o.error,"table-fix",o.fix):d`<div class="moxi-box rows">${this.#W(e,o.keys,s)}</div>`}
    </section>`)}#Le(e,t,s){let{gateway:o,gatewayError:r}=this.#e,a=d`<div class="sech"><h3 class="subh" data-group="phone">${ls}</h3></div>`;if(o===null&&r!==null)return d`<section class="psec" data-part="phone">${a}${this.#Q("phone-failed","phone-failed",r,"",null)}</section>`;if(o?.installed!==!0)return h;let l=j(e.module,e.keys,!0).filter(u=>Ce(e.module,u));return d`<section class="psec" data-part="phone">${a}
      ${l.length>0?d`<div class="moxi-box rows">${l.map(u=>this.#q(e,u,s))}</div>`:h}
      <moxi-ui-phones .state=${o} ?pairing=${t.pair}
        @phone-pair=${u=>this.#Oe(u.detail.open)}></moxi-ui-phones>
    </section>`}#Oe(e){let t=this.#e.address;if(!(t===null||t.view!=="module"||t.module!=="ui"||t.pair===e)){this.#e.address={...t,pair:e,missing:null};try{ko("ui",ht(this.#e.address)),this.#p=location.pathname}catch{}this.requestUpdate()}}#W(e,t,s){return qs(t).map(o=>d`
      ${o.group?d`<div class="subh" data-group=${o.group}>${o.group}</div>`:h}
      ${o.keys.map(r=>this.#q(e,r,s))}`)}#q(e,t,s,o=""){let r=e.module,a=this.#e.pending,l=bt(a,r,t),u=xn(l),p=s||u.locked,c=a.heldLine(r,e.keys,u.name),m=a.noteOf(r,u.name),f=c?.hurts===!0||fo(t,k(l)),g=this.#o===u.name?d`<span class="copied" data-line="copied">Copied</span>`:h,x=d`<code class=${u.labelled?"key":"key own"} title="Copy the key" role="button" tabindex="0"
        data-line="key" @click=${()=>this.#O(u.name)}
        @keydown=${_=>{(_.key==="Enter"||_.key===" ")&&(_.preventDefault(),this.#O(u.name))}}
      >${this.#V(u.name,o)}</code>`,b=m!==void 0||u.lines.length>0||u.defaults!==null||c!==null,v=["set",c!==null?"un":"",f?"dg":""].filter(Boolean).join(" "),se=m!==void 0||u.lines.length>0,H=c!==null||u.defaults!==null;return d`<div class=${v} data-key=${u.name} ?data-locked=${p} ?data-held=${c!==null}
        ?data-changed=${Zs(t)}>
      <div class="l1">
        <span class="lb">${u.labelled?d`<span data-line="label">${this.#V(u.label,o)}</span><wbr>${x}`:x}${g}</span>
        <span class="ctl">${this.#Fe(r,t,u,p,{danger:f})}</span>
      </div>
      ${u.control.kind==="switches"?h:this.#me(r,t,u,p,{danger:f})}
      ${b&&se?d`<div class="l2">
        <span class="said">${m!==void 0?this.#ce(m.text,m.copy):u.lines.map((_,Po)=>d`${Po>0?" ":""}<span data-line="line">${this.#V(_,o)}</span>`)}</span>
      </div>`:h}
      ${b&&H?d`<div class="l2 dl">${c!==null?this.#pe(r,u.name,c.text,c.hurts):u.defaults!==null?d`<span class="nt" data-line="default">default ${u.defaults.words}${u.defaults.reset?d` · <button type="button" class="small" data-act="reset" ?disabled=${p}
              @click=${()=>{a.reset(r,t),this.#I(r)}}><moxi-ui-icon
              name="reset"></moxi-ui-icon>Reset</button>`:h}</span>`:h}</div>`:h}
      ${u.refused!==null||u.warning!==null?d`<div class="l2 prob"><moxi-ui-icon name="problem"></moxi-ui-icon><span class="said">${u.refused!==null?d`<span data-line="refused">${this.#V(u.refused,o)}</span>`:h}${u.refused!==null&&u.warning!==null?" ":""}${u.warning!==null?d`<span data-line="warning">${this.#V(u.warning,o)}</span>`:h}</span></div>`:h}
      ${this.#Ie(r,t)}
      ${u.terminal!==null?d`<div class="l2"><span class="said"><span data-line="terminal">${u.terminal.lead} <code>${u.terminal.command}</code></span> ${this.#ee(u.terminal.command)}</span></div>`:h}
      ${u.control.kind==="switches"?this.#me(r,t,u,p,{danger:f}):h}
    </div>`}#Ie(e,t){let s=this.#e.gateway;if(s===null||!Ce(e,t)||t.name!=="gateway.enabled")return h;let o=bs(s);return o!==null?d`<div class="l2"><span class="said" data-line="access">${o}</span></div>`:h}#V(e,t){return t===""?e:ao(e,t).map(s=>s.hit?d`<span class="hit">${s.text}</span>`:s.text)}#ce(e,t){let s=e.startsWith("Not saved.")?"Not saved.":null;return d`<span data-line="note">${s!==null?d`<b>${s}</b>${e.slice(s.length)}`:e}</span>${t?d` ${this.#ee(t)}`:h}`}#pe(e,t,s,o){let[r,...a]=s.split(" · "),l=r==="not saved"?d`<b>${r}</b>${a.length>0?` · ${a.join(" · ")}`:""}`:s;return d`<span class="nt" data-line="held"><span class=${o?"w":""}>${l}</span> · <button type="button"
      class="small" data-act="undo" ?disabled=${this.#l===e}
      @click=${()=>{this.#e.pending.undo(e,t),this.#I(e)}}>Undo</button></span>`}#ee(e){return this.#o===e?d`<span class="copied" data-line="copied">Copied</span>`:d`<button type="button" class="link" data-act="copy" @click=${()=>this.#O(e)}>Copy</button>`}#Fe(e,t,s,o,{danger:r}){let a=s.control,l=s.name,u=`${e}/${l}`;switch(a.kind){case"switch":return d`<moxi-ui-toggle ?on=${a.on} label=${s.label} data-control=${l} ?disabled=${o}
          tone=${r?"danger":h}
          @moxi-toggle-change=${p=>this.#x(e,t,p.detail.on)}></moxi-ui-toggle>`;case"choices":return d`<moxi-ui-switch label=${s.label} data-control=${l} value=${a.selected} ?disabled=${o}
          @moxi-switch-change=${p=>this.#x(e,t,p.detail.value)}>
          ${a.options.map(p=>d`<moxi-ui-segment value=${p.value}>${p.words}</moxi-ui-segment>`)}
          </moxi-ui-switch>`;case"pick":return d`<span class="pick"><select class="fld" aria-label=${s.label} data-control=${l} ?disabled=${o}
          .value=${I(a.selected)} @change=${p=>this.#x(e,t,p.target.value)}>${a.options.map(p=>d`<option
            value=${p.value} ?selected=${p.value===a.selected}>${p.words}</option>`)}</select><span
            class="caret" aria-hidden="true">▾</span></span>`;case"number":return d`<input class="fld num" type="text" inputmode=${a.whole?"numeric":"decimal"}
          aria-label=${s.label} data-control=${l} ?disabled=${o}
          .value=${I(this.#he(u,gt,k(bt(this.#e.pending,e,t)),a.text))}
          @input=${p=>{let c=p.target.value;this.#m.set(u,c),this.#x(e,t,gt(c))}}>
          ${a.unit?d`<span class="unit">${a.unit}</span>`:h}`;case"text":return d`<input class="fld txt" type="text" aria-label=${s.label} data-control=${l}
          placeholder=${a.path?Ns:h} .value=${I(a.text)} ?disabled=${o}
          @input=${p=>this.#x(e,t,p.target.value)}>`;case"long":case"lines":case"toml":{let p=this.#h.has(u),c=d`<button type="button" class="link" data-act="edit" aria-expanded=${String(p)}
          ?disabled=${o&&!p} @click=${()=>this.#J(u)}>${p?"Done":"Edit"}</button>`;return a.kind==="lines"?d`<span class="dim" data-control=${l}>${a.items.length}
            ${a.items.length===1?"line":"lines"} · ${c}</span>`:d`<span data-control=${l}>${c}</span>`}case"names":{let p=this.#D(e,t);return d`<span class="toks" data-control=${l}>${a.items.length===0?d`<span class="dim" data-line="none">none</span>`:a.items.map((c,m)=>d`<span class="tok" data-item=${c}>${c}<button type="button"
              class="link" aria-label=${`Remove ${c}`} data-act="remove" ?disabled=${o}
              @click=${()=>this.#x(e,t,p.filter((f,g)=>g!==m))}>×</button></span>`)}
          ${this.#w===u?d`<input class="fld add" type="text" aria-label=${`Add to ${s.label}`} data-act="item"
                @keydown=${c=>this.#De(c,e,t)}
                @blur=${c=>this.#U(e,t,c.target.value)}>`:d`<button type="button" class="link dim" data-act="add" ?disabled=${o}
                @click=${()=>this.#He(u)}>Add</button>`}</span>`}case"rows":return d`<button type="button" class="link dim" data-control=${l} data-act="add" ?disabled=${o}
          @click=${()=>this.#x(e,t,[...this.#D(e,t),Object.fromEntries(a.columns.map(p=>[p,""]))])}>Add a row</button>`;case"switches":return h;case"word":return d`<span data-control=${l} data-line="word">${a.text}</span>`}}#he(e,t,s,o){let r=this.#m.get(e);return r!==void 0&&F(t(r),s)?r:o}#He(e){this.#w=e,this.requestUpdate(),this.updateComplete.then(()=>this.renderRoot.querySelector("input[data-act=item]")?.focus())}#De(e,t,s){let o=e.target;if(e.key==="Enter"){e.preventDefault();let r=o.value;o.value="",this.#U(t,s,r)}else e.key==="Escape"&&(e.preventDefault(),o.value="",this.#w=null,this.requestUpdate())}#me(e,t,s,o,{danger:r}){let a=s.control,l=this.#h.has(`${e}/${s.name}`);switch(a.kind){case"long":return l?d`<textarea class="fld" aria-label=${s.label} data-field=${s.name} ?disabled=${o}
            .value=${I(a.text)} @input=${u=>this.#x(e,t,u.target.value)}></textarea>`:d`<span class="wide" data-line="first">${a.first}</span>`;case"toml":return l?d`<textarea class="fld" aria-label=${s.label} data-field=${s.name} ?disabled=${o}
            .value=${I(a.text)} @input=${u=>this.#X(e,t,u.target.value)}></textarea>`:h;case"lines":{if(!l)return a.first?d`<span class="wide" data-line="first">${a.first}</span>`:h;let u=this.#D(e,t);return d`<div class="items" data-field=${s.name}>${a.items.map((p,c)=>d`<div class="item">
            <input class="fld" type="text" aria-label=${`${s.label}, line ${c+1}`} ?disabled=${o}
              .value=${I(p)} @input=${m=>this.#x(e,t,u.map((f,g)=>g===c?this.#B(t,m.target.value):f))}>
            <button type="button" class="link dim" data-act="remove" ?disabled=${o}
              @click=${()=>this.#x(e,t,u.filter((m,f)=>f!==c))}>Remove</button></div>`)}
          <span><button type="button" class="link dim" data-act="add" ?disabled=${o}
            @click=${()=>this.#x(e,t,[...u,""])}>Add a line</button></span></div>`}case"rows":{let u=this.#D(e,t),p=t.json!==void 0?k(t):null,c=(g,x)=>b=>{let v=Array.isArray(p)?p[g]?.[x]:void 0;if(v===void 0||typeof v=="string")return b;try{return JSON.parse(b)}catch{return b}},m=(g,x,b)=>{this.#m.set(`${e}/${s.name}/${g}.${x}`,b);let v=c(g,x)(b);this.#x(e,t,u.map((se,H)=>H===g?{...se,[x]:v}:se))},f=`repeat(${a.columns.length}, minmax(0, 1fr)) auto`;return d`<div class="table" role="table" aria-label=${s.label}
            ${as(g=>g?.style.setProperty("grid-template-columns",f))}>
          <div class="trow" role="row">${a.columns.map(g=>d`<span class="h" role="columnheader">${g}</span>`)}<span></span></div>
          ${a.rows.map((g,x)=>d`<div class="trow" role="row">${a.columns.map(b=>d`<input class="fld" type="text"
              aria-label=${`${b}, row ${x+1}`} data-cell=${`${x}.${b}`} ?disabled=${o}
              .value=${I(this.#he(`${e}/${s.name}/${x}.${b}`,c(x,b),g[b],Da(g[b])))}
              @input=${v=>m(x,b,v.target.value)}>`)}
            <button type="button" class="link dim" data-act="remove" ?disabled=${o}
              @click=${()=>this.#x(e,t,u.filter((b,v)=>v!==x))}>Remove</button></div>`)}
        </div>`}case"switches":return d`<div class="entries">${a.toggles.map(u=>this.#Ke(e,t,s,u,o,{danger:r}))}</div>`;default:return h}}#Ke(e,t,s,o,r,{danger:a}){let l=this.#e.pending,u=this.#e.sections.get(e),p=l.heldLine(e,u?.keys??[t],o.key),c=l.noteOf(e,o.key),m=(Array.isArray(t.entries)?t.entries:[]).find(g=>g?.key===o.key),f=[o.line,o.locked?un:null].filter(g=>g!==null);return d`<div class=${p!==null?"entry un":"entry"} data-entry=${o.key}>
      <span>${o.label}</span>
      <moxi-ui-toggle ?on=${o.on} label=${`${s.label} ${o.label}`}
        data-control=${o.key} ?disabled=${r||o.locked} tone=${a?"danger":h}
        @moxi-toggle-change=${g=>{l.editEntry(e,t,m?.name??o.label,g.detail.on),this.#I(e)}}
      ></moxi-ui-toggle>
      ${f.length>0||p!==null||c!==void 0?d`<span class="l2">
        <span class="said">${c!==void 0?this.#ce(c.text,c.copy):f.map(g=>d`<span data-line="line">${g}</span> `)}</span>
        ${p!==null?this.#pe(e,o.key,p.text,p.hurts):h}</span>`:h}
    </div>`}#fe(e,t=!1){let s=e.module;if(this.#u!==null)return this.#G(s);let o=e.keys,a=this.#e.pending.changes(s,o),l=this.#r?.module===s?this.#r:null,u=l!==null?o.find(_=>_.name===l.key):void 0,p=l!==null&&u?.install?.answered===!1?En(o,l.key,l.on):null;if(l!==null&&p!==null)return this.#ge(p,()=>{this.#j(s,l.key,l.on,!0)});if(this.#s===s){let _=xt(o,a);if(_!==null)return this.#ge(_,()=>{this.#we(s)})}let c=this.#l===s,m=this.#e.said.get(s),f=c||m===void 0?wo(o,a,c):m,[g,...x]=f.split(" · "),b=/^\d+ (not saved|of \d+ saved)/.exec(g),v=t&&b?.[1]==="not saved"?` in ${s}`:"",se=b!==null?d`<b>${b[0]}</b>${v}${g.slice(b[0].length)}${x.length>0?` · ${x.join(" · ")}`:""}`:f,H=a.length>0&&!c;return d`<div class="savebar"><div class="save" data-part="save" data-state=${c?"saving":H?"held":"rest"}>
      <p class="msg" data-line="save">${se}</p>
      <span class="btns">${H?d`<button type="button" class="moxi-button moxi-quiet" @click=${()=>this.#ve(s)}
          >Discard</button>`:h}
        <button type="button" class=${H?"moxi-button moxi-primary":"moxi-button"} ?disabled=${!H}
          @click=${()=>{this.#z(s)}}>Save</button></span>
    </div></div>`}#ge(e,t){return d`<div class="savebar"><div class="save conf" data-part="save" data-state="confirm">
      <p class="msg" data-line="save">${e.asks.map((s,o)=>d`${o>0?" ":""}<b class="w"
        data-line="ask">${s.ask}</b> ${s.confirm}`)} ${e.rest}</p>
      <span class="btns"><button type="button" class="moxi-button moxi-quiet" @click=${()=>this.#ye()}>${e.back}</button>
        <button type="button" class="moxi-button wn" @click=${t}>${e.button}</button></span>
    </div></div>`}#G(e){let t=this.#e.pending,o=yo(t,e,c=>{let m=this.#e.sections.get(c)?.keys??[];return t.changes(c,m).map(f=>Le(m,f.name))});if(o===null)return h;let[r,...a]=o.lines,l=o.buttons.includes("Save and leave"),[u,...p]=l?r.split("? "):[r.replace(/\?$/,""),""];return d`<div class="savebar"><div class="save conf" data-part="save" data-state="leave">
      <p class="msg" data-line="save"><b>${u}?</b>${l?` ${p.join("? ")}`:h}
        ${a.map(c=>d`<span data-line="leave">${c}</span>`)}</p>
      <span class="btns">${l?d`<button type="button" class="moxi-button moxi-quiet" @click=${()=>this.#ne()}>Stay</button>
          <button type="button" class="moxi-button moxi-quiet" @click=${()=>this.#ie()}>Leave without saving</button>
          <button type="button" class="moxi-button moxi-primary" @click=${()=>{this.#ke(e)}}
            >Save and leave</button>`:d`<button type="button" class="moxi-button moxi-quiet" @click=${()=>this.#ie()}>Leave without saving</button>
          <button type="button" class="moxi-button" @click=${()=>this.#ne()}>Stay</button>`}</span>
    </div></div>`}#te(e){let t=this.#Ue(e.module),s=pt(e.keys,[]).map(Ws).filter(o=>o!==null);return d`<div class="foot" data-part="foot">
      <span class="files">${s.map(o=>d`<span class="file" data-line="table-file">${o}</span>`)}</span>
      ${t!==null?d`<a href=${`/m/${e.module}/${t.route}`} data-module=${e.module}
        data-route=${t.route} data-line="page">${t.title}</a>`:h}
    </div>`}#Ue(e){if(e==="ui")return{route:"modules",title:"Modules"};if(!_a(e))return null;let t=Ta(e).find(s=>s.name==="page");return t?{route:"",title:t.title}:null}};function Da(n){return n==null?"":typeof n=="string"?n:JSON.stringify(n)}customElements.get(Eo)||customElements.define(Eo,Mn);var Ka=["again","edit-helper","edit-preset","edit-seat","name","new","preset","project","resume","seat"];function He(n){return decodeURIComponent(n.replace(/~([0-9a-f]{2})/gi,"%$1"))}function To(n){let i=/^box\/([^/]+)\/([^/?#]+)(?:\/([^/?#]+))?\/?$/.exec(n);if(i===null||!Ka.some(r=>r===i[1]))return null;let[,e,t,s]=i,o=e;try{if(o==="new"){let a=He(t);return a==="helper"&&s!==void 0?{state:o,id:a,from:He(s)}:s===void 0&&(a==="helper"||a==="project-preset")?{state:o,id:a}:null}if(s!==void 0)return null;let r=o==="preset"?t.indexOf(":"):-1;return r===-1?{state:o,id:He(t)}:r===0||r===t.length-1?null:{state:o,id:He(t.slice(0,r)),name:He(t.slice(r+1))}}catch{return null}}var nu=1440*60*1e3;var wu=Object.freeze(["running","scheduled","idle","held","off","done","yours","failed"]),Ua=["moving","stalled"];var za=["state","word","count","label","key"],ja=["settled","here","open","quiet","wide","plain",...Ua],yu=[...za,...ja];var Va=Object.freeze({label:"",mark:"",count:0,waits:!1,words:"",gone:!1});var Au=new Set("aefhilmnorsx");var Wa={home:!1,rightPose:"none",optionsOpen:!1,filter:"needs",rightFilled:!1},dc={...Wa};function _o(n){return/^\/*$/.test(n)||To(n)!==null}function Ro(n){let i=n.replace(/\/+$/,"");return i==="modules"||i.startsWith("modules/")}var Co="moxi-ui-page",Xa=E`
  :host { display: block; min-width: 0; }
  h1 { margin: 0 0 calc(var(--moxi-gap) * 2); font-size: 1.4em; }
  p { margin: 0; overflow-wrap: anywhere; }
  a { color: var(--moxi-accent); }
  .bar { display: flex; flex-wrap: wrap; align-items: baseline; gap: var(--moxi-gap) calc(var(--moxi-gap) * 2);
         margin-bottom: calc(var(--moxi-gap) * 2); }
  .dim { color: var(--moxi-text-dim); }
  :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
`,_n=class extends ${constructor(){super(...arguments);this.route="";this.#e="none";this.#i=""}static{this.styles=Xa}static{this.properties={route:{type:String}}}#e;#i;connectedCallback(){super.connectedCallback();let e=this.getAttribute("route")??this.route??"",t=e.replace(/^\/+|\/+$/g,"");this.#i=t,_o(e)?this.#e="home":Ro(t)?this.#e="modules":t==="settings"||t.startsWith("settings/")?this.#e="settings":this.#e="none"}render(){return this.#e==="home"?d`<moxi-ui-home></moxi-ui-home>`:this.#e==="modules"?d`<moxi-ui-modules route=${this.#i}></moxi-ui-modules>`:this.#e==="settings"?this.#n():d`<h1>Nothing is here</h1>
      <p>${this.#t("ui","modules","Open the Modules page")}.</p>`}#t(e,t,s){return d`<a href=${`/m/${e}/${t}`} @click=${o=>{o.button!==0||o.metaKey||o.ctrlKey||o.shiftKey||o.altKey||(o.preventDefault(),Ga(e,t))}}>${s}</a>`}#n(){return qa()?d`<p class="dim" data-line="desk">Settings are changed at the desk, on the computer's Moxi page.</p>
        <div class="bar">${this.#t("ui","","Home")}</div>`:d`<moxi-ui-settings route=${this.#i}></moxi-ui-settings>`}};customElements.get(Co)||customElements.define(Co,_n);export{_n as UiPage};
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
