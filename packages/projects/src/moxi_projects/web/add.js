var U=globalThis,B=U.ShadowRoot&&(U.ShadyCSS===void 0||U.ShadyCSS.nativeShadow)&&"adoptedStyleSheets"in Document.prototype&&"replace"in CSSStyleSheet.prototype,te=Symbol(),we=new WeakMap,C=class{constructor(e,n,r){if(this._$cssResult$=!0,r!==te)throw Error("CSSResult is not constructable. Use `unsafeCSS` or `css` instead.");this.cssText=e,this.t=n}get styleSheet(){let e=this.o,n=this.t;if(B&&e===void 0){let r=n!==void 0&&n.length===1;r&&(e=we.get(n)),e===void 0&&((this.o=e=new CSSStyleSheet).replaceSync(this.cssText),r&&we.set(n,e))}return e}toString(){return this.cssText}},$e=t=>new C(typeof t=="string"?t:t+"",void 0,te),T=(t,...e)=>{let n=t.length===1?t[0]:e.reduce((r,o,s)=>r+(i=>{if(i._$cssResult$===!0)return i.cssText;if(typeof i=="number")return i;throw Error("Value passed to 'css' function must be a 'css' function result: "+i+". Use 'unsafeCSS' to pass non-literal values, but take care to ensure page security.")})(o)+t[s+1],t[0]);return new C(n,t,te)},ke=(t,e)=>{if(B)t.adoptedStyleSheets=e.map(n=>n instanceof CSSStyleSheet?n:n.styleSheet);else for(let n of e){let r=document.createElement("style"),o=U.litNonce;o!==void 0&&r.setAttribute("nonce",o),r.textContent=n.cssText,t.appendChild(r)}},ne=B?t=>t:t=>t instanceof CSSStyleSheet?(e=>{let n="";for(let r of e.cssRules)n+=r.cssText;return $e(n)})(t):t;var{is:$t,defineProperty:kt,getOwnPropertyDescriptor:vt,getOwnPropertyNames:At,getOwnPropertySymbols:_t,getPrototypeOf:St}=Object,D=globalThis,ve=D.trustedTypes,Rt=ve?ve.emptyScript:"",Et=D.reactiveElementPolyfillSupport,j=(t,e)=>t,re={toAttribute(t,e){switch(e){case Boolean:t=t?Rt:null;break;case Object:case Array:t=t==null?t:JSON.stringify(t)}return t},fromAttribute(t,e){let n=t;switch(e){case Boolean:n=t!==null;break;case Number:n=t===null?null:Number(t);break;case Object:case Array:try{n=JSON.parse(t)}catch{n=null}}return n}},_e=(t,e)=>!$t(t,e),Ae={attribute:!0,type:String,converter:re,reflect:!1,useDefault:!1,hasChanged:_e};Symbol.metadata??=Symbol("metadata"),D.litPropertyMetadata??=new WeakMap;var x=class extends HTMLElement{static addInitializer(e){this._$Ei(),(this.l??=[]).push(e)}static get observedAttributes(){return this.finalize(),this._$Eh&&[...this._$Eh.keys()]}static createProperty(e,n=Ae){if(n.state&&(n.attribute=!1),this._$Ei(),this.prototype.hasOwnProperty(e)&&((n=Object.create(n)).wrapped=!0),this.elementProperties.set(e,n),!n.noAccessor){let r=Symbol(),o=this.getPropertyDescriptor(e,r,n);o!==void 0&&kt(this.prototype,e,o)}}static getPropertyDescriptor(e,n,r){let{get:o,set:s}=vt(this.prototype,e)??{get(){return this[n]},set(i){this[n]=i}};return{get:o,set(i){let u=o?.call(this);s?.call(this,i),this.requestUpdate(e,u,r)},configurable:!0,enumerable:!0}}static getPropertyOptions(e){return this.elementProperties.get(e)??Ae}static _$Ei(){if(this.hasOwnProperty(j("elementProperties")))return;let e=St(this);e.finalize(),e.l!==void 0&&(this.l=[...e.l]),this.elementProperties=new Map(e.elementProperties)}static finalize(){if(this.hasOwnProperty(j("finalized")))return;if(this.finalized=!0,this._$Ei(),this.hasOwnProperty(j("properties"))){let n=this.properties,r=[...At(n),..._t(n)];for(let o of r)this.createProperty(o,n[o])}let e=this[Symbol.metadata];if(e!==null){let n=litPropertyMetadata.get(e);if(n!==void 0)for(let[r,o]of n)this.elementProperties.set(r,o)}this._$Eh=new Map;for(let[n,r]of this.elementProperties){let o=this._$Eu(n,r);o!==void 0&&this._$Eh.set(o,n)}this.elementStyles=this.finalizeStyles(this.styles)}static finalizeStyles(e){let n=[];if(Array.isArray(e)){let r=new Set(e.flat(1/0).reverse());for(let o of r)n.unshift(ne(o))}else e!==void 0&&n.push(ne(e));return n}static _$Eu(e,n){let r=n.attribute;return r===!1?void 0:typeof r=="string"?r:typeof e=="string"?e.toLowerCase():void 0}constructor(){super(),this._$Ep=void 0,this.isUpdatePending=!1,this.hasUpdated=!1,this._$Em=null,this._$Ev()}_$Ev(){this._$ES=new Promise(e=>this.enableUpdating=e),this._$AL=new Map,this._$E_(),this.requestUpdate(),this.constructor.l?.forEach(e=>e(this))}addController(e){(this._$EO??=new Set).add(e),this.renderRoot!==void 0&&this.isConnected&&e.hostConnected?.()}removeController(e){this._$EO?.delete(e)}_$E_(){let e=new Map,n=this.constructor.elementProperties;for(let r of n.keys())this.hasOwnProperty(r)&&(e.set(r,this[r]),delete this[r]);e.size>0&&(this._$Ep=e)}createRenderRoot(){let e=this.shadowRoot??this.attachShadow(this.constructor.shadowRootOptions);return ke(e,this.constructor.elementStyles),e}connectedCallback(){this.renderRoot??=this.createRenderRoot(),this.enableUpdating(!0),this._$EO?.forEach(e=>e.hostConnected?.())}enableUpdating(e){}disconnectedCallback(){this._$EO?.forEach(e=>e.hostDisconnected?.())}attributeChangedCallback(e,n,r){this._$AK(e,r)}_$ET(e,n){let r=this.constructor.elementProperties.get(e),o=this.constructor._$Eu(e,r);if(o!==void 0&&r.reflect===!0){let s=(r.converter?.toAttribute!==void 0?r.converter:re).toAttribute(n,r.type);this._$Em=e,s==null?this.removeAttribute(o):this.setAttribute(o,s),this._$Em=null}}_$AK(e,n){let r=this.constructor,o=r._$Eh.get(e);if(o!==void 0&&this._$Em!==o){let s=r.getPropertyOptions(o),i=typeof s.converter=="function"?{fromAttribute:s.converter}:s.converter?.fromAttribute!==void 0?s.converter:re;this._$Em=o;let u=i.fromAttribute(n,s.type);this[o]=u??this._$Ej?.get(o)??u,this._$Em=null}}requestUpdate(e,n,r,o=!1,s){if(e!==void 0){let i=this.constructor;if(o===!1&&(s=this[e]),r??=i.getPropertyOptions(e),!((r.hasChanged??_e)(s,n)||r.useDefault&&r.reflect&&s===this._$Ej?.get(e)&&!this.hasAttribute(i._$Eu(e,r))))return;this.C(e,n,r)}this.isUpdatePending===!1&&(this._$ES=this._$EP())}C(e,n,{useDefault:r,reflect:o,wrapped:s},i){r&&!(this._$Ej??=new Map).has(e)&&(this._$Ej.set(e,i??n??this[e]),s!==!0||i!==void 0)||(this._$AL.has(e)||(this.hasUpdated||r||(n=void 0),this._$AL.set(e,n)),o===!0&&this._$Em!==e&&(this._$Eq??=new Set).add(e))}async _$EP(){this.isUpdatePending=!0;try{await this._$ES}catch(n){Promise.reject(n)}let e=this.scheduleUpdate();return e!=null&&await e,!this.isUpdatePending}scheduleUpdate(){return this.performUpdate()}performUpdate(){if(!this.isUpdatePending)return;if(!this.hasUpdated){if(this.renderRoot??=this.createRenderRoot(),this._$Ep){for(let[o,s]of this._$Ep)this[o]=s;this._$Ep=void 0}let r=this.constructor.elementProperties;if(r.size>0)for(let[o,s]of r){let{wrapped:i}=s,u=this[o];i!==!0||this._$AL.has(o)||u===void 0||this.C(o,void 0,s,u)}}let e=!1,n=this._$AL;try{e=this.shouldUpdate(n),e?(this.willUpdate(n),this._$EO?.forEach(r=>r.hostUpdate?.()),this.update(n)):this._$EM()}catch(r){throw e=!1,this._$EM(),r}e&&this._$AE(n)}willUpdate(e){}_$AE(e){this._$EO?.forEach(n=>n.hostUpdated?.()),this.hasUpdated||(this.hasUpdated=!0,this.firstUpdated(e)),this.updated(e)}_$EM(){this._$AL=new Map,this.isUpdatePending=!1}get updateComplete(){return this.getUpdateComplete()}getUpdateComplete(){return this._$ES}shouldUpdate(e){return!0}update(e){this._$Eq&&=this._$Eq.forEach(n=>this._$ET(n,this[n])),this._$EM()}updated(e){}firstUpdated(e){}};x.elementStyles=[],x.shadowRootOptions={mode:"open"},x[j("elementProperties")]=new Map,x[j("finalized")]=new Map,Et?.({ReactiveElement:x}),(D.reactiveElementVersions??=[]).push("2.1.2");var se=globalThis,Se=t=>t,K=se.trustedTypes,Re=K?K.createPolicy("lit-html",{createHTML:t=>t}):void 0,ie="$lit$",y=`lit$${Math.random().toFixed(9).slice(2)}$`,le="?"+y,Pt=`<${le}>`,A=document,O=()=>A.createComment(""),M=t=>t===null||typeof t!="object"&&typeof t!="function",ae=Array.isArray,Le=t=>ae(t)||typeof t?.[Symbol.iterator]=="function",oe=`[ 	
\f\r]`,L=/<(?:(!--|\/[^a-zA-Z])|(\/?[a-zA-Z][^>\s]*)|(\/?$))/g,Ee=/-->/g,Pe=/>/g,k=RegExp(`>|${oe}(?:([^\\s"'>=/]+)(${oe}*=${oe}*(?:[^ 	
\f\r"'\`<>=]|("|')|))|$)`,"g"),Ce=/'/g,Te=/"/g,Oe=/^(?:script|style|textarea|title)$/i,de=t=>(e,...n)=>({_$litType$:t,strings:e,values:n}),d=de(1),ln=de(2),an=de(3),m=Symbol.for("lit-noChange"),l=Symbol.for("lit-nothing"),je=new WeakMap,v=A.createTreeWalker(A,129);function Me(t,e){if(!ae(t)||!t.hasOwnProperty("raw"))throw Error("invalid template strings array");return Re!==void 0?Re.createHTML(e):e}var Ne=(t,e)=>{let n=t.length-1,r=[],o,s=e===2?"<svg>":e===3?"<math>":"",i=L;for(let u=0;u<n;u++){let a=t[u],p,h,c=-1,b=0;for(;b<a.length&&(i.lastIndex=b,h=i.exec(a),h!==null);)b=i.lastIndex,i===L?h[1]==="!--"?i=Ee:h[1]!==void 0?i=Pe:h[2]!==void 0?(Oe.test(h[2])&&(o=RegExp("</"+h[2],"g")),i=k):h[3]!==void 0&&(i=k):i===k?h[0]===">"?(i=o??L,c=-1):h[1]===void 0?c=-2:(c=i.lastIndex-h[2].length,p=h[1],i=h[3]===void 0?k:h[3]==='"'?Te:Ce):i===Te||i===Ce?i=k:i===Ee||i===Pe?i=L:(i=k,o=void 0);let f=i===k&&t[u+1].startsWith("/>")?" ":"";s+=i===L?a+Pt:c>=0?(r.push(p),a.slice(0,c)+ie+a.slice(c)+y+f):a+y+(c===-2?u:f)}return[Me(t,s+(t[n]||"<?>")+(e===2?"</svg>":e===3?"</math>":"")),r]},N=class t{constructor({strings:e,_$litType$:n},r){let o;this.parts=[];let s=0,i=0,u=e.length-1,a=this.parts,[p,h]=Ne(e,n);if(this.el=t.createElement(p,r),v.currentNode=this.el.content,n===2||n===3){let c=this.el.content.firstChild;c.replaceWith(...c.childNodes)}for(;(o=v.nextNode())!==null&&a.length<u;){if(o.nodeType===1){if(o.hasAttributes())for(let c of o.getAttributeNames())if(c.endsWith(ie)){let b=h[i++],f=o.getAttribute(c).split(y),H=/([.?@])?(.*)/.exec(b);a.push({type:1,index:s,name:H[2],strings:f,ctor:H[1]==="."?W:H[1]==="?"?z:H[1]==="@"?q:S}),o.removeAttribute(c)}else c.startsWith(y)&&(a.push({type:6,index:s}),o.removeAttribute(c));if(Oe.test(o.tagName)){let c=o.textContent.split(y),b=c.length-1;if(b>0){o.textContent=K?K.emptyScript:"";for(let f=0;f<b;f++)o.append(c[f],O()),v.nextNode(),a.push({type:2,index:++s});o.append(c[b],O())}}}else if(o.nodeType===8)if(o.data===le)a.push({type:2,index:s});else{let c=-1;for(;(c=o.data.indexOf(y,c+1))!==-1;)a.push({type:7,index:s}),c+=y.length-1}s++}}static createElement(e,n){let r=A.createElement("template");return r.innerHTML=e,r}};function _(t,e,n=t,r){if(e===m)return e;let o=r!==void 0?n._$Co?.[r]:n._$Cl,s=M(e)?void 0:e._$litDirective$;return o?.constructor!==s&&(o?._$AO?.(!1),s===void 0?o=void 0:(o=new s(t),o._$AT(t,n,r)),r!==void 0?(n._$Co??=[])[r]=o:n._$Cl=o),o!==void 0&&(e=_(t,o._$AS(t,e.values),o,r)),e}var V=class{constructor(e,n){this._$AV=[],this._$AN=void 0,this._$AD=e,this._$AM=n}get parentNode(){return this._$AM.parentNode}get _$AU(){return this._$AM._$AU}u(e){let{el:{content:n},parts:r}=this._$AD,o=(e?.creationScope??A).importNode(n,!0);v.currentNode=o;let s=v.nextNode(),i=0,u=0,a=r[0];for(;a!==void 0;){if(i===a.index){let p;a.type===2?p=new P(s,s.nextSibling,this,e):a.type===1?p=new a.ctor(s,a.name,a.strings,this,e):a.type===6&&(p=new G(s,this,e)),this._$AV.push(p),a=r[++u]}i!==a?.index&&(s=v.nextNode(),i++)}return v.currentNode=A,o}p(e){let n=0;for(let r of this._$AV)r!==void 0&&(r.strings!==void 0?(r._$AI(e,r,n),n+=r.strings.length-2):r._$AI(e[n])),n++}},P=class t{get _$AU(){return this._$AM?._$AU??this._$Cv}constructor(e,n,r,o){this.type=2,this._$AH=l,this._$AN=void 0,this._$AA=e,this._$AB=n,this._$AM=r,this.options=o,this._$Cv=o?.isConnected??!0}get parentNode(){let e=this._$AA.parentNode,n=this._$AM;return n!==void 0&&e?.nodeType===11&&(e=n.parentNode),e}get startNode(){return this._$AA}get endNode(){return this._$AB}_$AI(e,n=this){e=_(this,e,n),M(e)?e===l||e==null||e===""?(this._$AH!==l&&this._$AR(),this._$AH=l):e!==this._$AH&&e!==m&&this._(e):e._$litType$!==void 0?this.$(e):e.nodeType!==void 0?this.T(e):Le(e)?this.k(e):this._(e)}O(e){return this._$AA.parentNode.insertBefore(e,this._$AB)}T(e){this._$AH!==e&&(this._$AR(),this._$AH=this.O(e))}_(e){this._$AH!==l&&M(this._$AH)?this._$AA.nextSibling.data=e:this.T(A.createTextNode(e)),this._$AH=e}$(e){let{values:n,_$litType$:r}=e,o=typeof r=="number"?this._$AC(e):(r.el===void 0&&(r.el=N.createElement(Me(r.h,r.h[0]),this.options)),r);if(this._$AH?._$AD===o)this._$AH.p(n);else{let s=new V(o,this),i=s.u(this.options);s.p(n),this.T(i),this._$AH=s}}_$AC(e){let n=je.get(e.strings);return n===void 0&&je.set(e.strings,n=new N(e)),n}k(e){ae(this._$AH)||(this._$AH=[],this._$AR());let n=this._$AH,r,o=0;for(let s of e)o===n.length?n.push(r=new t(this.O(O()),this.O(O()),this,this.options)):r=n[o],r._$AI(s),o++;o<n.length&&(this._$AR(r&&r._$AB.nextSibling,o),n.length=o)}_$AR(e=this._$AA.nextSibling,n){for(this._$AP?.(!1,!0,n);e!==this._$AB;){let r=Se(e).nextSibling;Se(e).remove(),e=r}}setConnected(e){this._$AM===void 0&&(this._$Cv=e,this._$AP?.(e))}},S=class{get tagName(){return this.element.tagName}get _$AU(){return this._$AM._$AU}constructor(e,n,r,o,s){this.type=1,this._$AH=l,this._$AN=void 0,this.element=e,this.name=n,this._$AM=o,this.options=s,r.length>2||r[0]!==""||r[1]!==""?(this._$AH=Array(r.length-1).fill(new String),this.strings=r):this._$AH=l}_$AI(e,n=this,r,o){let s=this.strings,i=!1;if(s===void 0)e=_(this,e,n,0),i=!M(e)||e!==this._$AH&&e!==m,i&&(this._$AH=e);else{let u=e,a,p;for(e=s[0],a=0;a<s.length-1;a++)p=_(this,u[r+a],n,a),p===m&&(p=this._$AH[a]),i||=!M(p)||p!==this._$AH[a],p===l?e=l:e!==l&&(e+=(p??"")+s[a+1]),this._$AH[a]=p}i&&!o&&this.j(e)}j(e){e===l?this.element.removeAttribute(this.name):this.element.setAttribute(this.name,e??"")}},W=class extends S{constructor(){super(...arguments),this.type=3}j(e){this.element[this.name]=e===l?void 0:e}},z=class extends S{constructor(){super(...arguments),this.type=4}j(e){this.element.toggleAttribute(this.name,!!e&&e!==l)}},q=class extends S{constructor(e,n,r,o,s){super(e,n,r,o,s),this.type=5}_$AI(e,n=this){if((e=_(this,e,n,0)??l)===m)return;let r=this._$AH,o=e===l&&r!==l||e.capture!==r.capture||e.once!==r.once||e.passive!==r.passive,s=e!==l&&(r===l||o);o&&this.element.removeEventListener(this.name,this,r),s&&this.element.addEventListener(this.name,this,e),this._$AH=e}handleEvent(e){typeof this._$AH=="function"?this._$AH.call(this.options?.host??this.element,e):this._$AH.handleEvent(e)}},G=class{constructor(e,n,r){this.element=e,this.type=6,this._$AN=void 0,this._$AM=n,this.options=r}get _$AU(){return this._$AM._$AU}_$AI(e){_(this,e)}},Fe={M:ie,P:y,A:le,C:1,L:Ne,R:V,D:Le,V:_,I:P,H:S,N:z,U:q,B:W,F:G},Ct=se.litHtmlPolyfillSupport;Ct?.(N,P),(se.litHtmlVersions??=[]).push("3.3.3");var Ie=(t,e,n)=>{let r=n?.renderBefore??e,o=r._$litPart$;if(o===void 0){let s=n?.renderBefore??null;r._$litPart$=o=new P(e.insertBefore(O(),s),s,void 0,n??{})}return o._$AI(t),o};var ue=globalThis,w=class extends x{constructor(){super(...arguments),this.renderOptions={host:this},this._$Do=void 0}createRenderRoot(){let e=super.createRenderRoot();return this.renderOptions.renderBefore??=e.firstChild,e}update(e){let n=this.render();this.hasUpdated||(this.renderOptions.isConnected=this.isConnected),super.update(e),this._$Do=Ie(n,this.renderRoot,this.renderOptions)}connectedCallback(){super.connectedCallback(),this._$Do?.setConnected(!0)}disconnectedCallback(){super.disconnectedCallback(),this._$Do?.setConnected(!1)}render(){return m}};w._$litElement$=!0,w.finalized=!0,ue.litElementHydrateSupport?.({LitElement:w});var Tt=ue.litElementPolyfillSupport;Tt?.({LitElement:w});(ue.litElementVersions??=[]).push("4.2.2");var R={ATTRIBUTE:1,CHILD:2,PROPERTY:3,BOOLEAN_ATTRIBUTE:4,EVENT:5,ELEMENT:6},He=t=>(...e)=>({_$litDirective$:t,values:e}),Y=class{constructor(e){}get _$AU(){return this._$AM._$AU}_$AT(e,n,r){this._$Ct=e,this._$AM=n,this._$Ci=r}_$AS(e,n){return this.update(e,n)}update(e,n){return this.render(...n)}};var{I:vn}=Fe;var Ue=t=>t.strings===void 0;var jt={},Be=(t,e=jt)=>t._$AH=e;var $=He(class extends Y{constructor(t){if(super(t),t.type!==R.PROPERTY&&t.type!==R.ATTRIBUTE&&t.type!==R.BOOLEAN_ATTRIBUTE)throw Error("The `live` directive is not allowed on child or event bindings");if(!Ue(t))throw Error("`live` bindings can only contain a single expression")}render(t){return t}update(t,[e]){if(e===m||e===l)return e;let n=t.element,r=t.name;if(t.type===R.PROPERTY){if(e===n[r])return m}else if(t.type===R.BOOLEAN_ATTRIBUTE){if(!!e===n.hasAttribute(r))return m}else if(t.type===R.ATTRIBUTE&&n.getAttribute(r)===e+"")return m;return Be(t),e}});import{api as ee,installed as yt,readLater as Zt}from"/m/ui/client.js";var Lt=new Set(["up","gone","unknown"]),ce=t=>typeof t=="object"&&t!==null&&!Array.isArray(t),J=t=>typeof t=="string",Q=t=>t===null||J(t);function De(t){if(!Array.isArray(t))return null;let e=[];for(let n of t){if(!ce(n)||!J(n.name)||!J(n.path))return null;e.push({name:n.name,path:n.path})}return e}function Ke(t){if(!ce(t)||!Array.isArray(t.roots)||!Q(t.note)||!Q(t.path)||!Q(t.root)||!Q(t.problem)||typeof t.more!="number")return null;let e=[];for(let o of t.roots){if(!ce(o)||!J(o.path)||!Lt.has(o.state))return null;e.push({path:o.path,state:o.state})}let n=De(t.crumbs),r=De(t.folders);return n===null||r===null?null:{roots:e,note:t.note,path:t.path,root:t.root,crumbs:n,folders:r,more:t.more,problem:t.problem}}function Ve(t){return t===null?"api/browse":`api/browse?path=${encodeURIComponent(t)}`}var Ot={up:"",gone:"isn't there",unknown:"can't be read"};function Mt(t,e){return e>0?`${e} more ${e===1?"folder isn't":"folders aren't"} shown. Type the path to reach one.`:t===0?"No folders here.":""}function We(t){return{roots:t.roots.length>1||t.roots.some(n=>n.state!=="up")?t.roots.map(n=>({path:n.path,words:Ot[n.state],current:n.path===t.root})):[],crumbs:t.crumbs,folders:t.folders,listLine:t.problem===null&&t.path!==null?Mt(t.folders.length,t.more):"",problem:t.problem,note:t.note,pick:t.problem===null?t.path:null}}var Ge="moxi-projects-changed";var Nt=new Set(["git","dir","refuse"]),E=t=>typeof t=="object"&&t!==null&&!Array.isArray(t),g=t=>typeof t=="string",ze=t=>t===null||g(t);var F=t=>Array.isArray(t)&&t.every(g),qe=(t,e)=>Array.isArray(t)&&t.every(e);function Ft(t){return E(t)&&g(t.key)&&g(t.root)&&g(t.kind)&&ze(t.lead)&&F(t.associated)&&F(t.agents)&&ze(t.notes_root)&&g(t.created)}function It(t){return E(t)&&g(t.name)&&g(t.doc)&&g(t.module)&&g(t.mint)&&Nt.has(t.mint)}function Ht(t){return E(t)&&g(t.module)&&g(t.reason)}var Ut=t=>({key:t.key,root:t.root,kind:t.kind,lead:t.lead,associated:[...t.associated],agents:[...t.agents],notes_root:t.notes_root,created:t.created});function Ye(t){return!E(t)||!qe(t.found,It)||!qe(t.broken,Ht)?null:{found:t.found.map(({name:e,doc:n,module:r,mint:o})=>({name:e,doc:n,module:r,mint:o})),broken:t.broken.map(({module:e,reason:n})=>({module:e,reason:n}))}}function Bt(t){return!E(t)||!Ft(t.project)||!F(t.notes)?null:{project:Ut(t.project),notes:[...t.notes]}}function Qe(t){let e=Bt(t);return e===null||!E(t)||!F(t.warnings)||!F(t.asked)?null:{...e,warnings:[...t.warnings],asked:[...t.asked]}}function I(t){if(!E(t))return null;for(let e of["refused","conflict","error"]){let n=t[e];if(g(n)&&n!=="")return n}return null}function Dt(t){return t===0?"no answer from the shell":t===200?"projects' page server sent an answer that can't be read":`projects' page server answered ${t}`}var Kt=t=>new Promise(e=>setTimeout(e,t)),Z=class{constructor(e,n,r,{wait:o=Kt}={}){this.value=null;this.failure=null;this.gone=!1;this.loading=!0;this.reading=!1;this.#e=null;this.#o=!1;this.#t=!1;this.#r=e,this.#i=n,this.#n=r,this.#s=o}#r;#i;#n;#s;#e;#o;#t;close(){this.#t=!0}refresh(){return this.#e?(this.#o=!0,this.#e):(this.reading=!0,this.#e=(async()=>{try{do this.#o=!1,await this.#l();while(this.#o&&!this.#t)}finally{this.#e=null,this.reading=!1,this.#t||this.#n()}})(),this.#e)}async#l(){let e=await this.#r();for(let r=0;e.status===503&&r<3&&!this.#t;r+=1){if(await this.#s(1e3),this.#t)return;e=await this.#r()}if(this.#t)return;this.loading=!1;let n=e.status===200?this.#i(e.data):null;n!==null?(this.value=n,this.failure=null,this.gone=!1):e.status===404?(this.gone=!0,this.failure=null):this.failure={status:e.status,why:Dt(e.status),said:I(e.data)}}};var pe="project";function et(t){return t.said??t.why}function he(t,e){return t.named===!0?{...t,root:e}:e.trim()===""?{...t,root:e,key:""}:{...t,root:e}}function tt(t,e){return t.named===!0?t:{...t,key:e.key??""}}function nt(t,e){return{...t,key:e,named:!0}}function rt(t,e){return e!==null&&e.taken===!0&&e.key!==null&&t.key.trim().toLowerCase()===e.key.toLowerCase()?"That name is taken.":t.named!==!0&&t.key!==""?"Taken from the folder. Change it if you like.":""}function ot(t,e){let n=X(t,e);return n===null||n.module==="projects"?null:"Leave it empty when the kind's module gives one."}function st(t,e){let n=(t?.found??[]).map(r=>r.name);return e&&n.includes(e)?e:n.includes(pe)?pe:n[0]??null}function X(t,e){return t?.found.find(n=>n.name===e)??null}function fe(t,e){let n=X(t,e);return n!==null&&n.mint!=="refuse"}function it(t,e){let n=X(t,e)?.mint;return n==="git"?"Makes the directory, with any missing parents, and runs git init in it.":n==="dir"?"Makes the directory, with any missing parents; no git.":null}function lt(t){return t.module==="projects"?t.name:`${t.name} (${t.module})`}function at(t){return(t?.broken??[]).map(({module:e,reason:n})=>`${e}: ${n}`)}function dt(t,{kinds:e,notes:n}){let r={key:t.key.trim()};return t.root!==""&&(r.root=t.root),t.kind!==""&&(r.kind=t.kind),t.lead.trim()!==""&&(r.lead=t.lead.trim()),n&&t.notesRoot!==""&&(r.notes_root=t.notesRoot),t.create&&fe(e,t.kind)&&(r.create=!0),r}var Je="No answer came back, so projects may have acted; the list has been read again.",Vt="The directory may exist now. Adding again refuses if the first add finished, and makes the project in an empty directory left behind if it did not.",Ze="projects' page server didn't get the request; nothing was done.";function Xe(t){if(typeof t!="object"||t===null)return null;let e=t.error;return typeof e=="string"?e:null}function ut(t,e,n){if(t===200){let r=n(e);return r!==null?{outcome:"done",value:r}:{outcome:"unknown",text:Je}}if(t>=400&&t<500)return{outcome:"refused",code:t,text:I(e)??`projects' page server refused it (${t})`};if(t===503)return Xe(e)==="stopping"?{outcome:"refused",code:t,text:Ze}:{outcome:"refused",code:t,text:"projects' page server was too busy to take it; try again"};if(t===502){let r=Xe(e);if(r==="start"||r==="unreachable")return{outcome:"refused",code:t,text:Ze}}return{outcome:"unknown",text:Je}}function ct(t){return`Warning: ${t}`}function pt(t){return`Not asked: ${t}`}function ht(t,e){if(t.outcome==="done"){let{project:n,notes:r,warnings:o,asked:s}=t.value,i={tone:"ok",lines:[`Added ${n.key} at ${n.root}.`,...r,...s.map(pt)]};return o.length?{...i,warnings:o.map(ct)}:i}return t.outcome==="refused"?{tone:"error",lines:[t.text]}:{tone:"warn",lines:e?[t.text,Vt]:[t.text]}}function ge(t){return{key:"",root:"",named:!1,kind:t,lead:"",notesRoot:"",create:!1}}var xe=250,Qt=t=>typeof t=="object"&&t!==null&&!Array.isArray(t),me=t=>t===null||typeof t=="string",be=t=>t===null||typeof t=="boolean",Jt=new Set(["root","inside","worktree",null]);function gt(t){return!Qt(t)||!me(t.path)||!be(t.exists)||!be(t.has_git)||!me(t.project)||!Jt.has(t.how)||!me(t.key)||!be(t.taken)?null:{path:t.path,exists:t.exists,has_git:t.has_git,project:t.project,how:t.how,key:t.key,taken:t.taken}}function mt(t){return`api/folder?path=${encodeURIComponent(t)}`}function bt(t,e){return t!==null&&t.typed===e?t.answer:null}var xt=T`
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
`;var wt="moxi-projects-add",Xt="moxi-projects-added",en="moxi-projects-add-cancel",tn=[xt,T`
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
`],ye=class extends w{constructor(){super(...arguments);this.cancelable=!1;this.form=ge("");this.moreOpen=!1;this.sending=!1;this.said=null;this.browseOpen=!1;this.browse=null;this.browseSaid=null;this.#r=0;this.#i=null;this.#n=null;this.#s=null;this.#e=null;this.#o=()=>{};this.#t=0;this.#l=()=>{document.visibilityState==="visible"&&this.#n?.refresh()};this.#g=()=>{if(this.browseOpen){this.#d();return}this.browseOpen=!0,this.browse=null,this.browseSaid=null,this.#a(null)};this.#b=n=>{n.key==="Escape"&&(n.preventDefault(),n.stopPropagation(),this.#d())};this.#x=n=>{let r=n.target.value;this.form=he(this.form,r),this.#c(r,xe)};this.#y=n=>{this.form=nt(this.form,n.target.value)};this.#w=()=>{this.dispatchEvent(new Event(en,{bubbles:!0,composed:!0}))};this.#$=async n=>{if(n.preventDefault(),this.sending)return;let r=this.#n?.value??null,o=dt(this.form,{kinds:r,notes:yt("notes")}),s=o.create===!0;this.sending=!0,this.said=null;try{let i=await ee("projects","api/add",o),u=ut(i.status,i.data,Qe);this.said=ht(u,s),u.outcome==="done"&&(this.#o(),this.#e=null,this.#s=null,this.form=ge(this.form.kind),this.moreOpen=!1,this.dispatchEvent(new CustomEvent(Xt,{bubbles:!0,composed:!0,detail:{project:u.value.project,hasNotices:u.value.warnings.length>0||u.value.asked.length>0}}))),u.outcome!=="refused"&&document.dispatchEvent(new Event(Ge))}finally{this.sending=!1}}}static{this.styles=tn}static{this.properties={cancelable:{type:Boolean},form:{state:!0},moreOpen:{state:!0},sending:{state:!0},said:{state:!0},browseOpen:{state:!0},browse:{state:!0},browseSaid:{state:!0}}}#r;#i;#n;#s;#e;#o;#t;#l;connectedCallback(){super.connectedCallback(),this.#t+=1,this.#i=this.getAttribute("kind")||null;let n=new Z(()=>ee("projects","api/kinds"),Ye,()=>{(this.form.kind===""||!n.value?.found.some(r=>r.name===this.form.kind))&&(this.form={...this.form,kind:st(n.value,this.#i)??""}),this.requestUpdate()});this.#n=n,n.refresh(),document.addEventListener("visibilitychange",this.#l)}disconnectedCallback(){super.disconnectedCallback(),this.#t+=1,this.#r+=1,this.#o(),this.#n?.close(),this.#n=null,document.removeEventListener("visibilitychange",this.#l)}focus(){this.renderRoot.querySelector('input[name="root"]')?.focus()}#c(n,r=xe){if(this.#o(),n.trim()===""){this.#e=null,this.#s=null;return}this.#e=n,this.#o=Zt(()=>this.#h(n),r)}async#h(n){let r=this.#t,o;try{o=await ee("projects",mt(n))}catch{o={status:0,data:null}}if(r!==this.#t||this.form.root!==n)return;this.#e=null;let s=o.status===200?gt(o.data):null;s!==null&&(this.#s={typed:n,answer:s},this.form=tt(this.form,s)),this.requestUpdate()}render(){let n=this.#n;if(n===null||n.gone)return l;let r=n.value,o=this.form,s=fe(r,o.kind),i=yt("notes"),u=at(r),a=n.loading?"loading":r===null?"failed":"up",p=bt(this.#s,o.root),h=rt(o,p),c=ot(r,o.kind),b=o.named!==!0&&this.#e!==null;return d`<form data-state=${a} @submit=${this.#$} aria-busy=${this.sending?"true":"false"}>
      <h2>Add a project</h2>
      ${a==="loading"?d`<div class="placeholder"></div>`:l}
      ${n.failure!==null?d`<p class="problem" data-line="failed">${et(n.failure)}</p>`:l}
      ${u.map(f=>d`<p class="broken" data-line="broken">${f}</p>`)}
      <div class="fd">
        <label class="lb" for="add-root">Its folder</label>
        ${s?d`<div class="two" role="radiogroup" aria-label="Folder choice" data-part="create">
          <label class=${o.create?"rad":"rad on"}>
            <input type="radio" name="mode" value="existing" .checked=${$(!o.create)}
              @change=${()=>this.#p(!1)}>
            <b>One I already have</b>
            <span class="sub">Type its path.</span>
          </label>
          <label class=${o.create?"rad on":"rad"}>
            <input type="radio" name="mode" value="new" .checked=${$(o.create)}
              @change=${()=>this.#p(!0)}>
            <b>A new folder</b>
            <span class="sub">${it(r,o.kind)}</span>
          </label>
        </div>`:l}
        <div class="pick">
          <input id="add-root" type="text" name="root" autocomplete="off" spellcheck="false"
            .value=${$(o.root)} @input=${this.#x}>
          <button type="button" data-action="browse" aria-expanded=${this.browseOpen?"true":"false"}
            aria-controls="add-browse" @click=${this.#g}>Browse</button>
        </div>
        ${this.browseOpen?this.#f():l}
        ${c!==null?d`<p class="dim" data-line="folder-hint">${c}</p>`:l}
      </div>
      <div class="fd">
        <label class="lb" for="add-key">Name</label>
        <input id="add-key" type="text" name="key" required autocomplete="off" spellcheck="false"
          .value=${$(o.key)} @input=${this.#y}>
        ${h!==""?d`<p class="dim" data-line="name">${h}</p>`:l}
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
          <select name="kind" .value=${$(o.kind)} @change=${this.#u("kind")} ?disabled=${r===null}>
            ${(r?.found??[]).map(f=>d`<option value=${f.name} title=${f.doc}
              ?selected=${f.name===o.kind}>${lt(f)}</option>`)}
          </select></label>
        <label class="fld"><span>Lead agent (optional)</span>
          <input type="text" name="lead" autocomplete="off" spellcheck="false"
            .value=${$(o.lead)} @input=${this.#u("lead")}></label>
        ${i?d`<label class="fld"><span>Notes folder (optional)</span>
          <input type="text" name="notes_root" autocomplete="off" spellcheck="false"
            .value=${$(o.notesRoot)} @input=${this.#u("notesRoot")}></label>`:l}
      </div>`:l}
      <div class="bar">
        ${this.cancelable?d`<button type="button" data-action="cancel" ?disabled=${this.sending}
          @click=${this.#w}>Cancel</button>`:l}
        <button type="submit" class="go" ?disabled=${this.sending||r===null||b}>Add project</button>
      </div>
      ${this.said?d`<div class="said ${this.said.tone}" data-line="said" data-tone=${this.said.tone}
        role="status">${this.said.lines.map(f=>d`<p>${f}</p>`)}</div>`:l}
      ${this.said?.warnings?.length?d`<div class="said warn" data-line="warning" role="status">
        ${this.said.warnings.map(f=>d`<p>${f}</p>`)}</div>`:l}
    </form>`}#f(){let n=this.browse===null?null:We(this.browse),r=n?.crumbs??[],o=r.length-1;return d`<div class="browse" id="add-browse" role="group" aria-label="Browse folders" data-part="browse"
      data-state=${n===null?this.browseSaid===null?"loading":"failed":"up"}
      @keydown=${this.#b}>
      ${n===null&&this.browseSaid===null?d`<p class="dim" data-line="reading">Reading…</p>`:l}
      ${n!==null&&n.roots.length?d`<div class="roots" data-part="roots" role="group" aria-label="Folders Browse lists">
        ${n.roots.map(s=>d`<button type="button" data-root=${s.path}
          aria-pressed=${s.current?"true":"false"} @click=${()=>this.#a(s.path)}>${s.path}${s.words!==""?d` <span class="dim">${s.words}</span>`:l}</button>`)}
      </div>`:l}
      ${r.length?d`<nav class="crumbs" aria-label="Folder path" data-part="crumbs">
        ${r.map((s,i)=>i===o?d`<span aria-current="location">${s.name}</span>`:d`<button type="button" data-path=${s.path} @click=${()=>this.#a(s.path)}>${s.name}</button>
            <span class="sep" aria-hidden="true">›</span>`)}
      </nav>`:l}
      ${n!==null&&n.folders.length?d`<ul aria-label="Folders" data-part="folders">
        ${n.folders.map(s=>d`<li><button type="button" data-folder=${s.path}
          @click=${()=>this.#a(s.path)}>${s.name}</button></li>`)}
      </ul>`:l}
      ${n!==null&&n.listLine!==""?d`<p class="dim" data-line="list">${n.listLine}</p>`:l}
      ${n?.problem?d`<p class="problem" data-line="problem" role="status">${n.problem}</p>`:l}
      ${this.browseSaid!==null?d`<p class="problem" data-line="refused" role="status">${this.browseSaid}</p>`:l}
      ${n?.note?d`<p class="dim" data-line="note">${n.note}</p>`:l}
      <div class="bar">
        <button type="button" data-action="browse-close" @click=${()=>this.#d()}>Close</button>
        ${n?.pick?d`<button type="button" class="go" data-action="use"
          @click=${s=>this.#m(s,n.pick)}>Use this folder</button>`:l}
      </div>
    </div>`}#g;async#a(n){let r=++this.#r,o;try{o=await ee("projects",Ve(n))}catch{o={status:0,data:null}}if(r!==this.#r||!this.browseOpen)return;let s=o.status===200?Ke(o.data):null;s!==null?(this.browse=s,this.browseSaid=null):this.browseSaid=o.status>=400&&o.status<500?I(o.data)??`projects' page server refused it (${o.status})`:"Browse couldn't read the folders right now.",await this.updateComplete;let i=this.renderRoot.querySelector('[data-part="browse"]');(i?.querySelector('[data-part="folders"] button')??i?.querySelector('[data-action="use"]')??i?.querySelector("button"))?.focus()}#d(){this.#r+=1,this.browseOpen=!1,this.updateComplete.then(()=>{this.renderRoot.querySelector('[data-action="browse"]')?.focus()})}#m(n,r){n.preventDefault(),this.form={...he(this.form,r),create:!1},this.#c(r,0),this.#d()}#b;#x;#y;#u(n){return r=>{let o=r.target.value;this.form={...this.form,[n]:o}}}#p(n){this.form={...this.form,create:n}}#w;#$};customElements.get(wt)||customElements.define(wt,ye);export{Xt as ADDED_EVENT,en as CANCEL_EVENT,ye as ProjectsAdd};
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
