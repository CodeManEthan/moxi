var wt=globalThis,kt=wt.ShadowRoot&&(wt.ShadyCSS===void 0||wt.ShadyCSS.nativeShadow)&&"adoptedStyleSheets"in Document.prototype&&"replace"in CSSStyleSheet.prototype,Zt=Symbol(),Ge=new WeakMap,lt=class{constructor(n,e,s){if(this._$cssResult$=!0,s!==Zt)throw Error("CSSResult is not constructable. Use `unsafeCSS` or `css` instead.");this.cssText=n,this.t=e}get styleSheet(){let n=this.o,e=this.t;if(kt&&n===void 0){let s=e!==void 0&&e.length===1;s&&(n=Ge.get(e)),n===void 0&&((this.o=n=new CSSStyleSheet).replaceSync(this.cssText),s&&Ge.set(e,n))}return n}toString(){return this.cssText}},at=t=>new lt(typeof t=="string"?t:t+"",void 0,Zt),G=(t,...n)=>{let e=t.length===1?t[0]:n.reduce((s,i,o)=>s+(r=>{if(r._$cssResult$===!0)return r.cssText;if(typeof r=="number")return r;throw Error("Value passed to 'css' function must be a 'css' function result: "+r+". Use 'unsafeCSS' to pass non-literal values, but take care to ensure page security.")})(i)+t[o+1],t[0]);return new lt(e,t,Zt)},We=(t,n)=>{if(kt)t.adoptedStyleSheets=n.map(e=>e instanceof CSSStyleSheet?e:e.styleSheet);else for(let e of n){let s=document.createElement("style"),i=wt.litNonce;i!==void 0&&s.setAttribute("nonce",i),s.textContent=e.cssText,t.appendChild(s)}},te=kt?t=>t:t=>t instanceof CSSStyleSheet?(n=>{let e="";for(let s of n.cssRules)e+=s.cssText;return at(e)})(t):t;var{is:ti,defineProperty:ei,getOwnPropertyDescriptor:ni,getOwnPropertyNames:si,getOwnPropertySymbols:ii,getPrototypeOf:oi}=Object,At=globalThis,ze=At.trustedTypes,ri=ze?ze.emptyScript:"",li=At.reactiveElementPolyfillSupport,dt=(t,n)=>t,ee={toAttribute(t,n){switch(n){case Boolean:t=t?ri:null;break;case Object:case Array:t=t==null?t:JSON.stringify(t)}return t},fromAttribute(t,n){let e=t;switch(n){case Boolean:e=t!==null;break;case Number:e=t===null?null:Number(t);break;case Object:case Array:try{e=JSON.parse(t)}catch{e=null}}return e}},Ye=(t,n)=>!ti(t,n),Xe={attribute:!0,type:String,converter:ee,reflect:!1,useDefault:!1,hasChanged:Ye};Symbol.metadata??=Symbol("metadata"),At.litPropertyMetadata??=new WeakMap;var O=class extends HTMLElement{static addInitializer(n){this._$Ei(),(this.l??=[]).push(n)}static get observedAttributes(){return this.finalize(),this._$Eh&&[...this._$Eh.keys()]}static createProperty(n,e=Xe){if(e.state&&(e.attribute=!1),this._$Ei(),this.prototype.hasOwnProperty(n)&&((e=Object.create(e)).wrapped=!0),this.elementProperties.set(n,e),!e.noAccessor){let s=Symbol(),i=this.getPropertyDescriptor(n,s,e);i!==void 0&&ei(this.prototype,n,i)}}static getPropertyDescriptor(n,e,s){let{get:i,set:o}=ni(this.prototype,n)??{get(){return this[e]},set(r){this[e]=r}};return{get:i,set(r){let l=i?.call(this);o?.call(this,r),this.requestUpdate(n,l,s)},configurable:!0,enumerable:!0}}static getPropertyOptions(n){return this.elementProperties.get(n)??Xe}static _$Ei(){if(this.hasOwnProperty(dt("elementProperties")))return;let n=oi(this);n.finalize(),n.l!==void 0&&(this.l=[...n.l]),this.elementProperties=new Map(n.elementProperties)}static finalize(){if(this.hasOwnProperty(dt("finalized")))return;if(this.finalized=!0,this._$Ei(),this.hasOwnProperty(dt("properties"))){let e=this.properties,s=[...si(e),...ii(e)];for(let i of s)this.createProperty(i,e[i])}let n=this[Symbol.metadata];if(n!==null){let e=litPropertyMetadata.get(n);if(e!==void 0)for(let[s,i]of e)this.elementProperties.set(s,i)}this._$Eh=new Map;for(let[e,s]of this.elementProperties){let i=this._$Eu(e,s);i!==void 0&&this._$Eh.set(i,e)}this.elementStyles=this.finalizeStyles(this.styles)}static finalizeStyles(n){let e=[];if(Array.isArray(n)){let s=new Set(n.flat(1/0).reverse());for(let i of s)e.unshift(te(i))}else n!==void 0&&e.push(te(n));return e}static _$Eu(n,e){let s=e.attribute;return s===!1?void 0:typeof s=="string"?s:typeof n=="string"?n.toLowerCase():void 0}constructor(){super(),this._$Ep=void 0,this.isUpdatePending=!1,this.hasUpdated=!1,this._$Em=null,this._$Ev()}_$Ev(){this._$ES=new Promise(n=>this.enableUpdating=n),this._$AL=new Map,this._$E_(),this.requestUpdate(),this.constructor.l?.forEach(n=>n(this))}addController(n){(this._$EO??=new Set).add(n),this.renderRoot!==void 0&&this.isConnected&&n.hostConnected?.()}removeController(n){this._$EO?.delete(n)}_$E_(){let n=new Map,e=this.constructor.elementProperties;for(let s of e.keys())this.hasOwnProperty(s)&&(n.set(s,this[s]),delete this[s]);n.size>0&&(this._$Ep=n)}createRenderRoot(){let n=this.shadowRoot??this.attachShadow(this.constructor.shadowRootOptions);return We(n,this.constructor.elementStyles),n}connectedCallback(){this.renderRoot??=this.createRenderRoot(),this.enableUpdating(!0),this._$EO?.forEach(n=>n.hostConnected?.())}enableUpdating(n){}disconnectedCallback(){this._$EO?.forEach(n=>n.hostDisconnected?.())}attributeChangedCallback(n,e,s){this._$AK(n,s)}_$ET(n,e){let s=this.constructor.elementProperties.get(n),i=this.constructor._$Eu(n,s);if(i!==void 0&&s.reflect===!0){let o=(s.converter?.toAttribute!==void 0?s.converter:ee).toAttribute(e,s.type);this._$Em=n,o==null?this.removeAttribute(i):this.setAttribute(i,o),this._$Em=null}}_$AK(n,e){let s=this.constructor,i=s._$Eh.get(n);if(i!==void 0&&this._$Em!==i){let o=s.getPropertyOptions(i),r=typeof o.converter=="function"?{fromAttribute:o.converter}:o.converter?.fromAttribute!==void 0?o.converter:ee;this._$Em=i;let l=r.fromAttribute(e,o.type);this[i]=l??this._$Ej?.get(i)??l,this._$Em=null}}requestUpdate(n,e,s,i=!1,o){if(n!==void 0){let r=this.constructor;if(i===!1&&(o=this[n]),s??=r.getPropertyOptions(n),!((s.hasChanged??Ye)(o,e)||s.useDefault&&s.reflect&&o===this._$Ej?.get(n)&&!this.hasAttribute(r._$Eu(n,s))))return;this.C(n,e,s)}this.isUpdatePending===!1&&(this._$ES=this._$EP())}C(n,e,{useDefault:s,reflect:i,wrapped:o},r){s&&!(this._$Ej??=new Map).has(n)&&(this._$Ej.set(n,r??e??this[n]),o!==!0||r!==void 0)||(this._$AL.has(n)||(this.hasUpdated||s||(e=void 0),this._$AL.set(n,e)),i===!0&&this._$Em!==n&&(this._$Eq??=new Set).add(n))}async _$EP(){this.isUpdatePending=!0;try{await this._$ES}catch(e){Promise.reject(e)}let n=this.scheduleUpdate();return n!=null&&await n,!this.isUpdatePending}scheduleUpdate(){return this.performUpdate()}performUpdate(){if(!this.isUpdatePending)return;if(!this.hasUpdated){if(this.renderRoot??=this.createRenderRoot(),this._$Ep){for(let[i,o]of this._$Ep)this[i]=o;this._$Ep=void 0}let s=this.constructor.elementProperties;if(s.size>0)for(let[i,o]of s){let{wrapped:r}=o,l=this[i];r!==!0||this._$AL.has(i)||l===void 0||this.C(i,void 0,o,l)}}let n=!1,e=this._$AL;try{n=this.shouldUpdate(e),n?(this.willUpdate(e),this._$EO?.forEach(s=>s.hostUpdate?.()),this.update(e)):this._$EM()}catch(s){throw n=!1,this._$EM(),s}n&&this._$AE(e)}willUpdate(n){}_$AE(n){this._$EO?.forEach(e=>e.hostUpdated?.()),this.hasUpdated||(this.hasUpdated=!0,this.firstUpdated(n)),this.updated(n)}_$EM(){this._$AL=new Map,this.isUpdatePending=!1}get updateComplete(){return this.getUpdateComplete()}getUpdateComplete(){return this._$ES}shouldUpdate(n){return!0}update(n){this._$Eq&&=this._$Eq.forEach(e=>this._$ET(e,this[e])),this._$EM()}updated(n){}firstUpdated(n){}};O.elementStyles=[],O.shadowRootOptions={mode:"open"},O[dt("elementProperties")]=new Map,O[dt("finalized")]=new Map,li?.({ReactiveElement:O}),(At.reactiveElementVersions??=[]).push("2.1.2");var se=globalThis,Qe=t=>t,_t=se.trustedTypes,Je=_t?_t.createPolicy("lit-html",{createHTML:t=>t}):void 0,ie="$lit$",N=`lit$${Math.random().toFixed(9).slice(2)}$`,oe="?"+N,ai=`<${oe}>`,X=document,ct=()=>X.createComment(""),pt=t=>t===null||typeof t!="object"&&typeof t!="function",re=Array.isArray,on=t=>re(t)||typeof t?.[Symbol.iterator]=="function",ne=`[ 	
\f\r]`,ut=/<(?:(!--|\/[^a-zA-Z])|(\/?[a-zA-Z][^>\s]*)|(\/?$))/g,Ze=/-->/g,tn=/>/g,W=RegExp(`>|${ne}(?:([^\\s"'>=/]+)(${ne}*=${ne}*(?:[^ 	
\f\r"'\`<>=]|("|')|))|$)`,"g"),en=/'/g,nn=/"/g,rn=/^(?:script|style|textarea|title)$/i,le=t=>(n,...e)=>({_$litType$:t,strings:n,values:e}),d=le(1),Vo=le(2),Bo=le(3),S=Symbol.for("lit-noChange"),p=Symbol.for("lit-nothing"),sn=new WeakMap,z=X.createTreeWalker(X,129);function ln(t,n){if(!re(t)||!t.hasOwnProperty("raw"))throw Error("invalid template strings array");return Je!==void 0?Je.createHTML(n):n}var an=(t,n)=>{let e=t.length-1,s=[],i,o=n===2?"<svg>":n===3?"<math>":"",r=ut;for(let l=0;l<e;l++){let a=t[l],u,m,c=-1,f=0;for(;f<a.length&&(r.lastIndex=f,m=r.exec(a),m!==null);)f=r.lastIndex,r===ut?m[1]==="!--"?r=Ze:m[1]!==void 0?r=tn:m[2]!==void 0?(rn.test(m[2])&&(i=RegExp("</"+m[2],"g")),r=W):m[3]!==void 0&&(r=W):r===W?m[0]===">"?(r=i??ut,c=-1):m[1]===void 0?c=-2:(c=r.lastIndex-m[2].length,u=m[1],r=m[3]===void 0?W:m[3]==='"'?nn:en):r===nn||r===en?r=W:r===Ze||r===tn?r=ut:(r=W,i=void 0);let h=r===W&&t[l+1].startsWith("/>")?" ":"";o+=r===ut?a+ai:c>=0?(s.push(u),a.slice(0,c)+ie+a.slice(c)+N+h):a+N+(c===-2?l:h)}return[ln(t,o+(t[e]||"<?>")+(n===2?"</svg>":n===3?"</math>":"")),s]},ht=class t{constructor({strings:n,_$litType$:e},s){let i;this.parts=[];let o=0,r=0,l=n.length-1,a=this.parts,[u,m]=an(n,e);if(this.el=t.createElement(u,s),z.currentNode=this.el.content,e===2||e===3){let c=this.el.content.firstChild;c.replaceWith(...c.childNodes)}for(;(i=z.nextNode())!==null&&a.length<l;){if(i.nodeType===1){if(i.hasAttributes())for(let c of i.getAttributeNames())if(c.endsWith(ie)){let f=m[r++],h=i.getAttribute(c).split(N),g=/([.?@])?(.*)/.exec(f);a.push({type:1,index:o,name:g[2],strings:h,ctor:g[1]==="."?Et:g[1]==="?"?Rt:g[1]==="@"?Pt:Q}),i.removeAttribute(c)}else c.startsWith(N)&&(a.push({type:6,index:o}),i.removeAttribute(c));if(rn.test(i.tagName)){let c=i.textContent.split(N),f=c.length-1;if(f>0){i.textContent=_t?_t.emptyScript:"";for(let h=0;h<f;h++)i.append(c[h],ct()),z.nextNode(),a.push({type:2,index:++o});i.append(c[f],ct())}}}else if(i.nodeType===8)if(i.data===oe)a.push({type:2,index:o});else{let c=-1;for(;(c=i.data.indexOf(N,c+1))!==-1;)a.push({type:7,index:o}),c+=N.length-1}o++}}static createElement(n,e){let s=X.createElement("template");return s.innerHTML=n,s}};function Y(t,n,e=t,s){if(n===S)return n;let i=s!==void 0?e._$Co?.[s]:e._$Cl,o=pt(n)?void 0:n._$litDirective$;return i?.constructor!==o&&(i?._$AO?.(!1),o===void 0?i=void 0:(i=new o(t),i._$AT(t,e,s)),s!==void 0?(e._$Co??=[])[s]=i:e._$Cl=i),i!==void 0&&(n=Y(t,i._$AS(t,n.values),i,s)),n}var St=class{constructor(n,e){this._$AV=[],this._$AN=void 0,this._$AD=n,this._$AM=e}get parentNode(){return this._$AM.parentNode}get _$AU(){return this._$AM._$AU}u(n){let{el:{content:e},parts:s}=this._$AD,i=(n?.creationScope??X).importNode(e,!0);z.currentNode=i;let o=z.nextNode(),r=0,l=0,a=s[0];for(;a!==void 0;){if(r===a.index){let u;a.type===2?u=new tt(o,o.nextSibling,this,n):a.type===1?u=new a.ctor(o,a.name,a.strings,this,n):a.type===6&&(u=new jt(o,this,n)),this._$AV.push(u),a=s[++l]}r!==a?.index&&(o=z.nextNode(),r++)}return z.currentNode=X,i}p(n){let e=0;for(let s of this._$AV)s!==void 0&&(s.strings!==void 0?(s._$AI(n,s,e),e+=s.strings.length-2):s._$AI(n[e])),e++}},tt=class t{get _$AU(){return this._$AM?._$AU??this._$Cv}constructor(n,e,s,i){this.type=2,this._$AH=p,this._$AN=void 0,this._$AA=n,this._$AB=e,this._$AM=s,this.options=i,this._$Cv=i?.isConnected??!0}get parentNode(){let n=this._$AA.parentNode,e=this._$AM;return e!==void 0&&n?.nodeType===11&&(n=e.parentNode),n}get startNode(){return this._$AA}get endNode(){return this._$AB}_$AI(n,e=this){n=Y(this,n,e),pt(n)?n===p||n==null||n===""?(this._$AH!==p&&this._$AR(),this._$AH=p):n!==this._$AH&&n!==S&&this._(n):n._$litType$!==void 0?this.$(n):n.nodeType!==void 0?this.T(n):on(n)?this.k(n):this._(n)}O(n){return this._$AA.parentNode.insertBefore(n,this._$AB)}T(n){this._$AH!==n&&(this._$AR(),this._$AH=this.O(n))}_(n){this._$AH!==p&&pt(this._$AH)?this._$AA.nextSibling.data=n:this.T(X.createTextNode(n)),this._$AH=n}$(n){let{values:e,_$litType$:s}=n,i=typeof s=="number"?this._$AC(n):(s.el===void 0&&(s.el=ht.createElement(ln(s.h,s.h[0]),this.options)),s);if(this._$AH?._$AD===i)this._$AH.p(e);else{let o=new St(i,this),r=o.u(this.options);o.p(e),this.T(r),this._$AH=o}}_$AC(n){let e=sn.get(n.strings);return e===void 0&&sn.set(n.strings,e=new ht(n)),e}k(n){re(this._$AH)||(this._$AH=[],this._$AR());let e=this._$AH,s,i=0;for(let o of n)i===e.length?e.push(s=new t(this.O(ct()),this.O(ct()),this,this.options)):s=e[i],s._$AI(o),i++;i<e.length&&(this._$AR(s&&s._$AB.nextSibling,i),e.length=i)}_$AR(n=this._$AA.nextSibling,e){for(this._$AP?.(!1,!0,e);n!==this._$AB;){let s=Qe(n).nextSibling;Qe(n).remove(),n=s}}setConnected(n){this._$AM===void 0&&(this._$Cv=n,this._$AP?.(n))}},Q=class{get tagName(){return this.element.tagName}get _$AU(){return this._$AM._$AU}constructor(n,e,s,i,o){this.type=1,this._$AH=p,this._$AN=void 0,this.element=n,this.name=e,this._$AM=i,this.options=o,s.length>2||s[0]!==""||s[1]!==""?(this._$AH=Array(s.length-1).fill(new String),this.strings=s):this._$AH=p}_$AI(n,e=this,s,i){let o=this.strings,r=!1;if(o===void 0)n=Y(this,n,e,0),r=!pt(n)||n!==this._$AH&&n!==S,r&&(this._$AH=n);else{let l=n,a,u;for(n=o[0],a=0;a<o.length-1;a++)u=Y(this,l[s+a],e,a),u===S&&(u=this._$AH[a]),r||=!pt(u)||u!==this._$AH[a],u===p?n=p:n!==p&&(n+=(u??"")+o[a+1]),this._$AH[a]=u}r&&!i&&this.j(n)}j(n){n===p?this.element.removeAttribute(this.name):this.element.setAttribute(this.name,n??"")}},Et=class extends Q{constructor(){super(...arguments),this.type=3}j(n){this.element[this.name]=n===p?void 0:n}},Rt=class extends Q{constructor(){super(...arguments),this.type=4}j(n){this.element.toggleAttribute(this.name,!!n&&n!==p)}},Pt=class extends Q{constructor(n,e,s,i,o){super(n,e,s,i,o),this.type=5}_$AI(n,e=this){if((n=Y(this,n,e,0)??p)===S)return;let s=this._$AH,i=n===p&&s!==p||n.capture!==s.capture||n.once!==s.once||n.passive!==s.passive,o=n!==p&&(s===p||i);i&&this.element.removeEventListener(this.name,this,s),o&&this.element.addEventListener(this.name,this,n),this._$AH=n}handleEvent(n){typeof this._$AH=="function"?this._$AH.call(this.options?.host??this.element,n):this._$AH.handleEvent(n)}},jt=class{constructor(n,e,s){this.element=n,this.type=6,this._$AN=void 0,this._$AM=e,this.options=s}get _$AU(){return this._$AM._$AU}_$AI(n){Y(this,n)}},dn={M:ie,P:N,A:oe,C:1,L:an,R:St,D:on,V:Y,I:tt,H:Q,N:Rt,U:Pt,B:Et,F:jt},di=se.litHtmlPolyfillSupport;di?.(ht,tt),(se.litHtmlVersions??=[]).push("3.3.3");var un=(t,n,e)=>{let s=e?.renderBefore??n,i=s._$litPart$;if(i===void 0){let o=e?.renderBefore??null;s._$litPart$=i=new tt(n.insertBefore(ct(),o),o,void 0,e??{})}return i._$AI(t),i};var ae=globalThis,C=class extends O{constructor(){super(...arguments),this.renderOptions={host:this},this._$Do=void 0}createRenderRoot(){let n=super.createRenderRoot();return this.renderOptions.renderBefore??=n.firstChild,n}update(n){let e=this.render();this.hasUpdated||(this.renderOptions.isConnected=this.isConnected),super.update(n),this._$Do=un(e,this.renderRoot,this.renderOptions)}connectedCallback(){super.connectedCallback(),this._$Do?.setConnected(!0)}disconnectedCallback(){super.disconnectedCallback(),this._$Do?.setConnected(!1)}render(){return S}};C._$litElement$=!0,C.finalized=!0,ae.litElementHydrateSupport?.({LitElement:C});var ui=ae.litElementPolyfillSupport;ui?.({LitElement:C});(ae.litElementVersions??=[]).push("4.2.2");var F={ATTRIBUTE:1,CHILD:2,PROPERTY:3,BOOLEAN_ATTRIBUTE:4,EVENT:5,ELEMENT:6},et=t=>(...n)=>({_$litDirective$:t,values:n}),H=class{constructor(n){}get _$AU(){return this._$AM._$AU}_$AT(n,e,s){this._$Ct=n,this._$AM=e,this._$Ci=s}_$AS(n,e){return this.update(n,e)}update(n,e){return this.render(...e)}};var{I:ci}=dn,cn=t=>t;var hn=t=>t.strings===void 0,pn=()=>document.createComment(""),nt=(t,n,e)=>{let s=t._$AA.parentNode,i=n===void 0?t._$AB:n._$AA;if(e===void 0){let o=s.insertBefore(pn(),i),r=s.insertBefore(pn(),i);e=new ci(o,r,t,t.options)}else{let o=e._$AB.nextSibling,r=e._$AM,l=r!==t;if(l){let a;e._$AQ?.(t),e._$AM=t,e._$AP!==void 0&&(a=t._$AU)!==r._$AU&&e._$AP(a)}if(o!==i||l){let a=e._$AA;for(;a!==o;){let u=cn(a).nextSibling;cn(s).insertBefore(a,i),a=u}}}return e},D=(t,n,e=t)=>(t._$AI(n,e),t),pi={},st=(t,n=pi)=>t._$AH=n,fn=t=>t._$AH,Lt=t=>{t._$AR(),t._$AA.remove()};var w=et(class extends H{constructor(t){if(super(t),t.type!==F.PROPERTY&&t.type!==F.ATTRIBUTE&&t.type!==F.BOOLEAN_ATTRIBUTE)throw Error("The `live` directive is not allowed on child or event bindings");if(!hn(t))throw Error("`live` bindings can only contain a single expression")}render(t){return t}update(t,[n]){if(n===S||n===p)return n;let e=t.element,s=t.name;if(t.type===F.PROPERTY){if(n===e[s])return S}else if(t.type===F.BOOLEAN_ATTRIBUTE){if(!!n===e.hasAttribute(s))return S}else if(t.type===F.ATTRIBUTE&&e.getAttribute(s)===n+"")return S;return st(t),n}});var mn=et(class extends H{constructor(){super(...arguments),this.key=p}render(t,n){return this.key=t,n}update(t,[n,e]){return n!==this.key&&(st(t),this.key=n),e}});var gn=(t,n,e)=>{let s=new Map;for(let i=n;i<=e;i++)s.set(t[i],i);return s},Tt=et(class extends H{constructor(t){if(super(t),t.type!==F.CHILD)throw Error("repeat() can only be used in text expressions")}dt(t,n,e){let s;e===void 0?e=n:n!==void 0&&(s=n);let i=[],o=[],r=0;for(let l of t)i[r]=s?s(l,r):r,o[r]=e(l,r),r++;return{values:o,keys:i}}render(t,n,e){return this.dt(t,n,e).values}update(t,[n,e,s]){let i=fn(t),{values:o,keys:r}=this.dt(n,e,s);if(!Array.isArray(i))return this.ut=r,o;let l=this.ut??=[],a=[],u,m,c=0,f=i.length-1,h=0,g=o.length-1;for(;c<=f&&h<=g;)if(i[c]===null)c++;else if(i[f]===null)f--;else if(l[c]===r[h])a[h]=D(i[c],o[h]),c++,h++;else if(l[f]===r[g])a[g]=D(i[f],o[g]),f--,g--;else if(l[c]===r[g])a[g]=D(i[c],o[g]),nt(t,a[g+1],i[c]),c++,g--;else if(l[f]===r[h])a[h]=D(i[f],o[h]),nt(t,i[c],i[f]),f--,h++;else if(u===void 0&&(u=gn(r,h,g),m=gn(l,c,f)),u.has(l[c]))if(u.has(l[f])){let b=m.get(r[h]),A=b!==void 0?i[b]:null;if(A===null){let v=nt(t,i[c]);D(v,o[h]),a[h]=v}else a[h]=D(A,o[h]),nt(t,i[c],A),i[b]=null;h++}else Lt(i[f]),f--;else Lt(i[c]),c++;for(;h<=g;){let b=nt(t,a[g+1]);D(b,o[h]),a[h++]=b}for(;c<=f;){let b=i[c++];b!==null&&Lt(b)}return this.ut=r,st(t,a),S}});import{api as V,components as qe,gateway as xo,installed as Is,kitStyles as bo,listKeys as yo,navigate as Us,place as $o,subscribe as vo,times as Hs,WaitClock as wo}from"/m/ui/client.js";var Ct={piece:"list"},hi=new Set(["open","edit","remove"]);function de(t){let n=t.replace(/^\/+|\/+$/g,"").split("/");if(n.length===1&&n[0]==="add")return{piece:"add"};if(n.length!==2||!hi.has(n[0])||n[1]==="")return Ct;let e;try{e=decodeURIComponent(n[1])}catch{return Ct}return{piece:n[0],key:e}}function xn(t){return t.piece==="list"?"":t.piece==="add"?"add":`${t.piece}/${encodeURIComponent(t.key)}`}function bn(t){return`/m/projects/${xn(t)}`}function yn(t,n){if(!/^\/m\/projects(\/|$)/.test(n))return null;let e=bn(t);return e===n?null:e}function ue(t,n){if(t.some(s=>s.key===n))return n;let e=n.toLowerCase();return t.find(s=>s.key.toLowerCase()===e)?.key??null}function $n(t){return`No project is named ${t}.`}var ce=400,fi="Reading…",pe="Projects' page server isn't answering.";function mi(t){return t.said!==null&&(t.status===422||t.status===409)}function vn(t,n){return t.gone?{state:"gone",line:null,rows:!1,acts:!1}:t.failure!==null?mi(t.failure)?{state:"refused",line:t.failure.said,rows:!1,acts:!1}:{state:"down",line:pe,rows:t.value!==null,acts:!1}:t.value===null?{state:"loading",line:n>=ce?fi:null,rows:!1,acts:!1}:{state:t.value.projects.length===0?"empty":"up",line:null,rows:!0,acts:!0}}var Nt="project-facts",wn="moxi-project-facts";var E=t=>typeof t=="object"&&t!==null&&!Array.isArray(t),fe=t=>[...t].length;function gi(t){return t.startsWith("/")||/^[A-Za-z]:[\\/]/.test(t)||t.startsWith("\\\\")}var he=class{constructor(){this.lines=[]}add(n,e){this.lines.push(`${n}: ${e}`)}};function P(t,n,e){return typeof t!="string"?(e.add(n,"not a string"),null):t===""?(e.add(n,"empty"),null):fe(t)>200?(e.add(n,"over 200 characters"),null):t}function Ot(t,n,e){return t===void 0?null:P(t,n,e)}function Mt(t,n,e){return t===void 0?!1:typeof t!="boolean"?(e.add(n,"not true or false"),!1):t}function kn(t,n,e){return t===void 0?null:!Number.isInteger(t)||t<1||t>999?(e.add(n,"not a whole number from 1 to 999"),null):t}function An(t,n,e){return t===void 0?null:typeof t!="number"||!Number.isFinite(t)||t<0?(e.add(n,"not epoch seconds"),null):t}function me(t,n,e){if(t===void 0)return[];if(!Array.isArray(t))return e.add(n,"not a list"),[];let s=[];return t.forEach((i,o)=>{let r=P(i,`${n}[${o}]`,e);r!==null&&s.push(r)}),s}function xi(t,n,e){if(t===void 0)return null;if(!E(t))return e.add(n,"not an object"),null;let s=P(t.one,`${n}.one`,e),i=P(t.many,`${n}.many`,e);return s===null||i===null?null:{one:s,many:i,after_one:Ot(t.after_one,`${n}.after_one`,e),after_many:Ot(t.after_many,`${n}.after_many`,e)}}function bi(t,n,e){if(!E(t))return e.add(n,"not a part"),null;let s=xi(t.count,`${n}.count`,e),i;return s!==null&&t.text===""?i="":i=P(t.text,`${n}.text`,e),i===null?null:{text:i,heavy:Mt(t.heavy,`${n}.heavy`,e),warn:Mt(t.warn,`${n}.warn`,e),rank:kn(t.rank,`${n}.rank`,e),claims:me(t.claims,`${n}.claims`,e),count:s,idle_only:Mt(t.idle_only,`${n}.idle_only`,e)}}function ge(t,n,e){if(t===void 0)return[];if(!Array.isArray(t))return e.add(n,"not a list"),[];if(t.length>8)return e.add(n,"more than 8 parts"),[];let s=[];return t.forEach((i,o)=>{let r=bi(i,`${n}[${o}]`,e);r!==null&&s.push(r)}),s}function yi(t,n,e){if(!E(t))return e.add(n,"not a line"),null;let s=ge(t.parts,`${n}.parts`,e);return s.length===0?null:{parts:s,claims:me(t.claims,`${n}.claims`,e),runs:Mt(t.runs,`${n}.runs`,e)}}function $i(t,n,e){if(t===void 0)return null;if(!E(t))return e.add(n,"not a link"),null;let s=P(t.text,`${n}.text`,e),i=P(t.module,`${n}.module`,e),o="";return t.route!==""&&(o=P(t.route,`${n}.route`,e)),s===null||i===null||o===null?null:{text:s,module:i,route:o}}function vi(t,n,e){if(!E(t))return e.add(n,"not a section"),null;let s=P(t.label,`${n}.label`,e);if(s===null)return null;if(!Array.isArray(t.lines))return e.add(`${n}.lines`,"not a list"),null;if(t.lines.length>6)return e.add(`${n}.lines`,"more than 6 lines"),null;let i=[];return t.lines.forEach((o,r)=>{let l=yi(o,`${n}.lines[${r}]`,e);l!==null&&i.push(l)}),i.length===0?null:{label:s,lines:i,rank:kn(t.rank,`${n}.rank`,e),link:$i(t.link,`${n}.link`,e)}}function wi(t,n,e){if(!E(t))return e.add(n,"not a say"),null;if(typeof t.runs!="boolean")return e.add(`${n}.runs`,"not true or false"),null;if(!t.runs&&t.where!==void 0)return e.add(`${n}.where`,"given with runs false"),null;let s=P(t.state,`${n}.state`,e);if(s===null)return null;let i=t.runs?Ot(t.where,`${n}.where`,e):null;return{runs:t.runs,state:s,where:i}}function ki(t,n,e){if(t===void 0)return[];if(!Array.isArray(t))return e.add(n,"not a list"),[];let s=[];return t.forEach((i,o)=>{let r=vi(i,`${n}[${o}]`,e);r!==null&&s.push(r)}),s}function Ai(t,n,e,s){let i=new Map;if(t===void 0)return i;if(!E(t))return s.add(e,"not an object"),i;for(let[o,r]of Object.entries(t)){let l=`${e}[${JSON.stringify(o)}]`;if(!n.has(o)){s.add(l,"no such agent was given for the open project");continue}let a=wi(r,l,s);a!==null&&i.set(o,a)}return i}var _i=["sections","agents","stays"];function Si(t,n,e,s,i){if(!E(t))return i.add(s,"not an object"),null;let o={at:An(t.at,`${s}.at`,i),parts:ge(t.parts,`${s}.parts`,i),sections:[],agents:new Map,stays:[]};if(!n){for(let r of _i)t[r]!==void 0&&i.add(`${s}.${r}`,"given for a project that is not open");return o}return o.sections=ki(t.sections,`${s}.sections`,i),o.agents=Ai(t.agents,e,`${s}.agents`,i),o.stays=me(t.stays,`${s}.stays`,i),o}function Ei(t,n,e,s){let i=new Map;if(t===void 0)return i;if(!E(t))return s.add("projects","not an object"),i;let o=new Map(n.map(r=>[r.key,r]));for(let[r,l]of Object.entries(t)){let a=`projects[${JSON.stringify(r)}]`,u=o.get(r);if(u===void 0){s.add(a,"no such project was given");continue}let m=new Set(u.lead===null?u.associated:[u.lead,...u.associated]),c=Si(l,r===e,m,a,s);c!==null&&i.set(r,c)}return i}function Ri(t,n,e,s){if(!E(t))return s.add(e,"not an object"),null;let i=t.folder;if(typeof i!="string"||!gi(i))return s.add(`${e}.folder`,"not an absolute path"),null;if(fe(i)>4096)return s.add(`${e}.folder`,"over 4096 characters"),null;let o=null;return n===null?t.at!==void 0&&s.add(`${e}.at`,"given by a report with no activity"):o=An(t.at,`${e}.at`,s),{folder:i,at:o,parts:ge(t.parts,`${e}.parts`,s)}}function Pi(t,n,e){if(t===void 0)return[];if(!Array.isArray(t))return e.add("folders","not a list"),[];let s=[],i=new Set;return t.forEach((o,r)=>{let l=`folders[${r}]`,a=Ri(o,n,l,e);if(a!==null){if(i.has(a.folder)){e.add(`${l}.folder`,"listed twice");return}i.add(a.folder),s.push(a)}}),s}function ji(t,n,e){if(!E(t))return e.add(n,"not an object"),null;if(typeof t.in_turn!="boolean")return e.add(`${n}.in_turn`,"not true or false"),null;let s=P(t.state,`${n}.state`,e);return s===null?null:{in_turn:t.in_turn,state:s}}function Li(t,n){let e=new Map;if(t===void 0)return e;if(!E(t))return n.add("live","not an object"),e;let s=Object.entries(t);if(s.length>100)return n.add("live","more than 100 sessions"),e;for(let[i,o]of s){let r=`live[${JSON.stringify(i)}]`;if(i===""||fe(i)>200){n.add(r,"not a claim of 1 to 200 characters");continue}let l=ji(o,r,n);l!==null&&e.set(i,l)}return e}function Ti(t,n){return Number.isInteger(t)&&t>=0&&t<=999?t:(n.add("order","not a whole number from 0 to 999; read as 500"),500)}function Ci(t,n){return t===void 0?null:t==="all"||t==="window"?t:(n.add("activity","not all or window"),null)}function Mi(t,n){return t===void 0?0:!Number.isInteger(t)||t<0?(n.add("more_folders","not a whole number from 0"),0):t}function _n(t,n,e){let s=new he;if(t==null)return{report:null,refused:[]};if(!E(t))return s.add("report","not an object"),{report:null,refused:s.lines};if(t.version!==1)return s.add("version","not 1"),{report:null,refused:s.lines};let i=Ci(t.activity,s);return{report:{order:Ti(t.order,s),activity:i,gathers:Ot(t.gathers,"gathers",s),projects:Ei(t.projects,n,e,s),folders:Pi(t.folders,i,s),more_folders:Mi(t.more_folders,s),live:Li(t.live,s)},refused:s.lines}}var q="moxi-projects-changed";var Oi=new Set(["git","dir","refuse"]),k=t=>typeof t=="object"&&t!==null&&!Array.isArray(t),$=t=>typeof t=="string",j=t=>t===null||$(t),Ni=t=>Number.isInteger(t),K=t=>Array.isArray(t)&&t.every($),xe=(t,n)=>Array.isArray(t)&&t.every(n);function be(t){return k(t)&&$(t.key)&&$(t.root)&&$(t.kind)&&j(t.lead)&&K(t.associated)&&K(t.agents)&&j(t.notes_root)&&$(t.created)}function Fi(t){return k(t)&&$(t.name)&&$(t.doc)&&$(t.module)&&$(t.mint)&&Oi.has(t.mint)}function Ii(t){return k(t)&&$(t.module)&&$(t.reason)}var ye=t=>({key:t.key,root:t.root,kind:t.kind,lead:t.lead,associated:[...t.associated],agents:[...t.agents],notes_root:t.notes_root,created:t.created});var Ui=t=>t===null||typeof t=="boolean";function Sn(t){if(!k(t)||!Array.isArray(t.projects)||!j(t.home)||typeof t.notes_installed!="boolean")return null;let n=[];for(let e of t.projects){if(!k(e)||!be(e)||!Ui(e.exists))return null;n.push({...ye(e),exists:e.exists})}return{projects:n,home:t.home,notes_installed:t.notes_installed}}function En(t){return!k(t)||!be(t.project)?null:{project:ye(t.project)}}var Hi=/^[A-Za-z0-9][A-Za-z0-9-]{0,38}\/[A-Za-z0-9._-]{1,100}$/;function Rn(t){return!k(t)||!j(t.github)||t.github!==null&&(!Hi.test(t.github)||/^[^/]*\/\.\.?$/.test(t.github))?null:{github:t.github}}function Pn(t){return!k(t)||!xe(t.found,Fi)||!xe(t.broken,Ii)?null:{found:t.found.map(({name:n,doc:e,module:s,mint:i})=>({name:n,doc:e,module:s,mint:i})),broken:t.broken.map(({module:n,reason:e})=>({module:n,reason:e}))}}function Ft(t){return!k(t)||!$(t.store)||!j(t.git)||!j(t.note)?null:{store:t.store,git:t.git,note:t.note}}function Di(t){return!k(t)||!be(t.project)||!K(t.notes)?null:{project:ye(t.project),notes:[...t.notes]}}function mt(t){let n=Di(t);return n===null||!k(t)||!K(t.warnings)||!K(t.asked)?null:{...n,warnings:[...t.warnings],asked:[...t.asked]}}function Ki(t){return k(t)&&$(t.module)&&$(t.key)&&$(t.text)&&K(t.choices)&&j(t.suggested)&&j(t.preset)&&$(t.later)&&(t.after===null||K(t.after)&&t.after.length===2)}function jn(t){return!k(t)||!xe(t.questions,Ki)?null:t.questions.map(n=>({...n,choices:[...n.choices],after:n.after===null?null:[n.after[0],n.after[1]]}))}function $e(t){return!k(t)||!$(t.job)||!$(t.project)||!$(t.created)||t.state!=="removed"&&t.state!=="refused"||!$(t.key)||!j(t.reason)||!j(t.fix)||!K(t.sentences)||t.exit_code!==null&&!Ni(t.exit_code)?null:{job:t.job,project:t.project,created:t.created,state:t.state,key:t.key,reason:t.reason,fix:t.fix,sentences:[...t.sentences],exit_code:t.exit_code}}function Ln(t){if(!k(t)||!$(t.key)||!Array.isArray(t.refusals))return null;let n=[];for(let e of t.refusals){if(!k(e)||!$(e.module)||!$(e.sentence)||!j(e.fix))return null;n.push({module:e.module,sentence:e.sentence,fix:e.fix})}return{key:t.key,refusals:n}}function ve(t){if(!k(t))return null;for(let n of["refused","conflict","error"]){let e=t[n];if($(e)&&e!=="")return e}return null}function qi(t){return t===0?"no answer from the shell":t===200?"projects' page server sent an answer that can't be read":`projects' page server answered ${t}`}var Vi=t=>new Promise(n=>setTimeout(n,t)),ft=class{constructor(n,e,s,{wait:i=Vi}={}){this.value=null;this.failure=null;this.gone=!1;this.loading=!0;this.reading=!1;this.#o=null;this.#u=!1;this.#s=!1;this.#t=n,this.#e=e,this.#n=s,this.#i=i}#t;#e;#n;#i;#o;#u;#s;close(){this.#s=!0}refresh(){return this.#o?(this.#u=!0,this.#o):(this.reading=!0,this.#o=(async()=>{try{do this.#u=!1,await this.#a();while(this.#u&&!this.#s)}finally{this.#o=null,this.reading=!1,this.#s||this.#n()}})(),this.#o)}async#a(){let n=await this.#t();for(let s=0;n.status===503&&s<3&&!this.#s;s+=1){if(await this.#i(1e3),this.#s)return;n=await this.#t()}if(this.#s)return;this.loading=!1;let e=n.status===200?this.#e(n.data):null;e!==null?(this.value=e,this.failure=null,this.gone=!1):n.status===404?(this.gone=!0,this.failure=null):this.failure={status:n.status,why:qi(n.status),said:ve(n.data)}}};function I(t){return t.map((n,e)=>({report:n,index:e})).sort((n,e)=>n.report.order-e.report.order||n.index-e.index).map(({report:n})=>n)}function It(t,n,e){let s=new Set,i=o=>{for(let r of o)s.add(r)};for(let o of t){if(o.order>=e)continue;let r=o.projects.get(n);if(r!==void 0){for(let l of r.parts)i(l.claims);for(let l of r.sections)for(let a of l.lines){i(a.claims);for(let u of a.parts)i(u.claims)}}}return s}function gt(t,n,{afterLines:e=!1}={}){if(t.count===null)return t.text;let s=new Set(t.claims.filter(u=>!n.has(u))).size;if(s===0)return null;let{one:i,many:o,after_one:r,after_many:l}=t.count;return`${s} ${s===1?e?r??i:i:e?l??o:o}`}function Tn(t){let n=new Map;for(let s of I(t))for(let[i,o]of s.live)n.has(i)?n.get(i)?.in_turn!==o.in_turn&&n.set(i,null):n.set(i,o);let e=new Map;for(let[s,i]of n)i!==null&&i.in_turn&&e.set(s,i.state);return e}function Cn(t,n,e,s,i){if(!t.runs||t.claims.length!==1)return null;let o=t.claims[0],r=i.get(o);if(r===void 0)return null;let l=0;for(let a of e)for(let u of a.projects.get(s)?.sections??[])for(let m of u.lines)m.claims.includes(o)&&(l+=1);if(l!==1)return null;for(let[a,u]of n.projects)if(a!==s&&u.parts.some(m=>m.claims.includes(o)))return null;return r}function Ut(t,n,e){return`last active ${e.near(t,{now:n,words:!0})}`}function Bi(t){return/^[A-Za-z]:/.test(t)||t.startsWith("\\\\")}function _(t,n){if(n===null||n==="")return t;let e=Bi(n),s=e?/[\\/]+$/:/\/+$/,i=n.replace(s,"");if(i==="")return t;let o=(a,u)=>e?a.toLowerCase()===u.toLowerCase():a===u;if(t.length<i.length||!o(t.slice(0,i.length),i))return t;let r=t.slice(i.length);if(r===""||(e?/^[\\/]+$/:/^\/+$/).test(r))return"~";let l=r[0];return l!=="/"&&!(e&&l==="\\")?t:`~${r}`}function we(t){return t==="project"?null:t==="agent"?"agent's home":t}function U(t){return t==="project"?"code project":we(t)}function Ht(t){return t==="project"?"a code project":t==="agent"?"an agent's home":t}var Mn="Its folder doesn't exist",On="point it at where the folder went, or remove it",Gi=30,Nn="not used yet",M=" · ",In=[{key:"project",label:"Project"},{key:"folder",label:"Folder"},{key:"kind",label:"Kind"},{key:"status",label:"Status"},{key:"active",label:"Last active",numeric:!0},{key:"act",label:""}];function Wi(t,n){let e=null;for(let s of t){let i=s.projects.get(n)?.at??null;i!==null&&(e===null||i>e)&&(e=i)}return e}function Un(t){return t.some(n=>n.activity==="all")}function zi(t){return t.some(n=>[...n.projects.values()].some(e=>e.at!==null))}function Xi(t,n){let e=[];for(let s of I(t)){let i=s.projects.get(n);if(i===void 0||i.parts.length===0)continue;let o=It(t,n,s.order);for(let r of i.parts){let l=gt(r,o);l!==null&&e.push({text:l,heavy:r.heavy,warn:r.warn,rank:r.rank})}}return e}var Fn=t=>t.map((n,e)=>({part:n,index:e})).sort((n,e)=>n.part.rank-e.part.rank||n.index-e.index).map(({part:n})=>n),ke=t=>t.length===0?null:t.join(M);function Hn(t,n){let{reports:e,home:s,open:i,now:o,times:r}=n,l=we(t.kind),a=_(t.root,s),u=Wi(e,t.key),m=null;u!==null?m=Ut(u,o,r):Un(e)&&(m=Nn);let c=t.exists===!1,f=Xi(e,t.key),h=f.filter(y=>y.heavy),g=f.filter(y=>!y.heavy),b=[...Fn(h.filter(y=>y.rank!==null)),...h.filter(y=>y.rank===null)],A=[...Fn(g.filter(y=>y.rank!==null)),...g.filter(y=>y.rank===null&&y.warn)],v=g.filter(y=>y.rank===null&&!y.warn),R=f.flatMap(y=>y.rank===null?[]:[y.rank]);c&&R.push(Gi);let rt=h.some(y=>y.rank!==null),L=R.length===0?null:Math.min(...R),B=c?Mn:ke(b.map(y=>y.text)),vt=c?On:null,x=ke([...c?b:[],...A].map(y=>y.text)),T=ke(v.map(y=>y.text)),Qs=c||rt?"failed":L!==null?"yours":m===Nn?"off":"idle",Js=c||L!==null,Be=c?`${Mn}${M}${On}`:rt&&B!==null?B:null,Zs=c||Be!==null?null:B;return{key:t.key,name:t.key,root:a,kind:U(t.kind),where:l===null?a:`${a}${M}${l}`,fact:m,act:i===t.key?"Close":"Open",mark:Qs,need:Js,note:Be,statusLead:Zs,statusRest:x,statusTail:T,lead:B,leadMore:vt,rest:x,tail:T,changeFolder:c,missing:c,rank:L,at:u}}function Dn(t,n,e){let s=t.map(l=>Hn(l,e)),i=s.filter(l=>l.missing).length,o=s.filter(l=>!l.missing&&l.rank!==null).length,r=n.shownOf!==null?n.rows.length+n.earlier.length:t.length;return{countN:r,countWord:r===1?"project":"projects",count:n.count,missing:i,attention:o,earlier:n.earlier.length}}function _e(t){return t.state==="down"?{state:"down",summary:t.line??pe,cause:null}:t.state==="refused"?{state:"refused",summary:t.line??"Projects' store couldn't be read.",cause:null}:t.state==="gone"?{state:"gone",summary:"Projects is no longer installed.",cause:null}:null}var Yi=12,Qi=30,Se=3e3,Ji=86400;function Dt(t){return`${t} ${t===1?"project":"projects"}`}function it(t,n){let e=t.toLowerCase().localeCompare(n.toLowerCase(),"en");return e!==0?e:t<n?-1:t>n?1:0}function Kn(t,n,e){return n<t&&e<Se}var Ae=t=>t.rank!==null;function Zi(t,{active:n,held:e}){let s=[...t].sort((r,l)=>it(r.key,l.key));if(!n||e)return s;let i=(r,l)=>r.at!==null&&l.at!==null&&r.at!==l.at?l.at-r.at:r.at===null!=(l.at===null)?r.at===null?1:-1:it(r.key,l.key);return[...s.filter(Ae).sort((r,l)=>r.rank-l.rank||i(r,l)),...s.filter(r=>!Ae(r)).sort(i)]}function to(t,n,e){let s=n===null?-1:e.indexOf(n),i=t.findIndex(l=>l.key===n);if(s<0||i<0)return[...t];let o=t.filter(l=>l.key!==n),r=Math.min(s,o.length);return[...o.slice(0,r),t[i],...o.slice(r)]}function eo(t,n,e){let s=e.trim().toLowerCase();return s===""||t.key.toLowerCase().includes(s)||n.toLowerCase().includes(s)}function qn(t,n,e){let{reports:s,home:i,open:o,now:r,times:l}=n,a=t.map(x=>({project:x,row:Hn(x,n)})),u=t.length>Yi,m=[...new Set(t.map(x=>x.kind))].sort(it),c=u&&m.length>1?m:[],f=c.length>0&&e.kind!==null?e.kind:null,h=u?e.find.trim():"",g=a.filter(({project:x,row:T})=>(f===null||x.kind===f)&&eo(T,_(x.root,i),h)).map(({row:x})=>x),b=to(Zi(g,{active:zi(s),held:e.held}),o,e.previous),A=u&&h===""&&!e.held&&Un(s),v=r-Qi*Ji,R=x=>A&&!Ae(x)&&x.key!==o&&(x.at===null||x.at<v),rt=b.filter(x=>!R(x)),L=[...b.filter(R)].sort((x,T)=>x.at!==null&&T.at!==null?T.at-x.at||it(x.key,T.key):x.at===null&&T.at===null?it(x.key,T.key):x.at===null?1:-1),B=null;if(L.length>0){let x=L[0].at;B=x===null?Dt(L.length):`${Dt(L.length)} not used since ${l.date(x,{now:r,words:!0})}`}let vt=f!==null||h!=="";return{rows:rt,earlier:L,earlierLine:B,long:u,kinds:c,count:Dt(vt?g.length:t.length),shownOf:vt?`${g.length} of ${Dt(t.length)}`:null,order:[...rt,...L].map(x=>x.key)}}function Vn(t,n){let e=typeof t=="object"&&t!==null?t.modules:null;if(!Array.isArray(e))return[];let s=new Map,i=new Set;for(let o of e){if(typeof o!="object"||o===null)continue;let{name:r,state:l}=o;typeof r!="string"||r===""||(s.set(r,(s.get(r)??0)+1),l==="present"&&i.add(r))}return[...i].filter(o=>s.get(o)===1&&n(o)).sort()}function Ee(t){let n=typeof t=="object"&&t!==null?t.modules:null,e=new Set;if(!Array.isArray(n))return e;for(let s of n){if(typeof s!="object"||s===null)continue;let{name:i,state:o}=s;typeof i=="string"&&i!==""&&o==="present"&&e.add(i)}return e}function Bn(t){return t.map(({key:n,root:e,lead:s,associated:i})=>({key:n,root:e,lead:s,associated:[...i]}))}var Kt=class{#t=new Map;#e=new Map;#n=new Set;#i=!1;#o;#u;#s;constructor(n,e,s){this.#o=n,this.#u=e,this.#s=s}heard(n,e,s,i){let o=_n(e,s,i);o.refused.length>0&&!this.#n.has(n)&&(this.#n.add(n),this.#s(n,o.refused)),this.#e.set(n,o.report),this.#a()}forget(n){let e=this.#e.delete(n);(this.#t.delete(n)||e)&&this.#a()}get reported(){return this.#t.size}has(n){return this.#t.has(n)}reports(){return[...this.#t].sort(([n],[e])=>n<e?-1:n>e?1:0).flatMap(([,n])=>n===null?[]:[n])}#a(){this.#i||(this.#i=!0,this.#o(()=>{this.#i=!1;for(let[n,e]of this.#e)this.#t.set(n,e);this.#e.clear(),this.#u()}))}},xt=class{#t;#e=!0;constructor(n){this.#t=n}held(n,e,s){return this.#e&&!Kn(n??1/0,e,s-this.#t)&&(this.#e=!1),this.#e}};var Gn="project";function zn(t){return`box/project/${encodeURIComponent(t)}`}var no="Moxi keeps the project's name and settings. Point it at where the folder went, or remove the project.",ot=(...t)=>({parts:t.map(n=>({text:n,heavy:!1})),dim:!1});function bt(t){return t.length<=1?t.join(""):`${t.slice(0,-1).join(", ")} and ${t[t.length-1]}`}function so(t,n,e){let s=[];for(let o of I(t)){let r=o.projects.get(n)?.agents.get(e);r!==void 0&&s.push(r)}if(s.length===0||s.some(o=>o.runs!==s[0].runs))return null;let i=s[0].runs?s.find(o=>o.where!==null)?.where??null:null;return i===null?s[0].state:`${s[0].state} ${i}`}function io(t,n){let e=[];if(t.lead!==null){e.push(`${t.lead} leads`);let i=so(n,t.key,t.lead);i!==null&&e.push(i)}let s=t.associated;return s.length>0&&e.push(`${bt(s)} ${s.length===1?"also works here":"also work here"}`),e.length===0?{...ot("no lead"),dim:!0}:ot(...e)}function oo(t,n){let e=_(t.root,n);return t.exists===!1?{label:"Folder",link:null,changeFolder:!0,lines:[{parts:[{text:`${e} doesn't exist`,heavy:!0}],dim:!1},{...ot(no),dim:!0}]}:{label:"Folder",lines:[ot(e,Ht(t.kind))],link:null,changeFolder:!1}}function ro(t){return t==null?null:{label:"GitHub",lines:[ot(t)],link:null,changeFolder:!1,href:`https://github.com/${t}`}}function lo(t,n,e){let s=new Map,i=Tn(t),o=0;for(let r of I(t)){let l=r.projects.get(n);if(l===void 0)continue;let a=It(t,n,r.order);for(let u of l.sections){let m=s.get(u.label);m===void 0&&(m={label:u.label,rank:null,order:r.order,seq:o++,lines:[],link:null},s.set(u.label,m)),u.rank!==null&&(m.rank===null||u.rank<m.rank)&&(m.rank=u.rank),m.link===null&&u.link!==null&&e.has(u.link.module)&&(m.link=u.link);for(let c of u.lines){let f=[],h=Cn(c,r,t,n,i),g=!0;for(let v of c.parts){if(h!==null&&v.idle_only)continue;let R=gt(v,a,{afterLines:m.lines.length>0});R!==null&&(f.push({text:R,heavy:v.heavy}),g&&=v.count!==null)}if(h!==null&&f.length>0&&(f.push({text:h,heavy:!1}),g=!1),f.length===0)continue;let b=m.lines.at(-1),A=g&&b!==void 0||b?.parts[0].heavy===!0;m.lines.push({parts:f,dim:A})}}}return[...s.values()].filter(r=>r.lines.length>0)}function Xn(t,n){let{home:e,notesInstalled:s,reports:i,installed:o,github:r}=n,l=lo(i,t.key,o),a=h=>({label:h.label,lines:h.lines,link:h.link,changeFolder:!1}),u=l.filter(h=>h.rank!==null).sort((h,g)=>h.rank-g.rank||h.order-g.order||h.seq-g.seq),m=l.filter(h=>h.rank===null).sort((h,g)=>h.order-g.order||h.seq-g.seq),c=ro(r),f=[...u.map(a),oo(t,e),...c===null?[]:[c],{label:"Agents",lines:[io(t,i)],link:null,changeFolder:!1},...m.map(a)];return s&&t.notes_root!==null&&f.push({label:"Notes",lines:[ot(_(t.notes_root,e))],link:null,changeFolder:!1}),f}var Pe="the project's entry in Moxi: its name and its kind. Other pages stop grouping by it.";function Yn(t,n){let{home:e,notesInstalled:s,reports:i}=n,o=_(t.root,e),r=[];t.exists!==!1&&r.push(`the folder ${o} and every file in it`),s&&t.notes_root!==null&&r.push(`the notes in ${_(t.notes_root,e)}`);for(let l of I(i))r.push(...l.projects.get(t.key)?.stays??[]);return{title:`Remove ${t.key} from Moxi?`,goes:Pe,stays:r,foot:`Nothing on disk is deleted. Adding ${o} again under the same name puts it back.`}}var Qn=t=>`${t} can't be removed yet`,Jn="Nothing was changed.";function Zn(t,n,e){return n.map(s=>{if(s.module==="projects"&&t.associated.length>0){let o=t.associated.length>1;return{label:"Agents",page:null,edit:!0,lines:[`${bt(t.associated)} ${o?"also work here":"also works here"}. Take ${o?"them":"it"} off the project first.`]}}let i=e(s.module);return{label:i??s.module,page:i===null?null:s.module,edit:!1,lines:s.fix===null?[s.sentence]:[s.sentence,s.fix]}})}var ts=t=>`${t} was removed from Moxi. Nothing on disk was deleted.`,es="It may have been removed.";function ns(){let t=new Uint8Array(16);return crypto.getRandomValues(t),[...t].map(n=>n.toString(16).padStart(2,"0")).join("")}function je(t){return t.state==="removed"?{outcome:"removed"}:{outcome:"held",reason:t.reason??""}}function ss(t,{notesInstalled:n}){let e={key:t.key,root:t.root,kind:t.kind};return t.lead!==null&&(e.lead=t.lead),n&&t.notes_root!==null&&(e.notes_root=t.notes_root),e}function is(t,n){return n===null?0:t.indexOf(n)+1}function os(t){let n=[];for(let s of I(t))s.gathers!==null&&!n.includes(s.gathers)&&n.push(s.gathers);let e="A project is a folder with a short name.";return n.length===0?e:`${e} Its ${bt(n)} are then gathered under that name.`}var rs="No projects yet.",Re=5,Wn=t=>`${t} more ${t===1?"folder":"folders"}`;function ls(t){let n=t.folder.split(/[\\/]+/).filter(e=>e!=="");return{mode:"add",folder:t.name,name:n.length===0?"":n[n.length-1]}}function as(t,{home:n,now:e,hasProjects:s,showAll:i,roots:o,times:r}){let l=new Set(o),a=new Map,u=0;for(let h of I(t)){h.activity!==null&&(u=Math.max(u,h.more_folders));for(let g of h.folders){let b=a.get(g.folder);b===void 0&&(b={at:null,texts:[]},a.set(g.folder,b)),g.at!==null&&(b.at===null||g.at>b.at)&&(b.at=g.at);for(let A of g.parts){let v=gt(A,new Set);v!==null&&b.texts.push(v)}}}let m=[];for(let[h,g]of a)g.at===null||l.has(h)||m.push({folder:h,name:_(h,n),where:g.texts.length===0?null:g.texts.join(M),fact:Ut(g.at,e,r),at:g.at});if(m.length===0)return null;m.sort((h,g)=>g.at-h.at||(h.folder<g.folder?-1:h.folder>g.folder?1:0));let c=s?"Not a project":"Worked in this week";if(i||m.length<=Re)return{label:c,rows:m,more:u>0?Wn(u):null,canShow:!1};let f=m.length-Re;return{label:c,rows:m.slice(0,Re),more:Wn(f+u),canShow:!0}}import{api as yt,readLater as Ns}from"/m/ui/client.js";var qt="project";function ps(t,n){let e=(t?.found??[]).map(s=>s.name);return n&&e.includes(n)?n:e.includes(qt)?qt:e[0]??null}function hs(t,n){return t?.found.find(e=>e.name===n)??null}function Le(t){return(t?.broken??[]).map(({module:n,reason:e})=>`${n}: ${e}`)}var ds="No answer came back, so projects may have acted; the list has been read again.";var us="projects' page server didn't get the request; nothing was done.";function cs(t){if(typeof t!="object"||t===null)return null;let n=t.error;return typeof n=="string"?n:null}function J(t,n,e){if(t===200){let s=e(n);return s!==null?{outcome:"done",value:s}:{outcome:"unknown",text:ds}}if(t>=400&&t<500)return{outcome:"refused",code:t,text:ve(n)??`projects' page server refused it (${t})`};if(t===503)return cs(n)==="stopping"?{outcome:"refused",code:t,text:us}:{outcome:"refused",code:t,text:"projects' page server was too busy to take it; try again"};if(t===502){let s=cs(n);if(s==="start"||s==="unreachable")return{outcome:"refused",code:t,text:us}}return{outcome:"unknown",text:ds}}function Vt(t){return`Warning: ${t}`}function Bt(t){return`Not asked: ${t}`}function ao(t){return{value:t,label:`${U(t)} (no installed module declares it)`}}function fs(t,n){let e=(t?.found??[]).map(s=>({value:s.name,label:U(s.name)}));return e.some(s=>s.value===n)||e.push(ao(n)),e}var Ce=250,uo=t=>typeof t=="object"&&t!==null&&!Array.isArray(t),Te=t=>t===null||typeof t=="string",Gt=t=>t===null||typeof t=="boolean",co=new Set(["root","inside","worktree",null]);function gs(t){return!uo(t)||!Te(t.path)||!Gt(t.exists)||!Gt(t.has_git)||!Gt(t.is_empty)||!Te(t.project)||!co.has(t.how)||!Te(t.key)||!Gt(t.taken)?null:{path:t.path,exists:t.exists,has_git:t.has_git,is_empty:t.is_empty,project:t.project,how:t.how,key:t.key,taken:t.taken}}function xs(t){return`api/folder?path=${encodeURIComponent(t)}`}function Xt(t,n){return t!==null&&t.typed===n?t.answer:null}function bs(t){if(t.path===null)return"";let n=[];t.exists===!0?(n.push("The folder exists."),t.has_git===!0&&n.push("It is a git repository.")):t.exists===!1&&n.push("No folder there yet.");let e=t.project;return e!==null&&(t.how==="root"?n.push(`That folder is ${e}'s already.`):t.how==="inside"?n.push(`Inside ${e}, a project already.`):t.how==="worktree"&&n.push(`A worktree of ${e}, a project already.`)),n.join(" ")}function po(t,n){let e=hs(t,n)?.mint;return e==="git"?"Create the folder and run git init":e==="dir"?"Create the folder":null}function Yt(t,n,e){return t!==null&&t.path!==null&&t.exists===!1?po(n,e):null}var ys="Filled from the folder. Change it now if you like: it can't be changed later.",$s="That name is taken.";function vs(t,n){let e=t.trim().toLowerCase();return e!==""&&n.some(s=>s.key.toLowerCase()===e)}function Qt({folder:t="",name:n=""}={}){return{folder:t,name:n,named:!1,kind:qt,lead:"",notesRoot:"",create:!1}}function ws(t,n){return t.named?t:{...t,name:n.key??""}}function ks(t,n){return{...t,name:n,named:n!==""}}function As(t,{notesInstalled:n}){let e=t.lead.trim(),s=[Ht(t.kind),e===""?"no lead":`${e} leads`];return n&&t.notesRoot.trim()!==""&&s.push(`notes in ${t.notesRoot.trim()}`),s.join(" · ")}function _s(t,{notesInstalled:n,canCreate:e,answers:s=[]}){let i={key:t.name.trim()};return t.folder!==""&&(i.root=t.folder),t.kind!==""&&(i.kind=t.kind),t.lead.trim()!==""&&(i.lead=t.lead.trim()),n&&t.notesRoot!==""&&(i.notes_root=t.notesRoot),e&&t.create&&(i.create=!0),s.length>0&&(i.answers=[...s]),i}function Me(t,{canCreate:n=!1}={}){if(t.folder.trim()==="")return null;let e=`api/questions?path=${encodeURIComponent(t.folder)}`;return t.kind!==""&&(e+=`&kind=${encodeURIComponent(t.kind)}`),t.name.trim()!==""&&(e+=`&key=${encodeURIComponent(t.name.trim())}`),t.lead.trim()!==""&&(e+=`&lead=${encodeURIComponent(t.lead.trim())}`),t.changed!==void 0?e+=`&changed=${encodeURIComponent(t.changed.join(","))}`:n&&t.create&&(e+="&create=true"),e}function Z(t){return`${t.module}.${t.key}`}function Wt(t,n){return n[Z(t)]??t.suggested??""}function Ss(t,n){let e=new Map,s=[];for(let i of t)i.after!==null&&e.get(`${i.module}.${i.after[0]}`)!==i.after[1]||(e.set(Z(i),i.preset??Wt(i,n)),i.preset===null&&s.push(i));return s}function ho(t,n){return Ss(t,n).filter(e=>e.choices.length===0||Wt(e,n)!=="").map(e=>`${Z(e)}=${Wt(e,n)}`)}var zt=class{#t=null;#e=0;#n=!0;#i=!1;#o=null;#u=()=>{};#s=[];#a={};#p;#r;#l;constructor(n,e,s){this.#p=n,this.#r=e,this.#l=s}change(n){if(n===this.#t)return;this.#u(),this.#t=n;let e=++this.#e;this.#n=n===null,this.#i=!1,this.#o=null,n===null?(this.#s=[],this.#a={}):this.#u=this.#r(()=>this.#d(n,e),Ce)}#d(n,e){return this.#o===null&&(this.#u(),this.#o=this.#f(n,e)),this.#o}async#f(n,e){let s=null;try{let o=await this.#p(n);o.status===200&&(s=jn(o.data))}catch{}if(e!==this.#e)return;let i=new Map(this.#s.map(o=>[Z(o),o]));this.#s=s??[],this.#a=Object.fromEntries(this.#s.flatMap(o=>{let r=Z(o),l=i.get(r),a=this.#a[r];return l!==void 0&&l.text===o.text&&l.suggested===o.suggested&&l.choices.length===o.choices.length&&l.choices.every((m,c)=>m===o.choices[c])&&a!==void 0?[[r,a]]:[]})),this.#n=!0,this.#l()}get fields(){return this.#n?Ss(this.#s,this.#a):[]}answer(n){return Wt(n,this.#a)}pick(n,e){let s=this.fields;this.#a={...this.#a,[n]:e},this.fields.some(o=>!s.includes(o))&&(this.#i=!1)}rendered(){this.#i=this.#n}async press(n){this.change(n);let e=this.#e,s=this.#i;return n!==null&&!this.#n&&await this.#d(n,e),e!==this.#e?{action:"stale"}:!s&&this.fields.length>0?{action:"show"}:{action:"send",answers:ho(this.#s,this.#a)}}},Oe="It may have been added.";function Es(t,n){if(t.outcome==="done"){let{project:e,notes:s,warnings:i,asked:o}=t.value;return{outcome:"done",lines:[`Added ${e.key} at ${_(e.root,n)}.`,...s,...i.map(Vt),...o.map(Bt)]}}return t.outcome==="refused"?{outcome:"refused",lines:[t.text]}:{outcome:"unknown",lines:[Oe]}}var Rs="The name stays as it is: everything filed under this project is filed by its name.",Ps="This project has changed since you opened it.",js="It may have been saved.";function Ne(t,n){return{base:t,folder:_(t.root,n),kind:t.kind,lead:t.lead??"",notesRoot:t.notes_root===null?"":_(t.notes_root,n),off:[],added:[],agent:"",stale:!1}}function Ls(t){let n=new Set(t.off);return[...t.base.associated.filter(e=>!n.has(e)),...t.added]}function Ts(t,n){return t.added.includes(n)?{...t,added:t.added.filter(e=>e!==n)}:t.off.includes(n)?t:{...t,off:[...t.off,n]}}function Jt(t){let n=t.agent.trim();return n===""?t:t.off.includes(n)?{...t,off:t.off.filter(e=>e!==n),agent:""}:t.base.associated.includes(n)||t.added.includes(n)?{...t,agent:""}:{...t,added:[...t.added,n],agent:""}}function ms(t,n,e){return t!==""&&t!==n&&t!==_(n,e)}function Fe(t,{home:n,notesInstalled:e}){let s=t.base,i={key:s.key},o=[];ms(t.folder,s.root,n)&&(i.root=t.folder,o.push("the folder")),t.kind!==""&&t.kind!==s.kind&&(i.kind=t.kind,o.push("the kind"));let r=t.lead.trim();return r!==(s.lead??"")&&(r===""?i.no_lead=!0:i.lead=r,o.push("the lead")),e&&(t.notesRoot===""&&s.notes_root!==null?(i.no_notes_root=!0,o.push("the notes folder")):(s.notes_root===null?t.notesRoot!=="":ms(t.notesRoot,s.notes_root,n))&&(i.notes_root=t.notesRoot,o.push("the notes folder"))),o.length>0?{body:i,parts:o}:null}function Ie(t,{home:n,notesInstalled:e}){let s=Jt(t),i=t.base.key,o=s.off.filter(l=>t.base.associated.includes(l)).map(l=>({route:"api/agents-remove",body:{key:i,name:l},parts:[`${l} taken off`]})),r=Fe(t,{home:n,notesInstalled:e});r!==null&&o.push({route:"api/set",...r});for(let l of s.added.filter(a=>!t.base.associated.includes(a)))o.push({route:"api/agents-add",body:{key:i,name:l},parts:[`${l} added`]});return o}function Ue(t,{home:n,notesInstalled:e}){return Ie(t,{home:n,notesInstalled:e}).length>0}function fo(t,n){return t.root===n.root&&t.kind===n.kind&&t.lead===n.lead&&t.notes_root===n.notes_root&&t.associated.join(`
`)===n.associated.join(`
`)}function Cs(t,n,{home:e,notesInstalled:s}){return Ue(t,{home:e,notesInstalled:s})?{...t,stale:!fo(n,t.base)}:Ne(n,e)}function Ms(t,n){return t.length===0?n:`Saved ${bt(t)}. Not saved: ${n}`}var Os=G`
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
`;var Fs="moxi-projects-panel",He=d`<span class="v" aria-hidden="true">▾</span>`,mo="moxi-projects-panel-close",Ke=400,go=[Os,G`
  :host { display: contents; }
  :host([hidden]) { display: none; }
  .panel { position: fixed; z-index: 5; top: 0; right: 0; bottom: 0; width: ${Ke}px; max-width: 100vw;
           padding: 20px 20px 24px; overflow: auto; border-left: 1px solid var(--moxi-border);
           background: var(--moxi-bg); color: var(--moxi-text); font-size: 14px; line-height: 20px; }
  .ph { display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 14px; }
  .ph b { font-size: 16px; font-weight: 600; }
  button.lnk { padding: 0; border: 0; background: none; color: var(--moxi-text-dim); font: inherit; cursor: pointer; }
  button.lnk:hover:not(:disabled) { background: none; color: var(--moxi-text); }
  form { display: block; min-width: 0; }
  label.f { display: block; margin: 14px 0 4px; color: var(--moxi-text-dim); font-size: 13px; line-height: 18px; }
  form > label.f:first-child { margin-top: 4px; }
  input[type=text], select { display: block; width: 100%; padding: 6px 10px; border: 1px solid var(--moxi-border);
                             border-radius: 7px; background: none; color: var(--moxi-text); font: inherit; }
  input[type=text]:focus { border-color: var(--moxi-border-strong); }
  /* A menu draws the house arrow, dim at its right, in place of the browser's own. */
  .sel { position: relative; display: block; }
  .sel select { appearance: none; padding-right: 30px; cursor: pointer; }
  .sel select:focus { border-color: var(--moxi-border-strong); outline: none; }
  .sel .v { position: absolute; right: 10px; top: 50%; transform: translateY(-50%); color: var(--moxi-text-dim);
            font-size: 13px; pointer-events: none; }
  .hint { margin-top: 5px; color: var(--moxi-text-dim); font-size: 13px; line-height: 18px; }
  label.check { display: flex; align-items: baseline; gap: 8px; margin-top: 8px; font-size: 14px; }
  button.fold { display: flex; justify-content: space-between; gap: 12px; width: 100%; margin-top: 16px; padding: 12px 0 0;
                border: 0; border-top: 1px solid var(--moxi-border); border-radius: 0; background: none;
                color: var(--moxi-text); font: inherit; text-align: left; cursor: pointer; }
  button.fold:hover:not(:disabled) { background: none; }
  button.fold > span { white-space: nowrap; }
  button.fold .ar { display: inline-block; width: 16px; color: var(--moxi-text-dim); font-size: 13px; }
  button.fold .d { min-width: 0; overflow: hidden; text-overflow: ellipsis; color: var(--moxi-text-dim); }
  .note { margin-top: 18px; }
  .pbtns { display: flex; justify-content: flex-end; align-items: center; gap: 18px; margin-top: 22px; padding-top: 14px;
           border-top: 1px solid var(--moxi-border); }
  button.btn { padding: 5px 13px; border: 1px solid var(--moxi-border-strong); border-radius: 7px; background: none;
               color: var(--moxi-text); font: inherit; }
  button.btn:hover:not(:disabled) { background: var(--moxi-bg-hover); }
  .said { display: grid; gap: 2px; margin-top: 12px; overflow-wrap: anywhere; }
  p.f { margin: 14px 0 4px; color: var(--moxi-text-dim); font-size: 13px; line-height: 18px; }
  .ag { display: flex; justify-content: space-between; gap: 12px; padding: 5px 0; }
  .ag > span { min-width: 0; overflow-wrap: anywhere; }
  .ag button.lnk { flex: none; font-size: 13px; }
  .ag + input { margin-top: 4px; }
  p.ro { padding: 6px 0; overflow-wrap: anywhere; }
  p.ro + .hint { margin-top: 0; }
