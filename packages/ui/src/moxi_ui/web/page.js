var Ne=globalThis,Oe=Ne.ShadowRoot&&(Ne.ShadyCSS===void 0||Ne.ShadyCSS.nativeShadow)&&"adoptedStyleSheets"in Document.prototype&&"replace"in CSSStyleSheet.prototype,ft=Symbol(),wn=new WeakMap,ue=class{constructor(i,e,t){if(this._$cssResult$=!0,t!==ft)throw Error("CSSResult is not constructable. Use `unsafeCSS` or `css` instead.");this.cssText=i,this.t=e}get styleSheet(){let i=this.o,e=this.t;if(Oe&&i===void 0){let t=e!==void 0&&e.length===1;t&&(i=wn.get(e)),i===void 0&&((this.o=i=new CSSStyleSheet).replaceSync(this.cssText),t&&wn.set(e,i))}return i}toString(){return this.cssText}},de=n=>new ue(typeof n=="string"?n:n+"",void 0,ft),k=(n,...i)=>{let e=n.length===1?n[0]:i.reduce((t,s,o)=>t+(r=>{if(r._$cssResult$===!0)return r.cssText;if(typeof r=="number")return r;throw Error("Value passed to 'css' function must be a 'css' function result: "+r+". Use 'unsafeCSS' to pass non-literal values, but take care to ensure page security.")})(s)+n[o+1],n[0]);return new ue(e,n,ft)},vn=(n,i)=>{if(Oe)n.adoptedStyleSheets=i.map(e=>e instanceof CSSStyleSheet?e:e.styleSheet);else for(let e of i){let t=document.createElement("style"),s=Ne.litNonce;s!==void 0&&t.setAttribute("nonce",s),t.textContent=e.cssText,n.appendChild(t)}},gt=Oe?n=>n:n=>n instanceof CSSStyleSheet?(i=>{let e="";for(let t of i.cssRules)e+=t.cssText;return de(e)})(n):n;var{is:bo,defineProperty:wo,getOwnPropertyDescriptor:vo,getOwnPropertyNames:yo,getOwnPropertySymbols:$o,getPrototypeOf:ko}=Object,Pe=globalThis,yn=Pe.trustedTypes,So=yn?yn.emptyScript:"",Eo=Pe.reactiveElementPolyfillSupport,ce=(n,i)=>n,xt={toAttribute(n,i){switch(i){case Boolean:n=n?So:null;break;case Object:case Array:n=n==null?n:JSON.stringify(n)}return n},fromAttribute(n,i){let e=n;switch(i){case Boolean:e=n!==null;break;case Number:e=n===null?null:Number(n);break;case Object:case Array:try{e=JSON.parse(n)}catch{e=null}}return e}},kn=(n,i)=>!bo(n,i),$n={attribute:!0,type:String,converter:xt,reflect:!1,useDefault:!1,hasChanged:kn};Symbol.metadata??=Symbol("metadata"),Pe.litPropertyMetadata??=new WeakMap;var C=class extends HTMLElement{static addInitializer(i){this._$Ei(),(this.l??=[]).push(i)}static get observedAttributes(){return this.finalize(),this._$Eh&&[...this._$Eh.keys()]}static createProperty(i,e=$n){if(e.state&&(e.attribute=!1),this._$Ei(),this.prototype.hasOwnProperty(i)&&((e=Object.create(e)).wrapped=!0),this.elementProperties.set(i,e),!e.noAccessor){let t=Symbol(),s=this.getPropertyDescriptor(i,t,e);s!==void 0&&wo(this.prototype,i,s)}}static getPropertyDescriptor(i,e,t){let{get:s,set:o}=vo(this.prototype,i)??{get(){return this[e]},set(r){this[e]=r}};return{get:s,set(r){let a=s?.call(this);o?.call(this,r),this.requestUpdate(i,a,t)},configurable:!0,enumerable:!0}}static getPropertyOptions(i){return this.elementProperties.get(i)??$n}static _$Ei(){if(this.hasOwnProperty(ce("elementProperties")))return;let i=ko(this);i.finalize(),i.l!==void 0&&(this.l=[...i.l]),this.elementProperties=new Map(i.elementProperties)}static finalize(){if(this.hasOwnProperty(ce("finalized")))return;if(this.finalized=!0,this._$Ei(),this.hasOwnProperty(ce("properties"))){let e=this.properties,t=[...yo(e),...$o(e)];for(let s of t)this.createProperty(s,e[s])}let i=this[Symbol.metadata];if(i!==null){let e=litPropertyMetadata.get(i);if(e!==void 0)for(let[t,s]of e)this.elementProperties.set(t,s)}this._$Eh=new Map;for(let[e,t]of this.elementProperties){let s=this._$Eu(e,t);s!==void 0&&this._$Eh.set(s,e)}this.elementStyles=this.finalizeStyles(this.styles)}static finalizeStyles(i){let e=[];if(Array.isArray(i)){let t=new Set(i.flat(1/0).reverse());for(let s of t)e.unshift(gt(s))}else i!==void 0&&e.push(gt(i));return e}static _$Eu(i,e){let t=e.attribute;return t===!1?void 0:typeof t=="string"?t:typeof i=="string"?i.toLowerCase():void 0}constructor(){super(),this._$Ep=void 0,this.isUpdatePending=!1,this.hasUpdated=!1,this._$Em=null,this._$Ev()}_$Ev(){this._$ES=new Promise(i=>this.enableUpdating=i),this._$AL=new Map,this._$E_(),this.requestUpdate(),this.constructor.l?.forEach(i=>i(this))}addController(i){(this._$EO??=new Set).add(i),this.renderRoot!==void 0&&this.isConnected&&i.hostConnected?.()}removeController(i){this._$EO?.delete(i)}_$E_(){let i=new Map,e=this.constructor.elementProperties;for(let t of e.keys())this.hasOwnProperty(t)&&(i.set(t,this[t]),delete this[t]);i.size>0&&(this._$Ep=i)}createRenderRoot(){let i=this.shadowRoot??this.attachShadow(this.constructor.shadowRootOptions);return vn(i,this.constructor.elementStyles),i}connectedCallback(){this.renderRoot??=this.createRenderRoot(),this.enableUpdating(!0),this._$EO?.forEach(i=>i.hostConnected?.())}enableUpdating(i){}disconnectedCallback(){this._$EO?.forEach(i=>i.hostDisconnected?.())}attributeChangedCallback(i,e,t){this._$AK(i,t)}_$ET(i,e){let t=this.constructor.elementProperties.get(i),s=this.constructor._$Eu(i,t);if(s!==void 0&&t.reflect===!0){let o=(t.converter?.toAttribute!==void 0?t.converter:xt).toAttribute(e,t.type);this._$Em=i,o==null?this.removeAttribute(s):this.setAttribute(s,o),this._$Em=null}}_$AK(i,e){let t=this.constructor,s=t._$Eh.get(i);if(s!==void 0&&this._$Em!==s){let o=t.getPropertyOptions(s),r=typeof o.converter=="function"?{fromAttribute:o.converter}:o.converter?.fromAttribute!==void 0?o.converter:xt;this._$Em=s;let a=r.fromAttribute(e,o.type);this[s]=a??this._$Ej?.get(s)??a,this._$Em=null}}requestUpdate(i,e,t,s=!1,o){if(i!==void 0){let r=this.constructor;if(s===!1&&(o=this[i]),t??=r.getPropertyOptions(i),!((t.hasChanged??kn)(o,e)||t.useDefault&&t.reflect&&o===this._$Ej?.get(i)&&!this.hasAttribute(r._$Eu(i,t))))return;this.C(i,e,t)}this.isUpdatePending===!1&&(this._$ES=this._$EP())}C(i,e,{useDefault:t,reflect:s,wrapped:o},r){t&&!(this._$Ej??=new Map).has(i)&&(this._$Ej.set(i,r??e??this[i]),o!==!0||r!==void 0)||(this._$AL.has(i)||(this.hasUpdated||t||(e=void 0),this._$AL.set(i,e)),s===!0&&this._$Em!==i&&(this._$Eq??=new Set).add(i))}async _$EP(){this.isUpdatePending=!0;try{await this._$ES}catch(e){Promise.reject(e)}let i=this.scheduleUpdate();return i!=null&&await i,!this.isUpdatePending}scheduleUpdate(){return this.performUpdate()}performUpdate(){if(!this.isUpdatePending)return;if(!this.hasUpdated){if(this.renderRoot??=this.createRenderRoot(),this._$Ep){for(let[s,o]of this._$Ep)this[s]=o;this._$Ep=void 0}let t=this.constructor.elementProperties;if(t.size>0)for(let[s,o]of t){let{wrapped:r}=o,a=this[s];r!==!0||this._$AL.has(s)||a===void 0||this.C(s,void 0,o,a)}}let i=!1,e=this._$AL;try{i=this.shouldUpdate(e),i?(this.willUpdate(e),this._$EO?.forEach(t=>t.hostUpdate?.()),this.update(e)):this._$EM()}catch(t){throw i=!1,this._$EM(),t}i&&this._$AE(e)}willUpdate(i){}_$AE(i){this._$EO?.forEach(e=>e.hostUpdated?.()),this.hasUpdated||(this.hasUpdated=!0,this.firstUpdated(i)),this.updated(i)}_$EM(){this._$AL=new Map,this.isUpdatePending=!1}get updateComplete(){return this.getUpdateComplete()}getUpdateComplete(){return this._$ES}shouldUpdate(i){return!0}update(i){this._$Eq&&=this._$Eq.forEach(e=>this._$ET(e,this[e])),this._$EM()}updated(i){}firstUpdated(i){}};C.elementStyles=[],C.shadowRootOptions={mode:"open"},C[ce("elementProperties")]=new Map,C[ce("finalized")]=new Map,Eo?.({ReactiveElement:C}),(Pe.reactiveElementVersions??=[]).push("2.1.2");var wt=globalThis,Sn=n=>n,Le=wt.trustedTypes,En=Le?Le.createPolicy("lit-html",{createHTML:n=>n}):void 0,vt="$lit$",M=`lit$${Math.random().toFixed(9).slice(2)}$`,yt="?"+M,Ao=`<${yt}>`,W=document,he=()=>W.createComment(""),me=n=>n===null||typeof n!="object"&&typeof n!="function",$t=Array.isArray,Mn=n=>$t(n)||typeof n?.[Symbol.iterator]=="function",bt=`[ 	
\f\r]`,pe=/<(?:(!--|\/[^a-zA-Z])|(\/?[a-zA-Z][^>\s]*)|(\/?$))/g,An=/-->/g,_n=/>/g,j=RegExp(`>|${bt}(?:([^\\s"'>=/]+)(${bt}*=${bt}*(?:[^ 	
\f\r"'\`<>=]|("|')|))|$)`,"g"),Tn=/'/g,Rn=/"/g,Nn=/^(?:script|style|textarea|title)$/i,kt=n=>(i,...e)=>({_$litType$:n,strings:i,values:e}),d=kt(1),Ea=kt(2),Aa=kt(3),$=Symbol.for("lit-noChange"),h=Symbol.for("lit-nothing"),Cn=new WeakMap,K=W.createTreeWalker(W,129);function On(n,i){if(!$t(n)||!n.hasOwnProperty("raw"))throw Error("invalid template strings array");return En!==void 0?En.createHTML(i):i}var Pn=(n,i)=>{let e=n.length-1,t=[],s,o=i===2?"<svg>":i===3?"<math>":"",r=pe;for(let a=0;a<e;a++){let l=n[a],u,p,c=-1,m=0;for(;m<l.length&&(r.lastIndex=m,p=r.exec(l),p!==null);)m=r.lastIndex,r===pe?p[1]==="!--"?r=An:p[1]!==void 0?r=_n:p[2]!==void 0?(Nn.test(p[2])&&(s=RegExp("</"+p[2],"g")),r=j):p[3]!==void 0&&(r=j):r===j?p[0]===">"?(r=s??pe,c=-1):p[1]===void 0?c=-2:(c=r.lastIndex-p[2].length,u=p[1],r=p[3]===void 0?j:p[3]==='"'?Rn:Tn):r===Rn||r===Tn?r=j:r===An||r===_n?r=pe:(r=j,s=void 0);let f=r===j&&n[a+1].startsWith("/>")?" ":"";o+=r===pe?l+Ao:c>=0?(t.push(u),l.slice(0,c)+vt+l.slice(c)+M+f):l+M+(c===-2?a:f)}return[On(n,o+(n[e]||"<?>")+(i===2?"</svg>":i===3?"</math>":"")),t]},fe=class n{constructor({strings:i,_$litType$:e},t){let s;this.parts=[];let o=0,r=0,a=i.length-1,l=this.parts,[u,p]=Pn(i,e);if(this.el=n.createElement(u,t),K.currentNode=this.el.content,e===2||e===3){let c=this.el.content.firstChild;c.replaceWith(...c.childNodes)}for(;(s=K.nextNode())!==null&&l.length<a;){if(s.nodeType===1){if(s.hasAttributes())for(let c of s.getAttributeNames())if(c.endsWith(vt)){let m=p[r++],f=s.getAttribute(c).split(M),x=/([.?@])?(.*)/.exec(m);l.push({type:1,index:o,name:x[2],strings:f,ctor:x[1]==="."?He:x[1]==="?"?Fe:x[1]==="@"?De:V}),s.removeAttribute(c)}else c.startsWith(M)&&(l.push({type:6,index:o}),s.removeAttribute(c));if(Nn.test(s.tagName)){let c=s.textContent.split(M),m=c.length-1;if(m>0){s.textContent=Le?Le.emptyScript:"";for(let f=0;f<m;f++)s.append(c[f],he()),K.nextNode(),l.push({type:2,index:++o});s.append(c[m],he())}}}else if(s.nodeType===8)if(s.data===yt)l.push({type:2,index:o});else{let c=-1;for(;(c=s.data.indexOf(M,c+1))!==-1;)l.push({type:7,index:o}),c+=M.length-1}o++}}static createElement(i,e){let t=W.createElement("template");return t.innerHTML=i,t}};function q(n,i,e=n,t){if(i===$)return i;let s=t!==void 0?e._$Co?.[t]:e._$Cl,o=me(i)?void 0:i._$litDirective$;return s?.constructor!==o&&(s?._$AO?.(!1),o===void 0?s=void 0:(s=new o(n),s._$AT(n,e,t)),t!==void 0?(e._$Co??=[])[t]=s:e._$Cl=s),s!==void 0&&(i=q(n,s._$AS(n,i.values),s,t)),i}var Ie=class{constructor(i,e){this._$AV=[],this._$AN=void 0,this._$AD=i,this._$AM=e}get parentNode(){return this._$AM.parentNode}get _$AU(){return this._$AM._$AU}u(i){let{el:{content:e},parts:t}=this._$AD,s=(i?.creationScope??W).importNode(e,!0);K.currentNode=s;let o=K.nextNode(),r=0,a=0,l=t[0];for(;l!==void 0;){if(r===l.index){let u;l.type===2?u=new ee(o,o.nextSibling,this,i):l.type===1?u=new l.ctor(o,l.name,l.strings,this,i):l.type===6&&(u=new Ue(o,this,i)),this._$AV.push(u),l=t[++a]}r!==l?.index&&(o=K.nextNode(),r++)}return K.currentNode=W,s}p(i){let e=0;for(let t of this._$AV)t!==void 0&&(t.strings!==void 0?(t._$AI(i,t,e),e+=t.strings.length-2):t._$AI(i[e])),e++}},ee=class n{get _$AU(){return this._$AM?._$AU??this._$Cv}constructor(i,e,t,s){this.type=2,this._$AH=h,this._$AN=void 0,this._$AA=i,this._$AB=e,this._$AM=t,this.options=s,this._$Cv=s?.isConnected??!0}get parentNode(){let i=this._$AA.parentNode,e=this._$AM;return e!==void 0&&i?.nodeType===11&&(i=e.parentNode),i}get startNode(){return this._$AA}get endNode(){return this._$AB}_$AI(i,e=this){i=q(this,i,e),me(i)?i===h||i==null||i===""?(this._$AH!==h&&this._$AR(),this._$AH=h):i!==this._$AH&&i!==$&&this._(i):i._$litType$!==void 0?this.$(i):i.nodeType!==void 0?this.T(i):Mn(i)?this.k(i):this._(i)}O(i){return this._$AA.parentNode.insertBefore(i,this._$AB)}T(i){this._$AH!==i&&(this._$AR(),this._$AH=this.O(i))}_(i){this._$AH!==h&&me(this._$AH)?this._$AA.nextSibling.data=i:this.T(W.createTextNode(i)),this._$AH=i}$(i){let{values:e,_$litType$:t}=i,s=typeof t=="number"?this._$AC(i):(t.el===void 0&&(t.el=fe.createElement(On(t.h,t.h[0]),this.options)),t);if(this._$AH?._$AD===s)this._$AH.p(e);else{let o=new Ie(s,this),r=o.u(this.options);o.p(e),this.T(r),this._$AH=o}}_$AC(i){let e=Cn.get(i.strings);return e===void 0&&Cn.set(i.strings,e=new fe(i)),e}k(i){$t(this._$AH)||(this._$AH=[],this._$AR());let e=this._$AH,t,s=0;for(let o of i)s===e.length?e.push(t=new n(this.O(he()),this.O(he()),this,this.options)):t=e[s],t._$AI(o),s++;s<e.length&&(this._$AR(t&&t._$AB.nextSibling,s),e.length=s)}_$AR(i=this._$AA.nextSibling,e){for(this._$AP?.(!1,!0,e);i!==this._$AB;){let t=Sn(i).nextSibling;Sn(i).remove(),i=t}}setConnected(i){this._$AM===void 0&&(this._$Cv=i,this._$AP?.(i))}},V=class{get tagName(){return this.element.tagName}get _$AU(){return this._$AM._$AU}constructor(i,e,t,s,o){this.type=1,this._$AH=h,this._$AN=void 0,this.element=i,this.name=e,this._$AM=s,this.options=o,t.length>2||t[0]!==""||t[1]!==""?(this._$AH=Array(t.length-1).fill(new String),this.strings=t):this._$AH=h}_$AI(i,e=this,t,s){let o=this.strings,r=!1;if(o===void 0)i=q(this,i,e,0),r=!me(i)||i!==this._$AH&&i!==$,r&&(this._$AH=i);else{let a=i,l,u;for(i=o[0],l=0;l<o.length-1;l++)u=q(this,a[t+l],e,l),u===$&&(u=this._$AH[l]),r||=!me(u)||u!==this._$AH[l],u===h?i=h:i!==h&&(i+=(u??"")+o[l+1]),this._$AH[l]=u}r&&!s&&this.j(i)}j(i){i===h?this.element.removeAttribute(this.name):this.element.setAttribute(this.name,i??"")}},He=class extends V{constructor(){super(...arguments),this.type=3}j(i){this.element[this.name]=i===h?void 0:i}},Fe=class extends V{constructor(){super(...arguments),this.type=4}j(i){this.element.toggleAttribute(this.name,!!i&&i!==h)}},De=class extends V{constructor(i,e,t,s,o){super(i,e,t,s,o),this.type=5}_$AI(i,e=this){if((i=q(this,i,e,0)??h)===$)return;let t=this._$AH,s=i===h&&t!==h||i.capture!==t.capture||i.once!==t.once||i.passive!==t.passive,o=i!==h&&(t===h||s);s&&this.element.removeEventListener(this.name,this,t),o&&this.element.addEventListener(this.name,this,i),this._$AH=i}handleEvent(i){typeof this._$AH=="function"?this._$AH.call(this.options?.host??this.element,i):this._$AH.handleEvent(i)}},Ue=class{constructor(i,e,t){this.element=i,this.type=6,this._$AN=void 0,this._$AM=e,this.options=t}get _$AU(){return this._$AM._$AU}_$AI(i){q(this,i)}},Ln={M:vt,P:M,A:yt,C:1,L:Pn,R:Ie,D:Mn,V:q,I:ee,H:V,N:Fe,U:De,B:He,F:Ue},_o=wt.litHtmlPolyfillSupport;_o?.(fe,ee),(wt.litHtmlVersions??=[]).push("3.3.3");var In=(n,i,e)=>{let t=e?.renderBefore??i,s=t._$litPart$;if(s===void 0){let o=e?.renderBefore??null;t._$litPart$=s=new ee(i.insertBefore(he(),o),o,void 0,e??{})}return s._$AI(n),s};var St=globalThis,v=class extends C{constructor(){super(...arguments),this.renderOptions={host:this},this._$Do=void 0}createRenderRoot(){let i=super.createRenderRoot();return this.renderOptions.renderBefore??=i.firstChild,i}update(i){let e=this.render();this.hasUpdated||(this.renderOptions.isConnected=this.isConnected),super.update(i),this._$Do=In(e,this.renderRoot,this.renderOptions)}connectedCallback(){super.connectedCallback(),this._$Do?.setConnected(!0)}disconnectedCallback(){super.disconnectedCallback(),this._$Do?.setConnected(!1)}render(){return $}};v._$litElement$=!0,v.finalized=!0,St.litElementHydrateSupport?.({LitElement:v});var To=St.litElementPolyfillSupport;To?.({LitElement:v});(St.litElementVersions??=[]).push("4.2.2");import{gateway as ba,navigate as wa}from"/m/ui/client.js";var A={ATTRIBUTE:1,CHILD:2,PROPERTY:3,BOOLEAN_ATTRIBUTE:4,EVENT:5,ELEMENT:6},B=n=>(...i)=>({_$litDirective$:n,values:i}),H=class{constructor(i){}get _$AU(){return this._$AM._$AU}_$AT(i,e,t){this._$Ct=i,this._$AM=e,this._$Ci=t}_$AS(i,e){return this.update(i,e)}update(i,e){return this.render(...e)}};var{I:Ro}=Ln,Hn=n=>n;var ze=n=>n.strings===void 0,Fn=()=>document.createComment(""),te=(n,i,e)=>{let t=n._$AA.parentNode,s=i===void 0?n._$AB:i._$AA;if(e===void 0){let o=t.insertBefore(Fn(),s),r=t.insertBefore(Fn(),s);e=new Ro(o,r,n,n.options)}else{let o=e._$AB.nextSibling,r=e._$AM,a=r!==n;if(a){let l;e._$AQ?.(n),e._$AM=n,e._$AP!==void 0&&(l=n._$AU)!==r._$AU&&e._$AP(l)}if(o!==s||a){let l=e._$AA;for(;l!==o;){let u=Hn(l).nextSibling;Hn(t).insertBefore(l,s),l=u}}}return e},F=(n,i,e=n)=>(n._$AI(i,e),n),Co={},je=(n,i=Co)=>n._$AH=i,Dn=n=>n._$AH,Ke=n=>{n._$AR(),n._$AA.remove()};var Un=(n,i,e)=>{let t=new Map;for(let s=i;s<=e;s++)t.set(n[s],s);return t},We=B(class extends H{constructor(n){if(super(n),n.type!==A.CHILD)throw Error("repeat() can only be used in text expressions")}dt(n,i,e){let t;e===void 0?e=i:i!==void 0&&(t=i);let s=[],o=[],r=0;for(let a of n)s[r]=t?t(a,r):r,o[r]=e(a,r),r++;return{values:o,keys:s}}render(n,i,e){return this.dt(n,i,e).values}update(n,[i,e,t]){let s=Dn(n),{values:o,keys:r}=this.dt(i,e,t);if(!Array.isArray(s))return this.ut=r,o;let a=this.ut??=[],l=[],u,p,c=0,m=s.length-1,f=0,x=o.length-1;for(;c<=m&&f<=x;)if(s[c]===null)c++;else if(s[m]===null)m--;else if(a[c]===r[f])l[f]=F(s[c],o[f]),c++,f++;else if(a[m]===r[x])l[x]=F(s[m],o[x]),m--,x--;else if(a[c]===r[x])l[x]=F(s[c],o[x]),te(n,l[x+1],s[c]),c++,x--;else if(a[m]===r[f])l[f]=F(s[m],o[f]),te(n,s[c],s[m]),m--,f++;else if(u===void 0&&(u=Un(r,f,x),p=Un(a,c,m)),u.has(a[c]))if(u.has(a[m])){let g=p.get(r[f]),b=g!==void 0?s[g]:null;if(b===null){let E=te(n,s[c]);F(E,o[f]),l[f]=E}else l[f]=F(b,o[f]),te(n,s[c],b),s[g]=null;f++}else Ke(s[m]),m--;else Ke(s[c]),c++;for(;f<=x;){let g=te(n,l[x+1]);F(g,o[f]),l[f++]=g}for(;c<=m;){let g=s[c++];g!==null&&Ke(g)}return this.ut=r,je(n,l),$}});import{components as Pt,gateway as Ge,installed as Je,navigate as Ko,place as Wo,subscribe as qo}from"/m/ui/client.js";import{navigate as Ho}from"/m/ui/client.js";function xe(n){return typeof n=="string"&&n.trim()!==""&&!/[\r\n]/.test(n)}function ge(n){return typeof n=="number"&&Number.isFinite(n)}function N(n){return typeof n=="string"&&n!==""?n:null}function Et(n){if(typeof n!="string"||n==="")return null;try{let{protocol:i}=new URL(n,"http://home.invalid/");return i==="http:"||i==="https:"?n:null}catch{return null}}function Mo(n,i){if(i===0||!Array.isArray(n))return[];let e=[],t=new Set;for(let s of n){if(typeof s!="object"||s===null)continue;let{key:o,title:r,words:a}=s;if(typeof o!="string"||o===""||t.has(o)||!xe(r)||N(a)===null)continue;let l=s;t.add(o),e.push({key:o,title:r,words:a,needs:ge(l.needs)&&l.needs>0?l.needs:i,harness:N(l.harness),harness_label:N(l.harness_label),model:N(l.model),detail:N(l.detail),href:Et(l.href)})}return e}function zn(n){if(!Array.isArray(n))return[];let i=[];for(let e of n){if(i.length===6)break;if(typeof e!="object"||e===null)continue;let t=e;if(!xe(t.label)||!ge(t.value))continue;let s=ge(t.max)&&t.max>0?t.max:null;i.push({label:t.label,value:t.value,unit:N(t.unit),max:s,tick:s!==null&&ge(t.tick)?t.tick:null,harness:N(t.harness),harness_label:N(t.harness_label)})}return i}function jn(n){if(typeof n!="object"||n===null)return null;let i=n;if(!Array.isArray(i.parts))return null;let e=[];for(let r of i.parts)typeof r?.text!="string"||r.text===""||e.push({text:r.text,heavy:r.heavy===!0});let t=ge(i.needs)&&i.needs>0?i.needs:0,s=i.opens===!0,o=s&&i.open===!0;return{parts:e,time:typeof i.time=="string"?i.time:"",needs:t,opens:s,open:o,bare:o&&i.bare===!0,items:Mo(i.items,t),figures:zn(i.figures),also:No(i.also),unread:i.unread===!0}}function No(n){if(typeof n!="object"||n===null)return null;let{text:i,href:e}=n,t=Et(e);return xe(i)&&t!==null?{text:i,href:t}:null}function At(n){let i=n.filter(t=>t.report!==null),e=t=>t.report?.needs||1/0;return i.map((t,s)=>({entry:t,at:s})).sort((t,s)=>{let[o,r]=[e(t.entry),e(s.entry)];return(o===r?0:o<r?-1:1)||t.entry.order-s.entry.order||t.at-s.at}).map(t=>t.entry)}function Kn(n){return[...At(n),...n.filter(i=>i.report===null)]}function Wn(n){return n.some(i=>(i.report?.needs??0)>0)}function qn(n){return n.opens?n.open?"held":"toggle":"link"}function qe(n,i){return n===null||!n.opens?!1:n.open||i}var Vn=1100,Oo=680;var Po=Oo/2,Bn=560;function _t(n){if(typeof n!="object"||n===null)return 0;let i=n.width;return typeof i=="number"&&Number.isFinite(i)&&i>0?i:0}function Gn(n,i=Po){return n>0?`calc(50% - ${i+n/2}px)`:""}var Tt=40;function Jn(n){if(typeof n!="object"||n===null)return null;let i=n.facts;if(!Array.isArray(i))return null;let e=[],t=new Set;for(let s of i){if(typeof s!="object"||s===null)continue;let{key:o,name:r,mark:a,words:l,figures:u,work:p,since:c}=s;if(typeof o!="string"||o===""||t.has(o))continue;let m={key:o};xe(r)&&(m.name=r),(a==="working"||a==="idle")&&(m.mark=a),N(l)!==null&&(m.words=l);let f=zn(u);if(f.length>0&&(m.figures=f),typeof p=="object"&&p!==null){let{text:x,href:g}=p,b=Et(g);xe(x)&&(m.work=b===null?{text:x}:{text:x,href:b})}typeof c=="string"&&Number.isFinite(Date.parse(c))&&(m.since=c),Object.keys(m).length!==1&&(t.add(o),e.push(m))}return e}function Xn(n,i,e){let t=new Map,s=r=>{let a=t.get(r);return a===void 0&&t.set(r,a={}),a},o=n.map((r,a)=>({source:r,place:a})).filter(r=>r.source.about.includes(i)).sort((r,a)=>r.source.order-a.source.order||r.place-a.place);for(let{source:r}of o)for(let{key:a,...l}of r.facts??[]){let u=s(a);l.name!==void 0&&u.name===void 0&&(u.name=l.name),l.mark!==void 0&&u.mark===void 0&&(u.mark=l.mark),l.words!==void 0&&u.words===void 0&&(u.words=l.words),l.figures!==void 0&&u.figures===void 0&&(u.figures=[...l.figures]),l.work!==void 0&&u.work===void 0&&(u.work=l.work),l.since!==void 0&&u.since===void 0&&(u.since=l.since)}if(i==="harness")for(let r of e){for(let a of r?.figures??[]){if(a.harness===null)continue;let l=s(a.harness);(l.figures??=[]).push(a)}for(let a of r?.items??[])a.harness===null||a.needs<Tt||(s(a.harness).notes??=[]).push(a)}return Object.assign(Object.create(null),Object.fromEntries(t))}var Zn=30,Rt=10;function Qn(n){return n.parts.map(i=>i.text).join("").trim()}function Yn(n){return n>0&&n<Zn}function Ct(n){return n>=Zn&&n<Tt}function Lo(n){let i=n.report;if(i===null)return[];if(i.items.length>0)return i.items.filter(t=>Yn(t.needs));if(!Yn(i.needs))return[];let e=Qn(i);return e===""?[]:[{key:"line",title:n.title,words:e,needs:i.needs,harness:null,harness_label:null,model:null,detail:null,href:n.page}]}function Io(n){let i=n.parts.filter(e=>e.heavy);return i.length>0?i.map(e=>e.text).join(" ").trim():Qn(n)}function ei(n){let i=n.map((u,p)=>({sender:u,at:p})).sort((u,p)=>u.sender.order-p.sender.order||u.at-p.at).map(u=>u.sender),e=0,t=[],s=[],o=[],r=[],a=[];for(let u of i){let p=u.report;if((u.failed||p?.unread)&&a.push(u.title),p===null)continue;if(u.tools)for(let m of p.figures)m.max===null&&(m.harness!==null?e+=m.value:m.value!==0&&t.push(`${m.value} ${m.label}`));let c=Lo(u);if(c.length>0&&s.push({key:u.key,title:u.title,page:u.page,items:c}),Ct(p.needs)){let m=Io(p);m!==""&&o.push({key:u.key,words:m,opens:p.opens&&!u.section,page:u.page})}p.also!==null&&r.push(p.also)}let l=s.reduce((u,p)=>u+p.items.length,0);return{running:e,jobs:t.join(", "),needs:l,groups:s,failing:o,also:r,unread:a}}function ti(n){return n<=0?"":n===1?"1 needs you":`${n} need you`}function ni(n){return n>0?`${n} running`:"Nothing running"}function ii(n){return n.running===0&&n.needs===0&&n.jobs===""&&n.failing.length===0&&n.unread.length===0}function si(n){return n.length===0?"":`couldn't read ${n.join(", ")}`}function oi(n,i){return i||n.items.length<=Rt?{items:n.items,left:0}:{items:n.items.slice(0,Rt),left:n.items.length-Rt}}var ri="moxi-ui-home-count",Fo="moxi-home-failing",Do=/^\/m\/([a-z0-9]+(?:-[a-z0-9]+)*)\/([^?#]*)$/;function be(n){if(n.button!==0||n.metaKey||n.ctrlKey||n.shiftKey||n.altKey)return;let i=n.currentTarget.getAttribute("href")??"",e=Do.exec(i);e!==null&&(n.preventDefault(),Ho(e[1],e[2]))}var Mt=class extends v{constructor(){super(...arguments);this.count=null;this.showing=null;this.expanded=!1;this.more=new Set}static{this.styles=k`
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
  `}static{this.properties={count:{attribute:!1},showing:{attribute:!1},expanded:{state:!0},more:{state:!0}}}willUpdate(e){e.has("count")&&(this.count?.needs??0)===0&&(this.expanded=!1)}render(){let e=this.count;if(e===null)return h;let t=d`<span aria-hidden="true">·</span>`,s=ti(e.needs),o=si(e.unread);return d`<div class="hd"><h1>Home</h1><div class="cnt" data-testid="count">
        <span>${e.running>0?d`<b>${e.running}</b> running`:ni(0)}</span>
        ${s===""?h:d`${t}<button type="button" class="say needs" aria-expanded=${this.expanded}
          aria-controls="needs" @click=${()=>{this.expanded=!this.expanded}}><span class="mk"></span>${s}</button>`}
        ${e.jobs===""?h:d`${t}<span>${e.jobs}</span>`}
        ${e.failing.map(r=>d`${t}${r.opens?d`<button type="button" class="say" aria-expanded=${this.showing===r.key}
              @click=${()=>this.#e(r.key)}>${r.words}</button>`:r.page===null?d`<b>${r.words}</b>`:d`<a href=${r.page} @click=${be}><b>${r.words}</b></a>`}`)}
        ${o===""?h:d`${t}<a href="/m/ui/modules" @click=${be}>${o}</a>`}
        ${ii(e)?d`${t}<span>Nothing needs you</span>`:h}
      </div></div>
      ${this.expanded&&e.needs>0?this.#i(e):h}
      <slot></slot>`}#e(e){this.dispatchEvent(new CustomEvent(Fo,{detail:{key:e}}))}#i(e){return d`<div class="list" id="needs" data-testid="needs">
      ${e.groups.map(t=>this.#t(t))}
      ${e.also.map(t=>d`<p class="also"><a href=${t.href} @click=${be}>${t.text}</a></p>`)}
    </div>`}#t(e){let{items:t,left:s}=oi(e,this.more.has(e.key));return d`<section class="group" data-group=${e.key} aria-label=${e.title}>
      <div class="gh">${e.page===null?d`<span class="t">${e.title}</span>`:d`<a href=${e.page} @click=${be}>${e.title}</a>`}<span>${e.items.length}</span></div>
      ${t.map(o=>this.#n(o))}
      ${s===0?h:d`<button type="button" class="more" @click=${()=>{this.more=new Set([...this.more,e.key])}}>Show ${s} more</button>`}
    </section>`}#n(e){return d`<div class="item" data-item=${e.key}><span class="mk"></span>
      <span><span class="title">${e.title}</span> <span class="words">${e.words}</span></span>
      ${e.href===null?d`<span></span>`:d`<a href=${e.href} @click=${be}>Open</a>`}
      ${e.detail===null?h:d`<p class="detail">${e.detail}</p>`}</div>`}};customElements.get(ri)||customElements.define(ri,Mt);function ai(n){let i=[];for(let e of n)if(e.state==="present")for(let t of[...e.components].sort((s,o)=>s.name<o.name?-1:1))t.home&&t.place==="block"&&!t.home_as&&i.push({module:e.name,name:t.name,title:t.title});return i}var Ve=["agents","projects","tools","log"],Uo=500;function zo(n){let i=Array.isArray(n)?n:[n];return i.filter((e,t)=>(e==="session"||e==="harness")&&i.indexOf(e)===t)}function Be(n,i){let e=[];for(let s of n)if(s.state==="present")for(let o of s.components){let r=o.home_as;if(!o.home||o.place!=="block"||r==null||!i.includes(r))continue;let a=r==="main"?[]:zo(o.about);r==="facts"&&a.length===0||e.push({module:s.name,name:o.name,title:o.title,order:typeof o.order=="number"?o.order:Uo,as:r,about:a})}let t=(s,o)=>s<o?-1:s>o?1:0;return e.sort((s,o)=>s.order-o.order||t(s.module,o.module)||t(s.name,o.name))}function li(n){return Be(n,["row"])}function ui(n){return Be(n,Ve)}function di(n){return n.filter(i=>i.state==="present").flatMap(i=>i.refused.filter(e=>e.home_as==="row"||Ve.includes(e.home_as)).map(e=>({key:`${i.name}.${e.name}`,module:i.name,title:e.title||i.name})))}function ci(n){return Be(n,["facts"])}function pi(n){return Be(n,["main"])[0]??null}function Nt(n,i,e){let t=typeof e=="object"&&e!==null?e:{},s=typeof t.log=="string"&&t.log?t.log:null,o=s?[`Its log: ${s}`]:[];switch(i===0?"network":t.error){case"start":{let r=typeof t.exit=="number"?t.exit:null;return{title:`${n}'s page server did not start`,lines:[r===null?"It gave no ready line within 10 s and was stopped.":`It exited with code ${r}.`,...o,"The next try is at the first request after 10 s."]}}case"unreachable":return{title:`${n}'s page server can't be reached`,lines:["The shell started it but could not connect to it.",...o]};case"upstream":return{title:`${n}'s page server gave no answer`,lines:[...o]};case"timeout":return{title:`${n}'s page server is not answering`,lines:["No answer came within 30 s."]};case"stopping":return{title:"The shell is stopping",lines:["Run moxi ui open to start it again."]};case"network":return{title:"No answer from the shell",lines:["The shell may have stopped. Run moxi ui open to start it again."]};default:return null}}async function we(n,i,e){let t=async()=>{let l=null;try{l=await n()}catch(u){console.error(u)}if(!e()){l?.remove();return}return l},s=await t();if(s===void 0)return null;if(s!==null)return{placed:s};let o=await i();if(!e())return null;if(o!==null&&!jo(o))return{failure:o};let r=await t();if(r===void 0)return null;if(r!==null)return{placed:r};if(o===null)return{failure:null};let a=await i();return e()?{failure:a}:null}var hi=new WeakSet;function jo(n){return typeof n=="object"&&n!==null&&hi.has(n)}async function ve(n,i){let e;try{e=await fetch(i,{credentials:"same-origin",cache:"no-store"})}catch{let s=Nt(n,0,null);return s!==null&&hi.add(s),s}if(e.ok)return null;let t=null;try{t=await e.json()}catch{t=null}return Nt(n,e.status,t)}var mi="moxi-ui-home",Vo="moxi-home-row",Bo="moxi-home-facts",Go=["session","harness"],Jo="moxi-home-side",Xe="--moxi-home-side-margin";function Ye(n){return Pt(n.module).find(i=>i.name===n.name)?.url??""}async function Ot(n,i,e){let t=Ye(i),s=await we(()=>Wo(n,i.module,i.name),async()=>t===""?"no script":await ve(i.module,t),e);return s!==null&&"placed"in s}function Xo(n){let i=n;for(;i!==null;){if(i instanceof Element&&i.id==="moxi-shell")return i.hasAttribute("data-panels");let e=i.getRootNode();i=e instanceof ShadowRoot?e.host:i.parentElement}return!1}function fi(n){let i=n.activeElement;for(;i?.shadowRoot?.activeElement;)i=i.shadowRoot.activeElement;return i}var Lt=class extends v{constructor(){super();this.modules=null;this.rows=[];this.sources=[];this.#e=new Map;this.#i=new Map;this.#t=[];this.#n=0;this.#o=document.createElement("div");this.main=null;this.loading=!1;this.#u=document.createElement("div");this.#d="";this.#g=0;this.#a=null;this.#s=null;this.#l=()=>{this.#_()};this.#c=null;this.#o.className="facts",this.#o.hidden=!0,this.#u.addEventListener(Jo,e=>{e.stopPropagation(),this.#E(e.target,_t(e.detail))}),new MutationObserver(()=>{this.#s!==null&&!this.#u.contains(this.#s)&&this.#E(null,0)}).observe(this.#u,{childList:!0,subtree:!0})}static{this.styles=k`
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
    :host([desk]) { max-width: 1120px; padding: 32px 0 48px; }
    .part { display: block; margin-top: 28px; }
    .spot.desk { min-height: 0; }
    :host([desk]) .seat { padding: 0 0 10px; margin-bottom: 18px; }
    [hidden] { display: none; }
    @media (min-width: ${de(Vn)}px) {
      :host { margin-left: var(${de(Xe)}, auto); }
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
  `}static{this.properties={modules:{state:!0},rows:{state:!0},main:{state:!0},loading:{state:!0}}}#e;#i;#t;#n;#o;#u;#d;#g;#a;#s;#l;#c;connectedCallback(){super.connectedCallback(),addEventListener("moxi-page-frame",this.#l),this.#a=qo("ui","modules",e=>{this.modules=Array.isArray(e?.modules)?e.modules:[]})}disconnectedCallback(){super.disconnectedCallback(),removeEventListener("moxi-page-frame",this.#l),this.#a?.(),this.#a=null}willUpdate(e){if(this.#c=this.#S(),!e.has("modules")||this.modules===null)return;let t=Ge()?[]:ui(this.modules);this.#w([...li(this.modules),...t].filter(s=>Je(s.module))),this.#t=di(this.modules.filter(s=>Je(s.name))),this.#p(ci(this.modules).filter(s=>Je(s.module))),this.#h(),Ge()||this.#M(pi(this.modules.filter(s=>Je(s.name))))}#m(){return!Ge()&&this.rows.some(e=>e.as==="tools")}updated(){let e=this.#c;this.#c=null,e!==null&&e.isConnected&&fi(document)!==e&&e.focus()}#S(){let e=this.renderRoot,t=e.activeElement;if(t===null||!e.querySelector(".rows")?.contains(t))return null;let s=fi(e);return s instanceof HTMLElement?s:null}#w(e){let t=new Map(this.rows.map(s=>[s.key,s]));this.rows=e.map(s=>{let o=`${s.module}.${s.name}`,r=Ye(s),a=t.get(o);if(a!==void 0&&a.url===r)return Object.assign(a,s);let l=document.createElement("div");l.className=s.as==="row"?"seat":"part",l.hidden=s.as==="row";let u={...s,key:o,url:r,host:l,report:null,clicked:!1,failed:!1};return l.addEventListener(Vo,p=>{p.stopPropagation(),this.#r(u,p.detail)}),Ot(l,s,()=>this.rows.includes(u)).then(p=>{p?this.#x(u):this.rows.includes(u)&&(u.failed=!0,this.requestUpdate())}),u})}#p(e){let t=new Map(this.sources.map(s=>[s.key,s]));this.sources=e.flatMap(s=>{if(s.about.length===0)return[];let o=`${s.module}.${s.name}`,r=Ye(s),a=t.get(o);if(a!==void 0&&a.url===r)return t.delete(o),[Object.assign(a,s)];let l=document.createElement("div"),u={...s,key:o,url:r,host:l,facts:null};return l.addEventListener(Bo,p=>{p.stopPropagation(),u.facts=Jn(p.detail),this.#h()}),Ot(l,s,()=>this.sources.includes(u)),[u]});for(let s of t.values())s.host.remove();this.#o.replaceChildren(...this.sources.map(s=>s.host))}#h(){let e=this.rows.map(t=>t.report);for(let t of Go){let s=Xn(this.sources,t,e),o=JSON.stringify(s);this.#e.get(t)?.json!==o&&(this.#e.set(t,{json:o,facts:s}),this.#i.clear())}for(let t of this.rows)this.#x(t)}#x(e){let t=e.host.firstElementChild;if(e.about.length===0||t===null)return;let s=e.about.join(" "),o=this.#i.get(s);if(o===void 0){let r=e.about.map(a=>this.#e.get(a)?.facts??{});o=r.length===1&&r[0]!==void 0?r[0]:r.reduce((a,l)=>Object.assign(a,l),Object.create(null)),this.#i.set(s,o)}t.facts!==o&&(t.facts=o)}#r(e,t){e.report=jn(t),this.#h(),(e.report===null||!e.report.opens||e.report.open||this.#m()&&!Ct(e.report.needs))&&(e.clicked=!1),e.as==="row"&&this.#y(e),this.requestUpdate()}#y(e){let t=qe(e.report,e.clicked);e.host.hidden=!t,e.host.classList.toggle("bare",e.report?.bare===!0),e.host.firstElementChild?.toggleAttribute("open",t)}#v(e){e.clicked=!e.clicked,this.#y(e),this.requestUpdate()}#E(e,t){this.#s=t>0?e:null,this.#n=t,this.#_()}#_(){if(Xo(this)){this.style.removeProperty(Xe),this.dispatchEvent(new CustomEvent("moxi-panels-options",{detail:{width:this.#n},bubbles:!0,composed:!0}));return}this.#n>0?this.style.setProperty(Xe,Gn(this.#n,this.#m()?Bn:void 0)):this.style.removeProperty(Xe)}async#M(e){let t=e===null?"":`${e.module}.${e.name} ${Ye(e)}`;if(t===this.#d)return;this.#d=t;let s=this.#g+=1;if(this.#u.replaceChildren(),this.main=null,this.loading=e!==null,e===null)return;let o=await Ot(this.#u,e,()=>s===this.#g);s===this.#g&&(this.loading=!1,o&&(this.main=t))}render(){if(this.modules===null)return h;let e=this.#m();if(this.toggleAttribute("desk",e),this.#_(),e)return this.#$();let t=this.rows.filter(r=>r.as==="row"),s=At(t),o=Ge();return d`
      ${o?h:d`<section class="spot">${this.#u}${this.main===null&&!this.loading&&!Wn(this.rows)?d`<p class="quiet">Nothing needs you.</p>`:h}</section>`}
      <nav class=${o?"rows phone":"rows"} aria-label="Now" ?hidden=${s.length===0}>
        ${We(Kn(t),r=>r.key,r=>d`<div
          class=${qe(r.report,r.clicked)?"entry open":"entry"} data-row=${r.key}
          ?hidden=${r.report===null}>
          ${r.report===null||r.report.bare?h:this.#N(r,r.report)}${r.host}</div>`)}
      </nav><div class="held" hidden>${this.rows.filter(r=>r.as!=="row").map(r=>r.host)}</div>${this.#o}`}#b(){let e=t=>Pt(t).some(s=>s.name==="page")?`/m/${t}/${t==="ui"?"modules":""}`:null;return[...this.rows.map(t=>({key:t.key,title:t.title,order:t.order,page:e(t.module),tools:t.as==="tools",section:t.as!=="row",failed:t.failed,report:t.report})),...this.#t.map(t=>({key:t.key,title:t.title,order:1/0,page:null,tools:!1,section:!1,failed:!0,report:null}))]}#$(){let e=ei(this.#b()),t=this.rows.find(o=>o.clicked&&e.failing.some(r=>r.key===o.key&&r.opens)),s=o=>{let r=this.rows.find(a=>a.key===o.detail?.key);r!==void 0&&this.#v(r)};return d`<moxi-ui-home-count .count=${e} .showing=${t?.key??null} @moxi-home-failing=${s}>${t?.host??h}</moxi-ui-home-count>
      <section class="spot desk">${this.#u}</section>
      ${Ve.map(o=>{let r=this.rows.filter(a=>a.as===o);return r.length===0?h:d`<section class="section" data-section=${o}>${r.map(a=>a.host)}</section>`})}
      <div class="held" hidden>${this.rows.filter(o=>o.as==="row"&&o!==t).map(o=>o.host)}</div>${this.#o}`}#N(e,t){let s=qn(t),o=qe(t,e.clicked),r=d`<span class="label">${e.title}</span><span class="fact">${t.parts.map(l=>l.heavy?d`<span class="heavy">${l.text}</span>`:l.text)}</span><span class="time">${s==="toggle"&&o?"Hide":t.time}</span>`;if(s==="toggle")return d`<button type="button" class="row" aria-expanded=${o?"true":"false"}
        @click=${()=>this.#v(e)}>${r}</button>`;let a=e.module==="ui"?"modules":"";return s==="held"||!Pt(e.module).some(l=>l.name==="page")?d`<div class="row">${r}</div>`:d`<a class="row" href=${`/m/${e.module}/${a}`} @click=${l=>{l.button!==0||l.metaKey||l.ctrlKey||l.shiftKey||l.altKey||(l.preventDefault(),Ko(e.module,a))}}>${r}</a>`}};customElements.get(mi)||customElements.define(mi,Lt);import{api as tt,gateway as or,kitStyles as rr,navigate as ar,setAddress as lr,subscribe as Ut,times as zt,WaitClock as ji}from"/m/ui/client.js";import{components as Yo,place as Zo,readLater as Qo}from"/m/ui/client.js";function gi(n,i,e){return new Promise(t=>{Qo(async()=>{let s=!1;try{s=await er(n,i,e)}finally{t(s)}},0)})}async function er(n,i,e){for(let t of i){if(!e.current())return!1;let s=document.createElement("div");n.append(e.card(t,s));let o=Yo(t.module).find(a=>a.name===t.name)?.url,r=await we(()=>Zo(s,t.module,t.name),async()=>o===void 0?"no script":await ve(t.module,o),e.current);if(r===null)return!1;if(!("placed"in r)){let a=document.createElement("p");a.className="small warn",a.textContent=`${t.module}'s ${t.name} could not be shown.`,s.append(a)}e.ended?.(t)}return!0}function xi(n,i,e){return`${n} ${n===1?i:e}`}function G(n){let i=[];for(let e of[!0,!1])for(let t of n?.rows??[])t.state==="ok"||t.state==="off"||J(t)||t.state==="fail"!==e||i.push({module:t.module,name:t.name,failing:e,detail:t.detail||null,fix:t.fix||null});return i}function It(n){return n!==null&&n.at!==null&&n.rows.length===0}function J(n){return n.needs!==null&&n.needs!==void 0}function bi(n){if(n===null||n.at===null)return[{text:"Checking…"}];if(It(n))return[{text:"The checks could not run"},...n.error?[{text:` · ${n.error}`}]:[]];let i=G(n),e=i.filter(o=>o.failing).length,t=i.length-e;if(i.length===0)return[{text:"All checks pass"}];let s=xi(t,"warning","warnings");return e===0?[{text:s}]:[{text:xi(e,"check failing","checks failing"),heavy:!0},...t?[{text:`, ${s}`}]:[]]}function wi(n,i={}){return(n?.rows??[]).filter(s=>i.leaveOutMarked!==!0||!J(s)).length-G(n).length>0?"Every other check passes":""}var P="moxi",tr=5;function ye(n){return n===P?"the core":n}function X(n){return n.length<=1?n.join(""):`${n.slice(0,-1).join(", ")} and ${n[n.length-1]}`}function _(n,i,e){return`${n} ${n===1?i:e}`}function Ht(n){return`modules/${n}`}function Dt(n,i,e){let t=n!==null&&n.at!==null,s=n?.running===!0,o=t?s?"Checking again…":`checked ${e.near(n.at)}`:"",a=G(n).map(c=>({...c,who:ye(c.module),link:i!==null&&(c.module===P||i.has(c.module))?Ht(c.module):null})),l=null,u=a;if(a.length>tr){let c=a.filter(m=>!m.failing);if(c.length>0){u=a.filter(f=>f.failing);let m=[...new Set(c.map(f=>f.module))].sort().map(ye);l={text:`${_(c.length,"warning","warnings")}, in ${X(m)}`,problems:c}}}let p="";return a.length>0&&wi(n,{leaveOutMarked:!0})!==""&&(p=s?`Every other check passed at ${e.near(n?.at)}`:"Every other check passes"),{parts:bi(n),right:o,checkAgain:!s,problems:u,folded:l,foot:p}}function yi(n,i){if(n===null)return[];let e=[{figure:n.modules.length+(n.core?1:0),text:" installed"}],t=G(i),s=t.filter(r=>r.failing).length,o=t.length-s;return s>0&&e.push({figure:s,text:" failing"}),o>0&&e.push({figure:o,text:o===1?" warning":" warnings"}),e}function $i(n){if(n===null||n.at===null)return null;if(It(n))return"failed";let i=G(n);return i.some(e=>e.failing)?"failed":i.length>0?"yours":"done"}function ki(n){return n.failing?"failure":"waiting"}function Si(n){return n===0?"No answer from the shell.":n===403?"This browser is signed out.":`The shell answered ${n}.`}function Qe(n){return n!=="ok"&&n!=="off"&&n!=="fail"}function Ft(n,i){if(i===null||i.at===null||i.rows.length===0)return null;let e=i.rows.filter(l=>l.module===n);if(e.length===0)return{text:"not checked yet",weight:"dim"};let t=e.filter(l=>!J(l));if(t.length===0)return null;let s=t.filter(l=>l.state==="fail").length,o=t.filter(l=>Qe(l.state)).length,r=t.filter(l=>l.state==="ok").length,a=_(o,"warning","warnings");return s>0?{text:`${_(s,"check failing","checks failing")}${o?`, ${a}`:""}`,weight:"heavy"}:o>0?{text:a,weight:"text"}:r>0?{text:_(r,"check passes","checks pass"),weight:"dim"}:{text:`${t.length} not in use`,weight:"dim"}}function Ei(n,i){if(Ft(n,i)===null)return null;let e=i.rows.filter(t=>t.module===n&&!J(t));return e.some(t=>t.state==="fail")?"failed":e.some(t=>Qe(t.state))?"yours":e.some(t=>t.state==="ok")?"done":"idle"}function O(n,i){return n<i?-1:n>i?1:0}function Ai(n,i){if(n===null)return[];let e=[];n.core&&e.push({name:P,summary:"",version:n.core.version,verdict:Ft(P,i)});for(let s of n.modules)e.push({name:s.name,summary:s.summary,version:s.version,verdict:Ft(s.name,i)});let t=s=>{let o=(i?.rows??[]).filter(r=>r.module===s.name&&!J(r));return o.some(r=>r.state==="fail")?0:o.some(r=>Qe(r.state))?1:2};return e.sort((s,o)=>t(s)-t(o)||O(s.name,o.name))}function _i(n,i){return n!==null&&!n.busy&&n.at===(i?.at??null)}function Ti(n,i){if(n===0)return"No answer from the shell, so the doctor could not be read.";if(n===403)return"This browser is signed out.";let e=typeof i=="object"&&i!==null?i:{},t=e.refused??e.conflict??e.error;return typeof t=="string"&&t?t:`The shell answered ${n} for the doctor.`}var nr=8;function Ri(n,i,e){return(_i(e,i)?e.rows:i?.rows??[]).filter(s=>s.module===n&&!J(s))}function Ci(n,i,e,t){let s=_i(e,i),o=!t||n===P?null:e?.busy?"Checking…":`Check ${n}`;if(s&&e.error)return{heading:"Checked on its own",error:e.error,problems:[],passing:[],notInUse:[],folded:null,act:o};let r=Ri(n,i,e),a=G({at:null,running:!1,rows:r,error:null}).map(m=>({...m,who:ye(m.module),link:null})),l=m=>({name:m.name,detail:m.detail||null}),u=r.filter(m=>m.state==="ok").map(l),p=r.filter(m=>m.state==="off").map(l),c=null;if(u.length>nr){let m=a.length>0?" more":"",f=p.length===0?"":`, ${p.length} ${p.length===1?"is":"are"} not in use`;c=`${u.length}${m} checks pass${f}`}return{heading:s?"Checked on its own":null,error:null,problems:a,passing:u,notInUse:p,folded:c,act:o}}function Mi(n,i){let e=Ri(n,i,null),t=e.filter(l=>l.state==="fail").length,s=e.filter(l=>Qe(l.state)).length,o=e.filter(l=>l.state==="ok").length,r=e.filter(l=>l.state==="off").length,a=[];return t&&a.push({text:_(t,"check failing","checks failing"),weight:"heavy"}),s&&a.push({text:_(s,"warning","warnings"),weight:"text"}),o&&a.push({text:_(o,"check passes","checks pass"),weight:"dim"}),r&&a.push({text:`${r} not in use`,weight:"dim"}),a}function Ni(n,i){let e=n?.servers;if(!Array.isArray(e))return null;let t=e.filter(c=>typeof c?.module=="string"&&typeof c?.state=="string").sort((c,m)=>O(c.module,m.module));if(t.length===0)return null;let s=t.filter(c=>(c.failed_in_row??0)>=3),o=t.filter(c=>(c.failed_in_row??0)<3),r=o.filter(c=>c.state==="running"||c.state==="starting"||c.state==="draining"),a=o.filter(c=>!r.includes(c)),l=c=>typeof c=="string"&&c?i.near(c):null,u=[];for(let[c,m]of[[r.length,"running"],[a.length,"idle"],[s.length,"won't start"]])c!==0&&u.push(u.length===0?`${_(c,"page server","page servers")} ${m}`:`${c} ${m}`);let p=s.map(c=>{let m=l(c.last_exit_at);return{label:"won't start",heavy:!0,text:`${c.module} · ${_(c.failed_in_row??0,"failed start","failed starts")}${m?`, last at ${m}`:""}`}});return r.length&&p.push({label:"running",heavy:!1,text:X(r.map(c=>c.module))}),a.length&&p.push({label:"idle",heavy:!1,text:a.map(c=>{let m=l(c.last_exit_at);return m?`${c.module} since ${m}`:c.module}).join(", ")}),{line:u.join(", "),lines:p}}function Oi(n,i,e){let t=i?.modules.find(r=>r.name===n);if(n===P||t===void 0)return null;let s=(e?.rows??[]).filter(r=>r.module===n);if(e?.at==null||s.length===0||s.some(r=>r.state==="fail"))return null;let o=[...t.requires??[]].sort(O);return o.length?X(o):"the core only"}function Pi(n){return n.state==="present"&&n.components.some(i=>i.name==="page")}function Li(n,i){if(n===P||i===null||!i.modules.some(a=>a.name===n))return null;let e=i.modules.filter(a=>a.name!==n),t=e.filter(a=>(a.requires??[]).includes(n)).map(a=>a.name).sort(O),s=n==="ui"?e.filter(Pi).map(a=>a.name).sort(O):[],o=e.filter(a=>!s.includes(a.name)&&(a.optional??[]).some(l=>l.extra===n&&l.installed===!0)).map(a=>a.name).sort(O),r=[];return t.length&&r.push(`${X(t)} ${t.length===1?"needs":"need"} it`),s.length&&r.push(`${X(s)} ${s.length===1?"shows its page":"show their pages"} in it`),o.length&&r.push(`${X(o)} ${o.length===1?"uses":"use"} it when it's there`),r.length?r.join(" · "):n==="ui"?"no installed module shows a page in it yet":null}function Ii(n,i){let e=[],t=i?.modules.find(s=>s.name===n);if(t!==void 0&&n!=="ui")if(t.page&&t.export_error)e.push({text:`Its page can't be served: ${t.export_error}`});else if(t.page&&!t.mounted&&t.state==="present")e.push({text:"Its page is not mounted yet."});else if(Pi(t)){let s=t.components.find(o=>o.name==="page")?.title||n;e.push({text:`${s} page`,module:n,route:""})}else t.page||e.push({text:"No page of its own."});return(n===P||t?.has_settings===!0)&&e.push({text:`Settings › ${n}`,module:"ui",route:`settings/${n}`}),e}function et(n,i){let e=i?.modules.find(s=>s.name===n);if(e===void 0||e.components.length===0&&e.refused.length===0)return null;let t=ai([e]);return{titles:e.components.map(s=>s.title||s.name).join(", "),refused:e.refused.map(s=>`${s.name} is not shown: ${s.reason}`),blocks:t}}var ir=3e3,Ze=class{constructor(i,e,t,s){this.held=!0;this.#i=1;this.#e=i,this.#i=e,this.#t=t,s(()=>this.#o("cap"),ir)}#e;#i;#t;ended(){this.#e=Math.max(0,this.#e-1),this.#n()}reading(i){this.#i=i,this.#n()}stop(){this.#o("stopped")}#n(){this.#e===0&&this.#i===0&&this.#o("ready")}#o(i){this.held&&(this.held=!1,this.#t(i))}},sr="testing";function Hi(n,i){if(n===null||i===null||n.error)return null;let e=new Set(n.modules.map(u=>u.name)),t=n.modules.filter(u=>u.state==="absent").sort((u,p)=>O(u.name,p.name)).map(u=>({name:u.name,summary:u.summary,install:u.install,with:[...i.modules].sort((p,c)=>O(p.name,c.name)).flatMap(p=>(p.optional??[]).filter(c=>c.extra===u.name).map(c=>`With ${p.name}: ${c.sentence}`))})),s=[];for(let u of[...i.modules].sort((p,c)=>O(p.name,c.name)))for(let p of u.optional??[])p.installed||p.extra===sr||e.has(p.extra)||s.push({module:u.name,extra:p.extra,title:`${p.extra}, an extra for ${u.name}`,sentence:p.sentence,install:`moxi install ${u.name} --with ${p.extra}`});if(t.length===0&&s.length===0)return null;let o=X([...new Set(s.map(u=>u.module))]),r=s.length?`${_(s.length,"extra","extras")} for ${o}`:"",a=t.length?_(t.length,"more module","more modules"):"";return{line:a&&r?`${a}, and ${r}`:a||r,modules:t,extras:s}}function Fi(n){return n?.error?`Could add can't be shown: ${n.error}`:""}function Di(n,i){let e={wait:!1,open:null,shown:null,add:!1,missing:null},t=n.replace(/^\/+|\/+$/g,"").split("/");if(t[0]!=="modules"||t.length<2||t[1]==="")return e;let s=t[1];if(i===null)return{...e,wait:!0};if(s==="add"&&t.length===2&&!i.has(s))return{...e,add:!0};if(s!==P&&!i.has(s))return{...e,missing:s};let o=t[2]??"";return{...e,open:s,shown:o==="checks"||o==="components"?o:o==="servers"&&s==="ui"?"servers":null}}function Ui(n,i,e){return n===null?e?"modules/add":"modules":i===null?Ht(n):`${Ht(n)}/${i}`}function zi(n){return`${n} isn't installed here.`}var Ki="moxi-ui-modules",nt=400,ur=2e3,qi="data-reading";function dr(n){return typeof n=="object"&&n!==null&&Array.isArray(n.rows)}function cr(n){return typeof n=="object"&&n!==null&&Array.isArray(n.modules)}function pr(n){return typeof n=="object"&&n!==null&&Array.isArray(n.modules)}function Vi(){return document.getElementById("moxi-panel")??document.documentElement}function jt(){return Number(Vi().getAttribute(qi)??"0")||0}function Wi(n){return n.button===0&&!n.metaKey&&!n.ctrlKey&&!n.shiftKey&&!n.altKey}function hr(n,i){let e=document.createElement("section");e.className="block",e.dataset.block=`${n.module}.${n.name}`;let t=document.createElement("p");return t.className="bt",t.textContent=n.title,e.append(t,i),e}var mr=k`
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
`,Kt=class extends v{constructor(){super(...arguments);this.route="modules";this.value=null;this.checks=null;this.checksIn=!1;this.catalogue=null;this.servers=null;this.serversIn=!1;this.open=null;this.allChecks=!1;this.allServers=!1;this.add=!1;this.missing=null;this.own=null;this.asking=!1;this.pressed="";this.warningsShown=!1;this.copied=null;this.showing=null;this.#e=!or();this.#i=new ji(nt);this.#t=[];this.#n=null;this.#o=null;this.#u=void 0;this.#d=null;this.#a=null;this.#s=()=>{document.visibilityState==="visible"&&this.#m()}}static{this.styles=[rr,mr]}static{this.properties={route:{type:String},value:{state:!0},checks:{state:!0},checksIn:{state:!0},catalogue:{state:!0},servers:{state:!0},serversIn:{state:!0},open:{state:!0},allChecks:{state:!0},allServers:{state:!0},add:{state:!0},missing:{state:!0},own:{state:!0},asking:{state:!0},pressed:{state:!0},warningsShown:{state:!0},copied:{state:!0},showing:{state:!0}}}#e;#i;#t;#n;#o;#u;#d;#g;#a;#s;connectedCallback(){super.connectedCallback(),this.#o=(this.getAttribute("route")??this.route??"modules").replace(/^\/+|\/+$/g,""),this.#i.start(()=>this.requestUpdate()),this.#t.push(Ut("ui","modules",e=>this.#l(e))),this.#t.push(Ut("ui","checks",e=>this.#c(e))),document.addEventListener("visibilitychange",this.#s),this.#a=new MutationObserver(()=>this.showing?.hold.reading(jt())),this.#a.observe(Vi(),{attributes:!0,attributeFilter:[qi]}),this.#m()}disconnectedCallback(){super.disconnectedCallback();for(let e of this.#t)e();this.#t=[],this.#p(),this.#k(),this.#i.stop(),this.#a?.disconnect(),this.#a=null,document.removeEventListener("visibilitychange",this.#s),clearTimeout(this.#g)}#l(e){if(!cr(e))return;if(this.value=e,this.#o!==null){let s=this.#o;this.#o=null;let o=Di(s,this.#h());this.missing=o.missing,o.add&&this.#e&&(this.add=!0),o.open!==null&&this.#E(o.open,o.shown,!1)}let t=e.at??null;this.#e&&t!==this.#u&&(this.#u=t,this.#S())}#c(e){dr(e)&&(this.checks=e,this.checksIn=!0)}async#m(){let e=await tt("ui","api/checks");e.status===200&&this.isConnected&&this.#c(e.data)}async#S(){let e=await tt("ui","api/catalogue");this.isConnected&&e.status===200&&pr(e.data)&&(this.catalogue=e.data)}#w(){this.#n===null&&(this.serversIn=!1,this.#n=Ut("ui","servers",e=>{this.servers=e,this.serversIn=!0}))}#p(){this.#n?.(),this.#n=null,this.servers=null,this.serversIn=!1}#h(){return this.value===null?null:new Set(this.value.modules.map(e=>e.name))}async#x(){this.asking=!0,this.pressed="";let e=await tt("ui","api/checks/run",{});this.asking=!1,e.status===200?this.#c(e.data):this.pressed=Si(e.status)}async#r(e){let t=this.checks?.at??null;this.own={busy:!0,at:t,rows:[],error:null};let s=await tt("ui",`api/doctor?module=${encodeURIComponent(e)}`);if(this.open!==e||this.own?.busy!==!0)return;let o=s.data;s.status===200&&Array.isArray(o?.rows)?this.own={busy:!1,at:t,rows:o.rows,error:typeof o.error=="string"&&o.error?o.error:null}:this.own={busy:!1,at:t,rows:[],error:Ti(s.status,s.data)}}async#y(e){try{await navigator.clipboard.writeText(e)}catch{return}this.copied=e,clearTimeout(this.#g),this.#g=setTimeout(()=>{this.copied=null},ur)}#v(){try{lr("ui",Ui(this.open,this.open===null?null:this.#d,this.add))}catch{}}#E(e,t,s=!0){this.#k(),this.open!==e&&(this.own=null),this.open=e,this.add=!1,this.missing=null,this.allChecks=t==="checks",this.allServers=t==="servers",this.#d=t,e==="ui"?this.#w():this.#p(),t==="components"&&this.#F(e),s&&this.#v()}#_(){this.#k(),this.#p(),this.open=null,this.own=null,this.#v()}#M(e){this.open===e?this.#_():this.#E(e,null)}#b(e){if(this.open===null)return;let t;e==="components"?(t=this.showing===null,t?this.#F(this.open):this.#k()):e==="checks"?t=this.allChecks=!this.allChecks:t=this.allServers=!this.allServers,t?this.#d=e:this.#d===e&&(this.#d=this.showing!==null?"components":this.allServers?"servers":this.allChecks?"checks":null),this.#v()}#$(){this.add?this.add=!1:(this.#k(),this.#p(),this.open=null,this.own=null,this.add=!0),this.missing=null,this.#v()}#N(e,t){return s=>{Wi(s)&&(s.preventDefault(),ar(e,t))}}#T(e){return t=>{Wi(t)&&(t.preventDefault(),this.#E(e,null))}}#F(e){this.#k();let t=et(e,this.value)?.blocks??[],s=new ji(nt),o={module:e,waited:s,current:!0,placed:!1,hold:new Ze(t.length,Math.max(1,jt()),()=>{o.waited.stop(),this.requestUpdate()},(r,a)=>setTimeout(r,a))};s.start(()=>this.requestUpdate()),this.showing=o}#k(){let e=this.showing;e!==null&&(e.current=!1,e.hold.stop(),e.waited.stop(),this.showing=null)}updated(){let e=this.showing;if(e===null||e.placed)return;let t=this.renderRoot.querySelector(".blocks > .placed");if(t===null)return;e.placed=!0;let s=et(e.module,this.value)?.blocks??[];gi(t,s,{current:()=>e.current,card:hr,ended:()=>e.hold.ended()}),e.hold.reading(jt())}render(){if(this.value===null||!this.checksIn)return this.#i.waitedMs()>=nt?d`<div class="moxi-page"><p class="state" data-line="reading">Reading…</p></div>`:h;let e=[this.missing!==null?zi(this.missing):"",this.#e?Fi(this.catalogue):""].filter(Boolean);return d`<div class="moxi-page">
        ${this.#C()}
        ${this.#U()}
        ${this.#P()}
        ${this.#e?this.#Y():h}
        ${e.map(t=>d`<p class="tail" data-line="tail">${t}</p>`)}
      </div>`}#C(){let e=Dt(this.checks,this.#h(),zt),t=this.asking||this.checks?.running===!0,s=this.#e&&e.checkAgain&&!t,o=[e.right?d`<span data-line="checked">${e.right}</span>`:h,s?d`<button type="button" class="moxi-button moxi-small" data-action="check-again"
          @click=${()=>{this.#x()}}>Check again</button>`:h,this.pressed?d`<span data-line="pressed">${this.pressed}</span>`:h],r=yi(this.value,this.checks);return d`<header class="moxi-header">
      <div>
        <h1 class="moxi-title">Modules</h1>
        <p class="moxi-summary" data-line="summary">${r.map((a,l)=>d`${l?" · ":""}<b>${a.figure}</b>${a.text}`)}</p>
      </div>
      <div class="moxi-header-acts">${o}</div>
    </header>`}#R(e,t,s,o=null){return d`<div class="moxi-section-head"><h2 id=${e}><moxi-ui-icon name=${t}></moxi-ui-icon>${s}</h2>${o!==null?d`<span class="moxi-chip moxi-count" data-line="count">${o}</span>`:h}</div>`}#A(e){return e===null?h:d`<moxi-ui-mark plain state=${e}></moxi-ui-mark>`}#U(){let e=Dt(this.checks,this.#h(),zt);return d`<section class="moxi-section" data-group="health" aria-labelledby="modules-health">
      ${this.#R("modules-health","about","Health")}
      <div class="moxi-box line" data-line="health">${this.#A($i(this.checks))}<span>${e.parts.map(t=>t.heavy?d`<span class="heavy">${t.text}</span>`:t.text)}</span></div>
      ${e.problems.length>0?d`<div class="notices">${e.problems.map(t=>this.#O(t))}</div>`:h}
      ${e.folded!==null?d`<div class="folded" data-line="folded"><span>${e.folded.text}</span><button type="button"
          class="moxi-button moxi-quiet moxi-small" data-action="show-warnings" aria-expanded=${this.warningsShown?"true":"false"}
          @click=${()=>{this.warningsShown=!this.warningsShown}}>${this.warningsShown?"Hide":"Show"}<moxi-ui-icon
          name="chevron"></moxi-ui-icon></button></div>
        ${this.warningsShown?d`<div class="notices">${e.folded.problems.map(t=>this.#O(t))}</div>`:h}`:h}
      ${e.foot?d`<p class="rest" data-line="rest">${e.foot}</p>`:h}
    </section>`}#L(e){return e.link!==null?d`<a href=${`/m/ui/${e.link}`} data-line="module" @click=${this.#T(e.module)}>${e.who}</a>`:d`<span data-line="module">${e.who}</span>`}#D(e){let t=e.fix;return t?d`<p class="cmd"><code>${t}</code><button type="button" class="moxi-button moxi-quiet moxi-small"
      data-action="copy" aria-label=${`Copy the fix for ${e.name}`} @click=${()=>{this.#y(t)}}>${this.copied===t?"Copied":"Copy"}</button></p>`:h}#O(e){let t=ki(e),s=d`<span class=${e.failing?"heavy":""} data-line="state">${e.failing?"failing":"warning"}</span>`,o=t==="failure"?d`<moxi-ui-icon name="problem"></moxi-ui-icon>`:d`<moxi-ui-mark plain state="yours"></moxi-ui-mark>`,r=`${e.module}.${e.name}`;return!this.#e||e.detail===null?d`<div class="notice" data-check=${r} data-kind=${t}><span class="mk">${o}</span><div class="words">
        <p class="sum">${this.#L(e)}<span class="sep">·</span>${e.name}</p>
        <p class="more">${s}</p></div></div>`:d`<div class="notice" data-check=${r} data-kind=${t}><span class="mk">${o}</span><div class="words">
      <p class="sum">${e.detail}</p>
      <p class="more">${this.#L(e)}<span class="sep">·</span>${e.name}<span class="sep">·</span>${s}</p>
      ${this.#D(e)}
    </div></div>`}#I(e){let t=d`<span class=${e.failing?"heavy":"moxi-need"}>${e.failing?"failing":"warning"}</span>`,s=`${e.module}.${e.name}`,o=d`<span class="mk">${this.#A(e.failing?"failed":"yours")}</span>`;return!this.#e||e.detail===null?d`<div class="check" data-check=${s}><div class="l"><span class="moxi-state">${o}<span>${e.name}</span></span>${t}</div></div>`:d`<div class="check" data-check=${s}>
      <div class="l"><span class="moxi-state">${o}<span>${e.detail}</span></span>${t}</div>
      <div class="l more"><span>${e.name}</span><span></span></div>
      ${e.fix?d`<div class="more">${this.#D(e)}</div>`:h}
    </div>`}#P(){let e=this.value,t=Ai(e,this.checks),s=!!e.error,o=e.modules.length+(e.core?1:0);return d`<section class="moxi-section" data-group="installed" aria-labelledby="modules-installed">
      ${this.#R("modules-installed","project","Installed",String(o))}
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
          ${We(t,r=>r.name,r=>this.#f(r,s))}
        </div></div>`}
    </section>`}#f(e,t){let s=this.open===e.name,o=e.verdict,r=o===null?h:d`<span class="moxi-state">${this.#A(Ei(e.name,this.checks))}<span
      class=${o.weight==="heavy"?"verdict failing":o.weight==="text"?"verdict moxi-need":"verdict"}
      data-line="verdict">${o.text}</span></span>`;return d`<moxi-ui-row class=${t?"item stale":"item"} layout="table" toggles name=${ye(e.name)}
        data-module=${e.name} data-open=${s?"true":"false"} ?open=${s}
        @moxi-row-toggle=${()=>this.#M(e.name)}>
      <div slot="cell" role="cell" class="c-name" data-line="name">${e.name}</div>
      <div slot="cell" role="cell" class="c-what" data-line="summary">${e.summary}</div>
      <div slot="cell" role="cell" class="c-state">${r}</div>
      <div slot="cell" role="cell" class="c-ver" data-label="Version">${e.version?d`<code data-line="version">${e.version}</code>`:h}</div>
      ${s?this.#J(e):h}
    </moxi-ui-row>`}#J(e){let t=e.name;if(t==="ui"&&!this.serversIn)return d`<div class="det" data-part="opened" data-waiting></div>`;let s=t==="ui"?Ni(this.servers,zt):null,o=Oi(t,this.value,this.checks),r=Li(t,this.value),a=et(t,this.value),l=this.#e?Ii(t,this.value):[];return d`<div class="det" data-part="opened">
      ${e.summary?d`<div class="r if-what" data-line="What it is"><span class="k">What it is</span><div class="f">
        <p>${e.summary}</p></div></div>`:h}
      ${e.version?d`<div class="r if-ver" data-line="Version"><span class="k">Version</span><div class="f">
        <p><code>${e.version}</code></p></div></div>`:h}
      ${this.#e?this.#q(t):this.#X(t)}
      ${s!==null?d`<div class="r" data-line="Servers"><span class="k">Servers</span><div class="f">
          <div class="top"><span>${s.line}<span class="sep">·</span><button type="button" class="text" data-action="show-servers"
            aria-expanded=${this.allServers?"true":"false"}
            @click=${()=>this.#b("servers")}>${this.allServers?"Hide":"Show"}</button></span></div>
          ${this.allServers?s.lines.map(u=>d`<div class="pair" data-server=${u.label}>
            <span class=${u.heavy?"heavy":"d"}>${u.label}</span><span class=${u.heavy?"heavy":""}>${u.text}</span>
          </div>`):h}
        </div></div>`:h}
      ${o!==null?d`<div class="r" data-line="Requires"><span class="k">Requires</span><div class="f">
        <p>${o}</p></div></div>`:h}
      ${r!==null?d`<div class="r" data-line="Used by"><span class="k">Used by</span><div class="f">
        <p>${r}</p></div></div>`:h}
      ${l.length?d`<div class="links" data-part="foot">${l.map(u=>this.#H(u))}</div>`:h}
      ${a!==null?this.#j(t,a):h}
    </div>`}#H(e){if(e.module===void 0)return d`<span class="d" data-line="foot">${e.text}</span>`;let t=e.module,s=e.route??"";return d`<a href=${`/m/${t}/${s}`} data-line="foot" @click=${this.#N(t,s)}>${e.text}</a>`}#q(e){let t=Ci(e,this.checks,this.own,!0),s=this.allChecks,o=t.act===null?h:this.own?.busy?d`<span class="right d" role="status">${t.act}</span>`:d`<button type="button" class="right moxi-button moxi-small" data-action="check-one"
          @click=${()=>{this.#r(e)}}>${t.act}</button>`,r=t.folded===null||s;if(!(t.heading!==null||t.problems.length>0||t.passing.length>0||t.notInUse.length>0)&&t.act===null)return h;let l=r&&t.notInUse.length>0?d`<div class="r" data-line="Not in use"><span
        class="k">Not in use</span><div class="f">${this.#z(t.notInUse)}</div></div>`:h;return d`<div class="r" data-line="Checks"><span class="k">Checks</span><div class="f">
        <div class="top">${t.heading!==null?d`<span class="d" data-line="own">${t.heading}</span>`:d`<span></span>`}${o}</div>
        ${t.error!==null?d`<p class="d" data-line="own-error">${t.error}</p>`:h}
        ${t.problems.map(u=>this.#I(u))}
        ${t.folded!==null?d`<p class="d" data-line="passing">${t.folded}<span class="sep">·</span><button type="button"
            class="text" data-action="show-checks" aria-expanded=${s?"true":"false"}
            @click=${()=>this.#b("checks")}>${s?"Hide":"Show"}</button></p>`:h}
        ${r?this.#z(t.passing):h}
      </div></div>
      ${l}`}#z(e){return e.map(t=>d`<div class="pair" data-row=${t.name}><span>${t.name}</span><span
      class="d">${t.detail??""}</span></div>`)}#X(e){let t=Mi(e,this.checks);return t.length===0?h:d`<div class="r" data-line="Checks"><span class="k">Checks</span><div class="f"><p>${t.map((s,o)=>d`${o?", ":""}<span class=${s.weight==="heavy"?"heavy":s.weight==="dim"?"d":""}>${s.text}</span>`)}</p></div></div>`}#j(e,t){let s=this.showing!==null&&this.showing.module===e?this.showing:null,o=s!==null&&s.hold.held;return d`<div class="r" data-line="Components"><span class="k">Components</span><div class="f">
        <div class="top"><span>${t.titles}</span>${t.blocks.length?d`<button type="button" class="right text"
          data-action="show-components" aria-expanded=${s!==null?"true":"false"}
          @click=${()=>this.#b("components")}>${s!==null?"Hide":"Show"}</button>`:h}</div>
        ${t.refused.map(r=>d`<p class="d">${r}</p>`)}
      </div></div>
      ${s!==null?d`<div class="blocks" ?data-held=${o}>${o&&s.waited.waitedMs()>=nt?d`<p class="reading" data-line="reading">Reading…</p>`:h}<div class="placed"></div></div>`:h}`}#Y(){let e=Hi(this.catalogue,this.value);return e===null?h:d`<section class="moxi-section" data-group="add" aria-labelledby="modules-add">
      ${this.#R("modules-add","add","Could add")}
      <div class="moxi-box">
        <div class="line" data-line="add"><span>${e.line}</span><button type="button" class="moxi-button moxi-quiet moxi-small"
          data-action="show-add" aria-expanded=${this.add?"true":"false"} @click=${()=>this.#$()}
          >${this.add?"Hide":"Show"}<moxi-ui-icon name="chevron"></moxi-ui-icon></button></div>
        ${this.add?d`
          ${e.modules.map(t=>d`<div class="add" data-add=${t.name}>
            <p class="nm">${t.name}</p>
            ${t.summary?d`<p class="more">${t.summary}</p>`:h}
            ${t.with.map(s=>d`<p class="more">${s}</p>`)}
            ${this.#K(t.install)}
          </div>`)}
          ${e.extras.map(t=>d`<div class="add" data-add=${`${t.module}[${t.extra}]`}>
            <p class="nm">${t.title}</p>
            ${t.sentence?d`<p class="more">${t.sentence}</p>`:h}
            ${this.#K(t.install)}
          </div>`)}`:h}
      </div>
    </section>`}#K(e){return e?d`<p class="cmd"><code>${e}</code><button type="button" class="moxi-button moxi-quiet moxi-small" data-action="copy"
      aria-label=${`Copy ${e}`} @click=${()=>{this.#y(e)}}>${this.copied===e?"Copied":"Copy"}</button></p>`:h}};customElements.get(Ki)||customElements.define(Ki,Kt);var L=B(class extends H{constructor(n){if(super(n),n.type!==A.PROPERTY&&n.type!==A.ATTRIBUTE&&n.type!==A.BOOLEAN_ATTRIBUTE)throw Error("The `live` directive is not allowed on child or event bindings");if(!ze(n))throw Error("`live` bindings can only contain a single expression")}render(n){return n}update(n,[i]){if(i===$||i===h)return i;let e=n.element,t=n.name;if(n.type===A.PROPERTY){if(i===e[t])return $}else if(n.type===A.BOOLEAN_ATTRIBUTE){if(!!i===e.hasAttribute(t))return $}else if(n.type===A.ATTRIBUTE&&e.getAttribute(t)===i+"")return $;return je(n),i}});var $e=(n,i)=>{let e=n._$AN;if(e===void 0)return!1;for(let t of e)t._$AO?.(i,!1),$e(t,i);return!0},it=n=>{let i,e;do{if((i=n._$AM)===void 0)break;e=i._$AN,e.delete(n),n=i}while(e?.size===0)},Bi=n=>{for(let i;i=n._$AM;n=i){let e=i._$AN;if(e===void 0)i._$AN=e=new Set;else if(e.has(n))break;e.add(n),xr(i)}};function fr(n){this._$AN!==void 0?(it(this),this._$AM=n,Bi(this)):this._$AM=n}function gr(n,i=!1,e=0){let t=this._$AH,s=this._$AN;if(s!==void 0&&s.size!==0)if(i)if(Array.isArray(t))for(let o=e;o<t.length;o++)$e(t[o],!1),it(t[o]);else t!=null&&($e(t,!1),it(t));else $e(this,n)}var xr=n=>{n.type==A.CHILD&&(n._$AP??=gr,n._$AQ??=fr)},st=class extends H{constructor(){super(...arguments),this._$AN=void 0}_$AT(i,e,t){super._$AT(i,e,t),Bi(this),this.isConnected=i._$AU}_$AO(i,e=!0){i!==this.isConnected&&(this.isConnected=i,i?this.reconnected?.():this.disconnected?.()),e&&($e(this,i),it(this))}setValue(i){if(ze(this._$Ct))this._$Ct._$AI(i,this);else{let e=[...this._$Ct._$AH];e[this._$Ci]=i,this._$Ct._$AI(e,this,0)}}disconnected(){}reconnected(){}};var Wt=new WeakMap,Gi=B(class extends st{render(n){return h}update(n,[i]){let e=i!==this.G;return e&&this.rt(void 0),(e||this.lt!==this.ct)&&(this.G=i,this.ht=n.options?.host,this.rt(this.ct=n.element)),h}rt(n){if(this.G!==void 0)if(this.isConnected||(n=void 0),typeof this.G=="function"){let i=this.ht??globalThis,e=Wt.get(i);e===void 0&&(e=new WeakMap,Wt.set(i,e)),e.get(this.G)!==void 0&&this.G.call(this.ht,void 0),e.set(this.G,n),n!==void 0&&this.G.call(this.ht,n)}else this.G.value=n}get lt(){return typeof this.G=="function"?Wt.get(this.ht??globalThis)?.get(this.G):this.G?.value}disconnected(){this.lt===this.ct&&this.rt(void 0)}reconnected(){this.rt(this.ct)}});import{api as Ce,components as sa,holdLeave as oa,installed as ra,kitStyles as aa,setAddress as uo,setTheme as la,times as co}from"/m/ui/client.js";var Ji="Phone",Xi="No phone is paired.",Yi="The pairing link is too long for a QR code; open it on the phone by hand.",Zi="That pairing code has expired.",Qi="The phone then asks for a name and a passkey. It will read Moxi's pages; it cannot launch, send or change a setting.",qt="Pair a phone",es="Copy the link instead",ts="Activity",ns="Nothing yet.";var br=["internet","tailnet"];function ke(n){return typeof n=="string"&&n!==""?n:null}function is(n){if(typeof n!="object"||n===null)return null;let i=n;if(typeof i.installed!="boolean"||typeof i.switch!="boolean"||typeof i.on!="boolean")return null;let e=typeof i.port=="number"&&Number.isInteger(i.port)?i.port:null,t=typeof i.exposure=="string"&&br.includes(i.exposure)?i.exposure:null;return{installed:i.installed,switch:i.switch,on:i.on,host:ke(i.host),port:e,exposure:t,reads_only:i.reads_only===!0,problem:ke(i.problem)}}function ne(n,i,e){if(n===0)return`No answer from the shell, so ${e} failed.`;if(n===403)return"This browser is signed out.";let t=typeof i=="object"&&i!==null?i:{};return ke(t.refused)??ke(t.conflict)??ke(t.error)??`The shell answered ${n} for ${e}.`}function ss(n,i){return`The phone's state can't be read: ${ne(n,i,"reading it")}`}function os(n){if(!n.switch)return null;if(n.on){let t=[n.host!==null?`At ${n.host}${n.port!==null?`:${n.port}`:""}.`:null,n.reads_only?"Phones read only.":null].filter(s=>s!==null);return t.length>0?t.join(" "):null}let i=n.problem?.trim().replace(/\.+$/,"")??"";return i!==""?`Phones can't reach it now: ${i}.`:"Phones can't reach it now."}function Vt(n){return Number.isFinite(n)&&n>0?n:null}function wr(n,i,e){let t=Vt(n);return t===null?"never":e.near(t,{now:i.getTime()/1e3,sayToday:!0,words:!0})}function vr(n,i){let e=Vt(n);return e===null?"":i.clock(e)}function rs(n,i,e){let t=Vt(n.created),s=[`paired ${t===null?"never":e.date(t,{now:i.getTime()/1e3,words:!0})}`,`last sign-in ${wr(n.used,i,e)}`,n.passkey?"passkey":"no passkey"];return n.stale&&s.push("the address changed; pair it again"),s.join(" · ")}function as(n){return{ask:`Revoke ${n}?`,why:"It is signed out within two seconds and must be paired again to come back.",keep:"Keep it",button:`Revoke ${n}`}}function ls(n){return n.passkey?`Revoked ${n.name}. Its passkey stays on the phone until you remove it in the phone's settings.`:`Revoked ${n.name}.`}function us(n,i){return n.find(e=>!i.has(e.id))??null}function ds(n){return`Paired: ${n}.`}function cs(n,i,e){let t=vr(n,e),s=i==="tailnet"?", and only for a phone on your tailnet":"";return{lead:"Scan this with the phone's camera.",rest:`It works once${t?`, until ${t}`:""}${s}.`}}function ps(n,i,e){let t=new Map(i.map(s=>[s.id,s.name]));return[...n].filter(([,s])=>s.length>0).map(([s,o])=>`${t.get(s)??s} signed in ${o.map(r=>e.moment(r,{showSeconds:!0})).join(", ")}.`)}var ot="moxi-install-choices";import{api as rt,times as at}from"/m/ui/client.js";var hs=[-1,10,16,26,18,24,16,18,22,22,26,30,22,22,24,24,28,28,26,26,26,26,28,28,28,28,28,28,28,28,28,28,28,28,28,28,28,28,28,28,28],ms=[-1,1,1,1,2,2,4,4,4,5,5,5,8,9,9,10,10,11,13,14,16,17,17,18,20,21,23,25,26,28,29,31,33,35,37,38,40,43,45,47,49],yr=0;function R(n,i){return(n>>>i&1)!==0}function fs(n){let i=(16*n+128)*n+64;if(n>=2){let e=Math.floor(n/7)+2;i-=(25*e-10)*e-55,n>=7&&(i-=36)}return i}function $r(n){return Math.floor(fs(n)/8)-hs[n]*ms[n]}function kr(n){if(n===1)return[];let i=Math.floor(n/7)+2,e=Math.floor((n*8+i*3+5)/(i*4-4))*2,t=[6];for(let s=n*4+10;t.length<i;s-=e)t.splice(1,0,s);return t}function Bt(n,i){let e=0;for(let t=7;t>=0;t--)e=e<<1^(e>>>7)*285,e^=(i>>>t&1)*n;return e}function Sr(n){let i=new Array(n).fill(0);i[n-1]=1;let e=1;for(let t=0;t<n;t++){for(let s=0;s<i.length;s++)i[s]=Bt(i[s],e),s+1<i.length&&(i[s]^=i[s+1]);e=Bt(e,2)}return i}function Er(n,i){let e=new Array(i.length).fill(0);for(let t of n){let s=t^e.shift();e.push(0),i.forEach((o,r)=>{e[r]^=Bt(o,s)})}return e}function Ar(n,i){let e=ms[i],t=hs[i],s=Math.floor(fs(i)/8),o=e-s%e,r=Math.floor(s/e),a=Sr(t),l=[];for(let p=0,c=0;p<e;p++){let m=n.slice(c,c+r-t+(p<o?0:1));c+=m.length;let f=Er(m,a);p<o&&m.push(0),l.push(m.concat(f))}let u=[];for(let p=0;p<l[0].length;p++)l.forEach((c,m)=>{(p!==r-t||m>=o)&&u.push(c[p])});return u}function _r(n,i){let e=$r(i)*8,t=[],s=(a,l)=>{for(let u=l-1;u>=0;u--)t.push(a>>>u&1)},o=i<=9?8:16;if(n.length>=2**o)return null;s(4,4),s(n.length,o);for(let a of n)s(a,8);if(t.length>e)return null;s(0,Math.min(4,e-t.length)),s(0,(8-t.length%8)%8);let r=[];for(let a=0;a<t.length;a+=8)r.push(t.slice(a,a+8).reduce((l,u)=>l<<1|u,0));for(let a=236;r.length<e/8;a^=253)r.push(a);return r}var Gt=class{constructor(i){this.version=i,this.size=i*4+17,this.dark=Array.from({length:this.size},()=>new Array(this.size).fill(!1)),this.fixed=Array.from({length:this.size},()=>new Array(this.size).fill(!1))}set(i,e,t){this.dark[e][i]=t,this.fixed[e][i]=!0}patterns(){let{size:i}=this;for(let s=0;s<i;s++)this.set(6,s,s%2===0),this.set(s,6,s%2===0);for(let[s,o]of[[3,3],[i-4,3],[3,i-4]])for(let r=-4;r<=4;r++)for(let a=-4;a<=4;a++){let l=s+a,u=o+r,p=Math.max(Math.abs(a),Math.abs(r));l>=0&&l<i&&u>=0&&u<i&&this.set(l,u,p!==2&&p!==4)}let e=kr(this.version),t=e.length-1;if(e.forEach((s,o)=>e.forEach((r,a)=>{if(!(o===0&&a===0||o===0&&a===t||o===t&&a===0))for(let l=-2;l<=2;l++)for(let u=-2;u<=2;u++)this.set(s+u,r+l,Math.max(Math.abs(u),Math.abs(l))!==1)})),this.format(0),this.version>=7){let s=this.version;for(let r=0;r<12;r++)s=s<<1^(s>>>11)*7973;let o=this.version<<12|s;for(let r=0;r<18;r++){let a=i-11+r%3,l=Math.floor(r/3);this.set(a,l,R(o,r)),this.set(l,a,R(o,r))}}}format(i){let e=yr<<3|i,t=e;for(let r=0;r<10;r++)t=t<<1^(t>>>9)*1335;let s=(e<<10|t)^21522,{size:o}=this;for(let r=0;r<=5;r++)this.set(8,r,R(s,r));this.set(8,7,R(s,6)),this.set(8,8,R(s,7)),this.set(7,8,R(s,8));for(let r=9;r<15;r++)this.set(14-r,8,R(s,r));for(let r=0;r<8;r++)this.set(o-1-r,8,R(s,r));for(let r=8;r<15;r++)this.set(8,o-15+r,R(s,r));this.set(8,o-8,!0)}place(i){let{size:e}=this,t=0;for(let s=e-1;s>=1;s-=2){s===6&&(s=5);for(let o=0;o<e;o++)for(let r=0;r<2;r++){let a=s-r,l=(s+1&2)===0?e-1-o:o;!this.fixed[l][a]&&t<i.length*8&&(this.dark[l][a]=R(i[t>>>3],7-(t&7)),t++)}}}mask(i){for(let e=0;e<this.size;e++)for(let t=0;t<this.size;t++)!this.fixed[e][t]&&Tr[i](t,e)&&(this.dark[e][t]=!this.dark[e][t])}},Tr=[(n,i)=>(n+i)%2===0,(n,i)=>i%2===0,n=>n%3===0,(n,i)=>(n+i)%3===0,(n,i)=>(Math.floor(n/3)+Math.floor(i/2))%2===0,(n,i)=>n*i%2+n*i%3===0,(n,i)=>(n*i%2+n*i%3)%2===0,(n,i)=>((n+i)%2+n*i%3)%2===0];function Rr(n){let i=n.length,e=0,t=[];for(let a=0;a<i;a++)t.push(n[a]),t.push(n.map(l=>l[a]));let s=[!0,!1,!0,!0,!0,!1,!0];for(let a of t){for(let l=0;l<i;){let u=l;for(;u<i&&a[u]===a[l];)u++;u-l>=5&&(e+=u-l-2),l=u}for(let l=0;l+7<=i;l++){if(!s.every((p,c)=>a[l+c]===p))continue;let u=(p,c)=>{for(let m=1;m<=4;m++){let f=p+c*m;if(f>=0&&f<i&&a[f])return!1}return!0};u(l,-1)&&(e+=40),u(l+6,1)&&(e+=40)}}for(let a=0;a+1<i;a++)for(let l=0;l+1<i;l++){let u=n[a][l];u===n[a][l+1]&&u===n[a+1][l]&&u===n[a+1][l+1]&&(e+=3)}let o=i*i,r=n.reduce((a,l)=>a+l.filter(Boolean).length,0);return e+=Math.max(0,Math.ceil(Math.abs(r*20-o*10)/o)-1)*10,e}function gs(n,i){let e=new TextEncoder().encode(n);for(let t=1;t<=40;t++){let s=_r(e,t);if(s===null)continue;let o=Ar(s,t),r=i===void 0?[0,1,2,3,4,5,6,7]:[i],a=null;for(let u of r){let p=new Gt(t);p.patterns(),p.place(o),p.mask(u),p.format(u);let c=r.length===1?0:Rr(p.dark);(a===null||c<a.score)&&(a={mask:u,score:c,dark:p.dark})}let l=a;return{version:t,mask:l.mask,size:t*4+17,dark:l.dark}}throw new RangeError("the text is too long for a QR code")}function xs(n){let i=[];return n.dark.forEach((e,t)=>e.forEach((s,o)=>{s&&i.push(`M${o} ${t}h1v1h-1z`)})),i.join("")}var bs="moxi-ui-phones",Mr=2e3,ie=null;function Nr(n){return at.moment(n,{showSeconds:!0})}var Jt=class extends v{constructor(){super(...arguments);this.state=null;this.pairing=!1;this.#e=null;this.#i=null;this.#t=null;this.#n=new Set;this.#o=!1;this.#u=!1;this.#d=null;this.#g=null;this.#a=!1;this.#s=null;this.#l=null;this.#c=!1;this.#m=null;this.#S=new Map;this.#w=null;this.#p=!1;this.#h=null;this.#x=null;this.#r=null;this.#y=()=>{document.visibilityState==="visible"&&this.#b()}}static{this.styles=k`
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
  `}static{this.properties={state:{attribute:!1},pairing:{type:Boolean}}}#e;#i;#t;#n;#o;#u;#d;#g;#a;#s;#l;#c;#m;#S;#w;#p;#h;#x;#r;#y;connectedCallback(){super.connectedCallback(),document.addEventListener("visibilitychange",this.#y),ie!==null&&ie.code.until*1e3>Date.now()&&(this.#t=ie.code,this.#n=ie.known,this.#o=!0,this.#R()),ie=null,this.#r=setInterval(()=>{this.#b()},3e4),this.#b()}disconnectedCallback(){super.disconnectedCallback(),document.removeEventListener("visibilitychange",this.#y),this.#r!==null&&clearInterval(this.#r),this.#r=null,this.#h!==null&&clearTimeout(this.#h),this.#A(),ie=this.#t!==null&&this.#t.until*1e3>Date.now()?{code:this.#t,known:this.#n}:null}willUpdate(e){e.has("pairing")&&!this.pairing&&(this.#o=!1,this.#t!==null&&(this.#t=null,this.#A()))}updated(e){super.updated(e),this.pairing&&this.#t===null&&!this.#o&&!this.#u&&this.state?.on===!0&&this.#F()}render(){let e=this.#e??[];return d`<div data-part="phones">
      ${this.#i!==null?d`<p class="dim" data-line="devices-failed">${this.#i}
          <button type="button" class="link x" @click=${()=>{this.#b()}}>Try again</button></p>`:this.#e!==null&&e.length===0?d`<p class="dim" data-line="no-phone">${Xi}</p>`:e.map(t=>this.#v(t))}
      ${this.#l!==null?d`<p class="dim" role="status" data-line="revoked">${this.#l}</p>`:h}
      ${this.state?.on===!0?this.#E():h}
      ${this.#_()}
    </div>`}#v(e){let t=this.#g===e.id,s=as(e.name);return d`<div class="dev" data-device=${e.id}>
        <span><span data-line="name">${e.name}</span><span class="d" data-line="device">${rs(e,new Date,at)}</span></span>
        <button type="button" class=${t?"link x":"link"} data-act="revoke" ?disabled=${this.#a}
          @click=${()=>this.#L(e.id)}>Revoke</button>
      </div>
      ${t?d`<div class="devc" data-part="revoke" data-device=${e.id}>
          <span class="msg"><b class="w">${s.ask}</b> ${s.why}
            ${this.#s!==null?d`<span data-line="revoke-failed">${this.#s}</span>`:h}</span>
          <span class="btns"><button type="button" class="link x" ?disabled=${this.#a}
              @click=${()=>this.#D()}>${s.keep}</button>
            <button type="button" class="btn" ?disabled=${this.#a} @click=${()=>{this.#O(e)}}
              >${s.button}</button></span>
        </div>`:h}`}#E(){let e=this.#t,t=this.#d!==null?d`<p class="dim" role="status" data-line="pair-note">${this.#d.text}</p>`:h;if(e===null)return d`<div class="dev"><button type="button" class="link x" data-act="pair" ?disabled=${this.#u}
          @click=${()=>this.#T()}>${qt}</button><span></span></div>${t}`;let s=cs(e.until,this.state?.exposure??null,at),o=e.size+8;return d`<div class="dev"><span>${qt}</span>
        <button type="button" class="link" data-act="close" @click=${()=>this.#k(null)}>Close</button></div>
      <div class=${e.size?"pair":"pair bare"} data-part="pair">
        ${e.size?d`<svg viewBox="-4 -4 ${o} ${o}" role="img" aria-label="Pairing code"
            shape-rendering="crispEdges">
          <rect x="-4" y="-4" width=${o} height=${o} fill="#ffffff"></rect><!-- colour-fixed: scanners need dark on light -->
          <path d=${e.path} fill="#000000"></path><!-- colour-fixed: scanners need dark on light --></svg>`:h}
        <div>
          ${e.size?h:d`<p data-line="too-long">${Yi}</p><p><code>${e.url}</code></p>`}
          <p data-line="scan"><b>${s.lead}</b> ${s.rest}</p>
          <p data-line="then">${Qi}</p>
          <p>${this.#p?d`<span data-line="copied">Copied</span>`:d`<button type="button" class="link" data-act="copy-link" @click=${()=>this.#U(e.url)}
              >${es}</button>`}</p>
        </div>
      </div>${t}`}#_(){return d`<div class="act" data-part="activity"><span>${ts}</span>
        <button type="button" class="link" aria-expanded=${String(this.#c)} @click=${()=>this.#N()}
          >${this.#c?"Hide":"Show"}</button></div>
      ${this.#w!==null?d`<p class="dim" data-line="log-failed">${this.#w}</p>`:h}
      ${this.#c&&this.#w===null&&this.#m!==null?this.#M(this.#m):h}`}#M(e){let t=ps(this.#S,this.#e??[],at);return e.length===0&&t.length===0?d`<p class="dim" data-line="no-activity">${ns}</p>`:d`<ul class="log" data-part="log">
      ${t.map(s=>d`<li data-line="signins">${s}</li>`)}
      ${e.map(s=>d`<li data-line="row">${Nr(s.at)} <b>${s.kind}</b> <code>${s.detail}</code></li>`)}
    </ul>`}async#b(){let e=await rt("ui","api/gateway/devices");if(e.status===200&&Array.isArray(e.data?.devices)){let t=e.data.devices;if(this.#t!==null){let s=us(t,this.#n);s!==null&&this.#k(ds(s.name))}this.#e=t,this.#i=null}else this.#i=ne(e.status,e.data,"reading the phones");this.requestUpdate()}async#$(){let e=await rt("ui","api/gateway/log");e.status===200&&Array.isArray(e.data?.rows)&&Array.isArray(e.data?.signins)?(this.#m=e.data.rows,this.#S=new Map(e.data.signins.map(t=>[t.device,t.at])),this.#w=null):this.#w=ne(e.status,e.data,"reading the activity"),this.requestUpdate()}#N(){this.#c=!this.#c,this.#c||(this.#w=null),this.requestUpdate(),this.#c&&this.#$()}#T(){this.#d=null,this.#o=!1,this.requestUpdate(),this.#C(!0)}async#F(){this.#o=!0,this.#u=!0,this.#d=null,this.requestUpdate();let e=await rt("ui","api/gateway/pair",{});this.#u=!1;let t=e.data?.url;if(e.status!==200||typeof t!="string"){this.#d={text:ne(e.status,e.data,"pairing"),tone:"fail"},this.requestUpdate(),this.#C(!1);return}if(!this.pairing)return;let s=typeof e.data?.until=="number"?e.data.until:Date.now()/1e3+120,o="",r=0;try{let a=gs(t);o=xs(a),r=a.size}catch{}this.#n=new Set((this.#e??[]).map(a=>a.id)),this.#t={url:t,path:o,size:r,until:s},this.#R(),this.requestUpdate()}#k(e){this.#t=null,this.#A(),this.#d=e!==null?{text:e,tone:""}:null,this.requestUpdate(),this.#C(!1)}#C(e){this.dispatchEvent(new CustomEvent("phone-pair",{detail:{open:e}}))}#R(){this.#A(),this.#x=setInterval(()=>{let e=this.#t;e===null?this.#A():Date.now()>e.until*1e3?this.#k(Zi):this.#b()},3e3)}#A(){this.#x!==null&&clearInterval(this.#x),this.#x=null}#U(e){navigator.clipboard?.writeText(e).catch(()=>{}),this.#p=!0,this.#h!==null&&clearTimeout(this.#h),this.#h=setTimeout(()=>{this.#h=null,this.#p=!1,this.requestUpdate()},Mr),this.requestUpdate()}#L(e){this.#g=e,this.#s=null,this.#l=null,this.requestUpdate()}#D(){this.#g=null,this.#s=null,this.requestUpdate()}async#O(e){this.#a=!0,this.#s=null,this.requestUpdate();let t=await rt("ui","api/gateway/revoke",{id:e.id});this.#a=!1,t.status===200?(this.#g=null,this.#l=ls(e)):this.#s=ne(t.status,t.data,"revoking"),this.requestUpdate(),await this.#b(),this.#c&&await this.#$()}};customElements.get(bs)||customElements.define(bs,Jt);var S="moxi";var Or="gateway.",Pr="applies now",Lr={"applies at next start":"Applies at the next start.","turns the daemon on or off now":"Turns its daemon on or off."},Zt="Locked for this run of the shell.",vs="an absolute path",Ir=80,Hr=24,Fr=5;function ys(n){if(typeof n=="string")try{return JSON.parse(n)}catch{return}}function y(n){return ys(n.json)}function se(n){return ys(n.default_json)}function w(n){return typeof n=="string"&&n!==""?n:null}function Ee(n,i){return n==="ui"&&i.name.startsWith(Or)}function Qt(n){return w(n.table_title)!==null}function $s(n){return w(n.table_error)!==null}function en(n){let i=n.install;return i!==null&&typeof i=="object"&&typeof i.question=="string"}function ks(n,i){return Ae(n,i).filter(en)}var Ss="Install choices",Es="Asked once when the module is installed. One not answered yet shows the suggested answer until you confirm it or pick the other.";function As(n){let i=n.question.trim();return`${i.charAt(0).toUpperCase()}${i.slice(1)}?`}function _s(n,i){return`Not answered yet · now ${i?"on":"off"} · suggested ${n.suggested?"on":"off"}`}function Ts(n,i){if(n===0)return"Not answered: no answer from the shell, so the answer may not be written.";if(n===403)return"Not answered: this browser is signed out.";let e=i!==null&&typeof i=="object"?i:{},t=e.refused??e.conflict??e.error;return`Not answered: ${typeof t=="string"&&t!==""?t.replace(/\.$/,""):`the shell answered ${n}`}.`}function Y(n){let i=Array.isArray(n.keys)?n.keys:[];return n.error===null?i:i.filter(Qt)}function Rs(n,i){return n.readonly===!0&&!Qt(i)}function D(n,i,e){return i.filter(t=>typeof t?.name=="string"&&t.needs_absent!==!0&&!w(t.elsewhere)&&!$s(t)&&(e||!Ee(n,t)))}function Ae(n,i){return D(n,i,!1)}function tn(n,i){let e=Number.isInteger(n.count)?n.count:Ae(n.module,n.keys).length;return i?e+D(n.module,n.keys,!0).filter(t=>Ee(n.module,t)).length:e}function oe(n,i){return D(n.module,Y(n),i).filter(e=>e.changed===!0).length}function Z(n){let i=[...new Set(n.filter(e=>e!==S&&e!=="ui"))].sort();return[S,...n.includes("ui")?["ui"]:[],...i]}function nn(n,i,e){let t=0;for(let s of new Set(n)){let o=i.get(s);if(o===void 0)return null;t+=oe(o,e)}return t}function Se(n){return n.length<=1?n.join(""):`${n.slice(0,-1).join(", ")} and ${n[n.length-1]}`}function Yt(n){if(typeof n=="string")return n;if(n!==null&&typeof n=="object"&&!Array.isArray(n)){let i=n.name;if(typeof i=="string"&&i!=="")return i}return JSON.stringify(n)??String(n)}function re(n,i){if(i==null||i==="")return"not set";if(typeof i=="boolean")return i?"on":"off";if(typeof i=="number")return String(i);if(typeof i=="string"){let e=(n.choices??[]).find(t=>t?.value===i);return e?e.words:i}if(Array.isArray(i))return i.length===0?"none":Se(i.map(Yt));if(typeof i=="object"){let e=Object.entries(i);if(n.switch_table===!0){let t=e.filter(([,s])=>s===!0).map(([s])=>s);return t.length===0?"none":Se(t)}return e.length===0?"none":e.map(([t,s])=>`${t} = ${Yt(s)}`).join(", ")}return String(i)}function U(n){return w(n.label)??n.name}function Cs(n){if(typeof n!="string"||n===""||n===Pr)return null;let i=Lr[n];if(i)return i;let e=n.replaceAll("`","");return`${e[0].toUpperCase()}${e.slice(1)}${/[.!?]$/.test(e)?"":"."}`}function sn(n){let i=n.terminal;return i&&typeof i.on=="string"&&typeof i.off=="string"?i:null}function Dr(n){return n.map(i=>typeof i=="string"?i:Yt(i))}function ws(n){return n!==null&&typeof n=="object"&&!Array.isArray(n)}function Ur(n){let i=[];for(let e of n)for(let t of Object.keys(e))i.includes(t)||i.push(t);return i}function zr(n,i){let e=Array.isArray(n.values)?n.values.filter(r=>typeof r=="string"):[],t=new Map((n.choices??[]).map(r=>[r.value,r.words])),s=e.map(r=>({value:r,words:t.get(r)??r})),o=typeof i=="string"?i:"";return o!==""&&!e.includes(o)&&s.push({value:o,words:t.get(o)??o}),{kind:n.pick===!0||e.length>=Fr?"pick":"choices",options:s,selected:o}}function jr(n,i){let e=Array.isArray(i)?i:[],t=se(n),s=e.length>0?e:Array.isArray(t)?t:[];if(s.length>0&&s.every(ws))return{kind:"rows",columns:Ur(s),rows:e.filter(ws).map(r=>({...r}))};let o=Dr(e);return o.every(r=>r.length<=Hr&&!/\s/.test(r))?{kind:"names",items:o}:{kind:"lines",items:o,first:o[0]??""}}function Kr(n){let i=y(n);if(sn(n)||n.clear_only===!0)return{kind:"word",text:re(n,i)};if(n.switch_table===!0)return{kind:"switches",toggles:(Array.isArray(n.entries)?n.entries:[]).filter(t=>typeof t?.key=="string").map(t=>({key:t.key,label:t.name||t.key,on:t.value===!0,line:Cs(t.mark),locked:t.locked===!0}))};switch(n.type){case"bool":return{kind:"switch",on:i===!0};case"enum":return zr(n,i);case"int":case"float":return{kind:"number",text:typeof i=="number"||typeof i=="string"?String(i):"",unit:w(n.unit),whole:n.type==="int"};case"list":return jr(n,i);case"table":return{kind:"toml",text:typeof n.value=="string"?n.value:""};default:{let e=typeof i=="string"?i:typeof n.value=="string"?n.value:"";return e.length>Ir||/[\r\n]/.test(e)?{kind:"long",text:e,first:e.split(/\r?\n/)[0]}:{kind:"text",text:e,path:n.type==="path"}}}}function on(n){let i=[],e=w(n.label)?w(n.line):w(n.line)??w(n.doc);e&&i.push(e);let t=Cs(n.mark);return t&&i.push(t),n.source==="env"&&w(n.env)&&i.push(`Set by ${n.env} in the shell's environment, which wins over the file.`),n.switch_table===!0&&n.declarations==="unavailable"&&w(n.reason)&&i.push(n.reason),n.locked===!0&&n.switch_table!==!0&&i.push(Zt),i}function Wr(n){return n.changed!==!0?null:{words:re(n,se(n)),reset:n.source==="file"&&n.locked!==!0&&sn(n)===null}}function qr(n){let i=sn(n);return i?y(n)===!0?{lead:"Turned off at the terminal:",command:i.off}:{lead:"Turned on at the terminal:",command:i.on}:null}function rn(n){return{name:n.name,label:U(n),labelled:w(n.label)!==null,control:Kr(n),lines:on(n),terminal:qr(n),defaults:Wr(n),locked:n.locked===!0&&n.switch_table!==!0,refused:w(n.refused),warning:w(n.warning)}}function Ms(n){if(!n.some(e=>e.common===!0))return{first:[...n],more:null};let i=n.filter(e=>e.common!==!0);return{first:n.filter(e=>e.common===!0),more:i.length>0?i:null}}function Ns(n){return n.filter(i=>!Qt(i))}function lt(n,i){let e=[];for(let t of n){let s=w(t.table_title);if(s===null||e.some(r=>r.title===s))continue;let o=$s(t);e.push({title:s,line:w(t.table_line),file:w(t.table_file),keys:o?[]:i.filter(r=>r.table_title===s),error:o?w(t.table_error):null,fix:o?w(t.table_fix):null})}return e}function Os(n){return n.file!==null?`${n.title} are kept in ${n.file}`:null}function Ps(n){let i=[];for(let e of n){let t=w(e.group),s=i.find(o=>o.group===t);s?s.keys.push(e):i.push({group:t,keys:[e]})}return i}function Ls(n){let i=[],e=[];for(let o of n){let r=w(o.group);r?i.includes(r)||i.push(r):e.push(U(o))}let t=[...i,...e].map(o=>o.toLowerCase()).join(", "),s=n.filter(o=>o.changed===!0).length;return{text:`${n.length} ${n.length===1?"setting":"settings"}: ${t}`,changed:s>0?`${s} changed`:null}}function Is(n,i,e){return Z(n).map(t=>{let s=i.get(t),o=s!==void 0&&s.error!==null,r=s===void 0?0:oe(s,e);return{module:t,changed:r>0?r:null,unreadable:o}})}function Hs(n){let i=n.filter(t=>t.module===S||t.module==="ui"),e=n.filter(t=>t.module!==S&&t.module!=="ui");return[{label:"Core and shell",entries:i},{label:"Modules",entries:e}].filter(t=>t.entries.length>0)}function Fs(n,i,e){if(n===null)return[];let t=new Set(n).size,s=[{figure:t,text:t===1?" module":" modules"}],o=nn(n,i,e);return o!==null&&s.push({figure:o,text:` ${o===1?"setting":"settings"} changed from their defaults`}),s.push({figure:null,text:"read and written through ",code:"moxi config"}),s}function Ds(n){return n.changed===!0}function Us(n){if(n===void 0)return"reading";let i=lt(n.keys,[]).length>0;return n.error!==null?i?"rows":"unreadable":Ae(n.module,n.keys).length===0&&!i?"empty":"rows"}var zs="Nothing here can be changed on this page.",js=400,an="Reading…";function Ks(n,i){if(n===0)return"No answer from the shell, so the settings could not be read.";if(n===403)return"This browser is signed out.";let e=i!==null&&typeof i=="object"?i:{},t=e.refused??e.conflict??e.error;return typeof t=="string"&&t!==""?t:`The shell answered ${n} for the settings.`}function Ws(n){return`${n.module}'s settings can't be read: ${n.error??""}`}var ln=4,Vs="names, keys, descriptions and values",Bs="Search reads every installed module's settings. Pick a module at the left to see all of its settings.",_e=(n,i)=>`${n} ${i}${n===1?"":"s"}`,Vr=0,Br=1,Gr=2;function un(n){return typeof n=="string"?n.toLowerCase():""}function qs(n,i){return un(U(n)).includes(i)?Vr:un(n.name).includes(i)?Br:[...on(n),re(n,y(n))].some(t=>un(t).includes(i))?Gr:null}function Gs(n,i){let e=i.trim().toLowerCase();if(e==="")return[{text:n,hit:!1}];let t=[],s=n.toLowerCase(),o=0;for(let r=s.indexOf(e);r>=0;r=s.indexOf(e,o))r>o&&t.push({text:n.slice(o,r),hit:!1}),t.push({text:n.slice(r,r+e.length),hit:!0}),o=r+e.length;return o<n.length&&t.push({text:n.slice(o),hit:!1}),t}function Js(n,i){let e=[...new Set(n)].filter(t=>!i.has(t)).length;return e===0?null:`still reading ${_e(e,"module")}`}function Xs(n,i,e,t,s=new Set){let o=n.trim().toLowerCase(),r=[],a=[],l=0;for(let p of Z(i)){let c=e.get(p);if(!c)continue;let m=Y(c);for(let g of m){let b=typeof g.elsewhere=="string"?g.elsewhere:"";b!==""&&qs(g,o)!==null&&!a.includes(b)&&a.push(b)}let f=D(p,m,t).map((g,b)=>({key:g,i:b,rank:qs(g,o)})).filter(g=>g.rank!==null).sort((g,b)=>g.rank-b.rank||g.i-b.i).map(g=>g.key);if(f.length===0)continue;l+=f.length;let x=s.has(p)||f.length<=ln;r.push({module:p,tally:`${f.length} of ${tn(c,t)}`,keys:x?f:f.slice(0,ln),more:x?null:`${f.length-ln} more in ${p} · Show them`})}let u=Js(i,e);return{count:`${_e(l,"setting")} in ${_e(r.length,"module")}`,groups:r,elsewhere:a,none:l===0&&u===null?`No setting matches “${n.trim()}”`:null,reading:u}}function Ys(n,i,e,t){let s=[],o=0;for(let r of Z(n)){let a=i.get(r);if(!a)continue;let l=D(r,Y(a),e).filter(u=>u.changed===!0);l.length!==0&&(o+=l.length,s.push({module:r,tally:`${oe(a,e)} of ${tn(a,e)}`,keys:l,more:null}))}return{count:`${_e(o,"setting")} changed from the default, in ${_e(s.length,"module")}`,back:`Back to ${t}`,groups:s,reading:Js(n,i)}}var Zs="changed";function dn(n,i){let e=n.replace(/^\/+|\/+$/g,"").split("/").filter(Boolean),t={view:"module",module:S,more:!1,pair:!1,missing:null};if(e[0]!=="settings"||e.length===1)return t;let s=e[1],o=e[2]??null;return i.includes(s)?{...t,module:s,more:o==="more",pair:o==="pair"&&s==="ui"}:s===Zs&&e.length===2?{...t,view:"changed"}:{...t,missing:`${s} has no settings here.`}}function ut(n){return n.view==="changed"?`settings/${Zs}`:n.module===S&&!n.more?"settings":n.pair&&n.module==="ui"?`settings/${"ui"}/pair`:`settings/${n.module}${n.more?"/more":""}`}function I(n,i){if(n===i)return!0;if(Array.isArray(n)||Array.isArray(i))return Array.isArray(n)&&Array.isArray(i)&&n.length===i.length&&n.every((e,t)=>I(e,i[t]));if(n!==null&&i!==null&&typeof n=="object"&&typeof i=="object"){let e=n,t=i,s=Object.keys(e);return s.length===Object.keys(t).length&&s.every(o=>o in t&&I(e[o],t[o]))}return!1}function pn(n){try{return JSON.parse(n)}catch{return}}function pt(n){let i=n.trim(),e=Number(i);return i!==""&&Number.isFinite(e)?e:n}function ae(n,i){let e=0;for(let t of n){if(t.name===i)return{key:t,entry:null,value:y(t),position:e};if(t.switch_table===!0&&i.startsWith(`${t.name}.`)){let s=Array.isArray(t.entries)?t.entries:[],o=s.findIndex(r=>r?.key===i);if(o>=0)return{key:t,entry:s[o].name,value:s[o].value===!0,position:e+o/1e3}}e+=1}return null}function Te(n,i){let e=ae(n,i);return e?e.entry===null?U(e.key):`${U(e.key)} ${e.entry}`:i}function hn(n,i,e){let t=ae(n,i);return!t||t.entry!==null?typeof e=="boolean"?e?"on":"off":String(e):re(t.key,e)}function dt(n){return typeof n=="string"?n:JSON.stringify(n)}function eo(n,i){let e=n.hurts;if(!e||i.name!==n.name)return[];let t=U(n),s=y(n),o={name:n.name,confirm:e.confirm,says:e.says};if(n.type==="bool"){let r=e.when==="on";if((e.when==="on"||e.when==="off")&&i.value===r&&s!==r){let a=r?"Turn on":"Turn off";return[{...o,act:a,item:null,ask:`${a} ${t}?`}]}return[]}if(n.type==="list"){let r=Array.isArray(i.value)?i.value:[],a=Array.isArray(s)?s:[];if(e.when==="add")return r.filter(l=>!a.some(u=>I(u,l))).map(l=>({...o,act:"Add",item:dt(l),ask:`Add ${dt(l)} to ${t}?`}));if(e.when==="remove")return a.filter(l=>!r.some(u=>I(u,l))).map(l=>({...o,act:"Remove",item:dt(l),ask:`Remove ${dt(l)} from ${t}?`}))}return[]}function to(n,i){let e=n.hurts;return!e||e.stays!==!0||n.type!=="bool"?!1:e.when==="on"&&i===!0||e.when==="off"&&i===!1}var Jr="Nothing else in this save can hurt.";function ht(n,i){let e=i.flatMap(s=>{let o=ae(n,s.name);return o&&o.entry===null?eo(o.key,s):[]});if(e.length===0)return null;let t=[...new Set(e.map(s=>s.act))];return{asks:e.map(s=>({ask:s.ask,confirm:s.confirm})),rest:Jr,button:t.length===1?`${t[0]} and save`:"Save anyway",back:"Go back"}}function mn(n,i,e){return ht(n,[{name:i,value:e,reset:!1,was:""}])}var ct=class{constructor(){this.held=new Map;this.notes=new Map}module(i){let e=this.held.get(i);return e||this.held.set(i,e=new Map),e}put(i,e){this.module(i).set(e.name,e),this.notes.get(i)?.delete(e.name)}edit(i,e,t){I(t,y(e))?this.undo(i,e.name):this.put(i,{name:e.name,value:t,reset:!1,was:e.json??"null"})}editEntry(i,e,t,s){let o=(Array.isArray(e.entries)?e.entries:[]).find(l=>l?.name===t),r=o?.value===!0,a=o?.key??`${e.name}.${t}`;s===r?this.undo(i,a):this.put(i,{name:a,value:s,reset:!1,was:JSON.stringify(r)})}reset(i,e){this.put(i,{name:e.name,value:se(e),reset:!0,was:e.json??"null"})}undo(i,e){this.held.get(i)?.delete(e),this.notes.get(i)?.delete(e)}discard(i){this.held.delete(i),this.notes.delete(i)}changeOf(i,e){return this.held.get(i)?.get(e)}noteOf(i,e){return this.notes.get(i)?.get(e)}changes(i,e=[]){let t=[...this.held.get(i)?.values()??[]],s=o=>ae(e,o)?.position??Number.MAX_SAFE_INTEGER;return t.map((o,r)=>({change:o,i:r})).sort((o,r)=>s(o.change.name)-s(r.change.name)||o.i-r.i).map(({change:o})=>o)}count(i){return this.held.get(i)?.size??0}modules(){return[...this.held].filter(([,i])=>i.size>0).map(([i])=>i)}total(){return this.modules().reduce((i,e)=>i+this.count(e),0)}body(i,e){let t=this.changes(i,e);return{module:i,keys:t.map(s=>s.name),values:t.map(s=>s.reset?"":JSON.stringify(s.value??null)),resets:t.map(s=>s.reset),was:t.map(s=>s.was)}}refresh(i,e){for(let t of[...this.held.get(i)?.values()??[]]){let s=ae(e,t.name);if(s&&!I(s.value,pn(t.was))){if(!t.reset&&I(s.value,t.value)){this.undo(i,t.name);continue}t.was=JSON.stringify(s.value??null),this.note(i,t.name,{text:io(hn(e,t.name,s.value)),copy:null,still:!1})}}}note(i,e,t){let s=this.notes.get(i);s||this.notes.set(i,s=new Map),s.set(e,t)}answer(i,e,t){for(let s of t){let o=this.changeOf(i,s.key),r=Qr(i,e,s);Xr(s)?(this.held.get(i)?.delete(s.key),this.notes.get(i)?.delete(s.key)):o&&s.outcome==="moved"&&typeof s.problem=="string"&&(o.was=s.problem),r&&this.note(i,s.key,r)}}heldLine(i,e,t){let s=this.changeOf(i,t);if(!s)return null;let o=hn(e,t,pn(s.was));if(this.noteOf(i,t)?.still)return{text:`still ${o}`,hurts:!1};let r=ae(e,t),a=r&&r.entry===null?eo(r.key,s):[];return a.length>0?{text:`not saved · ${a[0].says}`,hurts:!0}:{text:`not saved · was ${o}`,hurts:!1}}};function mt(n,i,e){if(e.switch_table===!0){let o=Array.isArray(e.entries)?e.entries:[];return o.some(r=>n.changeOf(i,r?.key)!==void 0)?{...e,entries:o.map(r=>{let a=n.changeOf(i,r?.key);return a===void 0?r:{...r,value:a.value===!0}})}:e}let t=n.changeOf(i,e.name);if(t===void 0)return e;let s={...e,json:JSON.stringify(t.value??null)};return e.type==="table"&&(t.reset?s.value=e.default??"":typeof t.value=="string"&&(s.value=t.value)),s}function Re(n){return n.outcome==="saved"||n.outcome==="unchanged"||n.outcome==="failed"&&n.finished!==!1&&typeof n.warning=="string"}function Xr(n){return Re(n)||n.outcome==="failed"&&n.finished===!1}function no(n){return n.every(i=>i.outcome==="saved"||i.outcome==="unchanged")}function cn(n){let i=n.trim().replace(/[.\s]+$/,"");return i===""?"":`${i[0].toUpperCase()}${i.slice(1)}.`}function io(n){return`Not saved: it changed since this page read it, to ${n}. Save again to write yours.`}var Yr="The settings file was busy. Save again.",Zr="May not be saved: moxi config did not finish. The row shows what the file holds now.";function Qr(n,i,e){switch(e.outcome){case"saved":case"unchanged":{let t=(Array.isArray(e.lines)?e.lines:[]).filter(s=>s.trim()!=="");return t.length>0?{text:t.join(" "),copy:null,still:!1}:null}case"refused":return{text:["Not saved.",cn(e.problem??""),cn(e.fix??"")].filter(Boolean).join(" "),copy:null,still:!0};case"moved":{let t=typeof e.problem=="string"?pn(e.problem):void 0;return{text:io(hn(i,e.key,t)),copy:null,still:!1}}case"busy":return{text:Yr,copy:null,still:!1};default:if(e.finished===!1)return{text:Zr,copy:null,still:!1};if(typeof e.warning=="string"){let t=`moxi install ${n}`;return{text:`${Te(i,e.key)} is saved, and applying its daemons failed. Run ${t}.`,copy:t,still:!1}}return{text:["Not saved.",cn(e.problem??"")].filter(Boolean).join(" "),copy:null,still:!0}}}function ea(n){let i=(n??"applies now").replaceAll("`","");if(i==="applies at next start")return["applies at the next start","apply at the next start"];if(i==="turns the daemon on or off now")return["turns its daemon on or off now","turn their daemons on or off now"];let e=i.replace(/^applies\b/,"apply").replace(/^turns\b/,"turn").replace(/^starts\b/,"start");return[i,e]}function fn(n,i){return i.clock(n)}function gn(n,i,e){let t=a=>Te(n,a.key),s=i.filter(a=>!Re(a));if(s.length===0){let a=new Map;for(let u of i){let p=u.mark??"applies now";a.set(p,[...a.get(p)??[],t(u)])}let l=[...a].map(([u,p])=>{let[c,m]=ea(u);return`${Se(p)} ${p.length===1?c:m}`});return[`Saved ${e}`,...l].join(" · ")}let o=s.every(a=>a.outcome==="refused"),r=s.length===1?`${t(s[0])} was ${o?"refused":"not saved"}: it says why beside the field`:`${Se(s.map(t))} were ${o?"refused":"not saved"}: each says why beside its field`;return`${i.length-s.length} of ${i.length} saved at ${e} · ${r}`}function so(n){return n===0?"No answer from the shell; nothing may have been saved.":n===403?"This browser is signed out.":`The shell answered ${n}.`}function oo(n,i,e){return e?`Saving ${i.length}…`:i.length===0?"Nothing to save":`${i.length} not saved · ${i.map(t=>Te(n,t.name)).join(", ")}`}var Qs=(n,i)=>`${n} ${i}${n===1?"":"s"}`;function ro(n,i,e){let t=n.modules();if(t.length===0)return null;let s=n.total();return t.length===1&&t[0]===i?{lines:[`Leave Settings with ${Qs(s,"change")} in ${i} not saved? ${e(i).join(", ")}.`],buttons:["Stay","Leave without saving","Save and leave"]}:{lines:[`Leave Settings with ${Qs(s,"change")} not saved?`,...t.map(o=>`${n.count(o)} in ${o}: ${e(o).join(", ")}.`),"Save writes one module at a time."],buttons:["Leave without saving","Stay"]}}var ta="12-hour",na="24-hour";var ia=/^[A-Za-z0-9_+/-]{1,64}$/;function ao(n){return typeof n=="string"&&ia.test(n)?n:null}function lo(n){return n===ta||n===na?n:null}var po="moxi-ui-settings",ua=4,da=2e3,ca=["theme.mode","theme.palette"],pa=["time.zone","time.clock"],ha=["system","light","dark"];function ho(){return{listed:null,sections:new Map,error:null,address:null,pending:new ct,said:new Map,query:"",showAll:new Set,gateway:null,gatewayError:null}}var Me=null,ma=k`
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
  .sw { display: inline-block; position: relative; flex: none; width: 36px; height: 20px; padding: 0; border-radius: 10px;
        border: 1px solid var(--moxi-text-dim); background: var(--moxi-bg-raised); cursor: pointer; }
  .sw::after { content: ""; position: absolute; top: 3px; left: 3px; width: 12px; height: 12px; border-radius: 50%;
               background: var(--moxi-text-dim); }
  .sw[aria-checked="true"] { background: var(--moxi-text); border-color: var(--moxi-text); }
  .sw[aria-checked="true"]::after { left: 19px; background: var(--moxi-bg); }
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
  .set.dg .sw[aria-checked="true"] { background: var(--moxi-danger); border-color: var(--moxi-danger); }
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
`;function fa(n){let i=n.replace(/^\/+|\/+$/g,"").split("/").filter(Boolean);return i[0]==="settings"&&i[1]?i[1]:S}var xn=class extends v{constructor(){super(...arguments);this.route="settings";this.#e=ho();this.#i=null;this.#t=!1;this.#n=null;this.#o=null;this.#u=null;this.#d="";this.#g=0;this.#a=null;this.#s=null;this.#l=null;this.#c=null;this.#m=new Set;this.#S=null;this.#w=new Map;this.#p=null;this.#h=new Map;this.#x=null;this.#r=null;this.#y=new Map;this.#v=null;this.#E=()=>{document.visibilityState==="visible"&&this.#e.listed!==null&&this.#M()}}static{this.styles=[aa,ma]}static{this.properties={route:{type:String}}}#e;#i;#t;#n;#o;#u;#d;#g;#a;#s;#l;#c;#m;#S;#w;#p;#h;#x;#r;#y;#v;#E;connectedCallback(){super.connectedCallback();let e=(this.getAttribute("route")??this.route??"settings").replace(/^\/+|\/+$/g,"");this.route=e,this.#d=location.pathname,document.addEventListener("visibilitychange",this.#E),this.#v=setInterval(()=>{let s=this.#e.address;s?.view==="module"&&s.module==="ui"&&this.#e.query.trim()===""&&this.#N()},3e4);let t=Me!==null&&Me.path===location.pathname?Me.held:null;if(Me=null,t!==null&&t.listed!==null){let s=t.address!==null&&ut(t.address)===e?t.address:null;this.#e={...t,address:s??dn(e,t.listed)},this.#I(),this.#M()}else this.#_()}disconnectedCallback(){super.disconnectedCallback(),document.removeEventListener("visibilitychange",this.#E);for(let t of[this.#n,this.#u])t!==null&&clearTimeout(t);this.#v!==null&&clearInterval(this.#v),this.#v=null;let e=this.#p;this.#p=null,e?.(),Me=location.pathname===this.#d?{path:this.#d,held:this.#e}:null}async#_(){if(this.#i=null,this.#F(),!await this.#$(fa(this.route)))return;let t=this.#e.listed??[];this.#e.address=dn(this.route,t),this.requestUpdate(),!(!this.#e.sections.has(this.#e.address.module)&&!await this.#$(this.#e.address.module))&&await this.#b(Z(t).filter(s=>!this.#e.sections.has(s)))}async#M(){let e=this.#e.address?.module??S;if(!await this.#$(e))return;let t=this.#e.listed??[];await this.#b(Z(t).filter(s=>s!==e))}async#b(e){let t=[...e],s=async()=>{for(let o=t.shift();o!==void 0;o=t.shift())if(!await this.#$(o))return};await Promise.all(Array.from({length:ua},s))}async#$(e){this.#g+=1;let[t]=await Promise.all([Ce("ui",`api/settings?module=${encodeURIComponent(e)}`),e==="ui"?this.#N():null]);this.#g-=1;let s=t.data;if(t.status!==200||!Array.isArray(s?.sections)||!Array.isArray(s?.listed))return this.#e.listed===null&&(this.#i=Ks(t.status,s)),this.requestUpdate(),!1;let o=s.listed.filter(r=>typeof r=="string");this.#e.listed=o,this.#e.error=typeof s.error=="string"&&s.error!==""?s.error:null;for(let r of s.sections)typeof r?.module=="string"&&(this.#e.sections.set(r.module,r),Array.isArray(r.keys)&&this.#e.pending.refresh(r.module,Y(r)));for(let r of[...this.#e.sections.keys()])o.includes(r)||this.#e.sections.delete(r);return this.#I(),this.requestUpdate(),!0}async#N(){let e=await Ce("ui","api/gateway/state"),t=e.status===200?is(e.data):null;this.#e.gateway=t,this.#e.gatewayError=t===null?ss(e.status,e.data):null,this.requestUpdate()}#T(){return this.#e.gateway?.installed===!0}#F(){this.#t=!1,this.#n!==null&&clearTimeout(this.#n),this.#n=setTimeout(()=>{this.#n=null,this.#t=!0,this.requestUpdate()},js)}#k(){this.#e=ho(),this.#I(),this.requestUpdate(),this.#_()}#C(e){this.#e.address=e,this.#e.query="",this.#e.showAll.clear(),this.#s=null,this.#r=null;try{uo("ui",ut(e)),this.#d=location.pathname}catch{}this.requestUpdate()}#R(e,t){e.button!==0||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey||(e.preventDefault(),this.#C({view:"module",module:t,more:!1,pair:!1,missing:null}))}#A(e){e.button!==0||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey||(e.preventDefault(),this.#C({view:"changed",module:this.#e.address?.module??S,more:!1,pair:!1,missing:null}))}#U(e){this.#e.query=e,this.#s=null,this.#r=null,this.requestUpdate()}#L(){this.#e.query="",this.#e.showAll.clear(),this.requestUpdate(),this.updateComplete.then(()=>this.renderRoot.querySelector("[data-part=find] input")?.focus())}#D(){let e=this.#e.address;e!==null&&this.#C({...e,more:!e.more,missing:null})}#O(e){navigator.clipboard?.writeText(e).catch(()=>{}),this.#o=e,this.#u!==null&&clearTimeout(this.#u),this.#u=setTimeout(()=>{this.#u=null,this.#o=null,this.requestUpdate()},da),this.requestUpdate()}#I(){let e=this.#e.pending.total()>0;if(e&&this.#p===null)this.#p=oa(t=>this.#$e(t));else if(!e&&this.#p!==null){let t=this.#p;this.#p=null,this.#l=null,t()}}#P(e){this.#e.said.delete(e),this.#s===e&&(this.#s=null),this.#r?.module===e&&(this.#r=null),this.#I(),this.requestUpdate()}#f(e,t,s){this.#e.pending.edit(e,t,s),this.#P(e)}#J(e,t,s){s===(typeof t.value=="string"?t.value:"")?this.#e.pending.undo(e,t.name):this.#e.pending.edit(e,t,s),this.#P(e)}#H(e,t){let s=y(mt(this.#e.pending,e,t));return Array.isArray(s)?[...s]:[]}#q(e,t){return e.items==="int"||e.items==="float"?pt(t):t}#z(e,t,s){if(this.#S=null,s.trim()===""){this.requestUpdate();return}this.#f(e,t,[...this.#H(e,t),this.#q(t,s.trim())])}#X(e){this.#m.has(e)?this.#m.delete(e):this.#m.add(e),this.requestUpdate()}async#j(e,t=!1){let s=this.#e.sections.get(e);if(s===void 0||this.#a!==null)return null;let o=s.keys,r=this.#e.pending.changes(e,o);if(r.length===0)return null;if(!t&&ht(o,r)!==null)return this.#s=e,this.#r=null,this.requestUpdate(),null;this.#s=null,this.#r=null,this.#a=e,this.#e.said.delete(e),this.requestUpdate();let a=await Ce("ui","api/settings/save",this.#e.pending.body(e,o)),l=a.data,u=null,p=Date.now()/1e3;return a.status===200&&Array.isArray(l?.results)?(u=l.results,this.#e.pending.answer(e,o,u),typeof l.saved_at=="number"&&(p=l.saved_at),this.#e.said.set(e,gn(o,u,fn(p,co)))):this.#e.said.set(e,so(a.status)),this.#a=null,this.requestUpdate(),await this.#$(e),dispatchEvent(new CustomEvent(ot)),e==="ui"&&u?.some(c=>Re(c)&&ca.includes(c.key))&&this.#xe(),e===S&&u?.some(c=>Re(c)&&pa.includes(c.key))&&await this.#be()&&this.#e.said.set(e,gn(o,u,fn(p,co))),this.#I(),this.requestUpdate(),u}#Y(e,t){this.#h.set(e,t),this.#r!==null&&`${this.#r.module}/${this.#r.key}`===e&&(this.#r=null),this.requestUpdate()}async#K(e,t,s,o=!1){if(this.#x!==null)return;if(!o&&mn(this.#e.sections.get(e)?.keys??[],t,s)!==null){this.#r={module:e,key:t,on:s},this.#s=null,this.requestUpdate(),this.updateComplete.then(()=>{this.renderRoot.querySelector("[data-part=save]")?.scrollIntoView({block:"nearest"})});return}this.#r=null;let r=`${e}/${t}`;this.#x=r,this.#y.delete(r),this.requestUpdate();let a=await Ce("ui","api/settings/answer",{module:e,key:t,answer:s?"on":"off"}),l=a.data;a.status===200?(this.#h.delete(r),typeof l?.warning=="string"&&l.warning!==""&&this.#y.set(r,`Answered; ${l.warning}.${typeof l.fix=="string"?` Fix: ${l.fix}`:""}`)):this.#y.set(r,Ts(a.status,l)),this.#x=null,this.requestUpdate(),await this.#$(e),dispatchEvent(new CustomEvent(ot))}#xe(){let e=this.#e.sections.get("ui")?.keys??[],t=o=>{let r=e.find(l=>l.name===o),a=r===void 0?void 0:y(r)??se(r);return typeof a=="string"?a:void 0},s=t("theme.mode");if(!(s===void 0||!ha.includes(s)))try{la(s,t("theme.palette"))}catch{}}async#be(){let e=await Ce("ui","api/times"),t=ao(e.data?.zone),s=lo(e.data?.clock);return e.status!==200||t===null||s===null?!1:(document.documentElement.dataset.timeZone=t,document.documentElement.dataset.clock=s,!0)}async#we(e){let t=await this.#j(e,!0);this.#se(t)}#ve(){this.#s=null,this.#r=null,this.#c=null,this.requestUpdate()}#ye(e){this.#e.pending.discard(e),this.#P(e)}#$e(e){this.#l=e,this.#s=null,this.#r=null,this.requestUpdate(),this.updateComplete.then(()=>{this.renderRoot.querySelector("[data-part=save]")?.scrollIntoView({block:"nearest"})})}#ne(){this.#l=null,this.requestUpdate()}#ie(){let e=this.#l;this.#l=null;for(let t of this.#e.pending.modules())this.#e.pending.discard(t);this.#e.said.clear(),this.#p=null,e?.()}async#ke(e){this.#c=this.#l,this.#l=null;let t=await this.#j(e);this.#se(t)}#se(e){if(this.#s!==null)return;let t=this.#c;this.#c=null,t!==null&&e!==null&&no(e)&&this.#e.pending.total()===0&&t(),this.requestUpdate()}updated(e){super.updated(e),this.#e.address!==null&&this.#n!==null&&this.#e.sections.has(this.#e.address.module)&&(clearTimeout(this.#n),this.#n=null)}render(){if(this.#i!==null)return d`<div class="moxi-page">${this.#oe()}<div class="notice failed" data-part="failed"><span class="mk"><moxi-ui-icon
          name="problem"></moxi-ui-icon></span><div class="words"><p class="sum" data-line="failed">${this.#i}</p>
        <button type="button" class="moxi-button moxi-small" @click=${()=>this.#k()}>Try again</button></div></div></div>`;let e=this.#e.address,t=this.#e.query.trim(),s=this.#e.listed,o;return s!==null&&t!==""?o=this.#Ee(t,s):s!==null&&e?.view==="changed"?o=this.#Ae(s,e.module):o=d`<div class="cols">
        ${this.#ue(!0)}
        <section class="pane" data-part="pane" data-module=${e?.module??h}>${this.#Re()}</section>
      </div>`,d`<div class="moxi-page">${this.#oe()}${this.#Se()}${o}</div>`}#oe(){let e=Fs(this.#e.listed,this.#e.sections,this.#T());return d`<header class="moxi-header"><div>
      <h1 class="moxi-title">Settings</h1>
      ${e.length>0?d`<p class="moxi-summary" data-line="summary">${e.map((t,s)=>d`${s>0?" · ":""}${t.figure!==null?d`<b>${t.figure}</b>`:h}${t.text}${t.code?d`<code>${t.code}</code>`:h}`)}</p>`:h}
    </div></header>`}#Se(){let e=this.#e.query;return d`<div class="moxi-toolbar"><div class="find" data-part="find"><moxi-ui-icon name="find"></moxi-ui-icon>
      <input type="text" aria-label="Find a setting" placeholder="Find a setting" autocomplete="off" spellcheck="false"
        .value=${L(e)} @input=${t=>this.#U(t.target.value)}
        @keydown=${t=>{t.key==="Escape"&&e!==""&&(t.preventDefault(),this.#L())}}>
      ${e!==""?d`<button type="button" class="link dim" data-act="clear" @click=${()=>this.#L()}>Clear</button>`:h}
    </div></div>`}#re(e){return e!==null?d` · <span data-line="partial">${e}</span>`:h}#Ee(e,t){let{sections:s,showAll:o}=this.#e,r=Xs(e,t,s,this.#T(),o),a=u=>d`<div class="resh" data-part="found-head">
      <span data-line="count">${u}</span><span data-line="reads">${Vs}</span></div>`,l=r.elsewhere.map(u=>d`<p class="aside" data-line="elsewhere">${u}</p>`);return r.none!==null?d`${a(r.none)}<div class="cols">
        ${this.#ue(!1)}
        <section class="pane" data-part="help"><p class="note help" data-line="help">${Bs}</p>
          ${l}${this.#l!==null?this.#G(null):h}</section>
      </div>`:d`${a(d`${r.count}${this.#re(r.reading)}`)}
      ${this.#ae(r.groups,e,"found")}
      ${l}
      ${this.#le(r.groups)}`}#Ae(e,t){let s=Ys(e,this.#e.sections,this.#T(),t);return d`<div class="resh" data-part="found-head">
        <span data-line="count">${s.count}${this.#re(s.reading)}</span>
        <a href=${`/m/ui/settings/${t}`} class="back" data-act="back"
          @click=${o=>this.#R(o,t)}>${s.back}</a></div>
      ${this.#ae(s.groups,"","changed")}
      ${this.#le(s.groups)}`}#ae(e,t,s){return e.length===0?h:d`<div class="res" data-part=${s}>${e.map(o=>{let r=this.#e.sections.get(o.module),a=this.#a===o.module;return d`<section class="moxi-section" data-group-of=${o.module}>
        <div class="moxi-section-head"><h2><a href=${`/m/ui/settings/${o.module}`} data-open=${o.module}
            @click=${l=>this.#R(l,o.module)}>${o.module}</a></h2>
          <span class="moxi-note" data-line="tally">${o.tally}</span></div>
        <div class="pane" data-part="group" data-module=${o.module}>
          <div class="moxi-box rows">
            ${o.keys.map(l=>this.#B(r,l,Rs(r,l)||a,t))}
            ${o.more!==null?d`<p class="morein" data-line="more-in">${o.more.replace(/ · Show them$/,"")} · <button
                type="button" class="moxi-button moxi-quiet moxi-small" data-act="show-all"
                @click=${()=>this.#_e(o.module)}>Show them</button></p>`:h}
          </div>
          ${this.#Te(r)}
        </div>
      </section>`})}</div>`}#_e(e){this.#e.showAll.add(e),this.requestUpdate()}#Te(e){let t=e.module;return this.#l!==null?h:this.#e.pending.count(t)>0||this.#a===t||this.#s===t||this.#e.said.has(t)?this.#fe(e,!0):h}#le(e){if(this.#l===null)return h;let t=this.#e.pending.modules(),s=t.length===1&&e.some(o=>o.module===t[0])?t[0]:null;return this.#G(s)}#ue(e){let{listed:t,sections:s,error:o,address:r,pending:a}=this.#e;if(t===null)return d`<nav class="mods" data-part="list" aria-label="Modules" data-reading></nav>`;let l=nn(t,s,this.#T());return d`<nav class="mods" data-part="list" aria-label="Modules" ?data-reading=${l===null}>
      ${Hs(Is(t,s,this.#T())).map(u=>d`<p class="glabel" data-line="group">${u.label}</p>
        ${u.entries.map(p=>{let c=e&&r?.view==="module"&&r.module===p.module,m=a.count(p.module);return d`<a href=${`/m/ui/settings/${p.module}`} data-list=${p.module} class=${m>0?"u":""}
              aria-current=${c?"page":h} @click=${f=>this.#R(f,p.module)}
            >${p.module}${p.changed!==null?d`<span class="moxi-chip moxi-count" data-line="count"
              title=${`${p.changed} changed from the default`}>${p.changed}</span>`:h}</a>
            ${m>0?d`<span class="under" data-line="unsaved">${m} not saved</span>`:h}
            ${p.unreadable?d`<span class="under" data-line="unreadable">can't be read</span>`:h}`})}`)}
      ${l!==null&&l>0?d`<a class="total" href="/m/ui/settings/changed" data-line="changed"
          @click=${u=>this.#A(u)}>All changed<span class="moxi-chip moxi-count"
          >${l}</span></a>`:h}
      ${o!==null?d`<p class="error" data-line="error">${o}</p>`:h}
    </nav>`}#Re(){let e=this.#e.address;if(e===null)return this.#t?d`<p class="note" data-line="reading">${an}</p>`:h;let t=this.#e.sections.get(e.module),s=e.missing!==null?d`<p class="missing" data-line="missing">${e.missing}</p>`:h,o=this.#l!==null?this.#G(e.module):h;switch(Us(t)){case"reading":return d`${this.#t?d`<p class="note" data-line="reading">${an}</p>`:h}${o}${s}`;case"unreadable":{let r=t;return d`${this.#Z(r)}${this.#de(r)}${o}${this.#te(r)}${s}`}case"empty":return d`${this.#Z(t)}<moxi-ui-empty icon="settings" line=${zs}
          data-line="empty"></moxi-ui-empty>${o}${this.#te(t)}${s}`;default:return d`${this.#Z(t)}${this.#Ce(t,e)}${this.#fe(t)}${this.#te(t)}${s}`}}#Z(e){let t=oe(e,this.#T());return d`<div class="phead" data-part="pane-head">
      <h2 data-line="name">${e.module}</h2>
      ${t>0?d`<span class="dim" data-line="changed-count">${t} changed</span>`:h}
      ${e.file?d`<span class="file" data-line="file">Kept in <code>${e.file}</code></span>`:h}
    </div>`}#Q(e,t,s,o,r){return d`<div class="notice" data-part=${e}><span class="mk"><moxi-ui-icon name="problem"></moxi-ui-icon></span>
      <div class="words"><p class="sum" data-line=${t}>${s}</p>
        ${r?d`<p class="fix" data-line=${o}>Fix: <code>${r}</code>
          ${this.#ee(r)}</p>`:h}</div></div>`}#de(e){return this.#Q("unreadable","unreadable",Ws(e),"fix",e.fix||null)}#Ce(e,t){let s=Ae(e.module,e.keys),{first:o,more:r}=Ms(Ns(s).filter(f=>!en(f))),a=this.#a===e.module,l=e.readonly||a,u=e.module==="ui"?this.#Pe(e,t,l):h,p=d`${e.error!==null?this.#de(e):h}${this.#Me(e,l)}`,c=this.#Oe(e,s,a);if(r===null){let f=o.length>0?d`<div class="moxi-box rows" data-part="rows">${this.#V(e,o,l)}</div>`:h;return d`${p}${f}${c}${u}`}let m=Ls(r);return d`${p}<div class="moxi-box rows" data-part="rows">${this.#V(e,o,l)}
      <div class="more" data-part="more" ?data-open=${t.more}>
        <span><b>More</b><span data-line="more">${m.text}${m.changed?` · ${m.changed}`:""}</span></span>
        <button type="button" class="moxi-button moxi-quiet moxi-small" aria-expanded=${String(t.more)}
          @click=${()=>this.#D()}>${t.more?"Hide":"Show"}<moxi-ui-icon name="chevron"></moxi-ui-icon></button>
      </div>
      ${t.more?this.#V(e,r,l):h}</div>${c}${u}`}#Me(e,t){let s=ks(e.module,Y(e));return s.length===0?h:d`<section class="psec inst" data-part="install">
      <div class="sech"><h3 class="subh" data-group="install">${Ss}</h3>
        <p class="tbll" data-line="install-line">${Es}</p></div>
      <div class="moxi-box rows">${s.map(o=>this.#Ne(e,o,t))}</div>
    </section>`}#Ne(e,t,s){let o=t.install,r=e.module,a=`${r}/${t.name}`,l=this.#y.get(a),u=d`<p class="q" data-line="question">${As(o)}</p>`,p=l!==void 0?d`<div class="l2 dl"><span class="said" data-line="answer-said">${l}</span></div>`:h;if(o.answered)return d`<div class="ask" data-install=${t.name} data-answered>${u}${this.#B(e,t,s)}${p}</div>`;let c=rn(t),m=this.#h.get(a)??o.suggested,f=this.#x===a,x=s||c.locked||this.#x!==null,g=d`<code class=${c.labelled?"key":"key own"} data-line="key">${c.name}</code>`;return d`<div class="ask" data-install=${t.name} data-unanswered>
      ${u}
      <div class="set" data-key=${c.name} ?data-locked=${x}>
        <div class="l1">
          <span class="lb">${c.labelled?d`<span data-line="label">${c.label}</span><wbr>${g}`:g}</span>
          <span class="ctl acts">
            <span class="tri" role="radiogroup" aria-label=${c.label} data-control=${c.name}>${[!0,!1].map(b=>d`<button
              type="button" role="radio" data-value=${b?"on":"off"} aria-checked=${String(b===m)}
              ?disabled=${x} @click=${()=>this.#Y(a,b)}>${b?"On":"Off"}</button>`)}</span>
            <button type="button" class="moxi-button" data-act="answer" ?disabled=${x}
              @click=${()=>{this.#K(r,t.name,m)}}>${f?"Answering…":"Confirm"}</button>
          </span>
        </div>
        <div class="l2"><span class="said">${c.lines.map((b,E)=>d`${E>0?" ":""}<span data-line="line">${b}</span>`)}</span></div>
        <div class="l2 dl"><span class="nt" data-line="unanswered">${_s(o,y(t)===!0)}</span></div>
      </div>
      ${p}
    </div>`}#Oe(e,t,s){return lt(e.keys,t).map(o=>d`<section class="psec tbl" data-part="table" data-table=${o.title}>
      <div class="sech"><h3 class="tblh" data-line="table-title">${o.title}</h3>
        ${o.line!==null?d`<p class="tbll" data-line="table-line">${o.line}</p>`:h}</div>
      ${o.error!==null?this.#Q("table-error","table-error",o.error,"table-fix",o.fix):d`<div class="moxi-box rows">${this.#V(e,o.keys,s)}</div>`}
    </section>`)}#Pe(e,t,s){let{gateway:o,gatewayError:r}=this.#e,a=d`<div class="sech"><h3 class="subh" data-group="phone">${Ji}</h3></div>`;if(o===null&&r!==null)return d`<section class="psec" data-part="phone">${a}${this.#Q("phone-failed","phone-failed",r,"",null)}</section>`;if(o?.installed!==!0)return h;let l=D(e.module,e.keys,!0).filter(u=>Ee(e.module,u));return d`<section class="psec" data-part="phone">${a}
      ${l.length>0?d`<div class="moxi-box rows">${l.map(u=>this.#B(e,u,s))}</div>`:h}
      <moxi-ui-phones .state=${o} ?pairing=${t.pair}
        @phone-pair=${u=>this.#Le(u.detail.open)}></moxi-ui-phones>
    </section>`}#Le(e){let t=this.#e.address;if(!(t===null||t.view!=="module"||t.module!=="ui"||t.pair===e)){this.#e.address={...t,pair:e,missing:null};try{uo("ui",ut(this.#e.address)),this.#d=location.pathname}catch{}this.requestUpdate()}}#V(e,t,s){return Ps(t).map(o=>d`
      ${o.group?d`<div class="subh" data-group=${o.group}>${o.group}</div>`:h}
      ${o.keys.map(r=>this.#B(e,r,s))}`)}#B(e,t,s,o=""){let r=e.module,a=this.#e.pending,l=mt(a,r,t),u=rn(l),p=s||u.locked,c=a.heldLine(r,e.keys,u.name),m=a.noteOf(r,u.name),f=c?.hurts===!0||to(t,y(l)),x=this.#o===u.name?d`<span class="copied" data-line="copied">Copied</span>`:h,g=d`<code class=${u.labelled?"key":"key own"} title="Copy the key" role="button" tabindex="0"
        data-line="key" @click=${()=>this.#O(u.name)}
        @keydown=${T=>{(T.key==="Enter"||T.key===" ")&&(T.preventDefault(),this.#O(u.name))}}
      >${this.#W(u.name,o)}</code>`,b=m!==void 0||u.lines.length>0||u.defaults!==null||c!==null,E=["set",c!==null?"un":"",f?"dg":""].filter(Boolean).join(" "),le=m!==void 0||u.lines.length>0,Q=c!==null||u.defaults!==null;return d`<div class=${E} data-key=${u.name} ?data-locked=${p} ?data-held=${c!==null}
        ?data-changed=${Ds(t)}>
      <div class="l1">
        <span class="lb">${u.labelled?d`<span data-line="label">${this.#W(u.label,o)}</span><wbr>${g}`:g}${x}</span>
        <span class="ctl">${this.#He(r,t,u,p)}</span>
      </div>
      ${u.control.kind==="switches"?h:this.#me(r,t,u,p)}
      ${b&&le?d`<div class="l2">
        <span class="said">${m!==void 0?this.#ce(m.text,m.copy):u.lines.map((T,xo)=>d`${xo>0?" ":""}<span data-line="line">${this.#W(T,o)}</span>`)}</span>
      </div>`:h}
      ${b&&Q?d`<div class="l2 dl">${c!==null?this.#pe(r,u.name,c.text,c.hurts):u.defaults!==null?d`<span class="nt" data-line="default">default ${u.defaults.words}${u.defaults.reset?d` · <button type="button" class="small" data-act="reset" ?disabled=${p}
              @click=${()=>{a.reset(r,t),this.#P(r)}}><moxi-ui-icon
              name="reset"></moxi-ui-icon>Reset</button>`:h}</span>`:h}</div>`:h}
      ${u.refused!==null||u.warning!==null?d`<div class="l2 prob"><moxi-ui-icon name="problem"></moxi-ui-icon><span class="said">${u.refused!==null?d`<span data-line="refused">${this.#W(u.refused,o)}</span>`:h}${u.refused!==null&&u.warning!==null?" ":""}${u.warning!==null?d`<span data-line="warning">${this.#W(u.warning,o)}</span>`:h}</span></div>`:h}
      ${this.#Ie(r,t)}
      ${u.terminal!==null?d`<div class="l2"><span class="said"><span data-line="terminal">${u.terminal.lead} <code>${u.terminal.command}</code></span> ${this.#ee(u.terminal.command)}</span></div>`:h}
      ${u.control.kind==="switches"?this.#me(r,t,u,p):h}
    </div>`}#Ie(e,t){let s=this.#e.gateway;if(s===null||!Ee(e,t)||t.name!=="gateway.enabled")return h;let o=os(s);return o!==null?d`<div class="l2"><span class="said" data-line="access">${o}</span></div>`:h}#W(e,t){return t===""?e:Gs(e,t).map(s=>s.hit?d`<span class="hit">${s.text}</span>`:s.text)}#ce(e,t){let s=e.startsWith("Not saved.")?"Not saved.":null;return d`<span data-line="note">${s!==null?d`<b>${s}</b>${e.slice(s.length)}`:e}</span>${t?d` ${this.#ee(t)}`:h}`}#pe(e,t,s,o){let[r,...a]=s.split(" · "),l=r==="not saved"?d`<b>${r}</b>${a.length>0?` · ${a.join(" · ")}`:""}`:s;return d`<span class="nt" data-line="held"><span class=${o?"w":""}>${l}</span> · <button type="button"
      class="small" data-act="undo" ?disabled=${this.#a===e}
      @click=${()=>{this.#e.pending.undo(e,t),this.#P(e)}}>Undo</button></span>`}#ee(e){return this.#o===e?d`<span class="copied" data-line="copied">Copied</span>`:d`<button type="button" class="link" data-act="copy" @click=${()=>this.#O(e)}>Copy</button>`}#He(e,t,s,o){let r=s.control,a=s.name,l=`${e}/${a}`;switch(r.kind){case"switch":return d`<button type="button" class="sw" role="switch" aria-checked=${String(r.on)} aria-label=${s.label}
          data-control=${a} ?disabled=${o} @click=${()=>this.#f(e,t,!r.on)}></button>`;case"choices":return d`<moxi-ui-switch label=${s.label} data-control=${a} value=${r.selected} ?disabled=${o}
          @moxi-switch-change=${u=>this.#f(e,t,u.detail.value)}>
          ${r.options.map(u=>d`<moxi-ui-segment value=${u.value}>${u.words}</moxi-ui-segment>`)}
          </moxi-ui-switch>`;case"pick":return d`<span class="pick"><select class="fld" aria-label=${s.label} data-control=${a} ?disabled=${o}
          .value=${L(r.selected)} @change=${u=>this.#f(e,t,u.target.value)}>${r.options.map(u=>d`<option
            value=${u.value} ?selected=${u.value===r.selected}>${u.words}</option>`)}</select><span
            class="caret" aria-hidden="true">▾</span></span>`;case"number":return d`<input class="fld num" type="text" inputmode=${r.whole?"numeric":"decimal"}
          aria-label=${s.label} data-control=${a} ?disabled=${o}
          .value=${L(this.#he(l,pt,y(mt(this.#e.pending,e,t)),r.text))}
          @input=${u=>{let p=u.target.value;this.#w.set(l,p),this.#f(e,t,pt(p))}}>
          ${r.unit?d`<span class="unit">${r.unit}</span>`:h}`;case"text":return d`<input class="fld txt" type="text" aria-label=${s.label} data-control=${a}
          placeholder=${r.path?vs:h} .value=${L(r.text)} ?disabled=${o}
          @input=${u=>this.#f(e,t,u.target.value)}>`;case"long":case"lines":case"toml":{let u=this.#m.has(l),p=d`<button type="button" class="link" data-act="edit" aria-expanded=${String(u)}
          ?disabled=${o&&!u} @click=${()=>this.#X(l)}>${u?"Done":"Edit"}</button>`;return r.kind==="lines"?d`<span class="dim" data-control=${a}>${r.items.length}
            ${r.items.length===1?"line":"lines"} · ${p}</span>`:d`<span data-control=${a}>${p}</span>`}case"names":{let u=this.#H(e,t);return d`<span class="toks" data-control=${a}>${r.items.length===0?d`<span class="dim" data-line="none">none</span>`:r.items.map((p,c)=>d`<span class="tok" data-item=${p}>${p}<button type="button"
              class="link" aria-label=${`Remove ${p}`} data-act="remove" ?disabled=${o}
              @click=${()=>this.#f(e,t,u.filter((m,f)=>f!==c))}>×</button></span>`)}
          ${this.#S===l?d`<input class="fld add" type="text" aria-label=${`Add to ${s.label}`} data-act="item"
                @keydown=${p=>this.#De(p,e,t)}
                @blur=${p=>this.#z(e,t,p.target.value)}>`:d`<button type="button" class="link dim" data-act="add" ?disabled=${o}
                @click=${()=>this.#Fe(l)}>Add</button>`}</span>`}case"rows":return d`<button type="button" class="link dim" data-control=${a} data-act="add" ?disabled=${o}
          @click=${()=>this.#f(e,t,[...this.#H(e,t),Object.fromEntries(r.columns.map(u=>[u,""]))])}>Add a row</button>`;case"switches":return h;case"word":return d`<span data-control=${a} data-line="word">${r.text}</span>`}}#he(e,t,s,o){let r=this.#w.get(e);return r!==void 0&&I(t(r),s)?r:o}#Fe(e){this.#S=e,this.requestUpdate(),this.updateComplete.then(()=>this.renderRoot.querySelector("input[data-act=item]")?.focus())}#De(e,t,s){let o=e.target;if(e.key==="Enter"){e.preventDefault();let r=o.value;o.value="",this.#z(t,s,r)}else e.key==="Escape"&&(e.preventDefault(),o.value="",this.#S=null,this.requestUpdate())}#me(e,t,s,o){let r=s.control,a=this.#m.has(`${e}/${s.name}`);switch(r.kind){case"long":return a?d`<textarea class="fld" aria-label=${s.label} data-field=${s.name} ?disabled=${o}
            .value=${L(r.text)} @input=${l=>this.#f(e,t,l.target.value)}></textarea>`:d`<span class="wide" data-line="first">${r.first}</span>`;case"toml":return a?d`<textarea class="fld" aria-label=${s.label} data-field=${s.name} ?disabled=${o}
            .value=${L(r.text)} @input=${l=>this.#J(e,t,l.target.value)}></textarea>`:h;case"lines":{if(!a)return r.first?d`<span class="wide" data-line="first">${r.first}</span>`:h;let l=this.#H(e,t);return d`<div class="items" data-field=${s.name}>${r.items.map((u,p)=>d`<div class="item">
            <input class="fld" type="text" aria-label=${`${s.label}, line ${p+1}`} ?disabled=${o}
              .value=${L(u)} @input=${c=>this.#f(e,t,l.map((m,f)=>f===p?this.#q(t,c.target.value):m))}>
            <button type="button" class="link dim" data-act="remove" ?disabled=${o}
              @click=${()=>this.#f(e,t,l.filter((c,m)=>m!==p))}>Remove</button></div>`)}
          <span><button type="button" class="link dim" data-act="add" ?disabled=${o}
            @click=${()=>this.#f(e,t,[...l,""])}>Add a line</button></span></div>`}case"rows":{let l=this.#H(e,t),u=t.json!==void 0?y(t):null,p=(f,x)=>g=>{let b=Array.isArray(u)?u[f]?.[x]:void 0;if(b===void 0||typeof b=="string")return g;try{return JSON.parse(g)}catch{return g}},c=(f,x,g)=>{this.#w.set(`${e}/${s.name}/${f}.${x}`,g);let b=p(f,x)(g);this.#f(e,t,l.map((E,le)=>le===f?{...E,[x]:b}:E))},m=`repeat(${r.columns.length}, minmax(0, 1fr)) auto`;return d`<div class="table" role="table" aria-label=${s.label}
            ${Gi(f=>f?.style.setProperty("grid-template-columns",m))}>
          <div class="trow" role="row">${r.columns.map(f=>d`<span class="h" role="columnheader">${f}</span>`)}<span></span></div>
          ${r.rows.map((f,x)=>d`<div class="trow" role="row">${r.columns.map(g=>d`<input class="fld" type="text"
              aria-label=${`${g}, row ${x+1}`} data-cell=${`${x}.${g}`} ?disabled=${o}
              .value=${L(this.#he(`${e}/${s.name}/${x}.${g}`,p(x,g),f[g],ga(f[g])))}
              @input=${b=>c(x,g,b.target.value)}>`)}
            <button type="button" class="link dim" data-act="remove" ?disabled=${o}
              @click=${()=>this.#f(e,t,l.filter((g,b)=>b!==x))}>Remove</button></div>`)}
        </div>`}case"switches":return d`<div class="entries">${r.toggles.map(l=>this.#Ue(e,t,s,l,o))}</div>`;default:return h}}#Ue(e,t,s,o,r){let a=this.#e.pending,l=this.#e.sections.get(e),u=a.heldLine(e,l?.keys??[t],o.key),p=a.noteOf(e,o.key),c=(Array.isArray(t.entries)?t.entries:[]).find(f=>f?.key===o.key),m=[o.line,o.locked?Zt:null].filter(f=>f!==null);return d`<div class=${u!==null?"entry un":"entry"} data-entry=${o.key}>
      <span>${o.label}</span>
      <button type="button" class="sw" role="switch" aria-checked=${String(o.on)} aria-label=${`${s.label} ${o.label}`}
        data-control=${o.key} ?disabled=${r||o.locked}
        @click=${()=>{a.editEntry(e,t,c?.name??o.label,!o.on),this.#P(e)}}
      ></button>
      ${m.length>0||u!==null||p!==void 0?d`<span class="l2">
        <span class="said">${p!==void 0?this.#ce(p.text,p.copy):m.map(f=>d`<span data-line="line">${f}</span> `)}</span>
        ${u!==null?this.#pe(e,o.key,u.text,u.hurts):h}</span>`:h}
    </div>`}#fe(e,t=!1){let s=e.module;if(this.#l!==null)return this.#G(s);let o=e.keys,a=this.#e.pending.changes(s,o),l=this.#r?.module===s?this.#r:null,u=l!==null?o.find(T=>T.name===l.key):void 0,p=l!==null&&u?.install?.answered===!1?mn(o,l.key,l.on):null;if(l!==null&&p!==null)return this.#ge(p,()=>{this.#K(s,l.key,l.on,!0)});if(this.#s===s){let T=ht(o,a);if(T!==null)return this.#ge(T,()=>{this.#we(s)})}let c=this.#a===s,m=this.#e.said.get(s),f=c||m===void 0?oo(o,a,c):m,[x,...g]=f.split(" · "),b=/^\d+ (not saved|of \d+ saved)/.exec(x),E=t&&b?.[1]==="not saved"?` in ${s}`:"",le=b!==null?d`<b>${b[0]}</b>${E}${x.slice(b[0].length)}${g.length>0?` · ${g.join(" · ")}`:""}`:f,Q=a.length>0&&!c;return d`<div class="savebar"><div class="save" data-part="save" data-state=${c?"saving":Q?"held":"rest"}>
      <p class="msg" data-line="save">${le}</p>
      <span class="btns">${Q?d`<button type="button" class="moxi-button moxi-quiet" @click=${()=>this.#ye(s)}
          >Discard</button>`:h}
        <button type="button" class=${Q?"moxi-button moxi-primary":"moxi-button"} ?disabled=${!Q}
          @click=${()=>{this.#j(s)}}>Save</button></span>
    </div></div>`}#ge(e,t){return d`<div class="savebar"><div class="save conf" data-part="save" data-state="confirm">
      <p class="msg" data-line="save">${e.asks.map((s,o)=>d`${o>0?" ":""}<b class="w"
        data-line="ask">${s.ask}</b> ${s.confirm}`)} ${e.rest}</p>
      <span class="btns"><button type="button" class="moxi-button moxi-quiet" @click=${()=>this.#ve()}>${e.back}</button>
        <button type="button" class="moxi-button wn" @click=${t}>${e.button}</button></span>
    </div></div>`}#G(e){let t=this.#e.pending,o=ro(t,e,c=>{let m=this.#e.sections.get(c)?.keys??[];return t.changes(c,m).map(f=>Te(m,f.name))});if(o===null)return h;let[r,...a]=o.lines,l=o.buttons.includes("Save and leave"),[u,...p]=l?r.split("? "):[r.replace(/\?$/,""),""];return d`<div class="savebar"><div class="save conf" data-part="save" data-state="leave">
      <p class="msg" data-line="save"><b>${u}?</b>${l?` ${p.join("? ")}`:h}
        ${a.map(c=>d`<span data-line="leave">${c}</span>`)}</p>
      <span class="btns">${l?d`<button type="button" class="moxi-button moxi-quiet" @click=${()=>this.#ne()}>Stay</button>
          <button type="button" class="moxi-button moxi-quiet" @click=${()=>this.#ie()}>Leave without saving</button>
          <button type="button" class="moxi-button moxi-primary" @click=${()=>{this.#ke(e)}}
            >Save and leave</button>`:d`<button type="button" class="moxi-button moxi-quiet" @click=${()=>this.#ie()}>Leave without saving</button>
          <button type="button" class="moxi-button" @click=${()=>this.#ne()}>Stay</button>`}</span>
    </div></div>`}#te(e){let t=this.#ze(e.module),s=lt(e.keys,[]).map(Os).filter(o=>o!==null);return d`<div class="foot" data-part="foot">
      <span class="files">${s.map(o=>d`<span class="file" data-line="table-file">${o}</span>`)}</span>
      ${t!==null?d`<a href=${`/m/${e.module}/${t.route}`} data-module=${e.module}
        data-route=${t.route} data-line="page">${t.title}</a>`:h}
    </div>`}#ze(e){if(e==="ui")return{route:"modules",title:"Modules"};if(!ra(e))return null;let t=sa(e).find(s=>s.name==="page");return t?{route:"",title:t.title}:null}};function ga(n){return n==null?"":typeof n=="string"?n:JSON.stringify(n)}customElements.get(po)||customElements.define(po,xn);var xa={home:!1,rightPose:"none",optionsOpen:!1,filter:"needs",rightFilled:!1},yu={...xa};function mo(n){let i=n.replace(/\/+$/,"");return i===""||/^box\/(resume|name|project)\/[^/]+$/.test(i)}function fo(n){let i=n.replace(/\/+$/,"");return i==="modules"||i.startsWith("modules/")}var go="moxi-ui-page",va=k`
  :host { display: block; min-width: 0; }
  h1 { margin: 0 0 calc(var(--moxi-gap) * 2); font-size: 1.4em; }
  p { margin: 0; overflow-wrap: anywhere; }
  a { color: var(--moxi-accent); }
  .bar { display: flex; flex-wrap: wrap; align-items: baseline; gap: var(--moxi-gap) calc(var(--moxi-gap) * 2);
         margin-bottom: calc(var(--moxi-gap) * 2); }
  .dim { color: var(--moxi-text-dim); }
  :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
`,bn=class extends v{constructor(){super(...arguments);this.route="";this.#e="none";this.#i=""}static{this.styles=va}static{this.properties={route:{type:String}}}#e;#i;connectedCallback(){super.connectedCallback();let e=(this.getAttribute("route")??this.route??"").replace(/^\/+|\/+$/g,"");this.#i=e,mo(e)?this.#e="home":fo(e)?this.#e="modules":e==="settings"||e.startsWith("settings/")?this.#e="settings":this.#e="none"}render(){return this.#e==="home"?d`<moxi-ui-home></moxi-ui-home>`:this.#e==="modules"?d`<moxi-ui-modules route=${this.#i}></moxi-ui-modules>`:this.#e==="settings"?this.#n():d`<h1>Nothing is here</h1>
      <p>${this.#t("ui","modules","Open the Modules page")}.</p>`}#t(e,t,s){return d`<a href=${`/m/${e}/${t}`} @click=${o=>{o.button!==0||o.metaKey||o.ctrlKey||o.shiftKey||o.altKey||(o.preventDefault(),wa(e,t))}}>${s}</a>`}#n(){return ba()?d`<p class="dim" data-line="desk">Settings are changed at the desk, on the computer's Moxi page.</p>
        <div class="bar">${this.#t("ui","","Home")}</div>`:d`<moxi-ui-settings route=${this.#i}></moxi-ui-settings>`}};customElements.get(go)||customElements.define(go,bn);export{bn as UiPage};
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
