var se=globalThis,ne=se.ShadowRoot&&(se.ShadyCSS===void 0||se.ShadyCSS.nativeShadow)&&"adoptedStyleSheets"in Document.prototype&&"replace"in CSSStyleSheet.prototype,xe=Symbol(),Ze=new WeakMap,J=class{constructor(s,t,n){if(this._$cssResult$=!0,n!==xe)throw Error("CSSResult is not constructable. Use `unsafeCSS` or `css` instead.");this.cssText=s,this.t=t}get styleSheet(){let s=this.o,t=this.t;if(ne&&s===void 0){let n=t!==void 0&&t.length===1;n&&(s=Ze.get(t)),s===void 0&&((this.o=s=new CSSStyleSheet).replaceSync(this.cssText),n&&Ze.set(t,s))}return s}toString(){return this.cssText}},Xe=e=>new J(typeof e=="string"?e:e+"",void 0,xe),D=(e,...s)=>{let t=e.length===1?e[0]:s.reduce((n,r,i)=>n+(a=>{if(a._$cssResult$===!0)return a.cssText;if(typeof a=="number")return a;throw Error("Value passed to 'css' function must be a 'css' function result: "+a+". Use 'unsafeCSS' to pass non-literal values, but take care to ensure page security.")})(r)+e[i+1],e[0]);return new J(t,e,xe)},et=(e,s)=>{if(ne)e.adoptedStyleSheets=s.map(t=>t instanceof CSSStyleSheet?t:t.styleSheet);else for(let t of s){let n=document.createElement("style"),r=se.litNonce;r!==void 0&&n.setAttribute("nonce",r),n.textContent=t.cssText,e.appendChild(n)}},ke=ne?e=>e:e=>e instanceof CSSStyleSheet?(s=>{let t="";for(let n of s.cssRules)t+=n.cssText;return Xe(t)})(e):e;var{is:xs,defineProperty:ks,getOwnPropertyDescriptor:As,getOwnPropertyNames:Ss,getOwnPropertySymbols:Ps,getPrototypeOf:Es}=Object,re=globalThis,tt=re.trustedTypes,Rs=tt?tt.emptyScript:"",qs=re.reactiveElementPolyfillSupport,z=(e,s)=>e,Ae={toAttribute(e,s){switch(s){case Boolean:e=e?Rs:null;break;case Object:case Array:e=e==null?e:JSON.stringify(e)}return e},fromAttribute(e,s){let t=e;switch(s){case Boolean:t=e!==null;break;case Number:t=e===null?null:Number(e);break;case Object:case Array:try{t=JSON.parse(e)}catch{t=null}}return t}},nt=(e,s)=>!xs(e,s),st={attribute:!0,type:String,converter:Ae,reflect:!1,useDefault:!1,hasChanged:nt};Symbol.metadata??=Symbol("metadata"),re.litPropertyMetadata??=new WeakMap;var S=class extends HTMLElement{static addInitializer(s){this._$Ei(),(this.l??=[]).push(s)}static get observedAttributes(){return this.finalize(),this._$Eh&&[...this._$Eh.keys()]}static createProperty(s,t=st){if(t.state&&(t.attribute=!1),this._$Ei(),this.prototype.hasOwnProperty(s)&&((t=Object.create(t)).wrapped=!0),this.elementProperties.set(s,t),!t.noAccessor){let n=Symbol(),r=this.getPropertyDescriptor(s,n,t);r!==void 0&&ks(this.prototype,s,r)}}static getPropertyDescriptor(s,t,n){let{get:r,set:i}=As(this.prototype,s)??{get(){return this[t]},set(a){this[t]=a}};return{get:r,set(a){let d=r?.call(this);i?.call(this,a),this.requestUpdate(s,d,n)},configurable:!0,enumerable:!0}}static getPropertyOptions(s){return this.elementProperties.get(s)??st}static _$Ei(){if(this.hasOwnProperty(z("elementProperties")))return;let s=Es(this);s.finalize(),s.l!==void 0&&(this.l=[...s.l]),this.elementProperties=new Map(s.elementProperties)}static finalize(){if(this.hasOwnProperty(z("finalized")))return;if(this.finalized=!0,this._$Ei(),this.hasOwnProperty(z("properties"))){let t=this.properties,n=[...Ss(t),...Ps(t)];for(let r of n)this.createProperty(r,t[r])}let s=this[Symbol.metadata];if(s!==null){let t=litPropertyMetadata.get(s);if(t!==void 0)for(let[n,r]of t)this.elementProperties.set(n,r)}this._$Eh=new Map;for(let[t,n]of this.elementProperties){let r=this._$Eu(t,n);r!==void 0&&this._$Eh.set(r,t)}this.elementStyles=this.finalizeStyles(this.styles)}static finalizeStyles(s){let t=[];if(Array.isArray(s)){let n=new Set(s.flat(1/0).reverse());for(let r of n)t.unshift(ke(r))}else s!==void 0&&t.push(ke(s));return t}static _$Eu(s,t){let n=t.attribute;return n===!1?void 0:typeof n=="string"?n:typeof s=="string"?s.toLowerCase():void 0}constructor(){super(),this._$Ep=void 0,this.isUpdatePending=!1,this.hasUpdated=!1,this._$Em=null,this._$Ev()}_$Ev(){this._$ES=new Promise(s=>this.enableUpdating=s),this._$AL=new Map,this._$E_(),this.requestUpdate(),this.constructor.l?.forEach(s=>s(this))}addController(s){(this._$EO??=new Set).add(s),this.renderRoot!==void 0&&this.isConnected&&s.hostConnected?.()}removeController(s){this._$EO?.delete(s)}_$E_(){let s=new Map,t=this.constructor.elementProperties;for(let n of t.keys())this.hasOwnProperty(n)&&(s.set(n,this[n]),delete this[n]);s.size>0&&(this._$Ep=s)}createRenderRoot(){let s=this.shadowRoot??this.attachShadow(this.constructor.shadowRootOptions);return et(s,this.constructor.elementStyles),s}connectedCallback(){this.renderRoot??=this.createRenderRoot(),this.enableUpdating(!0),this._$EO?.forEach(s=>s.hostConnected?.())}enableUpdating(s){}disconnectedCallback(){this._$EO?.forEach(s=>s.hostDisconnected?.())}attributeChangedCallback(s,t,n){this._$AK(s,n)}_$ET(s,t){let n=this.constructor.elementProperties.get(s),r=this.constructor._$Eu(s,n);if(r!==void 0&&n.reflect===!0){let i=(n.converter?.toAttribute!==void 0?n.converter:Ae).toAttribute(t,n.type);this._$Em=s,i==null?this.removeAttribute(r):this.setAttribute(r,i),this._$Em=null}}_$AK(s,t){let n=this.constructor,r=n._$Eh.get(s);if(r!==void 0&&this._$Em!==r){let i=n.getPropertyOptions(r),a=typeof i.converter=="function"?{fromAttribute:i.converter}:i.converter?.fromAttribute!==void 0?i.converter:Ae;this._$Em=r;let d=a.fromAttribute(t,i.type);this[r]=d??this._$Ej?.get(r)??d,this._$Em=null}}requestUpdate(s,t,n,r=!1,i){if(s!==void 0){let a=this.constructor;if(r===!1&&(i=this[s]),n??=a.getPropertyOptions(s),!((n.hasChanged??nt)(i,t)||n.useDefault&&n.reflect&&i===this._$Ej?.get(s)&&!this.hasAttribute(a._$Eu(s,n))))return;this.C(s,t,n)}this.isUpdatePending===!1&&(this._$ES=this._$EP())}C(s,t,{useDefault:n,reflect:r,wrapped:i},a){n&&!(this._$Ej??=new Map).has(s)&&(this._$Ej.set(s,a??t??this[s]),i!==!0||a!==void 0)||(this._$AL.has(s)||(this.hasUpdated||n||(t=void 0),this._$AL.set(s,t)),r===!0&&this._$Em!==s&&(this._$Eq??=new Set).add(s))}async _$EP(){this.isUpdatePending=!0;try{await this._$ES}catch(t){Promise.reject(t)}let s=this.scheduleUpdate();return s!=null&&await s,!this.isUpdatePending}scheduleUpdate(){return this.performUpdate()}performUpdate(){if(!this.isUpdatePending)return;if(!this.hasUpdated){if(this.renderRoot??=this.createRenderRoot(),this._$Ep){for(let[r,i]of this._$Ep)this[r]=i;this._$Ep=void 0}let n=this.constructor.elementProperties;if(n.size>0)for(let[r,i]of n){let{wrapped:a}=i,d=this[r];a!==!0||this._$AL.has(r)||d===void 0||this.C(r,void 0,i,d)}}let s=!1,t=this._$AL;try{s=this.shouldUpdate(t),s?(this.willUpdate(t),this._$EO?.forEach(n=>n.hostUpdate?.()),this.update(t)):this._$EM()}catch(n){throw s=!1,this._$EM(),n}s&&this._$AE(t)}willUpdate(s){}_$AE(s){this._$EO?.forEach(t=>t.hostUpdated?.()),this.hasUpdated||(this.hasUpdated=!0,this.firstUpdated(s)),this.updated(s)}_$EM(){this._$AL=new Map,this.isUpdatePending=!1}get updateComplete(){return this.getUpdateComplete()}getUpdateComplete(){return this._$ES}shouldUpdate(s){return!0}update(s){this._$Eq&&=this._$Eq.forEach(t=>this._$ET(t,this[t])),this._$EM()}updated(s){}firstUpdated(s){}};S.elementStyles=[],S.shadowRootOptions={mode:"open"},S[z("elementProperties")]=new Map,S[z("finalized")]=new Map,qs?.({ReactiveElement:S}),(re.reactiveElementVersions??=[]).push("2.1.2");var Pe=globalThis,rt=e=>e,ie=Pe.trustedTypes,it=ie?ie.createPolicy("lit-html",{createHTML:e=>e}):void 0,Ee="$lit$",P=`lit$${Math.random().toFixed(9).slice(2)}$`,Re="?"+P,Cs=`<${Re}>`,M=document,K=()=>M.createComment(""),j=e=>e===null||typeof e!="object"&&typeof e!="function",qe=Array.isArray,ct=e=>qe(e)||typeof e?.[Symbol.iterator]=="function",Se=`[ 	
\f\r]`,W=/<(?:(!--|\/[^a-zA-Z])|(\/?[a-zA-Z][^>\s]*)|(\/?$))/g,at=/-->/g,ot=/>/g,N=RegExp(`>|${Se}(?:([^\\s"'>=/]+)(${Se}*=${Se}*(?:[^ 	
\f\r"'\`<>=]|("|')|))|$)`,"g"),lt=/'/g,ut=/"/g,pt=/^(?:script|style|textarea|title)$/i,Ce=e=>(s,...t)=>({_$litType$:e,strings:s,values:t}),o=Ce(1),xn=Ce(2),kn=Ce(3),E=Symbol.for("lit-noChange"),u=Symbol.for("lit-nothing"),dt=new WeakMap,Q=M.createTreeWalker(M,129);function ht(e,s){if(!qe(e)||!e.hasOwnProperty("raw"))throw Error("invalid template strings array");return it!==void 0?it.createHTML(s):s}var ft=(e,s)=>{let t=e.length-1,n=[],r,i=s===2?"<svg>":s===3?"<math>":"",a=W;for(let d=0;d<t;d++){let l=e[d],f,h,p=-1,g=0;for(;g<l.length&&(a.lastIndex=g,h=a.exec(l),h!==null);)g=a.lastIndex,a===W?h[1]==="!--"?a=at:h[1]!==void 0?a=ot:h[2]!==void 0?(pt.test(h[2])&&(r=RegExp("</"+h[2],"g")),a=N):h[3]!==void 0&&(a=N):a===N?h[0]===">"?(a=r??W,p=-1):h[1]===void 0?p=-2:(p=a.lastIndex-h[2].length,f=h[1],a=h[3]===void 0?N:h[3]==='"'?ut:lt):a===ut||a===lt?a=N:a===at||a===ot?a=W:(a=N,r=void 0);let y=a===N&&e[d+1].startsWith("/>")?" ":"";i+=a===W?l+Cs:p>=0?(n.push(f),l.slice(0,p)+Ee+l.slice(p)+P+y):l+P+(p===-2?d:y)}return[ht(e,i+(e[t]||"<?>")+(s===2?"</svg>":s===3?"</math>":"")),n]},Y=class e{constructor({strings:s,_$litType$:t},n){let r;this.parts=[];let i=0,a=0,d=s.length-1,l=this.parts,[f,h]=ft(s,t);if(this.el=e.createElement(f,n),Q.currentNode=this.el.content,t===2||t===3){let p=this.el.content.firstChild;p.replaceWith(...p.childNodes)}for(;(r=Q.nextNode())!==null&&l.length<d;){if(r.nodeType===1){if(r.hasAttributes())for(let p of r.getAttributeNames())if(p.endsWith(Ee)){let g=h[a++],y=r.getAttribute(p).split(P),w=/([.?@])?(.*)/.exec(g);l.push({type:1,index:i,name:w[2],strings:y,ctor:w[1]==="."?oe:w[1]==="?"?le:w[1]==="@"?ue:V}),r.removeAttribute(p)}else p.startsWith(P)&&(l.push({type:6,index:i}),r.removeAttribute(p));if(pt.test(r.tagName)){let p=r.textContent.split(P),g=p.length-1;if(g>0){r.textContent=ie?ie.emptyScript:"";for(let y=0;y<g;y++)r.append(p[y],K()),Q.nextNode(),l.push({type:2,index:++i});r.append(p[g],K())}}}else if(r.nodeType===8)if(r.data===Re)l.push({type:2,index:i});else{let p=-1;for(;(p=r.data.indexOf(P,p+1))!==-1;)l.push({type:7,index:i}),p+=P.length-1}i++}}static createElement(s,t){let n=M.createElement("template");return n.innerHTML=s,n}};function U(e,s,t=e,n){if(s===E)return s;let r=n!==void 0?t._$Co?.[n]:t._$Cl,i=j(s)?void 0:s._$litDirective$;return r?.constructor!==i&&(r?._$AO?.(!1),i===void 0?r=void 0:(r=new i(e),r._$AT(e,t,n)),n!==void 0?(t._$Co??=[])[n]=r:t._$Cl=r),r!==void 0&&(s=U(e,r._$AS(e,s.values),r,n)),s}var ae=class{constructor(s,t){this._$AV=[],this._$AN=void 0,this._$AD=s,this._$AM=t}get parentNode(){return this._$AM.parentNode}get _$AU(){return this._$AM._$AU}u(s){let{el:{content:t},parts:n}=this._$AD,r=(s?.creationScope??M).importNode(t,!0);Q.currentNode=r;let i=Q.nextNode(),a=0,d=0,l=n[0];for(;l!==void 0;){if(a===l.index){let f;l.type===2?f=new B(i,i.nextSibling,this,s):l.type===1?f=new l.ctor(i,l.name,l.strings,this,s):l.type===6&&(f=new de(i,this,s)),this._$AV.push(f),l=n[++d]}a!==l?.index&&(i=Q.nextNode(),a++)}return Q.currentNode=M,r}p(s){let t=0;for(let n of this._$AV)n!==void 0&&(n.strings!==void 0?(n._$AI(s,n,t),t+=n.strings.length-2):n._$AI(s[t])),t++}},B=class e{get _$AU(){return this._$AM?._$AU??this._$Cv}constructor(s,t,n,r){this.type=2,this._$AH=u,this._$AN=void 0,this._$AA=s,this._$AB=t,this._$AM=n,this.options=r,this._$Cv=r?.isConnected??!0}get parentNode(){let s=this._$AA.parentNode,t=this._$AM;return t!==void 0&&s?.nodeType===11&&(s=t.parentNode),s}get startNode(){return this._$AA}get endNode(){return this._$AB}_$AI(s,t=this){s=U(this,s,t),j(s)?s===u||s==null||s===""?(this._$AH!==u&&this._$AR(),this._$AH=u):s!==this._$AH&&s!==E&&this._(s):s._$litType$!==void 0?this.$(s):s.nodeType!==void 0?this.T(s):ct(s)?this.k(s):this._(s)}O(s){return this._$AA.parentNode.insertBefore(s,this._$AB)}T(s){this._$AH!==s&&(this._$AR(),this._$AH=this.O(s))}_(s){this._$AH!==u&&j(this._$AH)?this._$AA.nextSibling.data=s:this.T(M.createTextNode(s)),this._$AH=s}$(s){let{values:t,_$litType$:n}=s,r=typeof n=="number"?this._$AC(s):(n.el===void 0&&(n.el=Y.createElement(ht(n.h,n.h[0]),this.options)),n);if(this._$AH?._$AD===r)this._$AH.p(t);else{let i=new ae(r,this),a=i.u(this.options);i.p(t),this.T(a),this._$AH=i}}_$AC(s){let t=dt.get(s.strings);return t===void 0&&dt.set(s.strings,t=new Y(s)),t}k(s){qe(this._$AH)||(this._$AH=[],this._$AR());let t=this._$AH,n,r=0;for(let i of s)r===t.length?t.push(n=new e(this.O(K()),this.O(K()),this,this.options)):n=t[r],n._$AI(i),r++;r<t.length&&(this._$AR(n&&n._$AB.nextSibling,r),t.length=r)}_$AR(s=this._$AA.nextSibling,t){for(this._$AP?.(!1,!0,t);s!==this._$AB;){let n=rt(s).nextSibling;rt(s).remove(),s=n}}setConnected(s){this._$AM===void 0&&(this._$Cv=s,this._$AP?.(s))}},V=class{get tagName(){return this.element.tagName}get _$AU(){return this._$AM._$AU}constructor(s,t,n,r,i){this.type=1,this._$AH=u,this._$AN=void 0,this.element=s,this.name=t,this._$AM=r,this.options=i,n.length>2||n[0]!==""||n[1]!==""?(this._$AH=Array(n.length-1).fill(new String),this.strings=n):this._$AH=u}_$AI(s,t=this,n,r){let i=this.strings,a=!1;if(i===void 0)s=U(this,s,t,0),a=!j(s)||s!==this._$AH&&s!==E,a&&(this._$AH=s);else{let d=s,l,f;for(s=i[0],l=0;l<i.length-1;l++)f=U(this,d[n+l],t,l),f===E&&(f=this._$AH[l]),a||=!j(f)||f!==this._$AH[l],f===u?s=u:s!==u&&(s+=(f??"")+i[l+1]),this._$AH[l]=f}a&&!r&&this.j(s)}j(s){s===u?this.element.removeAttribute(this.name):this.element.setAttribute(this.name,s??"")}},oe=class extends V{constructor(){super(...arguments),this.type=3}j(s){this.element[this.name]=s===u?void 0:s}},le=class extends V{constructor(){super(...arguments),this.type=4}j(s){this.element.toggleAttribute(this.name,!!s&&s!==u)}},ue=class extends V{constructor(s,t,n,r,i){super(s,t,n,r,i),this.type=5}_$AI(s,t=this){if((s=U(this,s,t,0)??u)===E)return;let n=this._$AH,r=s===u&&n!==u||s.capture!==n.capture||s.once!==n.once||s.passive!==n.passive,i=s!==u&&(n===u||r);r&&this.element.removeEventListener(this.name,this,n),i&&this.element.addEventListener(this.name,this,s),this._$AH=s}handleEvent(s){typeof this._$AH=="function"?this._$AH.call(this.options?.host??this.element,s):this._$AH.handleEvent(s)}},de=class{constructor(s,t,n){this.element=s,this.type=6,this._$AN=void 0,this._$AM=t,this.options=n}get _$AU(){return this._$AM._$AU}_$AI(s){U(this,s)}},mt={M:Ee,P,A:Re,C:1,L:ft,R:ae,D:ct,V:U,I:B,H:V,N:le,U:ue,B:oe,F:de},Fs=Pe.litHtmlPolyfillSupport;Fs?.(Y,B),(Pe.litHtmlVersions??=[]).push("3.3.3");var gt=(e,s,t)=>{let n=t?.renderBefore??s,r=n._$litPart$;if(r===void 0){let i=t?.renderBefore??null;n._$litPart$=r=new B(s.insertBefore(K(),i),i,void 0,t??{})}return r._$AI(e),r};var Fe=globalThis,x=class extends S{constructor(){super(...arguments),this.renderOptions={host:this},this._$Do=void 0}createRenderRoot(){let s=super.createRenderRoot();return this.renderOptions.renderBefore??=s.firstChild,s}update(s){let t=this.render();this.hasUpdated||(this.renderOptions.isConnected=this.isConnected),super.update(s),this._$Do=gt(t,this.renderRoot,this.renderOptions)}connectedCallback(){super.connectedCallback(),this._$Do?.setConnected(!0)}disconnectedCallback(){super.disconnectedCallback(),this._$Do?.setConnected(!1)}render(){return E}};x._$litElement$=!0,x.finalized=!0,Fe.litElementHydrateSupport?.({LitElement:x});var Ls=Fe.litElementPolyfillSupport;Ls?.({LitElement:x});(Fe.litElementVersions??=[]).push("4.2.2");var yt={ATTRIBUTE:1,CHILD:2,PROPERTY:3,BOOLEAN_ATTRIBUTE:4,EVENT:5,ELEMENT:6},ce=e=>(...s)=>({_$litDirective$:e,values:s}),I=class{constructor(s){}get _$AU(){return this._$AM._$AU}_$AT(s,t,n){this._$Ct=s,this._$AM=t,this._$Ci=n}_$AS(s,t){return this.update(s,t)}update(s,t){return this.render(...t)}};var{I:Ts}=mt,$t=e=>e;var wt=()=>document.createComment(""),H=(e,s,t)=>{let n=e._$AA.parentNode,r=s===void 0?e._$AB:s._$AA;if(t===void 0){let i=n.insertBefore(wt(),r),a=n.insertBefore(wt(),r);t=new Ts(i,a,e,e.options)}else{let i=t._$AB.nextSibling,a=t._$AM,d=a!==e;if(d){let l;t._$AQ?.(e),t._$AM=e,t._$AP!==void 0&&(l=e._$AU)!==a._$AU&&t._$AP(l)}if(i!==r||d){let l=t._$AA;for(;l!==i;){let f=$t(l).nextSibling;$t(n).insertBefore(l,r),l=f}}}return t},C=(e,s,t=e)=>(e._$AI(s,t),e),Os={},pe=(e,s=Os)=>e._$AH=s,bt=e=>e._$AH,he=e=>{e._$AR(),e._$AA.remove()};var vt=ce(class extends I{constructor(){super(...arguments),this.key=u}render(e,s){return this.key=e,s}update(e,[s,t]){return s!==this.key&&(pe(e),this.key=s),t}});var _t=(e,s,t)=>{let n=new Map;for(let r=s;r<=t;r++)n.set(e[r],r);return n},F=ce(class extends I{constructor(e){if(super(e),e.type!==yt.CHILD)throw Error("repeat() can only be used in text expressions")}dt(e,s,t){let n;t===void 0?t=s:s!==void 0&&(n=s);let r=[],i=[],a=0;for(let d of e)r[a]=n?n(d,a):a,i[a]=t(d,a),a++;return{values:i,keys:r}}render(e,s,t){return this.dt(e,s,t).values}update(e,[s,t,n]){let r=bt(e),{values:i,keys:a}=this.dt(s,t,n);if(!Array.isArray(r))return this.ut=a,i;let d=this.ut??=[],l=[],f,h,p=0,g=r.length-1,y=0,w=i.length-1;for(;p<=g&&y<=w;)if(r[p]===null)p++;else if(r[g]===null)g--;else if(d[p]===a[y])l[y]=C(r[p],i[y]),p++,y++;else if(d[g]===a[w])l[w]=C(r[g],i[w]),g--,w--;else if(d[p]===a[w])l[w]=C(r[p],i[w]),H(e,l[w+1],r[p]),p++,w--;else if(d[g]===a[y])l[y]=C(r[g],i[y]),H(e,r[p],r[g]),g--,y++;else if(f===void 0&&(f=_t(a,y,w),h=_t(d,p,g)),f.has(d[p]))if(f.has(d[g])){let A=h.get(a[y]),_e=A!==void 0?r[A]:null;if(_e===null){let Ge=H(e,r[p]);C(Ge,i[y]),l[y]=Ge}else l[y]=C(_e,i[y]),H(e,r[p],_e),r[A]=null;y++}else he(r[g]),g--;else he(r[p]),p++;for(;y<=w;){let A=H(e,l[w+1]);C(A,i[y]),l[y++]=A}for(;p<=g;){let A=r[p++];A!==null&&he(A)}return this.ut=a,pe(e,l),E}});import{api as b,gateway as fe,installed as me,navigate as Le,place as G,readLater as xt,subscribe as Z}from"/m/ui/client.js";var Ds=new Set(["done","failed","removed"]),Ns=new Set(["launching","running"]);function _(e){return typeof e=="object"&&e!==null&&!Array.isArray(e)}function c(e){return typeof e=="string"?e:null}function L(e){return Array.isArray(e)?e.filter(s=>typeof s=="string"):[]}function v(e){return typeof e=="number"&&Number.isInteger(e)?e:null}function Qs(e){return typeof e=="number"&&Number.isFinite(e)?e:null}function Te(e){return!_(e)||typeof e.code!="string"||typeof e.problem!="string"?null:{code:e.code,row:c(e.row),problem:e.problem,hint:c(e.hint)??""}}function Ms(e){return _(e)?{has_room:e.has_room===!0,wrap:e.wrap===!0,reason:c(e.reason)??"",why:c(e.why)??"",window:c(e.window),used_percent:Qs(e.used_percent),room_at:c(e.room_at),room_expected:c(e.room_expected),at:c(e.at)}:null}function Us(e){return!_(e)||typeof e.name!="string"||typeof e.harness!="string"?null:{name:e.name,harness:e.harness,in_rotation:e.in_rotation!==!1,preset:c(e.preset),max_running:v(e.max_running)??1,running:v(e.running)??0,wall_clock_s:v(e.wall_clock_s)??14400,target:c(e.target)??"headless",accepts:Array.isArray(e.accepts)?L(e.accepts):null,has_rule:e.has_rule===!0,pulled:e.pulled===!0,answer:Ms(e.answer),refused:L(e.refused),warnings:L(e.warnings),wrap_marks_note:c(e.wrap_marks_note)}}function Vs(e,s){return e==="running"||e==="waiting"||e==="ended"?e:Ns.has(s)?"running":Ds.has(s)?"ended":"waiting"}function Bs(e,s){return!_(e)||typeof e.job_id!="string"||typeof e.state!="string"||typeof e.harness!="string"?null:{seq:v(e.seq)??s+1,job_id:e.job_id,group:Vs(e.group,e.state),state:e.state,reason:c(e.reason),work:c(e.work)??"build",harness:e.harness,harnesses:Array.isArray(e.harnesses)?L(e.harnesses):null,summary:c(e.summary),cwd:c(e.cwd)??"",entry:c(e.entry),position:v(e.position),moved_first:e.moved_first===!0,model:c(e.model),run_harness:c(e.run_harness),since:c(e.since),ends_by:c(e.ends_by),bound_s:v(e.bound_s),bound_from:c(e.bound_from),request_id:c(e.request_id),session_id:c(e.session_id),ended_by_hand:e.ended_by_hand===!0,created_at:c(e.created_at)??"",updated_at:c(e.updated_at)??"",ended_at:c(e.ended_at)}}function kt(e){if(!_(e))return null;let{state:s,detail:t}=e;if(t!=null&&typeof t!="string"||s!=="up"&&s!=="error")return null;if(s==="error")return{state:"error",detail:t??null,entries:[],presets_error:null,walked:0,jobs:[]};if(!Array.isArray(e.jobs))return null;let n=Array.isArray(e.entries)?e.entries.map(Us).filter(i=>i!==null):[],r=e.jobs.map(Bs).filter(i=>i!==null);return{state:"up",detail:null,entries:n,presets_error:c(e.presets_error),walked:v(e.walked)??0,jobs:r}}function Is(e){return _(e)?{n:v(e.n),request_id:c(e.request_id),session_id:c(e.session_id),entry:c(e.entry),harness:c(e.harness),model:c(e.model),target:c(e.target),bound_s:v(e.bound_s),bound_from:c(e.bound_from),ends_by:c(e.ends_by),bound_words:c(e.bound_words),outcome:c(e.outcome),end_reason:c(e.end_reason),exit_status:c(e.exit_status),ended_by_hand:e.ended_by_hand===!0,run_log:c(e.run_log),handoff_path:c(e.handoff_path),handoff_first_line:c(e.handoff_first_line),handoff_note:c(e.handoff_note)}:null}function Hs(e){return!_(e)||typeof e.kind!="string"||typeof e.at!="string"?null:{id:v(e.id)??0,at:e.at,kind:e.kind,line:c(e.line)??"",detail:c(e.detail)??"{}"}}function At(e){if(!_(e))return null;let{state:s,detail:t}=e;if(t!=null&&typeof t!="string"||s!=="up"&&s!=="error")return null;if(s==="error")return{state:"error",detail:t??null,item:null,refused:null};let n=Te(e.refused),r=e.item;if(!_(r)||typeof r.job_id!="string"||typeof r.state!="string")return{state:"up",detail:null,item:null,refused:n};let i=Array.isArray(r.settings)?r.settings.filter(l=>_(l)&&typeof l.name=="string"&&typeof l.value=="string").map(l=>({name:l.name,value:l.value})):[],a=Array.isArray(r.runs)?r.runs.map(Is).filter(l=>l!==null):[],d=Array.isArray(r.events)?r.events.map(Hs).filter(l=>l!==null):[];return{state:"up",detail:null,refused:n,item:{seq:v(r.seq)??0,job_id:r.job_id,state:r.state,reason:c(r.reason),work:c(r.work)??"build",harness:c(r.harness)??"any",harnesses:Array.isArray(r.harnesses)?L(r.harnesses):null,chain:c(r.chain)??r.job_id,notify:c(r.notify),cwd:c(r.cwd)??"",actor:c(r.actor)??"",entry:c(r.entry),created_at:c(r.created_at)??"",updated_at:c(r.updated_at)??"",ended_at:c(r.ended_at),position:v(r.position),walked:v(r.walked)??0,moved_first:r.moved_first===!0,first_rank:v(r.first_rank),wall_clock_note:c(r.wall_clock_note)??"",argv:Array.isArray(r.argv)?L(r.argv):null,settings:i,brief:c(r.brief),runs:a,events:d}}}function St(e){let s=[],t=[],n=[];for(let r of e)r.group==="running"?s.push(r):r.group==="ended"?n.push(r):t.push(r);return{running:s,waiting:t,ended:n}}function Oe(e){return e>=3600&&e%3600===0?`${e/3600}h (${e} s)`:e>=60&&e%60===0?`${e/60}m (${e} s)`:`${e} s`}function Pt(e){let s=X(e.ends_by),t=e.bound_s!==null?`${Oe(e.bound_s)}${e.bound_from?` from ${e.bound_from}`:""}`:null;return s&&t?`ends by ${s} (${t})`:s?`ends by ${s}`:t?`wall clock ${t}`:""}function Et(e){let s=e.answer;if(s===null)return"unread";let t=s.has_room?s.why&&s.why!=="room"?`room · ${s.why}`:"room":`no room: ${s.why||s.reason}`,n=s.room_expected??s.room_at;return n&&(t+=`, room expected ${n}`,e.pulled||(t+=" (early clear shows after a run by hand)")),t}function ge(e){return e.harness==="command"?`command${e.summary?` · ${e.summary}`:""}`:e.harnesses&&e.harnesses.length>0?e.harnesses.join(", "):e.harness||"any"}function Rt(e,s){return e.position===null?"no position":s>0?`position ${e.position} of ${s}`:`position ${e.position}`}function X(e){if(!e)return"";let s=e.trim(),t=/^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})/.exec(s);return t?`${t[1]} ${t[2]}Z`:s}function De(e,s){return s&&e.session_id&&e.harness&&e.harness!=="command"?{module:"sessions",route:[e.harness,e.session_id].map(encodeURIComponent).join("/"),label:"Open session"}:e.request_id?{module:"ui",route:`#launch-${encodeURIComponent(e.request_id)}`,label:"Open launch"}:null}function Ne(e){return e.route.startsWith("#")?`/m/${e.module}/${e.route}`:`/m/${e.module}/${e.route}`}function qt(e){return _(e)?{refused:Te(e.refused),lines:L(e.lines)}:null}function Ct(e){return!_(e)||typeof e.outcome!="string"?null:{refused:Te(e.refused),outcome:e.outcome,enabled:typeof e.enabled=="boolean"?e.enabled:null,lines:L(e.lines)}}var Js=3,zs=1e3;function ye(e){return typeof e=="object"&&e!==null&&!Array.isArray(e)}function Ft(e){if(!ye(e))return null;let{state:s,detail:t}=e;return t!=null&&typeof t!="string"||s!=="up"&&s!=="error"?null:{state:s,detail:s==="error"?t??null:null,fields:e}}function Ws(e){return ye(e)&&typeof e.code=="string"&&typeof e.problem=="string"}function Ks(e){return ye(e)&&typeof e.session_id=="string"&&typeof e.request_id=="string"&&typeof e.red=="boolean"}function js(e){return ye(e)&&typeof e.request_id=="string"&&typeof e.harness=="string"&&typeof e.state=="string"}function Lt(e){let s=Ft(e);if(s===null)return null;let{sessions:t,refused:n}=s.fields;return s.state==="error"?{state:"error",detail:s.detail,sessions:[],refused:null}:Array.isArray(t)?{state:"up",detail:null,sessions:t.filter(Ks),refused:Ws(n)?n:null}:null}function Qe(e){let s=Ft(e);if(s===null)return null;if(s.state==="error")return{state:"error",detail:s.detail,launches:[]};let{launches:t}=s.fields;return Array.isArray(t)?{state:"up",detail:null,launches:t.filter(js)}:null}function Tt(e){return kt(e)}function Ys(e){return e===0?"no answer from the shell":e===200?"the launcher's page server sent an answer that can't be read":`the launcher's page server answered ${e}`}var Gs=e=>new Promise(s=>setTimeout(s,e)),k=class{constructor(s,t,n,{topic:r,wait:i=Gs}={}){this.value=null;this.failure=null;this.gone=!1;this.loading=!0;this.#i=null;this.#d=!1;this.#a=!1;this.#e=s,this.#o=t,this.#t=r??t,this.#s=n,this.#n=i}#e;#o;#t;#s;#n;#i;#d;#a;close(){this.#a=!0}refresh(){return this.#i?(this.#d=!0,this.#i):(this.#i=(async()=>{try{do this.#d=!1,await this.#c();while(this.#d&&!this.#a)}finally{this.#i=null}})(),this.#i)}topic(s){if(this.#a)return;let t=this.#t(s);if(t===null||this.value===null||this.failure!==null||this.gone){this.refresh();return}this.value=t,this.#s()}async#c(){let s=await this.#e();for(let n=0;s.status===503&&n<Js&&!this.#a;n+=1){if(await this.#n(zs),this.#a)return;s=await this.#e()}if(this.#a)return;this.loading=!1;let t=s.status===200?this.#o(s.data):null;t!==null?(this.value=t,this.failure=null,this.gone=!1):s.status===404?(this.gone=!0,this.failure=null):this.failure={status:s.status,why:Ys(s.status)},this.#s()}};var Zs={};function Ot(e){typeof e!="object"||e===null||Array.isArray(e)||(Zs=Object.fromEntries(Object.entries(e).filter(s=>typeof s[1]=="string")))}function ee(e){if(e===null)return"";let s=/^(\d{4}-\d\d-\d\d)T(\d\d:\d\d)/.exec(e);return s?`${s[1]} ${s[2]} UTC`:e}function Dt(e){return[e.harness,Me(e),e.identity].filter(s=>s).join(" · ")}function Me(e){return e.target==="slot"&&e.slot?`slot ${e.slot}`:e.target}function $(e){return typeof e=="object"&&e!==null&&!Array.isArray(e)}function m(e){return typeof e=="string"?e:null}function R(e){return Array.isArray(e)?e.filter(s=>typeof s=="string"):[]}function $e(e){if(!$(e))return null;let{state:s,detail:t}=e;return s!=="up"&&s!=="error"||t!=null&&typeof t!="string"?null:{state:s,detail:s==="error"?t??null:null,fields:e}}function we(e){return $(e)&&typeof e.code=="string"&&typeof e.problem=="string"}function be(e){return{code:e.code,row:m(e.row),problem:e.problem,hint:m(e.hint)??""}}function T(e){return Array.isArray(e)?e.filter(s=>$(s)&&typeof s.name=="string"&&typeof s.type=="string"):[]}function Xs(e){return $(e)?{definition:T(e.definition_fields),report:T(e.report_fields)}:null}function en(e){if(!$(e))return null;let s=$(e.rows_by_start)?e.rows_by_start:{};return{definition:T(e.definition_fields),attachment:T(e.attachment_fields),report:T(e.report_fields),rowsByStart:{fork:T(s.fork),fresh:T(s.fresh)}}}function Ut(e){let s=$e(e);if(s===null)return null;if(Ot(s.fields.harness_names),s.state==="error")return{state:"error",detail:s.detail,harnesses:[]};let{harnesses:t}=s.fields;if(!Array.isArray(t))return null;let n=[];for(let r of t)!$(r)||typeof r.name!="string"||!Array.isArray(r.fields)||n.push({name:r.name,personOnly:r.person_only===!0,fields:T(r.fields),child:en(r.child)});return{state:"up",detail:null,harnesses:n,childKeys:Xs(s.fields.child_keys)}}var q="harness";function Vt(e,s){let t=e?.harnesses.find(i=>i.name===s);if(t===void 0)return[];let n=new Set,r=[];for(let i of t.fields)n.has(i.name)||(n.add(i.name),r.push(i.name===q?{...i,default:s}:i));return r}function te(e){return(Array.isArray(e)?e:[]).filter(s=>$(s)&&typeof s.name=="string").map(s=>({name:s.name,value:m(s.value),items:Array.isArray(s.items)?R(s.items):null}))}function Nt(e){return(Array.isArray(e)?e:[]).filter(s=>$(s)&&typeof s.name=="string").map(s=>({name:s.name,values:te(s.values)}))}function tn(e){return(Array.isArray(e)?e:[]).filter(s=>$(s)&&typeof s.name=="string"&&typeof s.origin=="string").map(s=>({name:s.name,origin:s.origin,user:s.user===!0,shadows:m(s.shadows),from:m(s.from),attachments:typeof s.attachments=="number"?s.attachments:0,values:te(s.values),copy:te(s.copy),edit:te(s.edit)}))}function Bt(e){let s=$e(e);if(s===null)return null;if(s.state==="error")return{state:"error",detail:s.detail,presets:[],problems:[],children:[],defaultChildren:[]};let{presets:t,problems:n}=s.fields;if(!Array.isArray(t))return null;let r=[];for(let a of t)!$(a)||typeof a.kind!="string"||typeof a.name!="string"||r.push({kind:a.kind,name:a.name,harness:m(a.harness),values:te(a.values),children:Nt(a.children)});let i=(Array.isArray(n)?n:[]).filter(a=>$(a)&&typeof a.problem=="string").map(a=>({where:m(a.where)??"",key:m(a.key),problem:a.problem,hint:m(a.hint)??"",code:m(a.code)??"",level:m(a.level)??"error",...m(a.child)!==null?{child:m(a.child)}:{}}));return{state:"up",detail:null,presets:r,problems:i,children:tn(s.fields.children),defaultChildren:Nt(s.fields.default_children)}}function Ie(e,s){return(e?.presets??[]).filter(t=>t.kind===s)}function It(e){return e.values.map(s=>s.items!==null?`${s.name} ${s.items.join(", ")||"(none)"}`:s.value===null?`${s.name} (set, not shown here)`:`${s.name} ${s.value}`)}function Ht(e,s,t){let n=new Set([s?`seat.${s}`:"",t?`project.${t}`:""]);return(e?.problems??[]).filter(r=>r.where==="file"||n.has(r.where))}var He={kind:"",name:""};function ve(e){return e.kind&&e.name?`${e.kind}:${e.name}`:""}function Jt(e){let s=e.indexOf(":"),t=e.slice(0,s),n=e.slice(s+1);return s>0&&n&&(t==="seat"||t==="project")?{kind:t,name:n}:He}function zt(e,s){return(e?.presets??[]).find(t=>t.kind===s.kind&&t.name===s.name)??null}function Wt(e){return`${e.kind==="seat"?"the seat":"the project preset"} ${e.name}`}function sn(e){return Array.isArray(e)?e.filter(s=>$(s)&&typeof s.target=="string").map(s=>({target:s.target,mode:typeof s.mode=="string"?s.mode:null})):[]}function Kt(e){let s=$e(e);if(s===null)return null;if(s.state==="error")return{state:"error",detail:s.detail,harness:"",rows:[],refused:null,modes:[]};let{harness:t,rows:n,refused:r,modes:i}=s.fields;if(typeof t!="string"||!Array.isArray(n))return null;let a=n.filter(d=>$(d)&&typeof d.name=="string").map(d=>({name:d.name,value:m(d.value),items:Array.isArray(d.items)?R(d.items):null,source:m(d.source)??"shipped",withheld:d.withheld===!0}));return{state:"up",detail:null,harness:t,rows:a,refused:we(r)?be(r):null,modes:sn(i)}}function jt(e,s="",t=""){let n=new URLSearchParams;e.kind==="seat"&&e.name&&n.set("seat",e.name),e.kind==="project"&&e.name&&n.set("project_preset",e.name),s&&n.set(q,s),t&&n.set("identity",t);let r=n.toString();return r?`api/form?${r}`:"api/form"}function Be(e,s){return e==="preset"&&s.kind?`set by ${Wt(s)}`:e==="defaults"?"set in your [defaults]":null}function nn(e){return e==="instructions"?"standing instructions":"brief"}function rn(e,s){return`${Be(e.source,s)??"set"}; its text is not shown here`}function Yt(e,s){let t=nn(e.name);return e.source==="defaults"?`Keep the ${t} your [defaults] set`:`Keep the ${t} ${s.kind?Wt(s):"the preset"} sets`}function Je(e){return e?.type!=="enum"||e.name===q||e.repeatable===!0||e.optional_value===!0?null:typeof e.default=="string"&&e.default!==""?`leave out (launches ${e.default})`:null}function an(e){return e.needs_absent===!0}function ze(e){return e.type==="list"||e.repeatable===!0}function Ue(e,s){return s===null||an(e)?e.note:e.note?`${s}; ${e.note}`:s}function Gt(e,s,t){let n=new Map((s?.rows??[]).map(r=>[r.name,r]));return e.map(r=>{let i={...r};if(r.type==="enum"&&r.name!==q&&Array.isArray(r.values)){let d=Je(r);i.values=d!==null?[...r.values,d]:r.values.includes("")?[...r.values]:["",...r.values]}r.name===q&&s!==null&&(i.value=s.harness);let a=n.get(r.name);return a===void 0?i:r.name===q?(a.value===s?.harness&&(i.note=Ue(r,Be(a.source,t))),i):a.withheld?(i.value="",i.note=Ue(r,rn(a,t)),i):(ze(r)?i.value_items=a.items??[]:r.optional_value===!0?i.value=a.value===null?null:a.value==="true"?!0:a.value:i.value=a.value??"",i.note=Ue(r,Be(a.source,t)),i)})}function Zt(e,s,t,n){let r=new Map(e.map(a=>[a.name,a])),i={values:{},leave_out:[]};for(let[a,d]of Object.entries(s)){let l=r.get(a);if(Array.isArray(d))d.length?i.values[a]=[...d]:i.leave_out.push(a);else if(l?.optional_value===!0)d===null?i.leave_out.push(a):i.values[a]=d===""?"true":d;else if(l?.type==="bool"&&d==="false"&&l.default==="true")i.values[a]=d;else if(d===null||l?.type==="bool"&&d==="false"||d===Je(l)){if(a===q||d===null&&t.has(a)&&n.has(a))continue;i.leave_out.push(a)}else i.values[a]=d}return i}function Xt(e,s,t){let n={values:s.values,leave_out:s.leave_out};return e.kind==="seat"&&e.name&&(n.seat=e.name),e.kind==="project"&&e.name&&(n.project_preset=e.name),t&&(n.off_posture=!0),n}var on=[["cwd","project","scratch","inbox"],["brief","brief_file"],["instructions","instructions_file"]];function Qt(e){if(e.optional_value===!0)return e.value===!0?"":typeof e.value=="string"?e.value:null;if(ze(e)){let t=Array.isArray(e.value_items)?e.value_items:Array.isArray(e.value)?e.value:[];return R(t)}let s=typeof e.value=="string"?e.value:e.value==null&&typeof e.default=="string"?e.default:"";return e.type==="bool"?s==="true"?"true":"false":s===""?null:s}function Ve(e,s){return s==null?!1:Array.isArray(s)?s.length>0:e.optional_value===!0?!0:e.type==="bool"?s==="true":s!==""&&s!==Je(e)}function Mt(e,s){return JSON.stringify(e??null)===JSON.stringify(s??null)}function ln(e){return ze(e)?{...e,value:null,value_items:[]}:e.optional_value===!0?{...e,value:null}:{...e,value:e.type==="bool"?"false":""}}function es(e,s,t,n){let r=new Map(e.map(d=>[d.name,d])),i=new Map,a=new Set(n);for(let d of on){let l=d.filter(h=>r.has(h)&&h in s),f=l.filter(h=>{let p=r.get(h);return Ve(p,s[h])&&!Mt(s[h],Qt(p))});if(f.length!==0)for(let h of l){if(f.includes(h))continue;let p=r.get(h),g=Qt(p);Mt(s[h],g)&&Ve(p,g)&&i.set(h,ln(p)),t.has(h)&&!Ve(p,s[h])&&a.delete(h)}}return i.size===0?{fields:e,keep:a}:{fields:e.map(d=>i.get(d.name)??d),keep:a}}function un(e){return(Array.isArray(e)?e:[]).filter(s=>$(s)&&typeof s.name=="string").map(s=>({name:s.name,preset:m(s.preset)??"",origin:m(s.origin)??"",start:m(s.start)??"",route:m(s.route)??"",target:R(s.target),lifetime:m(s.lifetime)??"",report_to:m(s.report_to)??"",overrides:(Array.isArray(s.overrides)?s.overrides:[]).filter(t=>$(t)&&typeof t.name=="string"&&typeof t.value=="string").map(t=>({name:t.name,value:t.value}))}))}function ts(e){if(!$(e)||!Array.isArray(e.refused)||!Array.isArray(e.argv))return null;let s=(Array.isArray(e.stamps)?e.stamps:[]).filter(t=>$(t)&&typeof t.name=="string"&&typeof t.value=="string").map(t=>({name:t.name,value:t.value}));return{refused:e.refused.filter(we).map(be),harness:m(e.harness),mode:m(e.mode),target:m(e.target),identity:m(e.identity),scope:m(e.scope),identity_filled:e.identity_filled===!0,argv:R(e.argv),stamps:s,first_turn:m(e.first_turn),not_applied:R(e.not_applied),warnings:R(e.warnings),left_out:R(e.left_out),removes:R(e.removes),children:un(e.children),command:m(e.command),request_id:m(e.request_id),ticket:m(e.ticket),expires_at:m(e.expires_at)}}function ss(e,s){if(!s.identity_filled||s.identity===null)return e;let t=[...e.filled??[]];return t.includes("identity")||t.push("identity"),{...e,values:{...e.values,identity:s.identity},leave_out:e.leave_out.filter(n=>n!=="identity"),filled:t}}function dn(e){return e!==""&&/^[A-Za-z0-9_@%+=:,./-]+$/.test(e)?e:`'${e.replace(/'/g,`'"'"'`)}'`}function ns(e){return e.map(dn).join(" ")}function O(e){let s=e.row?` (${e.row})`:"";return`${e.problem}${s}${e.hint?`. ${e.hint}`:""}`}function cn(e){let s=$(e)?m(e.status):null;if(s===null)return null;let t=s.replace(/^\/+/,""),n=/^api\/launches\?request=([^&]+)$/.exec(t);if(n===null)return null;let r;try{r=decodeURIComponent(n[1])}catch{return null}return r?{path:t,request:r}:null}function rs(e){return e.status===0?"no answer from the shell":($(e.data)?m(e.data.refused)??m(e.data.error)??m(e.data.conflict):null)??`the launcher's page server answered ${e.status}`}function We(e){let s=e.data;if(e.status===202){let t=cn(s);return t?{kind:"started",status:t}:{kind:"failed",text:"the launcher's page server started a job but sent no status path to follow"}}if(e.status===409)return{kind:"used",text:($(s)?m(s.conflict):null)??"this was sent already"};if(e.status===200&&$(s)){let t=m(s.command);if(we(s.refused))return{kind:"refused",refusal:be(s.refused),command:t};if(s.refused===null&&t)return{kind:"command",command:t}}return{kind:"failed",text:rs(e)}}function is(e){if(e.status!==200||!$(e.data))return{kind:"failed",text:rs(e)};let s=e.data;if(s.state==="error")return{kind:"failed",text:m(s.detail)??"the launcher's page server hit an error"};if(Array.isArray(s.launches)){let t=s.launches.find(n=>$(n)&&typeof n.request_id=="string");if(t!==void 0)return{kind:"row",row:t,why:m(s.why),slotMade:s.slot_made===!0}}return we(s.refused)?{kind:"refused",refusal:be(s.refused)}:{kind:"waiting"}}var as=2e3,os=660*1e3;function ls(e){return e.kind!=="row"||e.slotMade!==!0||!e.row.slot?null:`made slot ${e.row.slot}: no slot was free`}function us(e,s){if(e===null||s===null||e.state!=="up"||s.state!=="up")return!1;let t=new Set(s.launches.map(n=>n.request_id));return e.launches.some(n=>!t.has(n.request_id))}function ds(e,s,t=new Set,n=[]){let r=new Set(s?.value?.state==="up"?s.value.sessions.map(l=>l.request_id):[]),i=e.value?.state==="up"?e.value.launches:[],a=new Set(i.map(l=>l.request_id)),d=[...i,...n.filter(l=>!a.has(l.request_id))].map(l=>({request:l.request_id,label:Dt(l),state:l.stale?`${l.state} (stale)`:l.state,started:l.state!=="spawning"&&l.state!=="failed",when:ee(l.created_at),at:l.created_at,cwd:l.cwd,preset:l.preset_kind&&l.preset_name?`${l.preset_kind} ${l.preset_name}`:null,reason:l.reason,session:l.session_id,live:r.has(l.request_id),mine:t.has(l.request_id),name:l.name,harness:l.harness,model:l.model,effort:l.effort,where:Me(l),identity:l.identity}));return e.gone?{state:"gone",rows:[],detail:null}:e.failure!==null?{state:"failed",rows:d,detail:e.failure.why}:e.loading||e.value===null?{state:"loading",rows:[],detail:null}:e.value.state==="error"?{state:"error",rows:[],detail:e.value.detail??"the launcher's page server hit an error"}:{state:d.length?"up":"empty",rows:d,detail:null}}function pn(e){return $(e)&&typeof e.request_id=="string"&&typeof e.harness=="string"&&typeof e.target=="string"&&typeof e.resumable=="boolean"}function Ke(e){let s=$e(e);if(s===null)return null;if(s.state==="error")return{state:"error",detail:s.detail,sessions:[]};let{sessions:t}=s.fields;return Array.isArray(t)?{state:"up",detail:null,sessions:t.filter(pn)}:null}function cs(e,s,t){let n={session:e};return s.trim()&&(n.brief=s),t.trim()&&(n.brief_file=t.trim()),n}function hn(e){let s=e.target==="slot"&&e.slot?`slot ${e.slot}`:e.target,t=e.resumable?e.unread:[e.why,e.hint].filter(n=>n).join(". ")||null;return{request:e.request_id,session:e.session_id,label:[e.harness,s,e.identity].filter(n=>n).join(" · "),when:ee(e.created_at),cwd:e.cwd,live:e.live===null?"unknown":e.live?"live":"ended",resume:!e.resumable||!e.session_id?"none":e.target==="slot"?"slot":"terminal",why:t}}function ps(e,s=[]){let t=e.value?.state==="up"?e.value.sessions:[],n=new Set(t.map(i=>i.request_id)),r=[...t,...s.filter(i=>!n.has(i.request_id))].map(hn);return e.gone?{state:"gone",rows:[],detail:null}:e.failure!==null?{state:"failed",rows:r,detail:e.failure.why}:e.loading||e.value===null?{state:"loading",rows:[],detail:null}:e.value.state==="error"?{state:"error",rows:[],detail:e.value.detail??"the launcher's page server hit an error"}:{state:r.length?"up":"empty",rows:r,detail:null}}function hs(e){let s=e[e.length-1];return s?`api/sessions?before=${encodeURIComponent(s.created_at)}`:null}function fs(e){return e.identity===null||e.identity===""?null:e.scope!==null&&e.scope!==""?`${e.identity}@${e.scope}`:e.identity}var ms="Children";function gs(e){let s=e.preset===e.name?e.origin:`${e.preset}, ${e.origin}`,t=[`start ${e.start}`,`route ${e.route}`,`target ${e.target.join(", ")||"none"}`,`lifetime ${e.lifetime}`,`report to ${e.report_to}`].join(" · ");return{name:e.name,from:s,runs:t,rows:e.overrides.map(n=>`${n.name} = ${n.value}`)}}var ys=D`
  .preview { display: grid; gap: var(--moxi-gap); min-width: 0; padding-top: var(--moxi-gap); border-top: 1px solid var(--moxi-border); }
  .preview h3 { margin: 0; font-size: 1em; }
  .preview p { margin: 0; overflow-wrap: anywhere; }
  .preview ul { display: grid; gap: 4px; margin: 0; padding: 0; list-style: none; min-width: 0; }
  .preview code, .copy code { font-family: var(--moxi-font-mono); font-size: var(--moxi-font-size-sm); overflow-wrap: anywhere; }
  .preview .block, .copy .block { display: block; padding: 6px 8px; border-radius: var(--moxi-radius); background: var(--moxi-bg-sunken);
                                  white-space: pre-wrap; word-break: break-all; }
  .preview .dim { color: var(--moxi-text-dim); font-size: var(--moxi-font-size-sm); }
  .preview .warn, .copy .warn { color: var(--moxi-warn); }
  .preview .problem { color: var(--moxi-error); }
  .copy .ok { color: var(--moxi-accent); }
  .preview .refused li { padding: 4px 8px; border-left: 3px solid var(--moxi-error); background: var(--moxi-error-soft);
                         color: var(--moxi-error); overflow-wrap: anywhere; }
  .copy { display: grid; gap: 4px; min-width: 0; }
  .copy .row { display: flex; flex-wrap: wrap; align-items: center; gap: var(--moxi-gap); }
  .preview .stamps li, .preview .warnings li { overflow-wrap: anywhere; }
  .preview .children li { display: grid; gap: 2px; padding: 4px 8px; border-left: 3px solid var(--moxi-border-strong); }
  .preview .children .head { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 10px; }
  .preview details > summary { cursor: pointer; color: var(--moxi-text-dim); }
  .preview button, .copy button { padding: 2px 10px; border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius);
                                  background: var(--moxi-bg-raised); color: var(--moxi-text); font: inherit; cursor: pointer; }
  .preview button:hover:not(:disabled), .copy button:hover:not(:disabled) { background: var(--moxi-bg-hover); }
  .preview button:disabled { cursor: not-allowed; opacity: 0.6; }
  .preview button.launch { justify-self: start; padding: 4px 16px; background: var(--moxi-accent); border-color: var(--moxi-accent);
                           color: var(--moxi-bg); }