`],De=class extends C{constructor(){super(...arguments);this.listing=null;this.kinds=null;this.ask={mode:"add"};this.#t=Qt();this.#e=null;this.#n=!1;this.#i=null;this.#o=null;this.#u=()=>{};this.#s=new zt(e=>yt("projects",e),Ns,()=>this.requestUpdate());this.#a=!1;this.#p=null;this.#r=!1;this.#l=null;this.#d=0;this.#g=e=>{e.key==="Escape"&&(e.stopPropagation(),this.#v())};this.#c=e=>{let s=e.target.value;this.#t={...this.#t,folder:s},this.#l=null,this.#w(s,Ce),this.requestUpdate()};this.#E=e=>{this.#t=ks(this.#t,e.target.value),this.#l=null,this.requestUpdate()};this.#R=e=>{this.#t={...this.#t,create:e.target.checked},this.requestUpdate()};this.#N=async e=>{if(e.preventDefault(),this.#r||this.#a||!this.#P())return;let s=this.#h(),i=await this.#L(s);if(i===null||!this.isConnected||s!==this.#h()||!this.#P())return;let o=this.#t,r=Yt(Xt(this.#i,o.folder),this.kinds,o.kind)!==null,l=_s(o,{notesInstalled:this.listing?.notes_installed??!1,canCreate:r,answers:i});this.#r=!0,this.#l=null,this.requestUpdate();try{let a=await yt("projects","api/add",l),u=J(a.status,a.data,mt);this.#l=Es(u,this.listing?.home??null),u.outcome==="done"&&(this.#t={...Qt(),kind:this.#t.kind},this.#i=null,this.#s.change(null),this.#n=!1),u.outcome!=="refused"&&document.dispatchEvent(new Event(q))}finally{this.#r=!1,this.requestUpdate()}};this.#C=e=>{e.key!=="Enter"||this.#e===null||(e.preventDefault(),this.#e=Jt(this.#e),this.#l=null,this.requestUpdate())};this.#I=async e=>{if(e.preventDefault(),this.#r||this.#a||this.#e===null)return;let s=this.#h(),i=await this.#L(s);if(i===null||!this.isConnected||s!==this.#h()||this.#e===null)return;this.#e=Jt(this.#e);let o=Ie(this.#e,this.#$());if(o.length===0)return;this.#r=!0,this.#l=null,this.requestUpdate();let r=[],l=[],a=!1;try{for(let u of o){let m=u.route==="api/set",c=m&&i.length>0?{...u.body,answers:i}:u.body,f=await yt("projects",u.route,c),h=m?mt(f.data):null,g=J(f.status,f.data,m?()=>h:En);if(g.outcome==="done"){h!==null&&l.push(...h.notes,...h.warnings.map(Vt),...h.asked.map(Bt)),this.#e!==null&&(this.#e={...this.#e,base:g.value.project,stale:!1}),r.push(...u.parts);continue}a=!0,this.#l=g.outcome==="refused"?{outcome:"refused",lines:[Ms(r,g.text),...l]}:{outcome:"unknown",lines:[js,...l]},(g.outcome==="unknown"||r.length>0)&&document.dispatchEvent(new Event(q));break}a||(document.dispatchEvent(new Event(q)),l.length>0?this.#l={outcome:"done",lines:l}:this.#v())}finally{this.#r=!1,this.requestUpdate()}}}static{this.styles=go}static{this.properties={listing:{attribute:!1},kinds:{attribute:!1}}}#t;#e;#n;#i;#o;#u;#s;#a;#p;#r;#l;#d;connectedCallback(){super.connectedCallback(),this.#d+=1;let e=this.ask;e.mode==="add"&&(this.#t=Qt(e),this.#t.folder!==""&&this.#w(this.#t.folder)),this.#O()}disconnectedCallback(){super.disconnectedCallback(),this.#d+=1,this.#u(),this.#s.change(null)}firstUpdated(){this.focus()}focus(){this.renderRoot.querySelector('input[name="folder"]')?.focus()}willUpdate(e){let s=this.kinds;s!==null&&!s.found.some(o=>o.name===this.#t.kind)&&(this.#t={...this.#t,kind:ps(s,null)??""});let i=this.ask;if(i.mode==="edit"&&e.has("listing")){let o=this.listing?.projects.find(r=>r.key===i.key)??null;o!==null&&(this.#e=this.#e===null?Ne(o,this.#f()):Cs(this.#e,o,this.#$()))}this.#s.change(this.#h())}updated(){this.#s.rendered()}#f(){return this.listing?.home??null}#$(){return{home:this.#f(),notesInstalled:this.listing?.notes_installed??!1}}async#O(){let e=this.#d,s=await yt("projects","api/where");e===this.#d&&(this.#p=s.status===200?Ft(s.data)?.note??null:null,this.requestUpdate())}#w(e,s=0){if(this.#u(),e.trim()===""){this.#o=null;return}this.#o=e,this.#u=Ns(()=>this.#A(e),s)}async#A(e){let s=this.#d,i;try{i=await yt("projects",xs(e))}catch{i={status:0,data:null}}if(s!==this.#d||this.#t.folder!==e)return;this.#o=null;let o=i.status===200?gs(i.data):null;o!==null&&(this.#i={typed:e,answer:o},this.#t=ws(this.#t,o)),this.requestUpdate()}#h(){if(this.ask.mode==="edit"){let i=this.#e;if(i===null)return null;let o=Fe(i,this.#$())?.body;if(o===void 0||!("lead"in o||"no_lead"in o))return null;let r=Object.keys(o).filter(l=>l!=="key").map(l=>l.replace(/^no_/,"")).sort();return Me({folder:String(o.root??i.base.root),name:i.base.key,kind:String(o.kind??i.base.kind),lead:i.lead,changed:r})}let e=this.#t,s=Yt(Xt(this.#i,e.folder),this.kinds,e.kind)!==null;return Me(e,{canCreate:s})}async#L(e){this.#a=!0;try{let s=await this.#s.press(e);return s.action==="show"&&(await this.updateComplete,e===this.#h()&&this.renderRoot.querySelector("[data-question]")?.focus()),s.action==="send"?s.answers:null}finally{this.#a=!1}}#_(e){return s=>{this.#s.pick(e,s.target.value),this.#l=null,this.requestUpdate()}}#v(){this.dispatchEvent(new Event(mo))}#g;#x(e){return s=>{this.#t={...this.#t,[e]:s.target.value},this.#l=null,this.requestUpdate()}}#c;#E;#R;#N;#P(){let e=this.#t;return e.name.trim()!==""&&(e.named||this.#o===null)}render(){return this.ask.mode==="edit"?this.#e===null?p:this.#U(this.#e):this.#S()}#S(){let e=this.#t,s=this.#r,i=this.kinds,o=this.listing?.notes_installed??!1,r=Xt(this.#i,e.folder),l=r===null?"":bs(r),a=Yt(r,i,e.kind),m=vs(e.name,this.listing?.projects??[])?$s:!e.named&&e.name!==""?ys:"",c=this.#l;return d`<aside class="panel" aria-label="Add a project" data-part="panel" data-panel="add" @keydown=${this.#g}>
      <div class="ph"><b>Add a project</b><button type="button" class="lnk" data-action="close"
        @click=${()=>this.#v()}>Close</button></div>
      <form @submit=${this.#N} aria-busy=${s?"true":"false"}>
        <label class="f" for="p-folder">Folder</label><input id="p-folder" type="text" name="folder" autocomplete="off"
          spellcheck="false" ?disabled=${s} .value=${w(e.folder)} @input=${this.#c}>
        ${l!==""?d`<p class="hint" data-line="folder">${l}</p>`:p}
        ${a!==null?d`<label class="check" data-part="create"><input type="checkbox" name="create"
          ?disabled=${s} .checked=${w(e.create)} @change=${this.#R}>${a}</label>`:p}
        <label class="f" for="p-name">Name</label><input id="p-name" type="text" name="name" autocomplete="off"
          spellcheck="false" ?disabled=${s} .value=${w(e.name)} @input=${this.#E}>
        ${m!==""?d`<p class="hint" data-line="name">${m}</p>`:p}
        <button type="button" class="fold" data-action="more" aria-expanded=${this.#n?"true":"false"}
          @click=${()=>{this.#n=!this.#n,this.requestUpdate()}}><span><span class="ar">${this.#n?"▾":"▸"}</span>More</span><span class="d" data-line="more">${As(e,{notesInstalled:o})}</span></button>
        ${this.#n?this.#F(e,i,o,s):p}
        ${this.#p!==null?d`<p class="hint note" data-line="note">${this.#p}</p>`:p}
        ${this.#s.fields.map(f=>this.#m(f,s))}
        <div class="pbtns">
          <button type="button" class="lnk" data-action="cancel" @click=${()=>this.#v()}>Cancel</button>
          <button type="submit" class="btn" data-action="add-project" ?disabled=${s||!this.#P()}>Add project</button>
        </div>
        ${c!==null?d`<div class="said" data-line="said" data-outcome=${c.outcome} role="status">
          ${c.lines.map(f=>d`<p>${f}</p>`)}</div>`:p}
      </form>
    </aside>`}#m(e,s){let i=Z(e),o=this.#s.answer(e),r=`p-q-${i.replace(/[^A-Za-z0-9_-]/g,"-")}`;return e.choices.length>0?d`<label class="f" for=${r}>${e.text}</label><span class="sel"><select id=${r} name=${i}
          data-question=${i} ?disabled=${s} .value=${w(o)} @change=${this.#_(i)}>${o===""?d`<option value="" selected></option>`:p}${e.choices.map(l=>d`<option
          value=${l} ?selected=${l===o}>${l}</option>`)}</select>${He}</span>`:d`<label class="f" for=${r}>${e.text}</label><input id=${r} type="text" name=${i}
      data-question=${i} autocomplete="off" spellcheck="false" ?disabled=${s} .value=${w(o)}
      @input=${this.#_(i)}>`}#F(e,s,i,o){return d`<label class="f" for="p-kind">Kind</label><span class="sel"><select id="p-kind" name="kind"
        ?disabled=${o||s===null} .value=${w(e.kind)} @change=${this.#x("kind")}>${(s?.found??[]).map(r=>d`<option
          value=${r.name} title=${r.doc} ?selected=${r.name===e.kind}>${U(r.name)}</option>`)}</select>${He}</span>
      ${Le(s).map(r=>d`<p class="hint" data-line="broken">${r}</p>`)}
      <label class="f" for="p-lead">Lead</label><input id="p-lead" type="text" name="lead" autocomplete="off"
        spellcheck="false" ?disabled=${o} .value=${w(e.lead)} @input=${this.#x("lead")}>
      ${i?d`<label class="f" for="p-notes">Notes folder</label><input id="p-notes" type="text" name="notes_root"
        autocomplete="off" spellcheck="false" ?disabled=${o} .value=${w(e.notesRoot)} @input=${this.#x("notesRoot")}>`:p}`}#b(e){return s=>{this.#e!==null&&(this.#e={...this.#e,[e]:s.target.value},e!=="agent"&&(this.#l=null),this.requestUpdate())}}#T(e){this.#e!==null&&(this.#e=Ts(this.#e,e),this.#l=null,this.requestUpdate())}#C;#I;#U(e){let s=this.#r,i=this.kinds,o=this.#$(),r=e.base.key,l=this.#l;return d`<aside class="panel" aria-label=${`Edit ${r}`} data-part="panel" data-panel="edit"
        @keydown=${this.#g}>
      <div class="ph"><b>Edit ${r}</b><button type="button" class="lnk" data-action="close"
        @click=${()=>this.#v()}>Close</button></div>
      <form @submit=${this.#I} aria-busy=${s?"true":"false"}>
        <label class="f" for="p-folder">Folder</label><input id="p-folder" type="text" name="folder" autocomplete="off"
          spellcheck="false" ?disabled=${s} .value=${w(e.folder)} @input=${this.#b("folder")}>
        <label class="f" for="p-kind">Kind</label><span class="sel"><select id="p-kind" name="kind"
          ?disabled=${s||i===null} .value=${w(e.kind)} @change=${this.#b("kind")}>${fs(i,e.base.kind).map(a=>d`<option value=${a.value}
              ?selected=${a.value===e.kind}>${a.label}</option>`)}</select>${He}</span>
        ${Le(i).map(a=>d`<p class="hint" data-line="broken">${a}</p>`)}
        <label class="f" for="p-lead">Lead</label><input id="p-lead" type="text" name="lead" autocomplete="off"
          spellcheck="false" ?disabled=${s} .value=${w(e.lead)} @input=${this.#b("lead")}>
        <p class="f">Also works here</p>
        ${Ls(e).map(a=>d`<div class="ag" data-agent=${a}><span>${a}</span><button
          type="button" class="lnk" data-action="take-off" aria-label=${`Take off ${a}`} ?disabled=${s}
          @click=${()=>this.#T(a)}>Take off</button></div>`)}
        <input type="text" name="agent" aria-label="Add an agent by name" placeholder="Add an agent by name"
          autocomplete="off" spellcheck="false" ?disabled=${s} .value=${w(e.agent)}
          @input=${this.#b("agent")} @keydown=${this.#C}>
        ${o.notesInstalled?d`<label class="f" for="p-notes">Notes folder</label><input id="p-notes" type="text"
          name="notes_root" autocomplete="off" spellcheck="false" ?disabled=${s} .value=${w(e.notesRoot)}
          @input=${this.#b("notesRoot")}>`:p}
        <p class="f">Name</p><p class="ro" data-line="key">${r}</p>
        <p class="hint" data-line="name">${Rs}</p>
        ${e.stale?d`<p class="hint note" data-line="stale" role="status">${Ps}</p>`:p}
        ${this.#p!==null?d`<p class="hint note" data-line="note">${this.#p}</p>`:p}
        ${this.#s.fields.map(a=>this.#m(a,s))}
        <div class="pbtns">
          <button type="button" class="lnk" data-action="cancel" @click=${()=>this.#v()}>Cancel</button>
          <button type="submit" class="btn" data-action="save" ?disabled=${s||!Ue(e,o)}>Save</button>
        </div>
        ${l!==null?d`<div class="said" data-line="said" data-outcome=${l.outcome} role="status">
          ${l.lines.map(a=>d`<p>${a}</p>`)}</div>`:p}
      </form>
    </aside>`}};customElements.get(Fs)||customElements.define(Fs,De);var Ds="moxi-projects-page",Ks="Projects",qs="Act",ko="Open",Vs="Add a project",Bs="Change folder",Gs="Edit",Ao="Remove",_o="Start a session",So="Earlier",Eo="Find a project by its name or folder",Ro="Find a project",Po="Kind",jo="all",Lo="Clear",Ws="Show",To="Hide",zs="Goes",Xs="Stays",Co="Remove from Moxi",Mo="Cancel",Ys="Close",Oo="Add it back",No="Add",Fo=1100,Io=/\b\d{1,2}:\d{2}\s[AP]M\b/g;function $t(t){let n=[],e=0;for(let s of t.matchAll(Io)){let i=s.index;i>e&&n.push(t.slice(e,i)),n.push(d`<span class="tm-whole">${s[0]}</span>`),e=i+s[0].length}return n.length===0?t:(e<t.length&&n.push(t.slice(e)),n)}var Uo=G`
  :host { display: block; min-width: 0; color: var(--moxi-text); font-family: var(--moxi-font-sans); font-size: 14px;
          line-height: 20px; }
  * { box-sizing: border-box; }
  p { margin: 0; overflow-wrap: anywhere; }
  .moxi-page { font-size: 14px; line-height: 20px; }
  /* Beside the panel, where the window has the room, the host leaves the panel's width
     clear at the right edge; under that width the panel lies over the page. */
  @media (min-width: ${at(Fo)}px) {
    :host([data-side]) { margin-right: ${at(Ke)}px; }
  }

  .notice-wrap { margin-bottom: var(--moxi-space-5); }
  p.state, p.foot, p.said { margin: var(--moxi-space-4) 0 0; padding: 0 2px; overflow-wrap: anywhere; }
  p.state.dim, p.foot { color: var(--moxi-text-dim); }
  p.said { margin-bottom: var(--moxi-space-4); }
  .removed-only { margin-bottom: var(--moxi-space-4); }

  /* Toolbar: find box with / hint, kind filter and narrowed count. */
  .find-box { display: inline-flex; align-items: center; gap: 8px; flex: 1 1 260px; max-width: 440px; min-width: 0;
              height: 36px; padding: 0 var(--moxi-space-3); border: 1px solid var(--moxi-border-strong);
              border-radius: var(--moxi-radius); background: var(--moxi-bg-raised); color: var(--moxi-text-dim); }
  .find-box:focus-within { outline: 2px solid var(--moxi-accent); outline-offset: 1px; }
  .find-box moxi-ui-icon { flex: none; color: var(--moxi-text-dim); }
  .find-box input { flex: 1 1 auto; min-width: 0; height: 34px; padding: 0; border: 0; background: none;
                    color: var(--moxi-text); font: inherit; outline: none; }
  .find-box input::placeholder { color: var(--moxi-text-dim); opacity: 1; }
  .find-box input:focus-visible { outline: none; }
  .find-box .key-hint { flex: none; padding: 0 5px; border: 1px solid var(--moxi-border); border-radius: 4px;
                        color: var(--moxi-text-dim); font: 12px/18px var(--moxi-font-mono); }

  .filt { display: inline-flex; flex-wrap: wrap; align-items: center; gap: 8px 14px; margin-left: auto; min-width: 0; }
  .filt label { display: inline-flex; align-items: center; gap: 8px; color: var(--moxi-text-dim); font-size: 13px; }
  .filt .sel { position: relative; display: inline-flex; align-items: center; height: 36px;
               border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius);
               background: var(--moxi-bg-raised); padding: 0 26px 0 10px; }
  .filt select { appearance: none; border: 0; background: none; color: var(--moxi-text-dim); font: inherit;
                 font-size: 14px; cursor: pointer; outline: none; padding: 0; }
  .filt select.set { color: var(--moxi-text); }
  .filt .sel:focus-within { outline: 2px solid var(--moxi-accent); outline-offset: 1px; }
  .filt .sel .v { position: absolute; right: 10px; top: 50%; transform: translateY(-50%);
                  color: var(--moxi-text-dim); pointer-events: none; }
  .filt .n { color: var(--moxi-text-dim); font-size: 13px; font-variant-numeric: tabular-nums; }
  @media (max-width: 720px) {
    .find-box { flex: 1 1 100%; max-width: none; }
    .find-box .key-hint { display: none; }
    .filt { margin-left: 0; width: 100%; justify-content: space-between; }
  }
  .tm-whole { white-space: nowrap; }

  /* The last list kept while projects' page server isn't answering: every word dim. */
  .grps.kept { --moxi-text: var(--moxi-text-dim); color: var(--moxi-text-dim); }
  .grps { display: grid; gap: var(--moxi-space-6); }
  .grps .moxi-section { margin: 0; }
  .grps .moxi-section-head h2 { display: inline-flex; align-items: center; gap: 8px; }
  .grps .moxi-section-head moxi-ui-icon { color: var(--moxi-text-dim); flex: none; }

  /* The Project column gives short names and the pin room side by side in every state.
     Root font units keep headers and rows aligned as the font gets wider.
     Under 960 px of box Kind goes first, then Folder under 800 px. */
  .projects-table {
    --project-column-min: max(180px, 21rch);
    --moxi-row-columns: minmax(var(--project-column-min), 1.05fr)
      minmax(0, 1.2fr) 116px minmax(0, 1.85fr) 162px 114px;
  }
  @media (min-width: 721px) {
    @container (max-width: 959px) {
      .projects-table { --moxi-row-columns: minmax(var(--project-column-min), 1.05fr)
        minmax(0, 1.2fr) minmax(0, 1.85fr) 162px 114px; }
      .projects-table .c-kind { display: none; }
    }
    @container (max-width: 799px) {
      .projects-table { --moxi-row-columns: minmax(var(--project-column-min), 1.2fr)
        minmax(0, 2fr) 162px 114px; }
      .projects-table .c-folder { display: none; }
    }
  }
  .projects-table .p-name, .folders-table .p-name { color: var(--moxi-text); }
  .projects-table .c-folder, .folders-table .c-folder { overflow-wrap: anywhere; }
  .projects-table .c-status { overflow-wrap: anywhere; }
  .projects-table .c-status .st-text { color: var(--moxi-text); }
  .projects-table .c-status .sep { color: var(--moxi-text-dim); }
  .projects-table .c-active { font-variant-numeric: tabular-nums; }
  .projects-table .c-act, .folders-table .c-act { display: flex; justify-content: flex-end; align-items: center; }
  .projects-table [slot="cell"] .moxi-button, .folders-table [slot="cell"] .moxi-button { white-space: nowrap; }
  .projects-table moxi-ui-row[open] { background: var(--moxi-bg); }
  /* The project's cell: its mark and name, with the pin beside them. On a device with
     hover, Pin shows while the row is hovered or holds the focus. */
  .projects-table .c-project { display: flex; align-items: center; gap: 4px; }
  .projects-table .c-project .moxi-state { flex: 0 1 auto; min-width: 0; }
  .projects-table .c-project moxi-ui-pin { margin-left: auto; }
  .projects-table moxi-ui-row:hover, .projects-table moxi-ui-row:focus-within { --moxi-pin-shown: 1; }

  /* Folders that are not projects: Folder, Activity, Last active, Act (no chevron). */
  .folders-table { --moxi-row-columns: minmax(0, 1.8fr) minmax(0, 1.6fr) minmax(0, 1.2fr) 64px; }
  .folders-table .c-active { font-variant-numeric: tabular-nums; }

  /* At 720 px and under the label row isn't drawn, so the first card takes the frame's top
     corners from it: an open card's background then stays inside the rounded border. */
  @media (max-width: 720px) {
    .projects-table .c-act, .folders-table .c-act { justify-content: flex-start; padding-top: 6px; }
    .projects-table [slot="cell"]:empty, .folders-table [slot="cell"]:empty { display: none; }
    .moxi-box > .moxi-table > .moxi-labels:first-child + * {
      border-radius: var(--moxi-radius-lg) var(--moxi-radius-lg) 0 0; }
  }

  /* Earlier fold bar and More folders bar inside their boxes. */
  .earlier-bar, .more-row { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center;
                            gap: 8px 14px; padding: 10px 14px; color: var(--moxi-text-dim); font-size: 13px; }
  .earlier-bar b { color: var(--moxi-text); font-weight: 600; }
  .earlier-table { border-top: 1px solid var(--moxi-border); }
  .more-row { border-top: 1px solid var(--moxi-border); }

  /* A removed project's one line, in its place inside the table: dim, with its act in text colour. */
  .gone { display: block; border-top: 1px solid var(--moxi-border); }
  .gone-cell { padding: 10px 14px; color: var(--moxi-text-dim); overflow-wrap: anywhere; }
  .gone button { margin-left: 14px; padding: 0; border: 0; background: none; font: inherit; color: var(--moxi-text);
                 cursor: pointer; }
  .gone button:hover:not(:disabled) { text-decoration: underline; }
  .gone button:disabled { color: var(--moxi-text-dim); cursor: default; }
  .gone p { margin: 2px 0 0; }

  /* The opened project: one labelled row each, the label dim at the left in a 96 px
     column that keeps 8 px clear of the row's words (a longer label wraps), the link dim
     at the right. */
  .detail { min-width: 0; margin: 6px 0 2px; padding-top: 8px; border-top: 1px solid var(--moxi-border);
            font-size: 13px; line-height: 18px; cursor: auto; }
  .opened { min-width: 0; }
  .orow { display: grid; grid-template-columns: 96px minmax(0, 1fr) auto; padding: 3px 0; align-items: baseline;
          min-width: 0; }
  .orow .ok { min-width: 0; padding-right: 8px; color: var(--moxi-text-dim); overflow-wrap: anywhere; }
  .orow .ol { min-width: 0; overflow-wrap: anywhere; }
  .orow .ol p { margin: 0; }
  .orow .ol .d { color: var(--moxi-text-dim); }
  .orow .ol strong { font-weight: 600; color: var(--moxi-text); }
  .orow .ol a.out { color: inherit; text-decoration: underline; text-decoration-color: var(--moxi-border); }
  .orow .ol a.out:hover { text-decoration-color: currentColor; }
  .orow .oa { padding-left: 18px; color: var(--moxi-text-dim); text-decoration: none; white-space: nowrap; }
  .orow .oa:hover { text-decoration: underline; }
  .orow button.oa { padding: 0 0 0 18px; margin: 0; border: 0; background: none; font: inherit; cursor: pointer;
                    color: var(--moxi-text); }
  .foot { display: flex; flex-wrap: wrap; gap: 6px 18px; padding: 9px 0 0 96px; }
  .foot button { padding: 0; margin: 0; border: 0; background: none; font: inherit; cursor: pointer;
                 color: var(--moxi-text-dim); }
  .foot button.on { color: var(--moxi-text); }
  .foot a { color: var(--moxi-text-dim); text-decoration: none; }
  .foot a:hover { text-decoration: underline; }

  /* The remove step, under the foot and in line with the rows' words. */
  .step { display: grid; gap: 6px; margin: 10px 0 2px 96px; padding-top: 10px; border-top: 1px solid var(--moxi-border);
          min-width: 0; }
  .step .orow { padding: 0; }
  .step .q { margin: 0; font-size: 14px; line-height: 20px; font-weight: 600; overflow-wrap: anywhere; }
  .step p.dim { margin: 0; color: var(--moxi-text-dim); overflow-wrap: anywhere; }
  .step .then { padding-left: 96px; }
  .step .btns.then { padding-left: 0; }
  .step .btns { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 18px; padding: 4px 0 2px; }
  .step button.btn { padding: 5px 13px; border: 1px solid var(--moxi-border-strong); border-radius: 7px; background: none;
                     color: var(--moxi-text); font: inherit; font-size: 14px; line-height: 20px; cursor: pointer; }
  .step button.btn:hover:not(:disabled) { background: var(--moxi-bg-hover); }
  .step button.btn:disabled { color: var(--moxi-text-dim); border-color: var(--moxi-border); cursor: default; }
  .step button.lnk { padding: 0; border: 0; background: none; color: var(--moxi-text-dim); font: inherit; font-size: 14px;
                     line-height: 20px; cursor: pointer; }
  @media (max-width: 720px) {
    .opened .orow { display: flex; flex-wrap: wrap; column-gap: 18px; }
    .opened .ok { flex: 0 0 100%; box-sizing: border-box; }
    .opened .ol { flex: 1 1 180px; }
    .opened .orow .oa { padding-left: 0; max-width: 100%; white-space: normal; overflow-wrap: anywhere; }
    .foot { padding-left: 0; }
    .step { margin-left: 0; }
    .step .orow { grid-template-columns: minmax(0, 1fr) auto; }
    .step .ok { grid-column: 1 / -1; }
    .step .then { padding-left: 0; }
  }
`,Ve=class extends C{constructor(){super();this.route="";this.#t=null;this.#e=null;this.#n=null;this.#i="open";this.#o=null;this.#u=null;this.#s=null;this.#a=null;this.#p=new wo(ce);this.#r=null;this.#l=0;this.#d=null;this.#f=null;this.#$=null;this.#O=0;this.#w="";this.#A=null;this.#h=!1;this.#L=!1;this.#_=[];this.#v=!0;this.#g=void 0;this.#c=new Map;this.#E=new Set;this.#R=[];this.#N=new Map;this.#P=[];this.#S="[]";this.#F=new xt(Date.now());this.#b=null;this.#T=null;this.#C=null;this.#I=()=>{this.#D()};this.#U=()=>{document.visibilityState==="visible"&&this.#D()};this.#x=document.createElement("div"),this.#x.hidden=!0,this.#x.dataset.part="facts",this.#x.addEventListener(wn,e=>{e.stopPropagation();let s=this.#N.get(e.target.localName);s!==void 0&&this.#R.includes(s)&&this.#m.heard(s,e.detail,this.#P,this.#n)}),this.#m=new Kt(e=>{requestAnimationFrame(()=>e())},()=>this.requestUpdate(),(e,s)=>console.warn(`moxi: ${e}'s project facts refused in part:
${s.join(`
`)}`))}static{this.styles=[bo,Uo]}static{this.properties={route:{type:String}}}#t;#e;#n;#i;#o;#u;#s;#a;#p;#r;#l;#d;#f;#$;#O;#w;#A;#h;#L;#_;#v;#g;#x;#c;#E;#R;#N;#P;#S;#m;#F;#b;#T;#C;#I;#U;connectedCallback(){super.connectedCallback();let e=()=>this.requestUpdate();this.#F=new xt(Date.now()),this.#b=setTimeout(()=>this.requestUpdate(),Se),this.#p.start(()=>this.requestUpdate()),this.#u=de(this.route),this.#t=new ft(()=>V("projects","api/projects"),Sn,()=>this.#et()),this.#e=new ft(()=>V("projects","api/kinds"),Pn,e),this.#D(),this.#T=vo("ui","modules",s=>{this.#g=s,this.#B()}),this.#C=yo({find:()=>{let s=this.renderRoot.querySelector('[data-part="find"] input');s!==null&&(s.focus(),s.select())}}),document.addEventListener("visibilitychange",this.#U),document.addEventListener(q,this.#I)}disconnectedCallback(){super.disconnectedCallback();for(let e of[this.#t,this.#e])e?.close();this.#t=this.#e=null,this.#T?.(),this.#T=null,this.#C?.stop(),this.#C=null,this.#b!==null&&clearTimeout(this.#b),this.#b=null,this.#p.stop(),this.#R=[];for(let[e,s]of this.#c)s.remove(),this.#m.forget(e);this.#c.clear(),this.#g=void 0,document.removeEventListener("visibilitychange",this.#U),document.removeEventListener(q,this.#I)}#D(){this.#t?.refresh(),this.#e?.refresh(),this.#n!==null&&this.#q(this.#n)}async#q(e){let s=++this.#O,i;try{i=await V("projects",`api/github?key=${encodeURIComponent(e)}`)}catch{return}if(s!==this.#O||this.#n!==e)return;let o=i.status===200?Rn(i.data):null;this.#$={key:e,repo:o?.github??null},this.requestUpdate()}willUpdate(e){e.has("route")&&this.isConnected&&(this.#u=de(this.route),this.#V())}#et(){let e=this.#t?.value?.projects??[];if(this.#t?.value!=null){let i=Bn(e),o=JSON.stringify(i);if(o!==this.#S){this.#P=i,this.#S=o;for(let r of this.#c.values())r.setAttribute("projects",o)}}this.#n!==null&&this.#t?.failure===null&&(e.find(o=>o.key===this.#n)??null)===null&&(this.#r?.said!=null&&(this.#f=this.#r.said),this.#k(),this.#y());let s=this.#d;s!==null&&ue(e,s.project.key)!==null&&(this.#d=null),this.#V(),this.#B(),this.requestUpdate()}#nt(){return this.#n!==null?{piece:this.#i,key:this.#n}:this.#o!==null?{piece:"add"}:Ct}#y(){let e=yn(this.#nt(),location.pathname);e!==null&&history.replaceState(history.state,"",e)}#V(){let e=this.#u,s=this.#t;if(!(e===null||s?.value==null||s.failure!==null)){if(this.#u=null,this.#s=null,e.piece==="list")this.#k();else if(e.piece==="add")this.#k(),this.#o={mode:"add"};else{let i=ue(s.value.projects,e.key),o=i===null?null:this.#st(i);o===null?(this.#k(),this.#s=e.key):(this.#M(o,e.piece),this.#a="open")}this.#y(),this.requestUpdate()}}#k(){this.#G(null),this.#i="open",this.#o=null,this.#r=null}#M(e,s){this.#G(e.key),s!=="remove"?this.#r=null:(this.#i!=="remove"||this.#r?.key!==e.key)&&this.#rt(e.key),this.#i=s,this.#o=null}#st(e){return e===null?null:this.#t?.value?.projects.find(s=>s.key===e)??null}#B(){if(this.#g===void 0||this.#t?.value==null)return;let e=Vn(this.#g,s=>this.#c.has(s)||qe(s).some(i=>i.name===Nt));this.#R=e;for(let s of e){let i=qe(s).find(o=>o.name===Nt)?.element;i!==void 0&&this.#N.set(i,s)}for(let[s,i]of[...this.#c])e.includes(s)||(i.remove(),this.#c.delete(s),this.#m.forget(s));for(let s of e)!this.#c.has(s)&&!this.#E.has(s)&&this.#it(s);this.requestUpdate()}async#it(e){this.#E.add(e);let s=null;try{s=await $o(this.#x,e,Nt,this.#ot())}catch(i){console.error(`moxi: ${e}'s project facts could not be placed`,i)}this.#E.delete(e),s!==null&&this.isConnected&&this.#R.includes(e)&&!this.#c.has(e)?(s.setAttribute("projects",this.#S),this.#n===null?s.removeAttribute("open"):s.setAttribute("open",this.#n),this.#c.set(e,s)):s?.remove(),this.requestUpdate()}#ot(){return this.#n===null?{projects:this.#S}:{projects:this.#S,open:this.#n}}#G(e){if(e!==this.#n){this.#n=e,this.#$=null,e!==null&&this.#q(e);for(let s of this.#c.values())e===null?s.removeAttribute("open"):s.setAttribute("open",e)}}#K(){document.dispatchEvent(new Event(q))}#rt(e){this.#l+=1,this.#r={key:e,refusals:null,failed:null,note:null,sending:!1,said:null},this.#W(this.#l),this.#lt(this.#l)}#j(e){return e===this.#l?this.#r:null}async#W(e){let s=this.#j(e)?.key;if(s===void 0)return;let i;try{i=await V("projects",`api/remove-check?key=${encodeURIComponent(s)}`)}catch{i={status:0,data:null}}let o=this.#j(e);if(o===null)return;let r=J(i.status,i.data,Ln);this.#r=r.outcome==="done"?{...o,refusals:r.value.refusals,failed:null}:{...o,failed:r.text},this.requestUpdate()}async#lt(e){let s;try{s=await V("projects","api/where")}catch{return}let i=this.#j(e);i!==null&&(this.#r={...i,note:s.status===200?Ft(s.data)?.note??null:null},this.requestUpdate())}async#at(e){let s=this.#l,i=this.#j(s);if(i===null||i.sending||i.refusals===null||i.refusals.length>0)return;this.#r={...i,sending:!0,said:null},this.requestUpdate();let o=ns(),r=await this.#dt(e.key,o);if(r.outcome==="removed"){let l=this.#_.indexOf(e.key);this.#d={project:e,after:l>0?this.#_[l-1]:null,sending:!1,said:null},this.#n===e.key&&(this.#k(),this.#y()),this.#K()}else if(r.outcome==="held"){await this.#W(s);let l=this.#j(s);if(l!==null){let a=l.refusals!==null&&l.refusals.length>0;this.#r={...l,sending:!1,said:a?null:r.reason}}}else{let l=this.#j(s);l!==null&&(this.#r={...l,sending:!1,said:r.outcome==="refused"?r.text:es}),r.outcome==="unknown"&&this.#K()}this.requestUpdate()}async#dt(e,s){let i;try{i=await V("projects","api/remove",{key:e,job:s})}catch{i={status:0,data:null}}let o=J(i.status,i.data,$e);if(o.outcome==="done")return je(o.value);if(o.outcome==="refused")return{outcome:"refused",text:o.text};try{let r=await V("projects",`api/remove-status?job=${s}`),l=r.status===200?$e(r.data):null;if(l!==null)return je(l)}catch{}return{outcome:"unknown"}}async#ut(){let e=this.#d;if(e===null||e.sending)return;this.#d={...e,sending:!0,said:null},this.requestUpdate();let s;try{s=await V("projects","api/add",ss(e.project,{notesInstalled:this.#t?.value?.notes_installed??!1}))}catch{s={status:0,data:null}}let i=J(s.status,s.data,mt);this.#d?.project.key===e.project.key&&(this.#d=i.outcome==="done"?null:{...this.#d,sending:!1,said:i.outcome==="refused"?i.text:Oe}),i.outcome!=="refused"&&this.#K(),this.requestUpdate()}render(){let e=this.#t;if(e===null)return p;let s=vn(e,this.#p.waitedMs()),i=_e(s);if(s.state==="gone")return d`<section class="moxi-page" data-part="list" data-state="gone">
        ${this.#z(null,!1)}
        ${i!==null?d`<div class="notice-wrap"><moxi-ui-notice kind="failure" summary=${i.summary}
          data-line="failed"></moxi-ui-notice></div>`:p}
      </section>`;let o=this.#ct();return d`${this.#pt(e,s)}
      ${o!==null?mn(JSON.stringify(o),d`<moxi-projects-panel .ask=${o} .listing=${e.value}
        .kinds=${this.#e?.value??null} ?hidden=${!s.acts}
        @moxi-projects-panel-close=${()=>this.#$t()}></moxi-projects-panel>`):p}
      ${this.#x}`}#ct(){return this.#o!==null?this.#o:this.#n!==null&&this.#i==="edit"?{mode:"edit",key:this.#n}:null}#pt(e,s){let i=this.#f,o=_e(s),r=s.rows?e.value:null,l=this.#m.reports(),a=this.#g===void 0||e.value==null?null:this.#c.size+this.#E.size,u=this.#F.held(a,this.#m.reported,Date.now()),m=this.#v?[]:this.#_;this.#v=u;let c=s.acts?this.#n:null,f=Date.now()/1e3,h=r===null?null:{home:r.home,reports:l,open:c,now:f,times:Hs},g=r!==null&&r.projects.length>0?qn(r.projects,h,{find:this.#w,kind:this.#A,held:u,previous:m}):null,b=r!==null&&g!==null?Dn(r.projects,g,h):null,A=r===null?null:as(l,{home:r.home,now:f,hasProjects:r.projects.length>0,showAll:this.#L,roots:r.projects.map(R=>R.root),times:Hs}),v=r!==null&&r.projects.length>0;return d`<section class="moxi-page" data-part="list" data-state=${s.state}>
      ${this.#z(b,s.acts&&v)}
      ${s.state==="loading"&&s.line!==null?d`<p class="state dim" data-line="reading" role="status">${s.line}</p>`:p}
      ${o!==null?d`<div class="notice-wrap"><moxi-ui-notice kind="failure" summary=${o.summary}
        cause=${o.cause??p} data-line="failed"></moxi-ui-notice></div>`:p}
      ${i!==null&&s.acts?d`<p class="said" data-line="said" role="status">${i}</p>`:p}
      ${r===null?p:v?this.#ht(r,g,A,s.acts):s.acts?d`${this.#d!==null?d`<div class="moxi-box removed-only">${this.#Q(this.#d)}</div>`:p}
          <moxi-ui-empty icon="project" line=${rs} detail=${os(l)} data-part="empty">
            <button type="button" slot="act" class="moxi-button" data-action="add" @click=${()=>this.#J()}>
              <moxi-ui-icon name="add"></moxi-ui-icon>${Vs}
            </button>
          </moxi-ui-empty>
          ${A!==null?d`<div class="grps">${this.#Y(A,!0)}</div>`:p}`:p}
      ${this.#s!==null&&s.acts?d`<p class="foot" data-line="unknown">${$n(this.#s)}</p>`:p}
    </section>`}#z(e,s){return d`<header class="moxi-header">
      <div>
        <h1 class="moxi-title">${Ks}</h1>
        ${e!==null?d`<p class="moxi-summary" data-line="summary"><span data-line="count"><b>${e.countN}</b> ${e.countWord}</span>${e.missing>0?d` · <span data-line="missing"><b>${e.missing}</b> ${e.missing===1?"missing folder":"missing folders"}</span>`:p}${e.attention>0?d` · <span data-line="attention"><b>${e.attention}</b> ${e.attention===1?"needs attention":"need attention"}</span>`:p}${e.earlier>0?d` · <span data-line="earlier-count"><b>${e.earlier}</b> earlier</span>`:p}</p>`:p}
      </div>
      ${s?d`<div class="moxi-header-acts"><button type="button" class="moxi-button" data-action="add"
        @click=${()=>this.#J()}><moxi-ui-icon name="add"></moxi-ui-icon>${Vs}</button></div>`:p}
    </header>`}#ht(e,s,i,o){this.#_=s.order;let r=new Map(e.projects.map(f=>[f.key,f])),l=f=>this.#gt(r.get(f.key),f,o),a=o?this.#d:null,u=[...s.rows];a!==null&&u.splice(is(s.rows.map(f=>f.key),a.after),0,a);let m=f=>"project"in f?this.#Q(f):l(f),c=u.length===0&&s.shownOf!==null;return d`${s.long?this.#mt(s):p}
      <div class=${o?"grps":"grps kept"}>
        <section class="moxi-section" data-part="projects">
          ${c?d`<moxi-ui-empty icon="find" line="No matching projects"
            detail="Try another search or choose all kinds." data-line="no-match"></moxi-ui-empty>`:u.length===0?p:d`<div class="moxi-box"><div class="moxi-table projects-table"
              role="table" aria-label=${Ks}>
              ${this.#X()}
              ${Tt(u,f=>"project"in f?`
${f.project.key}`:f.key,m)}
            </div></div>`}
        </section>
        ${s.earlierLine!==null?d`<section class="moxi-section" data-part="earlier">
          <div class="moxi-box">
            <div class="earlier-bar">
              <span><b>${So}</b><span class="sep"> · </span><span data-line="earlier">${s.earlierLine}</span></span>
              <button type="button" class="moxi-button moxi-small moxi-quiet" data-action="earlier"
                aria-expanded=${this.#h?"true":"false"}
                @click=${()=>{this.#h=!this.#h,this.requestUpdate()}}>${this.#h?To:Ws}</button>
            </div>
            ${this.#h?d`<div class="moxi-table projects-table earlier-table" role="table"
              aria-label="Earlier projects">
              ${this.#X()}
              ${Tt(s.earlier,f=>f.key,l)}
            </div>`:p}
          </div>
        </section>`:p}
        ${i!==null?this.#Y(i,o):p}
      </div>`}#X(){return d`<div class="moxi-labels" role="row">${In.map(e=>d`<div role="columnheader"
      class="c-${e.key}${e.numeric?" moxi-num":""}">${e.label!==""?e.label:d`<span class="moxi-visually-hidden">${qs}</span>`}</div>`)}<div role="columnheader"><span
      class="moxi-visually-hidden">${ko}</span></div></div>`}#Y(e,s){return d`<section class="moxi-section" data-part="folders">
      <div class="moxi-section-head">
        <h2><moxi-ui-icon name="project"></moxi-ui-icon><span data-line="folders">${e.label}</span><span
          class="moxi-chip moxi-count">${e.rows.length}</span></h2>
      </div>
      <div class="moxi-box">
        <div class="moxi-table folders-table" role="table" aria-label=${e.label}>
          <div class="moxi-labels" role="row">
            <div role="columnheader" class="c-folder">Folder</div>
            <div role="columnheader" class="c-status">Activity</div>
            <div role="columnheader" class="c-active moxi-num">Last active</div>
            <div role="columnheader" class="c-act"><span class="moxi-visually-hidden">${qs}</span></div>
          </div>
          ${Tt(e.rows,i=>i.folder,i=>this.#ft(i,s))}
        </div>
        ${e.more!==null?d`<div class="more-row"><span data-line="more-folders">${e.more}</span>${e.canShow&&s?d`<button type="button" class="moxi-button moxi-small moxi-quiet"
            data-action="show-folders" @click=${()=>{this.#L=!0,this.requestUpdate()}}>${Ws}</button>`:p}</div>`:p}
      </div>
    </section>`}#ft(e,s){return d`<moxi-ui-row layout="table" name=${e.name} data-folder=${e.folder}>
      <div slot="cell" role="cell" class="c-folder"><span class="p-name" data-line="name">${e.name}</span></div>
      <div slot="cell" role="cell" class="c-status" data-label=${e.where!==null?"Activity":p}>${e.where!==null?d`<span data-line="activity">${e.where}</span>`:p}</div>
      <div slot="cell" role="cell" class="c-active moxi-num" data-label="Last active"><span data-line="active">${$t(e.fact)}</span></div>
      <div slot="cell" role="cell" class="c-act">${s?d`<button type="button" class="moxi-button moxi-small"
        data-action="add-folder" @click=${i=>{i.stopPropagation(),this.#yt(e)}}>${No}</button>`:p}</div>
    </moxi-ui-row>`}#mt(e){return d`<div class="moxi-toolbar" data-part="toolbar">
      <div class="find-box" data-part="find">
        <moxi-ui-icon name="find"></moxi-ui-icon>
        <input type="text" aria-label=${Eo} placeholder=${Ro} autocomplete="off"
          spellcheck="false" .value=${w(this.#w)} @input=${s=>{this.#w=s.target.value,this.requestUpdate()}}>
        ${this.#w!==""?d`<button type="button" class="moxi-button moxi-small moxi-quiet"
          data-action="clear-find" @click=${()=>{this.#w="",this.requestUpdate()}}>${Lo}</button>`:d`<kbd class="key-hint" aria-hidden="true">/</kbd>`}
      </div>
      ${e.kinds.length>0||e.shownOf!==null?d`<div class="filt" data-part="filters">
        ${e.kinds.length>0?d`<label><span class="k">${Po}</span><span class="sel"><select
          class=${this.#A!==null?"set":""} data-action="kind" .value=${w(this.#A??"")}
          @change=${s=>{let i=s.target.value;this.#A=i===""?null:i,this.requestUpdate()}}><option value="">${jo}</option>${e.kinds.map(s=>d`<option value=${s}
            ?selected=${s===this.#A}>${U(s)}</option>`)}</select><span class="v"
            aria-hidden="true">▾</span></span></label>`:p}
        ${e.shownOf!==null?d`<span class="n" data-line="shown">${e.shownOf}</span>`:p}
      </div>`:p}
    </div>`}#gt(e,s,i){let o=i&&s.act==="Close",r=[];s.statusLead!==null&&r.push(d`<span class="moxi-need">${$t(s.statusLead)}</span>`),s.statusRest!==null&&r.push(d`<span class="st-text">${$t(s.statusRest)}</span>`),s.statusTail!==null&&r.push(d`<span>${$t(s.statusTail)}</span>`);let l=r.length>0;return d`<moxi-ui-row layout="table" name=${s.name} note=${s.note??p} ?toggles=${i}
        ?open=${o} data-key=${s.key} data-mark=${s.mark}
        @moxi-row-toggle=${()=>{i&&this.#xt(e)}}>
      <div slot="cell" role="cell" class="c-project"><span class="moxi-state"><moxi-ui-mark plain
        state=${s.mark}></moxi-ui-mark><span class=${s.need?"moxi-need":"p-name"}
        data-line="name">${s.name}</span></span><moxi-ui-pin own kind=${Gn} key=${s.key}
        label=${s.key}></moxi-ui-pin></div>
      <div slot="cell" role="cell" class="c-folder" data-label="Folder"><span data-line="folder">${s.root}</span></div>
      <div slot="cell" role="cell" class="c-kind" data-label="Kind"><span data-line="kind">${s.kind}</span></div>
      <div slot="cell" role="cell" class="c-status" data-label=${l?"Status":p}>${l?d`<span data-line="status">${r.map((a,u)=>u===0?a:d`<span
          class="sep">${M}</span>${a}`)}</span>`:p}</div>
      <div slot="cell" role="cell" class="c-active moxi-num" data-label=${s.fact!==null?"Last active":p}>${s.fact!==null?d`<span data-line="active">${$t(s.fact)}</span>`:p}</div>
      <div slot="cell" role="cell" class="c-act">${i&&s.changeFolder&&!o?d`<button type="button"
        class="moxi-button moxi-small" data-action="change-folder"
        @click=${a=>{a.stopPropagation(),this.#H(e)}}>${Bs}</button>`:p}</div>
      ${o?this.#vt(e):p}
    </moxi-ui-row>`}#Q(e){return d`<div class="gone" role="row" data-part="removed" data-key=${e.project.key}>
      <div role="cell" class="gone-cell">
        <span data-line="removed">${ts(e.project.key)}</span><button type="button" data-action="add-back"
          ?disabled=${e.sending} @click=${()=>{this.#ut()}}>${Oo}</button>
        ${e.said!==null?d`<p data-line="said" role="status">${e.said}</p>`:p}
      </div>
    </div>`}#xt(e){this.#n===e.key?this.#k():this.#M(e,"open"),this.#s=null,this.#f=null,this.#y(),this.requestUpdate()}#H(e){this.#M(e,"edit"),this.#s=null,this.#y(),this.requestUpdate(),this.updateComplete.then(()=>this.renderRoot.querySelector("moxi-projects-panel")?.focus())}#bt(e){this.#M(e,"remove"),this.#s=null,this.#f=null,this.#y(),this.requestUpdate()}#J(){this.#k(),this.#s=null,this.#f=null,this.#o={mode:"add"},this.#y(),this.requestUpdate()}#yt(e){this.#k(),this.#s=null,this.#f=null,this.#o=ls(e),this.#y(),this.requestUpdate()}#$t(){let e='[data-action="add"]';this.#o!==null?this.#o=null:this.#n!==null&&this.#i==="edit"&&(this.#i="open",e=`moxi-ui-row[data-key="${CSS.escape(this.#n)}"] [data-part="foot"] [data-action="edit"]`),this.#y(),this.requestUpdate(),this.updateComplete.then(()=>this.renderRoot.querySelector(e)?.focus())}#vt(e){let s=this.#t?.value,i=Xn(e,{home:s?.home??null,notesInstalled:s?.notes_installed??!1,reports:this.#m.reports(),installed:Ee(this.#g),github:this.#$?.key===e.key?this.#$.repo:null});return d`<div class="detail">
      <div class="opened" data-part="opened">${i.map(o=>this.#_t(e,o))}</div>
      <div class="foot" data-part="foot">
        <button type="button" data-action="edit" class=${this.#i==="remove"?"":"on"}
          aria-pressed=${this.#i==="edit"?"true":"false"}
          @click=${()=>this.#H(e)}>${Gs}</button>
        <button type="button" data-action="remove" class=${this.#i==="remove"?"on":""}
          aria-pressed=${this.#i==="remove"?"true":"false"}
          @click=${()=>this.#bt(e)}>${Ao}</button>
        ${Is("launcher")&&!xo()?this.#wt(e):p}
      </div>
      ${this.#i==="remove"&&this.#r?.key===e.key?this.#kt(e,this.#r):p}
    </div>`}#wt(e){let s=zn(e.key);return d`<a href=${`/m/ui/${s}`} data-action="start" @click=${i=>{i.button!==0||i.metaKey||i.ctrlKey||i.shiftKey||i.altKey||(i.preventDefault(),Us("ui",s))}}>${_o}</a>`}#kt(e,s){if(s.refusals===null)return s.failed===null?p:d`<div class="step" data-part="remove" data-state="failed">
        <p class="dim" data-line="said" role="status">${s.failed}</p>
        <div class="btns"><button type="button" class="lnk" data-action="cancel"
          @click=${()=>this.#tt(e)}>${Ys}</button></div></div>`;let i=this.#t?.value,o={home:i?.home??null,notesInstalled:i?.notes_installed??!1,reports:this.#m.reports(),installed:Ee(this.#g)},r=s.refusals.length>0,l=s.sending,a=d`
      ${s.note!==null?d`<p class="dim then" data-line="note">${s.note}</p>`:p}
      <div class="btns then">
        <button type="button" class="btn" data-action="remove-press" ?disabled=${r||l}
          @click=${()=>{this.#at(e)}}>${Co}</button>
        <button type="button" class="lnk" data-action="cancel" @click=${()=>this.#tt(e)}>${r?Ys:Mo}</button>
      </div>
      ${s.said!==null?d`<p class="dim then" data-line="said" role="status">${s.said}</p>`:p}`;if(r){let m=Zn(e,s.refusals,c=>this.#At(c));return d`<div class="step" data-part="remove" data-state="refused">
        <p class="q" data-line="title">${Qn(e.key)}</p>
        ${m.map(c=>d`<div class="orow" data-label=${c.label}><span class="ok">${c.label}</span>
          <div class="ol">${c.lines.map(f=>d`<p>${f}</p>`)}</div>
          ${c.page!==null?this.#Z(c.page,c.label):c.edit?d`<button type="button" class="oa" data-action="edit"
              @click=${()=>this.#H(e)}>${Gs}</button>`:p}</div>`)}
        <p class="dim then" data-line="unchanged">${Jn}</p>
        ${a}</div>`}let u=Yn(e,o);return d`<div class="step" data-part="remove" data-state="ask">
      <p class="q" data-line="title">${u.title}</p>
      <div class="orow" data-label=${zs}><span class="ok">${zs}</span><div class="ol"><p>${Pe}</p></div></div>
      ${u.stays.length>0?d`<div class="orow" data-label=${Xs}><span class="ok">${Xs}</span>
        <div class="ol">${u.stays.map(m=>d`<p>${m}</p>`)}</div></div>`:p}
      <p class="dim then" data-line="foot">${u.foot}</p>
      ${a}</div>`}#At(e){return Is(e)?qe(e).find(s=>s.name==="page")?.title??null:null}#Z(e,s,i=""){return d`<a class="oa" href=${`/m/${e}/${i}`} data-action="link" @click=${o=>{o.button!==0||o.metaKey||o.ctrlKey||o.shiftKey||o.altKey||(o.preventDefault(),Us(e,i))}}>${s}</a>`}#tt(e){this.#M(e,"open"),this.#y(),this.requestUpdate(),this.updateComplete.then(()=>this.renderRoot.querySelector(`moxi-ui-row[data-key="${CSS.escape(e.key)}"] [data-part="foot"] [data-action="remove"]`)?.focus())}#_t(e,s){let i=s.link;return s.href!==void 0?d`<div class="orow" data-label=${s.label}><span class="ok">${s.label}</span>
        <div class="ol">${s.lines.map(o=>d`<p><a class="out" href=${s.href} target="_blank"
          rel="noopener noreferrer" data-action="github">${o.parts.map(r=>r.text).join(M)}</a></p>`)}</div>
      </div>`:d`<div class="orow" data-label=${s.label}><span class="ok">${s.label}</span>
      <div class="ol">${s.lines.map(o=>d`<p class=${o.dim?"d":""}>${o.parts.map((r,l)=>r.heavy?d`${l>0?d`<span class="d">${M}</span>`:""}<strong>${r.text}</strong>`:l>0?d`<span class="d">${M}${r.text}</span>`:r.text)}</p>`)}</div>
      ${i!==null?this.#Z(i.module,i.text,i.route):s.changeFolder?d`<button type="button" class="oa fix" data-action="change-folder"
          @click=${()=>this.#H(e)}>${Bs}</button>`:p}
    </div>`}updated(){if(this.#a!==null){let s=this.#n===null?null:this.renderRoot.querySelector(`moxi-ui-row[data-key="${CSS.escape(this.#n)}"]`);this.#a=null,s?.scrollIntoView({block:"nearest"})}let e=this.renderRoot.querySelector("moxi-projects-panel");this.toggleAttribute("data-side",e!==null&&!e.hidden)}};customElements.get(Ds)||customElements.define(Ds,Ve);export{Ve as ProjectsPage};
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

lit-html/directives/keyed.js:
  (**
   * @license
   * Copyright 2021 Google LLC
   * SPDX-License-Identifier: BSD-3-Clause
   *)
*/
