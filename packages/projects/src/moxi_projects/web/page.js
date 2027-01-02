var At=globalThis,_t=At.ShadowRoot&&(At.ShadyCSS===void 0||At.ShadyCSS.nativeShadow)&&"adoptedStyleSheets"in Document.prototype&&"replace"in CSSStyleSheet.prototype,ne=Symbol(),Qe=new WeakMap,ut=class{constructor(n,e,s){if(this._$cssResult$=!0,s!==ne)throw Error("CSSResult is not constructable. Use `unsafeCSS` or `css` instead.");this.cssText=n,this.t=e}get styleSheet(){let n=this.o,e=this.t;if(_t&&n===void 0){let s=e!==void 0&&e.length===1;s&&(n=Qe.get(e)),n===void 0&&((this.o=n=new CSSStyleSheet).replaceSync(this.cssText),s&&Qe.set(e,n))}return n}toString(){return this.cssText}},ct=t=>new ut(typeof t=="string"?t:t+"",void 0,ne),N=(t,...n)=>{let e=t.length===1?t[0]:n.reduce((s,i,o)=>s+(r=>{if(r._$cssResult$===!0)return r.cssText;if(typeof r=="number")return r;throw Error("Value passed to 'css' function must be a 'css' function result: "+r+". Use 'unsafeCSS' to pass non-literal values, but take care to ensure page security.")})(i)+t[o+1],t[0]);return new ut(e,t,ne)},Je=(t,n)=>{if(_t)t.adoptedStyleSheets=n.map(e=>e instanceof CSSStyleSheet?e:e.styleSheet);else for(let e of n){let s=document.createElement("style"),i=At.litNonce;i!==void 0&&s.setAttribute("nonce",i),s.textContent=e.cssText,t.appendChild(s)}},se=_t?t=>t:t=>t instanceof CSSStyleSheet?(n=>{let e="";for(let s of n.cssRules)e+=s.cssText;return ct(e)})(t):t;var{is:gi,defineProperty:xi,getOwnPropertyDescriptor:bi,getOwnPropertyNames:yi,getOwnPropertySymbols:ki,getPrototypeOf:wi}=Object,St=globalThis,Ze=St.trustedTypes,$i=Ze?Ze.emptyScript:"",vi=St.reactiveElementPolyfillSupport,pt=(t,n)=>t,ie={toAttribute(t,n){switch(n){case Boolean:t=t?$i:null;break;case Object:case Array:t=t==null?t:JSON.stringify(t)}return t},fromAttribute(t,n){let e=t;switch(n){case Boolean:e=t!==null;break;case Number:e=t===null?null:Number(t);break;case Object:case Array:try{e=JSON.parse(t)}catch{e=null}}return e}},en=(t,n)=>!gi(t,n),tn={attribute:!0,type:String,converter:ie,reflect:!1,useDefault:!1,hasChanged:en};Symbol.metadata??=Symbol("metadata"),St.litPropertyMetadata??=new WeakMap;var I=class extends HTMLElement{static addInitializer(n){this._$Ei(),(this.l??=[]).push(n)}static get observedAttributes(){return this.finalize(),this._$Eh&&[...this._$Eh.keys()]}static createProperty(n,e=tn){if(e.state&&(e.attribute=!1),this._$Ei(),this.prototype.hasOwnProperty(n)&&((e=Object.create(e)).wrapped=!0),this.elementProperties.set(n,e),!e.noAccessor){let s=Symbol(),i=this.getPropertyDescriptor(n,s,e);i!==void 0&&xi(this.prototype,n,i)}}static getPropertyDescriptor(n,e,s){let{get:i,set:o}=bi(this.prototype,n)??{get(){return this[e]},set(r){this[e]=r}};return{get:i,set(r){let l=i?.call(this);o?.call(this,r),this.requestUpdate(n,l,s)},configurable:!0,enumerable:!0}}static getPropertyOptions(n){return this.elementProperties.get(n)??tn}static _$Ei(){if(this.hasOwnProperty(pt("elementProperties")))return;let n=wi(this);n.finalize(),n.l!==void 0&&(this.l=[...n.l]),this.elementProperties=new Map(n.elementProperties)}static finalize(){if(this.hasOwnProperty(pt("finalized")))return;if(this.finalized=!0,this._$Ei(),this.hasOwnProperty(pt("properties"))){let e=this.properties,s=[...yi(e),...ki(e)];for(let i of s)this.createProperty(i,e[i])}let n=this[Symbol.metadata];if(n!==null){let e=litPropertyMetadata.get(n);if(e!==void 0)for(let[s,i]of e)this.elementProperties.set(s,i)}this._$Eh=new Map;for(let[e,s]of this.elementProperties){let i=this._$Eu(e,s);i!==void 0&&this._$Eh.set(i,e)}this.elementStyles=this.finalizeStyles(this.styles)}static finalizeStyles(n){let e=[];if(Array.isArray(n)){let s=new Set(n.flat(1/0).reverse());for(let i of s)e.unshift(se(i))}else n!==void 0&&e.push(se(n));return e}static _$Eu(n,e){let s=e.attribute;return s===!1?void 0:typeof s=="string"?s:typeof n=="string"?n.toLowerCase():void 0}constructor(){super(),this._$Ep=void 0,this.isUpdatePending=!1,this.hasUpdated=!1,this._$Em=null,this._$Ev()}_$Ev(){this._$ES=new Promise(n=>this.enableUpdating=n),this._$AL=new Map,this._$E_(),this.requestUpdate(),this.constructor.l?.forEach(n=>n(this))}addController(n){(this._$EO??=new Set).add(n),this.renderRoot!==void 0&&this.isConnected&&n.hostConnected?.()}removeController(n){this._$EO?.delete(n)}_$E_(){let n=new Map,e=this.constructor.elementProperties;for(let s of e.keys())this.hasOwnProperty(s)&&(n.set(s,this[s]),delete this[s]);n.size>0&&(this._$Ep=n)}createRenderRoot(){let n=this.shadowRoot??this.attachShadow(this.constructor.shadowRootOptions);return Je(n,this.constructor.elementStyles),n}connectedCallback(){this.renderRoot??=this.createRenderRoot(),this.enableUpdating(!0),this._$EO?.forEach(n=>n.hostConnected?.())}enableUpdating(n){}disconnectedCallback(){this._$EO?.forEach(n=>n.hostDisconnected?.())}attributeChangedCallback(n,e,s){this._$AK(n,s)}_$ET(n,e){let s=this.constructor.elementProperties.get(n),i=this.constructor._$Eu(n,s);if(i!==void 0&&s.reflect===!0){let o=(s.converter?.toAttribute!==void 0?s.converter:ie).toAttribute(e,s.type);this._$Em=n,o==null?this.removeAttribute(i):this.setAttribute(i,o),this._$Em=null}}_$AK(n,e){let s=this.constructor,i=s._$Eh.get(n);if(i!==void 0&&this._$Em!==i){let o=s.getPropertyOptions(i),r=typeof o.converter=="function"?{fromAttribute:o.converter}:o.converter?.fromAttribute!==void 0?o.converter:ie;this._$Em=i;let l=r.fromAttribute(e,o.type);this[i]=l??this._$Ej?.get(i)??l,this._$Em=null}}requestUpdate(n,e,s,i=!1,o){if(n!==void 0){let r=this.constructor;if(i===!1&&(o=this[n]),s??=r.getPropertyOptions(n),!((s.hasChanged??en)(o,e)||s.useDefault&&s.reflect&&o===this._$Ej?.get(n)&&!this.hasAttribute(r._$Eu(n,s))))return;this.C(n,e,s)}this.isUpdatePending===!1&&(this._$ES=this._$EP())}C(n,e,{useDefault:s,reflect:i,wrapped:o},r){s&&!(this._$Ej??=new Map).has(n)&&(this._$Ej.set(n,r??e??this[n]),o!==!0||r!==void 0)||(this._$AL.has(n)||(this.hasUpdated||s||(e=void 0),this._$AL.set(n,e)),i===!0&&this._$Em!==n&&(this._$Eq??=new Set).add(n))}async _$EP(){this.isUpdatePending=!0;try{await this._$ES}catch(e){Promise.reject(e)}let n=this.scheduleUpdate();return n!=null&&await n,!this.isUpdatePending}scheduleUpdate(){return this.performUpdate()}performUpdate(){if(!this.isUpdatePending)return;if(!this.hasUpdated){if(this.renderRoot??=this.createRenderRoot(),this._$Ep){for(let[i,o]of this._$Ep)this[i]=o;this._$Ep=void 0}let s=this.constructor.elementProperties;if(s.size>0)for(let[i,o]of s){let{wrapped:r}=o,l=this[i];r!==!0||this._$AL.has(i)||l===void 0||this.C(i,void 0,o,l)}}let n=!1,e=this._$AL;try{n=this.shouldUpdate(e),n?(this.willUpdate(e),this._$EO?.forEach(s=>s.hostUpdate?.()),this.update(e)):this._$EM()}catch(s){throw n=!1,this._$EM(),s}n&&this._$AE(e)}willUpdate(n){}_$AE(n){this._$EO?.forEach(e=>e.hostUpdated?.()),this.hasUpdated||(this.hasUpdated=!0,this.firstUpdated(n)),this.updated(n)}_$EM(){this._$AL=new Map,this.isUpdatePending=!1}get updateComplete(){return this.getUpdateComplete()}getUpdateComplete(){return this._$ES}shouldUpdate(n){return!0}update(n){this._$Eq&&=this._$Eq.forEach(e=>this._$ET(e,this[e])),this._$EM()}updated(n){}firstUpdated(n){}};I.elementStyles=[],I.shadowRootOptions={mode:"open"},I[pt("elementProperties")]=new Map,I[pt("finalized")]=new Map,vi?.({ReactiveElement:I}),(St.reactiveElementVersions??=[]).push("2.1.2");var re=globalThis,nn=t=>t,Rt=re.trustedTypes,sn=Rt?Rt.createPolicy("lit-html",{createHTML:t=>t}):void 0,le="$lit$",F=`lit$${Math.random().toFixed(9).slice(2)}$`,ae="?"+F,Ai=`<${ae}>`,Y=document,ft=()=>Y.createComment(""),mt=t=>t===null||typeof t!="object"&&typeof t!="function",de=Array.isArray,un=t=>de(t)||typeof t?.[Symbol.iterator]=="function",oe=`[ 	
\f\r]`,ht=/<(?:(!--|\/[^a-zA-Z])|(\/?[a-zA-Z][^>\s]*)|(\/?$))/g,on=/-->/g,rn=/>/g,z=RegExp(`>|${oe}(?:([^\\s"'>=/]+)(${oe}*=${oe}*(?:[^ 	
\f\r"'\`<>=]|("|')|))|$)`,"g"),ln=/'/g,an=/"/g,cn=/^(?:script|style|textarea|title)$/i,ue=t=>(n,...e)=>({_$litType$:t,strings:n,values:e}),d=ue(1),lr=ue(2),ar=ue(3),S=Symbol.for("lit-noChange"),p=Symbol.for("lit-nothing"),dn=new WeakMap,X=Y.createTreeWalker(Y,129);function pn(t,n){if(!de(t)||!t.hasOwnProperty("raw"))throw Error("invalid template strings array");return sn!==void 0?sn.createHTML(n):n}var hn=(t,n)=>{let e=t.length-1,s=[],i,o=n===2?"<svg>":n===3?"<math>":"",r=ht;for(let l=0;l<e;l++){let a=t[l],u,h,c=-1,m=0;for(;m<a.length&&(r.lastIndex=m,h=r.exec(a),h!==null);)m=r.lastIndex,r===ht?h[1]==="!--"?r=on:h[1]!==void 0?r=rn:h[2]!==void 0?(cn.test(h[2])&&(i=RegExp("</"+h[2],"g")),r=z):h[3]!==void 0&&(r=z):r===z?h[0]===">"?(r=i??ht,c=-1):h[1]===void 0?c=-2:(c=r.lastIndex-h[2].length,u=h[1],r=h[3]===void 0?z:h[3]==='"'?an:ln):r===an||r===ln?r=z:r===on||r===rn?r=ht:(r=z,i=void 0);let f=r===z&&t[l+1].startsWith("/>")?" ":"";o+=r===ht?a+Ai:c>=0?(s.push(u),a.slice(0,c)+le+a.slice(c)+F+f):a+F+(c===-2?l:f)}return[pn(t,o+(t[e]||"<?>")+(n===2?"</svg>":n===3?"</math>":"")),s]},gt=class t{constructor({strings:n,_$litType$:e},s){let i;this.parts=[];let o=0,r=0,l=n.length-1,a=this.parts,[u,h]=hn(n,e);if(this.el=t.createElement(u,s),X.currentNode=this.el.content,e===2||e===3){let c=this.el.content.firstChild;c.replaceWith(...c.childNodes)}for(;(i=X.nextNode())!==null&&a.length<l;){if(i.nodeType===1){if(i.hasAttributes())for(let c of i.getAttributeNames())if(c.endsWith(le)){let m=h[r++],f=i.getAttribute(c).split(F),g=/([.?@])?(.*)/.exec(m);a.push({type:1,index:o,name:g[2],strings:f,ctor:g[1]==="."?Pt:g[1]==="?"?jt:g[1]==="@"?Lt:J}),i.removeAttribute(c)}else c.startsWith(F)&&(a.push({type:6,index:o}),i.removeAttribute(c));if(cn.test(i.tagName)){let c=i.textContent.split(F),m=c.length-1;if(m>0){i.textContent=Rt?Rt.emptyScript:"";for(let f=0;f<m;f++)i.append(c[f],ft()),X.nextNode(),a.push({type:2,index:++o});i.append(c[m],ft())}}}else if(i.nodeType===8)if(i.data===ae)a.push({type:2,index:o});else{let c=-1;for(;(c=i.data.indexOf(F,c+1))!==-1;)a.push({type:7,index:o}),c+=F.length-1}o++}}static createElement(n,e){let s=Y.createElement("template");return s.innerHTML=n,s}};function Q(t,n,e=t,s){if(n===S)return n;let i=s!==void 0?e._$Co?.[s]:e._$Cl,o=mt(n)?void 0:n._$litDirective$;return i?.constructor!==o&&(i?._$AO?.(!1),o===void 0?i=void 0:(i=new o(t),i._$AT(t,e,s)),s!==void 0?(e._$Co??=[])[s]=i:e._$Cl=i),i!==void 0&&(n=Q(t,i._$AS(t,n.values),i,s)),n}var Et=class{constructor(n,e){this._$AV=[],this._$AN=void 0,this._$AD=n,this._$AM=e}get parentNode(){return this._$AM.parentNode}get _$AU(){return this._$AM._$AU}u(n){let{el:{content:e},parts:s}=this._$AD,i=(n?.creationScope??Y).importNode(e,!0);X.currentNode=i;let o=X.nextNode(),r=0,l=0,a=s[0];for(;a!==void 0;){if(r===a.index){let u;a.type===2?u=new nt(o,o.nextSibling,this,n):a.type===1?u=new a.ctor(o,a.name,a.strings,this,n):a.type===6&&(u=new Tt(o,this,n)),this._$AV.push(u),a=s[++l]}r!==a?.index&&(o=X.nextNode(),r++)}return X.currentNode=Y,i}p(n){let e=0;for(let s of this._$AV)s!==void 0&&(s.strings!==void 0?(s._$AI(n,s,e),e+=s.strings.length-2):s._$AI(n[e])),e++}},nt=class t{get _$AU(){return this._$AM?._$AU??this._$Cv}constructor(n,e,s,i){this.type=2,this._$AH=p,this._$AN=void 0,this._$AA=n,this._$AB=e,this._$AM=s,this.options=i,this._$Cv=i?.isConnected??!0}get parentNode(){let n=this._$AA.parentNode,e=this._$AM;return e!==void 0&&n?.nodeType===11&&(n=e.parentNode),n}get startNode(){return this._$AA}get endNode(){return this._$AB}_$AI(n,e=this){n=Q(this,n,e),mt(n)?n===p||n==null||n===""?(this._$AH!==p&&this._$AR(),this._$AH=p):n!==this._$AH&&n!==S&&this._(n):n._$litType$!==void 0?this.$(n):n.nodeType!==void 0?this.T(n):un(n)?this.k(n):this._(n)}O(n){return this._$AA.parentNode.insertBefore(n,this._$AB)}T(n){this._$AH!==n&&(this._$AR(),this._$AH=this.O(n))}_(n){this._$AH!==p&&mt(this._$AH)?this._$AA.nextSibling.data=n:this.T(Y.createTextNode(n)),this._$AH=n}$(n){let{values:e,_$litType$:s}=n,i=typeof s=="number"?this._$AC(n):(s.el===void 0&&(s.el=gt.createElement(pn(s.h,s.h[0]),this.options)),s);if(this._$AH?._$AD===i)this._$AH.p(e);else{let o=new Et(i,this),r=o.u(this.options);o.p(e),this.T(r),this._$AH=o}}_$AC(n){let e=dn.get(n.strings);return e===void 0&&dn.set(n.strings,e=new gt(n)),e}k(n){de(this._$AH)||(this._$AH=[],this._$AR());let e=this._$AH,s,i=0;for(let o of n)i===e.length?e.push(s=new t(this.O(ft()),this.O(ft()),this,this.options)):s=e[i],s._$AI(o),i++;i<e.length&&(this._$AR(s&&s._$AB.nextSibling,i),e.length=i)}_$AR(n=this._$AA.nextSibling,e){for(this._$AP?.(!1,!0,e);n!==this._$AB;){let s=nn(n).nextSibling;nn(n).remove(),n=s}}setConnected(n){this._$AM===void 0&&(this._$Cv=n,this._$AP?.(n))}},J=class{get tagName(){return this.element.tagName}get _$AU(){return this._$AM._$AU}constructor(n,e,s,i,o){this.type=1,this._$AH=p,this._$AN=void 0,this.element=n,this.name=e,this._$AM=i,this.options=o,s.length>2||s[0]!==""||s[1]!==""?(this._$AH=Array(s.length-1).fill(new String),this.strings=s):this._$AH=p}_$AI(n,e=this,s,i){let o=this.strings,r=!1;if(o===void 0)n=Q(this,n,e,0),r=!mt(n)||n!==this._$AH&&n!==S,r&&(this._$AH=n);else{let l=n,a,u;for(n=o[0],a=0;a<o.length-1;a++)u=Q(this,l[s+a],e,a),u===S&&(u=this._$AH[a]),r||=!mt(u)||u!==this._$AH[a],u===p?n=p:n!==p&&(n+=(u??"")+o[a+1]),this._$AH[a]=u}r&&!i&&this.j(n)}j(n){n===p?this.element.removeAttribute(this.name):this.element.setAttribute(this.name,n??"")}},Pt=class extends J{constructor(){super(...arguments),this.type=3}j(n){this.element[this.name]=n===p?void 0:n}},jt=class extends J{constructor(){super(...arguments),this.type=4}j(n){this.element.toggleAttribute(this.name,!!n&&n!==p)}},Lt=class extends J{constructor(n,e,s,i,o){super(n,e,s,i,o),this.type=5}_$AI(n,e=this){if((n=Q(this,n,e,0)??p)===S)return;let s=this._$AH,i=n===p&&s!==p||n.capture!==s.capture||n.once!==s.once||n.passive!==s.passive,o=n!==p&&(s===p||i);i&&this.element.removeEventListener(this.name,this,s),o&&this.element.addEventListener(this.name,this,n),this._$AH=n}handleEvent(n){typeof this._$AH=="function"?this._$AH.call(this.options?.host??this.element,n):this._$AH.handleEvent(n)}},Tt=class{constructor(n,e,s){this.element=n,this.type=6,this._$AN=void 0,this._$AM=e,this.options=s}get _$AU(){return this._$AM._$AU}_$AI(n){Q(this,n)}},fn={M:le,P:F,A:ae,C:1,L:hn,R:Et,D:un,V:Q,I:nt,H:J,N:jt,U:Lt,B:Pt,F:Tt},_i=re.litHtmlPolyfillSupport;_i?.(gt,nt),(re.litHtmlVersions??=[]).push("3.3.3");var mn=(t,n,e)=>{let s=e?.renderBefore??n,i=s._$litPart$;if(i===void 0){let o=e?.renderBefore??null;s._$litPart$=i=new nt(n.insertBefore(ft(),o),o,void 0,e??{})}return i._$AI(t),i};var ce=globalThis,O=class extends I{constructor(){super(...arguments),this.renderOptions={host:this},this._$Do=void 0}createRenderRoot(){let n=super.createRenderRoot();return this.renderOptions.renderBefore??=n.firstChild,n}update(n){let e=this.render();this.hasUpdated||(this.renderOptions.isConnected=this.isConnected),super.update(n),this._$Do=mn(e,this.renderRoot,this.renderOptions)}connectedCallback(){super.connectedCallback(),this._$Do?.setConnected(!0)}disconnectedCallback(){super.disconnectedCallback(),this._$Do?.setConnected(!1)}render(){return S}};O._$litElement$=!0,O.finalized=!0,ce.litElementHydrateSupport?.({LitElement:O});var Si=ce.litElementPolyfillSupport;Si?.({LitElement:O});(ce.litElementVersions??=[]).push("4.2.2");var U={ATTRIBUTE:1,CHILD:2,PROPERTY:3,BOOLEAN_ATTRIBUTE:4,EVENT:5,ELEMENT:6},st=t=>(...n)=>({_$litDirective$:t,values:n}),q=class{constructor(n){}get _$AU(){return this._$AM._$AU}_$AT(n,e,s){this._$Ct=n,this._$AM=e,this._$Ci=s}_$AS(n,e){return this.update(n,e)}update(n,e){return this.render(...e)}};var{I:Ri}=fn,gn=t=>t;var bn=t=>t.strings===void 0,xn=()=>document.createComment(""),it=(t,n,e)=>{let s=t._$AA.parentNode,i=n===void 0?t._$AB:n._$AA;if(e===void 0){let o=s.insertBefore(xn(),i),r=s.insertBefore(xn(),i);e=new Ri(o,r,t,t.options)}else{let o=e._$AB.nextSibling,r=e._$AM,l=r!==t;if(l){let a;e._$AQ?.(t),e._$AM=t,e._$AP!==void 0&&(a=t._$AU)!==r._$AU&&e._$AP(a)}if(o!==i||l){let a=e._$AA;for(;a!==o;){let u=gn(a).nextSibling;gn(s).insertBefore(a,i),a=u}}}return e},V=(t,n,e=t)=>(t._$AI(n,e),t),Ei={},ot=(t,n=Ei)=>t._$AH=n,yn=t=>t._$AH,Ot=t=>{t._$AR(),t._$AA.remove()};var w=st(class extends q{constructor(t){if(super(t),t.type!==U.PROPERTY&&t.type!==U.ATTRIBUTE&&t.type!==U.BOOLEAN_ATTRIBUTE)throw Error("The `live` directive is not allowed on child or event bindings");if(!bn(t))throw Error("`live` bindings can only contain a single expression")}render(t){return t}update(t,[n]){if(n===S||n===p)return n;let e=t.element,s=t.name;if(t.type===U.PROPERTY){if(n===e[s])return S}else if(t.type===U.BOOLEAN_ATTRIBUTE){if(!!n===e.hasAttribute(s))return S}else if(t.type===U.ATTRIBUTE&&e.getAttribute(s)===n+"")return S;return ot(t),n}});var kn=st(class extends q{constructor(){super(...arguments),this.key=p}render(t,n){return this.key=t,n}update(t,[n,e]){return n!==this.key&&(ot(t),this.key=n),e}});var wn=(t,n,e)=>{let s=new Map;for(let i=n;i<=e;i++)s.set(t[i],i);return s},Mt=st(class extends q{constructor(t){if(super(t),t.type!==U.CHILD)throw Error("repeat() can only be used in text expressions")}dt(t,n,e){let s;e===void 0?e=n:n!==void 0&&(s=n);let i=[],o=[],r=0;for(let l of t)i[r]=s?s(l,r):r,o[r]=e(l,r),r++;return{values:o,keys:i}}render(t,n,e){return this.dt(t,n,e).values}update(t,[n,e,s]){let i=yn(t),{values:o,keys:r}=this.dt(n,e,s);if(!Array.isArray(i))return this.ut=r,o;let l=this.ut??=[],a=[],u,h,c=0,m=i.length-1,f=0,g=o.length-1;for(;c<=m&&f<=g;)if(i[c]===null)c++;else if(i[m]===null)m--;else if(l[c]===r[f])a[f]=V(i[c],o[f]),c++,f++;else if(l[m]===r[g])a[g]=V(i[m],o[g]),m--,g--;else if(l[c]===r[g])a[g]=V(i[c],o[g]),it(t,a[g+1],i[c]),c++,g--;else if(l[m]===r[f])a[f]=V(i[m],o[f]),it(t,i[c],i[m]),m--,f++;else if(u===void 0&&(u=wn(r,f,g),h=wn(l,c,m)),u.has(l[c]))if(u.has(l[m])){let x=h.get(r[f]),A=x!==void 0?i[x]:null;if(A===null){let $=it(t,i[c]);V($,o[f]),a[f]=$}else a[f]=V(A,o[f]),it(t,i[c],A),i[x]=null;f++}else Ot(i[m]),m--;else Ot(i[c]),c++;for(;f<=g;){let x=it(t,a[g+1]);V(x,o[f]),a[f++]=x}for(;c<=m;){let x=i[c++];x!==null&&Ot(x)}return this.ut=r,ot(t,a),S}});import{api as G,components as ze,gateway as Mo,installed as ti,kitStyles as Co,listKeys as No,navigate as ei,place as Io,subscribe as Fo,times as ni,WaitClock as Uo}from"/m/ui/client.js";var Ct={piece:"list"},Pi=new Set(["open","edit","remove"]);function pe(t){let n=t.replace(/^\/+|\/+$/g,"").split("/");if(n.length===1&&n[0]==="add")return{piece:"add"};if(n.length!==2||!Pi.has(n[0])||n[1]==="")return Ct;let e;try{e=decodeURIComponent(n[1])}catch{return Ct}return{piece:n[0],key:e}}function $n(t){return t.piece==="list"?"":t.piece==="add"?"add":`${t.piece}/${encodeURIComponent(t.key)}`}function vn(t){return`/m/projects/${$n(t)}`}function An(t,n){if(!/^\/m\/projects(\/|$)/.test(n))return null;let e=vn(t);return e===n?null:e}function he(t,n){if(t.some(s=>s.key===n))return n;let e=n.toLowerCase();return t.find(s=>s.key.toLowerCase()===e)?.key??null}function _n(t){return`No project is named ${t}.`}var fe=400,ji="Reading…",me="Projects' page server isn't answering.";function Li(t){return t.said!==null&&(t.status===422||t.status===409)}function Sn(t,n){return t.gone?{state:"gone",line:null,rows:!1,acts:!1}:t.failure!==null?Li(t.failure)?{state:"refused",line:t.failure.said,rows:!1,acts:!1}:{state:"down",line:me,rows:t.value!==null,acts:!1}:t.value===null?{state:"loading",line:n>=fe?ji:null,rows:!1,acts:!1}:{state:t.value.projects.length===0?"empty":"up",line:null,rows:!0,acts:!0}}var Ft="project-facts",Rn="moxi-project-facts";var R=t=>typeof t=="object"&&t!==null&&!Array.isArray(t),xe=t=>[...t].length;function Ti(t){return t.startsWith("/")||/^[A-Za-z]:[\\/]/.test(t)||t.startsWith("\\\\")}var ge=class{constructor(){this.lines=[]}add(n,e){this.lines.push(`${n}: ${e}`)}};function P(t,n,e){return typeof t!="string"?(e.add(n,"not a string"),null):t===""?(e.add(n,"empty"),null):xe(t)>200?(e.add(n,"over 200 characters"),null):t}function It(t,n,e){return t===void 0?null:P(t,n,e)}function Nt(t,n,e){return t===void 0?!1:typeof t!="boolean"?(e.add(n,"not true or false"),!1):t}function En(t,n,e){return t===void 0?null:!Number.isInteger(t)||t<1||t>999?(e.add(n,"not a whole number from 1 to 999"),null):t}function Pn(t,n,e){return t===void 0?null:typeof t!="number"||!Number.isFinite(t)||t<0?(e.add(n,"not epoch seconds"),null):t}function be(t,n,e){if(t===void 0)return[];if(!Array.isArray(t))return e.add(n,"not a list"),[];let s=[];return t.forEach((i,o)=>{let r=P(i,`${n}[${o}]`,e);r!==null&&s.push(r)}),s}function Oi(t,n,e){if(t===void 0)return null;if(!R(t))return e.add(n,"not an object"),null;let s=P(t.one,`${n}.one`,e),i=P(t.many,`${n}.many`,e);return s===null||i===null?null:{one:s,many:i,after_one:It(t.after_one,`${n}.after_one`,e),after_many:It(t.after_many,`${n}.after_many`,e)}}function Mi(t,n,e){if(!R(t))return e.add(n,"not a part"),null;let s=Oi(t.count,`${n}.count`,e),i;return s!==null&&t.text===""?i="":i=P(t.text,`${n}.text`,e),i===null?null:{text:i,heavy:Nt(t.heavy,`${n}.heavy`,e),warn:Nt(t.warn,`${n}.warn`,e),rank:En(t.rank,`${n}.rank`,e),claims:be(t.claims,`${n}.claims`,e),count:s,idle_only:Nt(t.idle_only,`${n}.idle_only`,e)}}function ye(t,n,e){if(t===void 0)return[];if(!Array.isArray(t))return e.add(n,"not a list"),[];if(t.length>8)return e.add(n,"more than 8 parts"),[];let s=[];return t.forEach((i,o)=>{let r=Mi(i,`${n}[${o}]`,e);r!==null&&s.push(r)}),s}function Ci(t,n,e){if(!R(t))return e.add(n,"not a line"),null;let s=ye(t.parts,`${n}.parts`,e);return s.length===0?null:{parts:s,claims:be(t.claims,`${n}.claims`,e),runs:Nt(t.runs,`${n}.runs`,e)}}function Ni(t,n,e){if(t===void 0)return null;if(!R(t))return e.add(n,"not a link"),null;let s=P(t.text,`${n}.text`,e),i=P(t.module,`${n}.module`,e),o="";return t.route!==""&&(o=P(t.route,`${n}.route`,e)),s===null||i===null||o===null?null:{text:s,module:i,route:o}}function Ii(t,n,e){if(!R(t))return e.add(n,"not a section"),null;let s=P(t.label,`${n}.label`,e);if(s===null)return null;if(!Array.isArray(t.lines))return e.add(`${n}.lines`,"not a list"),null;if(t.lines.length>6)return e.add(`${n}.lines`,"more than 6 lines"),null;let i=[];return t.lines.forEach((o,r)=>{let l=Ci(o,`${n}.lines[${r}]`,e);l!==null&&i.push(l)}),i.length===0?null:{label:s,lines:i,rank:En(t.rank,`${n}.rank`,e),link:Ni(t.link,`${n}.link`,e)}}function Fi(t,n,e){if(!R(t))return e.add(n,"not a say"),null;if(typeof t.runs!="boolean")return e.add(`${n}.runs`,"not true or false"),null;if(!t.runs&&t.where!==void 0)return e.add(`${n}.where`,"given with runs false"),null;let s=P(t.state,`${n}.state`,e);if(s===null)return null;let i=t.runs?It(t.where,`${n}.where`,e):null;return{runs:t.runs,state:s,where:i}}function Ui(t,n,e){if(t===void 0)return[];if(!Array.isArray(t))return e.add(n,"not a list"),[];let s=[];return t.forEach((i,o)=>{let r=Ii(i,`${n}[${o}]`,e);r!==null&&s.push(r)}),s}function Di(t,n,e,s){let i=new Map;if(t===void 0)return i;if(!R(t))return s.add(e,"not an object"),i;for(let[o,r]of Object.entries(t)){let l=`${e}[${JSON.stringify(o)}]`;if(!n.has(o)){s.add(l,"no such agent was given for the open project");continue}let a=Fi(r,l,s);a!==null&&i.set(o,a)}return i}var Hi=["sections","agents","stays"];function Ki(t,n,e,s,i){if(!R(t))return i.add(s,"not an object"),null;let o={at:Pn(t.at,`${s}.at`,i),parts:ye(t.parts,`${s}.parts`,i),sections:[],agents:new Map,stays:[]};if(!n){for(let r of Hi)t[r]!==void 0&&i.add(`${s}.${r}`,"given for a project that is not open");return o}return o.sections=Ui(t.sections,`${s}.sections`,i),o.agents=Di(t.agents,e,`${s}.agents`,i),o.stays=be(t.stays,`${s}.stays`,i),o}function qi(t,n,e,s){let i=new Map;if(t===void 0)return i;if(!R(t))return s.add("projects","not an object"),i;let o=new Map(n.map(r=>[r.key,r]));for(let[r,l]of Object.entries(t)){let a=`projects[${JSON.stringify(r)}]`,u=o.get(r);if(u===void 0){s.add(a,"no such project was given");continue}let h=new Set(u.lead===null?u.associated:[u.lead,...u.associated]),c=Ki(l,r===e,h,a,s);c!==null&&i.set(r,c)}return i}function Vi(t,n,e,s){if(!R(t))return s.add(e,"not an object"),null;let i=t.folder;if(typeof i!="string"||!Ti(i))return s.add(`${e}.folder`,"not an absolute path"),null;if(xe(i)>4096)return s.add(`${e}.folder`,"over 4096 characters"),null;let o=null;return n===null?t.at!==void 0&&s.add(`${e}.at`,"given by a report with no activity"):o=Pn(t.at,`${e}.at`,s),{folder:i,at:o,parts:ye(t.parts,`${e}.parts`,s)}}function Bi(t,n,e){if(t===void 0)return[];if(!Array.isArray(t))return e.add("folders","not a list"),[];let s=[],i=new Set;return t.forEach((o,r)=>{let l=`folders[${r}]`,a=Vi(o,n,l,e);if(a!==null){if(i.has(a.folder)){e.add(`${l}.folder`,"listed twice");return}i.add(a.folder),s.push(a)}}),s}function Gi(t,n,e){if(!R(t))return e.add(n,"not an object"),null;if(typeof t.in_turn!="boolean")return e.add(`${n}.in_turn`,"not true or false"),null;let s=P(t.state,`${n}.state`,e);return s===null?null:{in_turn:t.in_turn,state:s}}function Wi(t,n){let e=new Map;if(t===void 0)return e;if(!R(t))return n.add("live","not an object"),e;let s=Object.entries(t);if(s.length>100)return n.add("live","more than 100 sessions"),e;for(let[i,o]of s){let r=`live[${JSON.stringify(i)}]`;if(i===""||xe(i)>200){n.add(r,"not a claim of 1 to 200 characters");continue}let l=Gi(o,r,n);l!==null&&e.set(i,l)}return e}function zi(t,n){return Number.isInteger(t)&&t>=0&&t<=999?t:(n.add("order","not a whole number from 0 to 999; read as 500"),500)}function Xi(t,n){return t===void 0?null:t==="all"||t==="window"?t:(n.add("activity","not all or window"),null)}function Yi(t,n){return t===void 0?0:!Number.isInteger(t)||t<0?(n.add("more_folders","not a whole number from 0"),0):t}function jn(t,n,e){let s=new ge;if(t==null)return{report:null,refused:[]};if(!R(t))return s.add("report","not an object"),{report:null,refused:s.lines};if(t.version!==1)return s.add("version","not 1"),{report:null,refused:s.lines};let i=Xi(t.activity,s);return{report:{order:zi(t.order,s),activity:i,gathers:It(t.gathers,"gathers",s),projects:qi(t.projects,n,e,s),folders:Bi(t.folders,i,s),more_folders:Yi(t.more_folders,s),live:Wi(t.live,s)},refused:s.lines}}var M="moxi-projects-changed";var Qi=new Set(["git","dir","refuse"]),v=t=>typeof t=="object"&&t!==null&&!Array.isArray(t),k=t=>typeof t=="string",j=t=>t===null||k(t),Ji=t=>Number.isInteger(t),D=t=>Array.isArray(t)&&t.every(k),ke=(t,n)=>Array.isArray(t)&&t.every(n);function we(t){return v(t)&&k(t.key)&&k(t.root)&&k(t.kind)&&j(t.lead)&&D(t.associated)&&D(t.agents)&&j(t.notes_root)&&k(t.created)}function Zi(t){return v(t)&&k(t.name)&&k(t.doc)&&k(t.module)&&k(t.mint)&&Qi.has(t.mint)}function to(t){return v(t)&&k(t.module)&&k(t.reason)}var $e=t=>({key:t.key,root:t.root,kind:t.kind,lead:t.lead,associated:[...t.associated],agents:[...t.agents],notes_root:t.notes_root,created:t.created});var eo=t=>t===null||typeof t=="boolean";function Ln(t){if(!v(t)||!Array.isArray(t.projects)||!j(t.home)||typeof t.notes_installed!="boolean")return null;let n=[];for(let e of t.projects){if(!v(e)||!we(e)||!eo(e.exists))return null;n.push({...$e(e),exists:e.exists})}return{projects:n,home:t.home,notes_installed:t.notes_installed}}function Tn(t){return!v(t)||!we(t.project)?null:{project:$e(t.project)}}var no=/^[A-Za-z0-9][A-Za-z0-9-]{0,38}\/[A-Za-z0-9._-]{1,100}$/;function On(t){return!v(t)||!j(t.github)||t.github!==null&&(!no.test(t.github)||/^[^/]*\/\.\.?$/.test(t.github))?null:{github:t.github}}function Mn(t){return!v(t)||!ke(t.found,Zi)||!ke(t.broken,to)?null:{found:t.found.map(({name:n,doc:e,module:s,mint:i})=>({name:n,doc:e,module:s,mint:i})),broken:t.broken.map(({module:n,reason:e})=>({module:n,reason:e}))}}function Ut(t){return!v(t)||!k(t.store)||!j(t.git)||!j(t.note)?null:{store:t.store,git:t.git,note:t.note}}function so(t){return!v(t)||!we(t.project)||!D(t.notes)?null:{project:$e(t.project),notes:[...t.notes]}}function bt(t){let n=so(t);return n===null||!v(t)||!D(t.warnings)||!D(t.asked)?null:{...n,warnings:[...t.warnings],asked:[...t.asked]}}function io(t){return v(t)&&k(t.module)&&k(t.key)&&k(t.text)&&D(t.choices)&&j(t.suggested)&&j(t.preset)&&k(t.later)&&(t.after===null||D(t.after)&&t.after.length===2)}function Cn(t){return!v(t)||!ke(t.questions,io)?null:t.questions.map(n=>({...n,choices:[...n.choices],after:n.after===null?null:[n.after[0],n.after[1]]}))}function ve(t){return!v(t)||!k(t.job)||!k(t.project)||!k(t.created)||t.state!=="removed"&&t.state!=="refused"||!k(t.key)||!j(t.reason)||!j(t.fix)||!D(t.sentences)||t.exit_code!==null&&!Ji(t.exit_code)||t.warnings!==void 0&&!D(t.warnings)?null:{job:t.job,project:t.project,created:t.created,state:t.state,key:t.key,reason:t.reason,fix:t.fix,sentences:[...t.sentences],exit_code:t.exit_code,warnings:[...t.warnings??[]]}}function Nn(t){if(!v(t)||!k(t.key)||!Array.isArray(t.refusals))return null;let n=[];for(let e of t.refusals){if(!v(e)||!k(e.module)||!k(e.sentence)||!j(e.fix))return null;n.push({module:e.module,sentence:e.sentence,fix:e.fix})}return{key:t.key,refusals:n}}function Ae(t){if(!v(t))return null;for(let n of["refused","conflict","error"]){let e=t[n];if(k(e)&&e!=="")return e}return null}function oo(t){return t===0?"no answer from the shell":t===200?"projects' page server sent an answer that can't be read":`projects' page server answered ${t}`}var ro=t=>new Promise(n=>setTimeout(n,t)),xt=class{constructor(n,e,s,{wait:i=ro}={}){this.value=null;this.failure=null;this.gone=!1;this.loading=!0;this.reading=!1;this.#l=null;this.#d=!1;this.#s=!1;this.#t=n,this.#e=e,this.#n=s,this.#i=i}#t;#e;#n;#i;#l;#d;#s;close(){this.#s=!0}refresh(){return this.#l?(this.#d=!0,this.#l):(this.reading=!0,this.#l=(async()=>{try{do this.#d=!1,await this.#r();while(this.#d&&!this.#s)}finally{this.#l=null,this.reading=!1,this.#s||this.#n()}})(),this.#l)}async#r(){let n=await this.#t();for(let s=0;n.status===503&&s<3&&!this.#s;s+=1){if(await this.#i(1e3),this.#s)return;n=await this.#t()}if(this.#s)return;this.loading=!1;let e=n.status===200?this.#e(n.data):null;e!==null?(this.value=e,this.failure=null,this.gone=!1):n.status===404?(this.gone=!0,this.failure=null):this.failure={status:n.status,why:oo(n.status),said:Ae(n.data)}}};function H(t){return t.map((n,e)=>({report:n,index:e})).sort((n,e)=>n.report.order-e.report.order||n.index-e.index).map(({report:n})=>n)}function Dt(t,n,e){let s=new Set,i=o=>{for(let r of o)s.add(r)};for(let o of t){if(o.order>=e)continue;let r=o.projects.get(n);if(r!==void 0){for(let l of r.parts)i(l.claims);for(let l of r.sections)for(let a of l.lines){i(a.claims);for(let u of a.parts)i(u.claims)}}}return s}function yt(t,n,{afterLines:e=!1}={}){if(t.count===null)return t.text;let s=new Set(t.claims.filter(u=>!n.has(u))).size;if(s===0)return null;let{one:i,many:o,after_one:r,after_many:l}=t.count;return`${s} ${s===1?e?r??i:i:e?l??o:o}`}function In(t){let n=new Map;for(let s of H(t))for(let[i,o]of s.live)n.has(i)?n.get(i)?.in_turn!==o.in_turn&&n.set(i,null):n.set(i,o);let e=new Map;for(let[s,i]of n)i!==null&&i.in_turn&&e.set(s,i.state);return e}function Fn(t,n,e,s,i){if(!t.runs||t.claims.length!==1)return null;let o=t.claims[0],r=i.get(o);if(r===void 0)return null;let l=0;for(let a of e)for(let u of a.projects.get(s)?.sections??[])for(let h of u.lines)h.claims.includes(o)&&(l+=1);if(l!==1)return null;for(let[a,u]of n.projects)if(a!==s&&u.parts.some(h=>h.claims.includes(o)))return null;return r}function Ht(t,n,e){return`last active ${e.near(t,{now:n,words:!0})}`}function lo(t){return/^[A-Za-z]:/.test(t)||t.startsWith("\\\\")}function _(t,n){if(n===null||n==="")return t;let e=lo(n),s=e?/[\\/]+$/:/\/+$/,i=n.replace(s,"");if(i==="")return t;let o=(a,u)=>e?a.toLowerCase()===u.toLowerCase():a===u;if(t.length<i.length||!o(t.slice(0,i.length),i))return t;let r=t.slice(i.length);if(r===""||(e?/^[\\/]+$/:/^\/+$/).test(r))return"~";let l=r[0];return l!=="/"&&!(e&&l==="\\")?t:`~${r}`}function _e(t){return t==="project"?null:t==="agent"?"agent's home":t}function K(t){return t==="project"?"code project":_e(t)}function Kt(t){return t==="project"?"a code project":t==="agent"?"an agent's home":t}var Un="Its folder doesn't exist",Dn="point it at where the folder went, or remove it",ao=30,Hn="not used yet",C=" · ",qn=[{key:"project",label:"Project"},{key:"folder",label:"Folder"},{key:"kind",label:"Kind"},{key:"status",label:"Status"},{key:"active",label:"Last active",numeric:!0},{key:"act",label:""}];function uo(t,n){let e=null;for(let s of t){let i=s.projects.get(n)?.at??null;i!==null&&(e===null||i>e)&&(e=i)}return e}function Vn(t){return t.some(n=>n.activity==="all")}function co(t){return t.some(n=>[...n.projects.values()].some(e=>e.at!==null))}function po(t,n){let e=[];for(let s of H(t)){let i=s.projects.get(n);if(i===void 0||i.parts.length===0)continue;let o=Dt(t,n,s.order);for(let r of i.parts){let l=yt(r,o);l!==null&&e.push({text:l,heavy:r.heavy,warn:r.warn,rank:r.rank})}}return e}var Kn=t=>t.map((n,e)=>({part:n,index:e})).sort((n,e)=>n.part.rank-e.part.rank||n.index-e.index).map(({part:n})=>n),Se=t=>t.length===0?null:t.join(C);function Bn(t,n){let{reports:e,home:s,open:i,now:o,times:r}=n,l=_e(t.kind),a=_(t.root,s),u=uo(e,t.key),h=null;u!==null?h=Ht(u,o,r):Vn(e)&&(h=Hn);let c=t.exists===!1,m=po(e,t.key),f=m.filter(y=>y.heavy),g=m.filter(y=>!y.heavy),x=[...Kn(f.filter(y=>y.rank!==null)),...f.filter(y=>y.rank===null)],A=[...Kn(g.filter(y=>y.rank!==null)),...g.filter(y=>y.rank===null&&y.warn)],$=g.filter(y=>y.rank===null&&!y.warn),E=m.flatMap(y=>y.rank===null?[]:[y.rank]);c&&E.push(ao);let dt=f.some(y=>y.rank!==null),L=E.length===0?null:Math.min(...E),W=c?Un:Se(x.map(y=>y.text)),vt=c?Dn:null,b=Se([...c?x:[],...A].map(y=>y.text)),T=Se($.map(y=>y.text)),hi=c||dt?"failed":L!==null?"yours":h===Hn?"off":"idle",fi=c||L!==null,Ye=c?`${Un}${C}${Dn}`:dt&&W!==null?W:null,mi=c||Ye!==null?null:W;return{key:t.key,name:t.key,root:a,kind:K(t.kind),where:l===null?a:`${a}${C}${l}`,fact:h,act:i===t.key?"Close":"Open",mark:hi,need:fi,note:Ye,statusLead:mi,statusRest:b,statusTail:T,lead:W,leadMore:vt,rest:b,tail:T,changeFolder:c,missing:c,rank:L,at:u}}function Gn(t,n,e){let s=t.map(l=>Bn(l,e)),i=s.filter(l=>l.missing).length,o=s.filter(l=>!l.missing&&l.rank!==null).length,r=n.shownOf!==null?n.rows.length+n.earlier.length:t.length;return{countN:r,countWord:r===1?"project":"projects",count:n.count,missing:i,attention:o,earlier:n.earlier.length}}function Ee(t){return t.state==="down"?{state:"down",summary:t.line??me,cause:null}:t.state==="refused"?{state:"refused",summary:t.line??"Projects' store couldn't be read.",cause:null}:t.state==="gone"?{state:"gone",summary:"Projects is no longer installed.",cause:null}:null}var ho=12,fo=30,Pe=3e3,mo=86400;function qt(t){return`${t} ${t===1?"project":"projects"}`}function rt(t,n){let e=t.toLowerCase().localeCompare(n.toLowerCase(),"en");return e!==0?e:t<n?-1:t>n?1:0}function Wn(t,n,e){return n<t&&e<Pe}var Re=t=>t.rank!==null;function go(t,{active:n,held:e}){let s=[...t].sort((r,l)=>rt(r.key,l.key));if(!n||e)return s;let i=(r,l)=>r.at!==null&&l.at!==null&&r.at!==l.at?l.at-r.at:r.at===null!=(l.at===null)?r.at===null?1:-1:rt(r.key,l.key);return[...s.filter(Re).sort((r,l)=>r.rank-l.rank||i(r,l)),...s.filter(r=>!Re(r)).sort(i)]}function xo(t,n,e){let s=n===null?-1:e.indexOf(n),i=t.findIndex(l=>l.key===n);if(s<0||i<0)return[...t];let o=t.filter(l=>l.key!==n),r=Math.min(s,o.length);return[...o.slice(0,r),t[i],...o.slice(r)]}function bo(t,n,e){let s=e.trim().toLowerCase();return s===""||t.key.toLowerCase().includes(s)||n.toLowerCase().includes(s)}function zn(t,n,e){let{reports:s,home:i,open:o,now:r,times:l}=n,a=t.map(b=>({project:b,row:Bn(b,n)})),u=t.length>ho,h=[...new Set(t.map(b=>b.kind))].sort(rt),c=u&&h.length>1?h:[],m=c.length>0&&e.kind!==null?e.kind:null,f=u?e.find.trim():"",g=a.filter(({project:b,row:T})=>(m===null||b.kind===m)&&bo(T,_(b.root,i),f)).map(({row:b})=>b),x=xo(go(g,{active:co(s),held:e.held}),o,e.previous),A=u&&f===""&&!e.held&&Vn(s),$=r-fo*mo,E=b=>A&&!Re(b)&&b.key!==o&&(b.at===null||b.at<$),dt=x.filter(b=>!E(b)),L=[...x.filter(E)].sort((b,T)=>b.at!==null&&T.at!==null?T.at-b.at||rt(b.key,T.key):b.at===null&&T.at===null?rt(b.key,T.key):b.at===null?1:-1),W=null;if(L.length>0){let b=L[0].at;W=b===null?qt(L.length):`${qt(L.length)} not used since ${l.date(b,{now:r,words:!0})}`}let vt=m!==null||f!=="";return{rows:dt,earlier:L,earlierLine:W,long:u,kinds:c,count:qt(vt?g.length:t.length),shownOf:vt?`${g.length} of ${qt(t.length)}`:null,order:[...dt,...L].map(b=>b.key)}}function Xn(t,n){let e=typeof t=="object"&&t!==null?t.modules:null;if(!Array.isArray(e))return[];let s=new Map,i=new Set;for(let o of e){if(typeof o!="object"||o===null)continue;let{name:r,state:l}=o;typeof r!="string"||r===""||(s.set(r,(s.get(r)??0)+1),l==="present"&&i.add(r))}return[...i].filter(o=>s.get(o)===1&&n(o)).sort()}function je(t){let n=typeof t=="object"&&t!==null?t.modules:null,e=new Set;if(!Array.isArray(n))return e;for(let s of n){if(typeof s!="object"||s===null)continue;let{name:i,state:o}=s;typeof i=="string"&&i!==""&&o==="present"&&e.add(i)}return e}function Yn(t){return t.map(({key:n,root:e,lead:s,associated:i})=>({key:n,root:e,lead:s,associated:[...i]}))}var Vt=class{#t=new Map;#e=new Map;#n=new Set;#i=!1;#l;#d;#s;constructor(n,e,s){this.#l=n,this.#d=e,this.#s=s}heard(n,e,s,i){let o=jn(e,s,i);o.refused.length>0&&!this.#n.has(n)&&(this.#n.add(n),this.#s(n,o.refused)),this.#e.set(n,o.report),this.#r()}forget(n){let e=this.#e.delete(n);(this.#t.delete(n)||e)&&this.#r()}get reported(){return this.#t.size}has(n){return this.#t.has(n)}reports(){return[...this.#t].sort(([n],[e])=>n<e?-1:n>e?1:0).flatMap(([,n])=>n===null?[]:[n])}#r(){this.#i||(this.#i=!0,this.#l(()=>{this.#i=!1;for(let[n,e]of this.#e)this.#t.set(n,e);this.#e.clear(),this.#d()}))}},kt=class{#t;#e=!0;constructor(n){this.#t=n}held(n,e,s){return this.#e&&!Wn(n??1/0,e,s-this.#t)&&(this.#e=!1),this.#e}};var Qn="project";function Zn(t){return`box/project/${encodeURIComponent(t)}`}var yo="Moxi keeps the project's name and settings. Point it at where the folder went, or remove the project.",lt=(...t)=>({parts:t.map(n=>({text:n,heavy:!1})),dim:!1});function wt(t){return t.length<=1?t.join(""):`${t.slice(0,-1).join(", ")} and ${t[t.length-1]}`}function ko(t,n,e){let s=[];for(let o of H(t)){let r=o.projects.get(n)?.agents.get(e);r!==void 0&&s.push(r)}if(s.length===0||s.some(o=>o.runs!==s[0].runs))return null;let i=s[0].runs?s.find(o=>o.where!==null)?.where??null:null;return i===null?s[0].state:`${s[0].state} ${i}`}function wo(t,n){let e=[];if(t.lead!==null){e.push(`${t.lead} leads`);let i=ko(n,t.key,t.lead);i!==null&&e.push(i)}let s=t.associated;return s.length>0&&e.push(`${wt(s)} ${s.length===1?"also works here":"also work here"}`),e.length===0?{...lt("no lead"),dim:!0}:lt(...e)}function $o(t,n){let e=_(t.root,n);return t.exists===!1?{label:"Folder",link:null,changeFolder:!0,lines:[{parts:[{text:`${e} doesn't exist`,heavy:!0}],dim:!1},{...lt(yo),dim:!0}]}:{label:"Folder",lines:[lt(e,Kt(t.kind))],link:null,changeFolder:!1}}function vo(t){return t==null?null:{label:"GitHub",lines:[lt(t)],link:null,changeFolder:!1,href:`https://github.com/${t}`}}function Ao(t,n,e){let s=new Map,i=In(t),o=0;for(let r of H(t)){let l=r.projects.get(n);if(l===void 0)continue;let a=Dt(t,n,r.order);for(let u of l.sections){let h=s.get(u.label);h===void 0&&(h={label:u.label,rank:null,order:r.order,seq:o++,lines:[],link:null},s.set(u.label,h)),u.rank!==null&&(h.rank===null||u.rank<h.rank)&&(h.rank=u.rank),h.link===null&&u.link!==null&&e.has(u.link.module)&&(h.link=u.link);for(let c of u.lines){let m=[],f=Fn(c,r,t,n,i),g=!0;for(let $ of c.parts){if(f!==null&&$.idle_only)continue;let E=yt($,a,{afterLines:h.lines.length>0});E!==null&&(m.push({text:E,heavy:$.heavy}),g&&=$.count!==null)}if(f!==null&&m.length>0&&(m.push({text:f,heavy:!1}),g=!1),m.length===0)continue;let x=h.lines.at(-1),A=g&&x!==void 0||x?.parts[0].heavy===!0;h.lines.push({parts:m,dim:A})}}}return[...s.values()].filter(r=>r.lines.length>0)}function ts(t,n){let{home:e,notesInstalled:s,reports:i,installed:o,github:r}=n,l=Ao(i,t.key,o),a=f=>({label:f.label,lines:f.lines,link:f.link,changeFolder:!1}),u=l.filter(f=>f.rank!==null).sort((f,g)=>f.rank-g.rank||f.order-g.order||f.seq-g.seq),h=l.filter(f=>f.rank===null).sort((f,g)=>f.order-g.order||f.seq-g.seq),c=vo(r),m=[...u.map(a),$o(t,e),...c===null?[]:[c],{label:"Agents",lines:[wo(t,i)],link:null,changeFolder:!1},...h.map(a)];return s&&t.notes_root!==null&&m.push({label:"Notes",lines:[lt(_(t.notes_root,e))],link:null,changeFolder:!1}),m}var Te="the project's entry in Moxi: its name and its kind. Other pages stop grouping by it.";function es(t,n){let{home:e,notesInstalled:s,reports:i}=n,o=_(t.root,e),r=[];t.exists!==!1&&r.push(`the folder ${o} and every file in it`),s&&t.notes_root!==null&&r.push(`the notes in ${_(t.notes_root,e)}`);for(let l of H(i))r.push(...l.projects.get(t.key)?.stays??[]);return{title:`Remove ${t.key} from Moxi?`,goes:Te,stays:r,foot:`Nothing on disk is deleted. Adding ${o} again under the same name puts it back.`}}var ns=t=>`${t} can't be removed yet`,ss="Nothing was changed.";function is(t,n,e){return n.map(s=>{if(s.module==="projects"&&t.associated.length>0){let o=t.associated.length>1;return{label:"Agents",page:null,edit:!0,lines:[`${wt(t.associated)} ${o?"also work here":"also works here"}. Take ${o?"them":"it"} off the project first.`]}}let i=e(s.module);return{label:i??s.module,page:i===null?null:s.module,edit:!1,lines:s.fix===null?[s.sentence]:[s.sentence,s.fix]}})}var os=t=>`${t} was removed from Moxi. Nothing on disk was deleted.`,rs="It may have been removed.";function ls(){let t=new Uint8Array(16);return crypto.getRandomValues(t),[...t].map(n=>n.toString(16).padStart(2,"0")).join("")}function Oe(t){return t.state==="removed"?{outcome:"removed",warnings:[...t.warnings]}:{outcome:"held",reason:t.reason??""}}function as(t,{notesInstalled:n}){let e={key:t.key,root:t.root,kind:t.kind};return t.lead!==null&&(e.lead=t.lead),n&&t.notes_root!==null&&(e.notes_root=t.notes_root),e}function ds(t,n){return n===null?0:t.indexOf(n)+1}function us(t){let n=[];for(let s of H(t))s.gathers!==null&&!n.includes(s.gathers)&&n.push(s.gathers);let e="A project is a folder with a short name.";return n.length===0?e:`${e} Its ${wt(n)} are then gathered under that name.`}var cs="No projects yet.",Le=5,Jn=t=>`${t} more ${t===1?"folder":"folders"}`;function ps(t){let n=t.folder.split(/[\\/]+/).filter(e=>e!=="");return{mode:"add",folder:t.name,name:n.length===0?"":n[n.length-1]}}function hs(t,{home:n,now:e,hasProjects:s,showAll:i,roots:o,times:r}){let l=new Set(o),a=new Map,u=0;for(let f of H(t)){f.activity!==null&&(u=Math.max(u,f.more_folders));for(let g of f.folders){let x=a.get(g.folder);x===void 0&&(x={at:null,texts:[]},a.set(g.folder,x)),g.at!==null&&(x.at===null||g.at>x.at)&&(x.at=g.at);for(let A of g.parts){let $=yt(A,new Set);$!==null&&x.texts.push($)}}}let h=[];for(let[f,g]of a)g.at===null||l.has(f)||h.push({folder:f,name:_(f,n),where:g.texts.length===0?null:g.texts.join(C),fact:Ht(g.at,e,r),at:g.at});if(h.length===0)return null;h.sort((f,g)=>g.at-f.at||(f.folder<g.folder?-1:f.folder>g.folder?1:0));let c=s?"Not a project":"Worked in this week";if(i||h.length<=Le)return{label:c,rows:h,more:u>0?Jn(u):null,canShow:!1};let m=h.length-Le;return{label:c,rows:h.slice(0,Le),more:Jn(m+u),canShow:!0}}import{api as et,readLater as Js}from"/m/ui/client.js";var Bt="project";function xs(t,n){let e=(t?.found??[]).map(s=>s.name);return n&&e.includes(n)?n:e.includes(Bt)?Bt:e[0]??null}function bs(t,n){return t?.found.find(e=>e.name===n)??null}function Me(t){return(t?.broken??[]).map(({module:n,reason:e})=>`${n}: ${e}`)}var fs="No answer came back, so projects may have acted; the list has been read again.";var ms="projects' page server didn't get the request; nothing was done.";function gs(t){if(typeof t!="object"||t===null)return null;let n=t.error;return typeof n=="string"?n:null}function B(t,n,e){if(t===200){let s=e(n);return s!==null?{outcome:"done",value:s}:{outcome:"unknown",text:fs}}if(t>=400&&t<500)return{outcome:"refused",code:t,text:Ae(n)??`projects' page server refused it (${t})`};if(t===503)return gs(n)==="stopping"?{outcome:"refused",code:t,text:ms}:{outcome:"refused",code:t,text:"projects' page server was too busy to take it; try again"};if(t===502){let s=gs(n);if(s==="start"||s==="unreachable")return{outcome:"refused",code:t,text:ms}}return{outcome:"unknown",text:fs}}function at(t){return`Warning: ${t}`}function Gt(t){return`Not asked: ${t}`}function _o(t){return{value:t,label:`${K(t)} (no installed module declares it)`}}function ys(t,n){let e=(t?.found??[]).map(s=>({value:s.name,label:K(s.name)}));return e.some(s=>s.value===n)||e.push(_o(n)),e}var Ne=250,So=t=>typeof t=="object"&&t!==null&&!Array.isArray(t),Ce=t=>t===null||typeof t=="string",Wt=t=>t===null||typeof t=="boolean",Ro=new Set(["root","inside","worktree",null]);function ws(t){return!So(t)||!Ce(t.path)||!Wt(t.exists)||!Wt(t.has_git)||!Wt(t.is_empty)||!Ce(t.project)||!Ro.has(t.how)||!Ce(t.key)||!Wt(t.taken)?null:{path:t.path,exists:t.exists,has_git:t.has_git,is_empty:t.is_empty,project:t.project,how:t.how,key:t.key,taken:t.taken}}function $s(t){return`api/folder?path=${encodeURIComponent(t)}`}function Yt(t,n){return t!==null&&t.typed===n?t.answer:null}function vs(t){if(t.path===null)return"";let n=[];t.exists===!0?(n.push("The folder exists."),t.has_git===!0&&n.push("It is a git repository.")):t.exists===!1&&n.push("No folder there yet.");let e=t.project;return e!==null&&(t.how==="root"?n.push(`That folder is ${e}'s already.`):t.how==="inside"?n.push(`Inside ${e}, a project already.`):t.how==="worktree"&&n.push(`A worktree of ${e}, a project already.`)),n.join(" ")}function Eo(t,n){let e=bs(t,n)?.mint;return e==="git"?"Create the folder and run git init":e==="dir"?"Create the folder":null}function Qt(t,n,e){return t!==null&&t.path!==null&&t.exists===!1?Eo(n,e):null}var As="Filled from the folder. Change it now if you like: it can't be changed later.",_s="That name is taken.";function Ss(t,n){let e=t.trim().toLowerCase();return e!==""&&n.some(s=>s.key.toLowerCase()===e)}function Jt({folder:t="",name:n=""}={}){return{folder:t,name:n,named:!1,kind:Bt,lead:"",notesRoot:"",create:!1}}function Rs(t,n){return t.named?t:{...t,name:n.key??""}}function Es(t,n){return{...t,name:n,named:n!==""}}function Ps(t,{notesInstalled:n}){let e=t.lead.trim(),s=[Kt(t.kind),e===""?"no lead":`${e} leads`];return n&&t.notesRoot.trim()!==""&&s.push(`notes in ${t.notesRoot.trim()}`),s.join(" · ")}function js(t,{notesInstalled:n,canCreate:e,answers:s=[]}){let i={key:t.name.trim()};return t.folder!==""&&(i.root=t.folder),t.kind!==""&&(i.kind=t.kind),t.lead.trim()!==""&&(i.lead=t.lead.trim()),n&&t.notesRoot!==""&&(i.notes_root=t.notesRoot),e&&t.create&&(i.create=!0),s.length>0&&(i.answers=[...s]),i}function Ie(t,{canCreate:n=!1}={}){if(t.folder.trim()==="")return null;let e=`api/questions?path=${encodeURIComponent(t.folder)}`;return t.kind!==""&&(e+=`&kind=${encodeURIComponent(t.kind)}`),t.name.trim()!==""&&(e+=`&key=${encodeURIComponent(t.name.trim())}`),t.lead.trim()!==""&&(e+=`&lead=${encodeURIComponent(t.lead.trim())}`),t.changed!==void 0?e+=`&changed=${encodeURIComponent(t.changed.join(","))}`:n&&t.create&&(e+="&create=true"),e}function Z(t){return`${t.module}.${t.key}`}function zt(t,n){return n[Z(t)]??t.suggested??""}function Ls(t,n){let e=new Map,s=[];for(let i of t)i.after!==null&&e.get(`${i.module}.${i.after[0]}`)!==i.after[1]||(e.set(Z(i),i.preset??zt(i,n)),i.preset===null&&s.push(i));return s}function Po(t,n){return Ls(t,n).filter(e=>e.choices.length===0||zt(e,n)!=="").map(e=>`${Z(e)}=${zt(e,n)}`)}var Xt=class{#t=null;#e=0;#n=!0;#i=!1;#l=null;#d=()=>{};#s=[];#r={};#f;#a;#u;constructor(n,e,s){this.#f=n,this.#a=e,this.#u=s}change(n){if(n===this.#t)return;this.#d(),this.#t=n;let e=++this.#e;this.#n=n===null,this.#i=!1,this.#l=null,n===null?(this.#s=[],this.#r={}):this.#d=this.#a(()=>this.#o(n,e),Ne)}#o(n,e){return this.#l===null&&(this.#d(),this.#l=this.#c(n,e)),this.#l}async#c(n,e){let s=null;try{let o=await this.#f(n);o.status===200&&(s=Cn(o.data))}catch{}if(e!==this.#e)return;let i=new Map(this.#s.map(o=>[Z(o),o]));this.#s=s??[],this.#r=Object.fromEntries(this.#s.flatMap(o=>{let r=Z(o),l=i.get(r),a=this.#r[r];return l!==void 0&&l.text===o.text&&l.suggested===o.suggested&&l.choices.length===o.choices.length&&l.choices.every((h,c)=>h===o.choices[c])&&a!==void 0?[[r,a]]:[]})),this.#n=!0,this.#u()}get fields(){return this.#n?Ls(this.#s,this.#r):[]}answer(n){return zt(n,this.#r)}pick(n,e){let s=this.fields;this.#r={...this.#r,[n]:e},this.fields.some(o=>!s.includes(o))&&(this.#i=!1)}rendered(){this.#i=this.#n}snapshot(){return{version:this.#e,answers:this.#i?Po(this.#s,this.#r):null}}async press(n,e=this.snapshot()){this.change(n);let s=this.#e;return n!==null&&!this.#n&&await this.#o(n,s),s!==this.#e?{action:"stale"}:e.version===s&&e.answers!==null?{action:"send",answers:e.answers}:this.fields.length>0?{action:"show"}:{action:"send",answers:[]}}},Fe="It may have been added.";function Ts(t,n){if(t.outcome==="done"){let{project:e,notes:s,warnings:i,asked:o}=t.value;return{outcome:"done",lines:[`Added ${e.key} at ${_(e.root,n)}.`,...s,...i.map(at),...o.map(Gt)]}}return t.outcome==="refused"?{outcome:"refused",lines:[t.text]}:{outcome:"unknown",lines:[Fe]}}var Os="The name stays as it is: everything filed under this project is filed by its name.",Ms="This project has changed since you opened it.",Ue="It may have been saved.";function De(t,n){return{base:t,folder:_(t.root,n),kind:t.kind,lead:t.lead??"",notesRoot:t.notes_root===null?"":_(t.notes_root,n),off:[],added:[],agent:"",stale:!1}}function Cs(t){let n=new Set(t.off);return[...t.base.associated.filter(e=>!n.has(e)),...t.added]}function Ns(t,n){return t.added.includes(n)?{...t,added:t.added.filter(e=>e!==n)}:t.off.includes(n)?t:{...t,off:[...t.off,n]}}function Zt(t){let n=t.agent.trim();return n===""?t:t.off.includes(n)?{...t,off:t.off.filter(e=>e!==n),agent:""}:t.base.associated.includes(n)||t.added.includes(n)?{...t,agent:""}:{...t,added:[...t.added,n],agent:""}}function ks(t,n,e){return t!==""&&t!==n&&t!==_(n,e)}function He(t,{home:n,notesInstalled:e}){let s=t.base,i={key:s.key},o=[];ks(t.folder,s.root,n)&&(i.root=t.folder,o.push("the folder")),t.kind!==""&&t.kind!==s.kind&&(i.kind=t.kind,o.push("the kind"));let r=t.lead.trim();return r!==(s.lead??"")&&(r===""?i.no_lead=!0:i.lead=r,o.push("the lead")),e&&(t.notesRoot===""&&s.notes_root!==null?(i.no_notes_root=!0,o.push("the notes folder")):(s.notes_root===null?t.notesRoot!=="":ks(t.notesRoot,s.notes_root,n))&&(i.notes_root=t.notesRoot,o.push("the notes folder"))),o.length>0?{body:i,parts:o}:null}function Ke(t,{home:n,notesInstalled:e}){let s=Zt(t),i=t.base.key,o=s.off.filter(l=>t.base.associated.includes(l)).map(l=>({route:"api/agents-remove",body:{key:i,name:l},parts:[`${l} taken off`]})),r=He(t,{home:n,notesInstalled:e});r!==null&&o.push({route:"api/set",...r});for(let l of s.added.filter(a=>!t.base.associated.includes(a)))o.push({route:"api/agents-add",body:{key:i,name:l},parts:[`${l} added`]});return o}function qe(t,{home:n,notesInstalled:e}){return Ke(t,{home:n,notesInstalled:e}).length>0}function jo(t,n){return t.root===n.root&&t.kind===n.kind&&t.lead===n.lead&&t.notes_root===n.notes_root&&t.associated.join(`
`)===n.associated.join(`
`)}function Is(t,n,{home:e,notesInstalled:s}){return qe(t,{home:e,notesInstalled:s})?{...t,stale:!jo(n,t.base)}:De(n,e)}function te(t,n){return t.length===0?n:`Saved ${wt(t)}. Not saved: ${n}`}var Fs="What its agents are told about",Us="Each of these adds a few lines when an agent starts here.",Ds="It counts from an agent's next start.",Hs="An agent you start without Moxi's launcher is still told about all of them.",Ks="Which packages its agents are told about couldn't be read right now.",qs="the list of what its agents are told about couldn't be read again, so it wasn't written; try Save again";var tt=t=>typeof t=="string";function Vs(t){if(typeof t!="object"||t===null)return null;let{packages:n,changeable:e,note:s,left_out:i}=t;if(!Array.isArray(n)||typeof e!="boolean"||!(s===null||tt(s))||i!==void 0&&!(Array.isArray(i)&&i.every(tt)))return null;let o=[];for(let r of n){if(typeof r!="object"||r===null)return null;let{name:l,short_summary:a,summary:u,ticked:h}=r;if(!tt(l)||!tt(a)||!tt(u)||typeof h!="boolean")return null;o.push({name:l,short_summary:a,summary:u,ticked:h})}return{packages:o,changeable:e,note:s,left_out:[...i??[]]}}function Bs(t){if(typeof t!="object"||t===null)return null;let{key:n,left_out:e}=t;return!tt(n)||!Array.isArray(e)||!e.every(tt)?null:{key:n,left_out:[...e]}}function Gs(t){return t.short_summary||t.summary}function Ve(t,n=new Set){return(t?.packages??[]).filter(e=>!n.has(e.name))}function Ws(t){return new Map((t?.packages??[]).map(n=>[n.name,n.ticked]))}function zs(t,n,e){if(t===null||n===null)return null;let s=new Map(n.packages.filter(o=>e.has(o.name)&&e.get(o.name)!==o.ticked).map(o=>[o.name,e.get(o.name)===!1]));return[...new Set([...t.packages.map(o=>o.name),...t.left_out,...s.keys()])].filter(o=>s.get(o)??t.left_out.includes(o))}function Xs(t,n){return(t?.packages??[]).some(e=>n.get(e.name)!==e.ticked)}var Ys=N`
  .pk { display: grid; gap: 8px; min-width: 0; }
  .pk .pkh { font-weight: 600; color: var(--moxi-text); }
  .pk ul { display: grid; gap: 8px; margin: 0; padding: 0; list-style: none; }
  .pk label.pkg { display: grid; grid-template-columns: 16px minmax(0, 1fr); gap: 2px 8px; align-items: center;
                  min-width: 0; cursor: pointer; }
  .pk label.pkg input { margin: 0; accent-color: var(--moxi-accent); }
  .pk label.pkg .pkn { min-width: 0; overflow-wrap: anywhere; }
  .pk label.pkg .pkw { grid-column: 1 / -1; min-width: 0; color: var(--moxi-text-dim);
                       font-size: var(--moxi-font-size-sm); overflow-wrap: anywhere; white-space: normal; }
  .pk p { margin: 0; overflow-wrap: anywhere; }