`;function $s(e,s,t,n){let r=t===s?o`<span class="ok">Copied.</span>`:t===`!${s}`?o`<span class="warn">Select the command and copy it.</span>`:u;return o`<div class="copy"><code class="block" data-copy=${s}>${e}</code>
    <div class="row"><button data-action="copy" @click=${n}>Copy</button>${r}</div></div>`}function fn(e,s){return e.length===0&&(s.childFoot===void 0||s.childFoot===u)?u:o`<div class="children" data-part="children"><p class="dim">${ms}:</p>
    <ul>${e.map(t=>{let n=gs(t);return o`<li data-child=${n.name}><span class="head"><b>${n.name}</b><span class="dim">${n.from}</span>${s.childAct?.(t)??u}</span><span class="dim" data-line="runs">${n.runs}</span>${n.rows.length>0?o`<code>${n.rows.join(" · ")}</code>`:u}</li>`})}</ul>${s.childFoot??u}</div>`}function mn(e){return e===null?"":`, in ${e==="slot"?"a slot":e==="headless"?"the background (headless)":"a terminal"}`}function ws(e,s){let t=fs(e);return o`<div class="preview" data-part="preview" data-target=${e.target??u}>
    <h3>Preview</h3>
    ${e.refused.length?o`<p class="problem">This launch is refused:</p>
      <ul class="refused">${e.refused.map(n=>o`<li data-code=${n.code}>${O(n)}</li>`)}</ul>`:u}
    ${e.harness?o`<p>${e.harness}${e.mode?` (${e.mode})`:""}${mn(e.target)}</p>`:u}
    ${t!==null?o`<p data-field="identity"><span class="dim">Comms identity:</span> <code>${t}</code></p>`:u}
    ${e.argv.length?o`<p class="dim">It runs:</p><code class="block" data-field="argv">${ns(e.argv)}</code>`:u}
    ${e.stamps.length?o`<p class="dim">With these in its environment:</p>
      <ul class="stamps">${e.stamps.map(n=>o`<li><code>${n.name}=${n.value}</code></li>`)}</ul>`:u}
    ${e.removes.length?o`<p class="dim" data-line="removes">Taken out of its environment: ${e.removes.join(", ")}</p>`:u}
    ${e.first_turn?o`<details><summary>Its first turn</summary><code class="block">${e.first_turn}</code></details>`:u}
    ${e.not_applied.length?o`<p class="dim">Not applied: ${e.not_applied.join(", ")}</p>`:u}
    ${e.left_out.length?o`<p class="dim" data-line="left-out">Left out: ${e.left_out.join(", ")}</p>`:u}
    ${fn(e.children??[],s)}
    ${e.warnings.length?o`<ul class="warnings">${e.warnings.map(n=>o`<li class="warn">${n}</li>`)}</ul>`:u}
    ${e.command?o`<div class="copy" data-field="command">
      <p>A launch in a terminal runs in a terminal of your own, not from this page. Copy the command and run it there:</p>
      ${s.copy(e.command)}
    </div>`:u}
    ${s.stale!==null?o`<p class="warn" data-line="stale">${s.stale}</p>`:e.ticket?o`<button class="launch" data-action="launch" ?disabled=${s.launching} @click=${s.onLaunch}>Launch</button>
        ${e.expires_at?o`<p class="dim">This preview can be launched until ${ee(e.expires_at)}.</p>`:u}`:u}
  </div>`}var bs="moxi-launcher-queue";function vs(){return location.pathname.replace(/\/+$/,"")==="/m/ui/modules"}var je=class extends x{constructor(){super(...arguments);this.open=!1;this.hasLimits=!1;this.openSeq=null;this.detail=null;this.tickBusy=!1;this.tickNote=null;this.tickError=!1;this.busySeq=null;this.actErrors=new Map;this.#e=null;this.#o=null;this.#t=!1;this.#s=0;this.#n=0;this.#i=()=>{document.visibilityState==="visible"&&this.#e?.refresh()}}static{this.styles=D`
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
  `}static{this.properties={open:{type:Boolean,reflect:!0},hasLimits:{state:!0},openSeq:{state:!0},detail:{state:!0},tickBusy:{state:!0},tickNote:{state:!0},tickError:{state:!0},busySeq:{state:!0},actErrors:{state:!0}}}#e;#o;#t;#s;#n;#i;connectedCallback(){if(super.connectedCallback(),fe())return;let t=new k(()=>b("launcher","api/queue"),Tt,()=>{this.requestUpdate(),this.#a()});this.#e=t,t.refresh().then(()=>{this.#e===t&&(this.#o=Z("launcher","queue",n=>t.topic(n)))}),document.addEventListener("visibilitychange",this.#i)}disconnectedCallback(){super.disconnectedCallback(),this.#e?.close(),this.#e=null,this.#o?.(),this.#o=null,this.#s+=1,this.#t=!1,this.hasLimits=!1;let t=this.renderRoot.querySelector(".limits-host");t&&t.replaceChildren(),document.removeEventListener("visibilitychange",this.#i)}updated(t){if(super.updated(t),!fe()){if(this.open&&!vs()&&!this.#t)this.#d();else if((!this.open||vs())&&this.#t){this.#s+=1,this.#t=!1,this.hasLimits=!1;let n=this.renderRoot.querySelector(".limits-host");n&&n.replaceChildren()}}}async#d(){let t=this.renderRoot.querySelector(".limits-host");if(t===null)return;this.#t=!0;let n=this.#s+=1;t.replaceChildren();let r=null;try{r=await G(t,"usage","limits")}catch{r=null}if(n!==this.#s||!this.isConnected){r?.remove();return}this.hasLimits=r!==null}#a(){if(this.openSeq===null)return;let n=(this.#e?.value?.state==="up"?this.#e.value.jobs:[]).find(r=>r.seq===this.openSeq);n!==void 0&&this.#p(n,{silent:!0})}#c(t){if(this.openSeq===t.seq){this.openSeq=null,this.detail=null,this.#n+=1;return}this.openSeq=t.seq,this.#p(t,{silent:!1})}async#p(t,{silent:n}){let r=this.#n+=1;(!n||this.detail?.seq!==t.seq)&&(this.detail={seq:t.seq,loading:!0,item:null,error:null});let i=`api/queue-job?job_id=${encodeURIComponent(t.job_id)}&seq=${encodeURIComponent(String(t.seq))}`,a=await b("launcher",i);if(r!==this.#n||!this.isConnected||this.openSeq!==t.seq)return;let d=a.status===200?At(a.data):null;d===null?this.detail={seq:t.seq,loading:!1,item:null,error:`Could not read job details (${a.status||"no answer"}).`}:d.state==="error"?this.detail={seq:t.seq,loading:!1,item:null,error:d.detail??"Reading the queued job failed."}:d.refused!==null?this.detail={seq:t.seq,loading:!1,item:null,error:d.refused.problem}:this.detail={seq:t.seq,loading:!1,item:d.item,error:null}}#r(t,n){t.button!==0||t.metaKey||t.ctrlKey||t.shiftKey||t.altKey||(t.preventDefault(),n.route.startsWith("#")?(Le(n.module,""),location.hash=n.route):Le(n.module,n.route))}async#f(){if(this.tickBusy)return;this.tickBusy=!0,this.tickNote=null,this.tickError=!1;let t=await b("launcher","api/queue-tick",{});if(!this.isConnected)return;this.tickBusy=!1;let n=t.status===200?Ct(t.data):null;n===null?(this.tickError=!0,this.tickNote=`Tick failed (${t.status||"no answer"}).`):n.refused!==null?(this.tickError=!0,this.tickNote=n.refused.problem):(this.tickError=!1,this.tickNote=n.lines.join(" · ")||"ticked",this.#e?.refresh())}async#h(t,n){if(this.busySeq===t.seq)return;this.busySeq=t.seq;let r=new Map(this.actErrors);r.delete(t.seq),this.actErrors=r;let i=await b("launcher",`api/queue-${n}`,{job_id:t.job_id});if(!this.isConnected)return;this.busySeq=null;let a=i.status===200?qt(i.data):null;if(a===null){this.actErrors=new Map(this.actErrors).set(t.seq,`Could not ${n} ${t.job_id} (${i.status||"no answer"}).`);return}if(a.refused!==null){this.actErrors=new Map(this.actErrors).set(t.seq,a.refused.problem);return}this.#e?.refresh()}render(){if(fe())return u;let t=this.#e,n=t?.value??null,r=n?.state==="up"?St(n.jobs):{running:[],waiting:[],ended:[]},i=r.running.length+r.waiting.length,a=n?.state==="up"?n.entries:[],d=n?.state==="up"?n.walked:0,l=u;t===null||t.loading&&n===null?l=o`<p class="dim">Reading the queue…</p>`:t.failure!==null?l=o`<p class="problem">The queue could not be read: ${t.failure.why}.</p>`:n?.state==="error"&&(l=o`<p class="problem">The queue could not be read: ${n.detail}</p>`);let f=n?.state==="up";return o`<div class="layout ${this.hasLimits?"with-limits":""}">
      <div class="main">
        <div class="head">
          <h2>Queue <span class="count">${i} waiting or running</span></h2>
          <button type="button" class="act" data-act="tick" ?disabled=${this.tickBusy}
              @click=${()=>{this.#f()}}>${this.tickBusy?"Ticking…":"Tick now"}</button>
        </div>
        ${this.tickNote?o`<p class="${this.tickError?"problem":"dim"} small" data-line="tick-result">${this.tickNote}</p>`:u}
        ${l}
        ${f?o`
          ${this.#b(a,n.presets_error)}
          ${this.#A(r.running)}
          ${this.#l(r.waiting,d)}
          ${this.#w(r.ended)}
        `:u}
      </div>
      <aside class="limits" data-part="limits" ?hidden=${!this.hasLimits}>
        <div class="limits-host"></div>
      </aside>
    </div>`}#b(t,n){return o`<section class="group" data-section="entries">
      <h3>Rotation</h3>
      ${n?o`<p class="problem" data-line="presets-error">presets.toml can't be read: ${n}</p>`:u}
      ${t.length===0?o`<p class="dim small" data-line="no-entries">No rotation entries configured.</p>`:o`<ul class="entries">${F(t,r=>r.name,r=>this.#m(r))}</ul>`}
    </section>`}#m(t){return o`<li data-entry=${t.name} data-harness=${t.harness}
        data-in-rotation=${String(t.in_rotation)}>
      <div class="entry-top">
        <span class="entry-name">${t.name}</span>
        <span class="dim">${t.harness}</span>
        <span class="badge ${t.in_rotation?"":"out"}" data-field="rotation">${t.in_rotation?"in rotation":"out of rotation"}</span>
        <span class="dim" data-field="running">running ${t.running} of ${t.max_running}</span>
        <span class="dim small" data-field="wall-clock">wall clock ${Oe(t.wall_clock_s)}</span>
      </div>
      <p class="dim small" data-field="room">${Et(t)}</p>
      ${t.refused.map(n=>o`<p class="problem small" data-field="refused">refused: ${n}</p>`)}
      ${t.warnings.map(n=>o`<p class="warn small" data-field="warning">warning: ${n}</p>`)}
      ${t.wrap_marks_note?o`<p class="warn small" data-field="wrap-marks">${t.wrap_marks_note}</p>`:u}
    </li>`}#A(t){let n=me("sessions");return o`<section class="group" data-section="running">
      <h3>Running</h3>
      ${t.length===0?o`<p class="dim small" data-line="no-running">No running jobs.</p>`:o`<ul>${F(t,r=>r.seq,r=>this.#$(r,n))}</ul>`}
    </section>`}#$(t,n){let r=this.openSeq===t.seq,i=De({request_id:t.request_id,session_id:t.session_id,harness:t.run_harness??t.harness},n),a=t.harness!=="command"&&t.run_harness?t.run_harness:ge(t),d=X(t.since??t.updated_at),l=Pt(t);return o`<li data-job=${t.job_id} data-seq=${String(t.seq)}
        data-harness=${t.harness} data-state=${t.state}>
      <button type="button" class="toggle" aria-expanded=${String(r)}
          @click=${()=>this.#c(t)}>
        <span class="name">${t.job_id}</span>
        <span class="kind">${a}</span>
        <span class="state">${t.ended_by_hand?"ending":t.state}</span>
      </button>
      <div class="meta small dim" data-field="meta">
        ${t.entry?o`<span>on ${t.entry}</span>`:u}
        ${t.model?o`<span>model ${t.model}</span>`:u}
        ${d?o`<span>since ${d}</span>`:u}
        ${l?o`<span data-field="ends-by">${l}</span>`:u}
        ${t.ended_by_hand?o`<span class="warn">ended by hand; session still runs</span>`:u}
        ${i?o`<a data-link="session" href=${Ne(i)}
            @click=${f=>this.#r(f,i)}>${i.label}</a>`:u}
      </div>
      <code class="folder">${t.cwd}</code>
      ${r?this.#g(t,n):u}
    </li>`}#l(t,n){let r=me("sessions");return o`<section class="group" data-section="waiting">
      <h3>Waiting</h3>
      ${t.length===0?o`<p class="dim small" data-line="no-waiting">No waiting jobs.</p>`:o`<ul>${F(t,i=>i.seq,i=>this.#S(i,n,r))}</ul>`}
    </section>`}#S(t,n,r){let i=this.openSeq===t.seq,a=ge(t),d=this.busySeq===t.seq,l=this.actErrors.get(t.seq)??null,f=t.state==="held";return o`<li data-job=${t.job_id} data-seq=${String(t.seq)}
        data-harness=${t.harness} data-state=${t.state}>
      <button type="button" class="toggle" aria-expanded=${String(i)}
          @click=${()=>this.#c(t)}>
        <span class="name">${t.job_id}</span>
        <span class="kind">${a}</span>
        <span class="state">${t.state}</span>
      </button>
      <div class="meta small dim" data-field="meta">
        ${t.moved_first?o`<span class="badge first" data-badge="first">first</span>`:u}
        <span data-field="position">${Rt(t,n)}</span>
        <span>work ${t.work}</span>
      </div>
      ${t.reason?o`<p class="dim small" data-field="reason">${t.reason}</p>`:u}
      <code class="folder">${t.cwd}</code>
      <div class="acts" data-field="acts">
        ${f?o`<button type="button" class="act" data-act="release" ?disabled=${d}
              @click=${()=>{this.#h(t,"release")}}>Release</button>`:o`<button type="button" class="act" data-act="hold" ?disabled=${d}
              @click=${()=>{this.#h(t,"hold")}}>Hold</button>`}
        <button type="button" class="act" data-act="remove" ?disabled=${d}
            @click=${()=>{this.#h(t,"remove")}}>Remove</button>
      </div>
      ${l?o`<p class="problem small" data-field="act-error">${l}</p>`:u}
      ${i?this.#g(t,r):u}
    </li>`}#w(t){let n=me("sessions");return o`<section class="group" data-section="ended">
      <h3>Last ended</h3>
      ${t.length===0?o`<p class="dim small" data-line="no-ended">No ended jobs.</p>`:o`<ul>${F(t,r=>r.seq,r=>this.#u(r,n))}</ul>`}
    </section>`}#u(t,n){let r=this.openSeq===t.seq,i=ge(t),a=X(t.ended_at);return o`<li data-job=${t.job_id} data-seq=${String(t.seq)}
        data-harness=${t.harness} data-state=${t.state}>
      <button type="button" class="toggle" aria-expanded=${String(r)}
          @click=${()=>this.#c(t)}>
        <span class="name">${t.job_id}</span>
        <span class="kind">${i}</span>
        <span class="state">${t.state}</span>
      </button>
      <div class="meta small dim" data-field="meta">
        <span>work ${t.work}</span>
        ${t.entry?o`<span>on ${t.entry}</span>`:u}
        ${a?o`<span>ended ${a}</span>`:u}
      </div>
      ${t.reason?o`<p class="${t.state==="failed"?"problem":"dim"} small" data-field="reason">${t.reason}</p>`:u}
      ${r?this.#g(t,n):u}
    </li>`}#g(t,n){let r=this.detail;if(r===null||r.seq!==t.seq||r.loading)return o`<div class="detail" data-detail=${t.job_id}><p class="dim">Reading job details…</p></div>`;if(r.error!==null)return o`<div class="detail" data-detail=${t.job_id}><p class="problem">${r.error}</p></div>`;let i=r.item;return i===null?o`<div class="detail" data-detail=${t.job_id}><p class="dim">Job details unavailable.</p></div>`:o`<div class="detail" data-detail=${i.job_id}>
      <div data-detail-part="settings">
        <h4>Settings</h4>
        <div class="kv">
          <div class="kv-row"><span class="kv-k">work</span><span class="kv-v">${i.work}</span></div>
          <div class="kv-row"><span class="kv-k">harness</span><span class="kv-v">${i.harnesses?i.harnesses.join(", "):i.harness}</span></div>
          <div class="kv-row"><span class="kv-k">chain</span><span class="kv-v">${i.chain}</span></div>
          <div class="kv-row"><span class="kv-k">notify</span><span class="kv-v">${i.notify??"none"}</span></div>
          <div class="kv-row"><span class="kv-k">folder</span><span class="kv-v"><code>${i.cwd}</code></span></div>
          <div class="kv-row"><span class="kv-k">added</span><span class="kv-v">${X(i.created_at)} by ${i.actor}</span></div>
          <div class="kv-row"><span class="kv-k">wall clock</span><span class="kv-v">${i.wall_clock_note}</span></div>
          ${i.argv?o`<div class="kv-row"><span class="kv-k">argv</span><span class="kv-v"><code>${i.argv.join(" ")}</code></span></div>`:u}
          ${i.settings.map(a=>o`<div class="kv-row"><span class="kv-k">${a.name}</span><span class="kv-v">${a.value}</span></div>`)}
        </div>
      </div>
      ${i.brief!==null?o`<div data-detail-part="brief">
        <h4>Brief</h4>
        <pre class="brief">${i.brief||"(empty)"}</pre>
      </div>`:u}
      <div data-detail-part="runs">
        <h4>Runs &amp; hand-offs</h4>
        ${i.runs.length===0?o`<p class="dim small">No runs yet.</p>`:o`<ul class="sublist">${i.runs.map(a=>this.#v(a,n))}</ul>`}
      </div>
      <div data-detail-part="events">
        <h4>Events</h4>
        ${i.events.length===0?o`<p class="dim small">No events recorded.</p>`:o`<ul class="sublist">${i.events.map(a=>o`<li data-event=${a.kind}><code>${a.line}</code></li>`)}</ul>`}
      </div>
    </div>`}#v(t,n){let r=De({request_id:t.request_id,session_id:t.session_id,harness:t.harness},n);return o`<li data-run=${t.n!==null?String(t.n):""}>
      <div class="meta small">
        <strong>run ${t.n??"?"}</strong>
        ${t.entry?o`<span>on ${t.entry}</span>`:u}
        ${t.harness?o`<span>${t.harness}</span>`:u}
        ${t.model?o`<span>model ${t.model}</span>`:u}
        ${t.outcome?o`<span>${t.outcome}${t.end_reason?` (${t.end_reason})`:""}</span>`:u}
        ${t.exit_status?o`<span>${t.exit_status}</span>`:u}
        ${r?o`<a href=${Ne(r)} @click=${i=>this.#r(i,r)}>${r.label}</a>`:u}
      </div>
      ${t.bound_words?o`<p class="dim small">${t.bound_words}</p>`:u}
      ${t.run_log?o`<p class="dim small">run log: <code>${t.run_log}</code></p>`:u}
      ${t.handoff_path?o`<p class="dim small" data-field="handoff">hand-off <code>${t.handoff_path}</code>: ${t.handoff_first_line??t.handoff_note??"none written"}</p>`:u}
    </li>`}};customElements.get(bs)||customElements.define(bs,je);function gn(e){let s=ls(e);return s===null?"":`; ${s}`}var _s="moxi-launcher-page",yn=300,$n=D`
  :host { display: block; min-width: 0; color: var(--moxi-text); font-family: var(--moxi-font-sans); }
  * { box-sizing: border-box; }
  h1 { margin: 0 0 calc(var(--moxi-gap) * 2); font-size: 1.4em; }
  h2 { margin: 0; font-size: 1.15em; }
  h3 { margin: 0; font-size: 1em; }
  section { display: grid; gap: calc(var(--moxi-gap) * 1.5); min-width: 0; margin-bottom: calc(var(--moxi-gap) * 3);
            padding: 12px; border: 1px solid var(--moxi-border); border-radius: var(--moxi-radius-lg);
            background: var(--moxi-bg-raised); }
  p { margin: 0; overflow-wrap: anywhere; }
  code { font-family: var(--moxi-font-mono); font-size: var(--moxi-font-size-sm); overflow-wrap: anywhere; }
  .block { display: block; padding: 6px 8px; border-radius: var(--moxi-radius); background: var(--moxi-bg-sunken);
           white-space: pre-wrap; word-break: break-all; }
  .help, .dim { color: var(--moxi-text-dim); font-size: var(--moxi-font-size-sm); }
  p.dim[data-follow="waiting"] { color: var(--moxi-launching); }
  .lede { padding-left: 8px; border-left: 3px solid var(--moxi-accent); }
  .warn { color: var(--moxi-warn); }
  .problem { color: var(--moxi-error); }
  .ok { color: var(--moxi-accent); }
  ul { display: grid; gap: 4px; margin: 0; padding: 0; list-style: none; min-width: 0; }
  .choose { display: flex; flex-wrap: wrap; gap: var(--moxi-gap) calc(var(--moxi-gap) * 2); min-width: 0; }
  .choose label { display: grid; gap: 2px; flex: 1 1 12em; min-width: 0; font-size: var(--moxi-font-size-sm); font-weight: 600; }
  .choose label.check { display: flex; align-items: center; gap: var(--moxi-gap); flex-basis: 100%; font-weight: 400; }
  select, button { font: inherit; color: var(--moxi-text); }
  select { width: 100%; min-width: 0; max-width: 36rem; padding: 4px 8px; border: 1px solid var(--moxi-border-strong);
           border-radius: var(--moxi-radius); background: var(--moxi-bg); }
  input[type="checkbox"] { width: 1rem; height: 1rem; margin: 0; accent-color: var(--moxi-accent); }
  button { padding: 2px 10px; border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius);
           background: var(--moxi-bg-raised); cursor: pointer; }
  button:hover:not(:disabled) { background: var(--moxi-bg-hover); }
  button:disabled { cursor: not-allowed; opacity: 0.6; }
  :focus-visible { outline: 2px solid var(--moxi-accent); outline-offset: 2px; }
  details > summary { cursor: pointer; color: var(--moxi-text-dim); }
  .list > li { display: grid; gap: 2px; min-width: 0; padding: 6px 0; border-top: 1px solid var(--moxi-border); }
  .list > li.mine { border-left: 3px solid var(--moxi-accent); padding-left: 6px; }
  .first { display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px var(--moxi-gap); min-width: 0; }
  .label { flex: 1 1 12em; min-width: 0; overflow-wrap: anywhere; }
  .resume-brief { display: flex; flex-wrap: wrap; gap: var(--moxi-gap) calc(var(--moxi-gap) * 2); min-width: 0; }
  .resume-brief label { display: grid; gap: 2px; flex: 1 1 14em; min-width: 0; font-size: var(--moxi-font-size-sm); }
  .resume-brief textarea, .resume-brief input { width: 100%; min-width: 0; padding: 4px 8px; font: inherit; color: var(--moxi-text);
                                                border: 1px solid var(--moxi-border-strong); border-radius: var(--moxi-radius);
                                                background: var(--moxi-bg); }
  .tag { padding: 0 6px; border-radius: var(--moxi-radius); background: var(--moxi-bg-sunken);
         font-size: var(--moxi-font-size-sm); overflow-wrap: anywhere; }
  .cell { display: inline-block; max-width: 100%; min-width: 0; }
  .more { justify-self: start; }
  .sessions { min-width: 0; margin-bottom: calc(var(--moxi-gap) * 3); }
  .sessions:empty { display: none; }
`,Ye=class extends x{constructor(){super(...arguments);this.route="";this.#e=null;this.#o=null;this.#t=null;this.#s=null;this.#n=null;this.#i=[];this.#d=!1;this.#a=[];this.#c=()=>{};this.#r=He;this.#f=null;this.#h=null;this.#b=0;this.#m="";this.#A=0;this.#$="";this.#l=[];this.#S=null;this.#w=new Set;this.#u=new Set;this.#g=new Set;this.#v=!1;this.#_=!1;this.#x=null;this.#P=null;this.#k=null;this.#E="";this.#R=!1;this.#q=null;this.#y=new Map;this.#C=new Map;this.#F=new Map;this.#O="";this.#V=!1;this.#B=!1;this.#I=()=>{document.visibilityState==="visible"&&(this.#t?.refresh(),this.#s?.refresh(),this.#n?.refresh())};this.#M=()=>{setTimeout(()=>this.#L(),0)}}static{this.styles=[$n,ys]}static{this.properties={route:{type:String}}}#e;#o;#t;#s;#n;#i;#d;#a;#c;#p;#r;#f;#h;#b;#m;#A;#$;#l;#S;#w;#u;#g;#v;#_;#x;#P;#k;#E;#R;#q;#y;#C;#F;#O;#V;#B;#I;connectedCallback(){super.connectedCallback();let t=()=>this.requestUpdate(),n=new k(()=>b("launcher","api/catalog"),Ut,()=>this.#G()),r=new k(()=>b("launcher","api/presets"),Bt,t),i=new k(()=>b("launcher","api/launches"),Qe,()=>this.#Z()),a=new k(()=>b("launcher","api/state"),Lt,t),d=new k(()=>b("launcher","api/sessions"),Ke,t);this.#e=n,this.#o=r,this.#t=i,this.#s=a,this.#n=d,n.refresh(),r.refresh(),this.#D(!0),d.refresh(),i.refresh().then(()=>{this.#t===i&&this.#a.push(Z("launcher","launches",l=>{us(i.value,Qe(l))?i.refresh():i.topic(l),this.#H()}))}),a.refresh().then(()=>{this.#s===a&&this.#a.push(Z("launcher","sessions",l=>{a.topic(l),this.#H()}))}),document.addEventListener("visibilitychange",this.#I)}disconnectedCallback(){super.disconnectedCallback();for(let t of[this.#e,this.#o,this.#t,this.#s,this.#n])t?.close();this.#e=null,this.#o=null,this.#n=null,this.#t=null,this.#s=null;for(let t of this.#a)t();this.#a=[],this.#c(),clearInterval(this.#p),this.#p=void 0,document.removeEventListener("visibilitychange",this.#I)}#G(){this.#N(),this.requestUpdate()}async#D(t,n=""){let r=this.#b+=1;this.#m=n,t&&(this.#f=null,this.#h=null,this.#N(),this.requestUpdate());let i=await b("launcher",jt(this.#r,n));if(r!==this.#b||!this.isConnected)return;this.#m="";let a=i.status===200?Kt(i.data):null;if(a===null||a.state==="error"){this.#h=a?.detail??(i.status===0?"no answer from the shell":`the launcher's page server answered ${i.status}`),this.requestUpdate();return}this.#h=null;let d=new Set(a.rows.filter(l=>l.withheld).map(l=>l.name));this.#u=new Set([...d].filter(l=>t||!this.#w.has(l)||this.#u.has(l))),this.#w=d,t&&(this.#A+=1),this.#f=a,this.#$=a.harness,this.#N(),this.requestUpdate()}#N(){let t=this.#e?.value??null;this.#l=this.#f===null?[]:Gt(Vt(t,this.#$),this.#f,this.#r)}#Z(){let t=this.#t?.value?.launches??[];for(let n of this.#y.values()){let r=t.find(i=>i.request_id===n.request);r!==void 0&&(n.state={kind:"row",row:r},n.done=!0)}this.requestUpdate()}#H(){this.#c(),this.#c=xt(()=>this.#n?.refresh(),yn)}#Q(){return this.renderRoot.querySelector("moxi-ui-form")}#M;#L(t){let n=this.#Q();if(n===null)return;let r=t??n.values(),i=r[q],a=this.#e?.value??null;typeof i=="string"&&i===this.#$&&this.#m!==""?(this.#b+=1,this.#m=""):typeof i=="string"&&i!==this.#$&&i!==this.#m&&a?.harnesses.some(d=>d.name===i)&&this.#D(!1,i),this.#J(r)}#J(t){let n=es(this.#l,t,this.#w,this.#u),r=n.keep.size!==this.#u.size;if(this.#u=n.keep,n.fields!==this.#l){this.#l=n.fields,this.requestUpdate();return}let i=JSON.stringify(this.#z(t));(i!==this.#E||r)&&(this.#E=i,this.requestUpdate())}#z(t){return Xt(this.#r,Zt(this.#l,t,this.#w,this.#u),this.#v)}#X(t){this.#r=Jt(t.target.value),this.#D(!0)}#ee(t,n){n.target.checked?this.#u.add(t):this.#u.delete(t),this.#L(),this.requestUpdate()}#te(t){this.#v=t.target.checked,this.#L()}async#se(t){if(this.#_)return;this.#L(t.detail.values);let n=this.#z(t.detail.values);this.#_=!0,this.#P=null,this.#q=null,this.requestUpdate();let r=await b("launcher","api/preview",n);this.#_=!1;let i=r.status===200?ts(r.data):null;i===null?(this.#x=null,this.#k=null,this.#P=r.status===0?"no answer from the shell":`the launcher's page server answered ${r.status}${r.data?.error?`: ${r.data.error}`:""}`):(this.#x=i,this.#k=n,this.#E=JSON.stringify(n)),this.#ne(i?.refused??[]),this.requestUpdate()}#ne(t){let n=this.#Q();if(n===null)return;for(let i of this.#g)n.setMessage(i,[]);this.#g.clear();let r=new Set(this.#l.map(i=>i.name));for(let i of t)i.row===null||!r.has(i.row)||(n.setError(i.row,O(i)),this.#g.add(i.row))}async#re(){let t=this.#x,n=this.#k;if(this.#R||t?.ticket==null||n===null)return;this.#R=!0,this.requestUpdate();let r=await b("launcher","api/launch",{...ss(n,t),ticket:t.ticket});this.#R=!1;let i=We(r);this.#q=i,i.kind==="started"&&(this.#W(i.status.request,i.status.path,null),this.#x={...t,ticket:null}),this.requestUpdate()}#W(t,n,r){let i=(this.#t?.value?.launches??[]).find(a=>a.request_id===t);this.#y.set(t,{request:t,path:n,of:r,started:Date.now(),done:i!==void 0,state:i?{kind:"row",row:i}:{kind:"waiting"}}),this.#K(t),this.#p===void 0&&(this.#p=setInterval(()=>this.#ie(),as))}#U(t){return!t.done&&(t.state.kind==="waiting"||t.state.kind==="failed")}#ie(){let t=0;for(let n of this.#y.values())if(this.#U(n)){if(Date.now()-n.started>os){n.state={kind:"failed",text:"no row and no refusal came for it in time; look for it in the launches below"},n.done=!0,this.requestUpdate();continue}t+=1,this.#K(n.request)}t===0&&(clearInterval(this.#p),this.#p=void 0)}async#K(t){let n=this.#y.get(t);if(n===void 0||!this.#U(n))return;let r=is(await b("launcher",n.path));this.#U(n)&&(n.state=r,n.done=r.kind==="row"||r.kind==="refused",this.requestUpdate())}async#ae(t){if(t.session===null||this.#C.get(t.request)?.busy)return;this.#C.set(t.request,{busy:!0,outcome:null}),this.requestUpdate();let n=this.#F.get(t.request)??{brief:"",file:""},r=cs(t.session,n.brief,n.file),i=We(await b("launcher","api/resume",r));this.#C.set(t.request,{busy:!1,outcome:i}),i.kind==="started"&&this.#W(i.status.request,i.status.path,t.request),this.requestUpdate()}#j(t,n,r){let i=this.#F.get(t)??{brief:"",file:""};this.#F.set(t,{...i,[n]:r})}async#oe(){let t=[...this.#n?.value?.sessions??[],...this.#i],n=hs(t);if(n===null||this.#d)return;this.#d=!0,this.requestUpdate();let r=await b("launcher",n);this.#d=!1;let i=r.status===200?Ke(r.data):null;i?.state==="up"&&(this.#i=[...this.#i,...i.sessions]),this.requestUpdate()}async#le(t,n){try{await navigator.clipboard.writeText(t),this.#O=n}catch{this.#O=`!${n}`}this.requestUpdate()}render(){return o`<h1>Launcher</h1>
      ${this.#ue()}
      <section class="queue" data-part="queue"><moxi-launcher-queue open></moxi-launcher-queue></section>
      <div class="sessions" data-part="sessions"></div>
      ${this.#B?o`<p class="warn" data-line="sessions-missing">The running sessions' state could not be shown.</p>`:u}
      ${this.#fe()}
      ${this.#ge()}`}#ue(){let t=this.#e,n=t?.value??null,r=u;t===null||t.loading&&n===null?r=o`<p class="dim">Reading the catalog…</p>`:t.gone?r=o`<p class="problem">The launcher is no longer installed.</p>`:t.failure!==null?r=o`<p class="problem" data-line="failed">The catalog could not be read: ${t.failure.why}.</p>`:n?.state==="error"&&(r=o`<p class="problem" data-line="error">The catalog could not be read: ${n.detail}</p>`);let i=this.#l,a=this.#f,d=u;return this.#h!==null?d=o`<p class="problem" data-line="form-failed">The form could not be filled: ${this.#h}.</p>`:a===null&&n?.state==="up"&&(d=o`<p class="dim">Filling the form…</p>`),o`<section class="launch" data-part="launch">
      <h2>Launch</h2>
      <p class="help lede">Start from a seat or a project preset: its values and your defaults fill the form. Change what you want, empty a field to leave it out of this launch, and preview the launch before you start it. Nothing here changes the preset.</p>
      ${r}
      ${this.#de()}
      ${d}
      ${a?.refused?o`<p class="problem" data-line="form-refused" data-code=${a.refused.code}>${O(a.refused)}. The form shows the catalog's defaults.</p>`:u}
      ${a!==null?this.#ce(a):u}
      ${a!==null&&i.length?vt(this.#A,o`<moxi-ui-form mode="submit" submit-label="Preview" .fields=${i}
          @moxi-submit=${l=>{this.#se(l)}}
          @input=${this.#M} @click=${this.#M} @keydown=${this.#M}></moxi-ui-form>`):u}
      ${this.#pe()}
    </section>`}#de(){let t=this.#o?.value??null,n=Ie(t,"seat"),r=Ie(t,"project"),i=ve(this.#r),a=zt(t,this.#r),d=Ht(t,this.#r.kind==="seat"?this.#r.name:"",this.#r.kind==="project"?this.#r.name:""),l=this.#o?.failure??null,f=(h,p)=>{let g=ve({kind:h,name:p});return o`<option value=${g} ?selected=${g===i}>${p}</option>`};return o`<div class="choose">
        <label>Start from
          <select data-control="preset" @change=${h=>this.#X(h)}>
            <option value="" ?selected=${i===""}>no preset</option>
            ${n.length?o`<optgroup label="Seats">${n.map(h=>f("seat",h.name))}</optgroup>`:u}
            ${r.length?o`<optgroup label="Project presets">${r.map(h=>f("project",h.name))}</optgroup>`:u}
          </select>
        </label>
        <label class="check"><input type="checkbox" data-control="off_posture" .checked=${this.#v}
          @change=${h=>this.#te(h)}>Allow a permission posture off your default</label>
      </div>
      ${l!==null?o`<p class="warn">The presets could not be read: ${l.why}.</p>`:u}
      ${t?.state==="error"?o`<p class="warn">The presets could not be read: ${t.detail}</p>`:u}
      ${a!==null?o`<details data-preset=${`${a.kind}.${a.name}`}>
        <summary>What ${a.kind==="seat"?"the seat":"the project preset"} ${a.name} sets${a.harness?` (${a.harness})`:""}</summary>
        <ul class="dim">${It(a).map(h=>o`<li><code>${h}</code></li>`)}</ul>
      </details>`:u}
      ${d.length?o`<ul>${d.map(h=>o`<li class=${h.level==="error"?"problem":"warn"}>
        ${h.where==="file"?"presets file":h.where}${h.key?` ${h.key}`:""}: ${h.problem}. ${h.hint}</li>`)}</ul>`:u}`}#ce(t){let n=new Set(this.#l.map(i=>i.name)),r=t.rows.filter(i=>i.withheld&&n.has(i.name));return r.length===0?u:o`<div class="choose keeps">${r.map(i=>o`<label class="check">
      <input type="checkbox" data-control="keep" data-row=${i.name} .checked=${this.#u.has(i.name)}
        @change=${a=>this.#ee(i.name,a)}>${Yt(i,this.#r)}</label>`)}</div>`}#pe(){let t=this.#x,n=[];if(this.#_&&n.push(o`<p class="dim">Previewing…</p>`),this.#P!==null&&n.push(o`<p class="problem" data-line="preview-failed">The preview failed: ${this.#P}.</p>`),t!==null&&!this.#_){let r=this.#k!==null&&JSON.stringify(this.#k)!==this.#E;n.push(ws(t,{stale:r?"The form has changed since this preview. Preview again to launch it.":null,launching:this.#R,onLaunch:()=>{this.#re()},copy:i=>this.#T(i,"preview")}))}return this.#q!==null&&n.push(this.#he(this.#q)),n}#he(t){switch(t.kind){case"started":{let n=this.#y.get(t.status.request);return o`<div data-part="launched" data-request=${t.status.request}>
          <p class="ok">Launch ${t.status.request} was handed to its job.</p>
          ${n?this.#Y(n):u}
        </div>`}case"refused":return o`<div data-part="launched"><p class="problem" data-code=${t.refusal.code}>The launch was refused: ${O(t.refusal)}</p>
          ${t.command?this.#T(t.command,"launch"):u}</div>`;case"used":return o`<p class="warn" data-part="launched">${t.text}</p>`;case"command":return o`<div data-part="launched">${this.#T(t.command,"launch")}</div>`;default:return o`<p class="problem" data-part="launched">The launch could not be sent: ${t.text}.</p>`}}#Y(t){let n=t.state;switch(n.kind){case"row":return o`<p data-follow="row">Its row is in the launches below: ${n.row.state}${n.row.reason?` (${n.row.reason})`:""}${gn(n)}.</p>`;case"refused":return o`<p class="problem" data-follow="refused" data-code=${n.refusal.code}>It was refused before it started: ${O(n.refusal)}</p>`;case"waiting":return o`<p class="dim" data-follow="waiting">Starting…</p>`;default:return o`<p class="warn" data-follow="failed">Its progress can't be read: ${n.text}.</p>`}}#T(t,n){return $s(t,n,this.#O,()=>{this.#le(t,n)})}#fe(){let t=this.#t;if(t===null)return u;let n=new Set([...this.#y.values()].filter(a=>a.of===null).map(a=>a.request)),r=ds(t,this.#s,n);if(r.state==="gone")return u;let i=u;return r.state==="loading"?i=o`<p class="dim">Reading the launch log…</p>`:r.state==="empty"?i=o`<p class="dim" data-line="empty">Nothing has been launched yet.</p>`:r.state==="error"?i=o`<p class="problem" data-line="error">The launch log could not be read: ${r.detail}</p>`:r.state==="failed"&&(i=o`<p class="problem" data-line="failed" title=${r.detail??u}>Can't reach the launcher's page server.</p>`),o`<section class="launches" data-part="launches" data-state=${r.state}>
      <h2>Launches</h2>
      <p class="help">The newest launches, as they happen. A running session shows its state beside it.</p>
      ${i}
      ${r.rows.length?o`<ul class="list">${F(r.rows,a=>a.request,a=>this.#me(a))}</ul>`:u}
    </section>`}#me(t){return o`<li class=${t.mine?"mine":""} data-request=${t.request} data-live=${String(t.live)}>
      <div class="first">
        <span class="label">${t.label}</span>
        <span class="tag" data-field="state">${t.state}</span>
        ${t.live&&t.session?o`<span class="cell" data-session=${t.session}></span>`:u}
      </div>
      <code data-field="cwd">${t.cwd}</code>
      <p class="dim">${t.when}${t.preset?` · ${t.preset}`:""} · launch ${t.request}</p>
      ${t.reason?o`<p class="dim">${t.reason}</p>`:u}
    </li>`}#ge(){let t=this.#n;if(t===null)return u;let n=ps(t,this.#i);if(n.state==="gone")return u;let r=u;return n.state==="loading"?r=o`<p class="dim">Reading the past sessions…</p>`:n.state==="empty"?r=o`<p class="dim" data-line="empty">No past session yet.</p>`:n.state==="error"?r=o`<p class="problem" data-line="error">The past sessions could not be read: ${n.detail}</p>`:n.state==="failed"&&(r=o`<p class="problem" data-line="failed" title=${n.detail??u}>Can't reach the launcher's page server.</p>`),o`<section class="past" data-part="past" data-state=${n.state}>
      <h2>Past sessions</h2>
      <p class="help">Each launch's session, newest first. A session in a slot resumes from here; one in a terminal gives the command to resume it in a terminal of your own. A brief, or a brief file, is sent as the resumed session's first turn; a session launched with posture go needs one.</p>
      ${r}
      ${n.rows.length?o`<ul class="list">${F(n.rows,i=>i.request,i=>this.#ye(i))}</ul>`:u}
      ${n.rows.length?o`<button class="more" data-action="older" ?disabled=${this.#d} @click=${()=>{this.#oe()}}>Older</button>`:u}
    </section>`}#ye(t){let n=this.#C.get(t.request),r=n?.outcome??null,i=u;if(r!==null)switch(r.kind){case"command":i=o`<p>Run this in a terminal of your own:</p>${this.#T(r.command,`resume:${t.request}`)}`;break;case"started":{let f=this.#y.get(r.status.request);i=o`<p class="ok">Resuming as launch ${r.status.request}.</p>${f?this.#Y(f):u}`;break}case"refused":i=o`<p class="problem" data-code=${r.refusal.code}>${O(r.refusal)}</p>`;break;default:i=o`<p class="problem">${r.text}</p>`}let a=t.resume==="slot"?"Resume":"Command to resume",d=this.#F.get(t.request)??{brief:"",file:""},l=t.resume==="none"?u:o`<div class="resume-brief">
        <label>Brief
          <textarea data-field="brief" rows="2" .value=${d.brief}
            @input=${f=>this.#j(t.request,"brief",f.target.value)}></textarea></label>
        <label>Brief from a file
          <input type="text" data-field="brief-file" placeholder="an absolute path" .value=${d.file}
            @input=${f=>this.#j(t.request,"file",f.target.value)}></label>
      </div>`;return o`<li data-request=${t.request} data-session=${t.session??u} data-resume=${t.resume}>
      <div class="first">
        <span class="label">${t.label}</span>
        <span class="tag" data-field="live">${t.live==="unknown"?"live ?":t.live}</span>
        ${t.resume!=="none"?o`<button data-action="resume" ?disabled=${n?.busy??!1}
            @click=${()=>{this.#ae(t)}}>${a}</button>`:u}
      </div>
      <code data-field="cwd">${t.cwd}</code>
      <p class="dim">${t.when}${t.session?` · session ${t.session}`:""}</p>
      ${t.why?o`<p class="dim">${t.why}</p>`:u}
      ${l}
      <div data-field="resumed">${i}</div>
    </li>`}updated(t){super.updated(t);let n=this.#Q();n!==null&&this.#l!==this.#S&&(this.#S=this.#l,this.#J(n.values()));let r=this.renderRoot.querySelector(".sessions");if(r!==null&&!this.#V){this.#V=!0;let i=()=>{this.#B=!0,this.requestUpdate()};G(r,"launcher","sessions").then(a=>{a===null&&i()},i)}for(let i of this.renderRoot.querySelectorAll(".cell")){let a=i.dataset.session??"";!a||i.dataset.placed===a||(i.dataset.placed=a,G(i,"launcher","state",{session:a}).catch(()=>null))}}};customElements.get(_s)||customElements.define(_s,Ye);export{Ye as LauncherPage};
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

lit-html/directives/keyed.js:
  (**
   * @license
   * Copyright 2021 Google LLC
   * SPDX-License-Identifier: BSD-3-Clause
   *)
*/
