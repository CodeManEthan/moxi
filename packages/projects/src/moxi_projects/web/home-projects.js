var F=globalThis,K=F.ShadowRoot&&(F.ShadyCSS===void 0||F.ShadyCSS.nativeShadow)&&"adoptedStyleSheets"in Document.prototype&&"replace"in CSSStyleSheet.prototype,J=Symbol(),ge=new WeakMap,C=class{constructor(e,n,r){if(this._$cssResult$=!0,r!==J)throw Error("CSSResult is not constructable. Use `unsafeCSS` or `css` instead.");this.cssText=e,this.t=n}get styleSheet(){let e=this.o,n=this.t;if(K&&e===void 0){let r=n!==void 0&&n.length===1;r&&(e=ge.get(n)),e===void 0&&((this.o=e=new CSSStyleSheet).replaceSync(this.cssText),r&&ge.set(n,e))}return e}toString(){return this.cssText}},xe=t=>new C(typeof t=="string"?t:t+"",void 0,J),A=(t,...e)=>{let n=t.length===1?t[0]:e.reduce((r,i,o)=>r+(s=>{if(s._$cssResult$===!0)return s.cssText;if(typeof s=="number")return s;throw Error("Value passed to 'css' function must be a 'css' function result: "+s+". Use 'unsafeCSS' to pass non-literal values, but take care to ensure page security.")})(i)+t[o+1],t[0]);return new C(n,t,J)},be=(t,e)=>{if(K)t.adoptedStyleSheets=e.map(n=>n instanceof CSSStyleSheet?n:n.styleSheet);else for(let n of e){let r=document.createElement("style"),i=F.litNonce;i!==void 0&&r.setAttribute("nonce",i),r.textContent=n.cssText,t.appendChild(r)}},ee=K?t=>t:t=>t instanceof CSSStyleSheet?(e=>{let n="";for(let r of e.cssRules)n+=r.cssText;return xe(n)})(t):t;var{is:mt,defineProperty:gt,getOwnPropertyDescriptor:xt,getOwnPropertyNames:bt,getOwnPropertySymbols:yt,getPrototypeOf:vt}=Object,V=globalThis,ye=V.trustedTypes,$t=ye?ye.emptyScript:"",wt=V.reactiveElementPolyfillSupport,L=(t,e)=>t,te={toAttribute(t,e){switch(e){case Boolean:t=t?$t:null;break;case Object:case Array:t=t==null?t:JSON.stringify(t)}return t},fromAttribute(t,e){let n=t;switch(e){case Boolean:n=t!==null;break;case Number:n=t===null?null:Number(t);break;case Object:case Array:try{n=JSON.parse(t)}catch{n=null}}return n}},$e=(t,e)=>!mt(t,e),ve={attribute:!0,type:String,converter:te,reflect:!1,useDefault:!1,hasChanged:$e};Symbol.metadata??=Symbol("metadata"),V.litPropertyMetadata??=new WeakMap;var b=class extends HTMLElement{static addInitializer(e){this._$Ei(),(this.l??=[]).push(e)}static get observedAttributes(){return this.finalize(),this._$Eh&&[...this._$Eh.keys()]}static createProperty(e,n=ve){if(n.state&&(n.attribute=!1),this._$Ei(),this.prototype.hasOwnProperty(e)&&((n=Object.create(n)).wrapped=!0),this.elementProperties.set(e,n),!n.noAccessor){let r=Symbol(),i=this.getPropertyDescriptor(e,r,n);i!==void 0&&gt(this.prototype,e,i)}}static getPropertyDescriptor(e,n,r){let{get:i,set:o}=xt(this.prototype,e)??{get(){return this[n]},set(s){this[n]=s}};return{get:i,set(s){let c=i?.call(this);o?.call(this,s),this.requestUpdate(e,c,r)},configurable:!0,enumerable:!0}}static getPropertyOptions(e){return this.elementProperties.get(e)??ve}static _$Ei(){if(this.hasOwnProperty(L("elementProperties")))return;let e=vt(this);e.finalize(),e.l!==void 0&&(this.l=[...e.l]),this.elementProperties=new Map(e.elementProperties)}static finalize(){if(this.hasOwnProperty(L("finalized")))return;if(this.finalized=!0,this._$Ei(),this.hasOwnProperty(L("properties"))){let n=this.properties,r=[...bt(n),...yt(n)];for(let i of r)this.createProperty(i,n[i])}let e=this[Symbol.metadata];if(e!==null){let n=litPropertyMetadata.get(e);if(n!==void 0)for(let[r,i]of n)this.elementProperties.set(r,i)}this._$Eh=new Map;for(let[n,r]of this.elementProperties){let i=this._$Eu(n,r);i!==void 0&&this._$Eh.set(i,n)}this.elementStyles=this.finalizeStyles(this.styles)}static finalizeStyles(e){let n=[];if(Array.isArray(e)){let r=new Set(e.flat(1/0).reverse());for(let i of r)n.unshift(ee(i))}else e!==void 0&&n.push(ee(e));return n}static _$Eu(e,n){let r=n.attribute;return r===!1?void 0:typeof r=="string"?r:typeof e=="string"?e.toLowerCase():void 0}constructor(){super(),this._$Ep=void 0,this.isUpdatePending=!1,this.hasUpdated=!1,this._$Em=null,this._$Ev()}_$Ev(){this._$ES=new Promise(e=>this.enableUpdating=e),this._$AL=new Map,this._$E_(),this.requestUpdate(),this.constructor.l?.forEach(e=>e(this))}addController(e){(this._$EO??=new Set).add(e),this.renderRoot!==void 0&&this.isConnected&&e.hostConnected?.()}removeController(e){this._$EO?.delete(e)}_$E_(){let e=new Map,n=this.constructor.elementProperties;for(let r of n.keys())this.hasOwnProperty(r)&&(e.set(r,this[r]),delete this[r]);e.size>0&&(this._$Ep=e)}createRenderRoot(){let e=this.shadowRoot??this.attachShadow(this.constructor.shadowRootOptions);return be(e,this.constructor.elementStyles),e}connectedCallback(){this.renderRoot??=this.createRenderRoot(),this.enableUpdating(!0),this._$EO?.forEach(e=>e.hostConnected?.())}enableUpdating(e){}disconnectedCallback(){this._$EO?.forEach(e=>e.hostDisconnected?.())}attributeChangedCallback(e,n,r){this._$AK(e,r)}_$ET(e,n){let r=this.constructor.elementProperties.get(e),i=this.constructor._$Eu(e,r);if(i!==void 0&&r.reflect===!0){let o=(r.converter?.toAttribute!==void 0?r.converter:te).toAttribute(n,r.type);this._$Em=e,o==null?this.removeAttribute(i):this.setAttribute(i,o),this._$Em=null}}_$AK(e,n){let r=this.constructor,i=r._$Eh.get(e);if(i!==void 0&&this._$Em!==i){let o=r.getPropertyOptions(i),s=typeof o.converter=="function"?{fromAttribute:o.converter}:o.converter?.fromAttribute!==void 0?o.converter:te;this._$Em=i;let c=s.fromAttribute(n,o.type);this[i]=c??this._$Ej?.get(i)??c,this._$Em=null}}requestUpdate(e,n,r,i=!1,o){if(e!==void 0){let s=this.constructor;if(i===!1&&(o=this[e]),r??=s.getPropertyOptions(e),!((r.hasChanged??$e)(o,n)||r.useDefault&&r.reflect&&o===this._$Ej?.get(e)&&!this.hasAttribute(s._$Eu(e,r))))return;this.C(e,n,r)}this.isUpdatePending===!1&&(this._$ES=this._$EP())}C(e,n,{useDefault:r,reflect:i,wrapped:o},s){r&&!(this._$Ej??=new Map).has(e)&&(this._$Ej.set(e,s??n??this[e]),o!==!0||s!==void 0)||(this._$AL.has(e)||(this.hasUpdated||r||(n=void 0),this._$AL.set(e,n)),i===!0&&this._$Em!==e&&(this._$Eq??=new Set).add(e))}async _$EP(){this.isUpdatePending=!0;try{await this._$ES}catch(n){Promise.reject(n)}let e=this.scheduleUpdate();return e!=null&&await e,!this.isUpdatePending}scheduleUpdate(){return this.performUpdate()}performUpdate(){if(!this.isUpdatePending)return;if(!this.hasUpdated){if(this.renderRoot??=this.createRenderRoot(),this._$Ep){for(let[i,o]of this._$Ep)this[i]=o;this._$Ep=void 0}let r=this.constructor.elementProperties;if(r.size>0)for(let[i,o]of r){let{wrapped:s}=o,c=this[i];s!==!0||this._$AL.has(i)||c===void 0||this.C(i,void 0,o,c)}}let e=!1,n=this._$AL;try{e=this.shouldUpdate(n),e?(this.willUpdate(n),this._$EO?.forEach(r=>r.hostUpdate?.()),this.update(n)):this._$EM()}catch(r){throw e=!1,this._$EM(),r}e&&this._$AE(n)}willUpdate(e){}_$AE(e){this._$EO?.forEach(n=>n.hostUpdated?.()),this.hasUpdated||(this.hasUpdated=!0,this.firstUpdated(e)),this.updated(e)}_$EM(){this._$AL=new Map,this.isUpdatePending=!1}get updateComplete(){return this.getUpdateComplete()}getUpdateComplete(){return this._$ES}shouldUpdate(e){return!0}update(e){this._$Eq&&=this._$Eq.forEach(n=>this._$ET(n,this[n])),this._$EM()}updated(e){}firstUpdated(e){}};b.elementStyles=[],b.shadowRootOptions={mode:"open"},b[L("elementProperties")]=new Map,b[L("finalized")]=new Map,wt?.({ReactiveElement:b}),(V.reactiveElementVersions??=[]).push("2.1.2");var re=globalThis,we=t=>t,B=re.trustedTypes,Ae=B?B.createPolicy("lit-html",{createHTML:t=>t}):void 0,ie="$lit$",y=`lit$${Math.random().toFixed(9).slice(2)}$`,oe="?"+y,At=`<${oe}>`,E=document,M=()=>E.createComment(""),N=t=>t===null||typeof t!="object"&&typeof t!="function",se=Array.isArray,Pe=t=>se(t)||typeof t?.[Symbol.iterator]=="function",ne=`[ 	
\f\r]`,O=/<(?:(!--|\/[^a-zA-Z])|(\/?[a-zA-Z][^>\s]*)|(\/?$))/g,ke=/-->/g,_e=/>/g,k=RegExp(`>|${ne}(?:([^\\s"'>=/]+)(${ne}*=${ne}*(?:[^ 	
\f\r"'\`<>=]|("|')|))|$)`,"g"),Ee=/'/g,je=/"/g,Re=/^(?:script|style|textarea|title)$/i,le=t=>(e,...n)=>({_$litType$:t,strings:e,values:n}),p=le(1),tn=le(2),nn=le(3),m=Symbol.for("lit-noChange"),a=Symbol.for("lit-nothing"),Se=new WeakMap,_=E.createTreeWalker(E,129);function Te(t,e){if(!se(t)||!t.hasOwnProperty("raw"))throw Error("invalid template strings array");return Ae!==void 0?Ae.createHTML(e):e}var Ce=(t,e)=>{let n=t.length-1,r=[],i,o=e===2?"<svg>":e===3?"<math>":"",s=O;for(let c=0;c<n;c++){let l=t[c],h,d,u=-1,x=0;for(;x<l.length&&(s.lastIndex=x,d=s.exec(l),d!==null);)x=s.lastIndex,s===O?d[1]==="!--"?s=ke:d[1]!==void 0?s=_e:d[2]!==void 0?(Re.test(d[2])&&(i=RegExp("</"+d[2],"g")),s=k):d[3]!==void 0&&(s=k):s===k?d[0]===">"?(s=i??O,u=-1):d[1]===void 0?u=-2:(u=s.lastIndex-d[2].length,h=d[1],s=d[3]===void 0?k:d[3]==='"'?je:Ee):s===je||s===Ee?s=k:s===ke||s===_e?s=O:(s=k,i=void 0);let $=s===k&&t[c+1].startsWith("/>")?" ":"";o+=s===O?l+At:u>=0?(r.push(h),l.slice(0,u)+ie+l.slice(u)+y+$):l+y+(u===-2?c:$)}return[Te(t,o+(t[n]||"<?>")+(e===2?"</svg>":e===3?"</math>":"")),r]},U=class t{constructor({strings:e,_$litType$:n},r){let i;this.parts=[];let o=0,s=0,c=e.length-1,l=this.parts,[h,d]=Ce(e,n);if(this.el=t.createElement(h,r),_.currentNode=this.el.content,n===2||n===3){let u=this.el.content.firstChild;u.replaceWith(...u.childNodes)}for(;(i=_.nextNode())!==null&&l.length<c;){if(i.nodeType===1){if(i.hasAttributes())for(let u of i.getAttributeNames())if(u.endsWith(ie)){let x=d[s++],$=i.getAttribute(u).split(y),D=/([.?@])?(.*)/.exec(x);l.push({type:1,index:o,name:D[2],strings:$,ctor:D[1]==="."?W:D[1]==="?"?G:D[1]==="@"?Y:S}),i.removeAttribute(u)}else u.startsWith(y)&&(l.push({type:6,index:o}),i.removeAttribute(u));if(Re.test(i.tagName)){let u=i.textContent.split(y),x=u.length-1;if(x>0){i.textContent=B?B.emptyScript:"";for(let $=0;$<x;$++)i.append(u[$],M()),_.nextNode(),l.push({type:2,index:++o});i.append(u[x],M())}}}else if(i.nodeType===8)if(i.data===oe)l.push({type:2,index:o});else{let u=-1;for(;(u=i.data.indexOf(y,u+1))!==-1;)l.push({type:7,index:o}),u+=y.length-1}o++}}static createElement(e,n){let r=E.createElement("template");return r.innerHTML=e,r}};function j(t,e,n=t,r){if(e===m)return e;let i=r!==void 0?n._$Co?.[r]:n._$Cl,o=N(e)?void 0:e._$litDirective$;return i?.constructor!==o&&(i?._$AO?.(!1),o===void 0?i=void 0:(i=new o(t),i._$AT(t,n,r)),r!==void 0?(n._$Co??=[])[r]=i:n._$Cl=i),i!==void 0&&(e=j(t,i._$AS(t,e.values),i,r)),e}var z=class{constructor(e,n){this._$AV=[],this._$AN=void 0,this._$AD=e,this._$AM=n}get parentNode(){return this._$AM.parentNode}get _$AU(){return this._$AM._$AU}u(e){let{el:{content:n},parts:r}=this._$AD,i=(e?.creationScope??E).importNode(n,!0);_.currentNode=i;let o=_.nextNode(),s=0,c=0,l=r[0];for(;l!==void 0;){if(s===l.index){let h;l.type===2?h=new R(o,o.nextSibling,this,e):l.type===1?h=new l.ctor(o,l.name,l.strings,this,e):l.type===6&&(h=new q(o,this,e)),this._$AV.push(h),l=r[++c]}s!==l?.index&&(o=_.nextNode(),s++)}return _.currentNode=E,i}p(e){let n=0;for(let r of this._$AV)r!==void 0&&(r.strings!==void 0?(r._$AI(e,r,n),n+=r.strings.length-2):r._$AI(e[n])),n++}},R=class t{get _$AU(){return this._$AM?._$AU??this._$Cv}constructor(e,n,r,i){this.type=2,this._$AH=a,this._$AN=void 0,this._$AA=e,this._$AB=n,this._$AM=r,this.options=i,this._$Cv=i?.isConnected??!0}get parentNode(){let e=this._$AA.parentNode,n=this._$AM;return n!==void 0&&e?.nodeType===11&&(e=n.parentNode),e}get startNode(){return this._$AA}get endNode(){return this._$AB}_$AI(e,n=this){e=j(this,e,n),N(e)?e===a||e==null||e===""?(this._$AH!==a&&this._$AR(),this._$AH=a):e!==this._$AH&&e!==m&&this._(e):e._$litType$!==void 0?this.$(e):e.nodeType!==void 0?this.T(e):Pe(e)?this.k(e):this._(e)}O(e){return this._$AA.parentNode.insertBefore(e,this._$AB)}T(e){this._$AH!==e&&(this._$AR(),this._$AH=this.O(e))}_(e){this._$AH!==a&&N(this._$AH)?this._$AA.nextSibling.data=e:this.T(E.createTextNode(e)),this._$AH=e}$(e){let{values:n,_$litType$:r}=e,i=typeof r=="number"?this._$AC(e):(r.el===void 0&&(r.el=U.createElement(Te(r.h,r.h[0]),this.options)),r);if(this._$AH?._$AD===i)this._$AH.p(n);else{let o=new z(i,this),s=o.u(this.options);o.p(n),this.T(s),this._$AH=o}}_$AC(e){let n=Se.get(e.strings);return n===void 0&&Se.set(e.strings,n=new U(e)),n}k(e){se(this._$AH)||(this._$AH=[],this._$AR());let n=this._$AH,r,i=0;for(let o of e)i===n.length?n.push(r=new t(this.O(M()),this.O(M()),this,this.options)):r=n[i],r._$AI(o),i++;i<n.length&&(this._$AR(r&&r._$AB.nextSibling,i),n.length=i)}_$AR(e=this._$AA.nextSibling,n){for(this._$AP?.(!1,!0,n);e!==this._$AB;){let r=we(e).nextSibling;we(e).remove(),e=r}}setConnected(e){this._$AM===void 0&&(this._$Cv=e,this._$AP?.(e))}},S=class{get tagName(){return this.element.tagName}get _$AU(){return this._$AM._$AU}constructor(e,n,r,i,o){this.type=1,this._$AH=a,this._$AN=void 0,this.element=e,this.name=n,this._$AM=i,this.options=o,r.length>2||r[0]!==""||r[1]!==""?(this._$AH=Array(r.length-1).fill(new String),this.strings=r):this._$AH=a}_$AI(e,n=this,r,i){let o=this.strings,s=!1;if(o===void 0)e=j(this,e,n,0),s=!N(e)||e!==this._$AH&&e!==m,s&&(this._$AH=e);else{let c=e,l,h;for(e=o[0],l=0;l<o.length-1;l++)h=j(this,c[r+l],n,l),h===m&&(h=this._$AH[l]),s||=!N(h)||h!==this._$AH[l],h===a?e=a:e!==a&&(e+=(h??"")+o[l+1]),this._$AH[l]=h}s&&!i&&this.j(e)}j(e){e===a?this.element.removeAttribute(this.name):this.element.setAttribute(this.name,e??"")}},W=class extends S{constructor(){super(...arguments),this.type=3}j(e){this.element[this.name]=e===a?void 0:e}},G=class extends S{constructor(){super(...arguments),this.type=4}j(e){this.element.toggleAttribute(this.name,!!e&&e!==a)}},Y=class extends S{constructor(e,n,r,i,o){super(e,n,r,i,o),this.type=5}_$AI(e,n=this){if((e=j(this,e,n,0)??a)===m)return;let r=this._$AH,i=e===a&&r!==a||e.capture!==r.capture||e.once!==r.once||e.passive!==r.passive,o=e!==a&&(r===a||i);i&&this.element.removeEventListener(this.name,this,r),o&&this.element.addEventListener(this.name,this,e),this._$AH=e}handleEvent(e){typeof this._$AH=="function"?this._$AH.call(this.options?.host??this.element,e):this._$AH.handleEvent(e)}},q=class{constructor(e,n,r){this.element=e,this.type=6,this._$AN=void 0,this._$AM=n,this.options=r}get _$AU(){return this._$AM._$AU}_$AI(e){j(this,e)}},Le={M:ie,P:y,A:oe,C:1,L:Ce,R:z,D:Pe,V:j,I:R,H:S,N:G,U:Y,B:W,F:q},kt=re.litHtmlPolyfillSupport;kt?.(U,R),(re.litHtmlVersions??=[]).push("3.3.3");var Oe=(t,e,n)=>{let r=n?.renderBefore??e,i=r._$litPart$;if(i===void 0){let o=n?.renderBefore??null;r._$litPart$=i=new R(e.insertBefore(M(),o),o,void 0,n??{})}return i._$AI(t),i};var ae=globalThis,g=class extends b{constructor(){super(...arguments),this.renderOptions={host:this},this._$Do=void 0}createRenderRoot(){let e=super.createRenderRoot();return this.renderOptions.renderBefore??=e.firstChild,e}update(e){let n=this.render();this.hasUpdated||(this.renderOptions.isConnected=this.isConnected),super.update(e),this._$Do=Oe(n,this.renderRoot,this.renderOptions)}connectedCallback(){super.connectedCallback(),this._$Do?.setConnected(!0)}disconnectedCallback(){super.disconnectedCallback(),this._$Do?.setConnected(!1)}render(){return m}};g._$litElement$=!0,g.finalized=!0,ae.litElementHydrateSupport?.({LitElement:g});var _t=ae.litElementPolyfillSupport;_t?.({LitElement:g});(ae.litElementVersions??=[]).push("4.2.2");import{api as Gt,navigate as ht,times as Yt}from"/m/ui/client.js";var P={ATTRIBUTE:1,CHILD:2,PROPERTY:3,BOOLEAN_ATTRIBUTE:4,EVENT:5,ELEMENT:6},Me=t=>(...e)=>({_$litDirective$:t,values:e}),Q=class{constructor(e){}get _$AU(){return this._$AM._$AU}_$AT(e,n,r){this._$Ct=e,this._$AM=n,this._$Ci=r}_$AS(e,n){return this.update(e,n)}update(e,n){return this.render(...n)}};var{I:bn}=Le;var Ne=t=>t.strings===void 0;var Et={},Ue=(t,e=Et)=>t._$AH=e;var w=Me(class extends Q{constructor(t){if(super(t),t.type!==P.PROPERTY&&t.type!==P.ATTRIBUTE&&t.type!==P.BOOLEAN_ATTRIBUTE)throw Error("The `live` directive is not allowed on child or event bindings");if(!Ne(t))throw Error("`live` bindings can only contain a single expression")}render(t){return t}update(t,[e]){if(e===m||e===a)return e;let n=t.element,r=t.name;if(t.type===P.PROPERTY){if(e===n[r])return m}else if(t.type===P.BOOLEAN_ATTRIBUTE){if(!!e===n.hasAttribute(r))return m}else if(t.type===P.ATTRIBUTE&&n.getAttribute(r)===e+"")return m;return Ue(t),e}});import{api as ot,installed as st}from"/m/ui/client.js";var I="moxi-projects-changed";var jt=new Set(["git","dir","refuse"]),v=t=>typeof t=="object"&&t!==null&&!Array.isArray(t),f=t=>typeof t=="string",ce=t=>t===null||f(t);var H=t=>Array.isArray(t)&&t.every(f),He=(t,e)=>Array.isArray(t)&&t.every(e);function Ie(t){return v(t)&&f(t.key)&&f(t.root)&&f(t.kind)&&ce(t.lead)&&H(t.associated)&&H(t.agents)&&ce(t.notes_root)&&f(t.created)}function St(t){return v(t)&&f(t.name)&&f(t.doc)&&f(t.module)&&f(t.mint)&&jt.has(t.mint)}function Pt(t){return v(t)&&f(t.module)&&f(t.reason)}var De=t=>({key:t.key,root:t.root,kind:t.kind,lead:t.lead,associated:[...t.associated],agents:[...t.agents],notes_root:t.notes_root,created:t.created});var Rt=t=>t===null||typeof t=="boolean";function Fe(t){if(!v(t)||!Array.isArray(t.projects)||!ce(t.home)||typeof t.notes_installed!="boolean")return null;let e=[];for(let n of t.projects){if(!v(n)||!Ie(n)||!Rt(n.exists))return null;e.push({...De(n),exists:n.exists})}return{projects:e,home:t.home,notes_installed:t.notes_installed}}function Ke(t){return!v(t)||!He(t.found,St)||!He(t.broken,Pt)?null:{found:t.found.map(({name:e,doc:n,module:r,mint:i})=>({name:e,doc:n,module:r,mint:i})),broken:t.broken.map(({module:e,reason:n})=>({module:e,reason:n}))}}function Tt(t){return!v(t)||!Ie(t.project)||!H(t.notes)?null:{project:De(t.project),notes:[...t.notes]}}function Ve(t){let e=Tt(t);return e===null||!v(t)||!H(t.warnings)||!H(t.asked)?null:{...e,warnings:[...t.warnings],asked:[...t.asked]}}function de(t){if(!v(t))return null;for(let e of["refused","conflict","error"]){let n=t[e];if(f(n)&&n!=="")return n}return null}function Ct(t){return t===0?"no answer from the shell":t===200?"projects' page server sent an answer that can't be read":`projects' page server answered ${t}`}var Lt=t=>new Promise(e=>setTimeout(e,t)),T=class{constructor(e,n,r,{wait:i=Lt}={}){this.value=null;this.failure=null;this.gone=!1;this.loading=!0;this.reading=!1;this.#r=null;this.#o=!1;this.#n=!1;this.#e=e,this.#t=n,this.#i=r,this.#s=i}#e;#t;#i;#s;#r;#o;#n;close(){this.#n=!0}refresh(){return this.#r?(this.#o=!0,this.#r):(this.reading=!0,this.#r=(async()=>{try{do this.#o=!1,await this.#l();while(this.#o&&!this.#n)}finally{this.#r=null,this.reading=!1,this.#n||this.#i()}})(),this.#r)}async#l(){let e=await this.#e();for(let r=0;e.status===503&&r<3&&!this.#n;r+=1){if(await this.#s(1e3),this.#n)return;e=await this.#e()}if(this.#n)return;this.loading=!1;let n=e.status===200?this.#t(e.data):null;n!==null?(this.value=n,this.failure=null,this.gone=!1):e.status===404?(this.gone=!0,this.failure=null):this.failure={status:e.status,why:Ct(e.status),said:de(e.data)}}};var X=A`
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
`;var Be="project";function Ye(t){return t.said??t.why}function Ot(t){let e=t.trim().replace(/[\\/]+$/,"");if(e===""||e==="~"||/^[A-Za-z]:$/.test(e))return"";let n=e.split(/[\\/]+/),r=n[n.length-1]??"";return r===""||r==="."||r===".."||r==="~"||/^[A-Za-z]:$/.test(r)?"":r}function qe(t,e){return t.named===!0?{...t,root:e}:{...t,root:e,key:Ot(e)}}function Qe(t,e){return{...t,key:e,named:!0}}function Xe(t,e){let n=(t?.found??[]).map(r=>r.name);return e&&n.includes(e)?e:n.includes(Be)?Be:n[0]??null}function Ze(t,e){return t?.found.find(n=>n.name===e)??null}function ue(t,e){let n=Ze(t,e);return n!==null&&n.mint!=="refuse"}function Je(t,e){let n=Ze(t,e)?.mint;return n==="git"?"Makes the directory, with any missing parents, and runs git init in it.":n==="dir"?"Makes the directory, with any missing parents; no git.":null}function et(t){return t.module==="projects"?t.name:`${t.name} (${t.module})`}function tt(t){return(t?.broken??[]).map(({module:e,reason:n})=>`${e}: ${n}`)}function nt(t,{kinds:e,notes:n}){let r={key:t.key.trim()};return t.root!==""&&(r.root=t.root),t.kind!==""&&(r.kind=t.kind),t.lead.trim()!==""&&(r.lead=t.lead.trim()),n&&t.notesRoot!==""&&(r.notes_root=t.notesRoot),t.create&&ue(e,t.kind)&&(r.create=!0),r}var ze="No answer came back, so projects may have acted; the list has been read again.",Mt="The directory may exist now. Adding again refuses if the first add finished, and makes the project in an empty directory left behind if it did not.",We="projects' page server didn't get the request; nothing was done.";function Ge(t){if(typeof t!="object"||t===null)return null;let e=t.error;return typeof e=="string"?e:null}function rt(t,e,n){if(t===200){let r=n(e);return r!==null?{outcome:"done",value:r}:{outcome:"unknown",text:ze}}if(t>=400&&t<500)return{outcome:"refused",code:t,text:de(e)??`projects' page server refused it (${t})`};if(t===503)return Ge(e)==="stopping"?{outcome:"refused",code:t,text:We}:{outcome:"refused",code:t,text:"projects' page server was too busy to take it; try again"};if(t===502){let r=Ge(e);if(r==="start"||r==="unreachable")return{outcome:"refused",code:t,text:We}}return{outcome:"unknown",text:ze}}function Nt(t){return`Warning: ${t}`}function Ut(t){return`Not asked: ${t}`}function it(t,e){if(t.outcome==="done"){let{project:n,notes:r,warnings:i,asked:o}=t.value,s={tone:"ok",lines:[`Added ${n.key} at ${n.root}.`,...r,...o.map(Ut)]};return i.length?{...s,warnings:i.map(Nt)}:s}return t.outcome==="refused"?{tone:"error",lines:[t.text]}:{tone:"warn",lines:e?[t.text,Mt]:[t.text]}}function pe(t){return{key:"",root:"",named:!1,kind:t,lead:"",notesRoot:"",create:!1}}var lt="moxi-projects-add",Ht="moxi-projects-added",It="moxi-projects-add-cancel",Dt=[X,A`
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
`],he=class extends g{constructor(){super(...arguments);this.cancelable=!1;this.form=pe("");this.moreOpen=!1;this.sending=!1;this.said=null;this.#e=null;this.#t=null;this.#i=()=>{document.visibilityState==="visible"&&this.#t?.refresh()};this.#s=n=>{this.form=qe(this.form,n.target.value)};this.#r=n=>{this.form=Qe(this.form,n.target.value)};this.#l=()=>{this.dispatchEvent(new Event(It,{bubbles:!0,composed:!0}))};this.#c=async n=>{if(n.preventDefault(),this.sending)return;let r=this.#t?.value??null,i=nt(this.form,{kinds:r,notes:st("notes")}),o=i.create===!0;this.sending=!0,this.said=null;try{let s=await ot("projects","api/add",i),c=rt(s.status,s.data,Ve);this.said=it(c,o),c.outcome==="done"&&(this.form=pe(this.form.kind),this.moreOpen=!1,this.dispatchEvent(new CustomEvent(Ht,{bubbles:!0,composed:!0,detail:{project:c.value.project,hasNotices:c.value.warnings.length>0||c.value.asked.length>0}}))),c.outcome!=="refused"&&document.dispatchEvent(new Event(I))}finally{this.sending=!1}}}static{this.styles=Dt}static{this.properties={cancelable:{type:Boolean},form:{state:!0},moreOpen:{state:!0},sending:{state:!0},said:{state:!0}}}#e;#t;#i;connectedCallback(){super.connectedCallback(),this.#e=this.getAttribute("kind")||null;let n=new T(()=>ot("projects","api/kinds"),Ke,()=>{(this.form.kind===""||!n.value?.found.some(r=>r.name===this.form.kind))&&(this.form={...this.form,kind:Xe(n.value,this.#e)??""}),this.requestUpdate()});this.#t=n,n.refresh(),document.addEventListener("visibilitychange",this.#i)}disconnectedCallback(){super.disconnectedCallback(),this.#t?.close(),this.#t=null,document.removeEventListener("visibilitychange",this.#i)}focus(){this.renderRoot.querySelector('input[name="root"]')?.focus()}render(){let n=this.#t;if(n===null||n.gone)return a;let r=n.value,i=this.form,o=ue(r,i.kind),s=st("notes"),c=tt(r),l=n.loading?"loading":r===null?"failed":"up",h=i.named!==!0&&i.key!=="";return p`<form data-state=${l} @submit=${this.#c} aria-busy=${this.sending?"true":"false"}>
      <h2>Add a project</h2>
      ${l==="loading"?p`<div class="placeholder"></div>`:a}
      ${n.failure!==null?p`<p class="problem" data-line="failed">${Ye(n.failure)}</p>`:a}
      ${c.map(d=>p`<p class="broken" data-line="broken">${d}</p>`)}
      <div class="fd">
        <label class="lb" for="add-root">Its folder</label>
        ${o?p`<div class="two" role="radiogroup" aria-label="Folder choice" data-part="create">
          <label class=${i.create?"rad":"rad on"}>
            <input type="radio" name="mode" value="existing" .checked=${w(!i.create)}
              @change=${()=>this.#n(!1)}>
            <b>One I already have</b>
            <span class="sub">Type its path.</span>
          </label>
          <label class=${i.create?"rad on":"rad"}>
            <input type="radio" name="mode" value="new" .checked=${w(i.create)}
              @change=${()=>this.#n(!0)}>
            <b>A new folder</b>
            <span class="sub">${Je(r,i.kind)}</span>
          </label>
        </div>`:a}
        <input id="add-root" type="text" name="root" autocomplete="off" spellcheck="false"
          .value=${w(i.root)} @input=${this.#s}>
      </div>
      <div class="fd">
        <label class="lb" for="add-key">Name</label>
        <input id="add-key" type="text" name="key" required autocomplete="off" spellcheck="false"
          .value=${w(i.key)} @input=${this.#r}>
        ${h?p`<p class="dim" data-line="name">Taken from the folder. Change it if you like.</p>`:a}
      </div>
      <button type="button" class="fold" data-action="more" aria-expanded=${this.moreOpen?"true":"false"}
        @click=${()=>{this.moreOpen=!this.moreOpen}}>
        <moxi-ui-icon name="chevron" class=${this.moreOpen?"chev open":"chev"}></moxi-ui-icon>
        <span class="ft">
          <b>More settings</b>
          <span class="dim">${s?"All optional: kind of project, lead agent, notes folder":"All optional: kind of project, lead agent"}</span>
        </span>
      </button>
      ${this.moreOpen?p`<div class="more" data-part="more">
        <label class="fld"><span>Kind</span>
          <select name="kind" .value=${w(i.kind)} @change=${this.#o("kind")} ?disabled=${r===null}>
            ${(r?.found??[]).map(d=>p`<option value=${d.name} title=${d.doc}
              ?selected=${d.name===i.kind}>${et(d)}</option>`)}
          </select></label>
        <label class="fld"><span>Lead agent (optional)</span>
          <input type="text" name="lead" autocomplete="off" spellcheck="false"
            .value=${w(i.lead)} @input=${this.#o("lead")}></label>
        ${s?p`<label class="fld"><span>Notes folder (optional)</span>
          <input type="text" name="notes_root" autocomplete="off" spellcheck="false"
            .value=${w(i.notesRoot)} @input=${this.#o("notesRoot")}></label>`:a}
      </div>`:a}
      <div class="bar">
        ${this.cancelable?p`<button type="button" data-action="cancel" ?disabled=${this.sending}
          @click=${this.#l}>Cancel</button>`:a}
        <button type="submit" class="go" ?disabled=${this.sending||r===null}>Add project</button>
      </div>
      ${this.said?p`<div class="said ${this.said.tone}" data-line="said" data-tone=${this.said.tone}
        role="status">${this.said.lines.map(d=>p`<p>${d}</p>`)}</div>`:a}
      ${this.said?.warnings?.length?p`<div class="said warn" data-line="warning" role="status">
        ${this.said.warnings.map(d=>p`<p>${d}</p>`)}</div>`:a}
    </form>`}#s;#r;#o(n){return r=>{let i=r.target.value;this.form={...this.form,[n]:i}}}#n(n){this.form={...this.form,create:n}}#l;#c};customElements.get(lt)||customElements.define(lt,he);function fe(t){return t.piece==="list"?"":t.piece==="add"?"add":`${t.piece}/${encodeURIComponent(t.key)}`}function at(t){return`/m/projects/${fe(t)}`}function ct(t,e){let n=t.toLowerCase().localeCompare(e.toLowerCase(),"en");return n!==0?n:t<e?-1:t>e?1:0}var Ft=220,dt=10,Kt=4,Vt=6;function Z(t){if(!Number.isFinite(t)||t<=0)return Kt;let e=Math.floor((t+dt)/(Ft+dt));return Math.max(1,Math.min(Vt,e))}function ut(t){if(typeof t!="string"||t.trim()==="")return null;let e=Date.parse(t);return Number.isFinite(e)?e/1e3:null}function Bt(t){let e=ut(t.lastUsed),n=ut(t.created);return e!==null&&n!==null?Math.max(e,n):e??n}function zt(t){return`All ${t} ${t===1?"project":"projects"}`}function Wt(t,{now:e,times:n}){let r=t.map(i=>{let o=typeof i.running=="number"&&i.running>0?Math.floor(i.running):0,s=Bt(i),c=o>0?`${o} running`:s!==null?`last used ${n.date(s,{now:e})}`:"",l={piece:"open",key:i.key};return{key:i.key,route:fe(l),href:at(l),meta:c,running:o,epoch:s}});return r.sort((i,o)=>i.running!==o.running?o.running-i.running:i.epoch!==null&&o.epoch!==null&&i.epoch!==o.epoch?o.epoch-i.epoch:i.epoch===null!=(o.epoch===null)?i.epoch===null?1:-1:ct(i.key,o.key)),r}function pt(t,e,n){let r=Z(e),i=Wt(t,n);return{total:t.length,columns:r,tiles:i.slice(0,r),allLabel:zt(t.length)}}var ft="moxi-projects-home-projects",qt="moxi-home-row",Qt=[X,A`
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
  .scrim { position: fixed; inset: 0; z-index: 8; display: grid; place-items: start center;
           padding: 72px 12px 24px; overflow: auto;
           background: rgb(0 0 0 / 0.42); /* colour-fixed: it darkens whatever lies beneath */ }
  .dlg { width: 560px; max-width: calc(100vw - 24px); background: var(--moxi-bg);
         border: 1px solid var(--moxi-border-strong); border-radius: 12px;
         box-shadow: 0 24px 60px rgb(0 0 0 / 0.35); /* colour-fixed: dialog elevation shadow */
         padding: 20px 22px 18px; }
`],me=class extends g{constructor(){super(...arguments);this.dialogOpen=!1;this.widthPx=0;this.#e=null;this.#t=null;this.#i=null;this.#s=()=>{this.#e?.refresh()};this.#r=()=>{document.visibilityState==="visible"&&this.#e?.refresh()};this.#l=n=>{n.button!==0||n.metaKey||n.ctrlKey||n.shiftKey||n.altKey||(n.preventDefault(),ht("projects",""))};this.#d=n=>{this.#i=n.currentTarget,this.dialogOpen=!0,this.updateComplete.then(()=>{this.renderRoot.querySelector("moxi-projects-add")?.focus()})};this.#a=()=>{this.dialogOpen=!1;let n=this.#i;this.#i=null,n!==null&&n.isConnected&&n.focus()};this.#u=n=>{n.detail?.hasNotices!==!0&&this.#a()};this.#p=n=>{n.target===n.currentTarget&&this.#a()};this.#h=n=>{n.key==="Escape"&&(n.stopPropagation(),this.#a())}}static{this.styles=Qt}static{this.properties={dialogOpen:{state:!0},widthPx:{state:!0}}}#e;#t;#i;#s;#r;connectedCallback(){super.connectedCallback(),this.#e=new T(()=>Gt("projects","api/projects"),Fe,()=>this.#o()),this.#e.refresh(),document.addEventListener(I,this.#s),document.addEventListener("visibilitychange",this.#r),typeof ResizeObserver<"u"&&(this.#t=new ResizeObserver(n=>{let r=n[0]?.contentRect.width??0;r>0&&Z(r)!==Z(this.widthPx)?this.widthPx=r:this.widthPx===0&&r>0&&(this.widthPx=r)}),this.#t.observe(this))}disconnectedCallback(){super.disconnectedCallback(),this.#e?.close(),this.#e=null,this.#t?.disconnect(),this.#t=null,document.removeEventListener(I,this.#s),document.removeEventListener("visibilitychange",this.#r)}#o(){let n=this.#e;n!==null&&(n.gone?this.#n(null):n.failure!==null?this.#n({parts:[],unread:!0}):n.value!==null&&this.#n({parts:[]}),this.requestUpdate())}#n(n){this.dispatchEvent(new CustomEvent(qt,{bubbles:!0,composed:!0,detail:n}))}#l;#c(n,r){n.button!==0||n.metaKey||n.ctrlKey||n.shiftKey||n.altKey||(n.preventDefault(),ht("projects",r))}#d;#a;#u;#p;#h;render(){let n=this.#e;if(n===null||n.gone)return a;if(n.loading&&n.value===null)return a;if(n.value===null)return p`<div class="sh"><h2>Projects</h2></div>
        <p class="dim" data-line="failed">Projects couldn't be read right now.</p>`;let r=n.value.projects,i=this.widthPx>0?this.widthPx:this.getBoundingClientRect().width,o=pt(r,i,{now:Date.now()/1e3,times:Yt});return p`${r.length===0?this.#f():this.#m(o)}
      ${this.dialogOpen?this.#g():a}`}#f(){return p`<div class="sh"><h2>Projects</h2></div>
      <div class="empty" data-part="empty">
        <span class="ri"><moxi-ui-icon name="project"></moxi-ui-icon></span>
        <p><b>No projects yet</b><br>
          <span class="dim">Add a folder you work in, and you can start sessions in it from here.</span></p>
        <button type="button" class="bt" data-action="add" @click=${this.#d}>
          <moxi-ui-icon name="add"></moxi-ui-icon>Add project
        </button>
      </div>`}#m(n){return p`<div class="sh">
        <h2>Projects</h2>
        <a class="lk" data-action="all" href="/m/projects/" @click=${this.#l}>${n.allLabel}</a>
        <span class="sp"></span>
        <button type="button" class="bt" data-action="add" @click=${this.#d}>
          <moxi-ui-icon name="add"></moxi-ui-icon>Add project
        </button>
      </div>
      <div class="pjs" data-part="tiles" data-cols=${String(n.columns)}>
        ${n.tiles.map(r=>p`<a class="pj" data-project=${r.key} href=${r.href}
          @click=${i=>this.#c(i,r.route)}>
          <moxi-ui-icon name="project"></moxi-ui-icon>
          <span class="name">${r.key}</span>
          ${r.meta!==""?p`<span class="meta">${r.meta}</span>`:a}
        </a>`)}
      </div>`}#g(){return p`<div class="scrim" data-part="add-dialog" @click=${this.#p} @keydown=${this.#h}>
      <div class="dlg" role="dialog" aria-modal="true" aria-label="Add a project">
        <moxi-projects-add bare cancelable @moxi-projects-add-cancel=${this.#a}
          @moxi-projects-added=${this.#u}></moxi-projects-add>
      </div>
    </div>`}};customElements.get(ft)||customElements.define(ft,me);export{me as HomeProjects};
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