`,ee=class{constructor(n,e){this.value=null;this.failed=!1;this.ticks=new Map;this.#n=0;this.#t=n,this.#e=e}#t;#e;#n;async read(n=null){let e=++this.#n,s=await this.latest(n);e===this.#n&&(this.value=s,this.failed=this.value===null,this.ticks=Ws(this.value),this.#e())}async latest(n=null){let e;try{e=await this.#t(n===null?"api/packages":`api/packages?key=${encodeURIComponent(n)}`)}catch{e={status:0,data:null}}return e.status===200?Vs(e.data):null}stop(){this.#n+=1}shown(n=new Set){return Ve(this.value,n).length>0}changed(){return Xs(this.value,this.ticks)}#i(n,e){this.ticks=new Map(this.ticks).set(n,e.target.checked),this.#e()}render({own:n=new Set,disabled:e=!1,edit:s=!1}={}){if(this.failed)return d`<p class="dim" data-line="packages-failed">${Ks}</p>`;let i=this.value,o=Ve(i,n);if(i===null||o.length===0)return p;let r=e||!i.changeable;return d`<div class="pk" role="group" aria-labelledby="pk-head" data-part="packages"
        data-changeable=${i.changeable?"true":"false"}>
      <span class="pkh" id="pk-head">${Fs}</span>
      <p class="dim">${Us}</p>
      <ul>${o.map(l=>d`<li><label class="pkg" data-package=${l.name}>
        <input type="checkbox" name=${`package-${l.name}`} ?disabled=${r}
          .checked=${w(this.ticks.get(l.name)!==!1)} @change=${a=>this.#i(l.name,a)}>
        <span class="pkn">${l.name}</span>
        <span class="pkw" data-line="words">${Gs(l)}</span>
      </label></li>`)}</ul>
      ${i.note!==null?d`<p class="dim" data-line="packages-note">${i.note}</p>`:p}
      ${s?d`<p class="dim" data-line="next-start">${Ds}</p>
        <p class="dim" data-line="not-launched">${Hs}</p>`:p}
    </div>`}};var Qs=N`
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
`;var Zs="moxi-projects-panel",Be=d`<span class="v" aria-hidden="true">▾</span>`,Lo="moxi-projects-panel-close",To="which packages its agents are told about",We=400,Oo=[Qs,Ys,N`
  :host { display: contents; }
  :host([hidden]) { display: none; }
  .panel { position: fixed; z-index: 5; top: 0; right: 0; bottom: 0; width: ${We}px; max-width: 100vw;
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
  .pkp { margin-top: 16px; padding-top: 12px; border-top: 1px solid var(--moxi-border); }
`],Ge=class extends O{constructor(){super(...arguments);this.listing=null;this.kinds=null;this.ask={mode:"add"};this.#t=Jt();this.#e=null;this.#n=!1;this.#i=null;this.#l=null;this.#d=()=>{};this.#s=new Xt(e=>et("projects",e),Js,()=>this.requestUpdate());this.#r=new ee(e=>et("projects",e),()=>this.requestUpdate());this.#f=!1;this.#a=null;this.#u=!1;this.#o=null;this.#c=0;this.#b=e=>{e.key==="Escape"&&(e.stopPropagation(),this.#h())};this.#E=e=>{let s=e.target.value;this.#t={...this.#t,folder:s},this.#o=null,this.#w(s,Ne),this.requestUpdate()};this.#P=e=>{this.#t=Es(this.#t,e.target.value),this.#o=null,this.requestUpdate()};this.#I=e=>{this.#t={...this.#t,create:e.target.checked},this.requestUpdate()};this.#F=async e=>{if(e.preventDefault(),this.#u||this.#f||!this.#y())return;let s=this.#x(),i=await this.#R(s);if(i===null||!this.isConnected||s!==this.#x()||!this.#y())return;let o=this.#t,r=Qt(Yt(this.#i,o.folder),this.kinds,o.kind)!==null,l=js(o,{notesInstalled:this.listing?.notes_installed??!1,canCreate:r,answers:i});this.#u=!0,this.#o=null,this.requestUpdate();try{let a=await et("projects","api/add",l),u=B(a.status,a.data,bt);this.#o=Ts(u,this.listing?.home??null),u.outcome==="done"&&(this.#t={...Jt(),kind:this.#t.kind},this.#i=null,this.#s.change(null),this.#n=!1),u.outcome!=="refused"&&document.dispatchEvent(new Event(M))}finally{this.#u=!1,this.requestUpdate()}};this.#U=e=>{e.key!=="Enter"||this.#e===null||(e.preventDefault(),this.#e=Zt(this.#e),this.#o=null,this.requestUpdate())};this.#D=async e=>{if(e.preventDefault(),this.#u||this.#f||this.#e===null)return;let s=this.#x(),i=await this.#R(s);if(i===null||!this.isConnected||s!==this.#x()||this.#e===null)return;this.#e=Zt(this.#e);let o=Ke(this.#e,this.#A()),r=this.#r.changed()&&this.#r.value?.changeable===!0;if(o.length===0&&!r)return;this.#u=!0,this.#o=null,this.requestUpdate();let l=[],a=[],u=!1;try{for(let h of o){let c=h.route==="api/set",m=c&&i.length>0?{...h.body,answers:i}:h.body,f=await et("projects",h.route,m),g=c?bt(f.data):null,x=B(f.status,f.data,c?()=>g:Tn);if(x.outcome==="done"){g!==null&&a.push(...g.notes,...g.warnings.map(at),...g.asked.map(Gt)),this.#e!==null&&(this.#e={...this.#e,base:x.value.project,stale:!1}),l.push(...h.parts);continue}u=!0,this.#o=x.outcome==="refused"?{outcome:"refused",lines:[te(l,x.text),...a]}:{outcome:"unknown",lines:[Ue,...a]},(x.outcome==="unknown"||l.length>0)&&document.dispatchEvent(new Event(M));break}!u&&r&&(u=await this.#C(l,a)),u||(document.dispatchEvent(new Event(M)),a.length>0?this.#o={outcome:"done",lines:a}:this.#h())}finally{this.#u=!1,this.requestUpdate()}}}static{this.styles=Oo}static{this.properties={listing:{attribute:!1},kinds:{attribute:!1}}}#t;#e;#n;#i;#l;#d;#s;#r;#f;#a;#u;#o;#c;connectedCallback(){super.connectedCallback(),this.#c+=1;let e=this.ask;e.mode==="add"?(this.#t=Jt(e),this.#t.folder!==""&&this.#w(this.#t.folder)):this.#r.read(e.key),this.#_()}disconnectedCallback(){super.disconnectedCallback(),this.#c+=1,this.#d(),this.#s.change(null),this.#r.stop()}firstUpdated(){this.focus()}focus(){this.renderRoot.querySelector('input[name="folder"]')?.focus()}willUpdate(e){let s=this.kinds;s!==null&&!s.found.some(o=>o.name===this.#t.kind)&&(this.#t={...this.#t,kind:xs(s,null)??""});let i=this.ask;if(i.mode==="edit"&&e.has("listing")){let o=this.listing?.projects.find(r=>r.key===i.key)??null;o!==null&&(this.#e=this.#e===null?De(o,this.#v()):Is(this.#e,o,this.#A()))}this.#s.change(this.#x())}updated(){this.#s.rendered()}#v(){return this.listing?.home??null}#A(){return{home:this.#v(),notesInstalled:this.listing?.notes_installed??!1}}async#_(){let e=this.#c,s=await et("projects","api/where");e===this.#c&&(this.#a=s.status===200?Ut(s.data)?.note??null:null,this.requestUpdate())}#w(e,s=0){if(this.#d(),e.trim()===""){this.#l=null;return}this.#l=e,this.#d=Js(()=>this.#S(e),s)}async#S(e){let s=this.#c,i;try{i=await et("projects",$s(e))}catch{i={status:0,data:null}}if(s!==this.#c||this.#t.folder!==e)return;this.#l=null;let o=i.status===200?ws(i.data):null;o!==null&&(this.#i={typed:e,answer:o},this.#t=Rs(this.#t,o)),this.requestUpdate()}#x(){if(this.ask.mode==="edit"){let i=this.#e;if(i===null)return null;let o=He(i,this.#A())?.body;if(o===void 0||!("lead"in o||"no_lead"in o))return null;let r=Object.keys(o).filter(l=>l!=="key").map(l=>l.replace(/^no_/,"")).sort();return Ie({folder:String(o.root??i.base.root),name:i.base.key,kind:String(o.kind??i.base.kind),lead:i.lead,changed:r})}let e=this.#t,s=Qt(Yt(this.#i,e.folder),this.kinds,e.kind)!==null;return Ie(e,{canCreate:s})}async#R(e){this.#f=!0;try{let s=await this.#s.press(e);return s.action==="show"&&(await this.updateComplete,e===this.#x()&&this.renderRoot.querySelector("[data-question]")?.focus()),s.action==="send"?s.answers:null}finally{this.#f=!1}}#T(e){return s=>{this.#s.pick(e,s.target.value),this.#o=null,this.requestUpdate()}}#h(){this.dispatchEvent(new Event(Lo))}#b;#p(e){return s=>{this.#t={...this.#t,[e]:s.target.value},this.#o=null,this.requestUpdate()}}#E;#P;#I;#F;#y(){let e=this.#t;return e.name.trim()!==""&&(e.named||this.#l===null)}render(){return this.ask.mode==="edit"?this.#e===null?p:this.#H(this.#e):this.#m()}#m(){let e=this.#t,s=this.#u,i=this.kinds,o=this.listing?.notes_installed??!1,r=Yt(this.#i,e.folder),l=r===null?"":vs(r),a=Qt(r,i,e.kind),h=Ss(e.name,this.listing?.projects??[])?_s:!e.named&&e.name!==""?As:"",c=this.#o;return d`<aside class="panel" aria-label="Add a project" data-part="panel" data-panel="add" @keydown=${this.#b}>
      <div class="ph"><b>Add a project</b><button type="button" class="lnk" data-action="close"
        @click=${()=>this.#h()}>Close</button></div>
      <form @submit=${this.#F} aria-busy=${s?"true":"false"}>
        <label class="f" for="p-folder">Folder</label><input id="p-folder" type="text" name="folder" autocomplete="off"
          spellcheck="false" ?disabled=${s} .value=${w(e.folder)} @input=${this.#E}>
        ${l!==""?d`<p class="hint" data-line="folder">${l}</p>`:p}
        ${a!==null?d`<label class="check" data-part="create"><input type="checkbox" name="create"
          ?disabled=${s} .checked=${w(e.create)} @change=${this.#I}>${a}</label>`:p}
        <label class="f" for="p-name">Name</label><input id="p-name" type="text" name="name" autocomplete="off"
          spellcheck="false" ?disabled=${s} .value=${w(e.name)} @input=${this.#P}>
        ${h!==""?d`<p class="hint" data-line="name">${h}</p>`:p}
        <button type="button" class="fold" data-action="more" aria-expanded=${this.#n?"true":"false"}
          @click=${()=>{this.#n=!this.#n,this.requestUpdate()}}><span><span class="ar">${this.#n?"▾":"▸"}</span>More</span><span class="d" data-line="more">${Ps(e,{notesInstalled:o})}</span></button>
        ${this.#n?this.#j(e,i,o,s):p}
        ${this.#a!==null?d`<p class="hint note" data-line="note">${this.#a}</p>`:p}
        ${this.#s.fields.map(m=>this.#O(m,s))}
        <div class="pbtns">
          <button type="button" class="lnk" data-action="cancel" @click=${()=>this.#h()}>Cancel</button>
          <button type="submit" class="btn" data-action="add-project" ?disabled=${s||!this.#y()}>Add project</button>
        </div>
        ${c!==null?d`<div class="said" data-line="said" data-outcome=${c.outcome} role="status">
          ${c.lines.map(m=>d`<p>${m}</p>`)}</div>`:p}
      </form>
    </aside>`}#O(e,s){let i=Z(e),o=this.#s.answer(e),r=`p-q-${i.replace(/[^A-Za-z0-9_-]/g,"-")}`;return e.choices.length>0?d`<label class="f" for=${r}>${e.text}</label><span class="sel"><select id=${r} name=${i}
          data-question=${i} ?disabled=${s} .value=${w(o)} @change=${this.#T(i)}>${o===""?d`<option value="" selected></option>`:p}${e.choices.map(l=>d`<option
          value=${l} ?selected=${l===o}>${l}</option>`)}</select>${Be}</span>`:d`<label class="f" for=${r}>${e.text}</label><input id=${r} type="text" name=${i}
      data-question=${i} autocomplete="off" spellcheck="false" ?disabled=${s} .value=${w(o)}
      @input=${this.#T(i)}>`}#j(e,s,i,o){return d`<label class="f" for="p-kind">Kind</label><span class="sel"><select id="p-kind" name="kind"
        ?disabled=${o||s===null} .value=${w(e.kind)} @change=${this.#p("kind")}>${(s?.found??[]).map(r=>d`<option
          value=${r.name} title=${r.doc} ?selected=${r.name===e.kind}>${K(r.name)}</option>`)}</select>${Be}</span>
      ${Me(s).map(r=>d`<p class="hint" data-line="broken">${r}</p>`)}
      <label class="f" for="p-lead">Lead</label><input id="p-lead" type="text" name="lead" autocomplete="off"
        spellcheck="false" ?disabled=${o} .value=${w(e.lead)} @input=${this.#p("lead")}>
      ${i?d`<label class="f" for="p-notes">Notes folder</label><input id="p-notes" type="text" name="notes_root"
        autocomplete="off" spellcheck="false" ?disabled=${o} .value=${w(e.notesRoot)} @input=${this.#p("notesRoot")}>`:p}`}#k(e){return s=>{this.#e!==null&&(this.#e={...this.#e,[e]:s.target.value},e!=="agent"&&(this.#o=null),this.requestUpdate())}}#M(e){this.#e!==null&&(this.#e=Ns(this.#e,e),this.#o=null,this.requestUpdate())}#U;#D;async#C(e,s){let i=this.#e?.base.key??(this.ask.mode==="edit"?this.ask.key:""),o=zs(await this.#r.latest(i),this.#r.value,this.#r.ticks);if(o===null)return this.#o={outcome:"refused",lines:[te(e,qs),...s]},e.length>0&&document.dispatchEvent(new Event(M)),!0;let r;try{r=await et("projects","api/packages-set",{key:i,left_out:o})}catch{r={status:0,data:null}}let l=B(r.status,r.data,Bs);return l.outcome==="done"?(e.push(To),await this.#r.read(i),!1):(this.#o=l.outcome==="refused"?{outcome:"refused",lines:[te(e,l.text),...s]}:{outcome:"unknown",lines:[Ue,...s]},(l.outcome==="unknown"||e.length>0)&&document.dispatchEvent(new Event(M)),!0)}#H(e){let s=this.#u,i=this.kinds,o=this.#A(),r=e.base.key,l=this.#o;return d`<aside class="panel" aria-label=${`Edit ${r}`} data-part="panel" data-panel="edit"
        @keydown=${this.#b}>
      <div class="ph"><b>Edit ${r}</b><button type="button" class="lnk" data-action="close"
        @click=${()=>this.#h()}>Close</button></div>
      <form @submit=${this.#D} aria-busy=${s?"true":"false"}>
        <label class="f" for="p-folder">Folder</label><input id="p-folder" type="text" name="folder" autocomplete="off"
          spellcheck="false" ?disabled=${s} .value=${w(e.folder)} @input=${this.#k("folder")}>
        <label class="f" for="p-kind">Kind</label><span class="sel"><select id="p-kind" name="kind"
          ?disabled=${s||i===null} .value=${w(e.kind)} @change=${this.#k("kind")}>${ys(i,e.base.kind).map(a=>d`<option value=${a.value}
              ?selected=${a.value===e.kind}>${a.label}</option>`)}</select>${Be}</span>
        ${Me(i).map(a=>d`<p class="hint" data-line="broken">${a}</p>`)}
        <label class="f" for="p-lead">Lead</label><input id="p-lead" type="text" name="lead" autocomplete="off"
          spellcheck="false" ?disabled=${s} .value=${w(e.lead)} @input=${this.#k("lead")}>
        <p class="f">Also works here</p>
        ${Cs(e).map(a=>d`<div class="ag" data-agent=${a}><span>${a}</span><button
          type="button" class="lnk" data-action="take-off" aria-label=${`Take off ${a}`} ?disabled=${s}
          @click=${()=>this.#M(a)}>Take off</button></div>`)}
        <input type="text" name="agent" aria-label="Add an agent by name" placeholder="Add an agent by name"
          autocomplete="off" spellcheck="false" ?disabled=${s} .value=${w(e.agent)}
          @input=${this.#k("agent")} @keydown=${this.#U}>
        ${o.notesInstalled?d`<label class="f" for="p-notes">Notes folder</label><input id="p-notes" type="text"
          name="notes_root" autocomplete="off" spellcheck="false" ?disabled=${s} .value=${w(e.notesRoot)}
          @input=${this.#k("notesRoot")}>`:p}
        <p class="f">Name</p><p class="ro" data-line="key">${r}</p>
        <p class="hint" data-line="name">${Os}</p>
        ${this.#r.shown()||this.#r.failed?d`<div class="pkp">${this.#r.render({disabled:s,edit:!0})}</div>`:p}
        ${e.stale?d`<p class="hint note" data-line="stale" role="status">${Ms}</p>`:p}
        ${this.#a!==null?d`<p class="hint note" data-line="note">${this.#a}</p>`:p}
        ${this.#s.fields.map(a=>this.#O(a,s))}
        <div class="pbtns">
          <button type="button" class="lnk" data-action="cancel" @click=${()=>this.#h()}>Cancel</button>
          <button type="submit" class="btn" data-action="save" ?disabled=${s||!(qe(e,o)||this.#r.changed())}>Save</button>
        </div>
        ${l!==null?d`<div class="said" data-line="said" data-outcome=${l.outcome} role="status">
          ${l.lines.map(a=>d`<p>${a}</p>`)}</div>`:p}
      </form>
    </aside>`}};customElements.get(Zs)||customElements.define(Zs,Ge);var si="moxi-projects-page",ii="Projects",oi="Act",Do="Open",ri="Add a project",li="Change folder",ai="Edit",Ho="Remove",Ko="Start a session",qo="Earlier",Vo="Find a project by its name or folder",Bo="Find a project",Go="Kind",Wo="all",zo="Clear",di="Show",Xo="Hide",ui="Goes",ci="Stays",Yo="Remove from Moxi",Qo="Cancel",pi="Close",Jo="Add it back",Zo="Add",tr=1100,er=/\b\d{1,2}:\d{2}\s[AP]M\b/g;function $t(t){let n=[],e=0;for(let s of t.matchAll(er)){let i=s.index;i>e&&n.push(t.slice(e,i)),n.push(d`<span class="tm-whole">${s[0]}</span>`),e=i+s[0].length}return n.length===0?t:(e<t.length&&n.push(t.slice(e)),n)}var nr=N`
  :host { display: block; min-width: 0; color: var(--moxi-text); font-family: var(--moxi-font-sans); font-size: 14px;
          line-height: 20px; }
  * { box-sizing: border-box; }
  p { margin: 0; overflow-wrap: anywhere; }
  .moxi-page { font-size: 14px; line-height: 20px; }
  /* Beside the panel, where the window has the room, the host leaves the panel's width
     clear at the right edge; under that width the panel lies over the page. */
  @media (min-width: ${ct(tr)}px) {
    :host([data-side]) { margin-right: ${ct(We)}px; }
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
  /* A table that ends its frame gives the frame's bottom corners to its last row: an open
     last card's background then stays inside the rounded border, at any width. */
  .moxi-box > .moxi-table:last-child > :last-child {
    border-bottom-left-radius: var(--moxi-radius-lg); border-bottom-right-radius: var(--moxi-radius-lg); }
  /* The project's cell: its mark and name take the column's width, and the pin sits out
     of the flow at the cell's end so the row's height and the name's place stay the same
     when Pin shows on hover or focus. On a device without hover, Pin always shows, so it
     stays in the flow beside the name and never overlaps it. */
  .projects-table .c-project { position: relative; display: flex; align-items: center; }
  .projects-table .c-project .moxi-state { flex: 0 1 auto; min-width: 0; }
  .projects-table .c-project moxi-ui-pin {
    position: absolute; z-index: 1; right: 12px; top: 50%; transform: translateY(-50%);
    border-radius: var(--moxi-radius);
  }
  .projects-table moxi-ui-row:hover, .projects-table moxi-ui-row:focus-within { --moxi-pin-shown: 1; }
  .projects-table moxi-ui-row:hover .c-project moxi-ui-pin { background: var(--moxi-bg-hover); }
  .projects-table moxi-ui-row:focus-within:not(:hover) .c-project moxi-ui-pin { background: var(--moxi-bg-raised); }
  .projects-table moxi-ui-row[open]:focus-within:not(:hover) .c-project moxi-ui-pin { background: var(--moxi-bg); }
  @media (hover: none) {
    .projects-table .c-project { gap: 4px; }
    .projects-table .c-project moxi-ui-pin {
      position: static; transform: none; margin-left: auto; background: none;
    }
  }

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
  .gone p.gone-warn { color: var(--moxi-text); }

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
`,Xe=class extends O{constructor(){super();this.route="";this.#t=null;this.#e=null;this.#n=null;this.#i="open";this.#l=null;this.#d=null;this.#s=null;this.#r=null;this.#f=new Uo(fe);this.#a=null;this.#u=0;this.#o=null;this.#c=null;this.#v=null;this.#A=0;this.#_="";this.#w=null;this.#S=!1;this.#x=!1;this.#R=[];this.#T=!0;this.#h=void 0;this.#p=new Map;this.#E=new Set;this.#P=[];this.#I=new Map;this.#F=[];this.#y="[]";this.#O=new kt(Date.now());this.#j=null;this.#k=null;this.#M=null;this.#U=()=>{this.#C()};this.#D=()=>{document.visibilityState==="visible"&&this.#C()};this.#b=document.createElement("div"),this.#b.hidden=!0,this.#b.dataset.part="facts",this.#b.addEventListener(Rn,e=>{e.stopPropagation();let s=this.#I.get(e.target.localName);s!==void 0&&this.#P.includes(s)&&this.#m.heard(s,e.detail,this.#F,this.#n)}),this.#m=new Vt(e=>{requestAnimationFrame(()=>e())},()=>this.requestUpdate(),(e,s)=>console.warn(`moxi: ${e}'s project facts refused in part:
${s.join(`
`)}`))}static{this.styles=[Co,nr]}static{this.properties={route:{type:String}}}#t;#e;#n;#i;#l;#d;#s;#r;#f;#a;#u;#o;#c;#v;#A;#_;#w;#S;#x;#R;#T;#h;#b;#p;#E;#P;#I;#F;#y;#m;#O;#j;#k;#M;#U;#D;connectedCallback(){super.connectedCallback();let e=()=>this.requestUpdate();this.#O=new kt(Date.now()),this.#j=setTimeout(()=>this.requestUpdate(),Pe),this.#f.start(()=>this.requestUpdate()),this.#d=pe(this.route),this.#t=new xt(()=>G("projects","api/projects"),Ln,()=>this.#et()),this.#e=new xt(()=>G("projects","api/kinds"),Mn,e),this.#C(),this.#k=Fo("ui","modules",s=>{this.#h=s,this.#B()}),this.#M=No({find:()=>{let s=this.renderRoot.querySelector('[data-part="find"] input');s!==null&&(s.focus(),s.select())}}),document.addEventListener("visibilitychange",this.#D),document.addEventListener(M,this.#U)}disconnectedCallback(){super.disconnectedCallback();for(let e of[this.#t,this.#e])e?.close();this.#t=this.#e=null,this.#k?.(),this.#k=null,this.#M?.stop(),this.#M=null,this.#j!==null&&clearTimeout(this.#j),this.#j=null,this.#f.stop(),this.#P=[];for(let[e,s]of this.#p)s.remove(),this.#m.forget(e);this.#p.clear(),this.#h=void 0,document.removeEventListener("visibilitychange",this.#D),document.removeEventListener(M,this.#U)}#C(){this.#t?.refresh(),this.#e?.refresh(),this.#n!==null&&this.#H(this.#n)}async#H(e){let s=++this.#A,i;try{i=await G("projects",`api/github?key=${encodeURIComponent(e)}`)}catch{return}if(s!==this.#A||this.#n!==e)return;let o=i.status===200?On(i.data):null;this.#v={key:e,repo:o?.github??null},this.requestUpdate()}willUpdate(e){e.has("route")&&this.isConnected&&(this.#d=pe(this.route),this.#V())}#et(){let e=this.#t?.value?.projects??[];if(this.#t?.value!=null){let i=Yn(e),o=JSON.stringify(i);if(o!==this.#y){this.#F=i,this.#y=o;for(let r of this.#p.values())r.setAttribute("projects",o)}}this.#n!==null&&this.#t?.failure===null&&(e.find(o=>o.key===this.#n)??null)===null&&(this.#a?.said!=null&&(this.#c=this.#a.said),this.#$(),this.#g());let s=this.#o;s!==null&&he(e,s.project.key)!==null&&(this.#o=null),this.#V(),this.#B(),this.requestUpdate()}#nt(){return this.#n!==null?{piece:this.#i,key:this.#n}:this.#l!==null?{piece:"add"}:Ct}#g(){let e=An(this.#nt(),location.pathname);e!==null&&history.replaceState(history.state,"",e)}#V(){let e=this.#d,s=this.#t;if(!(e===null||s?.value==null||s.failure!==null)){if(this.#d=null,this.#s=null,e.piece==="list")this.#$();else if(e.piece==="add")this.#$(),this.#l={mode:"add"};else{let i=he(s.value.projects,e.key),o=i===null?null:this.#st(i);o===null?(this.#$(),this.#s=e.key):(this.#N(o,e.piece),this.#r="open")}this.#g(),this.requestUpdate()}}#$(){this.#G(null),this.#i="open",this.#l=null,this.#a=null}#N(e,s){this.#G(e.key),s!=="remove"?this.#a=null:(this.#i!=="remove"||this.#a?.key!==e.key)&&this.#rt(e.key),this.#i=s,this.#l=null}#st(e){return e===null?null:this.#t?.value?.projects.find(s=>s.key===e)??null}#B(){if(this.#h===void 0||this.#t?.value==null)return;let e=Xn(this.#h,s=>this.#p.has(s)||ze(s).some(i=>i.name===Ft));this.#P=e;for(let s of e){let i=ze(s).find(o=>o.name===Ft)?.element;i!==void 0&&this.#I.set(i,s)}for(let[s,i]of[...this.#p])e.includes(s)||(i.remove(),this.#p.delete(s),this.#m.forget(s));for(let s of e)!this.#p.has(s)&&!this.#E.has(s)&&this.#it(s);this.requestUpdate()}async#it(e){this.#E.add(e);let s=null;try{s=await Io(this.#b,e,Ft,this.#ot())}catch(i){console.error(`moxi: ${e}'s project facts could not be placed`,i)}this.#E.delete(e),s!==null&&this.isConnected&&this.#P.includes(e)&&!this.#p.has(e)?(s.setAttribute("projects",this.#y),this.#n===null?s.removeAttribute("open"):s.setAttribute("open",this.#n),this.#p.set(e,s)):s?.remove(),this.requestUpdate()}#ot(){return this.#n===null?{projects:this.#y}:{projects:this.#y,open:this.#n}}#G(e){if(e!==this.#n){this.#n=e,this.#v=null,e!==null&&this.#H(e);for(let s of this.#p.values())e===null?s.removeAttribute("open"):s.setAttribute("open",e)}}#q(){document.dispatchEvent(new Event(M))}#rt(e){this.#u+=1,this.#a={key:e,refusals:null,failed:null,note:null,sending:!1,said:null},this.#W(this.#u),this.#lt(this.#u)}#L(e){return e===this.#u?this.#a:null}async#W(e){let s=this.#L(e)?.key;if(s===void 0)return;let i;try{i=await G("projects",`api/remove-check?key=${encodeURIComponent(s)}`)}catch{i={status:0,data:null}}let o=this.#L(e);if(o===null)return;let r=B(i.status,i.data,Nn);this.#a=r.outcome==="done"?{...o,refusals:r.value.refusals,failed:null}:{...o,failed:r.text},this.requestUpdate()}async#lt(e){let s;try{s=await G("projects","api/where")}catch{return}let i=this.#L(e);i!==null&&(this.#a={...i,note:s.status===200?Ut(s.data)?.note??null:null},this.requestUpdate())}async#at(e){let s=this.#u,i=this.#L(s);if(i===null||i.sending||i.refusals===null||i.refusals.length>0)return;this.#a={...i,sending:!0,said:null},this.requestUpdate();let o=ls(),r=await this.#dt(e.key,o);if(r.outcome==="removed"){let l=this.#R.indexOf(e.key);this.#o={project:e,after:l>0?this.#R[l-1]:null,sending:!1,said:null,warnings:r.warnings},this.#n===e.key&&(this.#$(),this.#g()),this.#q()}else if(r.outcome==="held"){await this.#W(s);let l=this.#L(s);if(l!==null){let a=l.refusals!==null&&l.refusals.length>0;this.#a={...l,sending:!1,said:a?null:r.reason}}}else{let l=this.#L(s);l!==null&&(this.#a={...l,sending:!1,said:r.outcome==="refused"?r.text:rs}),r.outcome==="unknown"&&this.#q()}this.requestUpdate()}async#dt(e,s){let i;try{i=await G("projects","api/remove",{key:e,job:s})}catch{i={status:0,data:null}}let o=B(i.status,i.data,ve);if(o.outcome==="done")return Oe(o.value);if(o.outcome==="refused")return{outcome:"refused",text:o.text};try{let r=await G("projects",`api/remove-status?job=${s}`),l=r.status===200?ve(r.data):null;if(l!==null)return Oe(l)}catch{}return{outcome:"unknown"}}async#ut(){let e=this.#o;if(e===null||e.sending)return;this.#o={...e,sending:!0,said:null},this.requestUpdate();let s;try{s=await G("projects","api/add",as(e.project,{notesInstalled:this.#t?.value?.notes_installed??!1}))}catch{s={status:0,data:null}}let i=B(s.status,s.data,bt);this.#o?.project.key===e.project.key&&(this.#o=i.outcome==="done"?null:{...this.#o,sending:!1,said:i.outcome==="refused"?i.text:Fe}),i.outcome!=="refused"&&this.#q(),this.requestUpdate()}render(){let e=this.#t;if(e===null)return p;let s=Sn(e,this.#f.waitedMs()),i=Ee(s);if(s.state==="gone")return d`<section class="moxi-page" data-part="list" data-state="gone">
        ${this.#z(null,!1)}
        ${i!==null?d`<div class="notice-wrap"><moxi-ui-notice kind="failure" summary=${i.summary}
          data-line="failed"></moxi-ui-notice></div>`:p}
      </section>`;let o=this.#ct();return d`${this.#pt(e,s)}
      ${o!==null?kn(JSON.stringify(o),d`<moxi-projects-panel .ask=${o} .listing=${e.value}
        .kinds=${this.#e?.value??null} ?hidden=${!s.acts}
        @moxi-projects-panel-close=${()=>this.#kt()}></moxi-projects-panel>`):p}
      ${this.#b}`}#ct(){return this.#l!==null?this.#l:this.#n!==null&&this.#i==="edit"?{mode:"edit",key:this.#n}:null}#pt(e,s){let i=this.#c,o=Ee(s),r=s.rows?e.value:null,l=this.#m.reports(),a=this.#h===void 0||e.value==null?null:this.#p.size+this.#E.size,u=this.#O.held(a,this.#m.reported,Date.now()),h=this.#T?[]:this.#R;this.#T=u;let c=s.acts?this.#n:null,m=Date.now()/1e3,f=r===null?null:{home:r.home,reports:l,open:c,now:m,times:ni},g=r!==null&&r.projects.length>0?zn(r.projects,f,{find:this.#_,kind:this.#w,held:u,previous:h}):null,x=r!==null&&g!==null?Gn(r.projects,g,f):null,A=r===null?null:hs(l,{home:r.home,now:m,hasProjects:r.projects.length>0,showAll:this.#x,roots:r.projects.map(E=>E.root),times:ni}),$=r!==null&&r.projects.length>0;return d`<section class="moxi-page" data-part="list" data-state=${s.state}>
      ${this.#z(x,s.acts&&$)}
      ${s.state==="loading"&&s.line!==null?d`<p class="state dim" data-line="reading" role="status">${s.line}</p>`:p}
      ${o!==null?d`<div class="notice-wrap"><moxi-ui-notice kind="failure" summary=${o.summary}
        cause=${o.cause??p} data-line="failed"></moxi-ui-notice></div>`:p}
      ${i!==null&&s.acts?d`<p class="said" data-line="said" role="status">${i}</p>`:p}
      ${r===null?p:$?this.#ht(r,g,A,s.acts):s.acts?d`${this.#o!==null?d`<div class="moxi-box removed-only">${this.#Q(this.#o)}</div>`:p}
          <moxi-ui-empty icon="project" line=${cs} detail=${us(l)} data-part="empty">
            <button type="button" slot="act" class="moxi-button" data-action="add" @click=${()=>this.#J()}>
              <moxi-ui-icon name="add"></moxi-ui-icon>${ri}
            </button>
          </moxi-ui-empty>
          ${A!==null?d`<div class="grps">${this.#Y(A,!0)}</div>`:p}`:p}
      ${this.#s!==null&&s.acts?d`<p class="foot" data-line="unknown">${_n(this.#s)}</p>`:p}
    </section>`}#z(e,s){return d`<header class="moxi-header">
      <div>
        <h1 class="moxi-title">${ii}</h1>
        ${e!==null?d`<p class="moxi-summary" data-line="summary"><span data-line="count"><b>${e.countN}</b> ${e.countWord}</span>${e.missing>0?d` · <span data-line="missing"><b>${e.missing}</b> ${e.missing===1?"missing folder":"missing folders"}</span>`:p}${e.attention>0?d` · <span data-line="attention"><b>${e.attention}</b> ${e.attention===1?"needs attention":"need attention"}</span>`:p}${e.earlier>0?d` · <span data-line="earlier-count"><b>${e.earlier}</b> earlier</span>`:p}</p>`:p}
      </div>
      ${s?d`<div class="moxi-header-acts"><button type="button" class="moxi-button" data-action="add"
        @click=${()=>this.#J()}><moxi-ui-icon name="add"></moxi-ui-icon>${ri}</button></div>`:p}
    </header>`}#ht(e,s,i,o){this.#R=s.order;let r=new Map(e.projects.map(m=>[m.key,m])),l=m=>this.#gt(r.get(m.key),m,o),a=o?this.#o:null,u=[...s.rows];a!==null&&u.splice(ds(s.rows.map(m=>m.key),a.after),0,a);let h=m=>"project"in m?this.#Q(m):l(m),c=u.length===0&&s.shownOf!==null;return d`${s.long?this.#mt(s):p}
      <div class=${o?"grps":"grps kept"}>
        <section class="moxi-section" data-part="projects">
          ${c?d`<moxi-ui-empty icon="find" line="No matching projects"
            detail="Try another search or choose all kinds." data-line="no-match"></moxi-ui-empty>`:u.length===0?p:d`<div class="moxi-box"><div class="moxi-table projects-table"
              role="table" aria-label=${ii}>
              ${this.#X()}
              ${Mt(u,m=>"project"in m?`
${m.project.key}`:m.key,h)}
            </div></div>`}
        </section>
        ${s.earlierLine!==null?d`<section class="moxi-section" data-part="earlier">
          <div class="moxi-box">
            <div class="earlier-bar">
              <span><b>${qo}</b><span class="sep"> · </span><span data-line="earlier">${s.earlierLine}</span></span>
              <button type="button" class="moxi-button moxi-small moxi-quiet" data-action="earlier"
                aria-expanded=${this.#S?"true":"false"}
                @click=${()=>{this.#S=!this.#S,this.requestUpdate()}}>${this.#S?Xo:di}</button>
            </div>
            ${this.#S?d`<div class="moxi-table projects-table earlier-table" role="table"
              aria-label="Earlier projects">
              ${this.#X()}
              ${Mt(s.earlier,m=>m.key,l)}
            </div>`:p}
          </div>
        </section>`:p}
        ${i!==null?this.#Y(i,o):p}
      </div>`}#X(){return d`<div class="moxi-labels" role="row">${qn.map(e=>d`<div role="columnheader"
      class="c-${e.key}${e.numeric?" moxi-num":""}">${e.label!==""?e.label:d`<span class="moxi-visually-hidden">${oi}</span>`}</div>`)}<div role="columnheader"><span
      class="moxi-visually-hidden">${Do}</span></div></div>`}#Y(e,s){return d`<section class="moxi-section" data-part="folders">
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
            <div role="columnheader" class="c-act"><span class="moxi-visually-hidden">${oi}</span></div>
          </div>
          ${Mt(e.rows,i=>i.folder,i=>this.#ft(i,s))}
        </div>
        ${e.more!==null?d`<div class="more-row"><span data-line="more-folders">${e.more}</span>${e.canShow&&s?d`<button type="button" class="moxi-button moxi-small moxi-quiet"
            data-action="show-folders" @click=${()=>{this.#x=!0,this.requestUpdate()}}>${di}</button>`:p}</div>`:p}
      </div>
    </section>`}#ft(e,s){return d`<moxi-ui-row layout="table" name=${e.name} data-folder=${e.folder}>
      <div slot="cell" role="cell" class="c-folder"><span class="p-name" data-line="name">${e.name}</span></div>
      <div slot="cell" role="cell" class="c-status" data-label=${e.where!==null?"Activity":p}>${e.where!==null?d`<span data-line="activity">${e.where}</span>`:p}</div>
      <div slot="cell" role="cell" class="c-active moxi-num" data-label="Last active"><span data-line="active">${$t(e.fact)}</span></div>
      <div slot="cell" role="cell" class="c-act">${s?d`<button type="button" class="moxi-button moxi-small"
        data-action="add-folder" @click=${i=>{i.stopPropagation(),this.#yt(e)}}>${Zo}</button>`:p}</div>
    </moxi-ui-row>`}#mt(e){return d`<div class="moxi-toolbar" data-part="toolbar">
      <div class="find-box" data-part="find">
        <moxi-ui-icon name="find"></moxi-ui-icon>
        <input type="text" aria-label=${Vo} placeholder=${Bo} autocomplete="off"
          spellcheck="false" .value=${w(this.#_)} @input=${s=>{this.#_=s.target.value,this.requestUpdate()}}>
        ${this.#_!==""?d`<button type="button" class="moxi-button moxi-small moxi-quiet"
          data-action="clear-find" @click=${()=>{this.#_="",this.requestUpdate()}}>${zo}</button>`:d`<kbd class="key-hint" aria-hidden="true">/</kbd>`}
      </div>
      ${e.kinds.length>0||e.shownOf!==null?d`<div class="filt" data-part="filters">
        ${e.kinds.length>0?d`<label><span class="k">${Go}</span><span class="sel"><select
          class=${this.#w!==null?"set":""} data-action="kind" .value=${w(this.#w??"")}
          @change=${s=>{let i=s.target.value;this.#w=i===""?null:i,this.requestUpdate()}}><option value="">${Wo}</option>${e.kinds.map(s=>d`<option value=${s}
            ?selected=${s===this.#w}>${K(s)}</option>`)}</select><span class="v"
            aria-hidden="true">▾</span></span></label>`:p}
        ${e.shownOf!==null?d`<span class="n" data-line="shown">${e.shownOf}</span>`:p}
      </div>`:p}
    </div>`}#gt(e,s,i){let o=i&&s.act==="Close",r=[];s.statusLead!==null&&r.push(d`<span class="moxi-need">${$t(s.statusLead)}</span>`),s.statusRest!==null&&r.push(d`<span class="st-text">${$t(s.statusRest)}</span>`),s.statusTail!==null&&r.push(d`<span>${$t(s.statusTail)}</span>`);let l=r.length>0;return d`<moxi-ui-row layout="table" name=${s.name} note=${s.note??p} ?toggles=${i}
        ?open=${o} data-key=${s.key} data-mark=${s.mark}
        @moxi-row-toggle=${()=>{i&&this.#xt(e)}}>
      <div slot="cell" role="cell" class="c-project"><span class="moxi-state"><moxi-ui-mark plain
        state=${s.mark}></moxi-ui-mark><span class=${s.need?"moxi-need":"p-name"}
        data-line="name">${s.name}</span></span><moxi-ui-pin own kind=${Qn} key=${s.key}
        label=${s.key}></moxi-ui-pin></div>
      <div slot="cell" role="cell" class="c-folder" data-label="Folder"><span data-line="folder">${s.root}</span></div>
      <div slot="cell" role="cell" class="c-kind" data-label="Kind"><span data-line="kind">${s.kind}</span></div>
      <div slot="cell" role="cell" class="c-status" data-label=${l?"Status":p}>${l?d`<span data-line="status">${r.map((a,u)=>u===0?a:d`<span
          class="sep">${C}</span>${a}`)}</span>`:p}</div>
      <div slot="cell" role="cell" class="c-active moxi-num" data-label=${s.fact!==null?"Last active":p}>${s.fact!==null?d`<span data-line="active">${$t(s.fact)}</span>`:p}</div>
      <div slot="cell" role="cell" class="c-act">${i&&s.changeFolder&&!o?d`<button type="button"
        class="moxi-button moxi-small" data-action="change-folder"
        @click=${a=>{a.stopPropagation(),this.#K(e)}}>${li}</button>`:p}</div>
      ${o?this.#wt(e):p}
    </moxi-ui-row>`}#Q(e){return d`<div class="gone" role="row" data-part="removed" data-key=${e.project.key}>
      <div role="cell" class="gone-cell">
        <span data-line="removed">${os(e.project.key)}</span><button type="button" data-action="add-back"
          ?disabled=${e.sending} @click=${()=>{this.#ut()}}>${Jo}</button>
        ${e.said!==null?d`<p data-line="said" role="status">${e.said}</p>`:p}
        ${e.warnings.map(s=>d`<p class="gone-warn" data-line="remove-warning" role="status">${at(s)}</p>`)}
      </div>
    </div>`}#xt(e){this.#n===e.key?this.#$():this.#N(e,"open"),this.#s=null,this.#c=null,this.#g(),this.requestUpdate()}#K(e){this.#N(e,"edit"),this.#s=null,this.#g(),this.requestUpdate(),this.updateComplete.then(()=>this.renderRoot.querySelector("moxi-projects-panel")?.focus())}#bt(e){this.#N(e,"remove"),this.#s=null,this.#c=null,this.#g(),this.requestUpdate()}#J(){this.#$(),this.#s=null,this.#c=null,this.#l={mode:"add"},this.#g(),this.requestUpdate()}#yt(e){this.#$(),this.#s=null,this.#c=null,this.#l=ps(e),this.#g(),this.requestUpdate()}#kt(){let e='[data-action="add"]';this.#l!==null?this.#l=null:this.#n!==null&&this.#i==="edit"&&(this.#i="open",e=`moxi-ui-row[data-key="${CSS.escape(this.#n)}"] [data-part="foot"] [data-action="edit"]`),this.#g(),this.requestUpdate(),this.updateComplete.then(()=>this.renderRoot.querySelector(e)?.focus())}#wt(e){let s=this.#t?.value,i=ts(e,{home:s?.home??null,notesInstalled:s?.notes_installed??!1,reports:this.#m.reports(),installed:je(this.#h),github:this.#v?.key===e.key?this.#v.repo:null});return d`<div class="detail">
      <div class="opened" data-part="opened">${i.map(o=>this.#_t(e,o))}</div>
      <div class="foot" data-part="foot">
        <button type="button" data-action="edit" class=${this.#i==="remove"?"":"on"}
          aria-pressed=${this.#i==="edit"?"true":"false"}
          @click=${()=>this.#K(e)}>${ai}</button>
        <button type="button" data-action="remove" class=${this.#i==="remove"?"on":""}
          aria-pressed=${this.#i==="remove"?"true":"false"}
          @click=${()=>this.#bt(e)}>${Ho}</button>
        ${ti("launcher")&&!Mo()?this.#$t(e):p}
      </div>
      ${this.#i==="remove"&&this.#a?.key===e.key?this.#vt(e,this.#a):p}
    </div>`}#$t(e){let s=Zn(e.key);return d`<a href=${`/m/ui/${s}`} data-action="start" @click=${i=>{i.button!==0||i.metaKey||i.ctrlKey||i.shiftKey||i.altKey||(i.preventDefault(),ei("ui",s))}}>${Ko}</a>`}#vt(e,s){if(s.refusals===null)return s.failed===null?p:d`<div class="step" data-part="remove" data-state="failed">
        <p class="dim" data-line="said" role="status">${s.failed}</p>
        <div class="btns"><button type="button" class="lnk" data-action="cancel"
          @click=${()=>this.#tt(e)}>${pi}</button></div></div>`;let i=this.#t?.value,o={home:i?.home??null,notesInstalled:i?.notes_installed??!1,reports:this.#m.reports(),installed:je(this.#h)},r=s.refusals.length>0,l=s.sending,a=d`
      ${s.note!==null?d`<p class="dim then" data-line="note">${s.note}</p>`:p}
      <div class="btns then">
        <button type="button" class="btn" data-action="remove-press" ?disabled=${r||l}
          @click=${()=>{this.#at(e)}}>${Yo}</button>
        <button type="button" class="lnk" data-action="cancel" @click=${()=>this.#tt(e)}>${r?pi:Qo}</button>
      </div>
      ${s.said!==null?d`<p class="dim then" data-line="said" role="status">${s.said}</p>`:p}`;if(r){let h=is(e,s.refusals,c=>this.#At(c));return d`<div class="step" data-part="remove" data-state="refused">
        <p class="q" data-line="title">${ns(e.key)}</p>
        ${h.map(c=>d`<div class="orow" data-label=${c.label}><span class="ok">${c.label}</span>
          <div class="ol">${c.lines.map(m=>d`<p>${m}</p>`)}</div>
          ${c.page!==null?this.#Z(c.page,c.label):c.edit?d`<button type="button" class="oa" data-action="edit"
              @click=${()=>this.#K(e)}>${ai}</button>`:p}</div>`)}
        <p class="dim then" data-line="unchanged">${ss}</p>
        ${a}</div>`}let u=es(e,o);return d`<div class="step" data-part="remove" data-state="ask">
      <p class="q" data-line="title">${u.title}</p>
      <div class="orow" data-label=${ui}><span class="ok">${ui}</span><div class="ol"><p>${Te}</p></div></div>
      ${u.stays.length>0?d`<div class="orow" data-label=${ci}><span class="ok">${ci}</span>
        <div class="ol">${u.stays.map(h=>d`<p>${h}</p>`)}</div></div>`:p}
      <p class="dim then" data-line="foot">${u.foot}</p>
      ${a}</div>`}#At(e){return ti(e)?ze(e).find(s=>s.name==="page")?.title??null:null}#Z(e,s,i=""){return d`<a class="oa" href=${`/m/${e}/${i}`} data-action="link" @click=${o=>{o.button!==0||o.metaKey||o.ctrlKey||o.shiftKey||o.altKey||(o.preventDefault(),ei(e,i))}}>${s}</a>`}#tt(e){this.#N(e,"open"),this.#g(),this.requestUpdate(),this.updateComplete.then(()=>this.renderRoot.querySelector(`moxi-ui-row[data-key="${CSS.escape(e.key)}"] [data-part="foot"] [data-action="remove"]`)?.focus())}#_t(e,s){let i=s.link;return s.href!==void 0?d`<div class="orow" data-label=${s.label}><span class="ok">${s.label}</span>
        <div class="ol">${s.lines.map(o=>d`<p><a class="out" href=${s.href} target="_blank"
          rel="noopener noreferrer" data-action="github">${o.parts.map(r=>r.text).join(C)}</a></p>`)}</div>
      </div>`:d`<div class="orow" data-label=${s.label}><span class="ok">${s.label}</span>
      <div class="ol">${s.lines.map(o=>d`<p class=${o.dim?"d":""}>${o.parts.map((r,l)=>r.heavy?d`${l>0?d`<span class="d">${C}</span>`:""}<strong>${r.text}</strong>`:l>0?d`<span class="d">${C}${r.text}</span>`:r.text)}</p>`)}</div>
      ${i!==null?this.#Z(i.module,i.text,i.route):s.changeFolder?d`<button type="button" class="oa fix" data-action="change-folder"
          @click=${()=>this.#K(e)}>${li}</button>`:p}
    </div>`}updated(){if(this.#r!==null){let s=this.#n===null?null:this.renderRoot.querySelector(`moxi-ui-row[data-key="${CSS.escape(this.#n)}"]`);this.#r=null,s?.scrollIntoView({block:"nearest"})}let e=this.renderRoot.querySelector("moxi-projects-panel");this.toggleAttribute("data-side",e!==null&&!e.hidden)}};customElements.get(si)||customElements.define(si,Xe);export{Xe as ProjectsPage};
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
