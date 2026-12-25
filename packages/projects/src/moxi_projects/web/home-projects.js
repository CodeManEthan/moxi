var z=globalThis,W=z.ShadowRoot&&(z.ShadyCSS===void 0||z.ShadyCSS.nativeShadow)&&"adoptedStyleSheets"in Document.prototype&&"replace"in CSSStyleSheet.prototype,le=Symbol(),Pe=new WeakMap,O=class{constructor(t,n,r){if(this._$cssResult$=!0,r!==le)throw Error("CSSResult is not constructable. Use `unsafeCSS` or `css` instead.");this.cssText=t,this.t=n}get styleSheet(){let t=this.o,n=this.t;if(W&&t===void 0){let r=n!==void 0&&n.length===1;r&&(t=Pe.get(n)),t===void 0&&((this.o=t=new CSSStyleSheet).replaceSync(this.cssText),r&&Pe.set(n,t))}return t}toString(){return this.cssText}},je=e=>new O(typeof e=="string"?e:e+"",void 0,le),A=(e,...t)=>{let n=e.length===1?e[0]:t.reduce((r,o,s)=>r+(i=>{if(i._$cssResult$===!0)return i.cssText;if(typeof i=="number")return i;throw Error("Value passed to 'css' function must be a 'css' function result: "+i+". Use 'unsafeCSS' to pass non-literal values, but take care to ensure page security.")})(o)+e[s+1],e[0]);return new O(n,e,le)},Le=(e,t)=>{if(W)e.adoptedStyleSheets=t.map(n=>n instanceof CSSStyleSheet?n:n.styleSheet);else for(let n of t){let r=document.createElement("style"),o=z.litNonce;o!==void 0&&r.setAttribute("nonce",o),r.textContent=n.cssText,e.appendChild(r)}},ae=W?e=>e:e=>e instanceof CSSStyleSheet?(t=>{let n="";for(let r of t.cssRules)n+=r.cssText;return je(n)})(e):e;var{is:Bt,defineProperty:Kt,getOwnPropertyDescriptor:Vt,getOwnPropertyNames:zt,getOwnPropertySymbols:Wt,getPrototypeOf:Gt}=Object,G=globalThis,Te=G.trustedTypes,qt=Te?Te.emptyScript:"",Yt=G.reactiveElementPolyfillSupport,M=(e,t)=>e,ue={toAttribute(e,t){switch(t){case Boolean:e=e?qt:null;break;case Object:case Array:e=e==null?e:JSON.stringify(e)}return e},fromAttribute(e,t){let n=e;switch(t){case Boolean:n=e!==null;break;case Number:n=e===null?null:Number(e);break;case Object:case Array:try{n=JSON.parse(e)}catch{n=null}}return n}},Oe=(e,t)=>!Bt(e,t),Ce={attribute:!0,type:String,converter:ue,reflect:!1,useDefault:!1,hasChanged:Oe};Symbol.metadata??=Symbol("metadata"),G.litPropertyMetadata??=new WeakMap;var y=class extends HTMLElement{static addInitializer(t){this._$Ei(),(this.l??=[]).push(t)}static get observedAttributes(){return this.finalize(),this._$Eh&&[...this._$Eh.keys()]}static createProperty(t,n=Ce){if(n.state&&(n.attribute=!1),this._$Ei(),this.prototype.hasOwnProperty(t)&&((n=Object.create(n)).wrapped=!0),this.elementProperties.set(t,n),!n.noAccessor){let r=Symbol(),o=this.getPropertyDescriptor(t,r,n);o!==void 0&&Kt(this.prototype,t,o)}}static getPropertyDescriptor(t,n,r){let{get:o,set:s}=Vt(this.prototype,t)??{get(){return this[n]},set(i){this[n]=i}};return{get:o,set(i){let u=o?.call(this);s?.call(this,i),this.requestUpdate(t,u,r)},configurable:!0,enumerable:!0}}static getPropertyOptions(t){return this.elementProperties.get(t)??Ce}static _$Ei(){if(this.hasOwnProperty(M("elementProperties")))return;let t=Gt(this);t.finalize(),t.l!==void 0&&(this.l=[...t.l]),this.elementProperties=new Map(t.elementProperties)}static finalize(){if(this.hasOwnProperty(M("finalized")))return;if(this.finalized=!0,this._$Ei(),this.hasOwnProperty(M("properties"))){let n=this.properties,r=[...zt(n),...Wt(n)];for(let o of r)this.createProperty(o,n[o])}let t=this[Symbol.metadata];if(t!==null){let n=litPropertyMetadata.get(t);if(n!==void 0)for(let[r,o]of n)this.elementProperties.set(r,o)}this._$Eh=new Map;for(let[n,r]of this.elementProperties){let o=this._$Eu(n,r);o!==void 0&&this._$Eh.set(o,n)}this.elementStyles=this.finalizeStyles(this.styles)}static finalizeStyles(t){let n=[];if(Array.isArray(t)){let r=new Set(t.flat(1/0).reverse());for(let o of r)n.unshift(ae(o))}else t!==void 0&&n.push(ae(t));return n}static _$Eu(t,n){let r=n.attribute;return r===!1?void 0:typeof r=="string"?r:typeof t=="string"?t.toLowerCase():void 0}constructor(){super(),this._$Ep=void 0,this.isUpdatePending=!1,this.hasUpdated=!1,this._$Em=null,this._$Ev()}_$Ev(){this._$ES=new Promise(t=>this.enableUpdating=t),this._$AL=new Map,this._$E_(),this.requestUpdate(),this.constructor.l?.forEach(t=>t(this))}addController(t){(this._$EO??=new Set).add(t),this.renderRoot!==void 0&&this.isConnected&&t.hostConnected?.()}removeController(t){this._$EO?.delete(t)}_$E_(){let t=new Map,n=this.constructor.elementProperties;for(let r of n.keys())this.hasOwnProperty(r)&&(t.set(r,this[r]),delete this[r]);t.size>0&&(this._$Ep=t)}createRenderRoot(){let t=this.shadowRoot??this.attachShadow(this.constructor.shadowRootOptions);return Le(t,this.constructor.elementStyles),t}connectedCallback(){this.renderRoot??=this.createRenderRoot(),this.enableUpdating(!0),this._$EO?.forEach(t=>t.hostConnected?.())}enableUpdating(t){}disconnectedCallback(){this._$EO?.forEach(t=>t.hostDisconnected?.())}attributeChangedCallback(t,n,r){this._$AK(t,r)}_$ET(t,n){let r=this.constructor.elementProperties.get(t),o=this.constructor._$Eu(t,r);if(o!==void 0&&r.reflect===!0){let s=(r.converter?.toAttribute!==void 0?r.converter:ue).toAttribute(n,r.type);this._$Em=t,s==null?this.removeAttribute(o):this.setAttribute(o,s),this._$Em=null}}_$AK(t,n){let r=this.constructor,o=r._$Eh.get(t);if(o!==void 0&&this._$Em!==o){let s=r.getPropertyOptions(o),i=typeof s.converter=="function"?{fromAttribute:s.converter}:s.converter?.fromAttribute!==void 0?s.converter:ue;this._$Em=o;let u=i.fromAttribute(n,s.type);this[o]=u??this._$Ej?.get(o)??u,this._$Em=null}}requestUpdate(t,n,r,o=!1,s){if(t!==void 0){let i=this.constructor;if(o===!1&&(s=this[t]),r??=i.getPropertyOptions(t),!((r.hasChanged??Oe)(s,n)||r.useDefault&&r.reflect&&s===this._$Ej?.get(t)&&!this.hasAttribute(i._$Eu(t,r))))return;this.C(t,n,r)}this.isUpdatePending===!1&&(this._$ES=this._$EP())}C(t,n,{useDefault:r,reflect:o,wrapped:s},i){r&&!(this._$Ej??=new Map).has(t)&&(this._$Ej.set(t,i??n??this[t]),s!==!0||i!==void 0)||(this._$AL.has(t)||(this.hasUpdated||r||(n=void 0),this._$AL.set(t,n)),o===!0&&this._$Em!==t&&(this._$Eq??=new Set).add(t))}async _$EP(){this.isUpdatePending=!0;try{await this._$ES}catch(n){Promise.reject(n)}let t=this.scheduleUpdate();return t!=null&&await t,!this.isUpdatePending}scheduleUpdate(){return this.performUpdate()}performUpdate(){if(!this.isUpdatePending)return;if(!this.hasUpdated){if(this.renderRoot??=this.createRenderRoot(),this._$Ep){for(let[o,s]of this._$Ep)this[o]=s;this._$Ep=void 0}let r=this.constructor.elementProperties;if(r.size>0)for(let[o,s]of r){let{wrapped:i}=s,u=this[o];i!==!0||this._$AL.has(o)||u===void 0||this.C(o,void 0,s,u)}}let t=!1,n=this._$AL;try{t=this.shouldUpdate(n),t?(this.willUpdate(n),this._$EO?.forEach(r=>r.hostUpdate?.()),this.update(n)):this._$EM()}catch(r){throw t=!1,this._$EM(),r}t&&this._$AE(n)}willUpdate(t){}_$AE(t){this._$EO?.forEach(n=>n.hostUpdated?.()),this.hasUpdated||(this.hasUpdated=!0,this.firstUpdated(t)),this.updated(t)}_$EM(){this._$AL=new Map,this.isUpdatePending=!1}get updateComplete(){return this.getUpdateComplete()}getUpdateComplete(){return this._$ES}shouldUpdate(t){return!0}update(t){this._$Eq&&=this._$Eq.forEach(n=>this._$ET(n,this[n])),this._$EM()}updated(t){}firstUpdated(t){}};y.elementStyles=[],y.shadowRootOptions={mode:"open"},y[M("elementProperties")]=new Map,y[M("finalized")]=new Map,Yt?.({ReactiveElement:y}),(G.reactiveElementVersions??=[]).push("2.1.2");var ce=globalThis,Me=e=>e,q=ce.trustedTypes,Ne=q?q.createPolicy("lit-html",{createHTML:e=>e}):void 0,pe="$lit$",w=`lit$${Math.random().toFixed(9).slice(2)}$`,he="?"+w,Qt=`<${he}>`,R=document,I=()=>R.createComment(""),H=e=>e===null||typeof e!="object"&&typeof e!="function",fe=Array.isArray,Be=e=>fe(e)||typeof e?.[Symbol.iterator]=="function",de=`[ 	
\f\r]`,N=/<(?:(!--|\/[^a-zA-Z])|(\/?[a-zA-Z][^>\s]*)|(\/?$))/g,Ie=/-->/g,He=/>/g,_=RegExp(`>|${de}(?:([^\\s"'>=/]+)(${de}*=${de}*(?:[^ 	
\f\r"'\`<>=]|("|')|))|$)`,"g"),Fe=/'/g,Ue=/"/g,Ke=/^(?:script|style|textarea|title)$/i,ge=e=>(t,...n)=>({_$litType$:e,strings:t,values:n}),d=ge(1),Bn=ge(2),Kn=ge(3),x=Symbol.for("lit-noChange"),a=Symbol.for("lit-nothing"),De=new WeakMap,E=R.createTreeWalker(R,129);function Ve(e,t){if(!fe(e)||!e.hasOwnProperty("raw"))throw Error("invalid template strings array");return Ne!==void 0?Ne.createHTML(t):t}var ze=(e,t)=>{let n=e.length-1,r=[],o,s=t===2?"<svg>":t===3?"<math>":"",i=N;for(let u=0;u<n;u++){let l=e[u],p,h,c=-1,g=0;for(;g<l.length&&(i.lastIndex=g,h=i.exec(l),h!==null);)g=i.lastIndex,i===N?h[1]==="!--"?i=Ie:h[1]!==void 0?i=He:h[2]!==void 0?(Ke.test(h[2])&&(o=RegExp("</"+h[2],"g")),i=_):h[3]!==void 0&&(i=_):i===_?h[0]===">"?(i=o??N,c=-1):h[1]===void 0?c=-2:(c=i.lastIndex-h[2].length,p=h[1],i=h[3]===void 0?_:h[3]==='"'?Ue:Fe):i===Ue||i===Fe?i=_:i===Ie||i===He?i=N:(i=_,o=void 0);let f=i===_&&e[u+1].startsWith("/>")?" ":"";s+=i===N?l+Qt:c>=0?(r.push(p),l.slice(0,c)+pe+l.slice(c)+w+f):l+w+(c===-2?u:f)}return[Ve(e,s+(e[n]||"<?>")+(t===2?"</svg>":t===3?"</math>":"")),r]},F=class e{constructor({strings:t,_$litType$:n},r){let o;this.parts=[];let s=0,i=0,u=t.length-1,l=this.parts,[p,h]=ze(t,n);if(this.el=e.createElement(p,r),E.currentNode=this.el.content,n===2||n===3){let c=this.el.content.firstChild;c.replaceWith(...c.childNodes)}for(;(o=E.nextNode())!==null&&l.length<u;){if(o.nodeType===1){if(o.hasAttributes())for(let c of o.getAttributeNames())if(c.endsWith(pe)){let g=h[i++],f=o.getAttribute(c).split(w),V=/([.?@])?(.*)/.exec(g);l.push({type:1,index:s,name:V[2],strings:f,ctor:V[1]==="."?Q:V[1]==="?"?J:V[1]==="@"?X:P}),o.removeAttribute(c)}else c.startsWith(w)&&(l.push({type:6,index:s}),o.removeAttribute(c));if(Ke.test(o.tagName)){let c=o.textContent.split(w),g=c.length-1;if(g>0){o.textContent=q?q.emptyScript:"";for(let f=0;f<g;f++)o.append(c[f],I()),E.nextNode(),l.push({type:2,index:++s});o.append(c[g],I())}}}else if(o.nodeType===8)if(o.data===he)l.push({type:2,index:s});else{let c=-1;for(;(c=o.data.indexOf(w,c+1))!==-1;)l.push({type:7,index:s}),c+=w.length-1}s++}}static createElement(t,n){let r=R.createElement("template");return r.innerHTML=t,r}};function S(e,t,n=e,r){if(t===x)return t;let o=r!==void 0?n._$Co?.[r]:n._$Cl,s=H(t)?void 0:t._$litDirective$;return o?.constructor!==s&&(o?._$AO?.(!1),s===void 0?o=void 0:(o=new s(e),o._$AT(e,n,r)),r!==void 0?(n._$Co??=[])[r]=o:n._$Cl=o),o!==void 0&&(t=S(e,o._$AS(e,t.values),o,r)),t}var Y=class{constructor(t,n){this._$AV=[],this._$AN=void 0,this._$AD=t,this._$AM=n}get parentNode(){return this._$AM.parentNode}get _$AU(){return this._$AM._$AU}u(t){let{el:{content:n},parts:r}=this._$AD,o=(t?.creationScope??R).importNode(n,!0);E.currentNode=o;let s=E.nextNode(),i=0,u=0,l=r[0];for(;l!==void 0;){if(i===l.index){let p;l.type===2?p=new L(s,s.nextSibling,this,t):l.type===1?p=new l.ctor(s,l.name,l.strings,this,t):l.type===6&&(p=new Z(s,this,t)),this._$AV.push(p),l=r[++u]}i!==l?.index&&(s=E.nextNode(),i++)}return E.currentNode=R,o}p(t){let n=0;for(let r of this._$AV)r!==void 0&&(r.strings!==void 0?(r._$AI(t,r,n),n+=r.strings.length-2):r._$AI(t[n])),n++}},L=class e{get _$AU(){return this._$AM?._$AU??this._$Cv}constructor(t,n,r,o){this.type=2,this._$AH=a,this._$AN=void 0,this._$AA=t,this._$AB=n,this._$AM=r,this.options=o,this._$Cv=o?.isConnected??!0}get parentNode(){let t=this._$AA.parentNode,n=this._$AM;return n!==void 0&&t?.nodeType===11&&(t=n.parentNode),t}get startNode(){return this._$AA}get endNode(){return this._$AB}_$AI(t,n=this){t=S(this,t,n),H(t)?t===a||t==null||t===""?(this._$AH!==a&&this._$AR(),this._$AH=a):t!==this._$AH&&t!==x&&this._(t):t._$litType$!==void 0?this.$(t):t.nodeType!==void 0?this.T(t):Be(t)?this.k(t):this._(t)}O(t){return this._$AA.parentNode.insertBefore(t,this._$AB)}T(t){this._$AH!==t&&(this._$AR(),this._$AH=this.O(t))}_(t){this._$AH!==a&&H(this._$AH)?this._$AA.nextSibling.data=t:this.T(R.createTextNode(t)),this._$AH=t}$(t){let{values:n,_$litType$:r}=t,o=typeof r=="number"?this._$AC(t):(r.el===void 0&&(r.el=F.createElement(Ve(r.h,r.h[0]),this.options)),r);if(this._$AH?._$AD===o)this._$AH.p(n);else{let s=new Y(o,this),i=s.u(this.options);s.p(n),this.T(i),this._$AH=s}}_$AC(t){let n=De.get(t.strings);return n===void 0&&De.set(t.strings,n=new F(t)),n}k(t){fe(this._$AH)||(this._$AH=[],this._$AR());let n=this._$AH,r,o=0;for(let s of t)o===n.length?n.push(r=new e(this.O(I()),this.O(I()),this,this.options)):r=n[o],r._$AI(s),o++;o<n.length&&(this._$AR(r&&r._$AB.nextSibling,o),n.length=o)}_$AR(t=this._$AA.nextSibling,n){for(this._$AP?.(!1,!0,n);t!==this._$AB;){let r=Me(t).nextSibling;Me(t).remove(),t=r}}setConnected(t){this._$AM===void 0&&(this._$Cv=t,this._$AP?.(t))}},P=class{get tagName(){return this.element.tagName}get _$AU(){return this._$AM._$AU}constructor(t,n,r,o,s){this.type=1,this._$AH=a,this._$AN=void 0,this.element=t,this.name=n,this._$AM=o,this.options=s,r.length>2||r[0]!==""||r[1]!==""?(this._$AH=Array(r.length-1).fill(new String),this.strings=r):this._$AH=a}_$AI(t,n=this,r,o){let s=this.strings,i=!1;if(s===void 0)t=S(this,t,n,0),i=!H(t)||t!==this._$AH&&t!==x,i&&(this._$AH=t);else{let u=t,l,p;for(t=s[0],l=0;l<s.length-1;l++)p=S(this,u[r+l],n,l),p===x&&(p=this._$AH[l]),i||=!H(p)||p!==this._$AH[l],p===a?t=a:t!==a&&(t+=(p??"")+s[l+1]),this._$AH[l]=p}i&&!o&&this.j(t)}j(t){t===a?this.element.removeAttribute(this.name):this.element.setAttribute(this.name,t??"")}},Q=class extends P{constructor(){super(...arguments),this.type=3}j(t){this.element[this.name]=t===a?void 0:t}},J=class extends P{constructor(){super(...arguments),this.type=4}j(t){this.element.toggleAttribute(this.name,!!t&&t!==a)}},X=class extends P{constructor(t,n,r,o,s){super(t,n,r,o,s),this.type=5}_$AI(t,n=this){if((t=S(this,t,n,0)??a)===x)return;let r=this._$AH,o=t===a&&r!==a||t.capture!==r.capture||t.once!==r.once||t.passive!==r.passive,s=t!==a&&(r===a||o);o&&this.element.removeEventListener(this.name,this,r),s&&this.element.addEventListener(this.name,this,t),this._$AH=t}handleEvent(t){typeof this._$AH=="function"?this._$AH.call(this.options?.host??this.element,t):this._$AH.handleEvent(t)}},Z=class{constructor(t,n,r){this.element=t,this.type=6,this._$AN=void 0,this._$AM=n,this.options=r}get _$AU(){return this._$AM._$AU}_$AI(t){S(this,t)}},We={M:pe,P:w,A:he,C:1,L:ze,R:Y,D:Be,V:S,I:L,H:P,N:J,U:X,B:Q,F:Z},Jt=ce.litHtmlPolyfillSupport;Jt?.(F,L),(ce.litHtmlVersions??=[]).push("3.3.3");var Ge=(e,t,n)=>{let r=n?.renderBefore??t,o=r._$litPart$;if(o===void 0){let s=n?.renderBefore??null;r._$litPart$=o=new L(t.insertBefore(I(),s),s,void 0,n??{})}return o._$AI(e),o};var me=globalThis,b=class extends y{constructor(){super(...arguments),this.renderOptions={host:this},this._$Do=void 0}createRenderRoot(){let t=super.createRenderRoot();return this.renderOptions.renderBefore??=t.firstChild,t}update(t){let n=this.render();this.hasUpdated||(this.renderOptions.isConnected=this.isConnected),super.update(t),this._$Do=Ge(n,this.renderRoot,this.renderOptions)}connectedCallback(){super.connectedCallback(),this._$Do?.setConnected(!0)}disconnectedCallback(){super.disconnectedCallback(),this._$Do?.setConnected(!1)}render(){return x}};b._$litElement$=!0,b.finalized=!0,me.litElementHydrateSupport?.({LitElement:b});var Xt=me.litElementPolyfillSupport;Xt?.({LitElement:b});(me.litElementVersions??=[]).push("4.2.2");import{api as Ft,gateway as jn,installed as Ln,navigate as Ut,times as Tn}from"/m/ui/client.js";var j={ATTRIBUTE:1,CHILD:2,PROPERTY:3,BOOLEAN_ATTRIBUTE:4,EVENT:5,ELEMENT:6},qe=e=>(...t)=>({_$litDirective$:e,values:t}),ee=class{constructor(t){}get _$AU(){return this._$AM._$AU}_$AT(t,n,r){this._$Ct=t,this._$AM=n,this._$Ci=r}_$AS(t,n){return this.update(t,n)}update(t,n){return this.render(...n)}};var{I:or}=We;var Ye=e=>e.strings===void 0;var Zt={},Qe=(e,t=Zt)=>e._$AH=t;var $=qe(class extends ee{constructor(e){if(super(e),e.type!==j.PROPERTY&&e.type!==j.ATTRIBUTE&&e.type!==j.BOOLEAN_ATTRIBUTE)throw Error("The `live` directive is not allowed on child or event bindings");if(!Ye(e))throw Error("`live` bindings can only contain a single expression")}render(e){return e}update(e,[t]){if(t===x||t===a)return t;let n=e.element,r=e.name;if(e.type===j.PROPERTY){if(t===n[r])return x}else if(e.type===j.BOOLEAN_ATTRIBUTE){if(!!t===n.hasAttribute(r))return x}else if(e.type===j.ATTRIBUTE&&n.getAttribute(r)===t+"")return x;return Qe(e),t}});import{api as se,installed as jt,readLater as wn}from"/m/ui/client.js";var en=new Set(["up","gone","unknown"]),xe=e=>typeof e=="object"&&e!==null&&!Array.isArray(e),ne=e=>typeof e=="string",te=e=>e===null||ne(e);function Je(e){if(!Array.isArray(e))return null;let t=[];for(let n of e){if(!xe(n)||!ne(n.name)||!ne(n.path))return null;t.push({name:n.name,path:n.path})}return t}function Xe(e){if(!xe(e)||!Array.isArray(e.roots)||!te(e.note)||!te(e.path)||!te(e.root)||!te(e.problem)||typeof e.more!="number")return null;let t=[];for(let o of e.roots){if(!xe(o)||!ne(o.path)||!en.has(o.state))return null;t.push({path:o.path,state:o.state})}let n=Je(e.crumbs),r=Je(e.folders);return n===null||r===null?null:{roots:t,note:e.note,path:e.path,root:e.root,crumbs:n,folders:r,more:e.more,problem:e.problem}}function Ze(e){return e===null?"api/browse":`api/browse?path=${encodeURIComponent(e)}`}var tn={up:"",gone:"isn't there",unknown:"can't be read"};function nn(e,t){return t>0?`${t} more ${t===1?"folder isn't":"folders aren't"} shown. Type the path to reach one.`:e===0?"No folders here.":""}function et(e){return{roots:e.roots.length>1||e.roots.some(n=>n.state!=="up")?e.roots.map(n=>({path:n.path,words:tn[n.state],current:n.path===e.root})):[],crumbs:e.crumbs,folders:e.folders,listLine:e.problem===null&&e.path!==null?nn(e.folders.length,e.more):"",problem:e.problem,note:e.note,pick:e.problem===null?e.path:null}}var D="moxi-projects-changed";var rn=new Set(["git","dir","refuse"]),v=e=>typeof e=="object"&&e!==null&&!Array.isArray(e),m=e=>typeof e=="string",be=e=>e===null||m(e);var U=e=>Array.isArray(e)&&e.every(m),tt=(e,t)=>Array.isArray(e)&&e.every(t);function nt(e){return v(e)&&m(e.key)&&m(e.root)&&m(e.kind)&&be(e.lead)&&U(e.associated)&&U(e.agents)&&be(e.notes_root)&&m(e.created)}function on(e){return v(e)&&m(e.name)&&m(e.doc)&&m(e.module)&&m(e.mint)&&rn.has(e.mint)}function sn(e){return v(e)&&m(e.module)&&m(e.reason)}var rt=e=>({key:e.key,root:e.root,kind:e.kind,lead:e.lead,associated:[...e.associated],agents:[...e.agents],notes_root:e.notes_root,created:e.created});var ln=e=>e===null||typeof e=="boolean";function ot(e){if(!v(e)||!Array.isArray(e.projects)||!be(e.home)||typeof e.notes_installed!="boolean")return null;let t=[];for(let n of e.projects){if(!v(n)||!nt(n)||!ln(n.exists))return null;t.push({...rt(n),exists:n.exists})}return{projects:t,home:e.home,notes_installed:e.notes_installed}}function st(e){return!v(e)||!tt(e.found,on)||!tt(e.broken,sn)?null:{found:e.found.map(({name:t,doc:n,module:r,mint:o})=>({name:t,doc:n,module:r,mint:o})),broken:e.broken.map(({module:t,reason:n})=>({module:t,reason:n}))}}function an(e){return!v(e)||!nt(e.project)||!U(e.notes)?null:{project:rt(e.project),notes:[...e.notes]}}function it(e){let t=an(e);return t===null||!v(e)||!U(e.warnings)||!U(e.asked)?null:{...t,warnings:[...e.warnings],asked:[...e.asked]}}function B(e){if(!v(e))return null;for(let t of["refused","conflict","error"]){let n=e[t];if(m(n)&&n!=="")return n}return null}function un(e){return e===0?"no answer from the shell":e===200?"projects' page server sent an answer that can't be read":`projects' page server answered ${e}`}var dn=e=>new Promise(t=>setTimeout(t,e)),T=class{constructor(t,n,r,{wait:o=dn}={}){this.value=null;this.failure=null;this.gone=!1;this.loading=!0;this.reading=!1;this.#t=null;this.#r=!1;this.#n=!1;this.#e=t,this.#i=n,this.#o=r,this.#s=o}#e;#i;#o;#s;#t;#r;#n;close(){this.#n=!0}refresh(){return this.#t?(this.#r=!0,this.#t):(this.reading=!0,this.#t=(async()=>{try{do this.#r=!1,await this.#l();while(this.#r&&!this.#n)}finally{this.#t=null,this.reading=!1,this.#n||this.#o()}})(),this.#t)}async#l(){let t=await this.#e();for(let r=0;t.status===503&&r<3&&!this.#n;r+=1){if(await this.#s(1e3),this.#n)return;t=await this.#e()}if(this.#n)return;this.loading=!1;let n=t.status===200?this.#i(t.data):null;n!==null?(this.value=n,this.failure=null,this.gone=!1):t.status===404?(this.gone=!0,this.failure=null):this.failure={status:t.status,why:un(t.status),said:B(t.data)}}};var ye="project";function dt(e){return e.said??e.why}function we(e,t){return e.named===!0?{...e,root:t}:t.trim()===""?{...e,root:t,key:""}:{...e,root:t}}function ct(e,t){return e.named===!0?e:{...e,key:t.key??""}}function pt(e,t){return{...e,key:t,named:!0}}function ht(e,t){return t!==null&&t.taken===!0&&t.key!==null&&e.key.trim().toLowerCase()===t.key.toLowerCase()?"That name is taken.":e.named!==!0&&e.key!==""?"Taken from the folder. Change it if you like.":""}function ft(e,t){let n=re(e,t);return n===null||n.module==="projects"?null:"Leave it empty when the kind's module gives one."}function gt(e,t){let n=(e?.found??[]).map(r=>r.name);return t&&n.includes(t)?t:n.includes(ye)?ye:n[0]??null}function re(e,t){return e?.found.find(n=>n.name===t)??null}function ve(e,t){let n=re(e,t);return n!==null&&n.mint!=="refuse"}function mt(e,t){let n=re(e,t)?.mint;return n==="git"?"Makes the directory, with any missing parents, and runs git init in it.":n==="dir"?"Makes the directory, with any missing parents; no git.":null}function xt(e){return e.module==="projects"?e.name:`${e.name} (${e.module})`}function bt(e){return(e?.broken??[]).map(({module:t,reason:n})=>`${t}: ${n}`)}function yt(e,{kinds:t,notes:n}){let r={key:e.key.trim()};return e.root!==""&&(r.root=e.root),e.kind!==""&&(r.kind=e.kind),e.lead.trim()!==""&&(r.lead=e.lead.trim()),n&&e.notesRoot!==""&&(r.notes_root=e.notesRoot),e.create&&ve(t,e.kind)&&(r.create=!0),r}var lt="No answer came back, so projects may have acted; the list has been read again.",pn="The directory may exist now. Adding again refuses if the first add finished, and makes the project in an empty directory left behind if it did not.",at="projects' page server didn't get the request; nothing was done.";function ut(e){if(typeof e!="object"||e===null)return null;let t=e.error;return typeof t=="string"?t:null}function wt(e,t,n){if(e===200){let r=n(t);return r!==null?{outcome:"done",value:r}:{outcome:"unknown",text:lt}}if(e>=400&&e<500)return{outcome:"refused",code:e,text:B(t)??`projects' page server refused it (${e})`};if(e===503)return ut(t)==="stopping"?{outcome:"refused",code:e,text:at}:{outcome:"refused",code:e,text:"projects' page server was too busy to take it; try again"};if(e===502){let r=ut(t);if(r==="start"||r==="unreachable")return{outcome:"refused",code:e,text:at}}return{outcome:"unknown",text:lt}}function vt(e){return`Warning: ${e}`}function kt(e){return`Not asked: ${e}`}function $t(e,t){if(e.outcome==="done"){let{project:n,notes:r,warnings:o,asked:s}=e.value,i={tone:"ok",lines:[`Added ${n.key} at ${n.root}.`,...r,...s.map(kt)]};return o.length?{...i,warnings:o.map(vt)}:i}return e.outcome==="refused"?{tone:"error",lines:[e.text]}:{tone:"warn",lines:t?[e.text,pn]:[e.text]}}function ke(e){return{key:"",root:"",named:!1,kind:e,lead:"",notesRoot:"",create:!1}}function $e(e){return e.piece==="list"?"":e.piece==="add"?"add":`${e.piece}/${encodeURIComponent(e.key)}`}function At(e){return`/m/projects/${$e(e)}`}function Et(e,t){let n=e.toLowerCase().localeCompare(t.toLowerCase(),"en");return n!==0?n:e<t?-1:e>t?1:0}var Ee=250,bn=e=>typeof e=="object"&&e!==null&&!Array.isArray(e),Ae=e=>e===null||typeof e=="string",_e=e=>e===null||typeof e=="boolean",yn=new Set(["root","inside","worktree",null]);function Rt(e){return!bn(e)||!Ae(e.path)||!_e(e.exists)||!_e(e.has_git)||!Ae(e.project)||!yn.has(e.how)||!Ae(e.key)||!_e(e.taken)?null:{path:e.path,exists:e.exists,has_git:e.has_git,project:e.project,how:e.how,key:e.key,taken:e.taken}}function St(e){return`api/folder?path=${encodeURIComponent(e)}`}function Pt(e,t){return e!==null&&e.typed===t?e.answer:null}var oe=A`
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
`;var Lt="moxi-projects-add",vn="moxi-projects-added",kn="moxi-projects-add-cancel",$n=[oe,A`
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
`],Re=class extends b{constructor(){super(...arguments);this.cancelable=!1;this.form=ke("");this.moreOpen=!1;this.sending=!1;this.said=null;this.browseOpen=!1;this.browse=null;this.browseSaid=null;this.#e=0;this.#i=null;this.#o=null;this.#s=null;this.#t=null;this.#r=()=>{};this.#n=0;this.#l=()=>{document.visibilityState==="visible"&&this.#o?.refresh()};this.#h=()=>{if(this.browseOpen){this.#d();return}this.browseOpen=!0,this.browse=null,this.browseSaid=null,this.#u(null)};this.#a=n=>{n.key==="Escape"&&(n.preventDefault(),n.stopPropagation(),this.#d())};this.#b=n=>{let r=n.target.value;this.form=we(this.form,r),this.#c(r,Ee)};this.#y=n=>{this.form=pt(this.form,n.target.value)};this.#w=()=>{this.dispatchEvent(new Event(kn,{bubbles:!0,composed:!0}))};this.#v=async n=>{if(n.preventDefault(),this.sending)return;let r=this.#o?.value??null,o=yt(this.form,{kinds:r,notes:jt("notes")}),s=o.create===!0;this.sending=!0,this.said=null;try{let i=await se("projects","api/add",o),u=wt(i.status,i.data,it);this.said=$t(u,s),u.outcome==="done"&&(this.#r(),this.#t=null,this.#s=null,this.form=ke(this.form.kind),this.moreOpen=!1,this.dispatchEvent(new CustomEvent(vn,{bubbles:!0,composed:!0,detail:{project:u.value.project,hasNotices:u.value.warnings.length>0||u.value.asked.length>0}}))),u.outcome!=="refused"&&document.dispatchEvent(new Event(D))}finally{this.sending=!1}}}static{this.styles=$n}static{this.properties={cancelable:{type:Boolean},form:{state:!0},moreOpen:{state:!0},sending:{state:!0},said:{state:!0},browseOpen:{state:!0},browse:{state:!0},browseSaid:{state:!0}}}#e;#i;#o;#s;#t;#r;#n;#l;connectedCallback(){super.connectedCallback(),this.#n+=1,this.#i=this.getAttribute("kind")||null;let n=new T(()=>se("projects","api/kinds"),st,()=>{(this.form.kind===""||!n.value?.found.some(r=>r.name===this.form.kind))&&(this.form={...this.form,kind:gt(n.value,this.#i)??""}),this.requestUpdate()});this.#o=n,n.refresh(),document.addEventListener("visibilitychange",this.#l)}disconnectedCallback(){super.disconnectedCallback(),this.#n+=1,this.#e+=1,this.#r(),this.#o?.close(),this.#o=null,document.removeEventListener("visibilitychange",this.#l)}focus(){this.renderRoot.querySelector('input[name="root"]')?.focus()}#c(n,r=Ee){if(this.#r(),n.trim()===""){this.#t=null,this.#s=null;return}this.#t=n,this.#r=wn(()=>this.#p(n),r)}async#p(n){let r=this.#n,o;try{o=await se("projects",St(n))}catch{o={status:0,data:null}}if(r!==this.#n||this.form.root!==n)return;this.#t=null;let s=o.status===200?Rt(o.data):null;s!==null&&(this.#s={typed:n,answer:s},this.form=ct(this.form,s)),this.requestUpdate()}render(){let n=this.#o;if(n===null||n.gone)return a;let r=n.value,o=this.form,s=ve(r,o.kind),i=jt("notes"),u=bt(r),l=n.loading?"loading":r===null?"failed":"up",p=Pt(this.#s,o.root),h=ht(o,p),c=ft(r,o.kind),g=o.named!==!0&&this.#t!==null;return d`<form data-state=${l} @submit=${this.#v} aria-busy=${this.sending?"true":"false"}>
      <h2>Add a project</h2>
      ${l==="loading"?d`<div class="placeholder"></div>`:a}
      ${n.failure!==null?d`<p class="problem" data-line="failed">${dt(n.failure)}</p>`:a}
      ${u.map(f=>d`<p class="broken" data-line="broken">${f}</p>`)}
      <div class="fd">
        <label class="lb" for="add-root">Its folder</label>
        ${s?d`<div class="two" role="radiogroup" aria-label="Folder choice" data-part="create">
          <label class=${o.create?"rad":"rad on"}>
            <input type="radio" name="mode" value="existing" .checked=${$(!o.create)}
              @change=${()=>this.#m(!1)}>
            <b>One I already have</b>
            <span class="sub">Type its path.</span>
          </label>
          <label class=${o.create?"rad on":"rad"}>
            <input type="radio" name="mode" value="new" .checked=${$(o.create)}
              @change=${()=>this.#m(!0)}>
            <b>A new folder</b>
            <span class="sub">${mt(r,o.kind)}</span>
          </label>
        </div>`:a}
        <div class="pick">
          <input id="add-root" type="text" name="root" autocomplete="off" spellcheck="false"
            .value=${$(o.root)} @input=${this.#b}>
          <button type="button" data-action="browse" aria-expanded=${this.browseOpen?"true":"false"}
            aria-controls="add-browse" @click=${this.#h}>Browse</button>
        </div>
        ${this.browseOpen?this.#x():a}
        ${c!==null?d`<p class="dim" data-line="folder-hint">${c}</p>`:a}
      </div>
      <div class="fd">
        <label class="lb" for="add-key">Name</label>
        <input id="add-key" type="text" name="key" required autocomplete="off" spellcheck="false"
          .value=${$(o.key)} @input=${this.#y}>
        ${h!==""?d`<p class="dim" data-line="name">${h}</p>`:a}
      </div>
      <button type="button" class="fold" data-action="more" aria-expanded=${this.moreOpen?"true":"false"}
        @click=${()=>{this.moreOpen=!this.moreOpen}}>
        <moxi-ui-icon name="chevron" class=${this.moreOpen?"chev open":"chev"}></moxi-ui-icon>
        <span class="ft">
          <b>More settings</b>
          <span class="dim">${i?"All optional: kind of project, lead agent, notes folder":"All optional: kind of project, lead agent"}</span>
        </span>
      </button>
      ${this.moreOpen?d`<div class="more" data-part="more">
        <label class="fld"><span>Kind</span>
          <select name="kind" .value=${$(o.kind)} @change=${this.#f("kind")} ?disabled=${r===null}>
            ${(r?.found??[]).map(f=>d`<option value=${f.name} title=${f.doc}
              ?selected=${f.name===o.kind}>${xt(f)}</option>`)}
          </select></label>
        <label class="fld"><span>Lead agent (optional)</span>
          <input type="text" name="lead" autocomplete="off" spellcheck="false"
            .value=${$(o.lead)} @input=${this.#f("lead")}></label>
        ${i?d`<label class="fld"><span>Notes folder (optional)</span>
          <input type="text" name="notes_root" autocomplete="off" spellcheck="false"
            .value=${$(o.notesRoot)} @input=${this.#f("notesRoot")}></label>`:a}
      </div>`:a}
      <div class="bar">
        ${this.cancelable?d`<button type="button" data-action="cancel" ?disabled=${this.sending}
          @click=${this.#w}>Cancel</button>`:a}
        <button type="submit" class="go" ?disabled=${this.sending||r===null||g}>Add project</button>
      </div>
      ${this.said?d`<div class="said ${this.said.tone}" data-line="said" data-tone=${this.said.tone}
        role="status">${this.said.lines.map(f=>d`<p>${f}</p>`)}</div>`:a}
      ${this.said?.warnings?.length?d`<div class="said warn" data-line="warning" role="status">
        ${this.said.warnings.map(f=>d`<p>${f}</p>`)}</div>`:a}
    </form>`}#x(){let n=this.browse===null?null:et(this.browse),r=n?.crumbs??[],o=r.length-1;return d`<div class="browse" id="add-browse" role="group" aria-label="Browse folders" data-part="browse"
      data-state=${n===null?this.browseSaid===null?"loading":"failed":"up"}
      @keydown=${this.#a}>
      ${n===null&&this.browseSaid===null?d`<p class="dim" data-line="reading">Reading…</p>`:a}
      ${n!==null&&n.roots.length?d`<div class="roots" data-part="roots" role="group" aria-label="Folders Browse lists">
        ${n.roots.map(s=>d`<button type="button" data-root=${s.path}
          aria-pressed=${s.current?"true":"false"} @click=${()=>this.#u(s.path)}>${s.path}${s.words!==""?d` <span class="dim">${s.words}</span>`:a}</button>`)}
      </div>`:a}
      ${r.length?d`<nav class="crumbs" aria-label="Folder path" data-part="crumbs">
        ${r.map((s,i)=>i===o?d`<span aria-current="location">${s.name}</span>`:d`<button type="button" data-path=${s.path} @click=${()=>this.#u(s.path)}>${s.name}</button>
            <span class="sep" aria-hidden="true">›</span>`)}
      </nav>`:a}
      ${n!==null&&n.folders.length?d`<ul aria-label="Folders" data-part="folders">
        ${n.folders.map(s=>d`<li><button type="button" data-folder=${s.path}
          @click=${()=>this.#u(s.path)}>${s.name}</button></li>`)}
      </ul>`:a}
      ${n!==null&&n.listLine!==""?d`<p class="dim" data-line="list">${n.listLine}</p>`:a}
      ${n?.problem?d`<p class="problem" data-line="problem" role="status">${n.problem}</p>`:a}
      ${this.browseSaid!==null?d`<p class="problem" data-line="refused" role="status">${this.browseSaid}</p>`:a}
      ${n?.note?d`<p class="dim" data-line="note">${n.note}</p>`:a}
      <div class="bar">
        <button type="button" data-action="browse-close" @click=${()=>this.#d()}>Close</button>
        ${n?.pick?d`<button type="button" class="go" data-action="use"
          @click=${s=>this.#g(s,n.pick)}>Use this folder</button>`:a}
      </div>
    </div>`}#h;async#u(n){let r=++this.#e,o;try{o=await se("projects",Ze(n))}catch{o={status:0,data:null}}if(r!==this.#e||!this.browseOpen)return;let s=o.status===200?Xe(o.data):null;s!==null?(this.browse=s,this.browseSaid=null):this.browseSaid=o.status>=400&&o.status<500?B(o.data)??`projects' page server refused it (${o.status})`:"Browse couldn't read the folders right now.",await this.updateComplete;let i=this.renderRoot.querySelector('[data-part="browse"]');(i?.querySelector('[data-part="folders"] button')??i?.querySelector('[data-action="use"]')??i?.querySelector("button"))?.focus()}#d(){this.#e+=1,this.browseOpen=!1,this.updateComplete.then(()=>{this.renderRoot.querySelector('[data-action="browse"]')?.focus()})}#g(n,r){n.preventDefault(),this.form={...we(this.form,r),create:!1},this.#c(r,0),this.#d()}#a;#b;#y;#f(n){return r=>{let o=r.target.value;this.form={...this.form,[n]:o}}}#m(n){this.form={...this.form,create:n}}#w;#v};customElements.get(Lt)||customElements.define(Lt,Re);var An=220,Tt=10,_n=4,En=6,Ct="api/running",Ot="api/launches?limit=200",C=e=>typeof e=="object"&&e!==null&&!Array.isArray(e);function ie(e){if(!Number.isFinite(e)||e<=0)return _n;let t=Math.floor((e+Tt)/(An+Tt));return Math.max(1,Math.min(En,t))}function k(e){if(typeof e!="string"||e.trim()==="")return null;let t=Date.parse(e);return Number.isFinite(t)?t/1e3:null}function K(e,t){let n=k(e),r=k(t);return n!==null&&r!==null?r>n?t:e:n!==null?e:r!==null?t:null}function Mt(e){if(!C(e)||e.state!=="up"||!Array.isArray(e.sessions))return null;let t=new Map;for(let n of e.sessions){if(!C(n)||!C(n.where))continue;let r=n.where.project_key;if(typeof r!="string"||r.trim()==="")continue;let o=r.toLowerCase(),s=C(n.activity)&&typeof n.activity.at=="string"?n.activity.at:null,i=typeof n.started_at=="string"?n.started_at:null,u=K(s,i),l=t.get(o);l===void 0?t.set(o,{running:1,lastUsed:u}):t.set(o,{running:l.running+1,lastUsed:K(l.lastUsed,u)})}return t}function Nt(e){if(!C(e)||e.state!=="up"||!Array.isArray(e.launches))return null;let t=new Map;for(let n of e.launches){if(!C(n)||n.state==="failed")continue;let r=n.project_key,o=n.created_at;if(typeof r!="string"||r.trim()===""||typeof o!="string"||k(o)===null)continue;let s=r.toLowerCase(),i=K(t.get(s),o);i!==null&&t.set(s,i)}return t}function It(e,t,n){return t===null&&n===null?[...e]:e.map(r=>{let o=r.key.toLowerCase(),s=t?.get(o),i=n?.get(o)??null,u=K(K(s?.lastUsed,i),r.lastUsed),l=s?.running??r.running;return{...r,...u!==null?{lastUsed:u}:{},...l!==void 0?{running:l}:{}}})}function Rn(e){let t=[k(e.lastUsed),k(e.updated),k(e.created)].filter(n=>n!==null);return t.length>0?Math.max(...t):null}function Sn(e){return`All ${e} ${e===1?"project":"projects"}`}function Pn(e,{now:t,times:n}){let r=e.map(o=>{let s=typeof o.running=="number"&&o.running>0?Math.floor(o.running):0,i=k(o.lastUsed),u=k(o.updated),l=k(o.created),p=u!==null&&l!==null?Math.max(u,l):u??l,h=Rn(o),c="";s>0?c=`${s} running`:i!==null&&(p===null||i>=p)?c=`last used ${n.date(i,{now:t})}`:p!==null&&(c=u!==null&&(l===null||u>l&&n.day(u)!==n.day(l))?`changed ${n.date(u,{now:t})}`:`added ${n.date(l,{now:t})}`);let g={piece:"open",key:o.key};return{key:o.key,route:$e(g),href:At(g),meta:c,running:s,epoch:h}});return r.sort((o,s)=>o.running!==s.running?s.running-o.running:o.epoch!==null&&s.epoch!==null&&o.epoch!==s.epoch?s.epoch-o.epoch:o.epoch===null!=(s.epoch===null)?o.epoch===null?1:-1:Et(o.key,s.key)),r}function Ht(e,t,n){let r=ie(t),o=Pn(e,n);return{total:e.length,columns:r,tiles:o.slice(0,r),allLabel:Sn(e.length)}}var Dt="moxi-projects-home-projects",Cn="moxi-home-row",On=[oe,A`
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
`];function Mn(e){return e.tabIndex<0?!1:e instanceof HTMLButtonElement||e instanceof HTMLInputElement||e instanceof HTMLSelectElement||e instanceof HTMLTextAreaElement?!e.disabled&&(e instanceof HTMLInputElement?e.type!=="hidden":!0):e instanceof HTMLAnchorElement?e.hasAttribute("href"):e.hasAttribute("tabindex")}function Nn(e){let t=[],n=new Map,r=o=>{for(let s of o.children){let i=s;if(i.hasAttribute("hidden")||i.getAttribute("aria-hidden")==="true")continue;let u=getComputedStyle(i);if(!(u.display==="none"||u.visibility==="hidden")){if(i.shadowRoot!==null&&r(i.shadowRoot),i instanceof HTMLInputElement&&i.type==="radio"&&i.name!==""){if(!i.disabled&&i.tabIndex>=0){let l=n.get(i.name);l===void 0?(n.set(i.name,[i]),t.push(i)):l.push(i)}continue}Mn(i)&&t.push(i),r(i)}}};return r(e),t.map(o=>o instanceof HTMLInputElement&&o.type==="radio"&&o.name!==""?n.get(o.name)?.find(i=>i.checked)??o:o)}function In(){let e=document.activeElement;for(;e!==null&&e.shadowRoot!==null&&e.shadowRoot.activeElement!==null;)e=e.shadowRoot.activeElement;return e}var Se=class extends b{constructor(){super(...arguments);this.dialogOpen=!1;this.widthPx=0;this.#e=null;this.#i=null;this.#o=null;this.#s=!1;this.#t=!1;this.#r=null;this.#n=null;this.#l=()=>{this.#e?.refresh(),this.#p()};this.#c=()=>{document.visibilityState==="visible"&&(this.#e?.refresh(),this.#p())};this.#u=n=>{n.button!==0||n.metaKey||n.ctrlKey||n.shiftKey||n.altKey||(n.preventDefault(),Ut("projects",""))};this.#g=n=>{this.#n=n.currentTarget,this.dialogOpen=!0,this.updateComplete.then(()=>{let r=this.renderRoot.querySelector("dialog.dlg");r!==null&&!r.open&&r.showModal(),this.renderRoot.querySelector("moxi-projects-add")?.focus()})};this.#a=()=>{let n=this.renderRoot.querySelector("dialog.dlg");n!==null&&n.open&&n.close(),this.dialogOpen=!1;let r=this.#n;this.#n=null,r!==null&&r.isConnected&&r.focus()};this.#b=n=>{n.detail?.hasNotices!==!0&&this.#a()};this.#y=n=>{n.target===n.currentTarget&&this.#a()};this.#f=n=>{n.preventDefault(),this.#a()};this.#m=n=>{if(n.key==="Escape"){n.preventDefault(),n.stopPropagation(),this.#a();return}if(n.key!=="Tab"||n.altKey||n.ctrlKey||n.metaKey)return;let r=n.currentTarget,o=Nn(r);if(o.length===0)return;let s=In(),i=s instanceof HTMLElement?o.indexOf(s):-1;n.shiftKey?i<=0&&(n.preventDefault(),o[o.length-1].focus()):(i===-1||i>=o.length-1)&&(n.preventDefault(),o[0].focus())}}static{this.styles=On}static{this.properties={dialogOpen:{state:!0},widthPx:{state:!0}}}#e;#i;#o;#s;#t;#r;#n;#l;#c;connectedCallback(){super.connectedCallback(),this.#e=new T(()=>Ft("projects","api/projects"),ot,()=>this.#x()),this.#e.refresh(),this.#p(),document.addEventListener(D,this.#l),document.addEventListener("visibilitychange",this.#c),typeof ResizeObserver<"u"&&(this.#r=new ResizeObserver(n=>{let r=n[0]?.contentRect.width??0;r>0&&ie(r)!==ie(this.widthPx)?this.widthPx=r:this.widthPx===0&&r>0&&(this.widthPx=r)}),this.#r.observe(this))}disconnectedCallback(){super.disconnectedCallback(),this.#e?.close(),this.#e=null,this.#r?.disconnect(),this.#r=null,document.removeEventListener(D,this.#l),document.removeEventListener("visibilitychange",this.#c)}async#p(){if(Ln("launcher")){if(this.#s){this.#t=!0;return}this.#s=!0;try{do{this.#t=!1;let n=s=>Ft("launcher",s).catch(()=>({status:0,data:null})),[r,o]=await Promise.all([n(Ct),jn()?Promise.resolve(null):n(Ot)]);if(!this.isConnected)return;this.#i=r.status===200?Mt(r.data):null,this.#o=o!==null&&o.status===200?Nt(o.data):null,this.requestUpdate()}while(this.#t)}finally{this.#s=!1}}}#x(){let n=this.#e;n!==null&&(n.gone?this.#h(null):n.failure!==null?this.#h({parts:[],unread:!0}):n.value!==null&&this.#h({parts:[]}),this.requestUpdate())}#h(n){this.dispatchEvent(new CustomEvent(Cn,{bubbles:!0,composed:!0,detail:n}))}#u;#d(n,r){n.button!==0||n.metaKey||n.ctrlKey||n.shiftKey||n.altKey||(n.preventDefault(),Ut("projects",r))}#g;#a;#b;#y;#f;#m;render(){let n=this.#e;if(n===null||n.gone)return a;if(n.loading&&n.value===null)return a;if(n.value===null)return d`<div class="sh"><h2>Projects</h2></div>
        <p class="dim" data-line="failed">Projects couldn't be read right now.</p>`;let r=It(n.value.projects,this.#i,this.#o),o=this.widthPx>0?this.widthPx:this.getBoundingClientRect().width,s=Ht(r,o,{now:Date.now()/1e3,times:Tn});return d`${r.length===0?this.#w():this.#v(s)}
      ${this.dialogOpen?this.#k():a}`}#w(){return d`<div class="sh"><h2>Projects</h2></div>
      <div class="empty" data-part="empty">
        <span class="ri"><moxi-ui-icon name="project"></moxi-ui-icon></span>
        <p><b>No projects yet</b><br>
          <span class="dim">Add a folder you work in, and you can start sessions in it from here.</span></p>
        <button type="button" class="bt" data-action="add" @click=${this.#g}>
          <moxi-ui-icon name="add"></moxi-ui-icon>Add project
        </button>
      </div>`}#v(n){return d`<div class="sh">
        <h2>Projects</h2>
        <a class="lk" data-action="all" href="/m/projects/" @click=${this.#u}>${n.allLabel}</a>
        <span class="sp"></span>
        <button type="button" class="bt" data-action="add" @click=${this.#g}>
          <moxi-ui-icon name="add"></moxi-ui-icon>Add project
        </button>
      </div>
      <div class="pjs" data-part="tiles" data-cols=${String(n.columns)}>
        ${n.tiles.map(r=>d`<a class="pj" data-project=${r.key} href=${r.href}
          @click=${o=>this.#d(o,r.route)}>
          <moxi-ui-icon name="project"></moxi-ui-icon>
          <span class="name">${r.key}</span>
          ${r.meta!==""?d`<span class="meta">${r.meta}</span>`:a}
        </a>`)}
      </div>`}#k(){return d`<dialog class="dlg" data-part="add-dialog" aria-label="Add a project"
      @click=${this.#y} @cancel=${this.#f} @keydown=${this.#m}>
      <div class="dlg-box">
        <moxi-projects-add bare cancelable @moxi-projects-add-cancel=${this.#a}
          @moxi-projects-added=${this.#b}></moxi-projects-add>
      </div>
    </dialog>`}};customElements.get(Dt)||customElements.define(Dt,Se);export{Se as HomeProjects};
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
